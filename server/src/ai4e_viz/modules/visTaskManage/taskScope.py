"""任务管理与 Studio/独立站对接的统一任务级共享作用域规范化。

Studio（Control 鉴权）与独立运行模式（context.json）都通过本模块把 (project_id, task_id)
映射为一致的任务共享标识，避免按个人 user_id 隔离导致同任务协作者无法共享与复查可视化资产。
"""

from __future__ import annotations

import hashlib
import json

from ai4e_viz.infrastructure.storage.oss import safe_scope_segment


def task_scope_segments(project_id: str | None, task_id: str | None) -> tuple[str, str]:
    """将项目与任务标识规范化为用于 OSS 前缀与锁键的安全双段目录名。"""
    proj = safe_scope_segment(project_id, "_standalone")
    task = safe_scope_segment(task_id, "_default")
    return proj, task


def task_scope_id(project_id: str | None, task_id: str | None) -> str:
    """生成稳定的任务级共享作用域摘要，同一任务对所有有权限成员保持唯一一致。"""
    proj, task = task_scope_segments(project_id, task_id)
    return hashlib.sha256(json.dumps([proj, task], ensure_ascii=False).encode("utf-8")).hexdigest()


def extract_task_identity(context: dict | None) -> dict:
    """从运行上下文中提取标准化的任务共享身份（兼容 Studio 与独立站上下文结构）。"""
    ctx = context if isinstance(context, dict) else {}
    scope = ctx.get("scope") if isinstance(ctx.get("scope"), dict) else {}
    active = ctx.get("active_task") if isinstance(ctx.get("active_task"), dict) else {}
    project_id = str(active.get("project_id") or scope.get("project_id") or "_standalone").strip() or "_standalone"
    task_id = str(active.get("task_id") or scope.get("task_id") or "_default").strip() or "_default"
    proj_seg, task_seg = task_scope_segments(project_id, task_id)
    return {
        "project_id": project_id,
        "task_id": task_id,
        "project_segment": proj_seg,
        "task_segment": task_seg,
        "task_key": f"{proj_seg}/{task_seg}",
        "scope_id": task_scope_id(project_id, task_id),
        "writable": bool(scope.get("writable", False)),
        "user_id": str(ctx.get("user_id") or ctx.get("username") or "anonymous"),
        "username": str(ctx.get("username") or ctx.get("user_id") or "anonymous"),
    }


__all__ = ["extract_task_identity", "task_scope_id", "task_scope_segments"]
