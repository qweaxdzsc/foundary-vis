"""不可变科学资源备份恢复、共享引用和超期清理测试。"""
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
from pathlib import Path
import zipfile

import pytest
from ai4e_report.adapters.control import Actor
from ai4e_report.contracts import Document
from ai4e_report.infrastructure.backup import backup, restore
from ai4e_report.infrastructure.blobs import BlobStore
from ai4e_report.infrastructure.errors import ReportError
from ai4e_report.infrastructure.persistence import Database
from ai4e_report.modules.reports import ReportService
from ai4e_report.service.maintenance import collect


def test_backup_restores_identical_report_and_blobs(settings, tmp_path):
    """在线备份后恢复新目录，真实布局和字节保持一致，已有目录不可覆盖。"""
    database = Database(settings.data_root)
    reports = ReportService(database, settings.max_document_bytes)
    actor = Actor('u', 'p', 't', True, False)
    report = reports.create(actor, '备份报告', Document(), 'create')
    blobs = BlobStore(settings.data_root, settings.max_snapshot_bytes)
    stored = blobs.put(b'scientific-content')
    archive = tmp_path.parent / (tmp_path.name + '-backup.zip')
    result = backup(settings.data_root, archive)
    assert result['sha256'] == hashlib.sha256(archive.read_bytes()).hexdigest()
    target = tmp_path.parent / (tmp_path.name + '-restored')
    restore(archive, target)
    restored_reports = ReportService(Database(target), settings.max_document_bytes)
    assert restored_reports.read(actor, report['id']) == report
    assert BlobStore(target, settings.max_snapshot_bytes).read(stored['sha256']) == b'scientific-content'
    with pytest.raises(ReportError, match='restore_target_exists'):
        restore(archive, target)


def test_restore_rejects_manifest_corruption(settings, tmp_path):
    """错误摘要不能公布半恢复目录。"""
    database = Database(settings.data_root)
    archive = tmp_path.parent / (tmp_path.name + '-corrupt.zip')
    with zipfile.ZipFile(archive, 'w') as output:
        output.writestr('report.sqlite3', b'not-a-database')
        output.writestr('manifest.json', json.dumps({'schema': 1, 'files': {'report.sqlite3': {'size': 14, 'sha256': '0' * 64}}}))
    target = tmp_path.parent / (tmp_path.name + '-bad-restore')
    with pytest.raises(ReportError, match='backup_integrity_error'):
        restore(archive, target)
    assert not target.exists()


def test_cleanup_only_explicit_expired_soft_deleted_reports(settings):
    """清理不读取Control，不把403、断网或未知任务当作已删除。"""
    reports = ReportService(Database(settings.data_root), settings.max_document_bytes)
    actor = Actor('u', 'p', 't', True, False)
    old = reports.create(actor, '旧报告', Document(), 'old')
    active = reports.create(actor, '仍使用', Document(), 'active')
    reports.deletion(actor, old['id'], 1, 'delete')
    with reports.repository.transaction(write=True) as connection:
        connection.execute('UPDATE reports SET deleted_at=? WHERE id=?', ((datetime.now(timezone.utc) - timedelta(days=31)).isoformat(), old['id']))
    result = collect(settings)
    assert result['reports'] == 1 and result['task_deletion_detection'] == 'not_performed'
    assert reports.read(actor, active['id'])['name'] == '仍使用'
    with pytest.raises(ReportError, match='report_not_found'):
        reports.read(actor, old['id'], deleted=True)


