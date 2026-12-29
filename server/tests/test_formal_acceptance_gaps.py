"""正式验收前补充真实协议、配置并发和媒体输出边界，不接触运行服务或用户数据。"""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib
from pathlib import Path
from threading import Barrier
import time

from fastapi.testclient import TestClient
import imageio.v2 as imageio
import numpy as np
import pytest
import vtk

from ai4e_viz.modules.dataAssets import source_fingerprint
from ai4e_viz.modules.visIO import export_root
from ai4e_viz.modules.visPhysField import default_spec
from ai4e_viz.service.api import app
from ai4e_viz.service.runtime import Runtime


@pytest.mark.parametrize('field_kind',['geometry','scalar','vector'])
@pytest.mark.parametrize('kind',['surface','slice','clip','plot_over_line','probe','glyph','streamline','isosurface','contour'])
def test_tool_default_availability_matches_actual_field_matrix(tmp_path,field_kind,kind):
    """真实无字段几何、标量体场及向量体场逐工具返回可用性、拒绝原因及可追溯默认字段。"""
    from ai4e_viz.modules.visPhysField import Scene
    from ai4e_viz.modules.visPhysField.workbench import WorkbenchSession
    if field_kind == 'geometry':
        plane = vtk.vtkPlaneSource(); plane.SetXResolution(2); plane.SetYResolution(2); plane.Update()
        mesh = vtk.vtkPolyData(); mesh.DeepCopy(plane.GetOutput())
        mesh.GetPointData().Initialize(); mesh.GetCellData().Initialize()
        path = tmp_path/'geometry.vtp'; writer = vtk.vtkXMLPolyDataWriter()
    else:
        mesh = vtk.vtkImageData(); mesh.SetDimensions(4,4,4)
        field = vtk.vtkDoubleArray(); field.SetName('temperature' if field_kind == 'scalar' else 'velocity')
        field.SetNumberOfComponents(1 if field_kind == 'scalar' else 3)
        for index in range(mesh.GetNumberOfPoints()):
            x,y,z = mesh.GetPoint(index)
            if field_kind == 'scalar':
                field.InsertNextValue(x+2*y+3*z)
            else:
                field.InsertNextTuple3(x+1,y+1,z+1)
        mesh.GetPointData().AddArray(field)
        path = tmp_path/'field.vti'; writer = vtk.vtkXMLImageDataWriter()
    writer.SetInputData(mesh); writer.SetFileName(str(path)); writer.Write()
    ref = {'asset_id':'matrix','revision':source_fingerprint(path)}
    scene = Scene([{'ref':ref,'path':str(path)}],default_spec([{'id':'matrix','ref':ref}]))
    session = WorkbenchSession(scene)
    try:
        before = session.state()
        result = session.query({'operation':'object_defaults','input':'base-matrix','type':kind})
        expected = not ((kind in ('glyph','streamline') and field_kind != 'vector')
                        or (kind in ('isosurface','contour') and field_kind == 'geometry'))
        assert result['available'] is expected
        assert result['input'] == 'base-matrix' and result['type'] == kind
        assert len(result['bounds']) == 6 and len(result['position']) == 3
        if not expected:
            assert isinstance(result.get('reason'),str) and result['reason']
        if expected and kind in ('glyph','streamline','isosurface','contour'):
            assert result['parameters']['field'] == {'name':'temperature' if field_kind == 'scalar' else 'velocity','association':'point'}
        assert session.state() == before
    finally:
        scene.close()


