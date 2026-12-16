"""宿主动态授权的HTTP/WS边界；身份服务替身不冒充线上Control验收。"""
import time
import json
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from ai4e_viz.service.api import app
from ai4e_viz.service.runtime import Runtime


@pytest.fixture
def connected(tmp_path, monkeypatch):
    """只在隔离运行根启用宿主认证，不接触8094或真实资产。"""
    from ai4e_viz.modules.dataAssets import access
    monkeypatch.setenv('AI4E_VIS_CONTROL_URL', 'https://control.example/api/v1')
    monkeypatch.setenv('AI4E_VIS_PUBLIC_ORIGIN', 'https://studio.example')
    monkeypatch.setenv('AI4E_VIS_ACCESS_ROOT', str(tmp_path/'saved'))
    # 与Compute同一布局：作业根/项目/任务；独立站全局目录不得进入宿主授权。
    monkeypatch.setenv('AI4E_VIS_FILE_ROOT', str(tmp_path))
    monkeypatch.delenv('AI4E_VIS_RUNS_ROOT', raising=False)
    monkeypatch.setenv('AI4E_VIS_WORK_ROOT', str(tmp_path/'work'))
    for task in ('t', 'other'):
        (tmp_path/'work/runs/id/p'/task).mkdir(parents=True)
    monkeypatch.setenv('QODER_ASSET_DB', str(tmp_path/'db.sqlite3'))
    monkeypatch.setenv('AI4E_VIS_AUTH_RECHECK_SECONDS', '.02')

    async def identity(headers, project_id, task_id):
        """模拟Control明确允许与拒绝，不接受body用户或目录声明。"""
        cookie = headers.get('cookie', '')
        if not cookie or 'loggedout' in cookie:
            raise access.AccessDenied(401, 'vis_login_required')
        if project_id == 'forbidden':
            raise access.AccessDenied(403, 'vis_project_forbidden')
        return {'user_id': 'bob' if 'bob' in cookie else 'alice', 'writable': 'readonly' not in cookie}

    monkeypatch.setattr(access, 'verify_control', identity)
    old = app.state.runtime
    app.state.runtime = Runtime()
    with TestClient(app, base_url='https://studio.example') as client:
        client.headers.update({'cookie':'login=alice; foundry_control_csrf_token=csrf', 'X-CSRF-Token':'csrf', 'origin':'https://studio.example'})
        yield client, app.state.runtime
    app.state.runtime = old


def grant(client, **extra):
    """申请真实VIS授权记录，身份只能从验证适配返回。"""
    return client.post('/api/access-contexts', json={'project_id':'p','task_id':'t',**extra})


def test_generated_context_and_identity_binding(connected):
    """服务端生成上下文，拒绝伪造字段与跨用户复用。"""
    client, runtime = connected
    result = grant(client)
    assert result.status_code == 201, result.text
    assert result.json()['target']['file_sources_configured'] is True
    cid = result.json()['context_id']
    assert len(cid) == 64
    assert runtime.context(cid)['username'] == 'alice'
    assert client.get('/api/contexts/'+cid).status_code == 200
    assert grant(client, username='admin', file_roots={'root':'/'}).status_code == 422
    client.headers['cookie'] = 'login=bob; foundry_control_csrf_token=csrf'
    assert client.get('/api/contexts/'+cid).status_code == 403
    assert grant(client, context_id=cid).status_code == 403


def test_no_standalone_bypass_and_all_api_contexts_checked(connected):
    """动态生产模式不允许旧bootstrap、无context上传或可信登记旁路。"""
    client, runtime = connected
    assert client.get('/api/bootstrap').status_code == 403
    assert client.get('/api/artifacts').status_code == 401
    assert client.post('/api/artifacts', files={'files':('x.vtu',b'bad')}).status_code == 401
    cid = grant(client).json()['context_id']
    assert grant(client, project_id='forbidden').status_code == 403
    assert client.get('/api/artifacts', headers={'X-VIS-Context':cid}).status_code == 200
    assert client.get('/api/contexts/'+cid, headers={'X-VIS-Context':'different'}).status_code == 403
    response = client.get('/api/contexts/'+cid, headers={'X-CSRF-Token':'wrong'})
    assert response.status_code == 403
    client.headers['cookie'] = 'loggedout=yes; foundry_control_csrf_token=csrf'
    assert client.get('/api/contexts/'+cid).status_code == 401


