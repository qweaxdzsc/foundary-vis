"""导出共用的内容结构。只解析固定报告，布局决策不查询上游，也不覆盖原稿。"""
from dataclasses import dataclass, field, replace
from itertools import groupby
from typing import TYPE_CHECKING
import json
import re
import unicodedata


if TYPE_CHECKING:
    from .workflow import Workflow


def ordered(package):
    """从左到右、从上到下稳定排序，保留显式空页分隔和同排关系。"""
    def position(item):
        """读取十二列画布坐标。"""
        layout = item.get('layout', {})
        return layout.get('y', 0), layout.get('x', 0)
    return sorted(package.get('document', {}).get('elements', []), key=position)


def text_nodes(node):
    """只处理富文本的内容树。忽略样式属性及外部链接。"""
    if not isinstance(node, dict):
        return ''
    kind = node.get('type')
    if kind == 'text':
        return str(node.get('text') or '')
    if kind == 'hardBreak':
        return '\n'
    parts = [text_nodes(child) for child in node.get('content') or []]
    if kind in ('orderedList', 'bulletList'):
        return ''.join((f'{i}. ' if kind == 'orderedList' else '• ') + part.rstrip('\n') + '\n'
                       for i, part in enumerate(parts, 1))
    return ''.join(parts) + ('\n' if kind in ('paragraph', 'heading', 'codeBlock') else '')


def plain(value):
    """保持数值精度，让空值与零值可区分，清除 Office XML 不接受的控制符。"""
    if value is None:
        return '—'
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False, separators=(',', ':'))
    return re.sub('[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]', '', str(value))


def width(value):
    """以半角为一单位估量文本宽度，用于划分表列和小图。"""
    return sum(2 if unicodedata.east_asian_width(char) in ('W', 'F') else 1 for char in plain(value))


def yaml_text(data):
    """只把带核验状态的编译原文作为独立文件或可编辑代码导出。"""
    compilation = data.get('compilation') or {}
    content = compilation.get('awf_yaml')
    if compilation.get('yaml_state') != 'verified' or not isinstance(content, str):
        return ''
    return content if content.strip() and not re.fullmatch(r'null\s*\.\.\.', content.strip()) else ''


def title_of(element):
    """标题块以阅读器中的正文为准，普通元素遵守隐藏标题设置。"""
    settings = element.get('settings') or {}
    if element['type'] in ('heading', 'cover'):
        return plain(text_nodes(settings.get('content')).strip() or settings.get('title') or '')
    return plain(settings.get('title') or '') if settings.get('showTitle') is not False else ''


def identities(element):
    """多作业的顺序与阅读器一致，允许不同作业复用同一快照。"""
    ids = element.get('snapshots') or {}
    jobs = element.get('jobs') or []
    return [ids[key] for key in jobs if key in ids] + [ids[key] for key in ids if key not in jobs]


@dataclass
class Table:
    """原始值留给 CSV，Office 和 PDF 仅在最终写出时转换文字。"""
    header: list
    rows: list
    bookmarks: dict = field(default_factory=dict)

    def groups(self, limit=6):
        """宽表按列分组并重复首列，最后一组不单留一列。"""
        count = len(self.header)
        if count <= limit:
            yield self
            return
        n = (count - 2) // (limit - 1) + 1
        span = (count - 2) // n + 1
        for start in range(1, count, span):
            cols = [0, *range(start, min(start + span, count))]
            yield Table([self.header[c] for c in cols], [
                [row[c] if c < len(row) else None for c in cols] for row in self.rows])

    def ratios(self):
        """列宽取样本的九十分位，避免单个路径挤压整列数字。"""
        weights = []
        for i, heading in enumerate(self.header):
            sizes = sorted(width(row[i]) for row in self.rows[:500] if len(row) > i)
            typical = sizes[int(len(sizes) * .9)] if sizes else 0
            weights.append(max(11, min(40, max(width(heading) + 2, typical + 2, min(15, max(sizes, default=0) + 1)))))
        return [w / sum(weights) for w in weights]


def raw_table(data):
    """普通结果表、关键指标均取真实的数值与单位。"""
    if data.get('kind') == 'table' and data.get('columns'):
        return Table(data['columns'], data.get('rows') or [])
    if data.get('kind') == 'key-metrics':
        return Table(['指标', '数值', '单位', '来源步骤'], [
            [row.get(key) for key in ('key', 'value', 'unit', 'call_path')] for row in data.get('metrics') or []])
    return None