@pytest.fixture
def formal_workspace(tmp_path):
    """以临时解析场和独立HTTP运行时隔离正式验收补测。"""
    mesh = vtk.vtkImageData(); mesh.SetDimensions(4,4,4)
    field = vtk.vtkDoubleArray(); field.SetName('temperature')
    for index in range(mesh.GetNumberOfPoints()):
        x,y,z = mesh.GetPoint(index); field.InsertNextValue(x+2*y+3*z)
    mesh.GetPointData().AddArray(field)
    source = tmp_path/'formal.vti'
    writer = vtk.vtkXMLImageDataWriter(); writer.SetInputData(mesh); writer.SetFileName(str(source)); writer.Write()
    runtime = Runtime(); app.state.runtime = runtime
    ref = {'asset_id':'formal-grid','revision':source_fingerprint(source)}
    context = runtime.register({'username':'formal-test','scope':{'scope_id':'formal:task',
        'project_id':'formal','task_id':'task','root':str(tmp_path/'visualizations'),'writable':True},
        'sources':[{'id':'formal-grid','ref':ref}],'bindings':[{'ref':ref,'path':str(source)}],
        'file_roots':{'jobs':{'name':'临时验收目录','path':str(tmp_path)}}})['context_id']
    with TestClient(app,raise_server_exceptions=False) as client:
        yield client,runtime,context,source


def save_formal(client,runtime,context,request_id='formal-save'):
    """经实际保存HTTP入口建立可导出的固定修订。"""
    response = client.post('/api/visualizations',json={'context_id':context,'name':'正式补测',
        'spec':default_spec(runtime.context(context)['sources']),'request_id':request_id})
    assert response.status_code == 201,response.text
    return response.json()


def test_concurrent_asset_saves_have_one_revision_and_immutable_history(formal_workspace):
    """两个真实调用方竞争同一保存修订，成功防重、换内容冲突和历史不可覆盖均可回读。"""
    client,runtime,context,_ = formal_workspace
    first = save_formal(client,runtime,context)
    original = client.get('/api/visualizations/'+first['visualization_id'],params={'context_id':context,'revision':1}).json()
    bound = runtime.context(context)
    second = runtime.register({key:deepcopy(bound[key]) for key in ('username','scope','sources','bindings','file_roots')})['context_id']
    barrier = Barrier(2)

    def save(index):
        """同步两个HTTP保存请求，分别带独立context和请求身份。"""
        barrier.wait(timeout=5)
        spec = deepcopy(original['spec']); spec['time']['value'] = index+1
        payload = {'context_id':(context,second)[index],'name':f'竞争修订{index}','spec':spec,
            'visualization_id':first['visualization_id'],'expected_revision':1,'request_id':f'competing-save-{index}'}
        return payload,client.post('/api/visualizations',json=payload)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(save,index) for index in range(2)]
        results = [future.result(timeout=10) for future in futures]
    assert sorted(response.status_code for _,response in results) == [201,409]
    winner,response = next((payload,response) for payload,response in results if response.status_code == 201)
    assert response.json()['revision'] == 2
    loser = next(response for _,response in results if response.status_code == 409)
    assert loser.json()['detail'] == 'visualization_revision_conflict'
    repeated = client.post('/api/visualizations',json=winner)
    assert repeated.status_code == 201 and repeated.json() == response.json()
    forged = client.post('/api/visualizations',json={**winner,'name':'同ID不同内容'})
    assert forged.status_code == 409 and forged.json()['detail'] == 'idempotency_conflict'
    restored = client.get('/api/visualizations/'+first['visualization_id'],params={'context_id':context,'revision':1})
    assert restored.status_code == 200 and restored.json()['spec'] == original['spec']
    assert restored.json()['content_hash'] == original['content_hash']
    latest = client.get('/api/visualizations/'+first['visualization_id'],params={'context_id':context}).json()
    assert latest['revision'] == 2 and latest['spec'] == winner['spec']
    assert latest['name'] == winner['name']


@pytest.fixture
def actual_webm(tmp_path):
    """用实际编码器生成三帧WebM，独立于后端动画输出和浏览器录屏来源。"""
    path = tmp_path/'actual.webm'
    with imageio.get_writer(path,format='FFMPEG',fps=5,codec='libvpx-vp9',macro_block_size=2) as writer:
        for channel in (0,1,2):
            frame = np.zeros((32,48,3),dtype=np.uint8); frame[:,:,channel] = 220
            writer.append_data(frame)
    content = path.read_bytes()
    assert content.startswith(bytes.fromhex('1a45dfa3')) and len(content) > 64
    return path,content


