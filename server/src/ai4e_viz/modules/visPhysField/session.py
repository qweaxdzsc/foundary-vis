"""独立物理场工作区监督；VTK 对象绝不在工作区之间共享。"""

import asyncio
import multiprocessing as mp
import time
from threading import RLock
from uuid import uuid4

from ai4e_viz.infrastructure.process.channel import Channel
from ai4e_viz.infrastructure.process.supervisor import available_port, stop_process
from .workbench import QUERY_OPERATIONS

_READ_ONLY_OPERATIONS = frozenset({
    'event_state', 'session_state', 'session_summary', 'render_image', 'request_status', 'batch_preflight',
}) | frozenset(QUERY_OPERATIONS)


class Sessions:
    """每个工作区一个 Trame 进程，心跳超时可回收。"""

    def __init__(self, maximum=4, ttl=900, idle=45, *, worker=None):
        """配置会话上限、断连回收和满员时的短空闲回收。"""
        self.maximum, self.ttl, self.idle = maximum, ttl, idle
        self.worker = worker
        self.items = {}
        self.lock = RLock()

    def create(self, context: dict, spec: dict) -> dict:
        """先启动并核验工作进程，失败不发布成功会话。"""
        if self.worker is None:
            raise ValueError("session_worker_not_configured")

        with self.lock:
            self.reap()
            if len(self.items) >= self.maximum:
                self.reap_idle()
            if len(self.items) >= self.maximum:
                raise ValueError("phys_session_capacity")
            identity = uuid4().hex
            ctx = mp.get_context("spawn")
            parent, child = ctx.Pipe()
            port = available_port()
            secret = uuid4().hex
            process = ctx.Process(
                target=self.worker, args=(child, context["bindings"], spec, port, secret), daemon=True
            )
            process.start()
            child.close()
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
            self.items[identity] = {
                "process": process,
                "channel": Channel(parent),
                "operation_lock": RLock(),
                "port": port,
                "secret": secret,
                "context": context,
                "last_seen": time.monotonic(),
                "waiters": set(),
            }
            return {
                "session_id": identity,
                "status": "ready",
                "snapshot": response["result"],
                "context_id": context["context_id"],
                "secret": secret,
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

    def command(self, identity: str, context_id: str, body: dict) -> dict:
        """脚本和页面使用同一个工作区命令通道。"""
        op = body.get("operation")
        if op in {"append_sources", "session_batch", "batch_preflight"}:
            raise ValueError("trusted_source_binding_required")
        item = self.get(identity, context_id)
        try:
            # close先撤销身份，再等同一会话在途调用完成；其他会话互不阻塞。
            with item['operation_lock']:
                if self.items.get(identity) is not item:
                    raise KeyError(identity)
                result = item["channel"].call(body)
        except (TimeoutError, EOFError, BrokenPipeError, OSError, RuntimeError) as exc:
            self.close(identity, context_id)
            raise ValueError('phys_worker_timeout' if isinstance(exc,TimeoutError) else 'phys_session_lost') from exc
        if op not in _READ_ONLY_OPERATIONS:
            self.notify(identity)
        return result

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

    def list_for_context(self, context_id: str) -> list[dict]:
        """列出当前授权上下文下的全部存活物理场会话摘要（绝不暴露渲染密钥）。"""
        with self.lock:
            self.reap()
            candidates = [
                (identity, item)
                for identity, item in self.items.items()
                if item["context"]["context_id"] == context_id and item["process"].is_alive()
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
        """关闭并回收对应工作区，保存配置不受影响。"""
        waiters: list[tuple[asyncio.AbstractEventLoop, asyncio.Event]] = []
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
            with item['operation_lock']:
                stop_process(item["process"])
                item["channel"].connection.close()
        return {"session_id": identity, "status": "closed"}

    def reap(self) -> None:
        """心跳只延长活动会话，断连十五分钟后释放资源。"""
        for identity, item in list(self.items.items()):
            if time.monotonic() - item["last_seen"] > self.ttl or not item["process"].is_alive():
                self.close(identity, item["context"]["context_id"])

    def reap_idle(self) -> None:
        """满员时回收已无心跳的短空闲会话，活动页面的三十秒续约不受影响。"""
        for identity, item in list(self.items.items()):
            if time.monotonic() - item["last_seen"] > self.idle or not item["process"].is_alive():
                self.close(identity, item["context"]["context_id"])

    def shutdown(self) -> None:
        """服务退出清理全部本实例工作进程。"""
        for identity, item in list(self.items.items()):
            self.close(identity, item["context"]["context_id"])
