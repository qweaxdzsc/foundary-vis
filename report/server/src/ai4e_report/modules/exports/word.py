"""Word 输出使用可编辑的段落、原生表、题注和内部书签，按 A4 阅读顺序重排。"""
import io

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor

from .content import plain, width
from .office_svg import attach_svg
from .document_layout import appendix_link, document_rows, fractions, sources, two_column_code, workflow_names

_INK, _TEAL, _SOFT = '193448', '12677D', '536D80'
_BODY_MM = 176


def _node(tag, **attrs):
    """统一命名空间，禁止拼接任意用户 XML。"""
    elem = OxmlElement('w:' + tag)
    for key, value in attrs.items():
        elem.set(qn('w:' + key), str(value))
    return elem


def _font(run, size, color=_INK, bold=False, code=False):
    """为中西文分别指定字体，覆盖主题的占位字体。"""
    run.font.name = 'Courier New' if code else 'Arial'
    fonts = run.element.get_or_add_rPr().rFonts
    for key in ('asciiTheme', 'hAnsiTheme', 'eastAsiaTheme'):
        fonts.attrib.pop(qn('w:' + key), None)
    fonts.set(qn('w:eastAsia'), 'Noto Sans CJK SC')
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = RGBColor.from_string(color)
    return run


def _line(p, before=0, after=0, keep=False, line=1.17):
    """标题、图例与下方内容保持相邻，不将整张明细表锁死在一页。"""
    fmt = p.paragraph_format
    fmt.space_before, fmt.space_after = Pt(before), Pt(after)
    fmt.keep_with_next = keep
    fmt.widow_control = True
    fmt.line_spacing = line
    return p


def _page_fields(doc, package):
    """A4、页眉与页码字段，长报告仍可定位到修订与页。"""
    section = doc.sections[0]
    section.page_width, section.page_height = Mm(210), Mm(297)
    section.left_margin = section.right_margin = Mm(17)
    section.top_margin = section.bottom_margin = Mm(18)
    section.header_distance = section.footer_distance = Mm(8)
    for label, host in [('FOUNDRY   /   REPORT', section.header), ('', section.footer)]:
        p = _line(host.paragraphs[0])
        p.style = 'Normal'
        p.paragraph_format.tab_stops.add_tab_stop(Mm(_BODY_MM - 1), WD_TAB_ALIGNMENT.RIGHT)
        if label:
            _font(p.add_run(label + '\tREV. ' + plain(package['revision'])), 8, _SOFT)
        else:
            name = plain(package['name']).replace('\n', ' ')
            _font(p.add_run((name if width(name) < 86 else name[:36] + '…') + '\t'), 8, _SOFT)
            for key in ('PAGE', 'NUMPAGES'):
                if key == 'NUMPAGES':
                    _font(p.add_run('  /  '), 8, _SOFT)
                field = _node('fldSimple', instr=key)
                run = _font(p.add_run('1'), 8, _SOFT)
                field.append(run._r)
                p._p.append(field)
    for name, size, color in [('Normal', 10, _INK), ('Heading 1', 16, _TEAL), ('Heading 2', 12, _INK), ('Caption', 8.5, _SOFT)]:
        _font(doc.styles[name], size, color, name.startswith('Heading'))
        doc.styles[name].font.italic = False
    doc.core_properties.title = plain(package['name'])[:255]
    doc.core_properties.author = 'Foundry'


def _caption(parent, text, before=2):
    """图注与来源均可选择和编辑。"""
    p = _line(parent.add_paragraph(style='Caption'), before=before, after=2, line=1.06)
    _font(p.add_run(text), 8, _SOFT)
    return p


def _go_to(p, link):
    """使用 Word 内部书签链接到完整附录。"""
    target, text = link
    run = _font(p.add_run('　' + text + ' →'), 9, _TEAL, True)
    anchor = _node('hyperlink', anchor=target)
    anchor.append(run._r)
    p._p.append(anchor)