def test_recording_upload_decodes_real_webm_and_downloads_exact_bytes(formal_workspace,actual_webm):
    """有效媒体通过真实录制HTTP入口，成功清单/下载摘要与三帧可解码内容完全一致。"""
    client,runtime,context,_ = formal_workspace
    saved = save_formal(client,runtime,context); _,content = actual_webm
    base = '/api/visualizations/'+saved['visualization_id']
    uploaded = client.post(base+'/recordings',params={'context_id':context,'revision':1},
                           content=content,headers={'content-type':'video/webm'})
    assert uploaded.status_code == 200,uploaded.text
    record = uploaded.json()
    assert record['status'] == 'succeeded' and record['format'] == 'webm'
    file = record['files'][0]
    assert file['size'] == len(content) and file['sha256'] == hashlib.sha256(content).hexdigest()
    downloaded = client.get(base+'/exports/'+record['export_id']+'/files/'+file['name'],params={'context_id':context})
    assert downloaded.status_code == 200 and downloaded.content == content
    path = export_root(runtime.context(context)['scope'],saved['visualization_id'],record['export_id'])/file['name']
    with imageio.get_reader(path,format='ffmpeg') as video:
        frames = [frame for frame in video]
    assert len(frames) == 3 and all(frame.shape == (32,48,3) for frame in frames)
    assert [int(frame.mean(axis=(0,1)).argmax()) for frame in frames] == [0,1,2]
    assert client.get(base,params={'context_id':context}).json()['content_hash'] == saved['content_hash']


@pytest.mark.parametrize('kind',['bad_signature','forged_container','truncated_container'])
def test_invalid_recording_returns_readable_error_without_published_success(formal_workspace,actual_webm,kind):
    """伪造或损坏录制应返回可读参数错误，不发布成功产物，不遗留暂存字节。"""
    client,runtime,context,_ = formal_workspace
    saved = save_formal(client,runtime,context); _,valid = actual_webm
    payload = {'bad_signature':b'not-video'*32,'forged_container':bytes.fromhex('1a45dfa3')+b'fake'*40,
               'truncated_container':valid[:80]}[kind]
    base = '/api/visualizations/'+saved['visualization_id']
    response = client.post(base+'/recordings',params={'context_id':context,'revision':1},
                           content=payload,headers={'content-type':'video/webm'})
    assert response.status_code == 422,response.text
    assert response.headers['content-type'].startswith('application/json')
    assert isinstance(response.json().get('detail'),str) and response.json()['detail']
    scope = runtime.context(context)['scope']; root = Path(scope['root'])
    assert not list(root.glob(saved['visualization_id']+'/exports/*/manifest.json'))
    assert not list((root/'.runtime/staging').glob('*'))
    assert client.get(base,params={'context_id':context}).json()['content_hash'] == saved['content_hash']


