"""按章节和画布邻接关系生成 PowerPoint。有限候选布局加动态规划选择全局断点。"""
from dataclasses import dataclass

from .content import Block
from .office_layout import BODY_H, BODY_W, LABEL, Part, split_block, type_size, wrap

GAP, TOP, LEFT = 14, 89, 34


@dataclass
class Slot:
    """坐标统一用磅，划分互不覆盖的可用区域。"""
    part: Part
    x: float
    y: float
    w: float
    h: float


@dataclass
class Page:
    """每张幻灯片含真实内容、版式及分组代价，便于单元测试解释分页。"""
    chapter: str
    slots: list[Slot]
    template: str
    cost: float


def _size(part, w):
    """先保证最小阅读面积，再依据图像宽高比争取额外空间。"""
    b = part.block
    if part.grid:
        if w < BODY_W - .1:
            return None
        h = part.grid.height + LABEL + (len(wrap(b.text, w, 12))*16+6 if b.text else 0)
        h += 19 if b.note else 0
        return h, h
    if b.visual:
        if w < 252 or (b.kind == 'workflow-canvas' and b.ratio > 1 and w < 445):
            return None
        if b.kind == 'workflow-canvas':
            return 294, BODY_H
        if b.kind == 'scene3d':
            return 218, min(BODY_H, max(230, w / b.ratio + LABEL))
        if b.kind in ('curve-overlay', 'metric-curve'):
            if w < 348:
                return None
            return 204, min(332, w*.57 + LABEL)
        if b.ratio > 2.6:
            return min(134, w / b.ratio + LABEL), min(BODY_H, w / b.ratio + LABEL)
        return 160, min(BODY_H, max(160, w / b.ratio + LABEL))
    size, line = type_size(b)
    h = LABEL + line * len(wrap(b.text, w-14, size)) + 4
    return h, h + (16 if b.kind == 'reference' else 8)


def _stack(rows):
    """每排保留同一高度；剩余高度按图文需求分摊。"""
    budget = BODY_H - GAP*(len(rows)-1)
    minimum = sum(item[0] for item in rows)
    if minimum > budget + .1:
        return None
    extra = sum(max(0, ideal-low) for low, ideal in rows)
    ratio = min(1., (budget-minimum)/extra) if extra else 0.
    return [low + max(0, ideal-low)*ratio for low, ideal in rows]


def _across(parts, rows):
    """单栏、成对、主图加两幅副图与四宫格，原同排宽度作为比例偏好。"""
    groups, bounds, start = [], [], 0
    for count in rows:
        row = parts[start:start+count]
        weights = [max(4, p.block.w) for p in row]
        if len({p.block.y for p in row}) > 1:
            weights = [1] * count
        widths = [(BODY_W-GAP*(count-1))*weight/sum(weights) for weight in weights]
        sizes = [_size(p, w) for p, w in zip(row, widths)]
        if None in sizes:
            return None
        bounds.append((max(s[0] for s in sizes), max(s[1] for s in sizes)))
        groups.append((row, widths))
        start += count
    heights = _stack(bounds)
    if heights is None:
        return None
    slots, top = [], TOP
    for (row, widths), h in zip(groups, heights):
        x = LEFT
        for part, w in zip(row, widths):
            slots.append(Slot(part, x, top, w, h))
            x += w + GAP
        top += h + GAP
    return slots


def _aside(parts):
    """图示与说明在同一页，纵向图示为右侧可编辑正文保留更大宽度。"""
    first = parts[0].block
    if not first.visual or any(p.block.visual or p.grid for p in parts[1:]):
        return None
    left = (BODY_W - GAP) * (.39 if first.ratio < .95 else .62)
    w = BODY_W - GAP - left
    sizes = [_size(p, w) for p in parts[1:]]
    if None in sizes:
        return None
    heights = _stack(sizes)
    if heights is None:
        return None
    amount = sum(heights) + (len(heights)-1)*GAP
    slots = [Slot(parts[0], LEFT, TOP, left, BODY_H)]
    y = TOP + (BODY_H-amount)/2
    if first.kind == 'workflow-canvas' and first.ratio < 1 and all(p.block.kind == 'reference' for p in parts[1:]):
        y = TOP + BODY_H - amount
    for p, h in zip(parts[1:], heights):
        slots.append(Slot(p, LEFT+left+GAP, y, w, h))
        y += h+GAP
    return slots


