"""任务级可视化工作区 OSS 不可变修订存储。

设计要点：
1. 联合引用 infrastructure.storage.oss 落盘到科学制品桶独立前缀
   ai4e/vis/workspaces/<project_id>/<task_id>/revisions/<rev:06d>-<hash12>.json；
2. 遵循 OSSFS2 顺序直写约束：永不覆盖、不 rename、不在 OSS 目录创建锁文件；
3. 跨进程串行写锁严格落在本地 POSIX 运行盘（AI4E_VIS_RUNTIME_DIR/locks/）；
4. 读回时按修订号倒序校验内嵌 content_hash，自动跳过异常半写文件，并支持内容去重。
"""

from __future__ import annotations

from copy import deepcopy
from datetime import UTC, datetime
import hashlib
import json
import os
from pathlib import Path
import re

from ai4e_viz.infrastructure.config import runtime_paths
from ai4e_viz.infrastructure.storage.atomic import canonical, file_lock
from ai4e_viz.infrastructure.storage.oss import (
    list_object_names,
    oss_http_config,
    read_object_bytes,
    resolve_oss_prefix_root,
    write_immutable_json,
)

from .taskScope import task_scope_id, task_scope_segments

DEFAULT_WORKSPACE_OSS_PREFIX = "ai4e/vis/workspaces"
WORKSPACE_SCHEMA_VERSION = 1
_REVISION_FILE_RE = re.compile(r"^(?P<rev>\d{6})-(?P<hash>[0-9a-f]{12})\.json$")


def workspace_prefix() -> str:
    """读取任务工作区 OSS 独立前缀，默认 ai4e/vis/workspaces。"""
    raw = os.getenv("AI4E_VIS_WORKSPACE_OSS_PREFIX", DEFAULT_WORKSPACE_OSS_PREFIX).strip().strip("/")
    return raw or DEFAULT_WORKSPACE_OSS_PREFIX


def resolved_workspace_root(*, scope_root_hint: str | Path | None = None) -> Path:
    """解析任务工作区根目录：AI4E_VIS_WORKSPACE_ROOT -> OSS_MOUNT_PATH/ai4e/vis/workspaces -> WORK_ROOT -> 本地运行根。"""
    has_explicit_env = any(
        os.getenv(name, "").strip()
        for name in ("AI4E_VIS_WORKSPACE_ROOT", "OSS_MOUNT_PATH", "AI4E_VIS_WORK_ROOT", "AI4E_VIS_RUNTIME_DIR")
    )
    if not has_explicit_env and scope_root_hint:
        return (Path(scope_root_hint).expanduser().resolve() / "_workspaces")
    return resolve_oss_prefix_root(
        explicit_env="AI4E_VIS_WORKSPACE_ROOT",
        prefix_env="AI4E_VIS_WORKSPACE_OSS_PREFIX",
        default_prefix=DEFAULT_WORKSPACE_OSS_PREFIX,
        fallback_local_dir=runtime_paths().root / "workspaces",
    )


def _workspace_http_config():
    """读取任务工作区适用的 OSS HTTP 直传配置（未配置则返回 None）。"""
    return oss_http_config(default_prefix=DEFAULT_WORKSPACE_OSS_PREFIX, prefix_env="AI4E_VIS_WORKSPACE_OSS_PREFIX")


def _workspace_cache_or_mount_root(*, scope_root_hint: str | Path | None = None) -> tuple[Path, object | None]:
    """有 OSS HTTP 凭据时走本地缓存根+HTTP 同步，否则直接走挂载目录（或本地开发目录）。"""
    cfg = _workspace_http_config()
    if cfg is not None:
        cache_dir = runtime_paths().derived / "workspace-cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        return cache_dir.resolve(), cfg
    return resolved_workspace_root(scope_root_hint=scope_root_hint), None


def _local_lock_root(*, scope_root_hint: str | Path | None = None) -> Path:
    """跨进程串行写锁始终位于本地 POSIX 运行盘，绝不写到 OSSFS2。"""
    if not os.getenv("AI4E_VIS_RUNTIME_DIR", "").strip() and scope_root_hint:
        base = Path(scope_root_hint).expanduser().resolve()
        base.mkdir(parents=True, exist_ok=True)
        return base
    return runtime_paths().ensure().root


