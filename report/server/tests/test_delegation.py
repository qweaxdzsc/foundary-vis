"""委托认证的实际 Report HTTP 路由、数据库和后台操作。仅替换授权服务和来源网络。"""
import json
import time
from types import SimpleNamespace

import httpx
import pytest

from ai4e_report.adapters.control import Credentials
from ai4e_report.adapters.control.delegation import Grant
from ai4e_report.infrastructure.errors import ReportError

BASE = '/report/api/projects/p1/tasks/t1'
TOKEN = 'header.payload.signature'
AUTH = {'authorization': 'Bearer ' + TOKEN}
JOB = {'key': 'j1', 'run_id': 'run_1', 'version_id': 'v1', 'revision': 1}


@pytest.fixture
def authz(monkeypatch):
    """受控核验器记录实际动作，可在采集过程中撤权。"""
    monkeypatch.setenv('REPORT_DELEGATION_ENABLED', '1')
    monkeypatch.setenv('REPORT_DELEGATION_URL', 'https://auth.test/check')
    monkeypatch.setenv('REPORT_DELEGATION_SERVICE_TOKEN', 'service-only')
    state = SimpleNamespace(status=200, changes={}, calls=[], expires=time.time() + 250)

    async def check(self, request):
        """只受理目标服务的委托与独立内省身份。"""
        assert str(request.url) == 'https://auth.test/check' and request.method == 'POST'
        assert request.headers['authorization'] == 'Bearer service-only'
        assert 'cookie' not in request.headers and 'x-delegation-service' not in request.headers
        data = json.loads(request.content)
        assert data.pop("credential").count(".") == 2
        assert set(data) <= {"project_id","task_id","route","operation","report","action","objects","need"}
        state.calls.append(data)
        children = {k: dict(token=f"head.{k}.child", source="report", audience=k, expires_at=state.expires)
                    for k in data["need"]}
        result = dict(allowed=True, audit_id='test', operation_id='op_'+'a'*32, expires_at=state.expires,
                      actions=[data['action']], archived=False, user={'id':'alice'}, report=data.get('report'),
                      source="external", credentials=children, workspace_id='team1', project_id='p1', task_id='t1')
        if state.status in (401,403):
            return httpx.Response(200, json=dict(allowed=False, status=state.status))
        if 'actions' in state.changes and data['action'] not in state.changes['actions']:
            return httpx.Response(200, json=dict(allowed=False, status=403))
        return httpx.Response(state.status, json={**result, **state.changes})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, 'handle_async_request', check)
    return state


@pytest.fixture
def url(client, writer):
    """保留网页登录，验证两类身份访问同一份报告。"""
    return BASE + '/reports/' + client.post(BASE + '/reports', headers=writer, json={'request_id': 'new'}).json()['id']


def test_off_by_default(client, url, writer, monkeypatch):
    """关闭开关不能把双凭据请求降级为有效网页请求。"""
    monkeypatch.delenv('REPORT_DELEGATION_ENABLED', raising=False)
    assert client.get(url, headers=AUTH).status_code == 401
    assert client.get(url, headers={**writer, **AUTH}).status_code == 401
    assert client.get(url, headers=writer).status_code == 200


def test_credentials(client, authz, url, writer):
    """歧义身份、个人令牌、跨站和错误来源在调用 Control 前拒绝。"""
    for h in [{**writer, **AUTH}, {**AUTH, 'x-control-token': 'service'}, list(AUTH.items()) * 2,
              {'authorization': 'Bearer fat_personal'}, {'authorization': 'Basic me'}]:
        assert client.get(url, headers=h).status_code == 401
    assert client.get(url, headers={**AUTH, 'origin': 'https://other.test'}).status_code == 403
    assert not authz.calls


@pytest.mark.parametrize('changes, status', [
    ({'report': 'wrong'}, 403), ({'allowed': False, 'status': 403}, 403), ({'allowed': False}, 503), ({'task_id': 't2'}, 403),
    ({'project_id': 'other'}, 403), ({'user': {'id':''}}, 503), ({'archived': 'false'}, 503),
    ({'actions': ['export']}, 403), ({'expires_at': 0}, 401),
    ({'expires_at': 9999999999}, 503), ({'audit_id': ''}, 503), ({'operation_id': ''}, 503),
])
def test_scope(client, authz, url, changes, status):
    """不接受越权、超时、错误主体及不完整决定。"""
    authz.changes = changes
    result = client.get(url, headers=AUTH)
    assert result.status_code == status and TOKEN not in result.text


