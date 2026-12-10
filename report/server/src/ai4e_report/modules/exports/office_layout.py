"""Office按实际可用面积拆分原生文字和表格，不截断科学内容。"""
import unicodedata
from ...infrastructure.errors import ReportError


def wrapped_lines(text, capacity):
    """中文按全宽、拉丁字母按半宽预算换行，显式段落和所有字符均保留。"""
    lines = []
    for paragraph in str(text).split('\n'):
        current, used = '', 0
        for char in paragraph:
            width = 2 if unicodedata.east_asian_width(char) in {'W', 'F'} else 1
            if current and used + width > capacity:
                lines.append(current)
                current, used = '', 0
            current += char
            used += width
        lines.append(current)
    return lines


def slide_area(title):
    """长标题增加实际占高，正文区域随之缩小且字号保持可阅读。"""
    lines = wrapped_lines(title, 73)
    title_height = max(.65, len(lines) * 30 / 72)
    top = .35 + title_height + .2
    return '\n'.join(lines), title_height, top, max(2.5, 6.75 - top)


def text_pages(text, height):
    """18磅正文按可见行数分页，不靠缩小全部文字掩盖溢出。"""
    lines = wrapped_lines(text, 92)
    limit = max(1, int(height * 72 / 25))
    return ['\n'.join(lines[offset:offset + limit]) for offset in range(0, len(lines), limit)]


def table_pages(columns, rows, height):
    """宽表重复首列分组，长单元格跨页续写，所有行和列都保留。"""
    count = len(columns)
    groups = [list(range(count))] if count <= 6 else [[0, *range(offset, min(count, offset + 5))] for offset in range(1, count, 5)]
    pages = []
    for indices in groups:
        capacity = max(8, int((12.3 * 72 / max(1, len(indices)) - 20) / 6.2))
        header = [str(columns[index]) for index in indices]
        header_lines = max([len(wrapped_lines(value, capacity)) for value in header] or [1])
        budget = height * 72 - (header_lines * 18 + 10)
        maximum_lines = int((budget - 10) / 18)
        if maximum_lines < 1:
            raise ReportError('office_header_too_long', '表格列名过长，无法在幻灯片保留可读字号，请缩短列名或使用Word/数据包', 422)
        selected, used = [], 0
        for row in rows:
            cells = [wrapped_lines('—' if index >= len(row) or row[index] is None else row[index], capacity) for index in indices]
            length = max([len(cell) for cell in cells] or [1])
            for offset in range(0, length, maximum_lines):
                fragment = ['\n'.join(cell[offset:offset + maximum_lines]) for cell in cells]
                line_count = min(length - offset, maximum_lines)
                points = line_count * 18 + 10
                if selected and (used + points > budget or len(selected) >= 12):
                    pages.append((header, selected, header_lines))
                    selected, used = [], 0
                selected.append((fragment, line_count))
                used += points
        pages.append((header, selected, header_lines))
    return pages