def _heading(parent, b, force=False, column=False):
    """真实标题样式进入导航大纲，附录在新页开始。"""
    title = b.title
    if not title and not force:
        return
    level = 1 if b.heading or b.id.startswith('appendix_') else 2
    p = parent.paragraphs[0] if column else parent.add_paragraph(style=f'Heading {level}')
    _line(p, before=9 if not column else 4, after=5, keep=True, line=1.12)
    if force:
        p.paragraph_format.page_break_before = True
    if b.id.startswith('appendix_') and b.id[9:].isdigit():
        p._p.append(_node('bookmarkStart', id=b.id[9:], name=b.id))
    _font(p.add_run(title), (15 if level == 1 else 11.5) if title else 1, _TEAL if level == 1 else _INK, True)
    if b.id.startswith('appendix_') and b.id[9:].isdigit():
        p._p.append(_node('bookmarkEnd', id=b.id[9:]))


def _grid(parent, ratios, mm, padding=65):
    """固定列宽和边距，布局表无边框，科学数值表按内容分配空间。"""
    table = parent.add_table(rows=1, cols=len(ratios))
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for col, ratio in zip(table.columns, ratios):
        col.width = Mm(mm * ratio)
    borders = _node('tblBorders')
    margins = _node('tblCellMar')
    for side in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'):
        borders.append(_node(side, val='nil'))
        if not side.startswith('inside'):
            margins.append(_node(side, w=padding if side in ('left', 'right') else 0, type='dxa'))
    table._tbl.tblPr.append(borders)
    table._tbl.tblPr.append(margins)
    for cell, ratio in zip(table.rows[0].cells, ratios):
        cell.width = Mm(mm * ratio)
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.TOP
    return table


def _data_table(parent, data, with_note=False):
    """表头跨页重复，宽表按列组输出，异常超高行允许 Office 自动续排。"""
    groups = list(data.groups())
    for group_index, group in enumerate(groups, 1):
        if len(groups) > 1:
            tag = _caption(parent, f'列组 {group_index} / {len(groups)}　首列重复用于定位')
            tag.paragraph_format.keep_with_next = True
        ratios = group.ratios()
        table = _grid(parent, ratios, _BODY_MM, 75)
        table.rows[0]._tr.get_or_add_trPr().append(_node('tblHeader'))
        for i, values in enumerate([group.header, *group.rows]):
            row = table.add_row() if i else table.rows[0]
            if all(width(v) < 600 and plain(v).count('\n') < 34 for v in values):
                row._tr.get_or_add_trPr().append(_node('cantSplit'))
            for j, cell in enumerate(row.cells):
                value = plain(values[j] if j < len(values) else None)
                cell._tc.get_or_add_tcPr().append(_node('shd', fill='1B526A' if not i else ('F0F5F8' if i % 2 == 0 else 'FFFFFF')))
                p = _line(cell.paragraphs[0], before=2.4, after=2.4,
                          keep=not i or (i == len(group.rows) and with_note), line=1.08)
                p.paragraph_format.widow_control = False
                mark = group.bookmarks.get(i-1) if not j else None
                if mark:
                    p._p.append(_node('bookmarkStart', id=mark.split('_')[-1], name=mark))
                _font(p.add_run(value), 8.5, _INK if i else 'FFFFFF', not i)
                if mark:
                    p._p.append(_node('bookmarkEnd', id=mark.split('_')[-1]))


def _picture(p, b, mm, height=147, keep=False):
    """保留完整纵横比和可访问的元素身份，避免从相邻段落猜测图片含义。"""
    _line(p, after=1, keep=keep, line=1)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    if b.svg:
        height = min(height, 74)
    scale = min(mm / b.ratio, height)
    shape = p.add_run().add_picture(io.BytesIO(b.image), width=Mm(scale*b.ratio), height=Mm(scale))
    if b.kind == 'echarts' and b.svg:
        attach_svg(p.part, shape._inline, b.svg, word=True, chart=True)
    if b.workflow:
        attach_svg(p.part, shape._inline, b.workflow.view.svg, word=True)
    props = shape._inline.docPr
    props.set('name', 'report:' + b.id)
    props.set('descr', b.title or b.kind)
    props.set('title', b.title or b.kind)