def test_actions(client, authz, url):
    """只读可以打开报告，但不能通过 RPC 写入、导出、发布、续取或下载。"""
    authz.changes['actions'] = ['view']
    assert client.get(url, headers=AUTH).json()['capabilities'] == {'edit': False, 'export': False}
    for tool, args, action in [('apply', {}, 'edit'), ('query', {'job': 'j1'}, 'edit'),
                               ('export', {}, 'export')]:
        res = client.post(url + '/mcp', json={'jsonrpc': '2.0', 'method': 'tools/call', 'id': 1,
                          'params': {'name': 'report.' + tool, 'arguments': args}}, headers=AUTH)
        assert res.status_code == 403 and authz.calls[-1]['action'] == action
    assert client.get(url + '/exports/xxx/file', headers=AUTH).status_code == 403
    assert client.post(url + '/operations/xxx/resume', headers=AUTH).status_code == 403
    assert client.post(url + '/publications', headers=AUTH, json={'request_id': 'x', 'expected_revision': 1}).status_code == 403
    authz.changes = {'archived': True}
    assert client.post(BASE + '/reports', headers=AUTH, json={'request_id': 'x'}).status_code == 403
    authz.status = 302
    assert client.get(url, headers=AUTH).status_code == 503


def wait_result(client, path, headers):
    """只等待本地异步处理，不访问外网。"""
    for _ in range(100):
        value = client.get(path, headers=headers).json()
        if value['status'] not in ('queued', 'running'):
            return value
        time.sleep(.01)
    raise AssertionError('异步任务未结束')


def test_export(client, authz, url, tmp_path):
    """生成与下载分别核验，生成成功不代表可下载。"""
    (tmp_path / 'offline-shell.html').write_text('<html><head></head><body>测试阅读器</body></html>')
    svc = client.app.state.exports
    svc.settings = svc.settings.model_copy(update={'web_root': tmp_path})
    op = client.post(url + '/exports', headers=AUTH, json={'request_id': 'e1', 'expected_revision': 1, 'format': 'html'})
    assert op.status_code == 202, op.text
    path = url + '/exports/' + op.json()['id']
    assert wait_result(client, path, AUTH)['status'] == 'succeeded'
    authz.changes['actions'] = ['export']
    assert client.get(path + '/file', headers=AUTH).status_code == 403
    authz.changes['actions'] = ['download']
    assert client.get(path + '/file', headers=AUTH).status_code == 200


def test_resume(client, authz, url, monkeypatch, writer, tmp_path):
    """在采集后撤权，不提交结果。原主体取得新凭据后沿用原操作。"""
    async def collect(actor, credentials, payload, checkpoint):
        """模拟采集期间的过期。"""
        assert '_delegated_owner' not in payload
        if credentials.grant.token == TOKEN:
            authz.status = 401
        return {'kind': 'job-info'}, {}

    monkeypatch.setattr(client.app.state.snapshots.producer, 'collect', collect)
    op = client.post(url + '/snapshots', headers=AUTH, json={'request_id': 'sn', 'job': JOB, 'kind': 'job-info'})
    assert op.status_code == 202
    path = url + '/operations/' + op.json()['id']
    result = wait_result(client, path, writer)
    assert result['status'] == 'needs_login' and result['snapshot_id'] is None
    assert client.post(path + '/resume', headers=writer).status_code == 403
    authz.status = 200
    fresh = {'authorization': 'Bearer header.new.signature'}
    for field in ('user', 'workspace_id', 'operation_id'):
        authz.changes = {field: {'id':'other'} if field=='user' else 'different'}
        assert client.post(path + '/resume', headers=fresh).status_code == 403
    authz.changes = {}
    assert client.post(path + '/resume', headers=fresh).status_code == 202
    assert wait_result(client, path, fresh)['status'] == 'succeeded'
    for f in tmp_path.rglob('*'):
        if f.is_file():
            assert TOKEN.encode() not in f.read_bytes()


def test_children(authz):
    """跨受众不能复用父令牌，不能发到 HTTP，目录和会话按请求隔离。"""
    g = Grant('report', TOKEN, 'report.read', {'route':'catalog','endpoint':'R03','source':'visualizations'})
    children = {k: dict(audience=k, token='head.' + k + '.sig', expires_at=authz.expires, source='report')
                for k in ('control', 'vis')}
    decision = dict(allowed=True, actions=['view'], report=None, audit_id='1', operation_id='op_'+'a'*32, source='external',
                    archived=False, user={'id':'a'}, task_id='t', project_id='p', workspace_id='w',
                    expires_at=authz.expires, credentials=children)
    g._validate(decision, 'p', 't')
    creds = Credentials.delegated(g)
    assert TOKEN not in repr(creds) and TOKEN not in repr(g)
    assert creds.cache_key() != Credentials.delegated(g).cache_key()
    for key in children:
        assert creds.headers(key, 'https://test') == {'authorization': 'Bearer ' + children[key]['token']}
    with pytest.raises(ReportError):
        creds.headers('vis', 'http://vis')
    from ai4e_report.adapters.control.delegation import Denied
    children['vis']['token'] = TOKEN
    with pytest.raises(Denied):
        g._validate(decision, 'p', 't')


