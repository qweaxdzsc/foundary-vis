"""独立入口的真实网格导入、Trame会话、配置保存及裁剪范围验收。"""
import sys
from pathlib import Path
import pytest
import vtk
import csv
import json
import math
from fastapi.testclient import TestClient
from ai4e_viz.modules.dataAssets import source_fingerprint
from ai4e_viz.service.api import app
from ai4e_viz.service.runtime import Runtime
from ai4e_viz.modules.visPhysField import default_spec


def test_export_response_declares_object_progress_and_preserves_manifest_fields(workspace):
    """HTTP清单保持已有进度对象和历史额外字段，生成类型不再误报number。"""
    from ai4e_viz.modules.visIO import export_root
    client,context,_ = workspace
    saved = client.post('/api/visualizations',json={'context_id':context,'name':'输出契约',
        'spec':default_spec(app.state.runtime.context(context)['sources']),'request_id':'export-contract'}).json()
    identity = saved['visualization_id']
    record = {'export_id':'contract-job','visualization_id':identity,'revision':saved['revision'],
              'content_hash':saved['content_hash'],'status':'running','format':'png_sequence','files':[],
              'progress':{'completed':1,'total':3,'legacy_progress_note':'保留'},'legacy_note':'保留'}
    root = export_root(app.state.runtime.context(context)['scope'],identity,record['export_id'])
    root.mkdir(parents=True)
    (root/'manifest.json').write_text(json.dumps(record))
    response = client.get(f'/api/visualizations/{identity}/exports/contract-job',params={'context_id':context})
    assert response.status_code == 200,response.text
    assert response.json() == record
    assert 'error' not in response.json()
    schema = app.openapi()
    assert schema['components']['schemas']['ExportProgress']['properties']['completed']['type'] == 'integer'
    assert schema['components']['schemas']['ExportJob']['properties']['progress']['anyOf'][0]['$ref'].endswith('/ExportProgress')


@pytest.mark.parametrize('same_physical_root',[False,True])
@pytest.mark.parametrize('resource',['status','file','cancel'])
def test_export_download_requires_own_context_scope(workspace,tmp_path,same_physical_root,resource):
    """真实CSV下载限定项目任务；同物理根的另一个授权context同样不能越权读清单或文件。"""
    import time
    import hashlib
    client,context,_ = workspace
    runtime = app.state.runtime
    saved_response = client.post('/api/visualizations',json={'context_id':context,'name':'下载范围',
        'spec':default_spec(runtime.context(context)['sources']),'request_id':'download-scope'})
    assert saved_response.status_code == 201,saved_response.text
    saved = saved_response.json(); identity = saved['visualization_id']
    response = client.post(f'/api/visualizations/{identity}/exports',json={'context_id':context,
        'revision':saved['revision'],'options':{'format':'csv','input':'grid','positions':[[1,1,1]]}})
    assert response.status_code == 202,response.text
    base = f'/api/visualizations/{identity}/exports/{response.json()["export_id"]}'
    for _ in range(100):
        status = client.get(base,params={'context_id':context})
        assert status.status_code == 200,status.text
        if status.json()['status'] != 'running':
            break
        time.sleep(.05)
    manifest = status.json()
    assert manifest['status'] == 'succeeded',manifest
    file = manifest['files'][0]
    downloaded = client.get(base+'/files/'+file['name'],params={'context_id':context})
    assert downloaded.status_code == 200,downloaded.text
    assert len(downloaded.content) == file['size']
    assert hashlib.sha256(downloaded.content).hexdigest() == file['sha256']
    assert b'pressure' in downloaded.content and b'21.0' in downloaded.content
    # 可信服务可以给不同任务注入同一底层卷，业务归属仍以项目任务核验。
    original = runtime.context(context)['scope']
    foreign = runtime.register({'scope':{**original,'scope_id':'other:task','project_id':'other',
        'task_id':'task','root':original['root'] if same_physical_root else str(tmp_path/'foreign')},
        'sources':[],'bindings':[]})['context_id']
    suffix = '' if resource == 'status' else '/files/'+file['name']
    denied = (client.post(base+'/cancel',json={'context_id':foreign}) if resource == 'cancel'
              else client.get(base+suffix,params={'context_id':foreign}))
    assert denied.status_code in (403,404,422),denied.text
    assert downloaded.content != denied.content
    own = client.get(base,params={'context_id':context})
    assert own.status_code == 200 and own.json() == manifest
    assert client.get(base+'/files/'+file['name'],params={'context_id':context}).content == downloaded.content