def test_progress_then_cancel_never_publishes_late_files_and_other_export_survives(formal_workspace):
    """真实长序列已生成帧并报告进度后取消，迟到结果不覆盖取消且并发CSV独立成功。"""
    client,runtime,context,_ = formal_workspace
    saved = save_formal(client,runtime,context)
    base = '/api/visualizations/'+saved['visualization_id']+'/exports'
    slow = client.post(base,json={'context_id':context,'revision':1,'options':{
        'format':'png_sequence','width':256,'height':192,'cameras':[{} for _ in range(120)]}})
    assert slow.status_code == 202,slow.text
    identity = slow.json()['export_id']; route = base+'/'+identity
    deadline = time.monotonic()+20; observed = None
    while time.monotonic() < deadline:
        status = client.get(route,params={'context_id':context}).json()
        if status.get('progress',{}).get('completed',0) > 0:
            observed = status; break
        assert status['status'] == 'running',status
        time.sleep(.01)
    assert observed is not None and observed['status'] == 'running',observed
    assert 0 < observed['progress']['completed'] < observed['progress']['total'] == 120
    canceled = client.post(route+'/cancel',json={'context_id':context})
    assert canceled.status_code == 200 and canceled.json()['status'] == 'canceled'
    independent = client.post(base,json={'context_id':context,'revision':1,'options':{
        'format':'csv','input':'formal-grid','positions':[[1,1,1]]}})
    assert independent.status_code == 202,independent.text
    second = independent.json()['export_id']; deadline = time.monotonic()+10
    while time.monotonic() < deadline:
        status = client.get(base+'/'+second,params={'context_id':context}).json()
        if status['status'] != 'running' and identity not in runtime.exports.jobs:
            break
        time.sleep(.02)
    assert status['status'] == 'succeeded',status
    assert identity not in runtime.exports.jobs
    final = client.get(route,params={'context_id':context}).json()
    assert final['status'] == 'canceled' and final['files'] == []
    root = export_root(runtime.context(context)['scope'],saved['visualization_id'],identity)
    assert [path.name for path in root.iterdir()] == ['manifest.json']
    file = status['files'][0]
    downloaded = client.get(base+'/'+second+'/files/'+file['name'],params={'context_id':context})
    assert downloaded.status_code == 200 and b'6.0' in downloaded.content
    assert client.get('/api/visualizations/'+saved['visualization_id'],params={'context_id':context}).json()['content_hash'] == saved['content_hash']


@pytest.mark.parametrize('association',['point','cell'])
@pytest.mark.parametrize('component',['scalar','magnitude',0])
def test_known_field_values_match_lut_mapper_and_fixed_png(tmp_path,association,component):
    """两块已知常量面按标量或向量分量映射viridis端点，真实mapper和固定修订PNG中心颜色一致。"""
    from vtk.util.numpy_support import vtk_to_numpy
    from ai4e_viz.modules.visPhysField import Scene
    from ai4e_viz.modules.visPhysField.workbench import WorkbenchSession
    from ai4e_viz.modules.visPhysField.producer import capture,produce
    mesh = vtk.vtkPolyData(); points = vtk.vtkPoints(); cells = vtk.vtkCellArray()
    for offset in (0.,1.4):
        first = points.GetNumberOfPoints()
        for x,y in ((0,0),(1,0),(1,1),(0,1)):
            points.InsertNextPoint(x+offset,y,0)
        cell = vtk.vtkQuad()
        for index in range(4):
            cell.GetPointIds().SetId(index,first+index)
        cells.InsertNextCell(cell)
    mesh.SetPoints(points); mesh.SetPolys(cells)
    field = vtk.vtkDoubleArray(); field.SetName('known')
    field.SetNumberOfComponents(1 if component == 'scalar' else 3)
    repeats = 4 if association == 'point' else 1
    for level in range(2):
        for _ in range(repeats):
            if component == 'scalar':
                field.InsertNextValue(level)
            else:
                field.InsertNextTuple3(*((3,4,0) if level == 0 else (5,5,50**.5)))
    (mesh.GetPointData() if association == 'point' else mesh.GetCellData()).AddArray(field)
    path = tmp_path/'known.vtp'
    writer = vtk.vtkXMLPolyDataWriter(); writer.SetInputData(mesh); writer.SetFileName(str(path)); writer.Write()
    ref = {'asset_id':'known','revision':source_fingerprint(path)}
    scene = Scene([{'ref':ref,'path':str(path)}],default_spec([{'id':'known','ref':ref}]))
    session = WorkbenchSession(scene)
    limits = [0,1] if component == 'scalar' else [5,10] if component == 'magnitude' else [3,5]
    selected = {'name':'known','association':association}
    if component != 'scalar':
        selected['component'] = component
    expected = np.array([[68,1,84,255],[253,231,37,255]])
    try:
        source_mesh = scene.datasets['base-known']; pipeline = deepcopy(scene.spec['pipeline'])
        session.execute({'operation':'display','id':'base-known','view':0,'field':selected,
            'color':{'preset':'viridis','bands':2,'range':limits,'legend':False},'style':{'lighting':False}})
        session.execute({'operation':'camera','view':0,'direction':'+z'})
        actor = scene.actors[scene.spec['layers'][0]['id']]; mapper = actor.GetMapper(); lut = mapper.GetLookupTable()
        attributes = mapper.GetInput().GetPointData() if association == 'point' else mapper.GetInput().GetCellData()
        actual = attributes.GetArray('__vis_scalar')
        assert actual.GetRange() == pytest.approx(limits)
        assert mapper.GetScalarRange() == pytest.approx(limits) and mapper.GetScalarVisibility() == 1
        assert mapper.GetScalarModeAsString() == ('UsePointFieldData' if association == 'point' else 'UseCellFieldData')
        assert np.rint(np.array([lut.GetTableValue(index) for index in range(2)])*255).astype(int).tolist() == expected.tolist()
        mapped = vtk_to_numpy(lut.MapScalars(actual,vtk.VTK_COLOR_MODE_MAP_SCALARS,0))
        assert mapped.tolist() == np.repeat(expected,repeats,axis=0).tolist()
        assert scene.datasets['base-known'] is source_mesh and scene.spec['pipeline'] == pipeline
        rendered = tmp_path/'actual.png'; capture(scene,rendered,480,320)
        centers = []
        for x in (.5,1.9):
            renderer = scene.renderers[0]; renderer.SetWorldPoint(x,.5,0,1); renderer.WorldToDisplay()
            px,py,_ = renderer.GetDisplayPoint(); centers.append((round(px),319-round(py)))
        output = tmp_path/'fixed'; output.mkdir()
        exported = produce(scene.bindings,scene.snapshot()['spec'],{'format':'png','width':480,'height':320},output)[0]
        for image in (imageio.imread(rendered),imageio.imread(exported)):
            assert image.shape[:2] == (320,480)
            for index,(px,py) in enumerate(centers):
                patch = image[py-2:py+3,px-2:px+3,:3].astype(int)
                assert patch.shape == (5,5,3)
                assert np.abs(patch-expected[index,:3]).max() <= 2
    finally:
        scene.close()


