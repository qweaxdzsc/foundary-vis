"""工作流矢量视图。几何、可见文字、连线路径都来自本次冻结的 Studio。"""
import base64
from collections import Counter
from dataclasses import dataclass, field
import hashlib
import io
import json
from pathlib import Path

from PIL import Image

from ...infrastructure.errors import ReportError
from .content import plain


@dataclass
class View:
    """同一矢量图及其兼容位图，供不支持 SVG 的 Office 阅读器使用。"""
    svg: str
    width: float
    height: float
    png: bytes = b''


@dataclass
class Node:
    """坐标均为相对全图的比例，位置不依赖 PDF 页码或 Office 纸张。"""
    name: str
    box: tuple
    view: View | None = None
    params: list = field(default_factory=list)
    bookmark: str = ''


@dataclass
class Workflow:
    """保留整图和主节点定位信息，局部图只为演示文稿构建。"""
    view: View
    nodes: list[Node]
    key: str


def _invalid():
    """拒绝无内容或不完整的画布，避免把空白图片当作导出成功。"""
    return ReportError('workflow_render_incomplete', 'Studio 工作流节点或连线未完整呈现，请重试导出', 422)


def _view(x, y, w, h, body):
    """坐标平移到原点，兼容不能正确处理负 viewBox 的 Office 预览器。"""
    if not (0 < w <= 1_000_000 and 0 < h <= 1_000_000):
        raise _invalid()
    return View(f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
                f'<rect width="{w}" height="{h}" fill="#f4f6f8"/>'
                f'<g transform="translate({-x} {-y})">{body}</g></svg>', w, h)


def build_workflow(scene, graph, key, details=False):
    """将卡片与固定文档逐一对齐，不用名字猜测画布上的节点身份。"""
    nodes = graph['nodes']
    if not scene or scene['count'] < len(graph.get('edges') or []):
        raise _invalid()
    cards = {card['id']: card for card in scene['nodes']}
    if (len(scene['nodes']) != len(cards) or len(cards) != len(nodes) or set(cards) != {n['id'] for n in nodes}
            or any('<text ' not in c['body'] or min(c['width'], c['height']) <= 0 for c in cards.values())):
        raise _invalid()
    left, top, width, height = (scene[k] for k in ('left', 'top', 'width', 'height'))
    for card in cards.values():
        if not (left <= card['x'] <= left + width - card['width']
                and top <= card['y'] <= top + height - card['height']):
            raise _invalid()
    body = scene['lines'] + ''.join(c['body'] for c in cards.values())
    view = _view(left, top, width, height, body)
    targets = []
    for n in [n for n in nodes if n.get('kind') == 'atom'] or nodes:
        card = cards[n['id']]
        x, y, w, h = (card[k] for k in ('x', 'y', 'width', 'height'))
        box = (x-left)/width, (y-top)/height, w/width, h/height
        item = Node(plain(n.get('name') or n['id']).replace('\n', ' '), box)
        if details and len(targets) < 10:
            item.view = _view(x-.5, y-.5, w+1, h+1, card['body'])
        targets.append(item)
    return Workflow(view, targets, key)


async def _bitmap(page, view, edge):
    """直接解码离线 SVG 生成有界 PNG，不经过 iframe 滚动、裁切或屏幕截图。"""
    scale = min(edge/max(view.width, view.height), 3)
    size = [max(1, round(v * scale)) for v in (view.width, view.height)]
    raw = await page.evaluate("""async ([svg, w, h]) => {
        const image = new Image()
        image.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg)
        await image.decode()
        const canvas=document.createElement('canvas')
        canvas.width=w
        canvas.height=h
        canvas.getContext('2d').drawImage(image,0,0,w,h)
        return canvas.toDataURL('image/png').split(',')[1]
    }""", [view.svg, *size])
    view.png = base64.b64decode(raw, validate=True)
    with Image.open(io.BytesIO(view.png)) as im:
        if im.convert('L').getextrema()[0] >= 150:
            raise _invalid()


async def capture_workflow(block, frame, graph, details):
    """等待 Studio 的布局稳定，导出独立于相机的全图，包括视口以外的节点。"""
    nodes, edges = graph.get('nodes') or [], graph.get('edges') or []
    if not nodes:
        block.kind, block.text = 'missing', '当前工作流快照未记录节点'
        return
    script = Path(__file__).with_name('workflow_svg.js').read_text(encoding='utf-8')
    # 部分旧版 Studio 在 rendered 回执后才更新 SVG 连线。
    for attempt in range(3):
        scene = await frame.evaluate(script)
        try:
            graph_view = build_workflow(scene, graph, 'wf'+hashlib.sha256(block.id.encode()).hexdigest()[:16], details)
            break
        except ReportError:
            if attempt == 2:
                raise
            await frame.evaluate('() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(()=>done(1))))')
    block.workflow = graph_view
    block.note = f'{len(nodes)} 个节点　/　{len(edges)} 条连线'
    block.details = '\n'.join(n.name for n in graph_view.nodes)
    block.ratio = graph_view.view.width / graph_view.view.height
    await _bitmap(frame.page, graph_view.view, 3600)
    block.image = graph_view.view.png
    for node in graph_view.nodes:
        if node.view:
            await _bitmap(frame.page, node.view, 1440)


def bind_parameters(blocks, package):
    """只关联同作业、完全相同文档的已导入参数表。同名节点不建立歧义链接。"""
    elements = {e['id']: e for e in package['document']['elements']}

    def signature(b):
        """不同作业即使使用同一工作流，也不共享参数定位。"""
        refs = elements[b.id].get('snapshots') or {}
        if len(refs) != 1:
            return None, {}
        job, sid = next(iter(refs.items()))
        graph = package['snapshots'][sid]['data']['compilation']['document']
        return (job, hashlib.sha256(json.dumps(graph, sort_keys=True).encode()).digest()), graph

    tables = {}
    for b in blocks:
        if b.kind == 'parameters' and b.table and b.table.header == ['节点', '参数', '值']:
            key, _ = signature(b)
            if key and key not in tables:
                tables[key] = b.table
    serial = 100000
    for b in blocks:
        if not b.workflow:
            continue
        key, graph = signature(b)
        if key not in tables:
            continue
        table = tables[key]
        names = Counter(n.get('name') for n in graph['nodes'])
        for node in b.workflow.nodes:
            if names[node.name] != 1 or node.name == '全局值':
                continue
            rows = [(i, r) for i, r in enumerate(table.rows) if r[0] == node.name]
            if rows:
                node.params = [r[1:] for _, r in rows]
                row = rows[0][0]
                if row not in table.bookmarks:
                    serial += 1
                    table.bookmarks[row] = f'param_{serial}'
                node.bookmark = table.bookmarks[row]