@pytest.mark.parametrize('status',['running','failed','canceled','succeeded'])
def test_export_download_rejects_uncommitted_files_and_forged_names(workspace,status):
    """HTTP只下载成功清单内文件；真实磁盘上的半成品、旁路文件和伪造名称均不能下载。"""
    from ai4e_viz.modules.visIO import export_root
    client,context,_ = workspace
    saved = client.post('/api/visualizations',json={'context_id':context,'name':'提交门禁',
        'spec':default_spec(app.state.runtime.context(context)['sources']),'request_id':'commit-gate'}).json()
    identity = saved['visualization_id']; export_id = 'commit-gate'
    root = export_root(app.state.runtime.context(context)['scope'],identity,export_id)
    root.mkdir(parents=True)
    (root/'result.csv').write_bytes(b'private-output')
    (root/'unlisted.csv').write_bytes(b'unlisted-output')
    manifest = {'export_id':export_id,'visualization_id':identity,'revision':saved['revision'],
        'content_hash':saved['content_hash'],'status':status,'format':'csv',
        'files':[{'name':'result.csv','size':14,'sha256':'fixture'}]}
    (root/'manifest.json').write_text(json.dumps(manifest))
    base = f'/api/visualizations/{identity}/exports/{export_id}/files/'
    for name in ('unlisted.csv','manifest.json','does-not-exist.csv'):
        response = client.get(base+name,params={'context_id':context})
        assert response.status_code == 422,response.text
        assert response.json()['detail'] == 'export_file_not_committed'
    response = client.get(base+'result.csv',params={'context_id':context})
    if status == 'succeeded':
        assert response.status_code == 200 and response.content == b'private-output'
    else:
        assert response.status_code == 422,response.text
        assert response.json()['detail'] == 'export_file_not_committed'


def test_recorded_browser_plane_rays_rejected_then_normalized_replayed(workspace,monkeypatch):
    """原62条浏览器typed-array对象先在IPC前拒绝，规范化同一坐标后真实重放成功。"""
    client,context,_ = workspace
    records = json.loads((Path(__file__).parent/'fixtures/plane_drag_browser_rays.json').read_text())
    assert len(records) == 62
    assert {record['handle'] for record in records} == {'axis_x','axis_y','axis_z','rotate_x','rotate_y','rotate_z'}
    spec = default_spec(app.state.runtime.context(context)['sources'])
    session = client.post('/api/phys/sessions',json={'context_id':context,'spec':spec}).json()['session_id']
    base = '/api/phys/sessions/'+session
    manager = app.state.runtime.sessions; original = manager.command; calls = []

    def counted(*args,**kwargs):
        """记录是否抵达真实worker，错误JSON不能消耗场景计算。"""
        calls.append(args[-1]); return original(*args,**kwargs)

    monkeypatch.setattr(manager,'command',counted)
    try:
        for index,record in enumerate(records):
            command = {'operation':'plane_drag','input':'base-grid','view':0,**record}
            response = client.post(base+'/commands',json={'context_id':context,'protocol_version':2,
                'request_id':f'bad-drag-{index}','command':command})
            assert response.status_code == 422,response.text
            assert 'list_type' in response.text and '"code":"0"' not in response.text
        assert calls == []
        unchanged = client.get(base,params={'context_id':context}).json()
        rejected = client.post(base+'/commands',json={'context_id':context,'protocol_version':2,
            'request_id':'no-active-plane','command':{'operation':'plane_drag','input':'base-grid','view':0,
            'origin':[0,0,0],'normal':[1,0,0],'handle':'axis_x',
            'start':[[0,0,10],[0,0,-10]],'end':[[1,0,10],[1,0,-10]]}})
        assert rejected.status_code == 422,rejected.text
        assert rejected.json()['error']['code'] == 'plane_drag_requires_active_slice_or_clip_preview'
        assert client.get(base,params={'context_id':context}).json() == unchanged
        preview = client.post(base+'/commands',json={'context_id':context,'protocol_version':2,
            'request_id':'active-slice-preview','command':{'operation':'preview_update','kind':'slice',
            'input':'base-grid','view':0,'parameters':{'origin':records[0]['origin'],'normal':records[0]['normal']}}})
        assert preview.status_code == 200,preview.text
        before = client.get(base,params={'context_id':context}).json()
        for index,record in enumerate(records):
            normalized = {**record,**{name:[[point[str(component)] for component in range(3)] for point in record[name]] for name in ('start','end')}}
            command = {'operation':'plane_drag','input':'base-grid','view':0,**normalized}
            response = client.post(base+'/commands',json={'context_id':context,'protocol_version':2,
                'request_id':f'drag-{index}','command':command})
            assert response.status_code == 200,response.text
            value = response.json()
            assert 'error' not in value and len(value['result']['origin']) == len(value['result']['normal']) == 3
            assert all(math.isfinite(number) for number in value['result']['origin']+value['result']['normal'])
            assert value['scene_revision'] == before['scene_revision']
        after = client.get(base,params={'context_id':context}).json()
        assert after['snapshot']['spec'] == before['snapshot']['spec']
        assert after['presentation_revision'] == before['presentation_revision']+62
    finally:
        assert client.delete(base,params={'context_id':context}).status_code == 200


