"""最新 Control 原生产物查询适配（job-query/1 /artifacts 与 /artifacts/content）。"""
import asyncio
import base64
import csv
import hashlib
import io
import json
import mimetypes
from pathlib import PurePosixPath

from PIL import Image

from ...contracts import SourceRef
from ...infrastructure.errors import ReportError
from ...infrastructure.media import clean_image, probe_video
from .client import Actor, ControlClient, Credentials
from .resources import run_path

IMAGE_SUFFIXES = {'.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp', '.tif', '.tiff'}
VIDEO_SUFFIXES = {'.mp4', '.webm', '.mov', '.avi', '.mkv'}
TABLE_SUFFIXES = {'.csv', '.tsv', '.txt', '.dat', '.json'}


def _artifact_kind(path: str, media_type: str | None) -> str | None:
    """按扩展名或媒体类型映射报告支持的元素类型。"""
    suffix = PurePosixPath(path).suffix.lower()
    if suffix in IMAGE_SUFFIXES or (media_type or '').startswith('image/'):
        return 'image'
    if suffix in VIDEO_SUFFIXES or (media_type or '').startswith('video/'):
        return 'video'
    if suffix in TABLE_SUFFIXES or (media_type or '') in {'application/json', 'text/csv', 'text/tab-separated-values'}:
        return 'table'
    return None


