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