def test_server_pvd_open_temporal_chart_and_csv(workspace,tmp_path):
    """原位打开已支持PVD时序，快照种子面用当前帧，时间曲线与CSV逐值一致。"""
    client,context,path = workspace
    mesh = vtk.vtkImageData(); mesh.SetDimensions(4,4,4)
    field = vtk.vtkDoubleArray(); field.SetName('pressure')
    for index in range(64): field.InsertNextValue(index+100)
    mesh.GetPointData().AddArray(field)
    second = path.with_name('second.vti')
    writer = vtk.vtkXMLImageDataWriter(); writer.SetInputData(mesh); writer.SetFileName(str(second)); writer.Write()
    series = path.with_name('series.pvd')
    series.write_text('<VTKFile type="Collection"><Collection>'
                      '<DataSet timestep="0" file="grid.vti"/>'
                      '<DataSet timestep="1" file="second.vti"/>'
                      '</Collection></VTKFile>')
    session = client.post('/api/phys/sessions',json={'context_id':context}).json()['session_id']
    base = '/api/phys/sessions/'+session
    try:
        opened = client.post(base+'/files',json={'context_id':context,'root_id':'jobs','path':'series.pvd'})
        assert opened.status_code == 200,opened.text
        snapshot = opened.json(); assert snapshot['times'] == [0,1]
        identity = snapshot['spec']['sources'][0]['id']
        query = {'operation':'temporal','input':identity,'positions':[[1,1,1]]}
        result = client.post(base+'/queries',json={'context_id':context,'query':query})
        assert result.status_code == 200,result.text
        data = result.json()
        assert data['chart'] == {'headers':['time','pressure'],'body':[[0,21],[1,121]]}
        assert data['chart']['body'] == [[row['time'],row['values']['pressure'][0]] for row in data['rows']]
        invalid = client.post(base+'/queries',json={'context_id':context,'query':{**query,'positions':[[20,20,20]]}}).json()
        assert invalid['chart']['body'] == [[0,None],[1,None]]
        from ai4e_viz.modules.visPhysField.producer import produce
        output = tmp_path/'csv-output'; output.mkdir()
        files = produce(app.state.runtime.context(context)['bindings'],snapshot['spec'],
                        {'format':'csv',**query},output)
        with files[0].open() as stream:
            exported = list(csv.DictReader(stream))
        assert [float(row['time']) for row in exported] == [0,1]
        assert [float(row['point:pressure']) for row in exported] == [21,121]
        assert series.exists() and path.exists() and second.exists()
    finally:
        assert client.delete(base,params={'context_id':context}).status_code == 200