def _revisions_rel_dir(project_id: str, task_id: str) -> str:
    proj_seg, task_seg = task_scope_segments(project_id, task_id)
    return f"{proj_seg}/{task_seg}/revisions"


def workspace_content_hash(payload: dict) -> str:
    """计算工作区核心内容（spec + source_origins + workspace_ui）的稳定 SHA-256 摘要。"""
    body = {
        "schema_version": int(payload.get("schema_version", WORKSPACE_SCHEMA_VERSION)),
        "spec": payload.get("spec") or {},
        "source_origins": payload.get("source_origins") or {},
        "workspace_ui": payload.get("workspace_ui") or {},
    }
    return hashlib.sha256(canonical(body)).hexdigest()


def _parse_revision_filename(name: str) -> tuple[int, str] | None:
    match = _REVISION_FILE_RE.fullmatch(name)
    if not match:
        return None
    return int(match.group("rev")), match.group("hash")


def _read_and_verify_revision(root: Path, rel_dir: str, name: str, expected_rev: int, expected_hash12: str, http_cfg) -> dict | None:
    """读取单个修订 JSON 并严格校验结构与内容摘要，残缺或损坏文件返回 None 供调用方跳过。"""
    rel_path = f"{rel_dir}/{name}"
    try:
        raw = read_object_bytes(root, rel_path, http_cfg=http_cfg)
        doc = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    if not isinstance(doc, dict):
        return None
    if int(doc.get("workspace_revision", -1)) != expected_rev:
        return None
    stored_hash = str(doc.get("content_hash") or "")
    computed = workspace_content_hash(doc)
    if not stored_hash or stored_hash != computed or not stored_hash.startswith(expected_hash12):
        return None
    doc["storage_path"] = rel_path
    return doc


def _list_revision_entries(
    project_id: str,
    task_id: str,
    *,
    scope_root_hint: str | Path | None = None,
) -> tuple[Path, object | None, str, list[tuple[int, str, str]]]:
    """列举当前任务目录下的全部修订文件名并按修订号倒序排列。"""
    root, http_cfg = _workspace_cache_or_mount_root(scope_root_hint=scope_root_hint)
    rel_dir = _revisions_rel_dir(project_id, task_id)
    names = list_object_names(root, rel_dir, suffix=".json", http_cfg=http_cfg)
    parsed: list[tuple[int, str, str]] = []
    for name in names:
        info = _parse_revision_filename(name)
        if info is not None:
            parsed.append((info[0], info[1], name))
    parsed.sort(key=lambda item: item[0], reverse=True)
    return root, http_cfg, rel_dir, parsed


def read_latest_workspace(project_id: str, task_id: str, *, scope_root_hint: str | Path | None = None) -> dict | None:
    """读取任务最新一条通过摘要校验的工作区修订；无历史记录时返回 None。"""
    root, http_cfg, rel_dir, entries = _list_revision_entries(project_id, task_id, scope_root_hint=scope_root_hint)
    for rev, hash12, name in entries:
        doc = _read_and_verify_revision(root, rel_dir, name, rev, hash12, http_cfg)
        if doc is not None:
            return doc
    return None


def read_workspace_revision(
    project_id: str,
    task_id: str,
    revision: int,
    *,
    scope_root_hint: str | Path | None = None,
) -> dict:
    """按指定修订号读取不可变工作区快照；不存在或损坏时抛出 FileNotFoundError。"""
    if not isinstance(revision, int) or revision < 1:
        raise ValueError("invalid_workspace_revision")
    root, http_cfg, rel_dir, entries = _list_revision_entries(project_id, task_id, scope_root_hint=scope_root_hint)
    for rev, hash12, name in entries:
        if rev != revision:
            continue
        doc = _read_and_verify_revision(root, rel_dir, name, rev, hash12, http_cfg)
        if doc is not None:
            return doc
    raise FileNotFoundError(f"workspace_revision_not_found:{revision}")


