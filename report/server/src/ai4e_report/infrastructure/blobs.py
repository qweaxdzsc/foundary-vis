"""同盘原子提交内容寻址文件；裸摘要不是下载授权。"""
import hashlib
import os
from pathlib import Path
import re
import tempfile
from typing import Iterable

from .errors import ReportError


class BlobStore:
    """只接受字节或受控流，不接收用户文件系统路径。"""

    def __init__(self, root: Path, max_bytes: int):
        """临时目录与成功目录共用POSIX盘，保证提交原子性。"""
        self.root = root / 'blobs'
        self.pending = root / 'pending'
        self.max_bytes = max_bytes
        self.root.mkdir(parents=True, exist_ok=True)
        self.pending.mkdir(parents=True, exist_ok=True)

    def put(self, data: bytes) -> dict:
        """提交一份内存内容，复用流式预算和摘要逻辑。"""
        return self.put_chunks([data])

    def put_chunks(self, chunks: Iterable[bytes]) -> dict:
        """完整读完并同步后才公布摘要路径，失败清理本次临时文件。"""
        descriptor, temporary = tempfile.mkstemp(prefix='blob-', dir=self.pending)
        digest, size = hashlib.sha256(), 0
        try:
            with os.fdopen(descriptor, 'wb') as output:
                for chunk in chunks:
                    size += len(chunk)
                    if size > self.max_bytes:
                        raise ReportError('snapshot_too_large', '素材超过本实例允许的大小，未保存截断文件', 413)
                    digest.update(chunk)
                    output.write(chunk)
                output.flush()
                os.fsync(output.fileno())
            identity = digest.hexdigest()
            destination = self.path(identity)
            destination.parent.mkdir(parents=True, exist_ok=True)
            # 不覆盖已成功内容；并发相同内容只保留一份。
            try:
                os.link(temporary, destination)
            except FileExistsError:
                if destination.stat().st_size != size:
                    raise ReportError('blob_integrity_error', '已保存内容校验失败', 500)
            directory = os.open(destination.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
            return {'sha256': identity, 'size': size}
        finally:
            Path(temporary).unlink(missing_ok=True)

    def path(self, identity: str) -> Path:
        """从受限摘要生成内部相对键，不接受任意路径。"""
        if not re.fullmatch(r'[a-f0-9]{64}', identity):
            raise ReportError('invalid_blob_identity', '文件身份无效')
        return self.root / identity[:2] / identity

    def read(self, identity: str) -> bytes:
        """业务校验权限后读取不可变文件，并校验实际摘要。"""
        path = self.path(identity)
        if not path.is_file():
            raise ReportError('snapshot_file_missing', '固化文件缺失，请联系管理员恢复备份', 410)
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != identity:
            raise ReportError('blob_integrity_error', '固化文件摘要校验失败', 500)
        return data

    def sweep(self, retained, older_than):
        """仅清理足够旧且所有模块都未引用的摘要文件，返回删除数量。"""
        removed = 0
        for file in self.root.glob('*/*'):
            if file.is_file() and not file.is_symlink() and file.name not in retained and file.stat().st_mtime < older_than:
                self.path(file.name).unlink()
                removed += 1
        return removed
