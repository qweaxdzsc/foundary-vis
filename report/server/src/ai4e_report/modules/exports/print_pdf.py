"""用 Chromium 的分页引擎排版 A4，矢量曲线、文字和表格不栅格化。"""
import base64
from html import escape
import re

from .content import plain
from .workflow_pdf import diagram, focus_links
from .document_layout import appendix_link, document_rows, fractions, sources, two_column_code, workflow_names


_STYLE = """
@page{size:A4;margin:17mm 16mm 18mm}
*{box-sizing:border-box;-webkit-print-color-adjust:exact;print-color-adjust:exact}
body{margin:0;color:#1c3246;font:10pt/1.48 "Arial","Noto Sans CJK SC","PingFang SC",sans-serif;
overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
h1,h2,h3{break-after:avoid;margin:0;line-height:1.26;text-wrap:balance}
h1{font-size:21pt;color:#102f43;letter-spacing:-.35pt;padding:0 0 3.2mm;border-bottom:1.3pt solid #166e81}
h2{font-size:16pt;color:#115568;padding:5mm 0 1mm}
h3{font-size:11.6pt;line-height:1.35;margin:0 0 2.25mm}
p{margin:0 0 1.6mm;orphans:3;widows:3;white-space:pre-wrap}
.row{padding-top:3.2mm;display:block}
.row.head{padding-top:0;break-after:avoid}
.row.bound,.row.columns,.reference,.graph,.figure{break-inside:avoid}
.row.forced{break-before:page;padding-top:0}
.row.columns>div{display:flex;gap:4mm}
.column{min-width:0}
img,svg{display:block;width:100%;max-height:163mm;object-fit:contain;object-position:center top}
img{border-radius:1mm}
.figure{margin:0}.figure svg{max-height:75mm}
.graph{display:flex;gap:7mm;align-items:flex-start}
.graph img{max-height:126mm;width:46%;object-fit:contain;background:#f5f7fa}
.graph aside{flex:1;min-width:0;padding:2mm 0}
.graph ol{margin:2mm 0 0;padding:0;list-style:none;counter-reset:node}
.graph li{display:flex;gap:3.5mm;padding:2.5mm 0;border-top:.5pt solid #dbe4ea;
font-size:9.6pt;counter-increment:node}
.graph li:before{content:counter(node,decimal-leading-zero);font:9.5pt/1.55 Arial;color:#14768a}
.graph b{font-size:11pt}
.workflow-map{display:block;position:relative;flex:none}
.workflow-map svg{height:auto;max-height:none;width:100%}
.workflow-map span{position:absolute;width:1px;height:1px}
.graph .param{margin-left:auto;white-space:nowrap;font-weight:400}
.graph.stacked{display:block}
.graph.stacked .workflow-map{margin:auto}
.graph.stacked ol{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0 5mm}
.graph.stacked li{padding:1mm 0;font-size:8.5pt}
.source,.note,.legend,.group{font-size:8.3pt;line-height:1.4;color:#526778}
.source{font-size:7.8pt;margin-top:1.2mm;break-before:avoid;color:#617487}
.note{white-space:pre-wrap;break-before:avoid;margin:1.3mm 0 0}
.legend{display:flex;flex-wrap:wrap;gap:1.5mm 5mm;margin-bottom:1mm}
.legend i{display:inline-block;width:3.2mm;height:1mm;vertical-align:middle;margin-right:1mm}
.group{margin-top:2mm;break-after:avoid}
table{border-spacing:0;table-layout:fixed;width:100%;font-size:8.7pt;line-height:1.34;overflow-wrap:anywhere}
th,td{text-align:left;padding:1mm 1.8mm;vertical-align:top;border-bottom:.45pt solid #dce5ec;white-space:pre-wrap}
thead{display:table-header-group;break-after:avoid}
tr{break-inside:avoid}
th{background:#1b526a;color:white;font-weight:600}
tbody tr:nth-child(even){background:#f1f6f9}
pre{margin:2mm 0 0;white-space:pre-wrap;word-break:break-all;orphans:3;widows:3;
font:8.4pt/1.37 "DejaVu Sans Mono",Consolas,monospace;background:#f3f6f8;padding:3mm 4mm;box-decoration-break:clone}
.code-columns{column-count:2;column-gap:7mm;column-rule:1pt solid #d2e0e9;column-fill:balance}
.code-columns span{display:block;min-height:1.37em;break-inside:avoid}
.reference{display:flex;align-items:baseline;gap:4mm;border-bottom:.5pt solid #dce5ec;padding-bottom:2mm}
.reference span{color:#647787;font-size:9.2pt}
a{color:#096d88;text-decoration:none;font-weight:600}.reference a{margin-left:auto}
.missing,.conclusion{border-left:2pt solid #1a7888;background:#eef6f7;padding:3mm 4mm}
.missing{font-size:9pt;color:#475d70;background:#f4f6f8;border-color:#889baa}
.missing h3,.conclusion h3{font-size:10pt;margin-bottom:1mm}
.missing p,.conclusion p{margin:0}.steps p{font-size:9pt}
"""