def test_context_revocation_expiry_and_restart(connected, monkeypatch):
    """持久授权可回读；撤销或过期后HTTP及已有WS均关闭。"""
    client, runtime = connected
    cid = grant(client).json()['context_id']
    fresh = Runtime()
    assert fresh.context(cid)['username'] == 'alice'
    fresh.shutdown()
    # 不创建科学worker，事件通道用最小监督替身验证鉴权生命周期。
    monkeypatch.setattr(runtime.sessions, 'get', lambda *_: {})
    monkeypatch.setattr(runtime.sessions, 'command', lambda *_: {'event_seq':0,'scene_revision':0,'presentation_revision':0})
    with client.websocket_connect('/api/phys/sessions/fake/events?context_id='+cid, headers={'origin':'https://studio.example'}) as ws:
        assert ws.receive_json()['type'] == 'state_changed'
        revoked = client.delete('/api/access-contexts/'+cid)
        assert revoked.status_code == 204
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()
    assert client.get('/api/contexts/'+cid).status_code == 403
    cid2 = grant(client).json()['context_id']
    from ai4e_viz.modules.dataAssets.repository import save_access_context, get_access_context
    record = get_access_context(cid2); record['expires_at']=time.time()-1
    save_access_context(record)
    assert client.get('/api/contexts/'+cid2).status_code == 403


def test_ws_origin_and_missing_auth(connected, monkeypatch):
    """浏览器WS必须来自已配置宿主，不能仅凭context路径进入。"""
    client, runtime = connected
    cid = grant(client).json()['context_id']
    monkeypatch.setattr(runtime.sessions, 'get', lambda *_: {})
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect('/api/phys/sessions/fake/events?context_id='+cid,headers={'origin':'https://evil.example'}):
            pass


def test_uploads_are_user_scoped(connected, monkeypatch):
    """同字节上传在不同用户下产生隔离身份，列表与解析均检查拥有者。"""
    import vtk
    from ai4e_viz.modules.dataAssets import register_uploaded_asset, list_data_assets, resolve_data_asset_file
    # 用真实可读VTK字节，避免以假网格通过验证。
    source=vtk.vtkSphereSource(); source.Update()
    writer=vtk.vtkXMLPolyDataWriter(); writer.SetInputData(source.GetOutput()); writer.WriteToOutputStringOn(); writer.Write()
    payload=writer.GetOutputString().encode()
    a=register_uploaded_asset('mesh.vtp',payload,owner='alice')
    b=register_uploaded_asset('mesh.vtp',payload,owner='bob')
    assert a['artifact_id'] != b['artifact_id']
    assert a['artifact_id'] in {item['id'] for item in list_data_assets(owner='alice')}
    assert b['artifact_id'] not in {item['id'] for item in list_data_assets(owner='alice')}
    with pytest.raises(PermissionError):
        resolve_data_asset_file(a['artifact_id'],owner='bob')


@pytest.mark.anyio
async def test_control_adapter_uses_existing_endpoints_and_rejects_redirect(monkeypatch):
    """真实HTTP适配使用固定Control基址，校验返回归属且不跟随重定向泄露Cookie。"""
    import httpx
    from ai4e_viz.modules.dataAssets import access
    monkeypatch.setenv('AI4E_VIS_CONTROL_URL', 'https://control.example/api/v1')
    seen=[]; mode={'redirect':False}
    def respond(request):
        """记录真实httpx编码，精确回应现有Control契约。"""
        seen.append(request)
        if mode['redirect']:
            return httpx.Response(302,headers={'location':'https://evil.example/'})
        if request.url.path.endswith('/account/profile'):
            value={'id':'alice'}
        elif request.url.path.endswith('/tasks/t'):
            value={'project_id':'p','task_id':'t','capabilities':{'edit':{'allowed':True}}}
        else:
            value={'id':'p'}
        return httpx.Response(200,json=value)
    original=httpx.AsyncClient
    monkeypatch.setattr(access.httpx,'AsyncClient',lambda **kwargs: original(**kwargs,transport=httpx.MockTransport(respond)))
    result=await access.verify_control({'cookie':'login=alice','x-csrf-token':'csrf'},'p','t')
    assert result == {'user_id':'alice','writable':True}
    assert [str(row.url) for row in seen] == ['https://control.example/api/v1/account/profile','https://control.example/api/v1/foundry/projects/p','https://control.example/api/v1/foundry/projects/p/tasks/t']
    assert all(row.headers['cookie']=='login=alice' and row.headers['x-csrf-token']=='csrf' for row in seen)
    mode['redirect']=True
    with pytest.raises(access.AccessDenied) as failure:
        await access.verify_control({'cookie':'login=alice','x-csrf-token':'csrf'},'p','t')
    assert failure.value.status == 503
    assert all(row.url.host == 'control.example' for row in seen)


