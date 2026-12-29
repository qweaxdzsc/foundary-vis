"""验证报告的持久化、查询、生命周期和并发修订。"""
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from ai4e_report.adapters.control import Actor
from ai4e_report.contracts import Document
from ai4e_report.infrastructure.errors import ReportError
from ai4e_report.infrastructure.persistence import Database
from ai4e_report.modules.reports import ReportService

ROOT = '/report/api/projects/p1/tasks/t1/reports'


def create(client, writer, name='报告', document=None, request_id=None):
    """通过真实应用HTTP入口创建受控报告。"""
    response = client.post(ROOT, headers=writer, json={'name': name, 'document': document or {}, 'request_id': request_id or uuid4().hex})
    assert response.status_code == 201, response.text
    return response.json()


def test_create_idempotence_and_revision_conflict(client, writer):
    """网络重试不重复新建，两个编辑者不互相覆盖。"""
    first = create(client, writer, request_id='new1')
    same = create(client, writer, request_id='new1')
    assert same['id'] == first['id']
    path = ROOT + '/' + first['id'] + '/draft'
    body = {'expected_revision': 1, 'request_id': 'save1', 'document': {'elements': [{'id': 'e1', 'type': 'text', 'settings': {'text': '已保存'}}]}}
    saved = client.put(path, headers=writer, json=body)
    assert saved.status_code == 200
    assert saved.json()['revision'] == 2
    assert client.put(path, headers=writer, json=body).json() == saved.json()
    conflict = client.put(path, headers=writer, json={**body, 'request_id': 'save2'})
    assert conflict.status_code == 409
    assert conflict.json()['details']['current_revision'] == 2
    assert client.get(ROOT + '/' + first['id'], headers=writer).json()['document']['elements'][0]['settings']['text'] == '已保存'
    reused = client.post(ROOT, headers=writer, json={'name': '不同意图', 'request_id': 'new1'})
    assert reused.status_code == 409


def test_pagination_filters_duplicate_delete_restore(client, writer):
    """筛选、固定分页及删除恢复使用同一持久化事实。"""
    for index in range(21):
        create(client, writer, name=f'报告{index:02}', document={'jobs': [{'key': 'j1', 'version_id': 'v1' if index < 10 else 'v2', 'revision': 1, 'run_id': f'run_{index}', 'display_name': '学习率减半' if index == 0 else ''}]})
    first = client.get(ROOT, headers=writer, params={'sort': 'name', 'direction': 'asc'}).json()
    assert first['total'] == 21 and len(first['items']) == 20
    assert len(client.get(ROOT, headers=writer, params={'page': 2}).json()['items']) == 1
    assert client.get(ROOT, headers=writer, params={'version': 'v1'}).json()['total'] == 10
    target = client.get(ROOT, headers=writer, params={'q': '学习率'}).json()['items'][0]
    copied = client.post(ROOT + '/' + target['id'] + '/duplicate', headers=writer, json={'request_id': 'copy1'}).json()
    assert copied['id'] != target['id'] and copied['document']['jobs'][0]['run_id'] == 'run_0'
    deleted = client.request('DELETE', ROOT + '/' + target['id'], headers=writer, json={'request_id': 'delete1', 'expected_revision': 1})
    assert deleted.status_code == 200
    assert client.get(ROOT + '/' + target['id'], headers=writer).status_code == 404
    assert client.get(ROOT, headers=writer, params={'deleted': True}).json()['total'] == 1
    restored = client.post(ROOT + '/' + target['id'] + '/restore', headers=writer, json={'request_id': 'restore1', 'expected_revision': 2})
    assert restored.status_code == 200 and restored.json()['deleted_at'] is None


def test_parallel_saves_have_one_winner(tmp_path):
    """真实SQLite并发写入必须只有一个预期修订成功。"""
    service = ReportService(Database(tmp_path), 1024 * 1024)
    actor = Actor('writer', 'p1', 't1', True, False)
    report = service.create(actor, '并发', Document(), 'new')

    def save(index):
        """每个线程提出基于同一旧修订的不同意图。"""
        try:
            return service.save(actor, report['id'], 1, Document(), f'save{index}')['revision']
        except ReportError as error:
            return error.code

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(save, [1, 2]))
    assert sorted(map(str, results)) == ['2', 'revision_conflict']


def test_document_size_and_snapshot_reference_are_not_trusted(client, writer):
    """客户端不能通过自造快照身份保存未验证来源。"""
    result = client.post(ROOT, headers=writer, json={'request_id': 'invalid-snapshot', 'document': {'elements': [{'id': 'e1', 'type': 'image', 'snapshots': {'j1': 'snp_other_task'}}]}})
    assert result.status_code == 403
    assert result.json()['code'] == 'snapshot_not_in_task'
    assert client.get(ROOT, headers=writer).json()['total'] == 0


def test_browser_cannot_save_unverified_job_scope(client, writer):
    """任务权限不代表能伪造其他版本作业身份并写进报告。"""
    response = client.post(ROOT, headers=writer, json={'name': '伪造作业', 'request_id': 'unverified-job', 'document': {'jobs': [{'key': 'bad', 'version_id': 'v2', 'run_id': 'run_0', 'revision': 1}]}})
    assert response.status_code == 404
    assert client.get(ROOT, headers=writer).json()['total'] == 0