@pytest.fixture
def workspace(tmp_path):
    """用临时真实网格及独立运行时隔离测试，避免写演示数据。"""
    path=tmp_path/'grid.vti'
    mesh=vtk.vtkImageData()
    mesh.SetDimensions(4,4,4)
    field=vtk.vtkDoubleArray()
    field.SetName('pressure')
    for i in range(64):
        field.InsertNextValue(i)
    mesh.GetPointData().AddArray(field)
    writer=vtk.vtkXMLImageDataWriter()
    writer.SetInputData(mesh)
    writer.SetFileName(str(path))
    writer.Write()
    app.state.runtime=Runtime()
    ref={'asset_id':'grid','revision':source_fingerprint(path)}
    context=app.state.runtime.register({'username':'zhangsan','scope':{'scope_id':'p:t','project_id':'p','task_id':'t','root':str(tmp_path/'visualizations'),'writable':True},'sources':[{'id':'grid','ref':ref}],'bindings':[{'ref':ref,'path':str(path)}],'file_roots':{'jobs':{'name':'作业结果','path':str(tmp_path)}}})
    app.state.default_context_id=context['context_id']
    with TestClient(app) as client:
        yield client,context['context_id'],path


def test_only_physical_entry_and_api_are_published(workspace):
    """独立后端不加载平台模块，误连前端路径明确503且不返回旧壳。"""
    client,context,_=workspace
    for path in ['/', '/workspace', '/workspace/', '/workspace/bootstrap.js', '/workspace/nested/result']:
        response = client.get(path)
        assert response.status_code == 503
        assert response.json()['error']['code'] == 'frontend_not_served'
        assert '<html' not in response.text.lower()
    assert client.get('/api/bootstrap').json()=={'context_id':context}
    assert client.get('/api/health').json()['ok']
    for path in ['/api/reports','/api/recommendations','/api/catalog','/api/geometry']:
        assert client.get(path).status_code==404
    assert not any(name.startswith(('ai4e_viz.modules.report','ai4e_viz.modules.automation','ai4e_viz.modules.MCP')) for name in sys.modules)
    summary=client.get('/api/contexts/'+context).json()
    assert 'path' not in str(summary)


def test_upload_append_save_and_read_actual_session(workspace):
    """真实上传文件加入工作进程后，保存和读回必须保留两份来源与着色配置。"""
    client,context,path=workspace
    response=client.post('/api/phys/sessions',json={'context_id':context,'spec':default_spec(app.state.runtime.context(context)['sources'])})
    assert response.status_code==200,response.text
    session=response.json()['session_id']
    base='/api/phys/sessions/'+session
    upload=client.post('/api/artifacts',files={'files':('uploaded.vti',path.read_bytes(),'application/octet-stream')})
    assert upload.status_code==201,upload.text
    item=upload.json()['items'][0]['artifact']
    assert 'file_path' not in item
    assert client.post(base+'/sources',json={'context_id':context,'asset_id':item['artifact_id']}).status_code==200
    result=client.post(base+'/commands',json={'context_id':context,'command':{'operation':'snapshot'}})
    spec=result.json()['spec']
    assert len(spec['sources'])==2
    saved=client.post('/api/visualizations',json={'context_id':context,'name':'独立测试','spec':spec,'request_id':'standalone-test'})
    assert saved.status_code==201,saved.text
    identity=saved.json()['visualization_id']
    restored=client.get('/api/visualizations/'+identity,params={'context_id':context})
    assert restored.json()['spec']==spec
    assert client.delete(base,params={'context_id':context}).status_code==200
    rejected=client.post('/api/artifacts',files={'files':('bad.bin',b'not supported')})
    assert rejected.status_code==422


