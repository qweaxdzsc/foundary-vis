"""公共会话底座——统一会话进程监管、单人编辑锁协调、四重自动保存与同任务多会话广播。

本模块将原本耦合在 visPhysField 的会话进程管理抽离为独立底座：
- Studio 嵌入会话、非 Studio 独立页会话与多标签页统一注册在本模块；
- 通过 WorkspaceLockManager 与 visTaskManage OSS 不可变修订存储，保证同一任务同时仅一会话改资产，
  且所有释放、接管、空闲超时、关闭与回收前均先将存活会话刷盘 OSS；
- 通过同任务事件广播向同一任务下的其他存活会话推送锁变更与新版本保存提醒。
"""

from __future__ import annotations

import asyncio
from copy import deepcopy
import multiprocessing as mp
import time
from threading import RLock, Timer
from typing import Literal
from uuid import uuid4

from ai4e_viz.infrastructure.process.channel import Channel
from ai4e_viz.infrastructure.process.supervisor import available_port, stop_process
from ai4e_viz.modules.visTaskManage import (
    extract_task_identity,
    list_workspace_revisions,
    read_latest_workspace,
    read_workspace_revision,
    save_task_workspace,
)

from .autoSave import (
    READONLY_OPERATIONS,
    classify_command_operation,
    classify_workspace_ui_change,
)
from .lock import WorkspaceLockManager, WorkspaceLockedError
from .persistence import extract_workspace_payload, prepare_restore_plan

_INTERNAL_ONLY_OPERATIONS = frozenset({
    "append_sources",
    "session_batch",
    "batch_preflight",
    "restore_workspace_state",
})


def _merge_unique_bindings(existing: list[dict], added: list[dict]) -> list[dict]:
    """按固定 ref 去重合并来源绑定列表，保留原顺序与最新指纹。"""
    merged = [dict(b) for b in existing or []]
    by_ref = {
        tuple((b.get("ref") or {}).get(k) for k in ("project_id", "asset_id", "revision", "member")): idx
        for idx, b in enumerate(merged)
    }
    for binding in added or []:
        key = tuple((binding.get("ref") or {}).get(k) for k in ("project_id", "asset_id", "revision", "member"))
        if key in by_ref:
            merged[by_ref[key]] = dict(binding)
        else:
            by_ref[key] = len(merged)
            merged.append(dict(binding))
    return merged


