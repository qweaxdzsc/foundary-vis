"""报告 ZIP 的人工入口、机器清单和可复用数据。与阅读器共享冻结快照，无浏览器依赖。"""
import csv
import hashlib
from html import escape
import io
import json
import re
from urllib.parse import quote
import zipfile

from ...infrastructure.errors import ReportError
from .content import identities, ordered, plain, raw_table, title_of, yaml_text


def _json(value):
    """独立 JSON 不嵌入网页，保持数值类型。"""
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode()


def _cell(value):
    """防止外部字符串成为电子表格公式。真实数值含负数、科学计数法原样保留。"""
    if not isinstance(value, str):
        return value
    if value.lstrip(' \t\r\n\ufeff').startswith(('=', '+', '-', '@', '＝', '＋', '－', '＠')) or value.startswith(('\t', '\r', '\n')):
        return "'" + value
    return value


def _csv(header, rows):
    """导出全部采样，保留重复步、时间戳及空值，附 UTF-8 BOM。"""
    output = io.StringIO(newline='')
    writer = csv.writer(output)
    writer.writerow(map(_cell, header))
    writer.writerows(map(_cell, row) for row in rows)
    return output.getvalue().encode('utf-8-sig')


def _path(name):
    """拒绝路径穿越、Windows 盘符、控制字符及不确定的空路径。"""
    if any(part in ('', '.', '..') or re.search(r'[\\:\x00-\x1f]', part) for part in name.split('/')):
        raise ReportError('export_path_invalid', '资源文件名不能安全打包', 422)
    return name


def _link(name, caption, download=True):
    """资源文件仅下载，目录中只允许报告本身作为可执行的相对页面。"""
    url = quote(name, safe='/')
    return f'<a href="{url}"{" download" if download else ""}>{escape(str(caption))}</a>'


def _resources(identity, snapshot):
    """按快照生成普通表、指标、原始曲线、可核验的 YAML 和几何场景配置。"""
    data = snapshot['data']
    yield f'snapshots/{identity}.json', '快照 JSON', _json(snapshot)
    for index, series in enumerate(data.get('series') or []):
        points = series.get('points') or []
        yield f'data/{identity}-{index}.csv', f"{series['key']} · {len(points):,} 点 CSV", _csv(
            ['key', 'step', 'timestamp', 'value'],
            ([series['key'], point['step'], point.get('timestamp'), point.get('value')] for point in points))
    table = raw_table(data)
    if table:
        yield f'data/{identity}.csv', f'{len(table.rows):,} 行 CSV', _csv(table.header, table.rows)
    if data.get('kind') == 'yaml' and (source := yaml_text(data)):
        yield f'data/{identity}.yaml', '核验原文 YAML', source.encode()
    if data.get('kind') in ('parameters', 'workflow-canvas'):
        document = (data.get('compilation') or {}).get('document')
        if document and document.get('nodes'):
            yield f'data/{identity}-workflow.json', '工作流 JSON', _json(document)
    if data.get('scene'):
        yield f'data/{identity}-scene.json', '场景 JSON', _json(data['scene'])