def test_switch_task_preserves_context_and_revokes_on_old_task_loss(connected, monkeypatch):
    """导航换任务复用身份及原场景引用；旧任务撤权不能借新任务继续读取。"""
    client, runtime = connected
    cid=grant(client).json()['context_id']
    context=runtime.context(cid)
    context['sources'].append({'id':'already-loaded'})
    switched=grant(client,context_id=cid,task_id='other')
    assert switched.status_code == 201, switched.text
    assert switched.json()['context_id']==cid
    assert runtime.context(cid) is context and context['sources']==[{'id':'already-loaded'}]
    assert context['scope']['task_id']=='other'
    from ai4e_viz.modules.dataAssets import access
    original=access.verify_control
    async def deny_old(headers, project_id, task_id):
        """模拟管理员收回原任务权限。"""
        if task_id=='t': raise access.AccessDenied(403,'old_task_revoked')
        return await original(headers,project_id,task_id)
    monkeypatch.setattr(access,'verify_control',deny_old)
    assert client.get('/api/contexts/'+cid).status_code==403


def test_readonly_cannot_upload_or_persist(connected):
    """只读角色可以进入工作台，但不能上传、保存或发起持久输出。"""
    client,_=connected
    client.headers['cookie']='login=alice-readonly; foundry_control_csrf_token=csrf'
    response=grant(client)
    assert response.json()['target']['writable'] is False
    cid=response.json()['context_id']
    assert client.get('/api/contexts/'+cid).status_code==200
    assert client.post('/api/artifacts',headers={'X-VIS-Context':cid},files={'files':('x.vtu',b'bad')}).status_code==403
    assert client.post('/api/visualizations',json={'context_id':cid}).status_code==403


def test_real_worker_file_save_render_and_user_boundary(connected, tmp_path):
    """真实VTK会话串联授权、服务器原位打开、双模式连接和保存重开。"""
    import vtk
    client,runtime=connected
    image=vtk.vtkImageData(); image.SetDimensions(3,3,3)
    values=vtk.vtkFloatArray(); values.SetName('pressure')
    for index in range(27): values.InsertNextValue(index)
    image.GetPointData().SetScalars(values)
    source=tmp_path/'work/runs/id/p/t/volume.vti'
    writer=vtk.vtkXMLImageDataWriter(); writer.SetFileName(str(source)); writer.SetInputData(image); writer.Write()
    before=source.read_bytes()
    cid=grant(client).json()['context_id']
    created=client.post('/api/phys/sessions',json={'context_id':cid})
    assert created.status_code==200,created.text
    sid=created.json()['session_id']; base='/api/phys/sessions/'+sid
    try:
        assert created.json()['snapshot']['spec']['sources']==[]
        opened=client.post(base+'/files',json={'context_id':cid,'root_id':'runs','path':'volume.vti'})
        assert opened.status_code==200,opened.text
        assert source.read_bytes()==before
        spec=opened.json()['spec']
        assert len(spec['sources'])==1 and spec['pipeline']
        for mode in ('local','remote'):
            result=client.post(base+'/render-connections',json={'context_id':cid,'view_id':0,'mode':mode})
            assert result.status_code==200,result.text
            assert result.json()['ws_url']==f'/api/phys/view/{cid}/{sid}/ws'
            assert result.json()['secret']
        with client.websocket_connect(base+'/events?context_id='+cid,headers={'origin':'https://studio.example'}) as ws:
            assert ws.receive_json()['type']=='state_changed'
        saved=client.post('/api/visualizations',json={'context_id':cid,'name':'动态授权真实体网格','spec':spec,'request_id':'dynamic-save'})
        assert saved.status_code==201,saved.text
        asset_id=saved.json()['visualization_id']
        restored=client.get('/api/visualizations/'+asset_id,params={'context_id':cid})
        assert restored.status_code==200 and restored.json()['spec']==spec
        client.headers['cookie']='login=bob; foundry_control_csrf_token=csrf'
        assert client.get(base,params={'context_id':cid}).status_code==403
        bob=grant(client).json()['context_id']
        # 同任务成员共享已保存可视化配置，但仍不可越权访问他人的活动 VTK 会话。
        assert client.get('/api/visualizations/'+asset_id,params={'context_id':bob}).status_code==200
        assert client.get(base,params={'context_id':bob}).status_code in (403,422)
        client.headers['cookie']='login=alice; foundry_control_csrf_token=csrf'
        # 模拟刷新/重新登录：撤销旧context，再申请新身份和全新worker，实际apply固定来源。
        assert client.delete('/api/access-contexts/'+cid).status_code==204
        fresh=grant(client).json()['context_id']
        empty=client.post('/api/phys/sessions',json={'context_id':fresh})
        assert empty.status_code==200,empty.text
        fresh_sid=empty.json()['session_id']
        assert empty.json()['snapshot']['spec']['sources']==[]
        try:
            restored=client.get('/api/visualizations/'+asset_id,params={'context_id':fresh})
            applied=client.post('/api/phys/sessions/'+fresh_sid+'/commands',json={'context_id':fresh,'command':{'operation':'apply','spec':restored.json()['spec']}})
            assert applied.status_code==200,applied.text
            assert applied.json()['spec']['sources']==spec['sources']
            assert applied.json()['spec']['pipeline']==spec['pipeline']
        finally:
            runtime.sessions.close(fresh_sid,fresh)
    finally:
        runtime.sessions.close(sid,cid)


