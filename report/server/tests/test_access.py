"""覆盖任务读写、归档和下载身份边界，不代表真实账号验收。"""
import pytest

ROOT = '/report/api/projects/p1/tasks/t1/reports'


@pytest.mark.parametrize('user,status', [('expired', 401), ('denied', 403), ('offline', 503)])
def test_control_failure_is_preserved(client, writer, user, status):
    """拒绝和不可用不能降级为授权，也不能触发删除。"""
    response = client.get(ROOT, headers={**writer, 'cookie': writer['cookie'].replace('writer', user)})
    assert response.status_code == status


def test_read_only_and_archive_cannot_write(client, writer):
    """只读和归档仍可阅读，全部写入口由后端拒绝。"""
    for cookie in [writer['cookie'].replace('writer', 'reader'), writer['cookie'] + '; archived=yes']:
        headers = {**writer, 'cookie': cookie}
        assert client.get(ROOT, headers=headers).status_code == 200
        assert client.post(ROOT, headers=headers, json={'request_id': 'no-write'}).status_code == 403


def test_cross_task_ids_are_not_readable(client, writer):
    """同一用户有其他任务权限也不能跨范围使用报告身份。"""
    report = client.post(ROOT, headers=writer, json={'request_id': 'new'}).json()
    assert client.get('/report/api/projects/p1/tasks/t2/reports/' + report['id'], headers=writer).status_code == 404


def test_origin_and_double_submit_required(client, writer):
    """跨站和错误CSRF在调用上游前就拒绝。"""
    assert client.get(ROOT).status_code == 401
    assert client.get(ROOT, headers={**writer, 'origin': 'https://evil.example'}).status_code == 403
    assert client.get(ROOT, headers={**writer, 'sec-fetch-site': 'cross-site'}).status_code == 403
    assert client.get(ROOT, headers={**writer, 'x-csrf-token': 'wrong'}).status_code == 403
    browser = {'cookie': writer['cookie'], 'sec-fetch-site': 'same-origin'}
    assert client.get(ROOT, headers=browser).status_code == 200


def test_publication_view_is_fixed_sandboxed_and_task_authorized(client, writer, tmp_path):
    """新窗口历史阅读不会获得应用域权限，拒绝过期账号和跨任务身份。"""
    web = tmp_path / 'web'
    web.mkdir()
    (web / 'offline-shell.html').write_text('<html><head></head><body>测试阅读器</body></html>')
    client.app.state.exports.settings = client.app.state.exports.settings.model_copy(update={'web_root': web})
    report = client.post(ROOT, headers=writer, json={'request_id': 'publication-report', 'name': '固定标题'}).json()
    base = ROOT + '/' + report['id']
    publication = client.post(base + '/publications', headers=writer, json={'request_id': 'publish', 'expected_revision': 1}).json()
    route = base + '/publications/' + publication['id'] + '/view'
    response = client.get(route, headers=writer)
    assert response.status_code == 200
    assert 'sandbox allow-scripts allow-downloads;' in response.headers['content-security-policy']
    assert 'allow-same-origin' not in response.headers['content-security-policy']
    assert '固定标题' in response.text
    assert client.get(route, headers={**writer, 'cookie': writer['cookie'].replace('writer', 'reader')}).content == response.content
    assert client.get(route, headers={**writer, 'cookie': writer['cookie'].replace('writer', 'expired')}).status_code == 401
    assert client.get(route.replace('/tasks/t1/', '/tasks/t2/'), headers=writer).status_code == 404
