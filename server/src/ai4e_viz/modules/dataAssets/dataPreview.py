"""服务器数据文件的表格/文本预览：CSV、TXT、JSON、NPY、NPZ、PT 按页读取，不把整份数据送进浏览器。"""

import csv
import io
import math
from pathlib import Path

from .formats import PREVIEW_DATA_SUFFIXES as DATA_SUFFIXES  # 后缀由 resources/formats.json 决定（仅限可文本/表格预览的数据类）
TEXT_LIMIT = 256 * 1024
MAX_ROWS = 10_000


def _cell(value):
    """把数组元素转成 JSON 可表达的值；NaN/Inf 保留为文字，不伪装成数字。"""
    if isinstance(value, (bool, int, str)) or value is None:
        return value
    if isinstance(value, complex):
        return str(value)
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if math.isfinite(number):
        return int(number) if float(number).is_integer() and 'int' in type(value).__name__ else number
    return str(number)


def _number(text):
    """表格文本单元格：能解析成有限数就给数字，否则保留原文。"""
    try:
        value = float(text)
    except ValueError:
        return text
    return value if math.isfinite(value) else text


def _array_table(name, array, offset, limit):
    """任意维数组按首轴展开成二维：0维一格，1维一列，高维把其余轴拍平成列。"""
    import numpy as np

    shape = list(array.shape)
    if array.ndim == 0:
        table = np.asarray(array).reshape(1, 1)
    elif array.ndim == 1:
        table = array.reshape(-1, 1)
    else:
        table = array.reshape(shape[0], -1)
    rows = np.asarray(table[offset:offset + limit])
    note = f'{len(shape)} 维数组按首轴展开，其余 {"×".join(map(str, shape[1:]))} 拍平成列' if array.ndim > 2 else ''
    columns = [name] if table.shape[1] == 1 else [str(i) for i in range(table.shape[1])]
    preview = np.array2string(np.asarray(table[:min(len(table), 200)]), threshold=4000, edgeitems=20, max_line_width=160)
    return {
        'kind': 'table', 'columns': columns, 'rows': [[_cell(v) for v in row] for row in rows.tolist()],
        'total_rows': int(table.shape[0]), 'shape': shape, 'dtype': str(array.dtype), 'note': note,
        'text': f'# {name}  shape={tuple(shape)}  dtype={array.dtype}\n{preview}',
    }


def _read_arrays(path):
    """按后缀读取数组集合；PT 只接受张量，NPZ 不允许 pickle。"""
    import numpy as np

    suffix = path.suffix.lower()
    if suffix == '.npy':
        return {path.stem: np.load(path, mmap_mode='r', allow_pickle=False)}
    if suffix == '.npz':
        with np.load(path, allow_pickle=False) as archive:
            return {key: archive[key] for key in archive.files}
    from ai4e_viz.readers.tensor import read_tensors

    return read_tensors(path)


def _delimited(path, offset, limit, delimiter=None):
    """CSV/TSV：嗅探分隔符，首行含非数字时当表头，其余逐行转数字。"""
    with path.open(newline='', encoding='utf-8', errors='replace') as handle:
        head = handle.read(64 * 1024)
        handle.seek(0)
        if delimiter is None:
            try:
                delimiter = csv.Sniffer().sniff(head, delimiters=',\t;| ').delimiter
            except csv.Error:
                delimiter = ','
        reader = csv.reader(handle, delimiter=delimiter, skipinitialspace=delimiter == ' ')
        first = next(reader, [])
        header = any(isinstance(_number(cell), str) and cell.strip() for cell in first)
        columns = [c.strip() or f'列{i + 1}' for i, c in enumerate(first)] if header else [str(i) for i in range(len(first))]
        # 数据行从 0 计数；无表头时首行就是第 0 行。
        lines = reader if header else ([first], reader)
        rows, total = [], 0
        for line in (lines if header else (row for group in lines for row in group)):
            if not line:
                continue
            if offset <= total < offset + limit:
                rows.append([_number(c) for c in line])
            total += 1
    width = max([len(columns), *(len(r) for r in rows)]) if rows or columns else 0
    columns += [str(i) for i in range(len(columns), width)]
    return {'kind': 'table', 'columns': columns, 'rows': rows, 'total_rows': total, 'delimiter': delimiter}


def _text_head(path):
    """文本前 256 KiB，超出部分明确标记截断。"""
    with path.open('rb') as handle:
        raw = handle.read(TEXT_LIMIT + 1)
    return raw[:TEXT_LIMIT].decode('utf-8', errors='replace'), len(raw) > TEXT_LIMIT


def _numeric_text_table(text):
    """TXT/DAT 若是规整的数字列（空白或逗号分隔，# 为注释），同时给出表格。"""
    lines = [line.strip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith(('#', '%', '//'))]
    if not lines:
        return None
    split = (lambda s: [p for p in s.replace(',', ' ').split() if p])
    first = split(lines[0])
    header = [str(i) for i in range(len(first))]
    body = lines
    if any(isinstance(_number(p), str) for p in first):
        header, body = first, lines[1:]
    rows = [[_number(p) for p in split(line)] for line in body]
    if not rows or any(len(r) != len(header) or any(isinstance(v, str) for v in r) for r in rows):
        return None
    return header, rows


def preview_data_file(path: Path, member='', offset=0, limit=200):
    """返回一页表格和文本；数组集合（NPZ/PT 字典）列出成员，默认取第一个。"""
    if offset < 0 or not 1 <= limit <= MAX_ROWS:
        raise ValueError('表格分页参数无效')
    suffix = path.suffix.lower()
    base = {'name': path.name, 'format': suffix[1:], 'offset': offset}
    if suffix in ('.npy', '.npz', '.pt', '.pth'):
        arrays = _read_arrays(path)
        if not arrays:
            raise ValueError('文件里没有数组')
        members = [{'name': k, 'shape': list(v.shape), 'dtype': str(v.dtype)} for k, v in arrays.items()]
        key = member or next(iter(arrays))
        if key not in arrays:
            raise ValueError('数组成员不存在')
        return {**base, **_array_table(key, arrays[key], offset, limit), 'members': members, 'member': key}
    if suffix in ('.csv', '.tsv'):
        text, truncated = _text_head(path)
        table = _delimited(path, offset, limit, '\t' if suffix == '.tsv' else None)
        return {**base, **table, 'text': text, 'truncated': truncated}
    if suffix in ('.txt', '.dat'):
        text, truncated = _text_head(path)
        parsed = _numeric_text_table(text)
        if parsed and not truncated:
            header, rows = parsed
            return {**base, 'kind': 'table', 'columns': header, 'rows': rows[offset:offset + limit], 'total_rows': len(rows), 'text': text, 'truncated': False}
        return {**base, 'kind': 'text', 'text': text, 'truncated': truncated, 'columns': [], 'rows': [], 'total_rows': 0}
    if suffix == '.json':
        # 配置类 JSON 按文本查看；不在服务端解析，避免把大文件整体载入内存。
        text, truncated = _text_head(path)
        return {**base, 'kind': 'text', 'text': text, 'truncated': truncated, 'columns': [], 'rows': [], 'total_rows': 0}
    raise ValueError('不支持的数据文件格式')
