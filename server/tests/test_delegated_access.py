"""VIS HTTP 委托契约。真实应用与授权存储，替换 Control 核验服务。"""
import json
import time
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from ai4e_viz.modules.dataAssets import stored_access_context, request_grant
from ai4e_viz.service.api import app
from ai4e_viz.service.runtime import Runtime

OP = 'op_' + 'a' * 32
TOKEN = 'header.payload.signature'
AUTH = {'authorization': 'Bearer ' + TOKEN}
PATH = '/api/access-contexts'
TASK = {'project_id': 'p', 'task_id': 't'}


@pytest.fixture
def service(tmp_path, monkeypatch):
    """独立任务根，记录服务发给核验器的实际动作与对象。"""
    for key, value in {
        'CONTROL_URL': 'https://control.test', 'DELEGATION_URL': 'https://auth.test/check',
        'DELEGATION_ENABLED': '1', 'DELEGATION_SERVICE_TOKEN': 'vis-test',
        'PUBLIC_ORIGIN': 'https://studio.test', 'ACCESS_ROOT': str(tmp_path / 'saved'),
        'RUNTIME_DIR': str(tmp_path / 'runtime'), 'WORKSPACE_ROOT': str(tmp_path / 'workspaces'),
        'UPLOAD_ROOT': str(tmp_path / 'uploads'), 'WORK_ROOT': str(tmp_path), 'AUTH_CACHE_SECONDS': '60',
    }.items():
        monkeypatch.setenv('AI4E_VIS_' + key, value)
    monkeypatch.delenv('OSS_ACCESS_KEY_ID', raising=False)
    monkeypatch.delenv('AI4E_VIS_RUNS_ROOT', raising=False)
    monkeypatch.setenv('QODER_ASSET_DB', str(tmp_path / 'db.sqlite3'))
    (tmp_path / 'runs/id/p/t').mkdir(parents=True)
    state = SimpleNamespace(calls=[], result={}, status=200, expires=time.time() + 200)

    async def check(self, request):
        """模拟单任务核验，网页验证不走此通道。"""
        assert str(request.url) == 'https://auth.test/check'
        assert request.headers['authorization'] == 'Bearer vis-test' and 'cookie' not in request.headers
        body = json.loads(request.content)
        assert body.pop('credential') == TOKEN and not body['need']
        assert set(body) <= {'action','route','operation','project_id','task_id','objects','need'}
        state.calls.append(body)
        data = dict(**TASK, user={'id': 'alice'}, workspace_id='w', archived=False, expires_at=state.expires,
                    allowed=True, actions=[body['action']], audit_id='d', operation_id=getattr(state,'operation',OP),
                    source='external', report=None, credentials={})
        if getattr(state, 'reject_at', None) == len(state.calls):
            return httpx.Response(200, json=dict(allowed=False, status=403))
        if state.status == 403 or ('actions' in state.result and body['action'] not in state.result['actions']):
            return httpx.Response(200, json=dict(allowed=False, status=403))
        return httpx.Response(state.status, json={**data, **state.result})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, 'handle_async_request', check)
    monkeypatch.setattr(app.state, 'runtime', Runtime())
    with TestClient(app, base_url='https://vis.test') as client:
        state.client, state.runtime = client, app.state.runtime
        yield state


def grant(s):
    """获取实际持久化上下文。"""
    res = s.client.post(PATH, headers=AUTH, json=TASK)
    assert res.status_code == 201, res.text
    return res.json()['context_id']


def test_disabled_mixed_and_websocket(service, monkeypatch):
    """不接受双身份、跨站请求、已关闭的入口或 WebSocket。"""
    c = service.client
    for h in [{**AUTH, 'cookie': 'login=1'}, {**AUTH, 'x-control-token': service.runtime.control_token},
              {**AUTH, 'x-csrf-token': 'csrf'}, list(AUTH.items()) * 2, {'authorization': 'Bearer fat_personal'}]:
        assert c.post(PATH, headers=h, json=TASK).status_code == 401
    assert c.post(PATH, headers={**AUTH, 'origin': 'https://other.test'}, json=TASK).status_code == 403
    with pytest.raises(WebSocketDisconnect):
        with c.websocket_connect('/api/phys/sessions/s/events', headers=AUTH):
            pytest.fail('不应接受委托 WebSocket')
    monkeypatch.delenv('AI4E_VIS_DELEGATION_ENABLED')
    assert c.post(PATH, headers=AUTH, json=TASK).status_code == 401
    monkeypatch.delenv('AI4E_VIS_CONTROL_URL')
    assert c.get('/api/artifacts', headers=AUTH).status_code == 401
    assert not service.calls


