"""报告专属 VIS 授权、作业产物与固定修订的工作区资产。"""
import asyncio
import base64
import hashlib
import io
import json
import mimetypes
from pathlib import PurePosixPath
import re
import time
from urllib.parse import quote

import httpx
from PIL import Image, UnidentifiedImageError

from ...contracts import SourceRef
from ...infrastructure.errors import ReportError
from ...infrastructure.http_auth import isolate_bearer
from ...infrastructure.media import clean_image, probe_video


class VisBridge:
    """只通过已有HTTP接口交接，不导入VIS或读取它的目录。"""

    def __init__(self, settings, blobs, transport=None):
        """授权缓存只存内存，和用户工作台使用不同context。"""
        self.settings, self.blobs = settings, blobs
        self.http = httpx.AsyncClient(base_url=settings.vis_url.rstrip('/') + '/', transport=transport, timeout=60, follow_redirects=False, trust_env=False, event_hooks={'request': [isolate_bearer]})
        self.contexts = {}
        self.locks = {}

    async def close(self):
        """释放连接和临时能力，凭据不落数据库。"""
        await self.http.aclose()
        self.contexts.clear()

    async def _request(self, method, path, credentials, *, params=None, body=None, binary=False):
        """访问固定VIS，不转发内部异常正文或任意地址。"""
        headers = credentials.headers('vis', self.http.base_url)
        if not credentials.grant:
            headers['origin'] = self.settings.public_origin
        try:
            if binary:
                async with self.http.stream(method, path.lstrip('/'), headers=headers, params=params, json=body) as response:
                    self._check_status(response.status_code)
                    chunks, size = [], 0
                    async for chunk in response.aiter_bytes():
                        size += len(chunk)
                        if size > self.settings.max_snapshot_bytes:
                            raise ReportError('snapshot_too_large', '媒体超过本实例允许的大小，未固化截断内容', 413)
                        chunks.append(chunk)
                    return b''.join(chunks), response.headers.get('content-type', 'application/octet-stream').split(';')[0]
            response = await self.http.request(method, path.lstrip('/'), headers=headers, params=params, json=body)
        except httpx.HTTPError as error:
            raise ReportError('vis_unavailable', '可视化服务暂时不可用，已有报告仍可阅读', 503) from error
        self._check_status(response.status_code)
        try:
            value = response.json()
        except ValueError as error:
            raise ReportError('vis_protocol_error', '可视化服务返回了无效数据', 502) from error
        if not isinstance(value, dict):
            raise ReportError('vis_protocol_error', '可视化服务返回了无效数据', 502)
        return value

    def _check_status(self, status):
        """媒体流与JSON使用同一鉴权和错误语义。"""
        if status == 401:
            raise ReportError('login_required', '登录已过期，请重新登录后续取', 401)
        if status == 403:
            raise ReportError('vis_access_denied', '可视化服务拒绝此素材的访问', 403)
        if status == 503:
            raise ReportError('vis_unavailable', '可视化服务暂时不可用', 503)
        if not 200 <= status < 300:
            raise ReportError('vis_material_unreadable', '可视化素材尚不可读取，请稍后重试', 409 if status == 409 else 502)

    async def context(self, actor, credentials):
        """为用户和任务单独申请授权，登录更新后不复用旧能力。"""
        digest = credentials.cache_key()
        key = (actor.user_id, actor.project_id, actor.task_id, digest)
        lock = self.locks.setdefault(key, asyncio.Lock())
        async with lock:
            current = self.contexts.get(key)
            if current and current['expires_at'] > time.time() + 30:
                return current['context_id']
            value = await self._request('POST', '/api/access-contexts', credentials, body={'project_id': actor.project_id, 'task_id': actor.task_id})
            if not value.get('context_id') or not value.get('expires_at'):
                raise ReportError('vis_protocol_error', '可视化服务未返回有效授权', 502)
            expiry = float(value['expires_at'])
            if credentials.grant:
                target = value.get('target')
                if (value.get('username') != actor.user_id or not isinstance(target, dict)
                        or target.get('project_id') != actor.project_id or target.get('task_id') != actor.task_id
                        or target.get('writable') is not False):
                    raise ReportError('vis_scope_mismatch', '可视化委托必须是同一用户、同一任务的只读授权', 403)
                expiry = min(expiry, credentials.grant.expires)
            self.contexts[key] = {'context_id': value['context_id'], 'expires_at': expiry}
            # 有界清理，不把登录产生的新摘要无限积累。
            for old in list(self.contexts):
                if old != key and self.contexts[old]['expires_at'] <= time.time():
                    self.contexts.pop(old, None); self.locks.pop(old, None)
            return value['context_id']

    async def artifacts(self, actor, credentials, job):
        """把VIS输出目录解析成步骤内路径，文件编号仅用于本次查找。"""
        context = await self.context(actor, credentials)
        value = await self._request('GET', '/api/job-results', credentials, params={'context_id': context, 'job_id': job.run_id, 'version_id': job.version_id})
        items = []
        for row in value.get('items', []):
            if row.get('project_id') != actor.project_id or row.get('task_id') != actor.task_id or row.get('job_id') != job.run_id or row.get('version_id') != job.version_id:
                raise ReportError('vis_scope_mismatch', '可视化产物目录的任务范围不匹配', 403)
            path = row.get('relative_path', '')
            match = re.search(r'(?:^|/)outputs/([^/]+)/attempts/([^/]+)/(.+)$', path)
            if not match:
                continue
            source = SourceRef(kind='artifact', step_id=match[1], path=match[3])
            suffix = PurePosixPath(match[3]).suffix.lower()
            kind = 'image' if suffix in {'.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp', '.tif', '.tiff'} else 'video' if suffix in {'.mp4', '.webm', '.mov', '.avi', '.mkv'} else 'table' if suffix in {'.csv', '.tsv', '.txt', '.dat', '.json', '.npy'} else None
            if row.get('view') == 'mesh' or suffix in {'.vtk', '.vtp', '.vtu', '.vti', '.vts', '.vtr', '.stl', '.obj'}:
                kind = 'scene3d'
            if kind is None:
                continue
            items.append({'id': hashlib.sha256(source.model_dump_json().encode()).hexdigest()[:24], 'name': row.get('name', PurePosixPath(path).name), 'type': kind, 'group': match[1] + '/' + str(PurePosixPath(match[3]).parent), 'source': source.model_dump(exclude_none=True), 'read_state': 'ready', '_vis_path': path, '_artifact_id': row.get('artifact_id'), '_attempt': match[2]})
        # 同一步骤路径只保留最新尝试，逻辑目录不产生重复素材身份。
        latest = {}
        for item in items:
            key = item['id']
            attempt = int(item['_attempt']) if str(item['_attempt']).isdigit() else -1
            previous = latest.get(key)
            if previous is None or attempt > int(previous['_attempt']):
                latest[key] = item
        return context, list(latest.values())

    @staticmethod
    def _tree_items(tree, job):
        """按父子依赖保留根到派生对象的导航路径，源身份固定到修订与节点。"""
        vid, rev = tree['visualization_id'], tree['revision']
        nodes = {n['id']: n for n in tree['nodes']}
        def allowed(row):
            """限定当前作业及无作业归属的任务共享素材。"""
            return row.get('job_id') in (None, '', job.run_id) and row.get('version_id') in (None, '', job.version_id)

        def entry(row, ref, kind, path):
            """仅公开可移植的逻辑引用，不返回用户授权、文件路径或 OSS 地址。"""
            return {'id': hashlib.sha256(ref.model_dump_json().encode()).hexdigest()[:24],
                    'name': row['name'], 'group': ' / '.join(path), 'tree': path,
                    'kind': row.get('kind', kind), 'revision': rev, 'type': kind,
                    'source': ref.model_dump(exclude_none=True), 'read_state': 'ready'}

        for node in nodes.values():
            current, seen, path = node, set(), []
            while current and current.get('parent') and current['id'] not in seen:
                seen.add(current['id'])
                current = nodes.get(current['parent'])
                if current:
                    path.insert(0, current['name'])
            if not current or current.get('parent') or not allowed(current):
                continue
            ref = SourceRef(kind='geometry', visualization_id=vid, revision=rev, key=node['id'])
            yield {**entry(node, ref, 'scene3d', [tree['name'], *path]), 'parent': node.get('parent')}
        for row in tree.get('data', []):
            if allowed(row):
                # 旧版 VIS 只有修订内的序号，仍可读原修订，但不允许仅凭序号跨修订替换。
                key = 'data:' + str(row['index'])
                if re.fullmatch('[0-9a-f]{64}', row.get('identity') or ''):
                    key += ':' + row['identity']
                ref = SourceRef(kind='visualization', visualization_id=vid, revision=rev, key=key)
                kind = row['view'] if row.get('view') in ('image', 'video') else 'table'
                yield entry(row, ref, kind, [tree['name'], '数据'])

    async def _surface(self, actor, credentials, job, source, provenance):
        """只向授权 VIS 请求指定几何，核对文件长度和摘要后再交给不可变快照。"""
        request = {'job_id': job.run_id, 'version_id': job.version_id}
        if source.kind == 'artifact':
            context, item = await self._artifact(actor, credentials, job, source)
            if item['type'] != 'scene3d' or not item.get('_artifact_id'):
                raise ReportError('surface_mesh_required', '请选取可读取的网格文件', 422)
            request['artifact_id'] = item['_artifact_id']
            provenance.update({'step_id': source.step_id, 'path': source.path, 'attempt': item['_attempt']})
        elif source.kind == 'geometry' and source.key and source.visualization_id and source.revision:
            context = await self.context(actor, credentials)
            selected = {'visualization_id': source.visualization_id, 'revision': source.revision, 'node': source.key}
            request.update(selected)
            provenance.update(selected)
        else:
            raise ReportError('surface_selection_required', '请选择网格或具体派生对象', 422)
        data, _ = await self._request('POST', '/api/task-workspace/surface', credentials,
                                      body={'context_id': context, **request}, binary=True)
        return self._decode_surface(data), provenance

    def _decode_surface(self, data):
        """接收有界二进制包，拒绝缺失、重复、截断和未申报的文件。"""
        from ...contracts import GeometryScene
        header, _, payload = data.partition(b'\n')
        try:
            envelope = json.loads(header)
            scene = GeometryScene.model_validate(envelope['scene'])
            expected = {obj.file for obj in scene.objects}
            offset, parts = 0, []
            for file in envelope['files']:
                name, size = file['name'], file['size']
                if name not in expected or not isinstance(size, int) or size <= 0:
                    raise ValueError
                expected.remove(name)
                raw = payload[offset:offset + size]
                offset += size
                if len(raw) != size or hashlib.sha256(raw).hexdigest() != file['sha256']:
                    raise ValueError
                parts.append((name, raw))
            if expected or offset != len(payload):
                raise ValueError
        except (KeyError, ValueError, TypeError) as error:
            raise ReportError('geometry_manifest_incomplete', '三维表面文件与清单不一致', 502) from error
        files = [{'name': name, 'media_type': 'application/octet-stream', **self.blobs.put(raw)} for name, raw in parts]
        return {'kind': 'scene3d', 'scene': scene.model_dump(by_alias=True, exclude_none=True), 'files': files}

    async def visualizations(self, actor, credentials, job):
        """读取配置来源关联作业，多个来源都保留，未知来源不伪造关联。"""
        context = await self.context(actor, credentials)
        listing = await self._request('GET', '/api/visualizations', credentials, params={'context_id': context, 'include_exports': True, 'include_assets': True})
        items = [item for tree in listing.get('assets', []) for item in self._tree_items(tree, job)]
        for item in listing.get('items', []):
            identity, revision = item.get('visualization_id'), item.get('revision')
            if not identity or not revision:
                continue
            if not item.get('exports'):
                continue
            value = await self._request('GET', '/api/visualizations/' + quote(identity, safe=''), credentials, params={'context_id': context, 'revision': revision})
            origins = [(source.get('origin') or {}) for source in value.get('spec', {}).get('sources', [])]
            associated = {origin['job_id'] for origin in origins if origin.get('job_id')}
            if associated and job.run_id not in associated:
                continue
            for entry in item.get('exports') or []:
                eid = entry.get('export_id')
                if not eid or entry.get('revision') != revision or entry.get('status') != 'succeeded' or entry.get('format') != 'png':
                    continue
                if not any(f.get('name', '').lower().endswith('.png') for f in entry.get('files') or []):
                    continue
                source = SourceRef(kind='visualization', visualization_id=identity, revision=revision, export_id=eid)
                items.append({'id': f'{identity}:{revision}:{eid}', 'name': f"{item.get('name', identity)} · 图片 · {eid[:8]}",
                              'type': 'visualization', 'format': 'png', 'revision': revision,
                              'group': '可视化成品' if associated else '未关联作业',
                              'source': source.model_dump(exclude_none=True), 'read_state': 'ready'})
        return context, items

    async def catalog(self, actor, credentials, job, source):
        """返回不含VIS授权能力和原始任务目录的公开目录。"""
        if source == 'visualizations':
            _, items = await self.visualizations(actor, credentials, job)
            reason = '工作区资产按自动保存的修订读取，导入时固定内容'
        elif source == 'artifacts':
            _, items = await self.artifacts(actor, credentials, job)
            reason = '临时来源只扫描已结束作业；表格是解析数据，不是原始文件'
        else:
            raise ReportError('monitor_images_not_supported', '监控图像来源尚未装配', 503)
        return {'items': [{key: value for key, value in item.items() if not key.startswith('_')} for item in items], 'state': 'ready', 'truncated': False, 'reason': reason}

    async def _artifact(self, actor, credentials, job, source):
        """每次读取重新匹配逻辑路径，不接受客户端指定根或文件编号。"""
        context, items = await self.artifacts(actor, credentials, job)
        matches = [item for item in items if item['source'].get('step_id') == source.step_id and item['source'].get('path') == source.path]
        if len(matches) != 1:
            raise ReportError('material_not_available', '该作业的此步骤没有唯一可读素材', 404)
        return context, matches[0]

    async def preview(self, actor, credentials, job, source):
        """表格仅预览首200行；图片返回缩放缩略图供目录预览。"""
        if source.kind == 'visualization':
            content, _ = await self._read_png(actor, credentials, job, source)
            with Image.open(io.BytesIO(content)) as image:
                image.thumbnail((480, 300))
                out = io.BytesIO()
                image.save(out, format='PNG')
            return {'thumbnail': 'data:image/png;base64,' + base64.b64encode(out.getvalue()).decode(), 'sampled': True}
        if source.kind != 'artifact':
            raise ReportError('preview_not_available', '此项没有图片预览', 409)
        context, item = await self._artifact(actor, credentials, job, source)
        if item['type'] == 'image':
            params = {'context_id': context, 'root_id': 'runs', 'path': item['_vis_path']}
            data, _ = await self._request('GET', '/api/server-files/media', credentials, params=params, binary=True)
            cleaned = clean_image(data)
            with Image.open(io.BytesIO(cleaned)) as img:
                img.thumbnail((480, 300))
                buf = io.BytesIO()
                img.save(buf, format='PNG')
            return {'thumbnail': 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode(), 'sampled': True}
        if item['type'] != 'table':
            raise ReportError('preview_not_available', '此媒体将在导入时固化，目录显示类型图标', 409)
        return await self._request('GET', '/api/server-files/preview', credentials, params={'context_id': context, 'root_id': 'runs', 'path': item['_vis_path'], 'offset': 0, 'limit': 200})

    async def collect(self, actor, credentials, job, kind, sources, checkpoint, provenance):
        """固化所选素材，完整页或成功文件清单才交付给快照模块。"""
        if len(sources) != 1:
            raise ReportError('single_material_required', '此元素须选择一项具体素材')
        source = sources[0]
        provenance = {**provenance, 'provider': 'vis_bridge'}
        if kind == 'scene3d':
            return await self._surface(actor, credentials, job, source, provenance)
        data_asset = source.kind == 'visualization' and source.visualization_id == 'workspace' and re.fullmatch(r'data:[0-9]+(?::[0-9a-f]{64})?', source.key or '')
        if source.kind == 'visualization' and not data_asset:
            if kind != 'visualization':
                raise ReportError('material_type_mismatch', '临时来源仅提供已导出的 PNG 成品', 409)
            content, configuration = await self._read_png(actor, credentials, job, source)
            stored = self.blobs.put(content)
            return {'kind': 'visualization', 'configuration': configuration, 'files': [
                {'name': 'visualization.png', 'media_type': 'image/png', **stored}], 'static': True}, {
                **provenance, 'visualization_id': source.visualization_id, 'revision': source.revision,
                'export_id': source.export_id, 'export_format': 'png'}
        if data_asset and source.revision:
            context = await self.context(actor, credentials)
            params = {'context_id': context, 'revision': source.revision, 'index': int(source.key.split(':')[1]),
                      'job_id': job.run_id, 'version_id': job.version_id, 'kind': kind}
            provenance.update({'visualization_id': 'workspace', 'revision': source.revision, 'key': source.key})
            item = {'type': kind}
            endpoint = '/api/task-workspace/data'
        elif source.kind == 'artifact':
            context, item = await self._artifact(actor, credentials, job, source)
            provenance.update({'attempt': item['_attempt'], 'step_id': source.step_id, 'path': source.path})
            params = {'context_id': context, 'root_id': 'runs', 'path': item['_vis_path']}
            endpoint = '/api/server-files/media' if item['type'] in {'image', 'video'} else '/api/server-files/preview'
        else:
            raise ReportError('material_not_supported', '此来源尚不能完整固化', 503)
        if item['type'] in {'image', 'video'}:
            if kind not in {item['type'], 'visualization'}:
                raise ReportError('material_type_mismatch', '所选素材类型与元素不一致')
            data, media_type = await self._request('GET', endpoint, credentials, params=params, binary=True)
            if item['type'] == 'image':
                data, media_type = clean_image(data), 'image/png'
            elif media_type not in {'video/mp4', 'video/webm', 'video/quicktime', 'video/x-matroska', 'video/x-msvideo'}:
                raise ReportError('unsupported_video', '视频编码或媒体类型尚不受支持', 422)
            stored = self.blobs.put(data)
            suffix = mimetypes.guess_extension(media_type) or PurePosixPath(source.path or '').suffix
            result = {'kind': item['type'], 'files': [{'name': 'media' + suffix, 'media_type': media_type, **stored}]}
            if item['type'] == 'video':
                details, cover = await asyncio.to_thread(probe_video, data, self.blobs.pending)
                result.update({'metadata': details, 'poster': 'poster.png'})
                result['files'].append({'name': 'poster.png', 'media_type': 'image/png', **self.blobs.put(cover)})
            return result, provenance
        if kind != 'table':
            raise ReportError('material_type_mismatch', '所选素材类型与元素不一致')
        offset, rows, columns, total = 0, [], None, None
        while True:
            page = await self._request('GET', endpoint, credentials, params={**params, 'offset': offset, 'limit': 10000})
            if page.get('kind') != 'table':
                if page.get('truncated'):
                    raise ReportError('source_text_truncated', '临时来源只返回前256KB，不能固化为完整文件', 409)
                text = page.get('text', '')
                try:
                    value = json.loads(text)
                except ValueError:
                    return {'kind': 'text-result', 'text': text, 'parsed': True}, provenance
                return {'kind': 'json-result', 'value': value, 'parsed': True}, provenance
            if columns is None:
                columns, total = page.get('columns', []), page.get('total_rows', 0)
            if columns != page.get('columns') or total != page.get('total_rows'):
                raise ReportError('artifact_changed', '表格在取数期间发生变化，请重新固化', 409)
            batch = page.get('rows', [])
            if not batch and offset < total:
                raise ReportError('table_incomplete', '表格分页未取完，未保存截断数据', 502)
            rows.extend(batch); offset += len(batch)
            if offset >= total:
                break
        return {'kind': 'table', 'columns': columns, 'rows': rows, 'total_rows': total, 'parsed': True, 'note': '由临时来源解析，数值来自原文件；此快照不是原文件'}, provenance

    async def _read_png(self, actor, credentials, job, source):
        """只下载选定输出；没有成品身份的旧磁贴需重新选择，已有快照不变。"""
        if not source.visualization_id or not source.revision or not source.export_id:
            raise ReportError('visualization_export_unavailable', '请从目录重新选择已有成品', 409)
        context = await self.context(actor, credentials)
        base = '/api/visualizations/' + quote(source.visualization_id, safe='')
        configuration = await self._request('GET', base, credentials, params={'context_id': context, 'revision': source.revision})
        associated = {(item.get('origin') or {}).get('job_id') for item in configuration.get('spec', {}).get('sources', [])} - {None}
        if associated and job.run_id not in associated:
            raise ReportError('visualization_job_mismatch', '该可视化不属于当前选择的作业', 403)
        if configuration.get('revision') != source.revision:
            raise ReportError('visualization_revision_mismatch', '可视化修订与选择不一致', 409)
        export_id = source.export_id
        operation = await self._request('GET', base + '/exports/' + quote(export_id, safe=''), credentials, params={'context_id': context})
        if (operation.get('export_id') != export_id or operation.get('visualization_id') != source.visualization_id
                or operation.get('revision') != source.revision or operation.get('format') != 'png'
                or operation.get('status') != 'succeeded'):
            raise ReportError('visualization_export_unavailable', '此成品不可用，请刷新目录', 409)
        files = [item for item in operation.get('files', []) if item.get('name', '').lower().endswith('.png')]
        if not files:
            raise ReportError('visualization_export_empty', '成功输出中没有PNG图片', 502)
        content, media_type = await self._request('GET', base + '/exports/' + quote(export_id, safe='') + '/files/' + quote(files[0]['name'], safe=''), credentials, params={'context_id': context}, binary=True)
        if files[0].get('sha256') and hashlib.sha256(content).hexdigest() != files[0]['sha256']:
            raise ReportError('visualization_file_changed', '可视化输出文件摘要不匹配', 409)
        return clean_image(content), configuration