def test_source_recovery_rechecks_current_roots_and_owner(connected, tmp_path, monkeypatch):
    """历史绑定只是证据；目录策略撤销或换用户后不能自动恢复旧路径。"""
    from ai4e_viz.modules.dataAssets import remember_context_sources
    client,runtime=connected
    cid=grant(client).json()['context_id']
    path=tmp_path/'work/runs/id/p/t/known.vti';path.write_text('binding evidence only')
    binding={'ref':{'asset_id':'known','revision':'fixed'},'path':str(path),'data_revision':'fixed'}
    runtime.context(cid)['bindings'].append(binding)
    remember_context_sources(runtime.context(cid))
    fresh=grant(client).json()['context_id']
    assert runtime.context(fresh)['sources']==[]
    assert runtime.context(fresh)['bindings'][0]['ref']==binding['ref']
    assert grant(client,context_id=cid,task_id='other').status_code==201
    other=grant(client,task_id='other').json()['context_id']
    assert runtime.context(other)['bindings'][0]['access_task']=={'project_id':'p','task_id':'t'}
    from ai4e_viz.modules.dataAssets import access
    original=access.verify_control
    async def denied_old(headers, project_id, task_id):
        if task_id=='t': raise access.AccessDenied(403,'old_task_revoked')
        return await original(headers,project_id,task_id)
    monkeypatch.setattr(access,'verify_control',denied_old)
    restricted=grant(client,task_id='other').json()['context_id']
    assert runtime.context(restricted)['bindings']==[]
    monkeypatch.setattr(access,'verify_control',original)
    client.headers['cookie']='login=bob; foundry_control_csrf_token=csrf'
    bob=grant(client).json()['context_id']
    assert runtime.context(bob)['bindings']==[]
    client.headers['cookie']='login=alice; foundry_control_csrf_token=csrf'
    # 任务目录被删除后，旧路径不能再恢复。
    import shutil
    shutil.move(tmp_path/'work/runs/id/p/t', tmp_path/'moved-away')
    narrowed=grant(client).json()['context_id']
    assert runtime.context(narrowed)['bindings']==[]


