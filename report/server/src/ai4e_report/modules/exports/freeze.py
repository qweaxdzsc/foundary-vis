"""离线内容闭包：布局、成功快照、资源和展示程序一起固定。"""
import base64
import csv
import hashlib
import html
import io
import json
from pathlib import Path
import zipfile

from ...contracts import Document
from ...infrastructure.errors import ReportError


def encoded(value):
    """嵌入脚本的数据不能结束script标签或形成HTML片段。"""
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':')).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026').replace('\u2028', '\\u2028').replace('\u2029', '\\u2029')


def freeze(actor, report, snapshots, web_root: Path, max_bytes):
    """读取已成功的引用，不在导出时向上游重新取数。"""
    document = Document.model_validate(report['document'])
    if any(element.settings.get('operation_id') or element.settings.get('operation_ids') for element in document.elements):
        raise ReportError('snapshot_operation_pending', '报告仍有未完成的固化操作，请完成或移除后导出', 409)
    local_types = {'heading', 'text', 'conclusion', 'cover', 'toc', 'page-break'}
    element_types = {}
    manifest = web_root / 'element-types.json' if web_root else None
    if manifest and manifest.is_file():
        definition = json.loads(manifest.read_text())
        if definition.get('schema') != 1:
            raise ReportError('element_manifest_unsupported', '阅读器元素清单版本不兼容', 503)
        element_types = {item['type']: item for item in definition['elements']}
        local_types.update(kind for kind, item in element_types.items() if item.get('local') is True)
    for element in document.elements:
        if element.type in local_types:
            continue
        if not element.snapshots or any(job not in element.snapshots for job in element.jobs):
            raise ReportError('snapshot_missing', '元素缺少完整的科学快照，请完成固化或移除后导出', 409, element_id=element.id)
        if element.type in {'workflow-diff', 'change-list', 'yaml-diff'} and len(element.jobs) != 2:
            raise ReportError('comparison_jobs_invalid', '工作流、语义和YAML差异必须恰好选择两个作业', 422, element_id=element.id)
    values, files, binaries, size = {}, {}, {}, 0
    for identity in sorted(document.snapshot_ids()):
        snapshot = snapshots.read(actor, report['id'], identity)
        values[identity] = snapshot
        for item in snapshot['data'].get('files', []):
            metadata, content = snapshots.file(actor, report['id'], identity, item['name'])
            size += len(content)
            if size > max_bytes:
                raise ReportError('export_too_large', '报告资源总大小超过单文件导出预算，请拆分报告', 413)
            key = identity + '/' + item['name']
            binaries[key] = content
            files[key] = 'data:' + metadata.get('media_type', 'application/octet-stream') + ';base64,' + base64.b64encode(content).decode()
    shell = web_root / 'offline-shell.html' if web_root else None
    if not shell or not shell.is_file():
        raise ReportError('offline_reader_missing', '离线阅读器尚未构建，不能生成缺少交互的报告', 503)
    package = {'name': report['name'], 'document': report['document'], 'revision': report['revision'], 'snapshots': values, 'files': files, 'element_types': element_types}
    studio_needed = any(element.type in {'workflow-canvas', 'parameters', 'parameter-diff', 'workflow-diff', 'change-list', 'yaml-diff', 'metric-comparison'} for element in document.elements)
    if studio_needed:
        studio = web_root / 'studio-viewer.html'
        if not studio.is_file():
            raise ReportError('studio_offline_bundle_missing', '报告包含工作流或差异表，尚缺Studio同提交离线展示包', 503)
        metadata = web_root / 'studio-viewer.json'
        try:
            build = json.loads(metadata.read_text())
            content = studio.read_bytes()
            if build.get('protocol') != 1 or build.get('dirty') is not False or not isinstance(build.get('revision'), str) or len(build['revision']) != 40 or build.get('sha256') != hashlib.sha256(content).hexdigest():
                raise ValueError('invalid fixed viewer')
        except (OSError, ValueError, TypeError) as error:
            raise ReportError('studio_bundle_invalid', 'Studio展示包来源或摘要不匹配，请重新安装同提交的干净构建', 503) from error
        package['studioPage'] = content.decode()
        package['studioBuild'] = build
    markup = shell.read_text()
    policy = "default-src 'none'; script-src 'unsafe-inline' blob: data:; style-src 'unsafe-inline'; img-src data: blob:; media-src data: blob:; frame-src data: blob:; font-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'"
    markup = markup.replace('<head>', '<head><meta http-equiv="Content-Security-Policy" content="' + html.escape(policy, quote=True) + '"><script>window.__REPORT_PACKAGE__=' + encoded(package) + '</script>', 1)
    # 文件内带修订身份，标题仅作为普通文本插入。
    markup = markup.replace('<title>Foundry Report Offline</title>', '<title>' + html.escape(report['name']) + '</title>')
    result = markup.encode()
    if len(result) > max_bytes * 2:
        raise ReportError('export_too_large', '离线报告超过允许大小，请拆分报告', 413)
    return package, result, binaries


def zip_package(package, markup, binaries):
    """离线HTML和完整原始数据打包，清单逐文件记录摘要。"""
    files = {'report.html': markup, 'report.json': encoded(package).encode()}
    for identity, snapshot in package['snapshots'].items():
        files['snapshots/' + identity + '.json'] = encoded(snapshot).encode()
        for index, series in enumerate(snapshot['data'].get('series', [])):
            output = io.StringIO(newline='')
            writer = csv.writer(output)
            writer.writerow(['key', 'step', 'timestamp', 'value'])
            writer.writerows([series['key'], point['step'], point.get('timestamp'), point.get('value')] for point in series.get('points', []))
            files[f'data/{identity}-{index}.csv'] = output.getvalue().encode('utf-8-sig')
    files.update({'media/' + key: value for key, value in binaries.items()})
    manifest = {name: {'sha256': hashlib.sha256(content).hexdigest(), 'size': len(content)} for name, content in files.items()}
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
        archive.writestr('manifest.json', encoded(manifest))
    return output.getvalue()