def test_empty_workspace_server_file_and_saved_revision(workspace):
    """空启动、原路径打开、失败保留与保存重开在真实工作进程中串联验收。"""
    client,context,path=workspace
    before=path.read_bytes()
    uploaded_before=client.get('/api/artifacts').json()
    session=client.post('/api/phys/sessions',json={'context_id':context}).json()
    assert session['snapshot']['spec']['sources']==[]
    assert session['snapshot']['spec']['pipeline']==[]
    base='/api/phys/sessions/'+session['session_id']
    listing=client.get('/api/server-files',params={'context_id':context}).json()
    assert listing['roots']==[{'text':'作业结果','value':'jobs'}]
    assert {'name':'grid.vti','path':'grid.vti','directory':False} in listing['items']
    assert str(path.parent) not in str(listing)
    opened=client.post(base+'/files',json={'context_id':context,'root_id':'jobs','path':'grid.vti'})
    assert opened.status_code==200,opened.text
    spec=opened.json()['spec']
    assert len(spec['sources'])==1 and spec['sources'][0]['name']=='grid.vti'
    binding=app.state.runtime.context(context)['bindings'][-1]
    assert binding['path']==str(path)
    assert path.read_bytes()==before
    assert client.get('/api/artifacts').json()==uploaded_before
    # 损坏或越界文件不能替换已有场景和已发布绑定。
    bad=path.with_name('broken.vti');bad.write_text('broken mesh')
    path.with_name('broken.vtm').write_text('<broken')
    for name in ['broken.vti','broken.vtm','../grid.vti',str(path),'gone.vti']:
        result=client.post(base+'/files',json={'context_id':context,'root_id':'jobs','path':name})
        assert result.status_code in (404,422),result.text
        actual=client.post(base+'/commands',json={'context_id':context,'command':{'operation':'snapshot'}}).json()['spec']
        assert actual==spec
        assert app.state.runtime.context(context)['bindings'][-1]==binding
    assert client.post(base+'/files',json={'context_id':'wrong','root_id':'jobs','path':'grid.vti'}).status_code==422
    assert client.post(base+'/files',json={'context_id':context,'root_id':'jobs','path':'grid.vti','block':True}).status_code==422
    saved=client.post('/api/visualizations',json={'context_id':context,'name':'服务器结果','spec':spec,'request_id':'server-result'})
    assert saved.status_code==201,saved.text
    identity=saved.json()['visualization_id']
    restored=client.get('/api/visualizations/'+identity,params={'context_id':context}).json()['spec']
    assert restored==spec
    # 任务级单人编辑锁要求旧会话释放或关闭后，新会话才能继续写入重开配置。
    assert client.delete(base,params={'context_id':context}).status_code==200
    other=client.post('/api/phys/sessions',json={'context_id':context}).json()
    assert other['snapshot']['spec']['sources']==[]
    other_base='/api/phys/sessions/'+other['session_id']
    reopened=client.post(other_base+'/commands',json={'context_id':context,'command':{'operation':'apply','spec':restored}})
    assert reopened.status_code==200,reopened.text
    assert reopened.json()['spec']==spec
    assert client.delete(other_base,params={'context_id':context}).status_code==200


def test_examples_are_explicit_and_unknown_context_is_rejected(workspace):
    """案例必须手动选择；新工作区不加载案例，错误身份不能打开数据。"""
    client,context,_=workspace
    assert client.get('/api/examples',params={'context_id':'wrong'}).status_code==422
    assert client.get('/api/server-files',params={'context_id':'wrong'}).status_code==422
    examples=client.get('/api/examples',params={'context_id':context}).json()['items']
    assert [(e['id'],e['name'],e['category']) for e in examples[:2]]==[
        ('blunt-fin-flow','三维翼片外流场（Blunt Fin）','mesh'),
        ('turbine-blade','涡轮叶片','mesh'),
    ]
    assert {e['category'] for e in examples}=={'mesh','transient','model3d','pointcloud','tensor','table','chart','image','video','text'}
    session=client.post('/api/phys/sessions',json={'context_id':context}).json()
    assert session['snapshot']['spec']['sources']==[]
    base='/api/phys/sessions/'+session['session_id']
    assert client.post(base+'/examples',json={'context_id':context,'example_id':'../outside'}).status_code==422
    result=client.post(base+'/examples',json={'context_id':context,'example_id':'turbine-blade'})
    assert result.status_code==200,result.text
    assert len(result.json()['spec']['sources'])==1
    assert result.json()['spec']['sources'][0]['name']=='涡轮叶片'
    assert result.json()['datasets'][result.json()['spec']['sources'][0]['id']]['points']==30720
    flow=client.post(base+'/examples',json={'context_id':context,'example_id':'blunt-fin-flow'})
    assert flow.status_code==200,flow.text
    source=next(item for item in flow.json()['spec']['sources'] if item['name']=='三维翼片外流场（Blunt Fin）')
    mesh=flow.json()['datasets'][source['id']]
    assert (mesh['points'],mesh['cells'])==(40960,37479)
    client.delete(base,params={'context_id':context})


