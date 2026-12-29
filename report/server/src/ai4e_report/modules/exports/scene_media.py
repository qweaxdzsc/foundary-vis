"""在冻结场景上生成保存视角及可选的 PowerPoint 相机短片，绝不把旋转误标为时序数据。"""
import asyncio
import base64
import io
import math
from pathlib import Path
import tempfile

from PIL import Image

from ...infrastructure.errors import ReportError


async def _frame(host, angle, legend, fit=False):
    """直接读取 vtk.js 当前帧。把色标放到几何下方，不覆盖切面或测点。"""
    url = await host.evaluate('(node, args) => node.exportView(args[0], args[1])', [angle, fit])
    with Image.open(io.BytesIO(base64.b64decode(url.split(',', 1)[1]))) as raw:
        canvas = raw.convert('RGB')
    if legend is None:
        return canvas
    if legend.width > canvas.width:
        legend = legend.resize((canvas.width, max(1, round(legend.height * canvas.width / legend.width))))
    image = Image.new('RGB', (canvas.width, canvas.height + legend.height), 'white')
    image.paste(canvas)
    image.paste(legend, ((canvas.width - legend.width) // 2, canvas.height))
    return image


async def _orbit(host, legend, first):
    """有界逐帧写入 H.264，最多同时保留一幅新帧与静态海报。取消时回收子进程。"""
    scale = min(1, 1280 / first.width, 900 / first.height)
    size = tuple(max(2, 2 * int(edge * scale / 2)) for edge in first.size)
    with tempfile.TemporaryDirectory(prefix='report-view-') as directory:
        path = Path(directory) / 'view.mp4'
        process = await asyncio.create_subprocess_exec(
            'ffmpeg', '-v', 'error', '-f', 'rawvideo', '-pixel_format', 'rgb24',
            '-video_size', f'{size[0]}x{size[1]}', '-framerate', '16', '-i', 'pipe:0',
            '-an', '-c:v', 'libx264', '-threads', '2', '-pix_fmt', 'yuv420p', '-preset', 'veryfast',
            '-crf', '17', '-movflags', '+faststart', str(path),
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
        try:
            for index in range(81):
                angle = 32 * math.sin(math.tau * index / 80)
                frame = await _frame(host, angle if index < 80 else 0, legend, fit=True)
                pixels = frame.resize(size, Image.Resampling.BILINEAR) if frame.size != size else frame
                process.stdin.write(pixels.tobytes())
                await process.stdin.drain()
            process.stdin.close()
            if await process.wait() == 0 and 0 < path.stat().st_size <= 8 * 1024 * 1024:
                return path.read_bytes()
            return b''
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()


async def scene_media(block, scene, animate=False):
    """保留旧发布版本的屏幕快照路径；短片不可用时保留同一科学视角的静态图。"""
    viewport = scene.locator('.report-scene-viewport')
    await viewport.scroll_into_view_if_needed()
    host = viewport.locator(':scope > div:first-child')
    legend = viewport.locator('.report-scene-legend')
    if not await host.evaluate("node => typeof node.exportView === 'function'"):
        block.image = await viewport.screenshot(type='png')
        return
    label = None
    if await legend.count():
        await legend.evaluate("""node => {
            node.style.cssText = 'inset:auto 0 0 0;width:100%;border-radius:0;font:15px/1.3 Arial,sans-serif;' +
              'background:white;padding:6px 10px;grid-template-columns:auto auto minmax(30px,1fr) auto;align-items:center';
            const [name, ramp, low, high] = node.children;
            for (const el of node.children) el.style.gridColumn='auto';
            ramp.style.cssText='height:11px;grid-column:3;grid-row:1;background:'+ramp.style.background;
            low.style.gridColumn='2';low.style.gridRow='1';high.style.gridColumn='4';high.style.gridRow='1'
        }""")
        block.details = ' · '.join(await legend.locator('strong,span').all_text_contents())
        await legend.evaluate("node => {node.style.fontSize=Math.max(15,Math.min(24,node.offsetWidth/36))+'px'}")
        with Image.open(io.BytesIO(await legend.screenshot(type='png'))) as picture:
            label = picture.convert('RGB')
    poster = await _frame(host, 0, label)
    if poster.getbbox() is None:
        raise ReportError('export_render_failed', '三维画布没有可用像素', 422)
    output = io.BytesIO()
    poster.save(output, 'PNG')
    block.image = output.getvalue()
    if animate:
        from playwright.async_api import Error as PlaybackError
        try:
            block.movie = await asyncio.wait_for(_orbit(host, label, poster), timeout=35)
        except (TimeoutError, OSError, ValueError, RuntimeError, PlaybackError):
            block.movie = b''
