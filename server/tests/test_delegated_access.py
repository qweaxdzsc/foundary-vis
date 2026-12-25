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

TOKEN = 'dgt_' + 'v' * 24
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
        body['coarse'] = body['action']
        body['action'] = body['subaction']
        state.calls.append(body)
        data = dict(**TASK, user_id='alice', workspace_id='w', archived=False, expires_at=state.expires,
                    allowed=True, allowed_actions=[body['action']], audit_id='d', operation_id=getattr(state,'operation','op-test'), subaction=body['action'], audience='vis')
        if getattr(state, 'reject_at', None) == len(state.calls):
            return httpx.Response(200, json=dict(allowed=False, status=403))
        if state.status == 403 or ('allowed_actions' in state.result and body['action'] not in state.result['allowed_actions']):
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
    for key in ('user_id', 'workspace_id', 'project_id', 'task_id', 'audience'):
        service.result = {key: 'other'}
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
    service.result = {'allowed_actions': ['vis.read']}
    c, cid = service.client, grant(service)
    data = {'context_id': cid}
    assert c.get('/api/visualizations', params=data, headers=AUTH).status_code == 200
    assert c.post(PATH, headers=AUTH, json={**data, **TASK, 'task_id': 'other'}).status_code == 403
    for path, action in [('phys/sessions', 'edit'), ('visualizations', 'edit'),
                         ('phys/sessions/s/workspace/lock', 'takeover'), ('phys/sessions/s/workspace/save', 'edit'),
                         ('visualizations/v/exports', 'export')]:
        res = c.post('/api/' + path, headers=AUTH, json={**data, 'action': 'takeover'})
        assert res.status_code == 403 and service.calls[-1]['action'] == 'vis.' + action
    assert c.get('/api/visualizations/v/exports/e/files/a', headers=AUTH, params=data).status_code == 403
    assert service.calls[-1]['action'] == 'vis.download'
    assert c.get('/api/internal/projects/p/tasks/t/visualizations', headers=AUTH, params=data).status_code == 403
    assert c.post('/api/task-workspace/surface', headers=AUTH, json={**data, 'revision': 3, 'node': 'cut'}).status_code == 422
    assert service.calls[-1]['resource']['body']['node'] == 'cut'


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
    base = session()
    lock = post(base+'/workspace/lock',action='acquire')
    payload = dict(request_id='slice-a', expected_scene_revision=0, expected_workspace_revision=0,
                   fencing_token=lock['fencing_token'], commands=[
        {'operation':'import_job_results', 'artifact_ids':[artifact['artifact_id']], 'as':'flow'},
        {'as':'cut','operation':'object_create','input':'$flow.source_id','type':'slice',
         'use_defaults':True,'parameters':{'normal':[0,0,1]}},
        {'operation':'display','id':'$cut.id','view':0,'field':{'name':'temperature','association':'point'}},
        {'operation':'camera','view':0,'direction':'iso'}])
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
    service.operation = 'op-test'
    service.result = {'allowed_actions':['vis.read']}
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
    service.result = {'allowed_actions':['vis.read']}
    assert c.get(download,headers=AUTH,params=args).status_code == 403
