"""可视化独立上传存储：联合引用 infrastructure.storage.oss 写入科学制品桶独立前缀 ai4e/vis/uploads/...。

本模块仅保留上传业务规则（作用域前缀拼接、流式分块落盘与同任务上传定位），
底层 OSSFS2 顺序直写与阿里云 OSS v1 HTTP 签名由公共 OSS 底座统一承担。
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
from uuid import uuid4

from ai4e_viz.infrastructure.config import runtime_paths
from ai4e_viz.infrastructure.storage.oss import (
    CHUNK_SIZE,
    MULTIPART_PART_SIZE,
    MULTIPART_THRESHOLD,
    OssHttpConfig,
    oss_http_config as _common_oss_http_config,
    oss_object_url as _oss_object_url,
    resolve_oss_prefix_root,
    safe_scope_segment as _safe_scope_segment,
    sanitize_relative_path,
    sign_oss_v1 as _sign_oss_v1,
    upload_file_to_oss_http as _upload_file_to_oss_http,
)

DEFAULT_OSS_PREFIX = "ai4e/vis/uploads"


def upload_prefix() -> str:
    """读取上传独立 OSS 前缀，默认 ai4e/vis/uploads。"""
    raw = os.getenv("AI4E_VIS_UPLOAD_OSS_PREFIX", DEFAULT_OSS_PREFIX).strip().strip("/")
    return raw or DEFAULT_OSS_PREFIX


def build_upload_scope_segments(
    *,
    project_id: str | None = None,
    task_id: str | None = None,
    owner: str | None = None,
    upload_id: str | None = None,
) -> tuple[str, list[str]]:
    """按平台统一口径生成本次上传的不可变前缀路径。"""
    uid = upload_id or f"up_{uuid4().hex[:16]}"
    user_seg = _safe_scope_segment(owner, "anonymous")
    if project_id and task_id:
        segments = [
            _safe_scope_segment(project_id, "_project"),
            _safe_scope_segment(task_id, "_task"),
            user_seg,
            uid,
        ]
    else:
        segments = ["_standalone", user_seg, uid]
    return uid, segments


def oss_http_config() -> OssHttpConfig | None:
    """读取上传模块适用的 OSS HTTP 直传配置。"""
    return _common_oss_http_config(default_prefix=DEFAULT_OSS_PREFIX, prefix_env="AI4E_VIS_UPLOAD_OSS_PREFIX")


def resolved_upload_root() -> Path:
    """解析上传根目录（优先挂载的科学制品桶独立前缀，回落工作根或本地运行根）。"""
    return resolve_oss_prefix_root(
        explicit_env="AI4E_VIS_UPLOAD_ROOT",
        prefix_env="AI4E_VIS_UPLOAD_OSS_PREFIX",
        default_prefix=DEFAULT_OSS_PREFIX,
        fallback_local_dir=runtime_paths().objects / "vis" / "uploads",
    )


def _oss_cache_root() -> Path:
    explicit = os.getenv("AI4E_VIS_UPLOAD_CACHE_DIR", "").strip()
    if explicit:
        return Path(explicit).expanduser().resolve()
    return (runtime_paths().derived / "upload-cache").resolve()


def resolve_task_upload_path(oss_key: str, *, project_id: str | None, task_id: str | None) -> Path | None:
    """按任务级授权范围将上传 oss_key 安全解析为本地/挂载路径，禁止跨任务越权访问。"""
    if not oss_key or not project_id or not task_id:
        return None
    cleaned = sanitize_relative_path(oss_key)
    prefix = upload_prefix()
    rel = cleaned[len(prefix) + 1:] if cleaned.startswith(prefix + "/") else cleaned
    proj_seg = _safe_scope_segment(project_id, "_project")
    task_seg = _safe_scope_segment(task_id, "_task")
    expected_head = f"{proj_seg}/{task_seg}/"
    if not rel.startswith(expected_head):
        return None
    for base in (resolved_upload_root(), _oss_cache_root()):
        base_resolved = base.resolve()
        candidate = (base_resolved / rel).resolve()
        if candidate.is_relative_to(base_resolved) and candidate.is_file():
            return candidate
    return None


@dataclass(frozen=True)
class StoredUploadFile:
    """单次流式上传落盘后的文件描述。"""

    local_path: Path
    relative_path: str
    oss_key: str
    sha256: str
    size_bytes: int


def create_upload_batch_dir(
    *,
    project_id: str | None = None,
    task_id: str | None = None,
    owner: str | None = None,
) -> tuple[str, Path, str]:
    """为单次上传创建全新的不可变目录，返回 (upload_id, target_dir, oss_prefix_dir)。"""
    uid, segments = build_upload_scope_segments(project_id=project_id, task_id=task_id, owner=owner)
    cfg = oss_http_config()
    base = _oss_cache_root() if cfg else resolved_upload_root()
    target_dir = base.joinpath(*segments)
    target_dir.mkdir(parents=True, exist_ok=True)
    oss_prefix_dir = "/".join([upload_prefix(), *segments])
    return uid, target_dir, oss_prefix_dir


async def stream_upload_file_to_dir(
    upload_file,
    batch_dir: Path,
    oss_prefix_dir: str,
    relative_path: str,
) -> StoredUploadFile:
    """以 1 MiB 分块流式将 FastAPI UploadFile 写入不可变批次目录，并同步推送到 OSS（如配置）。"""
    safe_rel = sanitize_relative_path(relative_path)
    target = (batch_dir / safe_rel).resolve()
    if not target.is_relative_to(batch_dir.resolve()):
        raise ValueError("上传路径越界")
    target.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    size = 0
    with target.open("wb") as out:
        while chunk := await upload_file.read(CHUNK_SIZE):
            out.write(chunk)
            digest.update(chunk)
            size += len(chunk)
    oss_key = f"{oss_prefix_dir}/{safe_rel}"
    cfg = oss_http_config()
    if cfg:
        _upload_file_to_oss_http(cfg, target, oss_key)
    return StoredUploadFile(
        local_path=target,
        relative_path=safe_rel,
        oss_key=oss_key,
        sha256=digest.hexdigest(),
        size_bytes=size,
    )


def write_bytes_to_upload_dir(
    content: bytes,
    batch_dir: Path,
    oss_prefix_dir: str,
    relative_path: str,
) -> StoredUploadFile:
    """同步字节写入辅助函数，供单测或编程接口复用同一独立前缀路径。"""
    safe_rel = sanitize_relative_path(relative_path)
    target = (batch_dir / safe_rel).resolve()
    if not target.is_relative_to(batch_dir.resolve()):
        raise ValueError("上传路径越界")
    target.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(content).hexdigest()
    target.write_bytes(content)
    oss_key = f"{oss_prefix_dir}/{safe_rel}"
    cfg = oss_http_config()
    if cfg:
        _upload_file_to_oss_http(cfg, target, oss_key)
    return StoredUploadFile(
        local_path=target,
        relative_path=safe_rel,
        oss_key=oss_key,
        sha256=digest,
        size_bytes=len(content),
    )


__all__ = [
    "CHUNK_SIZE",
    "DEFAULT_OSS_PREFIX",
    "MULTIPART_PART_SIZE",
    "MULTIPART_THRESHOLD",
    "OssHttpConfig",
    "StoredUploadFile",
    "_oss_object_url",
    "_safe_scope_segment",
    "_sign_oss_v1",
    "_upload_file_to_oss_http",
    "build_upload_scope_segments",
    "create_upload_batch_dir",
    "oss_http_config",
    "resolve_task_upload_path",
    "resolved_upload_root",
    "sanitize_relative_path",
    "stream_upload_file_to_dir",
    "upload_prefix",
    "write_bytes_to_upload_dir",
]
