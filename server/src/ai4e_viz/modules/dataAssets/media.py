"""图片与视频媒体元信息探测、科研 TIFF 多页预览、传统视频按需转码缓存与 HTTP Range 流式输出。"""

from __future__ import annotations

from collections import OrderedDict
import hashlib
import io
import os
from pathlib import Path
import re
import subprocess
import threading
from urllib.parse import quote
import xml.etree.ElementTree as ET

from fastapi import Request, Response
from fastapi.responses import StreamingResponse
import numpy as np

from ai4e_viz.infrastructure.config import runtime_paths
from .formats import IMAGE_SUFFIXES, MEDIA_SUFFIXES, VIDEO_SUFFIXES

IMAGE_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
    ".svg": "image/svg+xml",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
}

VIDEO_MIME = {
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".mov": "video/quicktime",
    ".avi": "video/x-msvideo",
    ".mkv": "video/x-matroska",
    ".wmv": "video/x-ms-wmv",
}

STREAM_CHUNK = 64 * 1024
TRANSCODE_CACHE_LIMIT_BYTES = 512 * 1024 * 1024
_META_CACHE: OrderedDict[tuple, dict] = OrderedDict()
_META_CACHE_MAX = 256
_TIFF_PNG_CACHE: OrderedDict[tuple, bytes] = OrderedDict()
_TIFF_PNG_CACHE_MAX = 32
_CACHE_LOCK = threading.Lock()
_TRANSCODE_LOCKS: dict[str, threading.Lock] = {}
_TRANSCODE_LOCKS_GUARD = threading.Lock()

_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_VIDEO_STREAM_RE = re.compile(r"Stream\s+#\d+:\d+.*?Video:\s*([A-Za-z0-9_.-]+)(.*)")
_DIM_RE = re.compile(r",\s*(\d{2,5})x(\d{2,5})(?:[\s,\[])")
_FPS_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:fps|tbr)")
_RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$")


def _file_stamp(path: Path) -> tuple[str, int, int]:
    """基于规范路径、修改时间与字节大小构造缓存指纹。"""
    resolved = Path(path).resolve()
    st = resolved.stat()
    return (str(resolved), st.st_mtime_ns, st.st_size)


def _media_cache_dir() -> Path:
    """获取转码缓存目录，置于运行数据根下不污染源码。"""
    explicit = os.getenv("AI4E_VIS_MEDIA_CACHE_DIR", "").strip()
    root = Path(explicit).expanduser().resolve() if explicit else (runtime_paths().root / "media_cache").resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _parse_svg_length(raw: str | None) -> int | None:
    """从 SVG width/height 属性提取正整数像素近似值。"""
    if not raw:
        return None
    match = re.match(r"^\s*(\d+(?:\.\d+)?)", raw)
    if not match:
        return None
    val = float(match.group(1))
    return int(round(val)) if val > 0 else None


def _probe_svg(path: Path) -> dict:
    """校验 SVG 为合法 XML 根节点并提取画布尺寸。"""
    try:
        tree = ET.parse(path)
    except (ET.ParseError, OSError) as exc:
        raise ValueError("SVG 图片解析失败，文件可能已损坏") from exc
    root = tree.getroot()
    tag = root.tag.split("}")[-1].lower()
    if tag != "svg":
        raise ValueError("文件内容不是有效的 SVG 矢量图")
    width = _parse_svg_length(root.attrib.get("width"))
    height = _parse_svg_length(root.attrib.get("height"))
    if (width is None or height is None) and root.attrib.get("viewBox"):
        parts = re.split(r"[\s,]+", root.attrib["viewBox"].strip())
        if len(parts) == 4:
            try:
                vw, vh = float(parts[2]), float(parts[3])
                if vw > 0 and vh > 0:
                    width = width or int(round(vw))
                    height = height or int(round(vh))
            except ValueError:
                pass
    return {
        "kind": "image",
        "format": "SVG",
        "mime_type": IMAGE_MIME[".svg"],
        "size_bytes": int(path.stat().st_size),
        "width": width,
        "height": height,
        "color_mode": "Vector",
        "frames": 1,
        "animated": False,
        "needs_transcode": False,
    }


