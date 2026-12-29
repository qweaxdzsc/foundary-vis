"""演示文稿的原生文本、表格和媒体绘制。坐标来自已通过容量检查的版式。"""
import io

from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.xmlchemy import OxmlElement
from pptx.oxml.ns import qn
from pptx.util import Pt

from .office_layout import CELL_FONT, CELL_LINE, LABEL, length, short, type_size, wrap
from .slide_chart import draw_chart, editable
from .office_svg import attach_svg

INK, TEAL, SOFT = '152F45', '126C80', '516C80'


def _style(p, content, size, color, bold, line, align=PP_ALIGN.LEFT):
    """指定中英文字形和实际行距，关闭依赖本机主题的自动缩小。"""
    p.space_before = p.space_after = Pt(0)
    p.line_spacing = Pt(line)
    p.alignment = align
    run = p.add_run()
    run.text = content
    run.font.name = 'Arial'
    run.font.size = Pt(size)
    run.font.color.rgb = RGBColor.from_string(color)
    run.font.bold = bold
    ea = OxmlElement('a:ea')
    ea.set('typeface', 'Noto Sans CJK SC')
    run._r.get_or_add_rPr().append(ea)


def text(slide, name, content, x, y, w, h, size, color=INK, bold=False, line=None, right=False):
    """按已测算的行写入，段落仍可编辑。单行标题的全称在演讲者备注中。"""
    shape = slide.shapes.add_textbox(Pt(x), Pt(y), Pt(w), Pt(h))
    shape.name = name
    frame = shape.text_frame
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.word_wrap = False
    frame.vertical_anchor = MSO_ANCHOR.TOP
    frame.margin_left = frame.margin_top = frame.margin_bottom = frame.margin_right = Pt(0)
    for idx, part in enumerate(content.split('\n')):
        p = frame.add_paragraph() if idx else frame.paragraphs[0]
        _style(p, part, size, color, bold, line or size*1.24, PP_ALIGN.RIGHT if right else PP_ALIGN.LEFT)
    return shape


def _grid(slide, slot, y):
    """行高和折行复用规划时的测量值，禁止 Office 再按等宽表格自动重排。"""
    part, grid = slot.part, slot.part.grid
    obj = slide.shapes.add_table(len(grid.rows), len(grid.ratios), Pt(slot.x), Pt(y), Pt(slot.w), Pt(grid.height))
    obj.name = 'report:' + part.block.id
    table = obj.table
    table.first_row = True
    table.horz_banding = False
    for i, ratio in enumerate(grid.ratios):
        table.columns[i].width = Pt(ratio*slot.w)
    for i, values in enumerate(grid.rows):
        table.rows[i].height = Pt(grid.heights[i])
        for j, value in enumerate(values):
            cell = table.cell(i, j)
            cell.fill.solid()
            cell.fill.fore_color.rgb = RGBColor.from_string('1D566B' if i == 0 else 'EDF4F7' if i%2 else 'F8FAFC')
            cell.margin_left = cell.margin_right = Pt(6)
            cell.margin_top = cell.margin_bottom = Pt(1)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.text_frame.word_wrap = False
            for k, line in enumerate(value.split('\n')):
                p = cell.text_frame.add_paragraph() if k else cell.text_frame.paragraphs[0]
                _style(p, line, CELL_FONT, INK if i else 'FFFFFF', not i, CELL_LINE)
    return y + grid.height


def _media(slide, b, x, y, w, h):
    """等比内接。视频使用同一个有色标的海报，旧阅读器降级为完整 PNG。"""
    if editable(b):
        draw_chart(slide, b, x, y, w, h)
        return
    height = min(h, w / b.ratio)
    width = height*b.ratio
    pos = (Pt(x+(w-width)/2), Pt(y+(h-height)/2), Pt(width), Pt(height))
    if b.movie:
        # 海报与视频同位叠放。缺少媒体解码器的预览器、打印及 PDF 转存仍能显示原始视角。
        poster = slide.shapes.add_picture(io.BytesIO(b.image), *pos)
        poster.name = 'poster:' + b.id
        shape = slide.shapes.add_movie(io.BytesIO(b.movie), *pos, poster_frame_image=io.BytesIO(b.image), mime_type='video/mp4')
        # 本地播放动作由 p14:media 和 a:videoFile 寻址，不需要一个空的外链关系。
        for action in shape._element.xpath('.//a:hlinkClick[@action="ppaction://media"]'):
            if action.get(qn('r:id')) == '':
                action.attrib.pop(qn('r:id'))
    else:
        shape = slide.shapes.add_picture(io.BytesIO(b.image), *pos)
    if b.kind == 'echarts' and b.svg:
        attach_svg(slide.part, shape._element, b.svg, word=False, chart=True)
    if b.workflow:
        attach_svg(slide.part, shape._element, b.workflow.view.svg, word=False)
    shape.name = 'report:' + b.id
    attrs = shape._element.xpath('.//p:cNvPr')
    if attrs:
        attrs[0].set('descr', b.title or b.kind)


def _figure_label(b):
    """原生曲线标明横轴、对数设置和末次实测值，视频区分相机运动与时间序列。"""
    if b.kind == 'scene3d':
        return '相机转动 · 点击播放' if b.movie else '保存视角'
    if b.movie or b.kind in ('video', 'upload-video'):
        return b.note
    if editable(b):
        log = ' · log₁₀' if b.settings.get('y') != 'linear' else ''
        if len(b.series)==1:
            point = b.series[0]['points'][-1]
            return f"Step {point['step']}   /   {point['value']:.4g}{log}"
        return 'Step' + log
    if b.kind == 'workflow-canvas':
        return b.note
    return ''


def draw_slot(slide, slot, title):
    """每个块完全落在规划出的矩形中，来源可在演讲者备注中独立追溯。"""
    b, x, y, w, h = slot.part.block, slot.x, slot.y, slot.w, slot.h
    label = b.title if b.title != title else ''
    tag = _figure_label(b)
    side = min(w*.55, length(tag)*10 + 8) if tag else 0
    if b.kind == 'scene3d' and b.details and label:
        full = label + ' · ' + b.details.split(' · ')[0]
        if length(full)*14 < w-side-7:
            label = full
    if label or tag:
        if label:
            font = 14 if length(label)*14 <= w-side-6 else 12
            text(slide, 'label:'+b.id, short(label, w-side-6, font), x, y, w-side-5, LABEL, font, INK, True)
        if tag:
            text(slide, 'caption:'+b.id, short(tag, side, 10), x+w-side, y+2, side, 18, 10, TEAL, True, right=True)
        y += LABEL
        h -= LABEL
    if b.visual:
        _media(slide, b, x, y, w, h)
        return
    if slot.part.grid:
        if b.text:
            lines = wrap(b.text, w, 12)
            text(slide, 'summary:'+b.id, '\n'.join(lines), x, y, w, len(lines)*16, 12, SOFT, line=16)
            y += len(lines)*16 + 6
        y = _grid(slide, slot, y)
        if b.note:
            text(slide, 'note:'+b.id, short(b.note, w, 11), x, y+3, w, 16, 11, SOFT)
    elif b.text:
        size, line = type_size(b)
        lines = wrap(b.text, w-14, size)
        text(slide, 'report:'+b.id, '\n'.join(lines), x, y, w, h, size,
             SOFT if b.kind in ('reference', 'missing') else INK, line=line)
