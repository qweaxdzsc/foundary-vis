"""验证真实POSIX文件提交、去重、预算和内容校验。"""
import pytest

from ai4e_report.infrastructure.blobs import BlobStore
from ai4e_report.infrastructure.errors import ReportError


def test_atomic_deduplication_and_failed_stream(tmp_path):
    """同内容复用，流失败没有成功文件也不留半文件。"""
    store = BlobStore(tmp_path, 1024)
    first = store.put(b'scientific-data')
    assert first == store.put_chunks([b'scientific-', b'data'])
    assert store.read(first['sha256']) == b'scientific-data'

    def failing_stream():
        """在一部分字节后注入真实读取错误。"""
        yield b'partial'
        raise OSError('受控网络断开')

    with pytest.raises(OSError):
        store.put_chunks(failing_stream())
    assert not list(store.pending.iterdir())
    assert len([path for path in store.root.rglob('*') if path.is_file()]) == 1
    with pytest.raises(ReportError, match='snapshot_too_large'):
        store.put(b'x' * 1025)
    assert not list(store.pending.iterdir())


def test_changed_file_and_path_rejected(tmp_path):
    """磁盘损坏不作为正常科学数据交付。"""
    store = BlobStore(tmp_path, 1024)
    record = store.put(b'original')
    store.path(record['sha256']).write_bytes(b'changed')
    with pytest.raises(ReportError, match='blob_integrity_error'):
        store.read(record['sha256'])
    with pytest.raises(ReportError, match='invalid_blob_identity'):
        store.read('../outside')