def _probe_raster_image(path: Path, *, verify_decode: bool = False) -> dict:
    """使用 Pillow 探测位图分辨率、色彩模式与帧数/页数。"""
    from PIL import Image

    suffix = path.suffix.lower()
    try:
        with Image.open(path) as img:
            if verify_decode:
                img.load()
            width, height = img.size
            if width <= 0 or height <= 0:
                raise ValueError("图片尺寸无效")
            frames = int(getattr(img, "n_frames", 1) or 1)
            animated = bool(getattr(img, "is_animated", False)) and suffix in (".gif", ".webp")
            color_mode = str(img.mode or "")
            fmt = str(img.format or suffix[1:].upper()).upper()
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"无法读取图片文件（{path.name}）：{exc}") from exc

    return {
        "kind": "image",
        "format": fmt,
        "mime_type": IMAGE_MIME.get(suffix, "application/octet-stream"),
        "size_bytes": int(path.stat().st_size),
        "width": int(width),
        "height": int(height),
        "color_mode": color_mode,
        "frames": frames,
        "animated": animated,
        "needs_transcode": suffix in (".tif", ".tiff"),
    }


def _ffmpeg_exe() -> str:
    """获取随包安装的 ffmpeg 可执行文件路径。"""
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def _probe_video(path: Path) -> dict:
    """调用内置 ffmpeg 解析视频分辨率、时长、帧率、编码与浏览器原生兼容判定。"""
    suffix = path.suffix.lower()
    exe = _ffmpeg_exe()
    proc = subprocess.run(
        [exe, "-hide_banner", "-i", str(path)],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    output = proc.stderr or proc.stdout or ""
    stream_match = _VIDEO_STREAM_RE.search(output)
    if not stream_match:
        raise ValueError(f"无法识别视频流或文件已损坏（{path.name}）")

    codec = stream_match.group(1).strip().lower()
    rest = stream_match.group(2) or ""
    dim_match = _DIM_RE.search(rest)
    width = int(dim_match.group(1)) if dim_match else None
    height = int(dim_match.group(2)) if dim_match else None
    fps_match = _FPS_RE.search(rest)
    fps = round(float(fps_match.group(1)), 3) if fps_match else None

    duration = None
    dur_match = _DURATION_RE.search(output)
    if dur_match:
        h, m, s = int(dur_match.group(1)), int(dur_match.group(2)), float(dur_match.group(3))
        duration = round(h * 3600 + m * 60 + s, 3)

    # 浏览器原生稳定播放仅限于 H.264/VP9/AV1 MP4 与 VP8/VP9/AV1 WebM；传统封装按需转 H.264 MP4。
    native_playable = (
        (suffix == ".mp4" and codec in ("h264", "av1", "vp9") and "10le" not in rest)
        or (suffix == ".webm" and codec in ("vp8", "vp9", "av1"))
    )

    return {
        "kind": "video",
        "format": suffix[1:].upper(),
        "mime_type": VIDEO_MIME.get(suffix, "application/octet-stream"),
        "size_bytes": int(path.stat().st_size),
        "width": width,
        "height": height,
        "duration": duration,
        "fps": fps,
        "codec": codec,
        "needs_transcode": not native_playable,
    }


def probe_media(path: Path, *, verify_decode: bool = False) -> dict:
    """读取受控图片或视频的元信息，按文件指纹缓存以减少重复探测开销。"""
    target = Path(path)
    suffix = target.suffix.lower()
    if suffix not in MEDIA_SUFFIXES:
        raise ValueError("请选择支持的图片或视频文件")

    stamp = _file_stamp(target)
    if not verify_decode:
        with _CACHE_LOCK:
            cached = _META_CACHE.get(stamp)
            if cached is not None:
                _META_CACHE.move_to_end(stamp)
                return dict(cached)

    if suffix == ".svg":
        info = _probe_svg(target)
    elif suffix in IMAGE_SUFFIXES:
        info = _probe_raster_image(target, verify_decode=verify_decode)
    else:
        info = _probe_video(target)

    with _CACHE_LOCK:
        _META_CACHE[stamp] = dict(info)
        _META_CACHE.move_to_end(stamp)
        while len(_META_CACHE) > _META_CACHE_MAX:
            _META_CACHE.popitem(last=False)
    return info


def validate_media_file(path: Path) -> dict:
    """上传登记前严格校验图片/视频真实可解码，阻止损坏或伪装文件入库。"""
    return probe_media(path, verify_decode=True)


def render_tiff_page(path: Path, page: int = 0) -> bytes:
    """将科研 TIFF 指定页转为浏览器可渲染的 8-bit PNG（自动拉伸 16-bit/浮点灰度）。"""
    from PIL import Image

    if page < 0:
        raise ValueError("图片页号不能为负数")
    target = Path(path)
    stamp = (*_file_stamp(target), page)
    with _CACHE_LOCK:
        cached = _TIFF_PNG_CACHE.get(stamp)
        if cached is not None:
            _TIFF_PNG_CACHE.move_to_end(stamp)
            return cached

    with Image.open(target) as img:
        n_frames = int(getattr(img, "n_frames", 1) or 1)
        if page >= n_frames:
            raise ValueError(f"图片页号越界：共 {n_frames} 页，请求第 {page + 1} 页")
        if n_frames > 1:
            img.seek(page)
        mode = img.mode
        if mode in ("I;16", "I;16L", "I;16B", "I", "F"):
            arr = np.asarray(img, dtype=np.float64)
            finite = arr[np.isfinite(arr)]
            if finite.size:
                lo, hi = float(np.min(finite)), float(np.max(finite))
                scaled = ((arr - lo) / (hi - lo) * 255.0) if hi > lo else np.zeros_like(arr)
                scaled = np.nan_to_num(scaled, nan=0.0, posinf=255.0, neginf=0.0)
            else:
                scaled = np.zeros_like(arr)
            converted = Image.fromarray(np.clip(scaled, 0, 255).astype(np.uint8), mode="L")
        elif mode in ("RGBA", "RGB", "L"):
            converted = img.copy()
        else:
            converted = img.convert("RGBA" if "A" in mode else "RGB")

        buf = io.BytesIO()
        converted.save(buf, format="PNG")
        png_bytes = buf.getvalue()

    with _CACHE_LOCK:
        _TIFF_PNG_CACHE[stamp] = png_bytes
        _TIFF_PNG_CACHE.move_to_end(stamp)
        while len(_TIFF_PNG_CACHE) > _TIFF_PNG_CACHE_MAX:
            _TIFF_PNG_CACHE.popitem(last=False)
    return png_bytes


def _evict_transcode_cache(cache_dir: Path) -> None:
    """按修改时间淘汰旧转码缓存，防止传统大视频撑满运行盘。"""
    entries = []
    total = 0
    for entry in cache_dir.glob("*.mp4"):
        try:
            st = entry.stat()
        except OSError:
            continue
        entries.append((st.st_mtime_ns, st.st_size, entry))
        total += st.st_size
    if total <= TRANSCODE_CACHE_LIMIT_BYTES:
        return
    entries.sort(key=lambda item: item[0])
    for _, size, entry in entries:
        if total <= TRANSCODE_CACHE_LIMIT_BYTES * 0.8:
            break
        try:
            entry.unlink(missing_ok=True)
            total -= size
        except OSError:
            pass


def ensure_playable_video(path: Path) -> tuple[Path, str, bool]:
    """返回浏览器可直接播放的视频文件路径与 MIME；非原生格式按指纹加锁转码并缓存。"""
    target = Path(path).resolve()
    info = probe_media(target)
    if not info.get("needs_transcode"):
        return target, info["mime_type"], False

    stamp = _file_stamp(target)
    key = hashlib.sha256(f"{stamp[0]}:{stamp[1]}:{stamp[2]}".encode("utf-8")).hexdigest()[:32]
    cache_dir = _media_cache_dir()
    cached_mp4 = cache_dir / f"{key}.mp4"
    if cached_mp4.is_file() and cached_mp4.stat().st_size > 0:
        try:
            os.utime(cached_mp4, None)
        except OSError:
            pass
        return cached_mp4, "video/mp4", True

    with _TRANSCODE_LOCKS_GUARD:
        lock = _TRANSCODE_LOCKS.setdefault(key, threading.Lock())

    with lock:
        if cached_mp4.is_file() and cached_mp4.stat().st_size > 0:
            return cached_mp4, "video/mp4", True
        tmp_mp4 = cache_dir / f"{key}.tmp.{os.getpid()}.mp4"
        exe = _ffmpeg_exe()
        cmd = [
            exe,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(target),
            "-map",
            "0:v:0",
            "-map",
            "0:a?",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "23",
            "-pix_fmt",
            "yuv420p",
            "-vf",
            "scale=trunc(iw/2)*2:trunc(ih/2)*2",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-movflags",
            "+faststart",
            str(tmp_mp4),
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180, check=False)
            if proc.returncode != 0 or not tmp_mp4.is_file() or tmp_mp4.stat().st_size == 0:
                tmp_mp4.unlink(missing_ok=True)
                detail = (proc.stderr or "").strip().splitlines()[-1:] or ["ffmpeg 转码失败"]
                raise ValueError(f"视频转码失败（{target.name}）：{detail[0]}")
            os.replace(tmp_mp4, cached_mp4)
            _evict_transcode_cache(cache_dir)
        except Exception:
            tmp_mp4.unlink(missing_ok=True)
            raise
    return cached_mp4, "video/mp4", True


def _parse_range(header: str, total: int) -> tuple[int, int] | None:
    """解析单个 HTTP Range 字节区间；非法或越界返回 None。"""
    match = _RANGE_RE.match(header.strip())
    if not match or total <= 0:
        return None
    raw_start, raw_end = match.group(1), match.group(2)
    if not raw_start and not raw_end:
        return None
    if not raw_start:
        suffix_len = int(raw_end)
        if suffix_len <= 0:
            return None
        start = max(0, total - suffix_len)
        end = total - 1
    else:
        start = int(raw_start)
        end = int(raw_end) if raw_end else total - 1
        if start >= total:
            return None
        end = min(end, total - 1)
    if start > end:
        return None
    return start, end


def _iter_file_range(path: Path, start: int, length: int):
    """按固定块流式读取文件片段，不把大视频整份读入内存。"""
    with path.open("rb") as handle:
        handle.seek(start)
        remaining = length
        while remaining > 0:
            chunk = handle.read(min(STREAM_CHUNK, remaining))
            if not chunk:
                break
            remaining -= len(chunk)
            yield chunk


def build_media_response(
    path: Path,
    request: Request,
    *,
    page: int = 0,
    download: bool = False,
) -> Response:
    """构造受控媒体响应：支持原文件下载、TIFF 实时转 PNG 与全视频 HTTP 206 Range 分片。"""
    target = Path(path).resolve()
    suffix = target.suffix.lower()
    if suffix not in MEDIA_SUFFIXES:
        raise ValueError("请选择支持的图片或视频文件")

    common_headers = {
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, max-age=60",
    }

    if download:
        mime = IMAGE_MIME.get(suffix) or VIDEO_MIME.get(suffix) or "application/octet-stream"
        total = int(target.stat().st_size)
        encoded_name = quote(target.name)
        headers = {
            **common_headers,
            "Accept-Ranges": "bytes",
            "Content-Length": str(total),
            "Content-Disposition": f"attachment; filename*=UTF-8''{encoded_name}",
        }
        return StreamingResponse(_iter_file_range(target, 0, total), media_type=mime, headers=headers)

    if suffix in (".tif", ".tiff"):
        png_bytes = render_tiff_page(target, page=page)
        return Response(
            content=png_bytes,
            media_type="image/png",
            headers={**common_headers, "Content-Length": str(len(png_bytes)), "X-Vis-Transcoded": "1"},
        )

    if suffix in IMAGE_SUFFIXES:
        serve_path = target
        mime = IMAGE_MIME.get(suffix, "application/octet-stream")
        transcoded = False
    else:
        serve_path, mime, transcoded = ensure_playable_video(target)

    total = int(serve_path.stat().st_size)
    range_header = request.headers.get("range", "").strip()
    extra = {"X-Vis-Transcoded": "1"} if transcoded else {}

    if range_header:
        parsed = _parse_range(range_header, total)
        if parsed is None:
            return Response(
                status_code=416,
                headers={**common_headers, "Content-Range": f"bytes */{total}"},
            )
        start, end = parsed
        length = end - start + 1
        headers = {
            **common_headers,
            **extra,
            "Accept-Ranges": "bytes",
            "Content-Range": f"bytes {start}-{end}/{total}",
            "Content-Length": str(length),
        }
        return StreamingResponse(
            _iter_file_range(serve_path, start, length),
            status_code=206,
            media_type=mime,
            headers=headers,
        )

    headers = {
        **common_headers,
        **extra,
        "Accept-Ranges": "bytes",
        "Content-Length": str(total),
    }
    return StreamingResponse(
        _iter_file_range(serve_path, 0, total),
        status_code=200,
        media_type=mime,
        headers=headers,
    )
