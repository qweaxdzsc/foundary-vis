"""媒体内容探测与安全重编码，不信任上传后缀和内容类型。"""
import io
from PIL import Image, UnidentifiedImageError
from .errors import ReportError


def clean_image(content: bytes) -> bytes:
    """保留像素和透明度，重新编码PNG清除私有元信息和主动内容。"""
    try:
        with Image.open(io.BytesIO(content)) as image:
            if image.width * image.height > 40_000_000:
                raise ReportError('image_too_large', '图片像素数量超过允许范围', 413)
            output = io.BytesIO()
            image.convert('RGBA' if 'A' in image.getbands() or 'transparency' in image.info else 'RGB').save(output, format='PNG')
            return output.getvalue()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise ReportError('invalid_image', '素材不是可安全解码的图片', 422) from error


def probe_video(content, pending_root):
    """通过ffprobe探测真实编码并抽取封面，不相信文件名或MIME。"""
    import json
    from pathlib import Path
    import shutil
    import subprocess
    import tempfile
    if not shutil.which('ffprobe') or not shutil.which('ffmpeg'):
        raise ReportError('video_probe_unavailable', '当前报告实例缺少视频探测运行依赖', 503)
    descriptor, path = tempfile.mkstemp(prefix='video-', dir=pending_root)
    import os
    try:
        with os.fdopen(descriptor, 'wb') as output:
            output.write(content)
        probe = subprocess.run(['ffprobe', '-v', 'error', '-show_format', '-show_streams', '-of', 'json', path], capture_output=True, timeout=30, check=False)
        if probe.returncode or len(probe.stdout) > 1024 * 1024:
            raise ReportError('invalid_video', '文件不是可探测的视频', 422)
        metadata = json.loads(probe.stdout)
        stream = next((item for item in metadata.get('streams', []) if item.get('codec_type') == 'video'), None)
        if not stream or stream.get('width', 0) * stream.get('height', 0) > 40_000_000:
            raise ReportError('invalid_video', '视频缺少可用画面或分辨率过大', 422)
        format_name = metadata.get('format', {}).get('format_name', '')
        media_type = 'video/webm' if 'webm' in format_name else 'video/mp4' if 'mp4' in format_name or 'mov' in format_name else None
        codec = stream.get('codec_name')
        if media_type is None or codec not in {'h264', 'hevc', 'vp8', 'vp9', 'av1'}:
            raise ReportError('unsupported_video_codec', '当前浏览器报告支持MP4/WebM及H.264、HEVC、VP8、VP9、AV1，请转换后上传', 422)
        cover = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-frames:v', '1', '-vf', 'scale=1600:1000:force_original_aspect_ratio=decrease', '-f', 'image2pipe', '-vcodec', 'png', 'pipe:1'], capture_output=True, timeout=45, check=False)
        if cover.returncode or not cover.stdout:
            raise ReportError('video_cover_failed', '无法提取视频封面', 422)
        details = {'codec': codec, 'width': stream['width'], 'height': stream['height'], 'duration': float(metadata.get('format', {}).get('duration') or 0), 'media_type': media_type}
        return details, clean_image(cover.stdout)
    except (subprocess.TimeoutExpired, ValueError) as error:
        raise ReportError('video_probe_failed', '视频探测未完成，请尝试转换后重试', 422) from error
    finally:
        Path(path).unlink(missing_ok=True)