def test_logged_out_ws_revokes_context_and_stops_real_worker(connected, monkeypatch):
    """Control登录失效后已握手WS自行回收worker，不依赖已无Cookie的卸载DELETE。"""
    from ai4e_viz.modules.dataAssets import access
    from ai4e_viz.modules.dataAssets.repository import get_access_context
    client,runtime=connected
    cid=grant(client).json()['context_id']
    created=client.post('/api/phys/sessions',json={'context_id':cid})
    assert created.status_code==200,created.text
    sid=created.json()['session_id']
    async def logged_out(*_):
        raise access.AccessDenied(401,'vis_login_required')
    with client.websocket_connect('/api/phys/sessions/'+sid+'/events?context_id='+cid,headers={'origin':'https://studio.example'}) as ws:
        assert ws.receive_json()['type']=='state_changed'
        monkeypatch.setattr(access,'verify_control',logged_out)
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()
    assert get_access_context(cid)['revoked'] is True
    assert sid not in runtime.sessions.items


@pytest.mark.parametrize('missing', ['runs_root', 'directory', 'relative_root'])
def test_host_opens_without_task_file_sources(connected, monkeypatch, tmp_path, missing):
    """无目录时可用VIS：201，目录与作业清单为空，并标明任务目录不存在。"""
    client, _ = connected
    task = 't'
    if missing == 'runs_root':
        monkeypatch.delenv('AI4E_VIS_WORK_ROOT')
    elif missing == 'directory':
        task = 'no-runs-yet'
    else:
        monkeypatch.setenv('AI4E_VIS_RUNS_ROOT', 'relative/runs')
    result = grant(client, task_id=task)
    assert result.status_code == 201, result.text
    grant_receipt = result.json()
    assert grant_receipt['target'] == {
        'project_id': 'p', 'task_id': task, 'writable': True, 'file_sources_configured': False,
    }
    cid = grant_receipt['context_id']
    assert client.get('/api/server-files', params={'context_id': cid}).json()['roots'] == []
    assert client.get('/api/job-results', params={'context_id': cid}).json()['items'] == []
    assert grant(client, project_id='forbidden', task_id=task).status_code == 403


@pytest.mark.parametrize('variable, value, expected', [
    ('AI4E_VIS_WORK_ROOT', 'work', 'work/runs/id/p/t'),
    ('AI4E_VIS_RUNS_ROOT', 'custom-runs', 'custom-runs/p/t'),
])
def test_task_directory_follows_compute_layout(connected, monkeypatch, tmp_path, variable, value, expected):
    """作业根优先，否则 工作根/runs/id；任务目录存在就显示为「作业结果」。"""
    from ai4e_viz.modules.dataAssets.access import task_policy
    client, runtime = connected
    (tmp_path/'custom-runs/p/t').mkdir(parents=True)
    monkeypatch.setenv(variable, str(tmp_path/value))
    result = grant(client)
    assert result.status_code == 201, result.text
    assert result.json()['target']['file_sources_configured'] is True
    cid = result.json()['context_id']
    assert client.get('/api/server-files', params={'context_id': cid}).json()['roots'] == [{'text': '作业结果', 'value': 'runs'}]
    assert runtime.context(cid)['file_roots']['runs']['path'] == str((tmp_path/expected).resolve())
    assert task_policy({'project_id': 'p', 'task_id': 't'})['job_root'] == 'runs'


@pytest.mark.parametrize('project_id, task_id', [('..', 't'), ('p', '..'), ('p/t', 'x'), ('.hidden', 't')])
def test_task_identity_cannot_leave_runs_root(connected, tmp_path, project_id, task_id):
    """标识只能是单段名称；即使目标目录存在也不拼出作业根外的路径。"""
    from ai4e_viz.modules.dataAssets.access import task_policy
    (tmp_path/'work/runs/id/.hidden/t').mkdir(parents=True)
    (tmp_path/'work/runs/x').mkdir(parents=True, exist_ok=True)
    assert task_policy({'project_id': project_id, 'task_id': task_id})['file_roots'] == {}


def test_workbench_can_render_and_import_example_without_task_directory(connected):
    """验证无目录授权仍能创建真实工作进程并加载内置网格。"""
    client, _ = connected
    cid = grant(client, task_id='unlisted').json()['context_id']
    created = client.post('/api/phys/sessions', json={'context_id': cid, 'renderer': 'local'})
    assert created.status_code == 200, created.text
    sid = created.json()['session_id']
    url = f'/api/phys/sessions/{sid}'
    try:
        examples = client.get('/api/examples', params={'context_id': cid}).json()['items']
        example = examples[0]['id']
        imported = client.post(f'{url}/examples', json={'context_id': cid, 'example_id': example})
        assert imported.status_code == 200, imported.text
        assert imported.json()['spec']['sources']
    finally:
        client.delete(url, params={'context_id': cid})