def test_identity_and_revoke(service):
    """不走网页缓存，不保存授权头。每次重查同一用户、工作区与任务。"""
    c, cid = service.client, grant(service)
    saved = stored_access_context(cid)
    assert saved['auth_mode'] == 'delegated' and saved['expires_at'] <= service.expires
    assert TOKEN not in json.dumps(saved) and not service.runtime.access.latest_auth(cid)
    url = '/api/contexts/' + cid
    assert c.get(url, headers=AUTH).status_code == 200
    assert c.get(url, headers={'cookie': 'foundry_control_csrf_token=a', 'x-csrf-token': 'a'}).status_code == 403
    for key in ('user', 'workspace_id', 'project_id', 'task_id', 'actions'):
        service.result = {key: {'id':'other'} if key=='user' else ['edit'] if key=='actions' else 'other'}
        assert c.get(url, headers=AUTH).status_code == 403
    service.result = {'expires_at': 0}
    assert c.get(url, headers=AUTH).status_code == 401
    service.result = {}
    service.status = 503
    assert c.get(url, headers=AUTH).status_code == 503
    service.status = 403
    assert c.get(url, headers=AUTH).status_code == 403
    assert len(service.calls) == 10


def test_read_cannot_edit(service):
    """读权限可浏览作业，但不可切任务、编辑、导出、下载、接管或使用内部接口。"""
    service.result = {'actions': ['view']}
    c, cid = service.client, grant(service)
    data = {'context_id': cid}
    assert c.get('/api/visualizations', params=data, headers=AUTH).status_code == 200
    assert c.post(PATH, headers=AUTH, json={**data, **TASK, 'task_id': 'other'}).status_code == 403
    for path, action in [('phys/sessions', 'edit'), ('visualizations', 'edit'),
                         ('phys/sessions/s/workspace/save', 'edit'),
                         ('visualizations/v/exports', 'export')]:
        res = c.post('/api/' + path, headers=AUTH, json={**data, 'action': 'takeover'})
        assert res.status_code == 403 and service.calls[-1]['action'] == action
    assert c.get('/api/visualizations/v/exports/e/files/a', headers=AUTH, params=data).status_code == 403
    assert service.calls[-1]['action'] == 'download'
    assert c.get('/api/internal/projects/p/tasks/t/visualizations', headers=AUTH, params=data).status_code == 403
    assert c.post('/api/task-workspace/surface', headers=AUTH, json={**data, 'revision': 3, 'node': 'cut'}).status_code == 422
    assert 'node:cut' in service.calls[-1]['objects']
    assert c.post('/api/phys/sessions/s/workspace/lock', headers=AUTH, json={**data,'action':'takeover'}).status_code == 403


def test_editor_source(service, monkeypatch):
    """验证过的 HTTP 身份决定编辑来源，客户端不能伪装成 Studio。"""
    cid = grant(service)
    def capture(context, spec, **options):
        """替代昂贵的科学 worker，只观测交给会话的权限。"""
        assert context['scope']['writable'] and request_grant.get().action == 'vis.edit'
        return {'source': options['client_source']}
    monkeypatch.setattr(service.runtime.sessions, 'create', capture)
    result = service.client.post('/api/phys/sessions', json={'context_id': cid, 'client_source': 'studio'}, headers=AUTH)
    assert result.json() == {'source': 'mcp'} and request_grant.get() is None