def test_https_entry_and_authenticated_trame_wss(tmp_path):
    """临时可信证书验证真实HTTPS和Trame二进制WSS，不使用忽略证书校验。"""
    import asyncio
    import json
    import os
    import socket
    import ssl
    import subprocess
    import time

    import httpx
    import msgpack
    from websockets.asyncio.client import connect
    from wslink.chunking import UnChunker, generate_chunks

    cert, key = tmp_path / 'cert.pem', tmp_path / 'key.pem'
    subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
                    '-subj', '/CN=localhost', '-addext', 'subjectAltName=DNS:localhost,IP:127.0.0.1',
                    '-keyout', str(key), '-out', str(cert)], check=True, capture_output=True)
    key.chmod(0o600)
    context_file = tmp_path / 'context.json'
    context_file.write_text(json.dumps({'username': 'tls-test', 'sources': [], 'bindings': [],
        'file_roots': {}, 'scope': {'scope_id': 'tls-test', 'project_id': 'tls-test', 'task_id': 'tls-test',
                                  'root': str(tmp_path / 'saved'), 'writable': True}}))
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    # 独立进程只使用源码和临时数据，不更新本机安装或现有服务。
    environment = {**os.environ, 'PYTHONPATH': str(Path(__file__).resolve().parents[1] / 'src')}
    runtime_root = tmp_path / 'runtime'
    environment.update(AI4E_VIS_RUNTIME_DIR=str(runtime_root), QODER_ASSET_DB=str(runtime_root / 'assets.sqlite3'),
                       QODER_SPEC_DB=str(runtime_root / 'spec.sqlite3'), QODER_REPORT_DB=str(runtime_root / 'report.sqlite3'),
                       QODER_UPLOAD_DIR=str(runtime_root / 'uploads'))
    log_path = tmp_path / 'tls-service.log'
    trust = ssl.create_default_context(cafile=str(cert))
    with log_path.open('w') as log:
        process = subprocess.Popen([sys.executable, '-P', '-m', 'ai4e_viz', '--host', '127.0.0.1',
            '--port', str(port), '--runtime-root', str(runtime_root), '--context', str(context_file),
            '--ssl-certfile', str(cert), '--ssl-keyfile', str(key)], env=environment, stdout=log,
            stderr=subprocess.STDOUT)
    try:
        with httpx.Client(base_url=f'https://127.0.0.1:{port}', verify=trust, trust_env=False, timeout=30) as client:
            for _ in range(200):
                assert process.poll() is None, log_path.read_text()
                try:
                    health = client.get('/api/health')
                    break
                except httpx.ConnectError:
                    time.sleep(0.05)
            else:
                pytest.fail('HTTPS启动超时：' + log_path.read_text())
            assert health.status_code == 200 and health.json()['ok']
            for path in ['/workspace/', '/workspace/bootstrap.js']:
                response = client.get(path)
                assert response.status_code == 503
                assert response.json()['error']['code'] == 'frontend_not_served'
            context = client.get('/api/bootstrap').json()['context_id']
            session_response = client.post('/api/phys/sessions', json={'context_id': context})
            assert session_response.status_code == 200, session_response.text
            session = session_response.json()

            async def authenticate():
                """使用正式会话密钥完成wslink hello，验证WSS双向二进制传输。"""
                url = f'wss://127.0.0.1:{port}/api/phys/view/{context}/{session["session_id"]}/ws'
                async with connect(url, ssl=trust, proxy=None, open_timeout=10, max_size=None) as websocket:
                    message = msgpack.packb({'wslink': '1.0', 'id': 'system:c0:0', 'method': 'wslink.hello',
                                            'args': [{'secret': session['secret']}]}, use_bin_type=True)
                    for chunk in generate_chunks(message, 0):
                        await websocket.send(chunk)
                    chunks = UnChunker()
                    for _ in range(20):
                        reply = chunks.process_chunk(await asyncio.wait_for(websocket.recv(), timeout=10))
                        if reply is not None and reply.get('id') == 'system:c0:0':
                            assert reply['result']['clientID'].startswith('c')
                            return
                    pytest.fail('WSS未返回Trame认证结果')

            try:
                asyncio.run(authenticate())
            finally:
                assert client.delete('/api/phys/sessions/' + session['session_id'],
                                     params={'context_id': context}).status_code == 200
        assert 'API入口：https://' in log_path.read_text()
    finally:
        process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


