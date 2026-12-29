"""在 Chromium 生成的矢量图上建立 PDF 原生视区定位，不执行 PDF 脚本。"""
from html import escape
import re


def _target(flow, index):
    """长内部名字为目标数组预留空间，无需重写 PDF 交叉引用表。"""
    return f'{flow.key}_focus_{index:03}_' + '0'*56


def diagram(flow, note, side):
    """把定位点放到真实矢量图上，普通锚点在不支持放大时仍指向画布。"""
    view = flow.view
    width = (126 if side else 150) * view.width/view.height
    css = f'width:min({46 if side else 100}%, {width:.4f}mm)'
    anchors, items = [], []
    for index, node in enumerate(flow.nodes[:10], 1):
        x, y, _, _ = node.box
        key = _target(flow, index)
        anchors.append(f'<span id="{key}" style="left:{x*100:.4f}%;top:{y*100:.4f}%"></span>')
        params = f'<a class="param" href="#{node.bookmark}">参数</a>' if node.bookmark else ''
        items.append(f'<li><a href="#{key}">{escape(node.name)}</a>{params}</li>')
    if len(flow.nodes) > len(items):
        items.append(f'<li>另有 {len(flow.nodes)-len(items)} 项</li>')
    home = _target(flow, 0)
    chart = (f'<a class="workflow-map" id="{home}" href="#{home}" style="{css}">'
             + view.svg + ''.join(anchors) + '</a>')
    info = (f'<aside><b>{escape(note)}</b><ol>{"".join(items)}</ol>'
            '<p class="source">点击名称放大节点，点击画布返回全页。</p></aside>')
    return f'<div class="graph{" stacked" if not side else ""}">{chart}{info}</div>'


# 仅识别自有 Chromium 输出的命名链接。只处理完整注释字典中本次生成的名称；
# 若浏览器更改了字典格式，保留普通页内链接，绝不猜测 PDF 对象或修改压缩流。
_LINK = re.compile(rb'(?m)^\d+ 0 obj\s*<</Type /Annot\s*/Subtype /Link\s*'
                   rb'[^<>]{0,256}?/Rect \[([\d. -]+)\]\s*(/Dest /(wf[0-9a-f]{16}_focus_\d{3}_0{56}))'
                   rb'[^<>]{0,128}>>\s*endobj')
_PAGE = re.compile(rb'/(wf[0-9a-f]{16}_focus_000_0{56})\s*\[(\d+ 0 R) /XYZ ')


def focus_links(pdf, blocks):
    """采用打印后实际页面和注释框坐标；仅等长替换 /Dest，不改变偏移、书签和页数。"""
    flows = [b.workflow for b in blocks if b.workflow]
    if not flows:
        return pdf
    pages = dict(_PAGE.findall(pdf))
    annotations = {m[3]: m for m in _LINK.finditer(pdf)}
    result = bytearray(pdf)
    for flow in flows:
        key = _target(flow, 0).encode()
        if key not in pages or key not in annotations:
            continue
        coords = annotations[key][1].split()
        if len(coords) != 4:
            continue
        left, bottom, right, top = map(float, coords)
        w, h = right-left, top-bottom
        if min(w, h) <= 0 or abs(w/h - flow.view.width/flow.view.height) > .03 * w/h:
            continue
        for i, node in enumerate([None, *flow.nodes[:10]]):
            match = annotations.get(_target(flow, i).encode())
            if not match:
                continue
            dest = b'/Fit'
            if node:
                x, y, width, height = node.box
                rect = left+w*x-3, top-h*(y+height)-3, left+w*(x+width)+3, top-h*y+3
                dest = b'/FitR ' + b' '.join(b'%.3f' % v for v in rect)
            replacement = b'/Dest ['+pages[key]+b' '+dest+b']'
            if len(replacement) <= len(match[2]):
                start, end = match.span(2)
                result[start:end] = replacement.ljust(end-start)
    return bytes(result)