def test_real_session_and_revocation(service, tmp_path):
    """真实 VTK 工作区导入、持锁和提交前复验。撤权后不能靠原会话继续保存。"""
    import vtk
    job = tmp_path / 'runs/id/p/t/v1-r1/job'
    folder = job / 'outputs/solver/attempts/1'
    folder.mkdir(parents=True)
    (job / 'run_report.json').write_text('{"ok": true}')
    grid = vtk.vtkImageData()
    grid.SetDimensions(4, 4, 4)
    grid.AllocateScalars(vtk.VTK_FLOAT, 1)
    grid.GetPointData().GetScalars().Fill(1)
    writer = vtk.vtkXMLImageDataWriter()
    writer.SetFileName(str(folder / 'flow.vti'))
    writer.SetInputData(grid)
    assert writer.Write()
    c, cid = service.client, grant(service)
    args = {'context_id': cid}
    session = c.post('/api/phys/sessions', headers=AUTH, json=args)
    assert session.status_code == 200 and 'secret' not in session.json(), session.text
    base = '/api/phys/sessions/' + session.json()['session_id']
    jobs = c.get('/api/job-results', headers=AUTH, params=args).json()['items']
    load = c.post(base + '/job-imports', headers=AUTH, json={**args, 'request_id': 'import-1',
                  'artifact_ids': [jobs[0]['artifact_id']]})
    assert load.status_code == 200, load.text
    lock = c.post(base + '/workspace/lock', headers=AUTH, json={**args, 'action': 'acquire'})
    assert lock.status_code == 200 and lock.json()['lock']['holder_source'] == 'mcp', lock.text
    save = {**args, 'fencing_token': lock.json()['fencing_token'], 'reason': 'test'}
    service.reject_at = len(service.calls) + 2
    assert c.post(base + '/workspace/save', headers=AUTH, json=save).status_code == 403
    assert c.post(base + '/workspace/save', headers=AUTH, json=save).status_code == 200
    assert c.get('/api/task-workspace', headers=AUTH, params=args).json()['exists']
    assert c.delete(base, headers=AUTH, params=args).status_code == 200