def test_scientific_backup_and_shared_reference_survive_cleanup(settings, tmp_path, monkeypatch):
    """完整曲线和图像在复制、清理及新目录恢复后仍逐字节相同。"""
    import asyncio
    import os
    from PIL import Image
    from ai4e_report.contracts import Element, Layout
    from ai4e_report.modules.exports import ExportService
    from ai4e_report.modules.snapshots import SnapshotService
    import ai4e_report.modules.snapshots.application as snapshot_module

    class Producer:
        """只提供明确生成的上游样例，保存和引用均使用真实服务。"""
        async def collect(self, *args):
            """重复step原样保留用于备份完整性验证。"""
            return {'kind': 'metric-curve', 'series': [{'key': 'loss', 'points': [{'step': index // 2, 'timestamp': index, 'value': index / 20001} for index in range(20001)]}]}, {'run_id': 'sample-run'}

    async def scenario():
        """先备份成功报告，再释放一份引用，最后释放全部引用并重复清理。"""
        database = Database(settings.data_root)
        blobs = BlobStore(settings.data_root, settings.max_snapshot_bytes)
        reports = ReportService(database, settings.max_document_bytes)
        snapshots = SnapshotService(database, blobs, reports, Producer())
        reports.snapshots = snapshots
        actor = Actor('u', 'p', 't', True, False)
        original = reports.create(actor, '科学备份', Document(), 'create-science')
        past = (datetime.now(timezone.utc) - timedelta(days=40)).isoformat()
        with monkeypatch.context() as context:
            context.setattr(snapshot_module, 'timestamp', lambda: past)
            operation = await snapshots.create(actor, None, original['id'], 'curve', {'kind': 'metric-curve'})
            await snapshots.tasks[operation['id']]
            curve_id = snapshots.operation(actor, original['id'], operation['id'])['snapshot_id']
            image = io.BytesIO()
            Image.new('RGB', (64, 32), '#157a6e').save(image, format='PNG')
            image_id = snapshots.upload(actor, original['id'], image.getvalue(), 'image')['snapshot_id']
        document = Document(elements=[Element(id='curve', type='metric-curve', snapshots={'job': curve_id}, layout=Layout(w=12, h=12)), Element(id='image', type='upload-image', snapshots={'upload': image_id}, layout=Layout(y=12, w=6, h=6))])
        original = reports.save(actor, original['id'], 1, document, 'save-science')
        duplicate = reports.duplicate(actor, original['id'], 'copy-science')
        expected = {identity: snapshots.read(actor, duplicate['id'], identity) for identity in [curve_id, image_id]}
        archive = tmp_path.parent / (tmp_path.name + '-science.zip')
        backup(settings.data_root, archive)
        target = tmp_path.parent / (tmp_path.name + '-science-restored')
        restore(archive, target)
        restored_database = Database(target)
        restored_reports = ReportService(restored_database, settings.max_document_bytes)
        restored = SnapshotService(restored_database, BlobStore(target, settings.max_snapshot_bytes), restored_reports, None)
        restored_reports.snapshots = restored
        assert restored_reports.read(actor, duplicate['id']) == duplicate
        assert {identity: restored.read(actor, duplicate['id'], identity) for identity in expected} == expected
        image_file = expected[image_id]['data']['files'][0]['name']
        assert restored.file(actor, duplicate['id'], image_id, image_file)[1] == image.getvalue()
        points = restored.read(actor, duplicate['id'], curve_id)['data']['series'][0]['points']
        assert len(points) == 20001 and sum(points[index]['step'] == points[index - 1]['step'] for index in range(1, len(points))) == 10000
        for index, report in enumerate([original, duplicate]):
            reports.deletion(actor, report['id'], report['revision'], 'delete-' + str(index))
            with reports.repository.transaction(write=True) as connection:
                connection.execute('UPDATE reports SET deleted_at=? WHERE id=?', (past, report['id']))
            for path in blobs.root.glob('*/*'):
                os.utime(path, (0, 0))
            result = collect(settings)
            assert result['reports'] == 1
            if index == 0:
                assert snapshots.read(actor, duplicate['id'], curve_id)['data'] == expected[curve_id]['data']
                assert snapshots.file(actor, duplicate['id'], image_id, image_file)[1] == image.getvalue()
            else:
                assert result['snapshots'] == 2 and result['blobs'] >= 3
        assert collect(settings)['reports'] == 0
        await snapshots.close()
        await restored.close()
    asyncio.run(scenario())
