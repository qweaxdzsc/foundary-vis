"""公共会话底座——任务级单人编辑租约锁与单调栅栏令牌。

核心约束：
1. 按任务键 (project_id, task_id) 维护全局唯一的排他编辑租约锁，Studio 嵌入会话与独立页会话完全共用；
2. 锁状态持久化在本地 POSIX SQLite（绝不写入 OSSFS2），并通过进程内 RLock 保证线程与多请求串行一致；
3. 支持 10s 心跳续约、30s 租约 TTL（防崩溃/断网死锁）、30s 无新资产变更空闲自动释放，以及接管/释放前的强制刷盘回调；
4. 每次授权、释放或接管均使 fencing_token 单调递增，任何携带过期令牌的迟到写请求一律拒绝（423 Locked）。
"""

from __future__ import annotations

from contextlib import closing
from datetime import UTC, datetime
import os
from pathlib import Path
import sqlite3
from threading import RLock
import time
from typing import Callable

from ai4e_viz.infrastructure.config import configured_database_path
from ai4e_viz.infrastructure.persistence.sqlite import connect, transaction
from ai4e_viz.modules.visTaskManage import task_scope_segments

DEFAULT_LEASE_TTL_SECONDS = 30.0
DEFAULT_IDLE_RELEASE_SECONDS = 30.0

