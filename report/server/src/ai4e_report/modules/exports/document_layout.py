"""纸张输出使用相同阅读顺序和技术附录，兼顾摘要浏览与原始数据复核。"""
from dataclasses import replace

from .content import Block, Table, grouped, width


def appendix_candidate(block):
    """长配置和明细在混合报告中移入附录，普通数据表保持作者指定的位置。"""
    return (block.kind in ('parameters', 'key-metrics') and block.table and len(block.table.rows) > 36
            or block.code and (len(block.text.splitlines()) > 32 or len(block.text) > 2300))


def document_rows(blocks):
    """在原位置放置可跳转的索引，短指标预览显式标明部分行；附录保留全量。"""
    main, appendices = [], []
    has_figure = any(b.visual for b in blocks)
    for b in blocks:
        if not has_figure or not appendix_candidate(b):
            main.append(b)
            continue
        number = len(appendices) + 1
        target = f'appendix_{number}'
        title = b.title or ('明细表' if b.table else '代码')
        label = f'附录 {number:02}　{title}'
        count = len(b.table.rows) if b.table else len(b.text.splitlines())
        appendices.append(replace(b, id=target, title=label))
        if b.kind == 'key-metrics':
            main.append(replace(b, table=Table(b.table.header, b.table.rows[:6]),
                                note=f'显示前 6 行，共 {count} 行。' + b.note, details=target))
        else:
            main.append(Block(b.id, 'reference', title, b.x, b.y, b.w, text=f'{count} 行', details=target))
    for row in grouped(main):
        yield row
    for appendix in appendices:
        yield [Block('break_' + appendix.id, 'page-break', '')]
        yield [appendix]


def fractions(group):
    """同排图按原始栏宽归一化，窄列设置最低可读宽度。"""
    weights = [max(4, b.w) for b in group]
    return [w / sum(weights) for w in weights]


def workflow_names(block):
    """在概览旁补充可读节点索引。超长列表只做概览，不称为完整节点表。"""
    if block.kind != 'workflow-canvas' or block.ratio > 1.25 or not block.details:
        return []
    labels = block.details.splitlines()
    if any(width(s) > 58 for s in labels[:10]):
        return []
    return labels if len(labels) <= 10 else [*labels[:9], f'另有 {len(labels) - 9} 项']


def appendix_link(block):
    """使用生成的内部锚点，禁止将报告正文解释为外部 URL。"""
    if block.kind in ('key-metrics', 'reference') and block.details.startswith('appendix_'):
        return block.details, '查看附录 ' + block.details.split('_')[-1].zfill(2)
    return None


def sources(row):
    """同排同源只显示一次。多来源顺序与图、表顺序一致。"""
    return '　/　'.join(dict.fromkeys(b.source for b in row if b.source))


def two_column_code(b):
    """短代码行占绝大多数才使用双栏；长 JSON、长路径等保留通栏。"""
    if not b.code:
        return False
    lines = b.text.splitlines()
    return len(lines) > 90 and sum(width(line) <= 42 for line in lines) >= .9 * len(lines)