def test_react_unified_contract_and_mode_idempotency(workspace):
    """新接口读真实worker；旧E13兼容，v2修订与按窗模式幂等。"""
    client, context, _ = workspace
    created = client.post('/api/phys/sessions', json={'context_id': context, 'spec': default_spec(app.state.runtime.context(context)['sources'])})
    assert created.status_code == 200, created.text
    base = '/api/phys/sessions/' + created.json()['session_id']
    before = client.get(base, params={'context_id': context}).json()
    assert before['scene_revision'] == 0
    query = client.post(base+'/queries', json={'context_id': context, 'query': {'operation': 'object_defaults', 'input': 'base-grid', 'type': 'slice'}})
    assert query.status_code == 200 and query.json()['parameters']['normal'] == [1,0,0]
    v2 = {'context_id': context, 'protocol_version': 2, 'request_id': 'rename-1', 'expected_scene_revision': 0,
          'command': {'operation': 'object_rename', 'id': 'base-grid', 'name': '云图'}}
    response = client.post(base+'/commands', json=v2)
    assert response.status_code == 200, response.text
    assert response.json()['scene_revision'] == 1
    assert client.post(base+'/commands', json=v2).json() == response.json()
    stale = client.post(base+'/commands', json={**v2, 'request_id': 'rename-2'})
    assert stale.status_code == 409 and stale.json()['error']['code'] == 'scene_revision_conflict'
    bad = client.post(base+'/commands', json={**v2, 'command': {**v2['command'], 'typo': 'rejected'}})
    assert bad.status_code == 422
    mode = {'context_id': context, 'view_id': 0, 'mode': 'remote'}
    first = client.post(base+'/render-connections', json=mode)
    second = client.post(base+'/render-connections', json=mode)
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert first.json()['revision'] == 2
    assert client.get(base, params={'context_id': context}).json()['snapshot']['spec']['views'][0]['renderer'] == 'remote'
    # 无效视图/越权请求不发连接资料，也不更改配置。
    forbidden = client.post(base+'/render-connections', json={**mode, 'context_id': 'other'})
    assert forbidden.status_code in (403,422)
    missing = client.post(base+'/render-connections', json={**mode, 'view_id': 9})
    assert missing.status_code == 422 and 'secret' not in missing.json()
    actual = client.get(base, params={'context_id': context}).json()
    assert actual['scene_revision'] == 2
    with client.websocket_connect(base+'/events?context_id='+context) as websocket:
        message = websocket.receive_json()
        assert message['type'] == 'state_changed'
        assert message['scene_revision'] == 2
    assert client.delete(base, params={'context_id': context}).status_code == 200


