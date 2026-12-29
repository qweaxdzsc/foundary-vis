"""PowerPoint 导出。正文照顾投影阅读，长技术资料保留在对应幻灯片的演讲者备注。"""
import io

from pptx import Presentation
from pptx.util import Pt

from .content import plain
from .document_layout import sources, workflow_names
from .office_layout import BODY_W, short
from .slide_plan import LEFT, TOP, plan
from .slide_shapes import INK, SOFT, TEAL, draw_slot, text
from .workflow_slides import add_details


def _title(page, name):
    """使用用户章节和真实元素标题，避免用未核实的结论作为演示标题。"""
    blocks = [s.part.block for s in page.slots]
    kinds = {b.kind for b in blocks}
    if page.chapter:
        return page.chapter
    if len(blocks)==1:
        return blocks[0].title or name
    if kinds == {'scene3d'}:
        return '三维视角对照'
    if kinds == {'metric-curve', 'scene3d'}:
        return '监控曲线与三维结果'
    if kinds == {'job-info', 'key-metrics'}:
        return '作业信息与关键指标'
    if 'workflow-canvas' in kinds:
        return '工作流与配置'
    if 'steps' in kinds:
        return '运行记录与数据可用性' if 'missing' in kinds else '运行记录'
    labels = list(dict.fromkeys(b.title for b in blocks if b.title and b.kind != 'conclusion'))
    return '　/　'.join(labels[:2]) or name


def _notes(page, name):
    """正文缩写不丢全称、来源、核验状态和长技术依据。"""
    items = [name, page.chapter]
    for slot in page.slots:
        part, b = slot.part, slot.part.block
        rows = [b.title or b.kind, b.source, b.note]
        if b.kind in ('workflow-canvas', 'scene3d'):
            rows.append(b.details)
        if b.kind == 'scene3d' and b.movie:
            rows.append('短片仅改变相机角度，几何和标量固定。完整交互保留在离线 HTML 中。')
        if b.series:
            rows.append(' / '.join(f"{line.get('key', '')} · {len(line.get('points', []))} 点" for line in b.series))
        if part.notes:
            rows.append(part.notes)
        items.append('\n'.join(filter(None, rows)))
    return '\n\n'.join(filter(None, items))


def _workflow_index(slide, page):
    """纵向拓扑可用右侧余量列出真实原子，空间不足时完整名称仍留在备注。"""
    first = page.slots[0]
    flow = first.part.block.workflow
    links = {}
    labels = workflow_names(first.part.block)
    if not labels or page.template != 'aside' or not all(s.part.block.kind == 'reference' for s in page.slots[1:]):
        return links
    ref = page.slots[1]
    line = min(27, (ref.y - TOP - 38) / len(labels))
    if line < 17:
        return links
    text(slide, 'workflow-index', '放映时点击节点查看详情' if flow else '节点概览', ref.x, TOP, ref.w, 22, 14, INK, True)
    for index, label in enumerate(labels, 1):
        y = TOP+26+(index-1)*line
        number = text(slide, 'node-number', f'{index:02}', ref.x, y+1, 30, line-1, 12, TEAL, True)
        name = text(slide, 'node-label', short(label, ref.w-36, 14), ref.x+34, y, ref.w-34, line, 14, line=min(line, 19))
        if flow and index <= len(flow.nodes) and flow.nodes[index-1].name == label:
            links[index-1] = [number, name]
    return links


def slides(package, blocks):
    """输出标准宽屏 16:9。保留原图、图表数据和真正的内嵌媒体，不访问外链。"""
    deck = Presentation()
    deck.slide_width, deck.slide_height = Pt(960), Pt(540)
    name = plain(package['name'])
    deck.core_properties.title, deck.core_properties.author = name[:255], 'Foundry'
    pages = plan(blocks)
    details = []
    if not pages:
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        text(slide, 'title', short(name, BODY_W, 26), LEFT, 45, BODY_W, 42, 26, INK, True)
    for index, page in enumerate(pages, 1):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        title = _title(page, name)
        detail = page.slots[0].part.page
        heading = ('FOUNDRY     /     ' + name) if title != name else 'FOUNDRY     /     REPORT'
        text(slide, 'header', short(heading, 730, 10.5), LEFT, 15, 730, 17, 10.5, TEAL, True)
        text(slide, 'revision', 'REV. ' + plain(package['revision']), 765, 15, 161, 17, 10.5, SOFT, right=True)
        text(slide, 'title', short(title, BODY_W-120 if detail else BODY_W, 26), LEFT, 36, BODY_W-120 if detail else BODY_W, 40, 26, INK, True)
        if detail:
            text(slide, 'continuation', detail, 810, 45, 116, 22, 13, SOFT, right=True)
        for slot in page.slots:
            draw_slot(slide, slot, title)
        labels = _workflow_index(slide, page)
        for i, slot in enumerate(page.slots):
            if slot.part.block.workflow:
                details.append((slide, slot.part.block, labels if i == 0 else {}))
        footer = sources([s.part.block for s in page.slots])
        if footer:
            text(slide, 'sources', short(footer, 784, 9.5), LEFT, 505, 784, 18, 9.5, SOFT)
        text(slide, 'number', f'{index:02}   /   {len(pages):02}', 820, 504, 106, 18, 10.5, TEAL, True, right=True)
        slide.notes_slide.notes_text_frame.text = _notes(page, name)
    # 全部正文确定后再追加隐藏页，页码、正常放映顺序和图表数据均不改变。
    for overview, block, labels in details:
        add_details(deck, overview, block, labels)
    output = io.BytesIO()
    deck.save(output)
    return output.getvalue()