def test_agent_slice_lifecycle(service, tmp_path):
    """导入、切面和着色一次落盘。断线换会话重试、私有查询、抓帧、V45 及成品授权。"""
    import vtk
    job = tmp_path / 'runs/id/p/t/v1-r1/job'
    folder = job / 'outputs/solver/attempts/1'
    folder.mkdir(parents=True)
    (job / 'run_report.json').write_text('{"ok":true}')
    grid = vtk.vtkImageData()
    grid.SetDimensions(24, 20, 10)
    grid.AllocateScalars(vtk.VTK_FLOAT, 1)
    field = grid.GetPointData().GetScalars()
    field.SetName('temperature')
    for i in range(grid.GetNumberOfPoints()):
        x,y,z = grid.GetPoint(i)
        field.SetValue(i, 350 - (x - 12)**2 / 4 - (y - 7)**2 / 3 + z)
    writer = vtk.vtkDataSetWriter()
    writer.SetFileName(str(folder / 'field.vtk'))
    writer.SetInputData(grid)
    assert writer.Write()
    c, cid = service.client, grant(service)
    args = dict(context_id=cid)
    def post(path, **kw):
        response = c.post(path, headers=AUTH, json={**args, **kw})
        assert response.is_success, response.text[:500]
        return response.json()
    def session(**kw):
        return '/api/phys/sessions/' + post('/api/phys/sessions', **kw)['session_id']
    def close(path, **kw):
        return c.delete(path, params={**args, **kw}, headers=AUTH)
    artifact = c.get('/api/job-results', headers=AUTH, params=args).json()['items'][0]
    file_id = artifact['files'][0]['file_id']
    raw = '/api/task-workspace/files/' + file_id
    original = (folder / 'field.vtk').read_bytes()
    assert c.get(raw, headers=AUTH,params=args).content == original
    partial = c.get(raw, headers={**AUTH,'range':'bytes=5-19'},params=args)
    assert partial.status_code == 206 and partial.content == original[5:20]
    assert c.get(raw, headers={**AUTH,'if-range':'wrong'},params=args).status_code == 412
    assert service.calls[-1]['route'] == 'V57' and service.calls[-1]['action'] == 'download'
    initial = post('/api/phys/sessions')
    assert initial['scene_revision'] == 0
    base = '/api/phys/sessions/' + initial['session_id']
    lock = post(base+'/workspace/lock',action='acquire')
    payload = dict(request_id=OP, expected_scene_revision=0, expected_workspace_revision=0,
                   fencing_token=lock['fencing_token'], commands=[
        {'operation':'import_job_results', 'artifact_ids':[artifact['artifact_id']], 'as':'flow'},
        {'as':'cut','operation':'object_create','input':'$flow.source_id','type':'slice',
         'use_defaults':True,'parameters':{'normal':[0,0,1]}},
        {'operation':'display','id':'$cut.id','view':0,'field':{'name':'temperature','association':'point'}},
        {'operation':'camera','view':0,'direction':'iso'}])
    denied = c.post(base+'/commands/batch',headers=AUTH,json={**args,**payload,
        'commands': [*payload['commands'], {'operation':'object_delete','id':'x'}], 'confirmed':True})
    assert denied.status_code == 403 and denied.json()['detail']=='confirmation_required'
    result = post(base+'/commands/batch', **payload)
    assert result['workspace_revision'] == 1 and not result['replayed']
    cut = result['aliases']['cut']['id']
    assert close(base).is_success
    other = session(restore_task_workspace=True,workspace_revision=1)
    assert post(other+'/commands/batch', **payload)['aliases']['cut']['id'] == cut
    assert c.post(other+'/commands/batch',headers=AUTH,json={**args,**payload,'commands':payload['commands'][:-1]}).status_code == 409
    assert close(other).is_success
    ro = session(read_only=True, restore_task_workspace=True, workspace_revision=1)
    assert c.post(ro+'/workspace/lock', headers=AUTH,json={**args,'action':'acquire'}).status_code == 403
    service.operation = 'unrelated'
    assert close(ro,read_only=True).status_code == 403
    service.operation = OP
    service.result = {'actions':['view']}
    render = dict(**args,width=320,height=256,view_id=0)
    assert c.post(ro+'/render',headers=AUTH,json=render).status_code == 403
    service.result = {}
    image = c.post(ro+'/render',headers=AUTH,json=render)
    assert image.content.startswith(b'\x89PNG'), image.content[:200]
    assert close(ro,read_only=True).is_success
    response = c.post('/api/task-workspace/surface',headers=AUTH,json={
        **args,'visualization_id':'workspace','revision':1,'node':cut,'job_id':'job','version_id':'v1'})
    assert response.status_code == 200, response.content[:250]
    import os
    if os.environ.get('VIS_TEST_OUTPUT'):
        from pathlib import Path
        dest = Path(os.environ['VIS_TEST_OUTPUT'])
        (dest/'cut.bin').write_bytes(response.content)
        (dest/'slice.png').write_bytes(image.content)
        (dest/'cut.id').write_text(cut)
    exports = '/api/visualizations/workspace/exports'
    saved_spec = c.get('/api/visualizations/workspace', params={**args, 'revision':1}, headers=AUTH)
    assert saved_spec.status_code==200 and any(n['id']==cut for n in saved_spec.json()['spec']['pipeline']), saved_spec.text[:300]
    tree = c.get('/api/visualizations',headers=AUTH,params={**args,'include_assets':True}).json()['assets'][0]
    source_file = tree['nodes'][0]['files'][0]
    file_url = '/api/task-workspace/files/' + source_file['file_id']
    assert c.get(file_url, params={**args,'revision':1}, headers=AUTH).content == original
    assert c.post('/api/phys/sessions',headers=AUTH,json=args).status_code==409
    params = dict(revision=1,request_id='vtp-cut',options={'format':'vtp','node':cut,'job_id':'job','version_id':'v1'})
    vtp = post(exports, **params)
    assert post(exports, **params)['export_id'] == vtp['export_id']
    status_path = exports+'/'+vtp['export_id']
    for _ in range(100):
        state=c.get(status_path,headers=AUTH,params=args).json()
        if state.get('status')!='running':
            break
        time.sleep(.2)
    assert state['status']=='succeeded',state
    content = c.get(status_path+'/files/selection.vtp',headers=AUTH,params=args)
    target = tmp_path/'cut.vtp'
    target.write_bytes(content.content)
    reader = vtk.vtkXMLPolyDataReader()
    reader.SetFileName(str(target))
    reader.Update()
    assert reader.GetOutput().GetNumberOfPoints()>0
    assert reader.GetOutput().GetPointData().GetArray('temperature') is not None
    if os.environ.get('VIS_TEST_OUTPUT'):
        (dest/'cut.vtp').write_bytes(content.content)
        (dest/'field.vtk').write_bytes(original)
    created = post(exports,revision=1,options={'format':'png','width':512,'height':384})
    path = exports + '/' + created['export_id']
    for _ in range(100):
        state = c.get(path,headers=AUTH,params=args).json()
        if state.get('status') != 'running':
            break
        time.sleep(.2)
    assert state['status']=='succeeded', state
    download = path+'/files/'+state['files'][0]['name']
    assert c.get(download,headers=AUTH,params=args).content.startswith(b'\x89PNG')
    service.result = {'actions':['view']}
    assert c.get(download,headers=AUTH,params=args).status_code == 403

    # 关闭三维会话后，换只读委托操作号和新上下文仍能查询已保存的对象。
    service.operation = 'receipt-read'
    new_context = grant(service)
    query = {'context_id': new_context}
    endpoint = '/api/task-workspace/operations/' + OP
    receipt = c.get(endpoint, params=query, headers=AUTH)
    assert receipt.status_code == 200, receipt.text
    assert receipt.json()['status'] == 'completed'
    assert receipt.json()['workspace_revision'] == 1
    assert receipt.json()['aliases']['cut']['id'] == cut
    assert receipt.json()['objects'][1]['id'] == cut
    assert service.calls[-1]['action'] == 'view' and service.calls[-1]['route'] == 'V56'
    assert c.get(endpoint, params=query).status_code in (401, 403)
    service.result = {'user': {'id':'bob'}}
    assert c.get(endpoint, params=query, headers=AUTH).status_code == 403
    bob = grant(service)
    assert c.get(endpoint, params={'context_id': bob}, headers=AUTH).json()['status'] == 'none'
    service.result = {}
    assert c.get(endpoint + '-missing', params=query, headers=AUTH).json()['status'] == 'none'

    # 视角修改不增加场景修订，但独立发布工作区修订。无需再显式保存。
    service.operation = 'op_' + 'b'*32
    edit = session(restore_task_workspace=True, workspace_revision=1)
    lock = post(edit + '/workspace/lock', action='acquire')
    change = dict(request_id=service.operation, expected_workspace_revision=1, expected_scene_revision=0,
                  fencing_token=lock['fencing_token'], commands=[dict(operation='camera', view=0, direction='+x')])
    result = post(edit + '/commands/batch', **change)
    assert result['workspace_revision'] == 2 and not result['aliases']
    assert close(edit).is_success
    saved = c.get('/api/task-workspace/operations/' + service.operation, params=query, headers=AUTH).json()
    assert saved['status'] == 'completed' and saved['workspace_revision'] == 2
    assert not saved['objects']

    # 指定修订中的网格已丢失，返回来源与受影响切面，禁止泄露路径或启动半成品。
    (folder / 'field.vtk').write_bytes(b'replaced')
    assert c.get(raw,headers=AUTH,params=args).status_code in (404,409)
    (folder / 'field.vtk').unlink()
    unavailable = c.get('/api/visualizations',headers=AUTH,params={**args,'include_assets':True})
    assert unavailable.status_code == 200 and unavailable.json()['assets'][0]['nodes'][0]['action']=='unavailable'
    gone = c.get('/api/visualizations/workspace', headers=AUTH, params={**args,'revision':1})
    assert gone.status_code==409 and gone.json()['code']=='workspace_restore_incomplete'
    restore = dict(**query, read_only=True, restore_task_workspace=True, strict_restore=True, workspace_revision=2)
    before = set(service.runtime.sessions.items)
    response = c.post('/api/phys/sessions', headers=AUTH, json=restore)
    assert response.status_code == 409, response.text
    failure = response.json()
    assert failure['code'] == 'workspace_restore_incomplete'
    assert any(i['kind'] == 'source' and i['reason'] == 'source_missing' for i in failure['issues']), response.text
    assert any(i['id'] == cut and i['reason'] == 'dependency_unavailable' for i in failure['issues'])
    assert 'field.vtk' not in response.text and str(tmp_path) not in response.text
    # 作业清单刷新后，来源完全不在该作业中也必须失败。
    (job / 'run_report.json').unlink()
    refreshed = c.post('/api/phys/sessions', headers=AUTH, json=restore)
    assert refreshed.status_code == 409 and 'job_result_unavailable' in refreshed.text, refreshed.text
    assert set(service.runtime.sessions.items) == before
    assert c.get(endpoint, params=query, headers=AUTH).json()['status'] == 'completed'
    assert c.post('/api/phys/sessions', headers=AUTH, json={**restore, 'strict_restore': False}).status_code == 422
    assert c.post('/api/phys/sessions', headers=AUTH, json={**restore, 'workspace_revision': 99}).status_code == 404
    service.status = 403
    assert c.post('/api/phys/sessions', headers=AUTH, json=restore).status_code == 403
    assert c.get(endpoint, params=query, headers=AUTH).status_code == 403


