"""只使用临时数据库与明确标注的Control HTTP替身。"""
import re
import httpx
import pytest
from fastapi.testclient import TestClient

from ai4e_report.infrastructure.config import Settings
from ai4e_report.service.app import create_app


def control_response(request: httpx.Request) -> httpx.Response:
    """受控替身验证转发协议，不代表真实Control集成验收。"""
    cookies = request.headers.get('cookie', '')
    if 'user=expired' in cookies:
        return httpx.Response(401)
    if 'user=denied' in cookies:
        return httpx.Response(403)
    if 'user=offline' in cookies:
        raise httpx.ConnectError('受控Control不可用', request=request)
    user = 'reader' if 'user=reader' in cookies else 'writer'
    capabilities = {'view': {'allowed': True}, 'edit': {'allowed': user == 'writer'}}
    if request.url.path.endswith('/account/profile'):
        data = {'id': user}
    elif (match := re.search(r'/projects/p1/tasks/t1/versions/(v[12])/runs/run_(\d+)$', request.url.path)):
        index = int(match[2])
        if index > 20 or match[1] != ('v1' if index < 10 else 'v2'):
            return httpx.Response(404)
        data = {'id': 'run_' + match[2], 'project_id': 'p1', 'task_id': 't1', 'version_id': match[1], 'compilation_id': 'cmp-test'}
    elif '/tasks/' in request.url.path:
        data = {'project_id': 'p1', 'task_id': request.url.path.rsplit('/', 1)[-1], 'capabilities': capabilities, 'effective_state': 'archived' if 'archived=yes' in cookies else 'active'}
    else:
        data = {'id': 'p1', 'workspace_id': 'team1', 'capabilities': capabilities, 'state': 'active'}
    return httpx.Response(200, json={'data': data})


@pytest.fixture
def settings(tmp_path):
    """为每个测试创建独立运行根。"""
    return Settings(data_root=tmp_path, control_url='https://control.example/api/v1', public_origin='https://studio.example')


@pytest.fixture
def client(settings):
    """安装真实路由、应用用例和SQLite，只替换外部Control网络。"""
    app = create_app(settings, control_transport=httpx.MockTransport(control_response))
    with TestClient(app) as value:
        yield value


@pytest.fixture
def writer():
    """显式测试身份头，不使用真实用户凭据。"""
    return {'cookie': 'user=writer; foundry_control_csrf_token=test-csrf', 'x-csrf-token': 'test-csrf', 'origin': 'https://studio.example'}