class ControlArtifacts:
    """复用固定 Control 客户端经 job-query/1 列表与下载产物，不直连存储或 Compute。"""

    def __init__(self, client: ControlClient, blobs):
        """只保存客户端和内容仓库引用，不持有用户凭据。"""
        self.client = client
        self.blobs = blobs

    async def _list_all(self, actor: Actor, credentials: Credentials, job) -> tuple[list[dict], str, bool]:
        """按 cursor 翻页拉取 Control 作业产物清单，防游标循环与过长截断。"""
        base = run_path(actor, job) + '/artifacts'
        cursor, seen, items, read_state, truncated = None, set(), [], 'ready', False
        for _ in range(25):
            params = {'limit': 200, **({'cursor': cursor} if cursor else {})}
            response = await self.client.get(base, credentials, params)
            meta = response.get('meta') if isinstance(response.get('meta'), dict) else {}
            payload = response.get('payload') if isinstance(response.get('payload'), dict) else response
            read_state = str(meta.get('read_state') or 'ready')
            batch = payload.get('items')
            if isinstance(batch, list):
                items.extend(row for row in batch if isinstance(row, dict))
            next_cursor = payload.get('next_cursor') or None
            if not next_cursor:
                break
            if next_cursor in seen:
                raise ReportError('artifact_cursor_loop', '控制服务产物分页游标重复', 502)
            seen.add(next_cursor)
            cursor = next_cursor
        else:
            truncated = True
        return items, read_state, truncated

    async def _items(self, actor: Actor, credentials: Credentials, job) -> tuple[list[dict], str, bool]:
        """将 Control 产物条目标准化为报告逻辑素材目录。"""
        raw_items, read_state, truncated = await self._list_all(actor, credentials, job)
        rows = []
        for row in raw_items:
            artifact_id = str(row.get('id') or '')
            rel_path = str(row.get('path') or row.get('relative_path') or row.get('name') or artifact_id)
            step_id = str(row.get('step_id') or row.get('call_path') or 'outputs')
            if not artifact_id or not rel_path:
                continue
            kind = _artifact_kind(rel_path, row.get('media_type') or row.get('content_type'))
            if kind is None:
                continue
            source = SourceRef(kind='artifact', step_id=step_id, path=rel_path)
            parent = str(PurePosixPath(rel_path).parent)
            group = step_id if parent in {'.', ''} else f'{step_id}/{parent}'
            rows.append({
                'id': hashlib.sha256(source.model_dump_json().encode()).hexdigest()[:24],
                'name': str(row.get('name') or PurePosixPath(rel_path).name),
                'type': kind,
                'group': group,
                'source': source.model_dump(exclude_none=True),
                'read_state': read_state,
                '_artifact_id': artifact_id,
                '_media_type': row.get('media_type') or row.get('content_type'),
            })
        return rows, read_state, truncated

    async def catalog(self, actor: Actor, credentials: Credentials, job, source: str) -> dict:
        """按统一目录契约返回 Control 作业产物，不负责任务可视化中转。"""
        if source != 'artifacts':
            raise ReportError('source_not_available', '此来源不由作业产物适配器提供', 503)
        rows, read_state, truncated = await self._items(actor, credentials, job)
        return {
            'items': [{k: v for k, v in item.items() if not k.startswith('_')} for item in rows],
            'state': 'ready' if read_state in {'ready', 'partial'} else read_state,
            'truncated': truncated,
        }

    async def _resolve(self, actor: Actor, credentials: Credentials, job, source: SourceRef) -> dict:
        """按逻辑 step_id 与 path 重新定位 Control 产物 ID，不信任浏览器提交 ID。"""
        rows, _, _ = await self._items(actor, credentials, job)
        matches = [item for item in rows if item['source'].get('step_id') == source.step_id and item['source'].get('path') == source.path]
        if len(matches) != 1:
            raise ReportError('material_not_available', '该作业的此步骤没有唯一可读产物', 404)
        return matches[0]

    async def preview(self, actor: Actor, credentials: Credentials, job, source: SourceRef) -> dict:
        """预览图片返回压缩缩略图；预览表格或 JSON 返回首 200 行。"""
        if source.kind != 'artifact':
            raise ReportError('preview_not_available', '此来源不支持经控制服务产物预览', 409)
        item = await self._resolve(actor, credentials, job, source)
        raw = await self.client.bytes(run_path(actor, job) + '/artifacts/content', credentials, params={'id': item['_artifact_id']}, limit=min(20 * 1024 * 1024, self.client.settings.max_snapshot_bytes))
        if item['type'] == 'image':
            cleaned = clean_image(raw)
            with Image.open(io.BytesIO(cleaned)) as img:
                img.thumbnail((480, 300))
                buf = io.BytesIO()
                img.save(buf, format='PNG')
            return {'thumbnail': 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode(), 'sampled': True}
        if item['type'] == 'table':
            parsed = self._parse_table(raw, str(source.path or ''))
            if parsed['kind'] == 'table':
                return {'kind': 'table', 'columns': parsed['columns'], 'rows': parsed['rows'][:200], 'total_rows': parsed['total_rows'], 'sampled': True}
            return parsed
        raise ReportError('preview_not_available', '此媒体将在导入时固化，目录显示类型图标', 409)

    def _parse_table(self, raw: bytes, path: str) -> dict:
        """将 CSV/TSV/JSON 原始字节解析为结构化快照内容。"""
        text = raw.decode('utf-8', errors='replace')
        suffix = PurePosixPath(path).suffix.lower()
        if suffix == '.json':
            try:
                return {'kind': 'json-result', 'value': json.loads(text), 'parsed': True}
            except ValueError:
                return {'kind': 'text-result', 'text': text, 'parsed': True}
        if suffix in {'.csv', '.tsv'}:
            delimiter = '\t' if suffix == '.tsv' else ','
            reader = list(csv.reader(io.StringIO(text), delimiter=delimiter))
            if reader:
                return {'kind': 'table', 'columns': reader[0], 'rows': reader[1:], 'total_rows': max(0, len(reader) - 1), 'parsed': True}
        return {'kind': 'text-result', 'text': text, 'parsed': True}

    async def collect(self, actor: Actor, credentials: Credentials, job, kind: str, sources: list[SourceRef], checkpoint, provenance: dict):
        """经 Control /artifacts/content 完整拉取并固化图片、视频或表格。"""
        if len(sources) != 1 or sources[0].kind != 'artifact':
            raise ReportError('material_not_supported', '控制服务产物适配器仅支持固化单项作业产物', 400)
        source = sources[0]
        item = await self._resolve(actor, credentials, job, source)
        raw = await self.client.bytes(run_path(actor, job) + '/artifacts/content', credentials, params={'id': item['_artifact_id']}, limit=self.client.settings.max_snapshot_bytes)
        origin = {**provenance, 'provider': 'control_artifacts', 'artifact_id': item['_artifact_id'], 'step_id': source.step_id, 'path': source.path}
        if item['type'] == 'image':
            cleaned = clean_image(raw)
            stored = self.blobs.put(cleaned)
            return {'kind': 'image', 'files': [{'name': 'media.png', 'media_type': 'image/png', **stored}]}, origin
        if item['type'] == 'video':
            details, cover = await asyncio.to_thread(probe_video, raw, self.blobs.pending)
            media_type = details['media_type']
            suffix = mimetypes.guess_extension(media_type) or PurePosixPath(str(source.path or 'media.mp4')).suffix
            stored = self.blobs.put(raw)
            return {
                'kind': 'video',
                'metadata': details,
                'poster': 'poster.png',
                'files': [{'name': 'media' + suffix, 'media_type': media_type, **stored}, {'name': 'poster.png', 'media_type': 'image/png', **self.blobs.put(cover)}],
            }, origin
        return self._parse_table(raw, str(source.path or '')), origin