def test_nonuniform_temporal_missing_field_and_frame_keep_null_and_restore_time(tmp_path):
    """非均匀时间中缺字段保留null、另一来源缺帧保留missing_frame，源与派生查询均恢复当前时间。"""
    from ai4e_viz.modules.visPhysField import Scene
    from ai4e_viz.modules.visPhysField.workbench import WorkbenchSession
    bindings = []; sources = []
    for identity,times in (('a',[0.,.4,2.7]),('b',[0.,2.7])):
        frames = []
        for index,value in enumerate(times):
            grid = vtk.vtkImageData(); grid.SetDimensions(4,4,4)
            field = vtk.vtkDoubleArray(); field.SetName('other' if identity == 'a' and value == .4 else 'temperature')
            scalar = (index+1)*10 if identity == 'a' else (index*2+1)*100
            for _ in range(grid.GetNumberOfPoints()):
                field.InsertNextValue(scalar)
            grid.GetPointData().AddArray(field)
            path = tmp_path/f'{identity}-{index}.vti'
            writer = vtk.vtkXMLImageDataWriter(); writer.SetInputData(grid); writer.SetFileName(str(path)); writer.Write()
            frames.append({'time':value,'path':str(path),'revision':source_fingerprint(path)})
        ref = {'asset_id':identity,'revision':frames[0]['revision']}
        bindings.append({'ref':ref,'path':frames[0]['path'],'frames':frames}); sources.append({'id':identity,'ref':ref})
    scene = Scene(bindings,default_spec(sources)); session = WorkbenchSession(scene)
    try:
        for identity in ('a','b'):
            session.execute({'operation':'object_create','id':'cut-'+identity,'input':'base-'+identity,
                'type':'slice','parameters':{'origin':[1.5,0,0],'normal':[1,0,0],'crinkle':False}})
        session.execute({'operation':'time','value':2.7})
        before = session.state(); current = deepcopy(before['snapshot']['spec'])
        for identity in ('a','cut-a'):
            result = session.query({'operation':'temporal','input':identity,'positions':[[1.5,1,1]]})
            assert result['chart']['headers'] == ['time','temperature']
            assert result['chart']['body'] == [[0.,10.],[.4,None],[2.7,30.]]
            assert result['rows'][1]['values'].get('temperature') is None
            assert session.scene.snapshot()['spec'] == current
            assert session.scene_revision == before['scene_revision'] and session.event_seq == before['event_seq']
        missing = session.query({'operation':'temporal','input':'cut-b','positions':[[1.5,1,1]]})
        assert missing['chart']['body'] == [[0.,100.],[.4,None],[2.7,300.]]
        row = missing['rows'][1]
        assert row['time'] == .4 and row['status'] == 'missing_frame'
        assert row['valid'] is False and row['values'] is None and row['fields'] is None
        assert scene.snapshot()['spec'] == current and scene.spec['time']['value'] == 2.7
        assert scene.datasets['a'].GetPointData().GetArray('temperature').GetRange() == (30,30)
        assert scene.datasets['b'].GetPointData().GetArray('temperature').GetRange() == (300,300)
    finally:
        scene.close()