_LOCK_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS vis_workspace_locks (
  task_key TEXT PRIMARY KEY,
  project_id TEXT NOT NULL,
  task_id TEXT NOT NULL,
  holder_session_id TEXT,
  holder_user_id TEXT,
  holder_username TEXT,
  holder_source TEXT,
  fencing_token INTEGER NOT NULL DEFAULT 0,
  acquired_at REAL,
  expires_at REAL,
  last_edit_at REAL,
  dirty INTEGER NOT NULL DEFAULT 0,
  saved_revision INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL
);
"""


def _positive_float_env(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
        return value if value > 0 else default
    except ValueError:
        return default


class WorkspaceLockedError(Exception):
    """任务编辑锁冲突或栅栏令牌失效异常，映射为 HTTP 423 Locked。"""

    def __init__(self, code: str, message: str, *, lock: dict, status: int = 423):
        """记录错误码、可读中文提示与最新锁状态快照。"""
        super().__init__(message)
        self.code = code
        self.message = message
        self.lock = lock
        self.status = status


class WorkspaceLockManager:
    """基于本地 SQLite + 进程内 RLock 的任务级单人编辑租约锁管理器。"""

    def __init__(
        self,
        *,
        db_path: Path | None = None,
        lease_ttl_seconds: float | None = None,
        idle_release_seconds: float | None = None,
        clock: Callable[[], float] = time.time,
        is_session_alive: Callable[[str], bool] | None = None,
    ):
        """初始化锁超时参数、可注入时钟与存活会话判定器。"""
        self._explicit_db_path = Path(db_path) if db_path is not None else None
        self._explicit_ttl = lease_ttl_seconds
        self._explicit_idle = idle_release_seconds
        self._clock = clock
        self._is_session_alive = is_session_alive
        self._rlock = RLock()

    def set_session_alive_checker(self, checker: Callable[[str], bool] | None) -> None:
        """注入会话存活判定回调，用于服务重启或孤儿会话崩溃后立即回收无效锁。"""
        with self._rlock:
            self._is_session_alive = checker

    @property
    def lease_ttl_seconds(self) -> float:
        """租约 TTL 秒数（默认 30 秒，可通过 AI4E_VIS_LOCK_TTL_SECONDS 覆盖）。"""
        if self._explicit_ttl is not None:
            return float(self._explicit_ttl)
        return _positive_float_env("AI4E_VIS_LOCK_TTL_SECONDS", DEFAULT_LEASE_TTL_SECONDS)

    @property
    def idle_release_seconds(self) -> float:
        """持锁无新资产改动空闲自动释锁秒数（默认 30 秒，可通过 AI4E_VIS_LOCK_IDLE_SECONDS 覆盖）。"""
        if self._explicit_idle is not None:
            return float(self._explicit_idle)
        return _positive_float_env("AI4E_VIS_LOCK_IDLE_SECONDS", DEFAULT_IDLE_RELEASE_SECONDS)

    def _db_path(self) -> Path:
        if self._explicit_db_path is not None:
            return self._explicit_db_path
        return configured_database_path("QODER_ASSET_DB", "QODER_SPEC_DB")

    def _ensure_table(self, conn: sqlite3.Connection) -> None:
        conn.executescript(_LOCK_SCHEMA_SQL)

    @staticmethod
    def task_key(project_id: str | None, task_id: str | None) -> tuple[str, str, str]:
        """构造统一的任务锁主键与规范化项目/任务段。"""
        proj, task = task_scope_segments(project_id, task_id)
        return f"{proj}/{task}", proj, task

    def _now(self) -> float:
        return float(self._clock())

    def _iso_now(self) -> str:
        return datetime.fromtimestamp(self._now(), tz=UTC).isoformat()

    def _fetch_row(self, conn: sqlite3.Connection, key: str) -> dict | None:
        row = conn.execute("SELECT * FROM vis_workspace_locks WHERE task_key = ?", (key,)).fetchone()
        return dict(row) if row is not None else None

    def _is_holder_dead(self, row: dict | None) -> bool:
        if not row or not row.get("holder_session_id"):
            return False
        if self._is_session_alive is None:
            return False
        return not bool(self._is_session_alive(str(row["holder_session_id"])))

    def _is_expired_or_idle(self, row: dict | None, now: float) -> tuple[bool, str | None]:
        """判定当前锁是否已因孤儿进程、租约超时或 30 秒无修改空闲而应释放。"""
        if not row or not row.get("holder_session_id"):
            return False, None
        if self._is_holder_dead(row):
            return True, "session_gone"
        expires_at = row.get("expires_at")
        if expires_at is not None and now >= float(expires_at):
            return True, "lease_expired"
        last_edit_at = row.get("last_edit_at") or row.get("acquired_at")
        if last_edit_at is not None and (now - float(last_edit_at)) >= self.idle_release_seconds:
            return True, "idle_timeout"
        return False, None

    def _format_status(
        self,
        row: dict | None,
        *,
        task_key: str,
        project_id: str,
        task_id: str,
        current_session_id: str | None = None,
        fallback_saved_revision: int = 0,
    ) -> dict:
        now = self._now()
        holder = row.get("holder_session_id") if row else None
        locked = bool(holder)
        expires_at = float(row["expires_at"]) if (row and row.get("expires_at") is not None) else None
        last_edit_at = float(row["last_edit_at"]) if (row and row.get("last_edit_at") is not None) else None
        acquired_at = float(row["acquired_at"]) if (row and row.get("acquired_at") is not None) else None
        saved_rev = max(int((row or {}).get("saved_revision") or 0), int(fallback_saved_revision or 0))
        return {
            "task_key": task_key,
            "project_id": project_id,
            "task_id": task_id,
            "locked": locked,
            "is_owner": bool(locked and current_session_id and holder == current_session_id),
            "holder_session_id": holder,
            "holder_user_id": row.get("holder_user_id") if locked else None,
            "holder_username": row.get("holder_username") if locked else None,
            "holder_source": row.get("holder_source") if locked else None,
            "fencing_token": int((row or {}).get("fencing_token") or 0),
            "acquired_at": acquired_at if locked else None,
            "expires_at": expires_at if locked else None,
            "last_edit_at": last_edit_at if locked else None,
            "dirty": bool((row or {}).get("dirty")) if locked else False,
            "saved_revision": saved_rev,
            "expires_in_seconds": round(max(0.0, expires_at - now), 2) if (locked and expires_at is not None) else 0.0,
            "idle_seconds": round(max(0.0, now - last_edit_at), 2) if (locked and last_edit_at is not None) else 0.0,
            "lease_ttl_seconds": self.lease_ttl_seconds,
            "idle_release_seconds": self.idle_release_seconds,
        }

    def _clear_holder_in_tx(self, conn: sqlite3.Connection, row: dict, *, saved_revision: int | None = None) -> dict:
        """清空持锁人并递增 fencing_token，使旧持锁人的迟到写请求全部失效。"""
        next_token = int(row.get("fencing_token") or 0) + 1
        next_saved = max(int(row.get("saved_revision") or 0), int(saved_revision or 0))
        now_iso = self._iso_now()
        conn.execute(
            """
            UPDATE vis_workspace_locks
               SET holder_session_id=NULL, holder_user_id=NULL, holder_username=NULL, holder_source=NULL,
                   fencing_token=?, acquired_at=NULL, expires_at=NULL, last_edit_at=NULL,
                   dirty=0, saved_revision=?, updated_at=?
             WHERE task_key=?
            """,
            (next_token, next_saved, now_iso, row["task_key"]),
        )
        return self._fetch_row(conn, row["task_key"])

    def _flush_callback_safe(
        self,
        on_before_release: Callable[[str, int, str], int | None] | None,
        holder_session_id: str | None,
        fencing_token: int,
        reason: str,
    ) -> int | None:
        """在锁释放或移交前调用上层刷盘回调（在锁外或安全重入下执行，避免死锁）。"""
        if on_before_release is None or not holder_session_id:
            return None
        return on_before_release(holder_session_id, fencing_token, reason)

    def status(
        self,
        project_id: str | None,
        task_id: str | None,
        *,
        current_session_id: str | None = None,
        fallback_saved_revision: int = 0,
        on_before_release: Callable[[str, int, str], int | None] | None = None,
    ) -> dict:
        """读取任务当前锁状态；若检测到已过期或空闲超限则顺带触发刷盘并释锁。"""
        self.check_expired_or_idle(project_id, task_id, on_before_release=on_before_release)
        key, proj, task = self.task_key(project_id, task_id)
        with self._rlock:
            with transaction(self._db_path()) as conn:
                self._ensure_table(conn)
                row = self._fetch_row(conn, key)
            return self._format_status(
                row,
                task_key=key,
                project_id=proj,
                task_id=task,
                current_session_id=current_session_id,
                fallback_saved_revision=fallback_saved_revision,
            )

    def check_expired_or_idle(
        self,
        project_id: str | None,
        task_id: str | None,
        *,
        on_before_release: Callable[[str, int, str], int | None] | None = None,
    ) -> tuple[bool, str | None, dict]:
        """检查单任务锁是否过期或满 30 秒空闲；命中时先刷盘原会话再释放锁。"""
        key, proj, task = self.task_key(project_id, task_id)
        stale_holder = None
        stale_token = 0
        reason = None
        with self._rlock:
            with transaction(self._db_path()) as conn:
                self._ensure_table(conn)
                row = self._fetch_row(conn, key)
                expired, reason = self._is_expired_or_idle(row, self._now())
                if not expired or row is None:
                    return False, None, self._format_status(row, task_key=key, project_id=proj, task_id=task)
                stale_holder = str(row["holder_session_id"])
                stale_token = int(row.get("fencing_token") or 0)

        # 在释放前执行刷盘回调（允许回调向 OSS 写入并调用 record_saved）
        flushed_rev = self._flush_callback_safe(on_before_release, stale_holder, stale_token, reason or "idle_timeout")

        with self._rlock:
            with transaction(self._db_path()) as conn:
                self._ensure_table(conn)
                row = self._fetch_row(conn, key)
                if row and row.get("holder_session_id") == stale_holder and int(row.get("fencing_token") or 0) == stale_token:
                    expired_again, _ = self._is_expired_or_idle(row, self._now())
                    if expired_again:
                        updated = self._clear_holder_in_tx(conn, row, saved_revision=flushed_rev)
                        return True, reason, self._format_status(updated, task_key=key, project_id=proj, task_id=task)
                return False, None, self._format_status(row, task_key=key, project_id=proj, task_id=task)

    def acquire(
        self,
        project_id: str | None,
        task_id: str | None,
        *,
        session_id: str,
        user_id: str,
        username: str,
        source: str = "standalone",
        takeover: bool = False,
        fallback_saved_revision: int = 0,
        on_before_release: Callable[[str, int, str], int | None] | None = None,
    ) -> tuple[dict, str | None]:
        """获取或接管任务唯一编辑锁，返回 (最新锁快照, 被接管的原会话 ID 或 None)。"""
        self.check_expired_or_idle(project_id, task_id, on_before_release=on_before_release)
        key, proj, task = self.task_key(project_id, task_id)
        prev_holder: str | None = None
        prev_token = 0

        # 第一阶段：若需要接管他人，先确定原持锁会话并强制刷盘 OSS，确保原会话改动 100% 落盘后再转锁。
        with self._rlock:
            with transaction(self._db_path()) as conn:
                self._ensure_table(conn)
                row = self._fetch_row(conn, key)
                if row and row.get("holder_session_id") and row["holder_session_id"] != session_id:
                    if not takeover:
                        snap = self._format_status(
                            row,
                            task_key=key,
                            project_id=proj,
                            task_id=task,
                            current_session_id=session_id,
                            fallback_saved_revision=fallback_saved_revision,
                        )
                        holder_name = snap["holder_username"] or snap["holder_user_id"] or "其他用户"
                        raise WorkspaceLockedError(
                            "workspace_locked",
                            f"当前由 {holder_name} 正在编辑该任务，请等待其保存完成或点击「接管编辑」",
                            lock=snap,
                        )
                    prev_holder = str(row["holder_session_id"])
                    prev_token = int(row.get("fencing_token") or 0)

        flushed_rev = None
        if prev_holder:
            flushed_rev = self._flush_callback_safe(on_before_release, prev_holder, prev_token, "takeover")

        # 第二阶段：在单事务内原子授予（或续约）新锁并递增 fencing_token。
        with self._rlock:
            with transaction(self._db_path()) as conn:
                self._ensure_table(conn)
                row = self._fetch_row(conn, key)
                now = self._now()
                now_iso = self._iso_now()
                if row and row.get("holder_session_id") == session_id:
                    new_expires = now + self.lease_ttl_seconds
                    saved_rev = max(int(row.get("saved_revision") or 0), int(fallback_saved_revision or 0))
                    conn.execute(
                        "UPDATE vis_workspace_locks SET expires_at=?, saved_revision=?, updated_at=? WHERE task_key=?",
                        (new_expires, saved_rev, now_iso, key),
                    )
                    updated = self._fetch_row(conn, key)
                    return (
                        self._format_status(
                            updated,
                            task_key=key,
                            project_id=proj,
                            task_id=task,
                            current_session_id=session_id,
                            fallback_saved_revision=saved_rev,
                        ),
                        None,
                    )

                if row and row.get("holder_session_id") and not takeover:
                    expired, _ = self._is_expired_or_idle(row, now)
                    if not expired:
                        snap = self._format_status(
                            row,
                            task_key=key,
                            project_id=proj,
                            task_id=task,
                            current_session_id=session_id,
                            fallback_saved_revision=fallback_saved_revision,
                        )
                        holder_name = snap["holder_username"] or snap["holder_user_id"] or "其他用户"
                        raise WorkspaceLockedError(
                            "workspace_locked",
                            f"当前由 {holder_name} 正在编辑该任务，请等待其保存完成或点击「接管编辑」",
                            lock=snap,
                        )

                old_token = int((row or {}).get("fencing_token") or 0)
                next_token = old_token + 1
                saved_rev = max(
                    int((row or {}).get("saved_revision") or 0),
                    int(fallback_saved_revision or 0),
                    int(flushed_rev or 0),
                )
                expires = now + self.lease_ttl_seconds
                conn.execute(
                    """
                    INSERT INTO vis_workspace_locks (
                      task_key, project_id, task_id,
                      holder_session_id, holder_user_id, holder_username, holder_source,
                      fencing_token, acquired_at, expires_at, last_edit_at,
                      dirty, saved_revision, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                    ON CONFLICT(task_key) DO UPDATE SET
                      project_id=excluded.project_id, task_id=excluded.task_id,
                      holder_session_id=excluded.holder_session_id,
                      holder_user_id=excluded.holder_user_id,
                      holder_username=excluded.holder_username,
                      holder_source=excluded.holder_source,
                      fencing_token=excluded.fencing_token,
                      acquired_at=excluded.acquired_at,
                      expires_at=excluded.expires_at,
                      last_edit_at=excluded.last_edit_at,
                      dirty=0,
                      saved_revision=MAX(vis_workspace_locks.saved_revision, excluded.saved_revision),
                      updated_at=excluded.updated_at
                    """,
                    (
                        key,
                        proj,
                        task,
                        session_id,
                        user_id,
                        username,
                        source,
                        next_token,
                        now,
                        expires,
                        now,
                        saved_rev,
                        now_iso,
                    ),
                )
                updated = self._fetch_row(conn, key)
                return (
                    self._format_status(
                        updated,
                        task_key=key,
                        project_id=proj,
                        task_id=task,
                        current_session_id=session_id,
                        fallback_saved_revision=saved_rev,
                    ),
                    prev_holder,
                )

    def renew(
        self,
        project_id: str | None,
        task_id: str | None,
        *,
        session_id: str,
        fencing_token: int | None = None,
        on_before_release: Callable[[str, int, str], int | None] | None = None,
    ) -> tuple[dict, bool]:
        """续约当前会话持有的锁；若已满 30 秒空闲则先自动刷盘并释放，返回 (锁状态, 是否空闲释放)。"""
        released, reason, snap = self.check_expired_or_idle(project_id, task_id, on_before_release=on_before_release)
        if released:
            return snap, reason == "idle_timeout"
        key, proj, task = self.task_key(project_id, task_id)
        with self._rlock:
            with transaction(self._db_path()) as conn:
                self._ensure_table(conn)
                row = self._fetch_row(conn, key)
                if (
                    row
                    and row.get("holder_session_id") == session_id
                    and (fencing_token is None or int(row.get("fencing_token") or 0) == int(fencing_token))
                ):
                    now = self._now()
                    conn.execute(
                        "UPDATE vis_workspace_locks SET expires_at=?, updated_at=? WHERE task_key=?",
                        (now + self.lease_ttl_seconds, self._iso_now(), key),
                    )
                    row = self._fetch_row(conn, key)
                return (
                    self._format_status(
                        row,
                        task_key=key,
                        project_id=proj,
                        task_id=task,
                        current_session_id=session_id,
                    ),
                    False,
                )

    def verify_holder(
        self,
        project_id: str | None,
        task_id: str | None,
        *,
        session_id: str,
        fencing_token: int | None = None,
    ) -> dict:
        """严格校验当前会话持有有效锁且 fencing_token 未过期，失败抛出 WorkspaceLockedError(423)。"""
        key, proj, task = self.task_key(project_id, task_id)
        with self._rlock:
            with transaction(self._db_path()) as conn:
                self._ensure_table(conn)
                row = self._fetch_row(conn, key)
                expired, _ = self._is_expired_or_idle(row, self._now())
                snap = self._format_status(
                    row,
                    task_key=key,
                    project_id=proj,
                    task_id=task,
                    current_session_id=session_id,
                )
                if not row or not row.get("holder_session_id") or expired:
                    raise WorkspaceLockedError("workspace_lock_expired", "编辑锁已过期或已释放，请重新进入编辑", lock=snap)
                if row["holder_session_id"] != session_id:
                    holder_name = snap["holder_username"] or snap["holder_user_id"] or "其他用户"
                    raise WorkspaceLockedError(
                        "workspace_locked",
                        f"当前由 {holder_name} 正在编辑，你的编辑权已失效",
                        lock=snap,
                    )
                if fencing_token is not None and int(row.get("fencing_token") or 0) != int(fencing_token):
                    raise WorkspaceLockedError(
                        "workspace_fencing_token_stale",
                        "编辑锁令牌已过期，已拦截迟到的修改请求",
                        lock=snap,
                    )
                return snap

    def mark_dirty(
        self,
        project_id: str | None,
        task_id: str | None,
        *,
        session_id: str,
        fencing_token: int | None = None,
    ) -> dict:
        """标记当前持锁会话存在未落盘资产变动，同时刷新 last_edit_at 与租约截止时间。"""
        key, proj, task = self.task_key(project_id, task_id)
        with self._rlock:
            with transaction(self._db_path()) as conn:
                self._ensure_table(conn)
                row = self._fetch_row(conn, key)
                if not row or row.get("holder_session_id") != session_id:
                    snap = self._format_status(row, task_key=key, project_id=proj, task_id=task, current_session_id=session_id)
                    raise WorkspaceLockedError("workspace_lock_required", "未持有该任务的编辑锁", lock=snap)
                if fencing_token is not None and int(row.get("fencing_token") or 0) != int(fencing_token):
                    snap = self._format_status(row, task_key=key, project_id=proj, task_id=task, current_session_id=session_id)
                    raise WorkspaceLockedError("workspace_fencing_token_stale", "编辑锁令牌已过期", lock=snap)
                now = self._now()
                conn.execute(
                    "UPDATE vis_workspace_locks SET dirty=1, last_edit_at=?, expires_at=?, updated_at=? WHERE task_key=?",
                    (now, now + self.lease_ttl_seconds, self._iso_now(), key),
                )
                updated = self._fetch_row(conn, key)
                return self._format_status(updated, task_key=key, project_id=proj, task_id=task, current_session_id=session_id)

    def record_saved(
        self,
        project_id: str | None,
        task_id: str | None,
        *,
        session_id: str,
        fencing_token: int | None,
        saved_revision: int,
    ) -> dict:
        """在 OSS 落盘成功后清除 dirty 标记并记录最新已保存修订号。"""
        key, proj, task = self.task_key(project_id, task_id)
        with self._rlock:
            with transaction(self._db_path()) as conn:
                self._ensure_table(conn)
                row = self._fetch_row(conn, key)
                if row and row.get("holder_session_id") == session_id:
                    if fencing_token is not None and int(row.get("fencing_token") or 0) != int(fencing_token):
                        snap = self._format_status(row, task_key=key, project_id=proj, task_id=task, current_session_id=session_id)
                        raise WorkspaceLockedError("workspace_fencing_token_stale", "编辑锁令牌已过期", lock=snap)
                    now = self._now()
                    next_saved = max(int(row.get("saved_revision") or 0), int(saved_revision))
                    conn.execute(
                        "UPDATE vis_workspace_locks SET dirty=0, saved_revision=?, expires_at=?, updated_at=? WHERE task_key=?",
                        (next_saved, now + self.lease_ttl_seconds, self._iso_now(), key),
                    )
                    row = self._fetch_row(conn, key)
                elif row:
                    next_saved = max(int(row.get("saved_revision") or 0), int(saved_revision))
                    conn.execute(
                        "UPDATE vis_workspace_locks SET saved_revision=?, updated_at=? WHERE task_key=?",
                        (next_saved, self._iso_now(), key),
                    )
                    row = self._fetch_row(conn, key)
                else:
                    conn.execute(
                        """
                        INSERT INTO vis_workspace_locks (task_key, project_id, task_id, fencing_token, dirty, saved_revision, updated_at)
                        VALUES (?, ?, ?, 0, 0, ?, ?)
                        """,
                        (key, proj, task, int(saved_revision), self._iso_now()),
                    )
                    row = self._fetch_row(conn, key)
                return self._format_status(
                    row,
                    task_key=key,
                    project_id=proj,
                    task_id=task,
                    current_session_id=session_id,
                    fallback_saved_revision=saved_revision,
                )

    def release(
        self,
        project_id: str | None,
        task_id: str | None,
        *,
        session_id: str,
        fencing_token: int | None = None,
        reason: str = "release",
        on_before_release: Callable[[str, int, str], int | None] | None = None,
    ) -> tuple[bool, dict]:
        """释放当前会话持有的锁；若仍有未落盘改动先执行刷盘回调再递增令牌释放。"""
        key, proj, task = self.task_key(project_id, task_id)
        held_token = None
        with self._rlock:
            with transaction(self._db_path()) as conn:
                self._ensure_table(conn)
                row = self._fetch_row(conn, key)
                if not row or row.get("holder_session_id") != session_id:
                    return False, self._format_status(row, task_key=key, project_id=proj, task_id=task, current_session_id=session_id)
                if fencing_token is not None and int(row.get("fencing_token") or 0) != int(fencing_token):
                    snap = self._format_status(row, task_key=key, project_id=proj, task_id=task, current_session_id=session_id)
                    raise WorkspaceLockedError("workspace_fencing_token_stale", "编辑锁令牌已过期", lock=snap)
                held_token = int(row.get("fencing_token") or 0)

        flushed_rev = self._flush_callback_safe(on_before_release, session_id, held_token, reason)

        with self._rlock:
            with transaction(self._db_path()) as conn:
                self._ensure_table(conn)
                row = self._fetch_row(conn, key)
                if row and row.get("holder_session_id") == session_id and int(row.get("fencing_token") or 0) == held_token:
                    updated = self._clear_holder_in_tx(conn, row, saved_revision=flushed_rev)
                    return True, self._format_status(updated, task_key=key, project_id=proj, task_id=task, current_session_id=session_id)
                return False, self._format_status(row, task_key=key, project_id=proj, task_id=task, current_session_id=session_id)

    def sweep_expired_and_idle(
        self,
        *,
        on_before_release: Callable[[str, int, str], int | None] | None = None,
    ) -> list[dict]:
        """扫描全部持锁任务，对超时或 30 秒空闲的锁执行先刷盘再释放，返回释放记录供广播通知。"""
        with self._rlock:
            with closing(connect(self._db_path())) as conn:
                self._ensure_table(conn)
                rows = conn.execute("SELECT project_id, task_id FROM vis_workspace_locks WHERE holder_session_id IS NOT NULL").fetchall()
        released_events: list[dict] = []
        for row in rows:
            released, reason, snap = self.check_expired_or_idle(
                row["project_id"],
                row["task_id"],
                on_before_release=on_before_release,
            )
            if released:
                released_events.append({"project_id": row["project_id"], "task_id": row["task_id"], "reason": reason, "lock": snap})
        return released_events


__all__ = [
    "DEFAULT_IDLE_RELEASE_SECONDS",
    "DEFAULT_LEASE_TTL_SECONDS",
    "WorkspaceLockManager",
    "WorkspaceLockedError",
]
