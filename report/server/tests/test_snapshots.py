"""验证真实SQLite和文件存储下的完整固化、续取与取消。"""
import asyncio
from pathlib import Path

import pytest

from ai4e_report.adapters.control import Actor, Credentials
from ai4e_report.contracts import Document
from ai4e_report.infrastructure.blobs import BlobStore
from ai4e_report.infrastructure.errors import ReportError
from ai4e_report.infrastructure.persistence import Database
from ai4e_report.modules.reports import ReportService
from ai4e_report.modules.snapshots import SnapshotService


class Producer:
    """只替换外部科学数据获取，快照事务与文件都用真实实现。"""

    def __init__(self, mode='normal'):
        """按场景注入一次登录失败或持续等待。"""
        self.mode = mode
        self.calls = 0

    async def collect(self, actor, credentials, payload, checkpoint):
        """检查点恢复必须先读到原始页，不能重新补造。"""
        self.calls += 1
        previous = checkpoint.load('series')
        if self.mode == 'pause' and self.calls == 1:
            checkpoint.save('series', {'record_id': 'real-record', 'pages': [[{'step': 0, 'value': 1.2}]], 'next': 'page2'}, progress={'pages': 1})
            raise ReportError('login_required', '需重新登录', 401)
        if self.mode == 'wait':
            await asyncio.Event().wait()
        if self.mode == 'pause':
            assert previous['pages'] == [[{'step': 0, 'value': 1.2}]]
        return {'kind': payload['kind'], 'api_key': 'never-persist-this', 'values': [1.2, 0.5]}, {'run_id': 'run1'}


def setup_service(tmp_path, producer):
    """建立源码外的真实数据库、文件和公开模块协作。"""
    database = Database(tmp_path)
    reports = ReportService(database, 1024 * 1024)
    snapshots = SnapshotService(database, BlobStore(tmp_path, 1024 * 1024), reports, producer)
    reports.snapshots = snapshots
    actor = Actor('writer', 'p1', 't1', True, False)
    report = reports.create(actor, '快照测试', Document(), 'new')
    return reports, snapshots, actor, report


def test_complete_snapshot_and_history_reference(tmp_path):
    """完整提交后可读，撤销宽限引用和任务范围同时生效。"""
    async def scenario():
        """在同一真实事件循环内运行操作及其生命周期。"""
        reports, snapshots, actor, report = setup_service(tmp_path, Producer())
        operation = await snapshots.create(actor, Credentials('memory-cookie', 'memory-csrf'), report['id'], 'collect1', {'kind': 'job-info', 'job': {}, 'sources': []})
        await snapshots.tasks[operation['id']]
        result = snapshots.operation(actor, report['id'], operation['id'])
        assert result['status'] == 'succeeded'
        identity = result['snapshot_id']
        data = snapshots.read(actor, report['id'], identity)
        assert data['data']['api_key'] == '[已屏蔽]'
        document = Document.model_validate({'elements': [{'id': 'e1', 'type': 'job-info', 'snapshots': {'j1': identity}}]})
        saved = reports.save(actor, report['id'], 1, document, 'save1')
        reports.save(actor, report['id'], saved['revision'], Document(), 'remove1')
        assert snapshots.read(actor, report['id'], identity)['data']['values'] == [1.2, 0.5]
        other = reports.create(Actor('writer', 'p1', 't2', True, False), '其他任务', Document(), 'new2')
        with pytest.raises(ReportError, match='snapshot_not_found'):
            snapshots.read(Actor('writer', 'p1', 't2', True, False), other['id'], identity)
        for path in tmp_path.rglob('*'):
            if path.is_file():
                assert b'never-persist-this' not in path.read_bytes()
                assert b'memory-cookie' not in path.read_bytes()
        await snapshots.close()
    asyncio.run(scenario())


def test_login_resume_keeps_partial_pages_and_is_idempotent(tmp_path):
    """凭据过期不丢已取页，续取用新凭据且重复创建不产生新操作。"""
    async def scenario():
        """用真实检查点文件跨两次取数恢复。"""
        reports, snapshots, actor, report = setup_service(tmp_path, Producer('pause'))
        payload = {'kind': 'metric-curve', 'job': {}, 'sources': []}
        first = await snapshots.create(actor, Credentials('old-cookie', 'csrf'), report['id'], 'collect1', payload)
        await snapshots.tasks[first['id']]
        assert snapshots.operation(actor, report['id'], first['id'])['status'] == 'needs_login'
        replay = await snapshots.create(actor, Credentials('old-cookie', 'csrf'), report['id'], 'collect1', payload)
        assert replay['id'] == first['id']
        await snapshots.resume(actor, Credentials('new-cookie', 'csrf'), report['id'], first['id'])
        await snapshots.tasks[first['id']]
        assert snapshots.operation(actor, report['id'], first['id'])['status'] == 'succeeded'
        assert snapshots.producer.calls == 2
        await snapshots.close()
    asyncio.run(scenario())


def test_cancel_has_no_success_snapshot(tmp_path):
    """取消进行中的生产器，旧内容不被删除且没有成功文件清单。"""
    async def scenario():
        """等待真正进入异步工作后取消。"""
        reports, snapshots, actor, report = setup_service(tmp_path, Producer('wait'))
        operation = await snapshots.create(actor, Credentials('cookie', 'csrf'), report['id'], 'collect1', {'kind': 'job-info'})
        await asyncio.sleep(0)
        result = await snapshots.cancel(actor, report['id'], operation['id'])
        assert result['status'] == 'canceled' and result['snapshot_id'] is None
        await snapshots.close()
    asyncio.run(scenario())
