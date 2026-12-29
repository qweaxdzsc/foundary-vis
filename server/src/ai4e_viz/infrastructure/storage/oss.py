"""公共 OSS 存储原语：统一前缀解析、OSSFS2 顺序直写不可变对象与阿里云 OSS v1 HTTP 客户端。

设计约束：
1. 本模块只提供与业务无关的技术原语，不引用任何业务模块；
2. 面向 OSSFS2 挂载盘的写入严格遵循「全新文件顺序直写、不依赖 rename/delete/flock」约束；
3. 若配置 OSS HTTP 凭据，同步提供基于标准阿里云 OSS v1 签名的 PUT、分片上传、GET 与 LIST。
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from email.utils import formatdate
import hashlib
import hmac
import json
import os
from pathlib import Path, PurePosixPath
import re
from urllib.parse import quote, urlsplit
import xml.etree.ElementTree as ET

CHUNK_SIZE = 1024 * 1024  # 1 MiB 流式分块
MULTIPART_THRESHOLD = 32 * 1024 * 1024  # 32 MiB 以上切分片直传 OSS
MULTIPART_PART_SIZE = 8 * 1024 * 1024
_SEGMENT_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


def safe_scope_segment(value: str | None, fallback: str) -> str:
    """将业务标识规范化为安全的单段路径名，防止越界或非法字符。"""
    text = (value or "").strip()
    if not text:
        return fallback
    cleaned = _SEGMENT_SAFE.sub("_", text).strip("._")
    return cleaned[:96] or fallback


def sanitize_relative_path(raw: str) -> str:
    """规范化相对路径，保留合法子目录层级并拒绝绝对路径或父级目录穿越。"""
    normalized = (raw or "").replace("\\", "/").strip()
    if not normalized:
        raise ValueError("相对路径不能为空")
    parts = [part for part in PurePosixPath(normalized).parts if part not in ("", "/", ".")]
    if not parts or any(part == ".." or ":" in part for part in parts):
        raise ValueError("路径包含非法目录段")
    return "/".join(parts)


def resolve_oss_prefix_root(
    *,
    explicit_env: str,
    default_prefix: str,
    fallback_local_dir: Path,
    prefix_env: str | None = None,
    oss_mount_env: str = "OSS_MOUNT_PATH",
    work_root_env: str = "AI4E_VIS_WORK_ROOT",
) -> Path:
    """按统一优先级解析挂载型 OSS 前缀目录：显式根 -> OSS 挂载根 -> 工作根 -> 本地回退目录。"""
    explicit = os.getenv(explicit_env, "").strip()
    if explicit:
        return Path(explicit).expanduser().resolve()
    prefix = (os.getenv(prefix_env, "").strip().strip("/") if prefix_env else "") or default_prefix.strip("/")
    oss_mount = os.getenv(oss_mount_env, "").strip()
    if oss_mount:
        return (Path(oss_mount).expanduser().resolve() / prefix)
    work_root = os.getenv(work_root_env, "").strip()
    if work_root:
        return (Path(work_root).expanduser().resolve() / prefix)
    return Path(fallback_local_dir).expanduser().resolve()


@dataclass(frozen=True)
class OssHttpConfig:
    """阿里云 OSS HTTP REST 协议配置。"""

    endpoint: str
    bucket: str
    access_key_id: str
    access_key_secret: str
    security_token: str | None
    prefix: str


def oss_http_config(*, default_prefix: str, prefix_env: str | None = None) -> OssHttpConfig | None:
    """读取可选的 OSS HTTP 凭据；未完整配置时返回 None 并改走挂载目录模式。"""
    endpoint = os.getenv("AI4E_VIS_OSS_ENDPOINT", "").strip() or os.getenv("AI4E_VIS_UPLOAD_OSS_ENDPOINT", "").strip()
    bucket = os.getenv("AI4E_VIS_OSS_BUCKET", "").strip() or os.getenv("AI4E_VIS_UPLOAD_OSS_BUCKET", "").strip()
    ak = os.getenv("AI4E_VIS_OSS_ACCESS_KEY_ID", "").strip() or os.getenv("AI4E_VIS_UPLOAD_OSS_ACCESS_KEY_ID", "").strip()
    sk = os.getenv("AI4E_VIS_OSS_ACCESS_KEY_SECRET", "").strip() or os.getenv("AI4E_VIS_UPLOAD_OSS_ACCESS_KEY_SECRET", "").strip()
    if not (endpoint and bucket and ak and sk):
        return None
    token = (
        os.getenv("AI4E_VIS_OSS_SECURITY_TOKEN", "").strip()
        or os.getenv("AI4E_VIS_UPLOAD_OSS_SECURITY_TOKEN", "").strip()
        or None
    )
    prefix = (os.getenv(prefix_env, "").strip().strip("/") if prefix_env else "") or default_prefix.strip("/")
    return OssHttpConfig(
        endpoint=endpoint.rstrip("/"),
        bucket=bucket,
        access_key_id=ak,
        access_key_secret=sk,
        security_token=token,
        prefix=prefix,
    )


def sign_oss_v1(
    cfg: OssHttpConfig,
    method: str,
    object_key: str,
    *,
    content_type: str = "",
    date_hdr: str,
    subresource: str = "",
) -> str:
    """生成标准阿里云 OSS v1 Authorization 签名头。"""
    canonical_headers = f"x-oss-security-token:{cfg.security_token}\n" if cfg.security_token else ""
    resource_path = f"/{cfg.bucket}/{object_key}" if object_key else f"/{cfg.bucket}/"
    canonical_resource = f"{resource_path}{subresource}"
    string_to_sign = f"{method}\n\n{content_type}\n{date_hdr}\n{canonical_headers}{canonical_resource}"
    digest = hmac.new(cfg.access_key_secret.encode("utf-8"), string_to_sign.encode("utf-8"), hashlib.sha1).digest()
    return f"OSS {cfg.access_key_id}:{base64.b64encode(digest).decode('ascii')}"


def oss_object_url(cfg: OssHttpConfig, object_key: str, query: str = "") -> str:
    """构造 OSS Virtual-Host 风格的对象或桶级访问地址。"""
    parsed = urlsplit(cfg.endpoint if "://" in cfg.endpoint else f"https://{cfg.endpoint}")
    host = parsed.netloc or parsed.path
    scheme = parsed.scheme or "https"
    encoded_key = quote(object_key, safe="/-_.~") if object_key else ""
    base = f"{scheme}://{cfg.bucket}.{host}/{encoded_key}"
    return f"{base}?{query}" if query else base


def upload_file_to_oss_http(cfg: OssHttpConfig, local_path: Path, object_key: str) -> None:
    """使用标准阿里云 OSS v1 签名将本地文件流式上传到指定对象键（大文件自动分片）。"""
    import httpx

    size = local_path.stat().st_size
    with httpx.Client(timeout=120.0) as client:
        if size <= MULTIPART_THRESHOLD:
            date_hdr = formatdate(usegmt=True)
            content_type = "application/octet-stream"
            headers = {
                "Date": date_hdr,
                "Content-Type": content_type,
                "Authorization": sign_oss_v1(cfg, "PUT", object_key, content_type=content_type, date_hdr=date_hdr),
            }
            if cfg.security_token:
                headers["x-oss-security-token"] = cfg.security_token

            def body_iter():
                with local_path.open("rb") as fh:
                    while chunk := fh.read(CHUNK_SIZE):
                        yield chunk

            resp = client.put(oss_object_url(cfg, object_key), content=body_iter(), headers=headers)
            if resp.status_code not in (200, 201):
                raise RuntimeError(f"OSS 上传失败（HTTP {resp.status_code}）")
            return

        date_hdr = formatdate(usegmt=True)
        init_headers = {
            "Date": date_hdr,
            "Authorization": sign_oss_v1(cfg, "POST", object_key, date_hdr=date_hdr, subresource="?uploads"),
        }
        if cfg.security_token:
            init_headers["x-oss-security-token"] = cfg.security_token
        init_resp = client.post(oss_object_url(cfg, object_key, "uploads"), headers=init_headers)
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
                    "Authorization": sign_oss_v1(cfg, "PUT", object_key, date_hdr=date_hdr, subresource=sub),
                }
                if cfg.security_token:
                    p_headers["x-oss-security-token"] = cfg.security_token
                p_resp = client.put(oss_object_url(cfg, object_key, sub[1:]), content=data, headers=p_headers)
                if p_resp.status_code != 200:
                    raise RuntimeError(f"OSS 分片 {part_number} 上传失败（HTTP {p_resp.status_code}）")
                parts.append((part_number, p_resp.headers.get("ETag", "").strip('"')))
                part_number += 1
        complete_xml = (
            "<CompleteMultipartUpload>"
            + "".join(f'<Part><PartNumber>{num}</PartNumber><ETag>"{etag}"</ETag></Part>' for num, etag in parts)
            + "</CompleteMultipartUpload>"
        ).encode("utf-8")
        sub = f"?uploadId={upload_id}"
        date_hdr = formatdate(usegmt=True)
        c_headers = {
            "Date": date_hdr,
            "Content-Type": "application/xml",
            "Authorization": sign_oss_v1(
                cfg,
                "POST",
                object_key,
                content_type="application/xml",
                date_hdr=date_hdr,
                subresource=sub,
            ),
        }
        if cfg.security_token:
            c_headers["x-oss-security-token"] = cfg.security_token
        c_resp = client.post(oss_object_url(cfg, object_key, sub[1:]), content=complete_xml, headers=c_headers)
        if c_resp.status_code != 200:
            raise RuntimeError(f"OSS 完成分片上传失败（HTTP {c_resp.status_code}）")


def put_bytes_oss_http(cfg: OssHttpConfig, object_key: str, content: bytes, *, content_type: str = "application/octet-stream") -> None:
    """将小对象字节通过 OSS HTTP PUT 直接写入指定对象键。"""
    import httpx

    date_hdr = formatdate(usegmt=True)
    headers = {
        "Date": date_hdr,
        "Content-Type": content_type,
        "Authorization": sign_oss_v1(cfg, "PUT", object_key, content_type=content_type, date_hdr=date_hdr),
    }
    if cfg.security_token:
        headers["x-oss-security-token"] = cfg.security_token
    with httpx.Client(timeout=30.0) as client:
        resp = client.put(oss_object_url(cfg, object_key), content=content, headers=headers)
    if resp.status_code not in (200, 201):
        raise RuntimeError(f"OSS 写入失败（HTTP {resp.status_code}）")


def get_bytes_oss_http(cfg: OssHttpConfig, object_key: str) -> bytes:
    """通过 OSS HTTP GET 读取指定对象键的全部字节。"""
    import httpx

    date_hdr = formatdate(usegmt=True)
    headers = {
        "Date": date_hdr,
        "Authorization": sign_oss_v1(cfg, "GET", object_key, date_hdr=date_hdr),
    }
    if cfg.security_token:
        headers["x-oss-security-token"] = cfg.security_token
    with httpx.Client(timeout=30.0) as client:
        resp = client.get(oss_object_url(cfg, object_key), headers=headers)
    if resp.status_code == 404:
        raise FileNotFoundError(object_key)
    if resp.status_code != 200:
        raise RuntimeError(f"OSS 读取失败（HTTP {resp.status_code}）")
    return resp.content


def list_keys_oss_http(cfg: OssHttpConfig, prefix: str) -> list[str]:
    """通过 OSS HTTP ListObjectsV2 列举指定前缀下的全部对象键。"""
    import httpx

    keys: list[str] = []
    continuation: str | None = None
    with httpx.Client(timeout=30.0) as client:
        while True:
            query_parts = ["list-type=2", f"prefix={quote(prefix, safe='/-_.~')}"]
            if continuation:
                query_parts.append(f"continuation-token={quote(continuation, safe='')}")
            date_hdr = formatdate(usegmt=True)
            headers = {
                "Date": date_hdr,
                "Authorization": sign_oss_v1(cfg, "GET", "", date_hdr=date_hdr),
            }
            if cfg.security_token:
                headers["x-oss-security-token"] = cfg.security_token
            resp = client.get(oss_object_url(cfg, "", "&".join(query_parts)), headers=headers)
            if resp.status_code != 200:
                raise RuntimeError(f"OSS 列举失败（HTTP {resp.status_code}）")
            root = ET.fromstring(resp.text)
            for elem in root.iter():
                if elem.tag.endswith("Key") and elem.text:
                    keys.append(elem.text)
            truncated = False
            next_token = None
            for elem in root.iter():
                if elem.tag.endswith("IsTruncated"):
                    truncated = (elem.text or "").strip().lower() == "true"
                elif elem.tag.endswith("NextContinuationToken") and elem.text:
                    next_token = elem.text
            if not truncated or not next_token:
                break
            continuation = next_token
    return keys


def _contained_target(root: Path, relative_path: str) -> Path:
    """在根目录内安全拼接相对路径，禁止父级穿越或符号链接逃逸。"""
    safe_rel = sanitize_relative_path(relative_path)
    base = root.resolve()
    target = (base / safe_rel).resolve()
    if not target.is_relative_to(base) or target == base:
        raise ValueError("OSS 目标路径越界")
    return target


def write_immutable_bytes(
    root: Path,
    relative_path: str,
    content: bytes,
    *,
    http_cfg: OssHttpConfig | None = None,
    object_key: str | None = None,
    content_type: str = "application/octet-stream",
) -> tuple[Path, str]:
    """顺序直写全新不可变对象字节（遵循 OSSFS2 约束：不使用 os.replace 或原地覆盖）。"""
    digest = hashlib.sha256(content).hexdigest()
    target = _contained_target(root, relative_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        existing = target.read_bytes()
        if hashlib.sha256(existing).hexdigest() != digest:
            raise FileExistsError(f"不可变对象已存在且内容不一致：{relative_path}")
        return target, digest
    with target.open("wb") as stream:
        stream.write(content)
        stream.flush()
    if http_cfg is not None:
        key = object_key or f"{http_cfg.prefix}/{sanitize_relative_path(relative_path)}"
        put_bytes_oss_http(http_cfg, key, content, content_type=content_type)
    return target, digest


def write_immutable_json(
    root: Path,
    relative_path: str,
    payload: dict,
    *,
    http_cfg: OssHttpConfig | None = None,
    object_key: str | None = None,
) -> tuple[Path, str]:
    """将规范化 JSON 顺序直写为不可变对象文件，返回 (本地/挂载路径, sha256)。"""
    raw = (json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")
    return write_immutable_bytes(
        root,
        relative_path,
        raw,
        http_cfg=http_cfg,
        object_key=object_key,
        content_type="application/json; charset=utf-8",
    )


def read_object_bytes(
    root: Path,
    relative_path: str,
    *,
    http_cfg: OssHttpConfig | None = None,
    object_key: str | None = None,
) -> bytes:
    """从挂载目录或 OSS HTTP 读取对象字节；本地缺失且配置了 OSS HTTP 时自动回源。"""
    target = _contained_target(root, relative_path)
    if target.is_file():
        return target.read_bytes()
    if http_cfg is not None:
        key = object_key or f"{http_cfg.prefix}/{sanitize_relative_path(relative_path)}"
        data = get_bytes_oss_http(http_cfg, key)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("wb") as stream:
            stream.write(data)
        return data
    raise FileNotFoundError(relative_path)


def list_object_names(
    root: Path,
    relative_dir: str,
    *,
    suffix: str = "",
    http_cfg: OssHttpConfig | None = None,
    prefix: str | None = None,
) -> list[str]:
    """列举挂载目录（及可选 OSS HTTP 前缀）下的直接子文件名，返回去重有序列表。"""
    names: set[str] = set()
    target_dir = _contained_target(root, relative_dir)
    if target_dir.is_dir():
        for entry in target_dir.iterdir():
            if entry.is_file() and (not suffix or entry.name.endswith(suffix)):
                names.add(entry.name)
    if http_cfg is not None:
        dir_prefix = (prefix or f"{http_cfg.prefix}/{sanitize_relative_path(relative_dir)}").rstrip("/") + "/"
        for key in list_keys_oss_http(http_cfg, dir_prefix):
            rel = key[len(dir_prefix):] if key.startswith(dir_prefix) else ""
            if rel and "/" not in rel and (not suffix or rel.endswith(suffix)):
                names.add(rel)
    return sorted(names)