def test_prefixed_gateway_cannot_bypass_http_or_websocket_auth(connected):
    """root_path部署仍鉴权；网关前缀不允许跳过统一HTTP与WS检查。"""
    from fastapi import FastAPI
    client,_=connected
    host=FastAPI(); host.mount('/vis-backend', app)
    with TestClient(host,base_url='https://studio.example',headers=dict(client.headers)) as gateway:
        response=gateway.post('/vis-backend/api/access-contexts',json={'project_id':'p','task_id':'t'})
        assert response.status_code==201,response.text
        cid=response.json()['context_id']
        assert gateway.get('/vis-backend/api/artifacts').status_code==401
        assert gateway.get('/vis-backend/api/contexts/'+cid).status_code==200
        gateway.headers['cookie']='login=bob; foundry_control_csrf_token=csrf'
        assert gateway.get('/vis-backend/api/contexts/'+cid).status_code==403
        with pytest.raises(WebSocketDisconnect):
            with gateway.websocket_connect('/vis-backend/api/phys/sessions/fake/events?context_id='+cid,headers={'origin':'https://evil.example'}):
                pass


def test_trusted_revocation_and_expiry_reap(connected, monkeypatch):
    """维护方可以收回目录授权；过期会话由后台回收，不等待旧心跳TTL。"""
    client,runtime=connected
    cid=grant(client).json()['context_id']
    assert client.delete('/api/contexts/'+cid).status_code==403
    assert client.delete('/api/contexts/'+cid,headers={'X-Control-Token':runtime.control_token}).status_code==204
    assert client.get('/api/contexts/'+cid).status_code==403
    cid=grant(client).json()['context_id']
    from ai4e_viz.modules.dataAssets.repository import save_access_context,get_access_context
    value=get_access_context(cid);value['expires_at']=time.time()-1;save_access_context(value)
    runtime.sessions.items['fake']={'context':value}
    closed=[]
    monkeypatch.setattr(runtime.sessions,'close',lambda sid,context_id:closed.append((sid,context_id)))
    runtime.access.reap()
    assert closed==[('fake',cid)]
    runtime.sessions.items.clear()


@pytest.mark.parametrize('media',['application/json','Application/JSON','application/vnd.api+json',None])
def test_all_fastapi_json_media_types_check_body_identity(connected, monkeypatch, media):
    """改变JSON媒体类型或省略Content-Type都不能用自己的header访问另一用户context。"""
    client,runtime=connected
    alice=grant(client).json()['context_id']
    client.headers['cookie']='login=bob; foundry_control_csrf_token=csrf'
    bob=grant(client).json()['context_id']
    calls=[]
    monkeypatch.setattr(runtime.sessions,'create',lambda context,spec:calls.append(context) or {'unexpected':True})
    headers={'X-VIS-Context':bob}
    if media:headers['Content-Type']=media
    result=client.post('/api/phys/sessions',content=json.dumps({'context_id':alice}),headers=headers)
    assert result.status_code==403,result.text
    assert not calls


@pytest.mark.anyio
async def test_task_switch_cannot_reuse_previous_write_permission(connected, monkeypatch):
    """在授权后暂停写入再并发切到只读任务，写入必须保持原任务或被拒绝。"""
    import asyncio
    import httpx
    from ai4e_viz.service import access as protocol
    from ai4e_viz.modules.dataAssets import access
    from ai4e_viz.modules.visIO import api as outputs
    client,runtime=connected
    cid=grant(client).json()['context_id']
    original_identity=access.verify_control
    async def identity(headers,project,task):
        """任务other只读，原任务t可编辑。"""
        result=await original_identity(headers,project,task)
        return {**result,'writable':task=='t'}
    monkeypatch.setattr(access,'verify_control',identity)
    authorized=asyncio.Event();resume=asyncio.Event();first={'pending':True}
    original_authorize=protocol.authorize_context
    async def paused(*args):
        """精确卡在旧授权快照返回后，复现原来的切换竞争。"""
        result=await original_authorize(*args)
        if first['pending']:
            first['pending']=False;authorized.set();await resume.wait()
        return result
    monkeypatch.setattr(protocol,'authorize_context',paused)
    seen=[]
    def save(context,body):
        """记录真实路由看到的保存目标和权限，不创建假科学产物。"""
        seen.append(dict(context['scope']))
        return {'saved':True}
    monkeypatch.setattr(outputs,'save_scoped',save)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='https://studio.example',headers=dict(client.headers)) as http:
        writing=asyncio.create_task(http.post('/api/visualizations',json={'context_id':cid}))
        await asyncio.wait_for(authorized.wait(),2)
        switching=asyncio.create_task(http.post('/api/access-contexts',json={'context_id':cid,'project_id':'p','task_id':'other'}))
        await asyncio.sleep(.02)
        resume.set()
        written,switched=await asyncio.gather(writing,switching)
    assert switched.status_code==201,switched.text
    assert written.status_code in (201,403,409),written.text
    assert all(row['task_id']=='t' and row['writable'] is True for row in seen)
    assert runtime.context(cid)['scope']['task_id']=='other'
    assert runtime.context(cid)['scope']['writable'] is False