def _graph(parent, b, names):
    """Studio 拓扑与节点索引并列，正文仍可搜索节点名称。"""
    row = _grid(parent, [.48, .52], _BODY_MM).rows[0]
    row._tr.get_or_add_trPr().append(_node('cantSplit'))
    left, right = row.cells
    _picture(left.paragraphs[0], b, 79, 122)
    _font(_line(right.paragraphs[0], before=4, after=7).add_run(b.note), 11, _TEAL, True)
    for i, name in enumerate(names, 1):
        p = _line(right.add_paragraph(), before=3, after=5)
        _font(p.add_run(f'{i:02}　'), 9, _TEAL, True)
        _font(p.add_run(name), 10)
        if b.workflow and i <= len(b.workflow.nodes):
            node = b.workflow.nodes[i-1]
            if node.name == name and node.bookmark:
                _go_to(p, (node.bookmark, '参数'))
    if b.workflow:
        _caption(right, '放大文档可查看节点和连线。')


def _columns(doc, number):
    """连续分节保持页眉与页码。只影响长、短行占多数的代码附录。"""
    section = doc.add_section(WD_SECTION.CONTINUOUS)
    cols = section._sectPr.find(qn('w:cols'))
    if cols is None:
        cols = _node('cols')
        section._sectPr.append(cols)
    cols.set(qn('w:num'), str(number))
    cols.set(qn('w:space'), '430')
    cols.set(qn('w:sep'), '1' if number == 2 else '0')


def _body(parent, b, mm=_BODY_MM, column=False):
    """正文保持独立段落，代码保留缩进，短结论用浅底区分。"""
    link = appendix_link(b)
    if b.kind == 'reference':
        p = _line(parent.add_paragraph(), before=4, after=3)
        _font(p.add_run(b.title + '　'), 10, _INK, True)
        _font(p.add_run(b.text), 9, _SOFT)
        if link:
            _go_to(p, link)
        return
    if b.code:
        split = two_column_code(b)
        if split:
            _columns(parent, 2)
        for line in b.text.splitlines():
            p = _line(parent.add_paragraph(), line=Pt(11.7))
            p.paragraph_format.left_indent = Mm(2)
            p._p.get_or_add_pPr().append(_node('shd', fill='F2F6F8'))
            p.paragraph_format.keep_together = len(line) < 2000
            _font(p.add_run(line), 8.5, code=True)
        if split:
            _columns(parent, 1)
    elif b.text:
        for line in b.text.split('\n'):
            p = _line(parent.add_paragraph(), before=1.5, after=2.5)
            if b.kind in ('conclusion', 'missing'):
                p._p.get_or_add_pPr().append(_node('shd', fill='ECF5F6' if b.kind == 'conclusion' else 'F2F5F8'))
                p.paragraph_format.left_indent = Mm(2)
            _font(p.add_run(line), 9 if b.kind in ('steps', 'missing') else 10)
    if b.table:
        _data_table(parent, b.table, bool(b.note or b.source))
    names = workflow_names(b) if not column else []
    if names:
        _graph(parent, b, names)
    elif b.visual:
        _picture(parent.add_paragraph(), b, mm, 112 if column else 147, keep=bool(b.source or b.note))
        if b.workflow:
            targets = [node for node in b.workflow.nodes[:10] if node.bookmark]
            if targets:
                links = _caption(parent, '节点参数')
                for node in targets:
                    _go_to(links, (node.bookmark, node.name))
    if (b.note and not names and not b.svg) or link:
        p = _caption(parent, b.note)
        if link:
            _go_to(p, link)


def word(package, blocks):
    """按共享纸张布局写出 DOCX，不依赖桌面 Office 服务。"""
    doc = Document()
    _page_fields(doc, package)
    p = _line(doc.add_paragraph(), after=6, keep=True)
    _font(p.add_run(plain(package['name'])), 21, _INK, True)
    force, started = False, False
    for group in document_rows(blocks):
        b = group[0]
        if b.kind == 'page-break':
            force = started
            continue
        if len(group) == 1:
            if b.kind != 'reference':
                _heading(doc, b, force)
            elif force:
                doc.add_page_break()
            _body(doc, b)
        else:
            if force:
                doc.add_page_break()
            ratios = fractions(group)
            row = _grid(doc, ratios, _BODY_MM).rows[0]
            row._tr.get_or_add_trPr().append(_node('cantSplit'))
            for item, cell, ratio in zip(group, row.cells, ratios):
                _heading(cell, item, column=True)
                _body(cell, item, _BODY_MM*ratio - 4, True)
        if sources(group):
            _caption(doc, sources(group))
        force, started = False, True
    output = io.BytesIO()
    doc.save(output)
    return output.getvalue()