def list_workspace_revisions(
    project_id: str,
    task_id: str,
    *,
    limit: int = 20,
    scope_root_hint: str | Path | None = None,
) -> list[dict]:
    """列出任务最近 N 条有效修订摘要（按修订号倒序）。"""
    root, http_cfg, rel_dir, entries = _list_revision_entries(project_id, task_id, scope_root_hint=scope_root_hint)
    items: list[dict] = []
    for rev, hash12, name in entries:
        doc = _read_and_verify_revision(root, rel_dir, name, rev, hash12, http_cfg)
        if doc is None:
            continue
        items.append({
            "workspace_revision": doc["workspace_revision"],
            "content_hash": doc["content_hash"],
            "updated_at": doc.get("updated_at"),
            "updated_by": doc.get("updated_by"),
            "save_reason": doc.get("save_reason"),
            "fencing_token": doc.get("fencing_token"),
            "source_count": len((doc.get("spec") or {}).get("sources") or []),
            "data_asset_count": len((doc.get("workspace_ui") or {}).get("data_assets") or []),
        })
        if len(items) >= max(1, int(limit)):
            break
    return items


def save_task_workspace(
    project_id: str,
    task_id: str,
    *,
    spec: dict,
    source_origins: dict,
    workspace_ui: dict,
    updated_by: str,
    fencing_token: int | None = None,
    save_reason: str = "autosave",
    receipt: dict | None = None,
    verify_holder=None,
    scope_root_hint: str | Path | None = None,
) -> dict:
    """在本地 POSIX 锁保护下顺序直写任务工作区新修订到 OSS，内容完全一致时幂等去重。"""
    lock_name = f"workspace-{task_scope_id(project_id, task_id)[:32]}"
    with file_lock(_local_lock_root(scope_root_hint=scope_root_hint), lock_name):
        root, http_cfg, rel_dir, entries = _list_revision_entries(project_id, task_id, scope_root_hint=scope_root_hint)
        latest = None
        highest_seen = entries[0][0] if entries else 0
        for rev, hash12, name in entries:
            doc = _read_and_verify_revision(root, rel_dir, name, rev, hash12, http_cfg)
            if doc is not None:
                latest = doc
                break

        if receipt:
            from .operationReceipt import lookup, record as publish
            if lookup(project_id, task_id, receipt, scope_root_hint) is not None:
                raise ValueError("operation_replay_conflict")
            current = int(latest["workspace_revision"]) if latest else 0
            if current != receipt['base'] or current != highest_seen:
                raise ValueError("workspace_revision_conflict")
            verify_holder()
        candidate_core = {
            "schema_version": WORKSPACE_SCHEMA_VERSION,
            "spec": deepcopy(spec or {}),
            "source_origins": deepcopy(source_origins or {}),
            "workspace_ui": deepcopy(workspace_ui or {}),
        }
        content_hash = workspace_content_hash(candidate_core)
        same = latest is not None and latest.get("content_hash") == content_hash
        if receipt:
            receipt["result"]["workspace_revision"] = highest_seen if same else highest_seen + 1
            if same:
                publish(root, http_cfg, rel_dir, receipt)
        if same:
            return {
                **latest,
                "deduplicated": True,
            }

        next_rev = highest_seen + 1
        now = datetime.now(UTC).isoformat()
        record = {
            "schema_version": WORKSPACE_SCHEMA_VERSION,
            "project_id": project_id,
            "task_id": task_id,
            "workspace_revision": next_rev,
            "content_hash": content_hash,
            "updated_at": now,
            "updated_by": updated_by,
            "fencing_token": fencing_token,
            "save_reason": save_reason,
            "spec": candidate_core["spec"],
            "source_origins": candidate_core["source_origins"],
            "workspace_ui": candidate_core["workspace_ui"],
        }
        if receipt:
            record["operation_receipt"] = receipt
        file_name = f"{next_rev:06d}-{content_hash[:12]}.json"
        rel_path = f"{rel_dir}/{file_name}"
        write_immutable_json(root, rel_path, record, http_cfg=http_cfg)
        if receipt:
            publish(root, http_cfg, rel_dir, receipt)
        return {
            **record,
            "storage_path": rel_path,
            "deduplicated": False,
        }


__all__ = [
    "DEFAULT_WORKSPACE_OSS_PREFIX",
    "WORKSPACE_SCHEMA_VERSION",
    "list_workspace_revisions",
    "read_latest_workspace",
    "read_workspace_revision",
    "resolved_workspace_root",
    "save_task_workspace",
    "workspace_content_hash",
    "workspace_prefix",
]