def test_concurrent_http_commands_with_same_revision_commit_once(workspace):
    """同一真实worker的两个并发HTTP写入竞争同修订，仅一个成功且失败请求不进入完成缓存。"""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    client,context,_ = workspace
    created = client.post('/api/phys/sessions',json={'context_id':context,
        'spec':default_spec(app.state.runtime.context(context)['sources'])})
    assert created.status_code == 200,created.text
    base = '/api/phys/sessions/'+created.json()['session_id']
    barrier = Barrier(2)

    def submit(index):
        """用同步屏障让两个HTTP请求同时进入服务，而非顺序模拟冲突。"""
        barrier.wait(timeout=5)
        payload = {'context_id':context,'protocol_version':2,'request_id':f'concurrent-{index}',
                   'expected_scene_revision':0,'command':{'operation':'object_rename','id':'base-grid','name':f'并发名称{index}'}}
        return index,client.post(base+'/commands',json=payload)

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(submit,index) for index in range(2)]
            responses = [future.result(timeout=10) for future in futures]
        assert sorted(response.status_code for _,response in responses) == [200,409]
        winner = next(index for index,response in responses if response.status_code == 200)
        loser = next(index for index,response in responses if response.status_code == 409)
        conflict = next(response for _,response in responses if response.status_code == 409)
        assert conflict.json()['error']['code'] == 'scene_revision_conflict'
        state = client.get(base,params={'context_id':context}).json()
        assert state['scene_revision'] == state['event_seq'] == 1 and state['presentation_revision'] == 0
        assert next(node for node in state['snapshot']['spec']['pipeline'] if node['id'] == 'base-grid')['name'] == f'并发名称{winner}'
        for index,status in ((winner,'completed'),(loser,'unknown')):
            response = client.post(base+'/queries',json={'context_id':context,
                'query':{'operation':'request_status','request_id':f'concurrent-{index}'}})
            assert response.status_code == 200 and response.json()['status'] == status
    finally:
        assert client.delete(base,params={'context_id':context}).status_code == 200


def test_event_reconnect_notifies_latest_revision_and_snapshot(workspace):
    """通知连接断开期间真实修改科学与相机，重连首通知及随后权威快照含最新seq和事实。"""
    client,context,_ = workspace
    created = client.post('/api/phys/sessions',json={'context_id':context,
        'spec':default_spec(app.state.runtime.context(context)['sources'])})
    assert created.status_code == 200,created.text
    base = '/api/phys/sessions/'+created.json()['session_id']
    try:
        initial = client.get(base,params={'context_id':context}).json()
        with client.websocket_connect(base+'/events?context_id='+context) as socket:
            first = socket.receive_json()
            assert first == {'type':'state_changed','event_seq':0,'scene_revision':0,'presentation_revision':0}
        for index,command in enumerate(({'operation':'object_rename','id':'base-grid','name':'断线期间的新名称'},
                                         {'operation':'camera','view':0,'direction':'+x'})):
            response = client.post(base+'/commands',json={'context_id':context,'protocol_version':2,
                'request_id':f'while-disconnected-{index}','expected_scene_revision':index,'command':command})
            assert response.status_code == 200,response.text
        latest = response.json()
        assert latest['event_seq'] == 2 and latest['scene_revision'] == latest['presentation_revision'] == 1
        with client.websocket_connect(base+'/events?context_id='+context) as socket:
            reconnected = socket.receive_json()
            assert reconnected == {'type':'state_changed','event_seq':2,'scene_revision':1,'presentation_revision':1}
            restored = client.get(base,params={'context_id':context})
            assert restored.status_code == 200,restored.text
            state = restored.json()
            assert state['event_seq'] == reconnected['event_seq']
            assert state['scene_revision'] == reconnected['scene_revision']
            assert state['presentation_revision'] == reconnected['presentation_revision']
            assert next(node for node in state['snapshot']['spec']['pipeline'] if node['id'] == 'base-grid')['name'] == '断线期间的新名称'
            assert state['snapshot']['spec']['views'][0]['camera'] == latest['snapshot']['spec']['views'][0]['camera']
            assert state['snapshot']['spec']['views'][0]['camera'] != initial['snapshot']['spec']['views'][0]['camera']
    finally:
        assert client.delete(base,params={'context_id':context}).status_code == 200