def test_delete_preview_lists_probe_filter_and_object_seed_dependencies_without_mutation(formal_workspace):
    """完整删除预览列Probe、过滤链和对象种子面依赖，未确认不改事实，显式级联仅删除该依赖子图。"""
    from ai4e_viz.modules.visPhysField import Scene
    from ai4e_viz.modules.visPhysField.workbench import WorkbenchSession
    _,runtime,context,path = formal_workspace
    bound = runtime.context(context)
    scene = Scene(bound['bindings'],default_spec(bound['sources'])); session = WorkbenchSession(scene)
    try:
        mesh = scene.datasets['base-formal-grid']
        vectors = vtk.vtkDoubleArray(); vectors.SetName('velocity'); vectors.SetNumberOfComponents(3)
        for _ in range(mesh.GetNumberOfPoints()):
            vectors.InsertNextTuple3(1,.1,.1)
        mesh.GetPointData().AddArray(vectors)
        for identity,kind,parent,parameters in (
            ('slice','slice','base-formal-grid',{'origin':[1.5,0,0],'normal':[1,0,0],'crinkle':False}),
            ('contour','contour','slice',{'field':{'name':'temperature'},'values':[8]}),
            ('stream','streamline','base-formal-grid',{'field':{'name':'velocity'},'seed_type':'surface',
                'seed_surface':{'kind':'object','id':'slice'},'seeds':8,'length':1}),
            ('unrelated','clip','base-formal-grid',{'origin':[0,1,0],'normal':[0,1,0]})):
            session.execute({'operation':'object_create','id':identity,'type':kind,'input':parent,'parameters':parameters})
        session.execute({'operation':'probe_create','id':'probe','input':'slice','position':[1.5,1,1],'view':0})
        before = session.state(); actors = dict(scene.actors); datasets = dict(scene.datasets)
        original = path.read_bytes(); camera = scene.renderers[0].GetActiveCamera()
        for _ in range(2):
            preview = session.query({'operation':'delete_preview','id':'slice'})
            assert {item['id'] for item in preview['affected']} == {'slice','contour','probe','stream'}
            assert session.state() == before and scene.actors == actors and scene.datasets == datasets
            assert scene.renderers[0].GetActiveCamera() is camera
        # 取消预览没有新的后端写入；无级联确认的实际删除也必须原子拒绝。
        with pytest.raises(ValueError,match='dependent_objects_require_confirmation'):
            session.execute({'operation':'object_delete','id':'slice'})
        assert session.state() == before
        session.execute({'operation':'object_delete','id':'slice','cascade':True})
        assert {node['id'] for node in scene.spec['pipeline']} == {'base-formal-grid','unrelated'}
        assert scene.spec['probes'] == [] and path.read_bytes() == original
        assert scene.renderers[0].GetActiveCamera() is camera
    finally:
        scene.close()