def _penalty(slots, template):
    """优先保护同排、同主题与结论。过小的图和未使用的版面会提高代价。"""
    used, loss = 0., 0.
    if template == 'aside':
        loss -= .42
    if len(slots) > 1 and slots[0].part.block.kind == 'workflow-canvas':
        if template == 'aside' and all(s.part.block.kind == 'reference' for s in slots[1:]):
            loss -= .65
        elif any(s.part.block.kind == 'reference' for s in slots[1:]):
            loss += .9
    for s in slots:
        b = s.part.block
        if b.visual:
            plot_h = max(1, s.h-LABEL)
            native = b.kind == 'metric-curve' and b.series
            usable_w = s.w if native else min(s.w, plot_h*b.ratio)
            usable_h = plot_h if native else min(plot_h, s.w/b.ratio)
            used += usable_w*usable_h + s.w*LABEL
            if usable_w < 260 and b.kind != 'workflow-canvas':
                loss += .7
            if b.kind == 'workflow-canvas' and template == 'aside':
                loss -= .5
        else:
            used += s.w*s.h
    for left, right in zip(slots, slots[1:]):
        a, b = left.part.block, right.part.block
        if a.y == b.y and a.x + a.w <= b.x:
            loss += -.65 if left.y == right.y else .45
        if a.y == b.y and left.y == right.y and a.visual and b.visual:
            loss -= .18
        if a.visual and b.kind == 'conclusion':
            loss -= .38
        if a.kind == 'job-info' and b.kind == 'key-metrics':
            loss -= .45
        if a.kind == 'missing' and b.visual:
            loss += .8
        if a.visual != b.visual and (left.part.grid or right.part.grid):
            loss += 1.25
    if len(slots) == 3 and len({s.y for s in slots}) == 1 and len({s.part.block.y for s in slots}) > 1:
        loss += .95
    if len(slots) == 1 and slots[0].part.block.kind in ('missing', 'reference', 'conclusion'):
        loss += 1.3
    return 1.6 + loss + .95 * max(0, 1 - used/(BODY_W*BODY_H))**2


def _choose(parts, chapter):
    """丢弃违反容量的布局，剩余候选用同一目标函数比较。"""
    if len(parts)>1 and any(p.fixed for p in parts):
        return None
    patterns = {1: [(1,)], 2: [(2,), (1, 1)], 3: [(2, 1), (1, 2), (1, 1, 1), (3,)],
                4: [(2, 2), (3, 1), (1, 3), (1, 1, 2), (2, 1, 1), (1, 1, 1, 1)]}
    candidates = [('+'.join(map(str, pattern)), _across(parts, pattern)) for pattern in patterns[len(parts)]]
    if len(parts)>1:
        candidates.append(('aside', _aside(parts)))
    pages = [Page(chapter, slots, name, _penalty(slots, name)) for name, slots in candidates if slots]
    return min(pages, key=lambda p: p.cost, default=None)


def plan_section(parts, chapter):
    """D[i] 为前 i 片最低总代价，窗口为四片；回溯得到顺序不变的全局断点。"""
    n = len(parts)
    costs, trace = [0.] + [float('inf')]*n, [None]*(n+1)
    for end in range(1, n+1):
        for start in range(max(0, end-4), end):
            page = _choose(parts[start:end], chapter)
            if not page:
                continue
            cost = costs[start] + page.cost
            if start:
                a, b = parts[start-1].block, parts[start].block
                if a.y == b.y and a.x + a.w <= b.x:
                    cost += 2.2
                if b.kind in ('conclusion', 'reference'):
                    cost += 1.1
            if cost < costs[end]:
                costs[end], trace[end] = cost, (start, page)
    pages = []
    while n:
        if not trace[n]:
            from ...infrastructure.errors import ReportError
            raise ReportError('office_layout_failed', '内容无法在可读字号下安全排入幻灯片', 422)
        n, page = trace[n]
        pages.append(page)
    return pages[::-1]


def plan(blocks):
    """标题引入章节；显式分页符与章节是硬边界。空章节不插入无内容的幻灯片。"""
    pages, parts, title, pending = [], [], '', []
    for b in blocks:
        if b.heading or b.kind == 'page-break':
            if parts:
                pages.extend(plan_section(parts, title))
                parts, pending = [], []
            if b.heading:
                pending.append(b.title)
                title = ' · '.join(filter(None, pending))
        else:
            parts.extend(split_block(b))
    if parts:
        pages.extend(plan_section(parts, title))
    elif pending:
        pages.extend(plan_section([Part(Block('title', 'text', '', text=title))], ''))
    return pages