class SessionRegistry:
    """公共工作区会话监督器：进程隔离、单人租约锁、自动保存与同任务多会话协同。"""

    def __init__(
        self,
        maximum=4,
        ttl=900,
        idle=45,
        *,
        worker=None,
        prepare_worker=None,
        lock_manager: WorkspaceLockManager | None = None,
    ):
        """配置会话上限、断连回收、短空闲回收与统一任务锁管理器。"""
        self.maximum, self.ttl, self.idle = maximum, ttl, idle
        self.worker = worker
        self._prepare_worker = prepare_worker
        self._spare = None
        self._stopping = False
        self._keep_spare = False
        self.items: dict[str, dict] = {}
        self.lock = RLock()
        self.lock_manager = lock_manager or WorkspaceLockManager()
        self.lock_manager.set_session_alive_checker(self.is_session_alive)

    def is_session_alive(self, session_id: str) -> bool:
        """判定指定会话是否在当前进程注册表中存活，供锁管理器自动清理重启后的孤儿锁。"""
        with self.lock:
            item = self.items.get(session_id)
            return bool(item and item["process"].is_alive())

    @staticmethod
    def _scope_root_hint(context: dict) -> str | None:
        scope = context.get("scope") if isinstance(context, dict) else None
        return scope.get("root") if isinstance(scope, dict) else None

    def _fallback_saved_revision(self, context: dict) -> int:
        info = extract_task_identity(context)
        latest = read_latest_workspace(
            info["project_id"],
            info["task_id"],
            scope_root_hint=self._scope_root_hint(context),
        )
        return int(latest["workspace_revision"]) if latest else 0

    def _discard_spare(self, process) -> None:
        with self.lock:
            if self._spare is None or self._spare[0] is not process:
                return
            _, pipe, timer = self._spare
            self._spare = None
            timer.cancel()
            pipe.close()
            stop_process(process)

    def enable_standby(self) -> None:
        """动态授权服务最多保留一个无数据、无端口、无锁的空白 VTK 进程。"""
        self._keep_spare = True
        self.prepare_next_worker()

    def prepare_next_worker(self) -> None:
        """在容量内提前加载 VTK，非驻留模式仍在 12 秒后回收。"""
        if self._prepare_worker is None or not self.lock.acquire(blocking=False):
            return
        try:
            if self._spare and not self._spare[0].is_alive():
                self._discard_spare(self._spare[0])
            if self._stopping or self._spare or len(self.items) >= self.maximum:
                return
            if any(item.get("warmup") for item in self.items.values()):
                return
            ctx = mp.get_context("spawn")
            parent, child = ctx.Pipe()
            process = ctx.Process(target=self._prepare_worker, args=(child,), daemon=True)
            try:
                process.start()
                timer = Timer(12, self._discard_spare, args=(process,))
                timer.daemon = True
                self._spare = (process, parent, timer)
                if not self._keep_spare:
                    timer.start()
            except (OSError, RuntimeError):
                self._spare = None
                parent.close()
                if process.pid is not None:
                    stop_process(process)
            finally:
                child.close()
        except (OSError, RuntimeError):
            # 预备失败不改变授权结果，按原路径创建。
            return
        finally:
            self.lock.release()

    def _start_worker(self, bindings, spec, port, secret):
        """持有注册表锁时，一次性取走空白进程。没有可用进程时仍走原启动路径。"""
        if self._spare:
            process, parent, timer = self._spare
            self._spare = None
            timer.cancel()
            try:
                if process.is_alive():
                    parent.send((bindings, spec, port, secret))
                    return process, parent
            except (EOFError, OSError):
                pass
            parent.close()
            stop_process(process)
        ctx = mp.get_context("spawn")
        parent, child = ctx.Pipe()
        process = ctx.Process(target=self.worker, args=(child, bindings, spec, port, secret), daemon=True)
        try:
            process.start()
        except Exception:
            parent.close()
            raise
        finally:
            child.close()
        return process, parent

    def _check_warmup_capacity(self) -> None:
        """预热只用一个空闲位置，至少留一个给前台；不能为预热驱逐其他会话。"""
        if len(self.items) >= self.maximum - 1 or any(item.get("warmup") for item in self.items.values()):
            raise ValueError("phys_session_capacity")

    def create(
        self,
        context: dict,
        spec: dict,
        *,
        restore_task_workspace: bool = False,
        strict_restore: bool = False,
        workspace_revision: int | None = None,
        client_source: str = "standalone",
        warmup: bool = False,
    ) -> dict:
        """先按需解析 OSS 任务工作区并启动工作进程，核验成功后再发布会话与锁快照。"""
        if self.worker is None:
            raise ValueError("session_worker_not_configured")

        self.sweep_locks()
        task_info = extract_task_identity(context)
        scope_hint = self._scope_root_hint(context)
        effective_spec = deepcopy(spec)
        restored_ui: dict | None = None
        restored_warnings: list[str] = []
        restored_revision = 0
        restored_updated_at = None
        restored_updated_by = None
        requested_renderer = spec.get("renderer") if isinstance(spec, dict) else None

        if warmup:
            with self.lock:
                self._check_warmup_capacity()
        if client_source == "mcp" and not restore_task_workspace:
            if workspace_revision or read_latest_workspace(task_info["project_id"], task_info["task_id"],
                                                           scope_root_hint=scope_hint):
                raise ValueError("workspace_revision_conflict")
        if restore_task_workspace:
            saved_doc = (
                read_workspace_revision(task_info["project_id"], task_info["task_id"], workspace_revision, scope_root_hint=scope_hint)
                if workspace_revision is not None
                else read_latest_workspace(task_info["project_id"], task_info["task_id"], scope_root_hint=scope_hint)
            )
            if strict_restore and saved_doc is None:
                raise FileNotFoundError("workspace_not_found")
            if saved_doc is not None:
                plan = prepare_restore_plan(context, saved_doc, strict_restore=strict_restore)
                context["bindings"] = _merge_unique_bindings(context.get("bindings") or [], plan["bindings"])
                context.setdefault("source_origins", {}).update(plan["source_origins"])
                effective_spec = deepcopy(plan["spec"])
                if requested_renderer:
                    effective_spec["renderer"] = requested_renderer
                restored_ui = plan["workspace_ui"]
                restored_warnings = list(plan["restore_warnings"])
                restored_revision = int(plan["workspace_revision"] or 0)
                restored_updated_at = plan["updated_at"]
                restored_updated_by = plan["updated_by"]

        with self.lock:
            self.reap()
            if warmup:
                self._check_warmup_capacity()
            elif len(self.items) >= self.maximum:
                for sid, unused in list(self.items.items()):
                    if unused.get("warmup"):
                        self.close(sid, unused["context"]["context_id"])
                        break
            if len(self.items) >= self.maximum:
                self.reap_idle()
            if len(self.items) >= self.maximum:
                raise ValueError("phys_session_capacity")
            identity = uuid4().hex
            port = available_port()
            secret = uuid4().hex
            process, parent = self._start_worker(context["bindings"], effective_spec, port, secret)
            if not parent.poll(60):
                stop_process(process)
                parent.close()
                raise ValueError("phys_session_start_timeout")
            try:
                response = parent.recv()
            except (EOFError, OSError) as exc:
                stop_process(process)
                parent.close()
                raise ValueError("phys_worker_start_failed") from exc
            if response.get("error"):
                stop_process(process)
                parent.close()
                raise ValueError(response["error"])

            channel = Channel(parent)
            initial = response.get("state")
            if restored_ui:
                updated = channel.call({"operation": "workspace_ui_update", "workspace_ui": restored_ui})
                if initial is not None:
                    initial.update(updated)

            self.items[identity] = {
                "process": process,
                "channel": channel,
                "operation_lock": RLock(),
                "port": port,
                "secret": secret,
                "context": context,
                "task_info": task_info,
                "task_key": task_info["task_key"],
                "client_source": client_source if client_source in ("studio", "mcp") else "standalone",
                "warmup": warmup,
                "task_workspace_bound": bool(restore_task_workspace),
                "workspace_revision": restored_revision,
                "restore_warnings": restored_warnings,
                "last_seen": time.monotonic(),
                "waiters": set(),
                "pending_events": [],
            }

        if self._keep_spare:
            self.prepare_next_worker()
        lock_snap = self.lock_manager.status(
            task_info["project_id"],
            task_info["task_id"],
            current_session_id=identity,
            fallback_saved_revision=max(restored_revision, self._fallback_saved_revision(context)),
            on_before_release=self._flush_holder_before_release,
        )
        return {
            "session_id": identity,
            "status": "ready",
            # 仅 Studio 消费完整初始状态，保留旧 worker 和独立站的原有返回结构。
            "snapshot": initial["snapshot"] if initial is not None else response["result"],
            **({"initial_state": {key: value for key, value in initial.items() if key != "snapshot"}}
               if initial is not None and client_source == "studio" else {}),
            "context_id": context["context_id"],
            **({"scene_revision": initial["scene_revision"]} if client_source == "mcp" and initial is not None
               else {} if client_source == "mcp" else {"secret": secret}),
            "workspace_revision": restored_revision,
            "workspace_updated_at": restored_updated_at,
            "workspace_updated_by": restored_updated_by,
            "restore_warnings": restored_warnings,
            "lock": lock_snap,
        }

    def get(self, identity: str, context_id: str) -> dict:
        """每次调用绑定上下文，不能通过猜会话 ID 跨任务访问。"""
        with self.lock:
            item = self.items[identity]
            if item["context"]["context_id"] != context_id:
                raise ValueError("phys_session_context_mismatch")
            if not item["process"].is_alive():
                self.close(identity, context_id)
                raise ValueError("phys_session_lost")
            item["last_seen"] = time.monotonic()
            return item

    def _wake_waiters(self, waiters: list[tuple[asyncio.AbstractEventLoop, asyncio.Event]]) -> None:
        """跨线程安全唤醒挂起中的异步事件监听协程。"""
        for loop, event in waiters:
            try:
                if not loop.is_closed():
                    loop.call_soon_threadsafe(event.set)
            except RuntimeError:
                pass

    def notify(self, identity: str) -> None:
        """会话状态发生变更时立即唤醒该会话全部事件订阅者。"""
        with self.lock:
            item = self.items.get(identity)
            waiters = list(item.get("waiters") or ()) if item is not None else []
        if waiters:
            self._wake_waiters(waiters)

    def notify_task(
        self,
        project_id: str,
        task_id: str,
        *,
        event: dict,
        exclude_session_id: str | None = None,
    ) -> None:
        """向同一任务下的所有存活会话广播锁变更或新修订保存事件，唤醒其 WS 事件通道。"""
        task_key, _, _ = WorkspaceLockManager.task_key(project_id, task_id)
        all_waiters: list[tuple[asyncio.AbstractEventLoop, asyncio.Event]] = []
        with self.lock:
            for sid, item in self.items.items():
                if item.get("task_key") != task_key:
                    continue
                if exclude_session_id and sid == exclude_session_id:
                    continue
                queue = item.setdefault("pending_events", [])
                queue.append(deepcopy(event))
                if len(queue) > 32:
                    del queue[:-32]
                all_waiters.extend(item.get("waiters") or ())
        if all_waiters:
            self._wake_waiters(all_waiters)

    def drain_task_events(self, identity: str) -> list[dict]:
        """取出并清空指定会话待发送的同任务协同广播事件。"""
        with self.lock:
            item = self.items.get(identity)
            if item is None:
                return []
            events = list(item.get("pending_events") or ())
            item["pending_events"] = []
            return events

    def _flush_holder_before_release(self, holder_session_id: str, fencing_token: int, reason: str) -> int | None:
        """交接/释锁/空闲回收/关闭前兜底刷盘回调：直接从同后端存活会话提取权威状态写入 OSS。"""
        with self.lock:
            item = self.items.get(holder_session_id)
        if item is None or not item["process"].is_alive():
            return None
        context = item["context"]
        # 过期、空闲回收或交接时没有当前请求的委托，禁止后台代写。委托调用者须显式保存。
        if context.get("auth_mode") == "delegated":
            return None
        task_info = extract_task_identity(context)
        if not task_info["writable"]:
            return None
        try:
            with item["operation_lock"]:
                if self.items.get(holder_session_id) is not item or not item["process"].is_alive():
                    return None
                state = item["channel"].call({"operation": "session_state"})
                payload = extract_workspace_payload(state, context)
            saved = save_task_workspace(
                task_info["project_id"],
                task_info["task_id"],
                spec=payload["spec"],
                source_origins=payload["source_origins"],
                workspace_ui=payload["workspace_ui"],
                updated_by=task_info["username"],
                fencing_token=fencing_token,
                save_reason=f"flush:{reason}",
                scope_root_hint=self._scope_root_hint(context),
            )
            new_rev = int(saved["workspace_revision"])
            item["workspace_revision"] = new_rev
            if not saved.get("deduplicated"):
                self.notify_task(
                    task_info["project_id"],
                    task_info["task_id"],
                    event={
                        "type": "workspace_saved",
                        "workspace_revision": new_rev,
                        "updated_by": saved.get("updated_by"),
                        "updated_at": saved.get("updated_at"),
                        "save_reason": saved.get("save_reason"),
                    },
                    exclude_session_id=holder_session_id,
                )
            return new_rev
        except Exception:
            return None

    def _sync_session_if_behind(self, session_id: str, context_id: str) -> tuple[int, dict | None, list[str]]:
        """若当前会话加载的修订号落后于 OSS 最新修订，在授予写锁前强制对齐到最新已保存修订。"""
        item = self.get(session_id, context_id)
        context = item["context"]
        task_info = extract_task_identity(context)
        latest = read_latest_workspace(
            task_info["project_id"],
            task_info["task_id"],
            scope_root_hint=self._scope_root_hint(context),
        )
        if latest is None:
            return int(item.get("workspace_revision") or 0), None, []
        latest_rev = int(latest["workspace_revision"])
        current_rev = int(item.get("workspace_revision") or 0)
        if current_rev >= latest_rev:
            return current_rev, None, []
        restored = self.restore_workspace(session_id, context_id, revision=latest_rev)
        return latest_rev, restored.get("state"), restored.get("restore_warnings") or []

    def sweep_locks(self) -> list[dict]:
        """巡检全部超时或 30 秒空闲的任务锁，刷盘释锁后向同任务在线会话广播。"""
        events = self.lock_manager.sweep_expired_and_idle(on_before_release=self._flush_holder_before_release)
        for ev in events:
            self.notify_task(
                ev["project_id"],
                ev["task_id"],
                event={"type": "lock_changed", "reason": ev["reason"], "lock": ev["lock"]},
            )
        return events

    def task_workspace_info(self, context: dict, *, revision: int | None = None, current_session_id: str | None = None) -> dict:
        """查询当前任务在 OSS 的工作区修订摘要、历史修订列表与当前单人编辑锁状态。"""
        self.sweep_locks()
        task_info = extract_task_identity(context)
        scope_hint = self._scope_root_hint(context)
        latest = read_latest_workspace(task_info["project_id"], task_info["task_id"], scope_root_hint=scope_hint)
        selected = (
            read_workspace_revision(task_info["project_id"], task_info["task_id"], revision, scope_root_hint=scope_hint)
            if revision is not None
            else latest
        )
        latest_rev = int(latest["workspace_revision"]) if latest else 0
        lock_snap = self.lock_manager.status(
            task_info["project_id"],
            task_info["task_id"],
            current_session_id=current_session_id,
            fallback_saved_revision=latest_rev,
            on_before_release=self._flush_holder_before_release,
        )
        revisions = list_workspace_revisions(task_info["project_id"], task_info["task_id"], scope_root_hint=scope_hint)
        return {
            "exists": selected is not None,
            "project_id": task_info["project_id"],
            "task_id": task_info["task_id"],
            "writable": task_info["writable"],
            "workspace_revision": int(selected["workspace_revision"]) if selected else 0,
            "latest_revision": latest_rev,
            "content_hash": selected.get("content_hash") if selected else None,
            "updated_at": selected.get("updated_at") if selected else None,
            "updated_by": selected.get("updated_by") if selected else None,
            "save_reason": selected.get("save_reason") if selected else None,
            "source_count": len(((selected or {}).get("spec") or {}).get("sources") or []),
            "data_asset_count": len(((selected or {}).get("workspace_ui") or {}).get("data_assets") or []),
            "lock": lock_snap,
            "revisions": revisions,
        }

    def acquire_lock(
        self,
        session_id: str,
        context_id: str,
        *,
        takeover: bool = False,
    ) -> dict:
        """为指定会话获取或接管任务唯一编辑锁；接管前先强刷原会话至 OSS，接锁前先同步本会话至最新修订。"""
        with self.lock:
            item = self.get(session_id, context_id)
            if item.get("warmup"):
                raise PermissionError("vis_write_forbidden")
        context = item["context"]
        task_info = extract_task_identity(context)
        if not task_info["writable"]:
            raise PermissionError("vis_write_forbidden")

        fallback_rev = self._fallback_saved_revision(context)
        lock_snap, taken_over_sid = self.lock_manager.acquire(
            task_info["project_id"],
            task_info["task_id"],
            session_id=session_id,
            user_id=task_info["user_id"],
            username=task_info["username"],
            source=item.get("client_source", "standalone"),
            takeover=takeover,
            fallback_saved_revision=fallback_rev,
            on_before_release=self._flush_holder_before_release,
        )
        should_sync = bool(takeover or item.get("task_workspace_bound"))
        if should_sync:
            synced_rev, synced_state, restore_warnings = self._sync_session_if_behind(session_id, context_id)
        else:
            synced_rev, synced_state, restore_warnings = int(item.get("workspace_revision") or 0), None, []
        lock_snap = self.lock_manager.status(
            task_info["project_id"],
            task_info["task_id"],
            current_session_id=session_id,
            fallback_saved_revision=max(synced_rev, int(lock_snap.get("saved_revision") or 0)),
        )
        self.notify_task(
            task_info["project_id"],
            task_info["task_id"],
            event={
                "type": "lock_taken_over" if taken_over_sid else "lock_changed",
                "taken_over_session_id": taken_over_sid,
                "lock": {**lock_snap, "is_owner": False},
            },
            exclude_session_id=session_id,
        )
        return {
            "acquired": True,
            "fencing_token": lock_snap["fencing_token"],
            "lock": lock_snap,
            "synced_revision": synced_rev,
            "state": synced_state,
            "restore_warnings": restore_warnings,
        }

    def renew_lock(self, session_id: str, context_id: str, *, fencing_token: int | None = None) -> dict:
        """续约锁租约；若已满 30 秒无新改动空闲，先刷盘 OSS 并自动释锁后通知同任务会话。"""
        item = self.get(session_id, context_id)
        context = item["context"]
        task_info = extract_task_identity(context)
        lock_snap, idle_released = self.lock_manager.renew(
            task_info["project_id"],
            task_info["task_id"],
            session_id=session_id,
            fencing_token=fencing_token,
            on_before_release=self._flush_holder_before_release,
        )
        if idle_released:
            self.notify_task(
                task_info["project_id"],
                task_info["task_id"],
                event={"type": "lock_changed", "reason": "idle_timeout", "lock": {**lock_snap, "is_owner": False}},
            )
        return {
            "renewed": bool(lock_snap.get("is_owner")),
            "idle_released": idle_released,
            "fencing_token": lock_snap["fencing_token"],
            "lock": lock_snap,
        }

    def release_lock(self, session_id: str, context_id: str, *, fencing_token: int | None = None) -> dict:
        """主动完成编辑：若存在未落盘改动先强制刷盘 OSS，再释放锁并广播通知。"""
        item = self.get(session_id, context_id)
        context = item["context"]
        task_info = extract_task_identity(context)
        if not task_info["writable"]:
            raise PermissionError("vis_write_forbidden")
        released, lock_snap = self.lock_manager.release(
            task_info["project_id"],
            task_info["task_id"],
            session_id=session_id,
            fencing_token=fencing_token,
            reason="manual_release",
            on_before_release=self._flush_holder_before_release,
        )
        if released:
            self.notify_task(
                task_info["project_id"],
                task_info["task_id"],
                event={"type": "lock_changed", "reason": "manual_release", "lock": {**lock_snap, "is_owner": False}},
                exclude_session_id=session_id,
            )
        return {
            "released": released,
            "workspace_revision": int(item.get("workspace_revision") or lock_snap.get("saved_revision") or 0),
            "lock": lock_snap,
        }

    def save_workspace(
        self,
        session_id: str,
        context_id: str,
        *,
        fencing_token: int | None = None,
        reason: str = "autosave",
        auto_acquire: bool = False,
        receipt: dict | None = None,
    ) -> dict:
        """校验锁与栅栏令牌后将当前权威会话快照落盘 OSS 生成不可变修订，并广播同任务其他会话。"""
        item = self.get(session_id, context_id)
        context = item["context"]
        task_info = extract_task_identity(context)
        if not task_info["writable"]:
            raise PermissionError("vis_write_forbidden")

        if auto_acquire:
            acquired = self.acquire_lock(session_id, context_id, takeover=False)
            active_token = int(acquired["fencing_token"])
        else:
            holder = self.lock_manager.verify_holder(
                task_info["project_id"],
                task_info["task_id"],
                session_id=session_id,
                fencing_token=fencing_token,
            )
            active_token = int(holder["fencing_token"])

        with item["operation_lock"]:
            if self.items.get(session_id) is not item:
                raise KeyError(session_id)
            state = item["channel"].call({"operation": "session_state"})
            payload = extract_workspace_payload(state, context)

        if context.get("auth_mode") == "delegated":
            import asyncio
            from ai4e_viz.modules.dataAssets import request_grant, recheck_grant
            grant = request_grant.get()
            if not grant or grant.action != "vis.edit":
                raise PermissionError("vis_write_forbidden")
            asyncio.run(recheck_grant(grant))
        saved = save_task_workspace(
            task_info["project_id"],
            task_info["task_id"],
            spec=payload["spec"],
            source_origins=payload["source_origins"],
            workspace_ui=payload["workspace_ui"],
            updated_by=task_info["username"],
            fencing_token=active_token,
            save_reason=reason,
            **({"receipt": receipt, "verify_holder": lambda: self.lock_manager.verify_holder(
                    task_info["project_id"],task_info["task_id"],session_id=session_id,
                    fencing_token=active_token)} if receipt else {}),
            scope_root_hint=self._scope_root_hint(context),
        )
        new_rev = int(saved["workspace_revision"])
        item["workspace_revision"] = new_rev
        lock_snap = self.lock_manager.record_saved(
            task_info["project_id"],
            task_info["task_id"],
            session_id=session_id,
            fencing_token=active_token,
            saved_revision=new_rev,
        )
        if not saved.get("deduplicated"):
            self.notify_task(
                task_info["project_id"],
                task_info["task_id"],
                event={
                    "type": "workspace_saved",
                    "workspace_revision": new_rev,
                    "updated_by": saved.get("updated_by"),
                    "updated_at": saved.get("updated_at"),
                    "save_reason": saved.get("save_reason"),
                    "lock": {**lock_snap, "is_owner": False},
                },
                exclude_session_id=session_id,
            )
        return {
            "workspace_revision": new_rev,
            "content_hash": saved["content_hash"],
            "deduplicated": bool(saved.get("deduplicated")),
            "updated_at": saved.get("updated_at"),
            "updated_by": saved.get("updated_by"),
            "save_reason": saved.get("save_reason"),
            "lock": lock_snap,
        }

    def restore_workspace(
        self,
        session_id: str,
        context_id: str,
        *,
        revision: int | None = None,
    ) -> dict:
        """将当前会话同步至 OSS 最新修订或指定历史修订（不动他人锁状态）。"""
        item = self.get(session_id, context_id)
        context = item["context"]
        task_info = extract_task_identity(context)
        scope_hint = self._scope_root_hint(context)
        saved_doc = (
            read_workspace_revision(task_info["project_id"], task_info["task_id"], revision, scope_root_hint=scope_hint)
            if revision is not None
            else read_latest_workspace(task_info["project_id"], task_info["task_id"], scope_root_hint=scope_hint)
        )
        if saved_doc is None:
            with item["operation_lock"]:
                state = item["channel"].call({"operation": "session_state"})
            lock_snap = self.lock_manager.status(
                task_info["project_id"],
                task_info["task_id"],
                current_session_id=session_id,
            )
            return {
                "restored": False,
                "workspace_revision": 0,
                "restore_warnings": [],
                "state": state,
                "lock": lock_snap,
            }

        plan = prepare_restore_plan(context, saved_doc)
        context["bindings"] = _merge_unique_bindings(context.get("bindings") or [], plan["bindings"])
        context.setdefault("source_origins", {}).update(plan["source_origins"])
        with item["operation_lock"]:
            if self.items.get(session_id) is not item:
                raise KeyError(session_id)
            state = item["channel"].call({
                "operation": "restore_workspace_state",
                "bindings": context["bindings"],
                "spec": plan["spec"],
                "workspace_ui": plan["workspace_ui"],
            })
        item["task_workspace_bound"] = True
        item["workspace_revision"] = int(plan["workspace_revision"] or 0)
        item["restore_warnings"] = list(plan["restore_warnings"])
        self.notify(session_id)
        lock_snap = self.lock_manager.status(
            task_info["project_id"],
            task_info["task_id"],
            current_session_id=session_id,
            fallback_saved_revision=item["workspace_revision"],
        )
        return {
            "restored": True,
            "workspace_revision": item["workspace_revision"],
            "updated_at": plan["updated_at"],
            "updated_by": plan["updated_by"],
            "restore_warnings": plan["restore_warnings"],
            "state": state,
            "lock": lock_snap,
        }

    def ensure_can_mutate(
        self,
        session_id: str,
        context_id: str,
        *,
        fencing_token: int | None = None,
    ) -> dict | None:
        """可写会话执行资产变更前自动获取/校验单人编辑锁；只读会话返回 None 不持锁不写盘。"""
        item = self.get(session_id, context_id)
        context = item["context"]
        task_info = extract_task_identity(context)
        if not task_info["writable"]:
            return None
        current = self.lock_manager.status(
            task_info["project_id"],
            task_info["task_id"],
            current_session_id=session_id,
            on_before_release=self._flush_holder_before_release,
        )
        if current["is_owner"]:
            if fencing_token is not None and int(current["fencing_token"]) != int(fencing_token):
                raise WorkspaceLockedError("workspace_fencing_token_stale", "编辑锁令牌已过期，已拦截迟到的修改请求", lock=current)
            return current
        if current["locked"] and not current["is_owner"]:
            holder_name = current["holder_username"] or current["holder_user_id"] or "其他用户"
            if fencing_token is not None:
                raise WorkspaceLockedError(
                    "workspace_fencing_token_stale",
                    f"当前由 {holder_name} 正在编辑，你的编辑锁令牌已过期，已拦截迟到的修改请求",
                    lock=current,
                )
            raise WorkspaceLockedError(
                "workspace_locked",
                f"当前由 {holder_name} 正在编辑该任务，请等待其保存完成或点击「接管编辑」",
                lock=current,
            )
        if fencing_token is not None:
            raise WorkspaceLockedError(
                "workspace_fencing_token_stale",
                "编辑锁已释放或令牌已过期，已拦截迟到的修改请求",
                lock=current,
            )
        # 无人持锁且调用方未携带旧令牌：自动获取锁（任务绑定会话若落后于 OSS 最新修订，先自动对齐）
        acquired = self.acquire_lock(session_id, context_id, takeover=False)
        return acquired["lock"]

    def after_mutation(
        self,
        session_id: str,
        context_id: str,
        *,
        category: Literal["milestone", "debounced"],
        reason: str,
        lock_snap: dict | None,
    ) -> dict | None:
        """资产变更完成后：关键节点 0 秒立即落盘 OSS，连续微调仅标记 dirty 交由防抖/兜底落盘。"""
        if not lock_snap:
            return None
        item = self.get(session_id, context_id)
        task_info = extract_task_identity(item["context"])
        token = int(lock_snap["fencing_token"])
        self.lock_manager.mark_dirty(
            task_info["project_id"],
            task_info["task_id"],
            session_id=session_id,
            fencing_token=token,
        )
        if category == "milestone":
            return self.save_workspace(
                session_id,
                context_id,
                fencing_token=token,
                reason=f"milestone:{reason}",
                auto_acquire=False,
            )
        return None

    def command(self, identity: str, context_id: str, body: dict, *, fencing_token: int | None = None) -> dict:
        """脚本和页面使用同一个工作区命令通道；按操作三分类执行免锁浏览、微调标脏或关键点即时保存。"""
        op = body.get("operation")
        if op in _INTERNAL_ONLY_OPERATIONS:
            raise ValueError("trusted_source_binding_required")
        with self.lock:
            item = self.get(identity, context_id)
            # 只认当前上下文的首次显示，后续切换页面绝不把正式会话降级。
            command = body.get("command") if op == "session_command" else body
            if isinstance(command, dict) and command.get("operation") == "visibility" and command.get("visible") is True:
                item["warmup"] = False

        # workspace_ui_update 需要比较前后内容决定是纯切换窗口（免锁）还是增删资产/改布局（需锁）
        if op == "workspace_ui_update":
            with item["operation_lock"]:
                if self.items.get(identity) is not item:
                    raise KeyError(identity)
                before_state = item["channel"].call({"operation": "session_state"})
            category = classify_workspace_ui_change(before_state.get("workspace_ui"), body.get("workspace_ui"))
        else:
            category = classify_command_operation(body)

        lock_snap = None
        if category != "readonly":
            lock_snap = self.ensure_can_mutate(identity, context_id, fencing_token=fencing_token)

        try:
            with item["operation_lock"]:
                if self.items.get(identity) is not item:
                    raise KeyError(identity)
                result = item["channel"].call(body)
        except (TimeoutError, EOFError, BrokenPipeError, OSError, RuntimeError) as exc:
            self.close(identity, context_id)
            raise ValueError("phys_worker_timeout" if isinstance(exc, TimeoutError) else "phys_session_lost") from exc

        if op not in READONLY_OPERATIONS:
            self.notify(identity)

        if category in ("milestone", "debounced") and lock_snap is not None:
            saved_receipt = self.after_mutation(
                identity,
                context_id,
                category=category,
                reason=str(op or "command"),
                lock_snap=lock_snap,
            )
            if isinstance(result, dict):
                # 仅回传确定性标量字段（避免时间浮动破坏 v2 request_id 幂等重放等值契约）
                result["fencing_token"] = int(lock_snap["fencing_token"])
                if saved_receipt:
                    result["workspace_revision"] = saved_receipt["workspace_revision"]
                else:
                    result["workspace_revision"] = int(item.get("workspace_revision") or 0)
        return result

    def heartbeat(self, identity: str, context_id: str, *, fencing_token: int | None = None) -> dict:
        """会话续活并顺带续约本会话持有的任务锁（若空闲满 30s 则自动刷盘并释放锁）。"""
        item = self.get(identity, context_id)
        renew = self.renew_lock(identity, context_id, fencing_token=fencing_token)
        return {
            "session_id": identity,
            "status": "alive",
            "workspace_revision": int(item.get("workspace_revision") or renew["lock"].get("saved_revision") or 0),
            "idle_released": renew["idle_released"],
            "lock": renew["lock"],
        }

    def state_with_workspace(self, identity: str, context_id: str) -> dict:
        """读取权威会话快照并附加当前任务工作区修订、告警与实时编辑锁状态。"""
        item = self.get(identity, context_id)
        state = self.command(identity, context_id, {"operation": "session_state"})
        task_info = extract_task_identity(item["context"])
        lock_snap = self.lock_manager.status(
            task_info["project_id"],
            task_info["task_id"],
            current_session_id=identity,
            fallback_saved_revision=max(
                int(item.get("workspace_revision") or 0),
                self._fallback_saved_revision(item["context"]),
            ),
            on_before_release=self._flush_holder_before_release,
        )
        return {
            **state,
            "workspace_revision": int(item.get("workspace_revision") or 0),
            "restore_warnings": list(item.get("restore_warnings") or []),
            "lock": lock_snap,
        }

    def subscribe_events(self, identity: str, context_id: str) -> tuple[asyncio.AbstractEventLoop, asyncio.Event]:
        """为事件推送通道登记本会话唤醒器，避免 WebSocket 高频轮询。"""
        loop = asyncio.get_running_loop()
        event = asyncio.Event()
        waiter = (loop, event)
        with self.lock:
            item = self.get(identity, context_id)
            item.setdefault("waiters", set()).add(waiter)
        return waiter

    def unsubscribe_events(self, identity: str, waiter: tuple[asyncio.AbstractEventLoop, asyncio.Event]) -> None:
        """事件推送连接退出时注销唤醒器。"""
        with self.lock:
            item = self.items.get(identity)
            if item is not None:
                waiters = item.get("waiters")
                if waiters is not None:
                    waiters.discard(waiter)

    def list_for_context(self, context_id: str) -> list[dict]:
        """列出当前授权上下文下的全部存活物理场会话摘要（绝不暴露渲染密钥）。"""
        from ai4e_viz.modules.dataAssets import request_grant
        grant = request_grant.get()
        with self.lock:
            self.reap()
            candidates = [
                (identity, item)
                for identity, item in self.items.items()
                if item["context"]["context_id"] == context_id and item["process"].is_alive()
                and (not item["context"].get("_private_operation")
                     or grant and item["context"]["_private_operation"] == grant.operation_id)
            ]
        results: list[dict] = []
        now = time.monotonic()
        for identity, item in candidates:
            try:
                with item["operation_lock"]:
                    if self.items.get(identity) is not item or not item["process"].is_alive():
                        continue
                    summary = item["channel"].call({"operation": "session_summary"})
                    last_seen = item["last_seen"]
            except Exception:
                continue
            results.append({
                "session_id": identity,
                "status": "ready",
                "scene_revision": int(summary.get("scene_revision", 0)),
                "presentation_revision": int(summary.get("presentation_revision", 0)),
                "ui_revision": int(summary.get("ui_revision", 0)),
                "source_count": int(summary.get("source_count", 0)),
                "view_count": int(summary.get("view_count", 0)),
                "last_active_seconds_ago": round(max(0.0, now - last_seen), 3),
            })
        results.sort(key=lambda entry: entry["last_active_seconds_ago"])
        return results

    def close(self, identity: str, context_id: str) -> dict:
        """关闭并回收对应工作区；若该会话正持有任务锁，关闭前先兜底刷盘 OSS 再释放锁。"""
        waiters: list[tuple[asyncio.AbstractEventLoop, asyncio.Event]] = []
        task_info = None
        with self.lock:
            item = self.items.get(identity)
            if item:
                if item["context"]["context_id"] != context_id:
                    raise ValueError("phys_session_context_mismatch")
                task_info = extract_task_identity(item["context"])

        # 先在进程还存活时兜底刷盘并释锁，避免关闭页面丢失未保存微调改动。
        if item and task_info and item["process"].is_alive():
            try:
                released, lock_snap = self.lock_manager.release(
                    task_info["project_id"],
                    task_info["task_id"],
                    session_id=identity,
                    reason="session_close",
                    on_before_release=self._flush_holder_before_release,
                )
                if released:
                    self.notify_task(
                        task_info["project_id"],
                        task_info["task_id"],
                        event={"type": "lock_changed", "reason": "session_close", "lock": {**lock_snap, "is_owner": False}},
                        exclude_session_id=identity,
                    )
            except Exception:
                pass

        with self.lock:
            item = self.items.get(identity)
            if item:
                if item["context"]["context_id"] != context_id:
                    raise ValueError("phys_session_context_mismatch")
                self.items.pop(identity)
                waiters = list(item.get("waiters") or ())
                item["waiters"].clear()
        if waiters:
            self._wake_waiters(waiters)
        if item:
            with item["operation_lock"]:
                stop_process(item["process"])
                item["channel"].connection.close()
            if self._keep_spare:
                self.prepare_next_worker()
        return {"session_id": identity, "status": "closed"}

    def reap(self) -> None:
        """心跳只延长活动会话，断连十五分钟后释放资源；同步巡检过期/空闲锁。"""
        self.sweep_locks()
        for identity, item in list(self.items.items()):
            if time.monotonic() - item["last_seen"] > (min(self.idle, self.ttl) if item.get("warmup") else self.ttl) or not item["process"].is_alive():
                self.close(identity, item["context"]["context_id"])

    def reap_idle(self) -> None:
        """满员时回收已无心跳的短空闲会话，活动页面的心跳续约不受影响。"""
        for identity, item in list(self.items.items()):
            if time.monotonic() - item["last_seen"] > self.idle or not item["process"].is_alive():
                self.close(identity, item["context"]["context_id"])

    def shutdown(self) -> None:
        """服务退出清理全部本实例工作进程。"""
        with self.lock:
            self._stopping = True
            if self._spare:
                self._discard_spare(self._spare[0])
        for identity, item in list(self.items.items()):
            self.close(identity, item["context"]["context_id"])


__all__ = ["SessionRegistry"]
