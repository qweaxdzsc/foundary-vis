"""真实WSLink握手、独立视窗几何和图像、权限及固定布局回归。"""

import asyncio
from copy import deepcopy
import aiohttp
import msgpack
import pytest
import vtk
from wslink.chunking import generate_chunks, UnChunker
from ai4e_viz.modules.dataAssets import source_fingerprint
from ai4e_viz.modules.visPhysField import Sessions, default_spec
from ai4e_viz.service.session_worker import run


async def exercise_protocol(port, secret, windows, read_camera, close_view):
    """经真实socket传递库协议；不以RPC声明或替身代表渲染。"""
    received = []
    async with aiohttp.ClientSession() as client:
        async with client.ws_connect(f'http://127.0.0.1:{port}/ws', max_msg_size=0) as ws:
            unchunker = UnChunker()
            unchunker.set_max_message_size(100*1024*1024)
            counter = 0

            async def call(method, args, identity=None):
                """发送标准WSLink消息，收齐对应响应并保存真实推送。"""
                nonlocal counter
                counter += 1
                identity = identity or f'rpc:{counter}'
                payload = msgpack.packb({'wslink': '1.0', 'id': identity, 'method': method, 'args': args, 'kwargs': {}})
                for chunk in generate_chunks(payload, 0):
                    await ws.send_bytes(chunk)
                while True:
                    message = await asyncio.wait_for(ws.receive(), 15)
                    assert message.type == aiohttp.WSMsgType.BINARY, message
                    result = unchunker.process_chunk(message.data)
                    if result is None:
                        continue
                    received.append(result)
                    if result.get('id') == identity:
                        return result

            authenticated = await call('wslink.hello', [{'secret': secret}], 'system:0')
            assert 'clientID' in authenticated['result']
            states = []
            for window in windows:
                state = await call('viewport.geometry.view.get.state', [window, True])
                assert 'error' not in state, state
                assert str(state['result']['id']) == window
                assert state['result']['dependencies']
                states.append(state['result'])
            def descendants(value):
                """遍历真实序列化依赖，读取数组身份而不猜测固定路径。"""
                if isinstance(value, dict):
                    yield value
                    for item in value.values():
                        yield from descendants(item)
                elif isinstance(value, list):
                    for item in value:
                        yield from descendants(item)

            arrays = [item for item in descendants(states[0]) if 'hash' in item]
            assert arrays
            array = await call('viewport.geometry.array.get', [arrays[0]['hash'], True])
            assert 'error' not in array
            assert isinstance(array['result'], bytes) and len(array['result']) > 0
            resized = await call('viewport.image.push.original.size',[windows[0],320,600])
            assert resized['result'] == {'result':'success'}
            assert 'error' in await call('viewport.image.push.original.size',['99999999',320,600])
            # 两个业务窗口的协议身份和相机都独立。
            assert states[0]['id'] != states[1]['id']
            subscribed = await call('viewport.geometry.view.observer.add',[windows[1]])
            assert subscribed['result']['success']
            await call('viewport.camera.update', [windows[1], [2,2,2], [0,1,0], [12,2,2]])
            assert read_camera()['position'] == [12,2,2]
            observer = await call('viewport.image.push.observer.add', [windows[1]])
            assert 'error' not in observer, observer
            await call('viewport.image.push', [{'view': windows[1]}])
            images = [x for x in received if x.get('id', '').startswith('publish:') and isinstance(x.get('result'), dict) and x['result'].get('format') == 'jpeg']
            assert images, received[-4:]
            image = images[-1]['result']['image']
            assert isinstance(image, bytes) and image[:2] == b'\xff\xd8'
            assert len(image) > 1000
            from io import BytesIO
            from PIL import Image, ImageStat
            with Image.open(BytesIO(image)) as decoded:
                width, height = decoded.size
                middle = decoded.convert('RGB').crop((width//4,height//4,width*3//4,height*3//4))
                # 正对灰色体场时中心可几乎纯色；应与深蓝背景明显分开。
                assert min(ImageStat.Stat(middle).mean) > 100
            event = {'view': windows[1], 'buttonLeft': True, 'buttonMiddle': False,
                     'buttonRight': False, 'shiftKey': False, 'ctrlKey': False,
                     'altKey': False, 'metaKey': False, 'x': .5, 'y': .5}
            await call('viewport.mouse.interaction', [{**event, 'action': 'down'}])
            await call('viewport.mouse.interaction', [{**event, 'action': 'move', 'x': .65, 'y': .6}])
            await call('viewport.mouse.interaction', [{**event, 'action': 'up', 'x': .65, 'y': .6, 'buttonLeft': False}])
            after = await call('viewport.geometry.view.get.state', [windows[1], True])
            marker = next(item for item in descendants(after['result']) if item.get('properties',{}).get('layer') == 2)
            marker_camera = next(item['properties'] for item in descendants(marker) if str(item.get('type','')).endswith('Camera'))
            assert marker_camera['parallelProjection'] is True and marker_camera['parallelScale'] == 1.4
            camera = read_camera()
            assert camera['position'] != [12,2,2]
            invalid = await call('viewport.geometry.view.get.state', ['99999999', True])
            assert 'error' in invalid
            for method in ('viewport.image.push.observer.remove', 'viewport.geometry.view.observer.remove'):
                assert 'error' in await call(method, ['99999999'])
            # 图窗在两种协议仍订阅时关闭；后续UpdateEvent不能再调用已释放window。
            snapshot = close_view()
            late_removals = []
            for method in ('viewport.image.push.observer.remove', 'viewport.geometry.view.observer.remove'):
                for _ in range(2):
                    removed = await call(method, [windows[1]])
                    assert 'error' not in removed, removed
                    assert removed['result'] == {'result': 'success'}
                    late_removals.append(method)
            alive = await call('viewport.geometry.view.get.state',[windows[0],True])
            assert 'error' not in alive
            return {'geometry_states': len(states), 'jpeg_bytes': len(image), 'mouse_camera': camera['position'], 'array_bytes': len(array['result']), 'before_close':snapshot, 'late_removals': late_removals}


def test_two_view_protocol_preserves_scene_layout_and_camera(tmp_path,capfd):
    """同一科学会话混用窗口且不污染保存布局，重建后无旧窗口。"""
    grid = vtk.vtkImageData(); grid.SetDimensions(5,5,5)
    array = vtk.vtkDoubleArray(); array.SetName('temperature')
    for index in range(grid.GetNumberOfPoints()): array.InsertNextValue(index)
    grid.GetPointData().AddArray(array)
    path = tmp_path/'grid.vti'
    writer = vtk.vtkXMLImageDataWriter(); writer.SetInputData(grid); writer.SetFileName(str(path)); writer.Write()
    ref = {'asset_id': 'field', 'revision': source_fingerprint(path)}
    context = {'context_id': 'ctx', 'bindings': [{'ref': ref, 'path': str(path)}]}
    manager = Sessions(worker=run)
    try:
        session = manager.create(context, default_spec([{'id': 's', 'ref': ref}]))
        identity = session['session_id']
        manager.command(identity, 'ctx', {'operation': 'view_create', 'view': 0})
        snapshot = manager.command(identity, 'ctx', {'operation': 'snapshot'})
        layout = deepcopy(snapshot['spec']['layout'])
        windows = [manager.command(identity, 'ctx', {'operation': 'render_connection', 'view_id': i, 'mode': mode})['render_window_id'] for i, mode in [(0,'local'),(1,'remote')]]
        item = manager.get(identity, 'ctx')

        def close_subscribed_view():
            """真实业务关闭保留此前科学快照，随后再发事件验证无失效订阅。"""
            # 前面故意提交无效window检验RPC拒绝；只审查此后关闭产生的日志。
            capfd.readouterr()
            snapshot = manager.command(identity,'ctx',{'operation':'snapshot'})
            manager.command(identity,'ctx',{'operation':'view_close','view':1})
            manager.command(identity,'ctx',{'operation':'camera','view':0,'direction':'iso'})
            return snapshot

        evidence = asyncio.run(exercise_protocol(item['port'], item['secret'], windows,
            lambda:manager.command(identity,'ctx',{'operation':'snapshot'})['spec']['views'][1]['camera'],close_subscribed_view))
        assert evidence['geometry_states'] == 2 and evidence['jpeg_bytes'] > 1000
        assert len(evidence['late_removals']) == 4
        updated = evidence['before_close']
        assert updated['spec']['layout'] == layout
        assert updated['spec']['views'][0]['camera'] != updated['spec']['views'][1]['camera']
        assert updated['spec']['views'][1]['camera']['position'] == evidence['mouse_camera']
        assert updated['spec']['views'][1]['camera']['clipping_range']
        assert updated['spec']['views'][1]['camera']['view_angle'] > 0
        # 固定spec仍以原布局独立出图，不消费浏览器临时窗口的viewport。
        from ai4e_viz.modules.visPhysField.producer import produce
        from PIL import Image
        outputs = tmp_path/'outputs'; outputs.mkdir()
        files = produce(context['bindings'], updated['spec'], {'format': 'png', 'width': 320, 'height': 240}, outputs)
        with Image.open(files[0]) as image:
            assert image.size == (320,240)
            assert len(image.convert('RGB').getcolors(320*240) or []) > 20
        with pytest.raises(ValueError, match='render_view_missing'):
            manager.command(identity, 'ctx', {'operation': 'render_connection', 'view_id': 1, 'mode': 'remote'})
    finally:
        manager.shutdown()
    captured = capfd.readouterr()
    assert 'Traceback' not in captured.err and 'render_view_missing' not in captured.err


def test_live_pose_rpc_updates_linked_views_before_interaction_end(tmp_path):
    """真实WS完整姿态在无mouseup时同步两窗，并推送相机消息与远程图像。"""
    grid=vtk.vtkImageData();grid.SetDimensions(4,4,4)
    path=tmp_path/'live.vti';writer=vtk.vtkXMLImageDataWriter();writer.SetInputData(grid);writer.SetFileName(str(path));writer.Write()
    ref={'asset_id':'live','revision':source_fingerprint(path)}
    manager=Sessions(worker=run)
    try:
        created=manager.create({'context_id':'ctx','bindings':[{'ref':ref,'path':str(path)}]},default_spec([{'id':'s','ref':ref}]))
        sid=created['session_id'];manager.command(sid,'ctx',{'operation':'view_create','view':0});manager.command(sid,'ctx',{'operation':'link_views','views':[0,1]})
        windows=[manager.command(sid,'ctx',{'operation':'render_connection','view_id':v,'mode':mode})['render_window_id'] for v,mode in [(0,'local'),(1,'remote')]]
        item=manager.get(sid,'ctx');pose={'position':[9,7,12],'focal_point':[2,1,0],'view_up':[0,1,0],'parallel_scale':4,'parallel_projection':True,'clipping_range':[.1,100],'view_angle':30}
        async def exercise():
            """直接使用正式消息分块协议，不替换WS或渲染器。"""
            received=[];counter=0;unchunker=UnChunker();unchunker.set_max_message_size(100*1024*1024)
            async with aiohttp.ClientSession() as client,client.ws_connect(f"http://127.0.0.1:{item['port']}/ws",max_msg_size=0) as ws:
                async def call(method,args,identity=None):
                    """收齐RPC回执，同时保留真实订阅消息。"""
                    nonlocal counter
                    counter+=1;identity=identity or f'rpc:{counter}'
                    for chunk in generate_chunks(msgpack.packb({'wslink':'1.0','id':identity,'method':method,'args':args,'kwargs':{}}),0):await ws.send_bytes(chunk)
                    while True:
                        message=await asyncio.wait_for(ws.receive(),15);assert message.type==aiohttp.WSMsgType.BINARY
                        value=unchunker.process_chunk(message.data)
                        if value is None:continue
                        received.append(value)
                        if value.get('id')==identity:return value
                await call('wslink.hello',[{'secret':item['secret']}],'system:0')
                await call('viewport.image.push.observer.add',[windows[1]])
                received.clear()
                response=await call('viewport.camera.pose',[windows[0],pose,'test-origin'])
                assert response.get('result')==pose,response
                # 紧跟一个只读RPC，使其之前的广播和图像附件结算；期间没有发送up事件。
                await call('viewport.geometry.view.get.state',[windows[1],True])
                published=[v for v in received if 'viewport.camera.subscription' in v.get('id','')]
                assert published and published[-1]['result']['camera']==pose,published
                assert published[-1]['result']['views']==[0,1]
                assert any('viewport.image.push.subscription' in v.get('id','') for v in received)
                invalid=await call('viewport.camera.pose',['not-a-window',pose,'test-origin'])
                assert 'error' in invalid
        asyncio.run(exercise())
        snapshot=manager.command(sid,'ctx',{'operation':'snapshot'})
        assert [v['camera'] for v in snapshot['spec']['views']]==[pose,pose]
    finally:
        manager.shutdown()