@pytest.mark.anyio
async def test_verify_control_short_ttl_cache_and_eviction(monkeypatch):
    """开启短期缓存时复用同一凭据正向结果；明确鉴权失败或关闭缓存时不误命中旧值。"""
    import httpx
    from ai4e_viz.modules.dataAssets import access
    access.clear_verify_cache()
    monkeypatch.setenv('AI4E_VIS_CONTROL_URL', 'https://control.example/api/v1')
    monkeypatch.setenv('AI4E_VIS_AUTH_CACHE_SECONDS', '5')
    calls = []
    state = {'status': 200}

    def respond(request):
        calls.append(request.url.path)
        if state['status'] != 200:
            return httpx.Response(state['status'], json={'code': 'unauthorized'})
        if request.url.path.endswith('/account/profile'):
            return httpx.Response(200, json={'id': 'alice'})
        if request.url.path.endswith('/tasks/t'):
            return httpx.Response(200, json={'project_id': 'p', 'task_id': 't', 'capabilities': {'edit': {'allowed': True}}})
        return httpx.Response(200, json={'id': 'p'})

    original = httpx.AsyncClient
    monkeypatch.setattr(access.httpx, 'AsyncClient', lambda **kwargs: original(**kwargs, transport=httpx.MockTransport(respond)))
    try:
        headers = {'cookie': 'login=alice-cache', 'x-csrf-token': 'csrf-1'}
        assert await access.verify_control(headers, 'p', 't') == {'user_id': 'alice', 'writable': True}
        assert len(calls) == 3
        # 命中短期正向缓存，不再回源Control
        assert await access.verify_control(headers, 'p', 't') == {'user_id': 'alice', 'writable': True}
        assert len(calls) == 3
        # 绕过缓存（如grant/宽限复检）且Control返回401时立即驱逐缓存
        state['status'] = 401
        token = access._BYPASS_VERIFY_CACHE.set(True)
        try:
            with pytest.raises(access.AccessDenied) as denied:
                await access.verify_control(headers, 'p', 't')
            assert denied.value.status == 401
        finally:
            access._BYPASS_VERIFY_CACHE.reset(token)
        # 缓存已被驱逐，后续普通请求也立刻回源并拿到401
        with pytest.raises(access.AccessDenied) as after:
            await access.verify_control(headers, 'p', 't')
        assert after.value.status == 401
    finally:
        access.clear_verify_cache()