def _index(package, links):
    """不执行脚本、不依赖网络的分章节索引；标出视图配置与实际几何的区分。"""
    title = escape(package.get('name') or '科学报告')
    rows, number = [], 0
    for element in ordered(package):
        label = escape(title_of(element) or element['type'])
        if element['type'] in ('heading', 'cover'):
            rows.append(f'<h2>{label}</h2>')
            continue
        if element['type'] == 'page-break':
            continue
        number += 1
        ids = list(dict.fromkeys(identities(element)))
        urls = ''.join(link for sid in ids for link in links.get(sid, []))
        if element['type'] == 'scene3d':
            urls += _link(f"views/{element['id']}.json", '保存的视角与字段')
        refs = [package['snapshots'][sid].get('provenance', {}) for sid in ids]
        source = ' · '.join(dict.fromkeys(str(p.get('run_id') or p.get('version_id') or '') for p in refs))
        rows.append(f'<article><b>{number:02d}</b><section><strong>{label}</strong>'
                    f'<small>{escape(source)}</small><div>{urls or "正文见离线报告"}</div></section></article>')
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';base-uri 'none'">
<title>{title} · 数据目录</title>
<style>
*{{box-sizing:border-box}}body{{max-width:970px;margin:auto;padding:42px 5% 64px;color:#18334a;
font:15px/1.6 -apple-system,BlinkMacSystemFont,"Microsoft YaHei",sans-serif;overflow-wrap:anywhere}}
header{{border-bottom:2px solid #146b8c;padding-bottom:26px}}h1{{margin:7px 0;font-size:clamp(22px,4vw,32px)}}
small,b,p{{color:#546a7e}}small{{display:block;font-size:13px}}a{{color:#0a6586;text-underline-offset:4px}}
div{{display:flex;flex-wrap:wrap;gap:5px 22px;margin:7px 0}}header>a{{display:inline-block;background:#155e75;
color:white;border-radius:5px;text-decoration:none;padding:10px 18px}}h2{{font-size:20px;margin:32px 0 5px}}
article{{display:flex;gap:22px;padding:17px 0 13px;border-bottom:1px solid #dbe5ed}}
b{{font:14px/1.8 ui-monospace,monospace}}strong{{font-size:17px}}footer{{margin-top:30px}}
</style><header><small>FOUNDRY　/　修订 {escape(plain(package.get('revision')))}　/　{number} 个内容块</small>
<h1>{title}</h1><p>解压后打开报告即可操作三维视角、工作流与曲线。下列文件仅包含报告引用的快照和媒体。</p>
{_link('report.html','打开离线交互报告 →',False)}</header>{''.join(rows)}
<footer><div>{_link('report.json','报告结构')}{_link('datapackage.json','资源目录')}{_link('manifest.json','SHA-256 清单')}</div>
<p>CSV 保留全量点。为防止表格软件执行公式，部分文本带引号前缀，精确原文以快照 JSON 为准。</p></footer></html>""".encode()


def zip_package(package, markup, binaries):
    """清单逐文件校验。保留原报告与原始快照，避免再复制一份 base64 媒体及 Studio 程序。"""
    metadata = {k: v for k, v in package.items() if k not in ('files', 'studioPage')}
    metadata.update(archive_schema=2, media_paths={key: 'media/' + key for key in binaries})
    files = {'report.html': markup, 'report.json': _json(metadata)}
    links, resources = {}, []
    for identity, snapshot in package['snapshots'].items():
        links[identity] = []
        for path, title, content in _resources(identity, snapshot):
            files[path] = content
            links[identity].append(_link(path, title))
    for key, binary in binaries.items():
        prefix, _, name = key.partition('/')
        path = 'media/' + key
        files[path] = binary
        links.setdefault(prefix, []).append(_link(path, name))
    for element in ordered(package):
        if element['type'] == 'scene3d':
            files[f"views/{element['id']}.json"] = _json({'snapshots': identities(element), 'settings': element.get('settings', {})})
    for path, content in files.items():
        _path(path)
        resources.append({'name': f'resource-{len(resources) + 1:03}', 'path': path, 'bytes': len(content),
                          'format': path.rsplit('.', 1)[-1].lower(), 'hash': 'sha256:' + hashlib.sha256(content).hexdigest()})
    files['datapackage.json'] = _json({'name': 'foundry-report', 'title': package.get('name') or '报告', 'resources': resources})
    files['index.html'] = _index(package, links)
    files['README.txt'] = ('先解压到同一目录，再打开 index.html。report.html 可单独离线阅读。三维操作需要 WebGL。\n'
        'report.json 保存画布与引用快照。归档 v2 通过 media_paths 指向 media/，阅读器程序只内嵌于 report.html。\n'
        'data/ 为原始采样与表格，snapshots/ 为科学快照。views/ 为场景显示设置，几何在 media/。\n'
        'CSV 不按缩放范围裁剪。可能触发公式的字符串有单引号前缀，原文以 JSON 为准。\n'
        'manifest.json 列出除自身外所有文件的字节数和 SHA-256 摘要。\n').encode()
    manifest = {name: {'sha256': hashlib.sha256(content).hexdigest(), 'size': len(content)}
                for name, content in files.items()}
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
        archive.writestr('manifest.json', _json(manifest))
    return output.getvalue()