def test_verify_service_failure_and_rejected_operation(client,url,authz,monkeypatch):
    async def service_error(self,request):
        return httpx.Response(401)
    monkeypatch.setattr(httpx.AsyncHTTPTransport,'handle_async_request',service_error)
    assert client.get(url,headers=AUTH).status_code==503
    monkeypatch.setenv('REPORT_DELEGATION_URL','http://unsafe.test')
    assert client.get(url,headers=AUTH).status_code==503


def test_control_tools_and_confirmation(client, authz, url):
    """对应 Control 的入口、动作、稳定操作号和整稿保护。"""
    def call(name, arguments):
        """仅使用委托入口。"""
        body = {'jsonrpc':'2.0','method':'tools/call','id':1,
                'params':{'name':'report.'+name,'arguments':arguments}}
        return client.post(url+'/mcp', headers=AUTH, json=body)

    edit = {'request_id':'step-1', 'expected_revision':1, 'operations':[
        {'op':'element.add','type':'heading','text':'CAE'}]}
    first = call('apply', edit).json()['result']
    assert not first['isError'] and call('apply', edit).json()['result'] == first
    saved = json.loads(first['content'][0]['text'])
    assert saved['revision'] == 2
    assert authz.calls[-1]['route']=='R18' and authz.calls[-1]['operation']=='report.apply'
    assert authz.calls[-1]['report']==url.split('/')[-1]
    assert client.put(url+'/draft', headers=AUTH, json={'request_id':'drop','expected_revision':2,
                                                      'document':{}}).status_code == 403
    assert client.request('DELETE',url,headers=AUTH,json={'request_id':'destroy','expected_revision':2}).status_code==403
    assert client.get(url, headers=AUTH).json()['revision']==2
    assert call('inspect', {'expected_revision':2}).json()['result']['isError'] is False
    assert authz.calls[-1]['action']=='view'
    call('query', {'job':'job','items':['bad'],'request_id':'read-1'})
    assert authz.calls[-1]['action']=='edit'
    call('query', {'operation_id':'absent'})
    assert authz.calls[-1]['action']=='view'
    authz.changes={'allowed':False,'status':401,'code':'credential_revoked'}
    res=client.get(url,headers=AUTH)
    assert res.status_code==401 and 'credential_revoked' in res.text


def test_delegated_query_resume(client, authz, monkeypatch):
    """图表固化过期后换凭据续做，重试不重复生成快照。"""
    url = BASE + '/reports/' + client.post(BASE+'/reports', headers=AUTH, json={
        'request_id':'new-query', 'document':{'jobs':[JOB]}}).json()['id']
    async def catalog(*args, **kwargs):
        """目录使用固定的单条指标。"""
        return dict(items=[dict(id="m1",type="metric-curve",source=dict(kind="metric",key="loss",call_path="Train"))])
    monkeypatch.setattr(client.app.state.analysis.catalog,'catalog',catalog)
    attempts = []
    async def collect(actor, credentials, payload, checkpoint):
        """第一次读取时让委托过期，第二次允许继续。"""
        attempts.append(credentials.grant.operation_id)
        if len(attempts)==1:
            raise ReportError('credential_expired','expired',401)
        return dict(kind='metric-curve',series=[dict(key='loss',points=[dict(step=1,value=3)])]),dict(
            version_id='v1',run_id='run_1',sources=payload['sources'])
    monkeypatch.setattr(client.app.state.snapshots.producer, 'collect', collect)
    def query():
        """重发原固化请求。"""
        response = client.post(url+'/mcp', headers=AUTH, json={'id':1,'jsonrpc':'2.0','method':'tools/call',
            'params':{'name':'report.query','arguments':{'job':'j1','items':['m1'],'request_id':'q1'}}})
        return json.loads(response.json()['result']['content'][0]['text'])
    first=query()
    assert first['operation_id']==first['id']
    op=url+'/operations/'+first['id']
    assert wait_result(client,op,AUTH)['status']=='needs_login'
    assert query()['id']==first['id'] and len(attempts)==1
    fresh = {'authorization':'Bearer head.new.signature'}
    assert client.post(op+'/resume',headers=fresh).status_code==202
    final=wait_result(client,op,fresh)
    assert final['status']=='succeeded'
    assert query()['snapshot_id']==final['snapshot_id'] and len(attempts)==2
    assert client.post(op+'/resume',headers=fresh).status_code==409
