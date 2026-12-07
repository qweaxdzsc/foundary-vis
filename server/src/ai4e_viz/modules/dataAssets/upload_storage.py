"""可视化独立上传存储：写入现有科学制品桶下的独立前缀 ai4e/vis/uploads/...，全程流式写盘不整文件读入内存。

存储解析优先级（与平台 Compute OSS 挂载约定一致）：
1. 若显式配置 OSS HTTP 凭据（AI4E_VIS_UPLOAD_OSS_ENDPOINT/BUCKET/ACCESS_KEY_ID/ACCESS_KEY_SECRET）：
   流式落本地只读缓存并通过标准阿里云 OSS REST 签名（PUT / 分片上传）写入独立前缀；
2. 否则写入挂载的 OSS 科学制品桶独立前缀或显式目录：
   AI4E_VIS_UPLOAD_ROOT -> ${OSS_MOUNT_PATH}/ai4e/vis/uploads -> ${AI4E_VIS_WORK_ROOT}/ai4e/vis/uploads -> runtime/objects/vis/uploads。
   每次上传写入全新的不可变 {upload_id}/ 目录，遵循 OSSFS2 顺序直写约束（不依赖 rename/delete）。
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from email.utils import formatdate
import hashlib
import hmac
import os
from pathlib import Path
from pathlib import PurePosixPath
import re
from urllib.parse import quote, urlsplit
from uuid import uuid4
import xml.etree.ElementTree as ET

from ai4e_viz.infrastructure.config import runtime_paths

DEFAULT_OSS_PREFIX = "ai4e/vis/uploads"
CHUNK_SIZE = 1024 * 1024  # 1 MiB 流式分块
MULTIPART_THRESHOLD = 32 * 1024 * 1024  # 32 MiB 以上切分片直传 OSS
MULTIPART_PART_SIZE = 8 * 1024 * 1024
_SEGMENT_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


def _safe_scope_segment(value: str | None, fallback: str) -> str:
    text = (value or "").strip()
    if not text:
        return fallback
    cleaned = _SEGMENT_SAFE.sub("_", text).strip("._")
    return cleaned[:96] or fallback


def sanitize_relative_path(raw: str) -> str:
    """规范化上传相对路径，保留子目录结构以支持 VTM/PVD，拒绝路径穿越。"""
    normalized = (raw or "").replace("\\", "/").strip()
    if not normalized:
        raise ValueError("上传文件名不能为空")
    parts = [p for p in PurePosixPath(normalized).parts if p not in ("", "/", ".")]
    if not parts or any(p == ".." or ":" in p for p in parts):
        raise ValueError("上传文件路径包含非法目录段")
    return "/".join(parts)


def upload_prefix() -> str:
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


@dataclass(frozen=True)
class OssHttpConfig:
    endpoint: str
    bucket: str
    access_key_id: str
    access_key_secret: str
    security_token: str | None
    prefix: str


def oss_http_config() -> OssHttpConfig | None:
    """若显式配置 OSS HTTP 凭据，则启用 OSS SDK/REST 协议直写。"""
    endpoint = os.getenv("AI4E_VIS_UPLOAD_OSS_ENDPOINT", "").strip().rstrip("/")
    bucket = os.getenv("AI4E_VIS_UPLOAD_OSS_BUCKET", "").strip()
    ak = os.getenv("AI4E_VIS_UPLOAD_OSS_ACCESS_KEY_ID", "").strip()
    sk = os.getenv("AI4E_VIS_UPLOAD_OSS_ACCESS_KEY_SECRET", "").strip()
    if not (endpoint and bucket and ak and sk):
        return None
    token = os.getenv("AI4E_VIS_UPLOAD_OSS_SECURITY_TOKEN", "").strip() or None
    return OssHttpConfig(endpoint=endpoint, bucket=bucket, access_key_id=ak, access_key_secret=sk, security_token=token, prefix=upload_prefix())


def resolved_upload_root() -> Path:
    """解析上传根目录（优先挂载的科学制品桶独立前缀，回落工作根或本地运行根）。"""
    explicit = os.getenv("AI4E_VIS_UPLOAD_ROOT", "").strip()
    if explicit:
        return Path(explicit).expanduser().resolve()
    oss_mount = os.getenv("OSS_MOUNT_PATH", "").strip()
    if oss_mount:
        return (Path(oss_mount).expanduser().resolve() / upload_prefix())
    work_root = os.getenv("AI4E_VIS_WORK_ROOT", "").strip()
    if work_root:
        return (Path(work_root).expanduser().resolve() / upload_prefix())
    return (runtime_paths().objects / "vis" / "uploads").resolve()


def _oss_cache_root() -> Path:
    explicit = os.getenv("AI4E_VIS_UPLOAD_CACHE_DIR", "").strip()
    if explicit:
        return Path(explicit).expanduser().resolve()
    return (runtime_paths().derived / "upload-cache").resolve()


def _sign_oss_v1(cfg: OssHttpConfig, method: str, object_key: str, *, content_type: str = "", date_hdr: str, subresource: str = "") -> str:
    canonical_headers = f"x-oss-security-token:{cfg.security_token}\n" if cfg.security_token else ""
    canonical_resource = f"/{cfg.bucket}/{object_key}{subresource}"
    string_to_sign = f"{method}\n\n{content_type}\n{date_hdr}\n{canonical_headers}{canonical_resource}"
    digest = hmac.new(cfg.access_key_secret.encode("utf-8"), string_to_sign.encode("utf-8"), hashlib.sha1).digest()
    return f"OSS {cfg.access_key_id}:{base64.b64encode(digest).decode('ascii')}"


def _oss_object_url(cfg: OssHttpConfig, object_key: str, query: str = "") -> str:
    parsed = urlsplit(cfg.endpoint if "://" in cfg.endpoint else f"https://{cfg.endpoint}")
    host = parsed.netloc or parsed.path
    scheme = parsed.scheme or "https"
    encoded_key = quote(object_key, safe="/-_.~")
    base = f"{scheme}://{cfg.bucket}.{host}/{encoded_key}"
    return f"{base}?{query}" if query else base


def _upload_file_to_oss_http(cfg: OssHttpConfig, local_path: Path, object_key: str) -> None:
    """使用标准阿里云 OSS v1 签名将文件流式上传到指定前缀（大文件自动分片）。"""
    import httpx

    size = local_path.stat().st_size
    with httpx.Client(timeout=120.0) as client:
        if size <= MULTIPART_THRESHOLD:
            date_hdr = formatdate(usegmt=True)
            content_type = "application/octet-stream"
            headers = {
                "Date": date_hdr,
                "Content-Type": content_type,
                "Authorization": _sign_oss_v1(cfg, "PUT", object_key, content_type=content_type, date_hdr=date_hdr),
            }
            if cfg.security_token:
                headers["x-oss-security-token"] = cfg.security_token

            def body_iter():
                with local_path.open("rb") as fh:
                    while chunk := fh.read(CHUNK_SIZE):
                        yield chunk

            resp = client.put(_oss_object_url(cfg, object_key), content=body_iter(), headers=headers)
            if resp.status_code not in (200, 201):
                raise RuntimeError(f"OSS 上传失败（HTTP {resp.status_code}）")
            return

        # Multipart upload for large scientific files
        date_hdr = formatdate(usegmt=True)
        init_headers = {
            "Date": date_hdr,
            "Authorization": _sign_oss_v1(cfg, "POST", object_key, date_hdr=date_hdr, subresource="?uploads"),
        }
        if cfg.security_token:
            init_headers["x-oss-security-token"] = cfg.security_token
        init_resp = client.post(_oss_object_url(cfg, object_key, "uploads"), headers=init_headers)
        if init_resp.status_code != 200:
            raise RuntimeError(f"OSS 初始化分片上传失败（HTTP {init_resp.status_code}）")
        upload_id = ET.fromstring(init_resp.text).findtext(".//UploadId")
        if not upload_id:
            raise RuntimeError("OSS 未返回 UploadId")
        parts: list[tuple[int, str]] = []
        with local_path.open("rb") as fh:
            part_number = 1
            while data := fh.read(MULTIPART_PART_SIZE):
                sub = f"?partNumber={part_number}&uploadId={upload_id}"
                date_hdr = formatdate(usegmt=True)
                p_headers = {
                    "Date": date_hdr,
                    "Authorization": _sign_oss_v1(cfg, "PUT", object_key, date_hdr=date_hdr, subresource=sub),
                }
                if cfg.security_token:
                    p_headers["x-oss-security-token"] = cfg.security_token
                p_resp = client.put(_oss_object_url(cfg, object_key, sub[1:]), content=data, headers=p_headers)
                if p_resp.status_code != 200:
                    raise RuntimeError(f"OSS 分片 {part_number} 上传失败（HTTP {p_resp.status_code}）")
                parts.append((part_number, p_resp.headers.get("ETag", "").strip('"')))
                part_number += 1
        complete_xml = (
            "<CompleteMultipartUpload>"
            + "".join(f"<Part><PartNumber>{num}</PartNumber><ETag>\"{etag}\"</ETag></Part>" for num, etag in parts)
            + "</CompleteMultipartUpload>"
        ).encode("utf-8")
        sub = f"?uploadId={upload_id}"
        date_hdr = formatdate(usegmt=True)
        c_headers = {
            "Date": date_hdr,
            "Content-Type": "application/xml",
            "Authorization": _sign_oss_v1(cfg, "POST", object_key, content_type="application/xml", date_hdr=date_hdr, subresource=sub),
        }
        if cfg.security_token:
            c_headers["x-oss-security-token"] = cfg.security_token
        c_resp = client.post(_oss_object_url(cfg, object_key, sub[1:]), content=complete_xml, headers=c_headers)
        if c_resp.status_code != 200:
            raise RuntimeError(f"OSS 完成分片上传失败（HTTP {c_resp.status_code}）")


@dataclass(frozen=True)
class StoredUploadFile:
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
