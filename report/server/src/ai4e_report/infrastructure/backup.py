"""SQLite在线一致备份与不可变文件校验恢复，不读取作业目录或凭据。"""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import tempfile
import zipfile

from .errors import ReportError


def backup(root: Path, destination: Path):
    """数据库先固定一致读视图，再复制不可变文件；新增文件只形成安全超集。"""
    if not root.is_absolute() or not destination.is_absolute() or destination.exists() or destination.is_relative_to(root):
        raise ReportError('invalid_backup_path', '备份需为运行根外尚不存在的绝对文件路径')
    if not (root / 'report.sqlite3').is_file():
        raise ReportError('backup_database_missing', '报告数据库不存在')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='report-backup-', dir=destination.parent) as temporary:
        directory = Path(temporary)
        database = directory / 'report.sqlite3'
        source, target = sqlite3.connect(root / 'report.sqlite3'), sqlite3.connect(database)
        try:
            source.backup(target)
        finally:
            source.close(); target.close()
        manifest = {'schema': 1, 'created_at': datetime.now(timezone.utc).isoformat(), 'files': {}}
        output = directory / 'backup.zip'
        with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
            files = [database, *(root / 'blobs').glob('*/*')]
            for file in files:
                if not file.is_file() or file.is_symlink():
                    continue
                key = 'report.sqlite3' if file == database else file.relative_to(root).as_posix()
                digest = hashlib.sha256()
                with file.open('rb') as input, archive.open(key, 'w') as writer:
                    for chunk in iter(lambda: input.read(1024 * 1024), b''):
                        digest.update(chunk); writer.write(chunk)
                identity = digest.hexdigest()
                if key.startswith('blobs/') and identity != file.name:
                    raise ReportError('backup_integrity_error', '备份前发现文件摘要损坏，请先恢复原始备份', 500)
                manifest['files'][key] = {'sha256': identity, 'size': file.stat().st_size}
            archive.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False))
        with output.open('rb') as file:
            os.fsync(file.fileno())
        os.rename(output, destination)
    with destination.open('rb') as file:
        digest = hashlib.file_digest(file, 'sha256').hexdigest()
    return {'path': str(destination), 'files': len(manifest['files']), 'sha256': digest}


def restore(archive_path: Path, destination: Path):
    """只恢复到新目录，逐摘要校验后再原子公布，失败不触碰已有运行数据。"""
    if not destination.is_absolute() or destination.exists():
        raise ReportError('restore_target_exists', '恢复目标必须是尚不存在的绝对目录')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='report-restore-', dir=destination.parent) as temporary:
        directory = Path(temporary) / 'restored'
        directory.mkdir()
        with zipfile.ZipFile(archive_path) as archive:
            manifest = json.loads(archive.read('manifest.json'))
            if 'report.sqlite3' not in manifest.get('files', {}):
                raise ReportError('backup_database_missing', '备份不含报告数据库')
            if manifest.get('schema') != 1:
                raise ReportError('backup_version_unknown', '不支持此备份格式')
            if len(archive.namelist()) != len(set(archive.namelist())) or set(archive.namelist()) != {'manifest.json', *manifest['files']}:
                raise ReportError('backup_manifest_mismatch', '备份文件与清单不一致')
            for name, metadata in manifest['files'].items():
                relative = PurePosixPath(name)
                if relative.is_absolute() or any(part in {'..', '.'} for part in relative.parts) or '\\' in name or name != 'report.sqlite3' and not name.startswith('blobs/'):
                    raise ReportError('backup_path_invalid', '备份含不安全路径')
                output = directory / name
                output.parent.mkdir(parents=True, exist_ok=True)
                digest, size = hashlib.sha256(), 0
                with archive.open(name) as input, output.open('xb') as writer:
                    for chunk in iter(lambda: input.read(1024 * 1024), b''):
                        size += len(chunk)
                        if size > metadata['size']:
                            raise ReportError('backup_integrity_error', '恢复文件超过清单大小')
                        digest.update(chunk); writer.write(chunk)
                    writer.flush(); os.fsync(writer.fileno())
                if size != metadata['size'] or digest.hexdigest() != metadata['sha256'] or name.startswith('blobs/') and output.name != metadata['sha256']:
                    raise ReportError('backup_integrity_error', '恢复文件摘要校验失败')
        database = sqlite3.connect(directory / 'report.sqlite3')
        try:
            if database.execute('PRAGMA integrity_check').fetchone()[0] != 'ok' or database.execute('PRAGMA foreign_key_check').fetchall():
                raise ReportError('backup_database_invalid', '恢复数据库完整性校验失败')
        finally:
            database.close()
        (directory / 'pending').mkdir()
        os.rename(directory, destination)
    return {'path': str(destination), 'files': len(manifest['files'])}