def _image(b):
    """位图按原比例完整放置，双曲线、工作流分别有适合纸张的布局。"""
    if b.workflow:
        return diagram(b.workflow, b.note, bool(workflow_names(b)))
    if b.svg:
        colors = [c for c in re.findall(r'stroke="(#[0-9a-fA-F]{6})"', b.svg) if c.lower() not in ('#8a9caf', '#dce5ec')]
        labels = b.details.split('  /  ') if b.details else []
        step = 2 if b.settings.get('smooth') else 1
        entries = ''.join(f'<span><i style="background:{colors[i*step] if i*step < len(colors) else "#2a78d6"}"></i>{escape(t)}</span>'
                          for i, t in enumerate(labels))
        return f'<div class="figure"><div class="legend">{entries}</div>{b.svg}</div>'
    mime = 'jpeg' if b.image.startswith(b'\xff\xd8') else 'png'
    img = f'<img alt="{escape(b.title)}" src="data:image/{mime};base64,{base64.b64encode(b.image).decode()}">'
    labels = workflow_names(b)
    if labels:
        items = ''.join(f'<li>{escape(label)}</li>' for label in labels)
        return f'<div class="graph">{img}<aside><b>{escape(b.note)}</b><ol>{items}</ol></aside></div>'
    return f'<div class="figure">{img}</div>'


def _table(table):
    """原生表头每页重复。只有过高的单行允许交由浏览器分片。"""
    parts = []
    groups = list(table.groups())
    for i, group in enumerate(groups, 1):
        if len(groups) > 1:
            parts.append(f'<div class="group">列组 {i} / {len(groups)}　首列重复用于定位</div>')
        cols = ''.join(f'<col style="width:{ratio*100:.3f}%">' for ratio in group.ratios())
        head = ''.join(f'<th>{escape(plain(name))}</th>' for name in group.header)
        parts.append(f'<table><colgroup>{cols}</colgroup><thead><tr>{head}</tr></thead><tbody>')
        for index, row in enumerate(group.rows):
            cells = ''.join(f'<td>{escape(plain(row[i] if i < len(row) else None))}</td>' for i in range(len(group.header)))
            target = group.bookmarks.get(index)
            anchor = f' id="{target}"' if target else ''
            parts.append(f'<tr{anchor}>{cells}</tr>')
        parts.append('</tbody></table>')
    return ''.join(parts)


def _block(b):
    """所有用户文本转义，原始代码以可搜索的 pre 保留。"""
    dest = appendix_link(b)
    link = f'<a href="#{dest[0]}">{dest[1]} →</a>' if dest else ''
    if b.kind == 'reference':
        return f'<div class="reference"><b>{escape(b.title)}</b><span>{escape(b.text)}</span>{link}</div>'
    if b.heading:
        return f'<h2>{escape(b.title)}</h2>'
    content = f'<h3>{escape(b.title)}</h3>' if b.title else ''
    if b.text:
        if two_column_code(b):
            lines = ''.join(f'<span>{escape(line)}</span>' for line in b.text.splitlines())
            content += f'<pre class="code-columns">{lines}</pre>'
        else:
            content += f'<pre>{escape(b.text)}</pre>' if b.code else f'<p>{escape(b.text)}</p>'
    if b.table:
        content += _table(b.table)
    if b.visual:
        content += _image(b)
    if (b.note and not b.workflow and not workflow_names(b)) or link:
        content += f'<div class="note">{escape(b.note)} {link}</div>'
    return f'<div class="{escape(b.kind)}">{content}</div>'


def markup(package, blocks):
    """以可分页的正常文档流替代固定高度的编辑网格，保留可兼容的并排块。"""
    name = escape(plain(package['name']))
    parts = [f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>{name}</title>',
             """<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';img-src data:;base-uri 'none'">""",
             f'<style>{_STYLE}</style></head><body><h1>{name}</h1>']
    force, started = False, False
    for group in document_rows(blocks):
        first = group[0]
        if first.kind == 'page-break':
            force = started
            continue
        classes = ['row']
        if force:
            classes.append('forced')
        if first.heading:
            classes.append('head')
        if len(group) > 1:
            classes.append('columns')
        elif first.visual or first.kind in ('reference', 'job-info') or (
                first.kind in ('missing', 'conclusion') and len(first.text) < 650):
            classes.append('bound')
        cols = ''.join(f'<section class="column" style="flex:{ratio} 1 0">{_block(b)}</section>'
                       for b, ratio in zip(group, fractions(group)))
        source = f'<div class="source">{escape(sources(group))}</div>' if sources(group) else ''
        parts.append(f'<div id="{escape(first.id)}" class="{" ".join(classes)}"><div>{cols}</div>{source}</div>')
        force, started = False, True
    return ''.join(parts) + '</body></html>'


async def print_pdf(page, package, blocks):
    """使用浏览器实际分页与页码，内置书签支持按章节跳转。"""
    await page.emulate_media(media='print')
    await page.set_content(markup(package, blocks), wait_until='load')
    await page.evaluate('Promise.all([...document.images].map(i=>i.decode()))')
    await page.evaluate('document.fonts.ready')
    template = ('<div style="font:9px Arial,sans-serif;color:#527083;width:100%;margin:0 16mm;'
                'display:flex;justify-content:space-between;align-items:center;">')
    header = template + '<span>FOUNDRY　 /　 REPORT</span><span>REV. ' + escape(plain(package['revision'])) + '</span></div>'
    footer = template + '<span style="max-width:85%;overflow:hidden;white-space:nowrap;text-overflow:ellipsis">' + escape(
        plain(package['name'])) + '</span><span><span class="pageNumber"></span>　/　<span class="totalPages"></span></span></div>'
    pdf = await page.pdf(format='A4', print_background=True, prefer_css_page_size=True, tagged=True, outline=True,
                          display_header_footer=True, header_template=header, footer_template=footer)
    return focus_links(pdf, blocks)
