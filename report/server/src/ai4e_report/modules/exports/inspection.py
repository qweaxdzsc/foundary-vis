"""固定阅读器中的全篇结构检查与有界分段取图，不依赖用户浏览器。"""

import asyncio
import base64
import math

from playwright.async_api import Error as BrowserError
from playwright.async_api import TimeoutError as BrowserTimeout

from ...infrastructure.errors import ReportError

# 取当前屏幕的实际阅读布局。不要套用 PDF 的换行、隐藏来源、拉伸工作流等专用样式。
_MEASURE = """expected => {
  const nodes = [...document.querySelectorAll('.report-offline .report-reader-element')];
  return nodes.map(el => {
    const r = el.getBoundingClientRect(), spec = expected[el.id];
    const chart = el.querySelector('[data-chart-ready]')?.dataset.chartReady;
    const error = el.querySelector('.ant-alert-error,[data-chart-ready=error]');
    const images = [...el.querySelectorAll('img')];
    const broken = images.some(i => i.complete && !i.naturalWidth);
    const waiting = (spec?.snapshot && !el.querySelector('[data-snapshot-ready=true]')) ||
      (spec?.chart && !chart) || (spec?.scene && !el.querySelector('[data-scene-ready=true] canvas')) ||
      [...el.querySelectorAll('iframe')].some(f => f.dataset.rendered !== 'true') ||
      images.some(i => !i.complete) || !!el.querySelector('.report-element-loading');
    const status = error || broken ? 'render_failed' : waiting ? 'render_pending' :
      r.width < 1 || r.height < 1 ? 'empty_element' : 'ready';
    const clipped = [el, ...el.querySelectorAll('h4,.report-scene-legend,.legend2,.report-element-content')]
      .some(n => {
        const css = getComputedStyle(n);
        return (['hidden','clip'].includes(css.overflowX) && n.scrollWidth > n.clientWidth+2) ||
               (['hidden','clip'].includes(css.overflowY) && n.scrollHeight > n.clientHeight+2)
      });
    return {id:el.id, x:Math.floor(r.x+scrollX), y:Math.floor(r.y+scrollY),
      width:Math.ceil(r.width), height:Math.ceil(r.height), overflow:clipped, chart, status};
  })
}"""


async def inspect_page(page, package, markup, options):
    """仅截图指定分段，返回全篇矩形和组件状态。超长元素可继续分段查看。"""
    try:
        async with asyncio.timeout(40):
            return await _inspect(page, package, markup, options)
    except (TimeoutError, BrowserError) as exc:
        raise ReportError("inspection_unavailable", "无法完成阅读器检查，请重试或拆分长报告", 503) from exc


async def _inspect(page, package, markup, options):
    """独立报告的就绪信号逐元素判断，单个失败不会抹掉其他元素的检查结果。"""
    specs = {
        el["id"]: {
            "chart": el["type"] == "echarts",
            "snapshot": bool(el.get("snapshots")),
            "scene": el["type"] == "scene3d"
            or any(
                package["snapshots"][sid]["data"].get("kind") == "scene3d"
                for sid in el.get("snapshots", {}).values()
            ),
        }
        for el in package["document"]["elements"]
    }
    await page.set_content(markup.decode(), wait_until="load")
    await page.wait_for_selector(".report-offline", state="attached", timeout=10000)
    await page.evaluate("document.fonts.ready")
    try:
        await page.wait_for_function(
            """specs => {
            const boxes = ("""
            + _MEASURE
            + """)(specs);
            return boxes.length === Object.keys(specs).length && boxes.every(b => b.status !== 'render_pending')
        }""",
            arg=specs,
            polling=250,
            timeout=15000,
        )
    except BrowserTimeout:
        # 下面保留实际未就绪的元素编号，禁止把超时标记为检查成功。
        pass
    await page.evaluate("document.fonts.ready")
    boxes = await page.evaluate(_MEASURE, specs)
    if {box["id"] for box in boxes} != set(specs):
        raise ReportError("inspection_incomplete", "阅读器未加载全部元素", 422)
    for box in boxes:
        box["segment"] = max(1, box["y"] // 900 + 1)
    width = page.viewport_size["width"]
    height = await page.evaluate(
        "Math.max(document.body.scrollHeight, document.documentElement.scrollHeight)"
    )
    target = options.get("element_id")
    x = y = 0
    if target:
        item = next((box for box in boxes if box["id"] == target), None)
        if not item:
            raise ReportError("element_not_found", "指定元素不存在", 404)
        x, y = max(0, item["x"]), max(0, item["y"])
        width, height = min(width - x, item["width"]), item["height"]
    count = max(1, math.ceil(height / 900))
    segment = options.get("segment", 1)
    if segment > count or width < 1 or height < 1:
        raise ReportError("invalid_segment", "该区域没有可查看的分段", 422, segments=count)
    offset = (segment - 1) * 900
    clip = {"x": x, "y": y + offset, "width": width, "height": min(height - offset, 900)}
    image = await page.screenshot(
        type="jpeg", quality=82, scale="css", full_page=True, clip=clip, timeout=8000
    )
    return {
        "boxes": boxes,
        "preview": base64.b64encode(image).decode(),
        "capture": {
            "kind": "server_render",
            "element_id": target,
            "segment": segment,
            "segments": count,
            "clip": clip,
            "viewport_width": page.viewport_size["width"],
        },
    }