def test_ws_recheck_uses_refreshed_auth_and_grace_window(connected, monkeypatch):
    """token续期后WS重检改用最新已验证Cookie；401宽限期内续期保活，超时或403撤权才回收。"""
    from ai4e_viz.modules.dataAssets import access
    from ai4e_viz.modules.dataAssets.repository import get_access_context
    client, runtime = connected
    monkeypatch.setenv('AI4E_VIS_AUTH_RECHECK_SECONDS', '.05')
    monkeypatch.setenv('AI4E_VIS_AUTH_REVOKE_GRACE_SECONDS', '.25')
    state = {'valid': {'tok-1'}, 'forbidden': False}

    async def rotating_identity(headers, project_id, task_id):
        if state['forbidden']:
            raise access.AccessDenied(403, 'vis_control_access_denied')
        cookie = headers.get('cookie', '')
        if any(tok in cookie for tok in state['valid']):
            return {'user_id': 'alice', 'writable': True}
        raise access.AccessDenied(401, 'vis_control_access_denied')

    monkeypatch.setattr(access, 'verify_control', rotating_identity)
    client.headers['cookie'] = 'login=tok-1; foundry_control_csrf_token=csrf'
    cid = grant(client).json()['context_id']
    monkeypatch.setattr(runtime.sessions, 'get', lambda *_: {})
    monkeypatch.setattr(runtime.sessions, 'command', lambda *_: {'event_seq': 0, 'scene_revision': 0, 'presentation_revision': 0})

    # 1) 旧Cookie tok-1到期前，HTTP带续期后的tok-2访问成功 → 已打开的WS重检改用tok-2，不被踢也不撤权
    with client.websocket_connect('/api/phys/sessions/fake/events?context_id=' + cid, headers={'origin': 'https://studio.example'}) as ws:
        assert ws.receive_json()['type'] == 'state_changed'
        state['valid'] = {'tok-2'}
        client.headers['cookie'] = 'login=tok-2; foundry_control_csrf_token=csrf'
        assert client.get('/api/contexts/' + cid).status_code == 200
        time.sleep(0.12)
        assert get_access_context(cid)['revoked'] is False

    # 2) WS重检先撞到401 → WS立即断开(1008)，但宽限期内HTTP带tok-3续期成功 → 上下文保留不撤销
    with client.websocket_connect('/api/phys/sessions/fake/events?context_id=' + cid, headers={'origin': 'https://studio.example'}) as ws:
        assert ws.receive_json()['type'] == 'state_changed'
        state['valid'] = {'tok-3'}
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()
        assert get_access_context(cid)['revoked'] is False
        client.headers['cookie'] = 'login=tok-3; foundry_control_csrf_token=csrf'
        assert client.get('/api/contexts/' + cid).status_code == 200
    time.sleep(0.30)
    assert get_access_context(cid)['revoked'] is False

    # 3) 403权限被收回时不等宽限期，立即撤销上下文
    with client.websocket_connect('/api/phys/sessions/fake/events?context_id=' + cid, headers={'origin': 'https://studio.example'}) as ws:
        assert ws.receive_json()['type'] == 'state_changed'
        state['forbidden'] = True
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()
    assert get_access_context(cid)['revoked'] is True



@pytest.mark.parametrize('change', ['none', 'switch', 'revoke'])
def test_summary_scan_releases_context_and_revalidates(connected, monkeypatch, change):
    """阻塞作业盘时显隐请求可先完成，切换与撤权不会泄漏之前的结果。"""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from ai4e_viz.modules import dataAssets

    client, runtime = connected
    cid = grant(client).json()['context_id']
    scanning, resume = Event(), Event()

    def scan(snapshot):
        """模拟挂载盘长时间无响应。"""
        scanning.set()
        assert resume.wait(5)
        return {'task_id': snapshot['scope']['task_id'], 'total_files': 42}

    monkeypatch.setattr(dataAssets, 'job_results_summary', scan)
    monkeypatch.setattr(runtime.sessions, 'command', lambda *_args, **_kwargs: {'ok': True})
    url = '/api/job-results/summary?context_id=' + cid
    assert client.get(url, headers={'X-VIS-Context': 'other'}).status_code == 403
    assert not scanning.is_set()
    with ThreadPoolExecutor(max_workers=2) as pool:
        slow = pool.submit(client.get, url)
        try:
            assert scanning.wait(2)
            fast = pool.submit(client.post, '/api/phys/sessions/fake/commands', json={
                'context_id': cid, 'command': {'operation': 'visibility', 'visible': True}})
            response = fast.result(timeout=2)
            assert response.status_code == 200, response.text
            assert 'queue;dur=' in response.headers['server-timing']
            if change == 'switch':
                assert grant(client, context_id=cid, task_id='other').status_code == 201
            if change == 'revoke':
                assert client.delete('/api/access-contexts/'+cid).status_code == 204
        finally:
            resume.set()
        response = slow.result(timeout=2)
    assert response.headers['cache-control'] == 'private, no-store'
    if change == 'none':
        assert response.status_code == 200 and response.json()['total_files'] == 42
    else:
        assert response.status_code == 403 and 'total_files' not in response.json()