def test_receipt_during_batch_and_after_rollback(service, monkeypatch):
    """同上下文查在途操作不等待写锁，失败不产生成功修订。"""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from ai4e_viz.modules.visPhysField import application

    cid = grant(service)
    args = dict(context_id=cid)
    c = service.client
    sid = c.post('/api/phys/sessions', headers=AUTH, json=args).json()['session_id']
    base = '/api/phys/sessions/' + sid
    lock = c.post(base + '/workspace/lock', headers=AUTH, json={**args, 'action': 'acquire'}).json()
    payload = dict(**args, request_id=OP, expected_scene_revision=0, expected_workspace_revision=0,
                   fencing_token=lock['fencing_token'], commands=[dict(operation='camera', direction='invalid')])
    endpoint = '/api/task-workspace/operations/' + OP
    entered, go = Event(), Event()
    execute = application._execute_batch

    def pause(*pos):
        """只延迟执行，保留真实 VTK 校验、事务与错误处理。"""
        entered.set()
        assert go.wait(8)
        return execute(*pos)

    monkeypatch.setattr(application, '_execute_batch', pause)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(c.post, base + '/commands/batch', headers=AUTH, json=payload)
        try:
            assert entered.wait(5)
            assert c.get(endpoint, headers=AUTH, params=args).json()['status'] == 'running'
        finally:
            go.set()
        result = pending.result(timeout=8)
    assert result.status_code == 422 and result.json()['rolled_back']
    assert c.get(endpoint, headers=AUTH, params=args).json() == {'status': 'failed', 'request_id': OP}
    assert not c.get('/api/task-workspace', headers=AUTH, params=args).json()['exists']
    payload['request_id'] = 'different-op'
    assert c.post(base + '/commands/batch', headers=AUTH, json=payload).status_code == 409
    # 新对象无别名时，查询仍应返回对应的步骤和对象编号。
    assert c.delete(base, headers=AUTH, params=args).is_success
    service.operation = 'op_' + 'c'*32
    sid = c.post('/api/phys/sessions', headers=AUTH, json=args).json()['session_id']
    base = '/api/phys/sessions/' + sid
    lock = c.post(base + '/workspace/lock', headers=AUTH, json={**args, 'action':'acquire'}).json()
    payload.update(request_id=service.operation, fencing_token=lock['fencing_token'], commands=[{'operation': 'view_create'}])
    created = c.post(base + '/commands/batch', headers=AUTH, json=payload)
    assert created.status_code == 200, created.text
    assert c.delete(base, headers=AUTH, params=args).is_success
    result = c.get('/api/task-workspace/operations/' + service.operation, headers=AUTH, params=args).json()
    assert result['status'] == 'completed' and not result['aliases']
    assert result['objects'][0]['index'] == 0 and 'view_id' in result['objects'][0]


