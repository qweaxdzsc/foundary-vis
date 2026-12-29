"""停机维护装配公开模块门面，不跨查模块私有表。"""
from datetime import datetime, timedelta, timezone
from ..infrastructure.blobs import BlobStore
from ..infrastructure.persistence import Database
from ..infrastructure.lease import RuntimeLease
from ..modules.reports import ReportService
from ..modules.snapshots import SnapshotService
from ..modules.exports import ExportService


def collect(settings):
    """取得单实例租约后清理显式软删除；Control断网或403不触发任务删除。"""
    lease = RuntimeLease(settings.data_root)
    try:
        database = Database(settings.data_root)
        blobs = BlobStore(settings.data_root, settings.max_snapshot_bytes)
        reports = ReportService(database, settings.max_document_bytes)
        snapshots = SnapshotService(database, blobs, reports, None)
        reports.snapshots = snapshots
        exports = ExportService(database, blobs, reports, snapshots, settings)
        cutoff = datetime.now(timezone.utc) - timedelta(days=settings.retention_days)
        identities = reports.expired_reports(cutoff.isoformat())
        exports.purge(identities, cutoff.isoformat())
        removed_snapshots = snapshots.purge(identities, cutoff.isoformat())
        reports.purge(identities)
        removed_blobs = blobs.sweep(snapshots.retained_blobs() | exports.retained_blobs(), cutoff.timestamp())
        return {'reports': len(identities), 'snapshots': removed_snapshots, 'blobs': removed_blobs, 'task_deletion_detection': 'not_performed'}
    finally:
        lease.close()
