"""提供单实例SQLite连接与显式事务，不拥有业务查询。"""
from contextlib import contextmanager
import sqlite3
from pathlib import Path
from threading import RLock

from .errors import ReportError


class Database:
    """本地POSIX数据库连接和顺序迁移入口。"""

    def __init__(self, root: Path):
        """仅在显式运行目录中创建元数据文件。"""
        root.mkdir(parents=True, exist_ok=True)
        self.path = root / 'report.sqlite3'
        self._migration_lock = RLock()
        connection = sqlite3.connect(self.path, isolation_level=None)
        try:
            connection.execute('PRAGMA journal_mode=WAL')
            connection.execute('CREATE TABLE IF NOT EXISTS migrations (name TEXT PRIMARY KEY, version INTEGER NOT NULL)')
        finally:
            connection.close()

    @contextmanager
    def connect(self, *, write: bool = False):
        """按调用边界提交或回滚，不让连接泄漏到后台线程。"""
        connection = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA foreign_keys=ON')
        connection.execute('PRAGMA busy_timeout=10000')
        try:
            connection.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def migrate(self, name: str, version: int, statements: list[str]):
        """模块自己提供DDL；未知较新版本拒绝启动，不重建数据库。"""
        with self._migration_lock, self.connect(write=True) as connection:
            row = connection.execute('SELECT version FROM migrations WHERE name=?', (name,)).fetchone()
            current = row['version'] if row else 0
            if current > version:
                raise ReportError('database_version_newer', '数据库版本高于当前程序，请使用匹配的版本', 503)
            if current == version:
                return
            if current != 0 or version != 1:
                raise ReportError('migration_missing', '缺少数据库顺序迁移', 503)
            for statement in statements:
                connection.execute(statement)
            connection.execute('INSERT INTO migrations(name,version) VALUES(?,?)', (name, version))
