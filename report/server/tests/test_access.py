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
