"""按可读字号估算演示文字与表格。只在单元格需要跨页时切片，保留完整正文。"""
from dataclasses import dataclass, replace
import math
import unicodedata

from ...infrastructure.errors import ReportError
from .content import Block, Table, plain

BODY_W, BODY_H = 892, 391
CELL_FONT, CELL_LINE, LABEL = 12, 15.6, 24


def length(text):
    """估算半角、中文、窄字符和大写缩写在 Arial 下占用的 em 数。"""
    return sum(1.04 if unicodedata.east_asian_width(c) in ('W', 'F') else
               .92 if c in 'WM@%mw' else .35 if c in " .:,';|!ijlI" else
               .73 if c.isupper() else .61 for c in text)


def wrap(text, width, size):
    """按可用点数分行，保留换行和每个原始字符；优先在单词边界断行。"""
    capacity = max(1.1, width / size)
    lines = []
    for paragraph in str(text).split('\n'):
        start, space, used = 0, -1, 0.
        for i, char in enumerate(paragraph):
            step = length(char)
            if used + step > capacity and start < i:
                end = space if space > start and (i-space) < capacity*.35 else i
                # 中文行首不单留标点，行末不留左括号。标点前的数字与单位一起向后移。
                if end > start+1 and end < len(paragraph) and paragraph[end] in '，。；：？！、）》】”':
                    end -= 1
                if end > start+1 and paragraph[end-1] in '（《【“':
                    end -= 1
                lines.append(paragraph[start:end])
                start, used, space = end, length(paragraph[end:i]), -1
            used += step
            if char in ' /-_.，。、':
                space = i + 1
        lines.append(paragraph[start:])
    return lines


def short(text, width, size):
    """仅缩写页眉和题签，完整标题保存在本页备注。"""
    return text if length(text) * size <= width and '\n' not in text else wrap(text, width - size*1.5, size)[0] + '…'


@dataclass
class Grid:
    """行高及折行文本用于排版校验与实际写出，避免两处计算不一致。"""
    ratios: list
    rows: list
    heights: list

    @property
    def height(self):
        """当前表格的总高度，单位为磅。"""
        return sum(self.heights)


@dataclass
class Part:
    """逻辑内容片；固定分页的片段不参与二次缩放。"""
    block: Block
    notes: str = ''
    grid: Grid | None = None
    fixed: bool = False
    page: str = ''


def _row(values, widths):
    """按实际列宽估算每一个单元格的行数。"""
    return [wrap(plain(values[i] if i < len(values) else None), max(15, col - 15), CELL_FONT)
            for i, col in enumerate(widths)]


def table_pages(table, height):
    """宽表重复首列，跨页表重复表头。均分最后两页，避免单行末页。"""
    for group in table.groups():
        ratios = group.ratios()
        widths = [BODY_W*r for r in ratios]
        header = _row(group.header, widths)
        head_height = 9 + CELL_LINE * max(map(len, header))
        budget = height - head_height
        limit = math.floor((budget - 7) / CELL_LINE)
        if limit < 1:
            raise ReportError('office_header_too_long', '表头过长，无法保留可读的列名，请使用 Word 或 ZIP', 422)
        fragments = []
        for row in group.rows:
            values = _row(row, widths)
            lines = max(map(len, values))
            for start in range(0, lines, limit):
                content = ['\n'.join(cell[start:start+limit]) for cell in values]
                fragments.append((content, 7 + CELL_LINE * min(limit, lines-start)))
        pages, current, used = [], [], 0
        for fragment in fragments:
            if current and used + fragment[1] > budget:
                pages.append(current)
                current, used = [], 0
            current.append(fragment)
            used += fragment[1]
        pages.append(current)
        if len(pages) > 1:
            left, right = pages[-2:]
            while len(left) > 1 and sum(h for _, h in right) + left[-1][1] < sum(h for _, h in left):
                if sum(h for _, h in right) + left[-1][1] > budget:
                    break
                right.insert(0, left.pop())
        for page in pages:
            yield Grid(ratios, [['\n'.join(cell) for cell in header], *[r for r, _ in page]],
                       [head_height, *[h for _, h in page]])


def _notes_table(table):
    """备注中的所有行均保留原顺序和数值精度。"""
    return '\n'.join('\t'.join(plain(value) for value in row) for row in [table.header, *table.rows])


def _with_notes(part, text):
    """超长技术材料在多页备注中连续保存，单个 XML 文本段保持在 Office 限制内。"""
    chunks = [text[i:i+23000] for i in range(0, len(text), 23000)] or ['']
    for index, chunk in enumerate(chunks, 1):
        if len(chunks) == 1:
            yield replace(part, notes=chunk)
        else:
            yield replace(part, notes=chunk, page=f'备注 {index} / {len(chunks)}', fixed=True)


def split_block(block):
    """技术细节与主叙述分层；长正文和普通表格保留可见全量内容。"""
    b = block
    if b.kind == 'parameters' and b.table and len(b.table.rows) > 14:
        ref = replace(b, kind='reference', text=f'{len(b.table.rows)} 项参数，明细见本页备注', table=None)
        yield from _with_notes(Part(ref), _notes_table(b.table))
    elif b.code and (len(b.text.splitlines()) > 15 or len(b.text) > 1200):
        ref = replace(b, kind='reference', text=f'{len(b.text.splitlines())} 行，全文见本页备注', note='')
        yield from _with_notes(Part(ref), b.text)
    elif b.table:
        notes = ''
        if b.kind == 'key-metrics' and len(b.table.rows) > 13:
            notes = _notes_table(b.table)
            # 预览与作业信息同页时，仍需给两块的表头、来源和块间距留足空间。
            count = 9
            while count > 3:
                sample = Table(b.table.header, b.table.rows[:count])
                pages = list(table_pages(sample, BODY_H - 44))
                if len(pages) == 1 and pages[0].height <= BODY_H - 135:
                    break
                count -= 1
            b = replace(b, table=Table(b.table.header, b.table.rows[:count]),
                        note=f'前 {count} 项，全部 {len(b.table.rows)} 项见本页备注。' + b.note)
        intro = len(wrap(b.text, BODY_W, 12))*16 + 6 if b.text else 0
        if intro > 120:
            yield from split_block(replace(b, table=None, kind='text', note=''))
            b, intro = replace(b, text=''), 0
        reserve = LABEL + intro + (19 if b.note else 0)
        grids = list(table_pages(b.table, BODY_H - reserve))
        for i, grid in enumerate(grids, 1):
            piece = replace(b, text=b.text if i == 1 else '')
            part = Part(piece, grid=grid, fixed=len(grids)>1,
                        page=f'{i} / {len(grids)}' if len(grids)>1 else '')
            yield from _with_notes(part, notes if i == 1 else '')
    elif b.visual:
        yield Part(b)
    else:
        size, line = type_size(b)
        lines = wrap(b.text, BODY_W - 14, size)
        limit = int((BODY_H - 38) // line)
        pages = max(1, math.ceil(len(lines)/limit))
        n = math.ceil(len(lines)/pages)
        for i in range(pages):
            original = b.text if pages == 1 else '\n'.join(lines[i*n:(i+1)*n])
            yield Part(replace(b, text=original), fixed=pages>1, page=f'{i+1} / {pages}' if pages>1 else '')


def type_size(b):
    """正文、结论、状态说明分别使用独立字号和行距下限。"""
    if b.code:
        return 13, 17
    if b.kind == 'missing':
        return 13, 18
    if b.kind == 'reference':
        return 14, 19
    if b.kind == 'conclusion':
        return 17, 25
    return 18, 25