@dataclass
class Block:
    """一个画布元素的文档与幻灯片表示。保留原始身份供离线追溯与测试。"""
    id: str
    kind: str
    title: str
    x: int = 0
    y: int = 0
    w: int = 12
    text: str = ''
    source: str = ''
    note: str = ''
    table: Table | None = None
    image: bytes = b''
    movie: bytes = b''
    svg: str = ''
    ratio: float = 1.0
    details: str = ''
    settings: dict = field(default_factory=dict)
    series: list = field(default_factory=list)
    workflow: "Workflow | None" = None

    @property
    def heading(self):
        """标题与下一块绑定，不单独占用一页。"""
        return self.kind in ('heading', 'cover')

    @property
    def code(self):
        """代码以固定行距显示，保留所有空格。"""
        return self.kind in ('yaml', 'json-result', 'text-result')

    @property
    def visual(self):
        """可在不截断正文的前提下等比缩放。"""
        return bool(self.image or self.svg)


def block_for(element, package):
    """冻结结构优先，Studio、运行事实及可视资产再由实际阅读器补全。"""
    ids = identities(element)
    data = package['snapshots'][ids[0]]['data'] if ids else {}
    kind, settings = element['type'], element.get('settings') or {}
    layout = element.get('layout') or {}
    b = Block(element['id'], kind, title_of(element), layout.get('x', 0), layout.get('y', 0),
              layout.get('w', 12), settings=settings)
    if b.heading or kind in ('page-break', 'echarts'):
        return b
    if kind == 'toc':
        b.text = '\n'.join(title_of(item) for item in ordered(package) if item['type'] == 'heading') or '暂无章节'
    elif kind in ('text', 'conclusion') or package.get('element_types', {}).get(kind, {}).get('exportKind') == 'text':
        b.text = plain(text_nodes(settings.get('content')).rstrip('\n'))
        if b.title == b.text:
            b.title = ''
        for ref in settings.get('citations') or []:
            if isinstance(ref, dict):
                b.note += ('\n' if b.note else '') + ' · '.join(plain(ref[key]) for key in
                    ('value', 'unit', 'snapshot_id', 'pointer') if ref.get(key) is not None)
    elif kind == 'yaml':
        b.text = plain(yaml_text(data))
        if b.text:
            b.note = '编译原文摘要已核验 · 脱敏展示'
    elif data.get('kind') in ('json-result', 'text-result'):
        b.kind = data['kind']
        b.text = plain(json.dumps(data.get('value'), indent=2, ensure_ascii=False)
                       if b.kind == 'json-result' else data.get('text'))
    elif len(ids) == 1 and kind not in ('metric-comparison', 'parameter-diff'):
        b.table = raw_table(data)
        if b.table:
            b.note = plain(data.get('note') or '')
            if any(state.get('state') == 'unavailable' for state in (data.get('source_states') or {}).values()):
                b.note += '部分指标来源不可用，仅列出已取得的数值。'
    if kind == 'metric-curve':
        b.series = data.get('series') or []
    return b


def grouped(blocks):
    """文档保留同排图文，长表和长代码依次通栏，显式分页优先。"""
    for _, line in groupby(blocks, key=lambda b: b.y):
        group = []
        for b in line:
            small = b.visual or (b.kind in ('conclusion', 'text') and width(b.text) <= 350)
            if not small or (group and (len(group) == 3 or b.x < group[-1].x + group[-1].w)):
                if group:
                    yield group
                    group = []
            if small:
                group.append(b)
            else:
                yield [b]
        if group:
            yield group


def combine_missing(blocks):
    """合并连续空记录，不把上游缺失变成空白页，不臆造数据。"""
    for missing, items in groupby(blocks, key=lambda b: b.kind == 'missing'):
        if not missing:
            yield from items
            continue
        rows = list(items)
        refs = list(dict.fromkeys(b.source for b in rows if b.source))
        jobs = [ref.split(' · ') for ref in refs]
        if jobs and all(len(parts) >= 3 and parts[0] == jobs[0][0] and parts[-2:] == jobs[0][-2:] for parts in jobs):
            refs = [' · '.join([jobs[0][0], *jobs[0][-2:]])]
        yield replace(rows[0], title='数据可用性', text='\n'.join(
            ' · '.join(filter(None, [b.title, b.text])) for b in rows), w=12,
            source=' / '.join(refs))