def test_strict_restore_multiple_assets_and_scope():
    """一次返回多个失效对象和关联窗口，禁止返回路径或解释越权资源。"""
    from ai4e_viz.modules.visSession import WorkspaceRestoreIncomplete, prepare_restore_plan

    context = {'auth_mode': 'delegated', 'scope': TASK}
    saved = {**TASK, 'workspace_ui': {
        'data_assets': [{'key': 'chart'}, {'key': 'runs:/private/item.vtk'}],
        'data_windows': [{'key': 'panel', 'assets': ['chart']}],
    }}
    with pytest.raises(WorkspaceRestoreIncomplete) as failure:
        prepare_restore_plan(context, saved, strict_restore=True)
    assert failure.value.issues == [
        {'kind': 'asset', 'id': 'chart', 'reason': 'binding_missing'},
        {'kind': 'asset', 'id': 'asset:1', 'reason': 'binding_missing'},
        {'kind': 'window', 'id': 'panel', 'reason': 'dependency_unavailable'},
    ]
    with pytest.raises(PermissionError):
        prepare_restore_plan(context, {**saved, 'task_id': 'other'}, strict_restore=True)


def test_http_disconnect_replay(service, monkeypatch):
    """实际关闭 TCP 连接后，换上下文查回执，同号重试只提交一次。"""
    c, cid = service.client, grant(service)
    args = dict(context_id=cid)
    def post(path, **data):
        """保持同一工具授权。"""
        res = c.post(path, headers=AUTH, json={**args, **data})
        assert res.is_success, res.text
        return res.json()
    def session(**kw):
        """创建目标私有会话。"""
        return '/api/phys/sessions/' + post('/api/phys/sessions', **kw)['session_id']
    def close(path):
        """只关闭本操作创建的会话。"""
        return c.delete(path, params=args, headers=AUTH)
    other = session()
    locked = post(other+'/workspace/lock', action='acquire')
    change = dict(request_id=OP, expected_scene_revision=0, expected_workspace_revision=0,
                  fencing_token=locked['fencing_token'], commands=[{'operation':'view_create'}])
    import socket,threading,uvicorn
    from ai4e_viz.modules.visPhysField import application
    started=threading.Event(); proceed=threading.Event(); finished=threading.Event()
    real=application._execute_batch
    outcome=[]
    def gated(*pos,**kw):
        """让客户端在进入执行后断线，保持真实工作进程和提交路径。"""
        started.set()
        assert proceed.wait(5)
        try:
            result=real(*pos,**kw)
            outcome.append(result)
            return result
        finally: finished.set()
    monkeypatch.setattr(application,'_execute_batch',gated)
    config=uvicorn.Config(app,host="127.0.0.1",port=0,lifespan="off",access_log=False,log_level="warning")
    sock=config.bind_socket()
    server=uvicorn.Server(config)
    thread=threading.Thread(target=server.run,kwargs=dict(sockets=[sock]),daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if server.started:break
            time.sleep(.025)
        assert server.started
        body=json.dumps({**args,**change}).encode()
        headers='POST '+other+'/commands/batch HTTP/1.1\r\nHost: 127.0.0.1\r\nAuthorization: Bearer '+TOKEN+'\r\nContent-Type: application/json\r\nContent-Length: '+str(len(body))+'\r\n\r\n'
        with socket.create_connection(sock.getsockname(),timeout=5) as client:
            client.sendall(headers.encode()+body)
            assert started.wait(5)
        time.sleep(.25)
        endpoint='/api/task-workspace/operations/' + OP
        with httpx.Client(base_url='http://127.0.0.1:'+str(sock.getsockname()[1]),trust_env=False,timeout=3) as http:
            reading=http.get(endpoint,params=args,headers=AUTH).json()
            assert reading['status']=='running'

        proceed.set()
        assert finished.wait(15)
        assert outcome[0]['workspace_revision']==1 and not outcome[0]['replayed']
    finally:
        proceed.set();server.should_exit=True;thread.join(5);sock.close()
    monkeypatch.setattr(application,'_execute_batch',real)
    assert close(other).is_success
    new_context=grant(service)
    status=c.get(endpoint,params=dict(context_id=new_context),headers=AUTH).json()
    assert status['status']=='completed' and status['workspace_revision']==1
    again=session(restore_task_workspace=True,workspace_revision=1)
    reply=post(again+'/commands/batch',**change)
    assert reply['replayed'] and reply['workspace_revision']==1
    assert close(again).is_success


def test_versioned_data_download(service, tmp_path):
    """表格、媒体和序列子件按任务清单下载，旧引用、符号链接和别的任务均不可取。"""
    job = tmp_path / 'runs/id/p/t/v1-r1/job'
    folder = job / 'outputs/solver/attempts/1'
    folder.mkdir(parents=True)
    (job / 'run_report.json').write_text('{"ok":true}')
    expected = {'samples.csv': b'step,loss\n1,0.3\n', 'plot.png': b'\x89PNG\r\n', 'flow.mp4': b'ftyp'}
    for name, content in expected.items():
        (folder / name).write_bytes(content)
    hidden = tmp_path / 'not-in-task.csv'
    hidden.write_bytes(b'should never be read')
    (folder / 'other.csv').symlink_to(hidden)
    c = service.client
    params = dict(context_id=grant(service))
    rows = c.get('/api/job-results', headers=AUTH, params=params).json()['items']
    assert {row['name'] for row in rows} == set(expected)
    for row in rows:
        url = '/api/task-workspace/files/' + row['files'][0]['file_id']
        assert c.get(url, headers=AUTH, params=params).content == expected[row['name']]
        service.result = {'task_id':'other'}
        assert c.get(url, headers=AUTH, params=params).status_code==403
        service.result = {}
        path = folder / row['name']
        path.unlink()
        path.symlink_to(hidden)
        denied = c.get(url, headers=AUTH, params=params)
        assert denied.status_code == 404 and hidden.read_bytes() not in denied.content
