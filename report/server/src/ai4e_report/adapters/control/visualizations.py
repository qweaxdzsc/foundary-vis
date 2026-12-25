"""经 Control 中转读取任务级 VIS 可视化与工作区资产，仅导入已有成功成品。"""
import asyncio
import base64
import csv
import hashlib
import io
import json
import mimetypes
from collections import Counter
from pathlib import PurePosixPath
from urllib.parse import quote

from PIL import Image

from ...contracts import SourceRef
from ...infrastructure.errors import ReportError
from ...infrastructure.media import clean_image, probe_video
from .client import Actor, ControlClient, Credentials
from .resources import task_path

MAX_SEQUENCE_FRAMES = 64
# 清单提供真实格式，报告只决定如何展示。
FORMATS = {
    'png': ('visualization', '图片', '.png'),
    'scene3d': ('scene3d', '三维交互', '.vtp'),
    'png_sequence': ('visualization', '序列帧', '.png'),
    'csv': ('table', '数据表', '.csv'),
    'mp4': ('video', '视频 MP4', '.mp4'),
    'webm': ('video', '视频 WebM', '.webm'),
}


def _usable_export(entry: dict, vid: str, rev: int) -> bool:
    """配置目录只有成品摘要，导入时再核对完整清单，未完成和缺文件的记录均不可选。"""
    if not isinstance(entry, dict) or entry.get('status') != 'succeeded' or not entry.get('export_id'):
        return False
    if entry.get('revision') != rev or entry.get('visualization_id', vid) != vid:
        return False
    fmt = entry.get('format')
    files = entry.get('files')
    if fmt not in FORMATS or not isinstance(files, list):
        return False
    names = [str(f.get('name', '')) for f in files if isinstance(f, dict)]
    return (fmt != 'scene3d' or 'scene.json' in names) and any(n.lower().endswith(FORMATS[fmt][2]) for n in names)



class ControlVisualizations:
    """只通过固定 Control 公开中转路由消费 VIS 资产，不直连 VIS 或管理浏览器上下文。"""

    def __init__(self, client: ControlClient, blobs):
        """只保存 Control 客户端与内容仓库引用，不持久保存凭据。"""
        self.client = client
        self.blobs = blobs

    @staticmethod
    def _vis_base(actor: Actor) -> str:
        return task_path(actor) + '/visualizations'

    @classmethod
    def _vis_item(cls, actor: Actor, visualization_id: str) -> str:
        return cls._vis_base(actor) + '/' + quote(visualization_id, safe='')

    async def catalog(self, actor: Actor, credentials: Credentials, job, source: str = 'visualizations') -> dict:
        """经 Control 列举任务共享可视化与工作区；未配置或不可用时透出明确状态。"""
        if source != 'visualizations':
            raise ReportError('source_not_available', '此来源不由控制面可视化适配器提供', 503)
        params = {'run_id': job.run_id} if job.run_id else None
        try:
            response = await self.client.get(self._vis_base(actor), credentials, params)
        except ReportError as error:
            if error.status in {401, 403}:
                raise
            if error.status == 404:
                return {
                    'items': [],
                    'state': 'unavailable',
                    'truncated': False,
                    'reason_code': 'vis_relay_unsupported',
                    'reason': '当前控制服务尚未启用可视化中转接口',
                }
            return {
                'items': [],
                'state': 'unavailable',
                'truncated': False,
                'reason_code': error.code,
                'reason': error.message,
            }

        status = str(response.get('status') or 'ready')
        if status == 'disabled':
            return {
                'items': [],
                'state': 'disabled',
                'truncated': False,
                'reason_code': 'vis_relay_disabled',
                'reason': '控制服务尚未配置可视化服务中转地址',
            }
        if status == 'unavailable':
            return {
                'items': [],
                'state': 'unavailable',
                'truncated': False,
                'reason_code': 'vis_relay_unavailable',
                'reason': '可视化服务暂不可用，请稍后重试',
            }

        items = []
        for row in response.get('items') or []:
            if not isinstance(row, dict):
                continue
            vid = str(row.get('visualization_id') or '')
            rev = row.get('revision')
            if not vid or not isinstance(rev, int) or rev < 1:
                continue
            if row.get('project_id') != actor.project_id or row.get('task_id') != actor.task_id:
                raise ReportError('control_scope_mismatch', '可视化目录包含不匹配的任务归属', 502)
            source_jobs = [str(j) for j in (row.get('source_job_ids') or []) if j]
            if job.run_id and source_jobs and job.run_id not in source_jobs:
                continue
            kind = str(row.get('kind') or 'phys_field')
            exports = row.get('exports') if isinstance(row.get('exports'), list) else []
            group = '任务共享工作区' if kind == 'workspace' else ('可视化成品' if source_jobs else '任务共享可视化')
            ready = [entry for entry in exports if _usable_export(entry, vid, rev)]
            counts = Counter(entry['format'] for entry in ready)
            for entry in ready:
                fmt, eid = entry['format'], entry['export_id']
                element_type, label, _ = FORMATS[fmt]
                # 同一修订可能存在多份同格式输出，卡片、磁贴和快照都绑定所选成品。
                if counts[fmt] > 1:
                    label += ' · ' + eid[:8]
                ref = SourceRef(kind='visualization', visualization_id=vid, revision=rev, export_id=eid,
                                key=None if fmt == 'png' else fmt)
                items.append({
                    'id': f'{vid}:{rev}:{eid}',
                    'name': f"{row.get('name') or vid} · {label}",
                    'type': element_type,
                    'kind': kind,
                    'group': group,
                    'revision': rev,
                    'format': fmt,
                    'source': ref.model_dump(exclude_none=True),
                    'read_state': 'ready',
                })
        return {'items': items, 'state': 'ready', 'truncated': False}

    async def _existing_export(self, actor, credentials, source: SourceRef, kind: str) -> dict:
        """按成品身份重验清单。旧草稿没有导出 ID 时只接受唯一匹配，绝不创建任务。"""
        vid, rev = source.visualization_id, source.revision
        if not vid or not rev:
            raise ReportError('visualization_revision_required', '必须选择可视化的固定修订')
        res = await self.client.get(self._vis_item(actor, vid) + '/exports', credentials, {'revision': rev})
        formats = {fmt for fmt, meta in FORMATS.items() if meta[0] == kind}
        if source.key:
            formats &= {source.key}
        elif kind == 'visualization':
            formats &= {'png'}
        matches = [entry for entry in res.get('items', [])
                   if _usable_export(entry, vid, rev) and entry.get('visualization_id') == vid
                   and entry['format'] in formats and (not source.export_id or entry['export_id'] == source.export_id)]
        if len(matches) != 1:
            raise ReportError('visualization_export_unavailable', '所选成品已不可用或无法唯一确定，请刷新目录后重新选择', 409)
        return matches[0]

    async def _download_verified(self, actor: Actor, credentials: Credentials, vid: str, export_id: str, file_entry: dict) -> bytes:
        name = str(file_entry.get('name') or '')
        if not name:
            raise ReportError('visualization_export_empty', '可视化导出文件清单缺少文件名', 502)
        path = self._vis_item(actor, vid) + '/exports/' + quote(export_id, safe='') + '/files/' + quote(name, safe='')
        raw = await self.client.bytes(path, credentials, limit=self.client.settings.max_snapshot_bytes)
        expected_sha = str(file_entry.get('sha256') or '')
        if expected_sha and hashlib.sha256(raw).hexdigest() != expected_sha:
            raise ReportError('visualization_file_changed', '可视化输出文件摘要不匹配', 409)
        return raw

    async def preview(self, actor: Actor, credentials: Credentials, job, source: SourceRef) -> dict:
        """若已有成功的 PNG 导出成品则返回缩放缩略图；否则提示在加入报告时按需生成。"""
        if source.kind != 'visualization' or not source.visualization_id or not source.revision:
            raise ReportError('preview_not_available', '此来源不支持经控制面可视化预览', 409)
        png_export = await self._existing_export(actor, credentials, source, 'visualization')
        png_files = [f for f in png_export['files'] if str(f.get('name', '')).lower().endswith('.png')]
        if not png_files:
            raise ReportError('preview_not_available', '所选成品没有可预览的图片', 409)
        raw = await self._download_verified(actor, credentials, source.visualization_id, str(png_export['export_id']), png_files[0])
        cleaned = clean_image(raw)
        with Image.open(io.BytesIO(cleaned)) as img:
            img.thumbnail((480, 300))
            buf = io.BytesIO()
            img.save(buf, format='PNG')
        return {'thumbnail': 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode(), 'sampled': True}

    async def collect(self, actor: Actor, credentials: Credentials, job, kind: str, sources: list[SourceRef], checkpoint, provenance: dict):
        """经 Control 中转固化静图、序列帧、视频/录制、表格或三维交互场景到报告快照。"""
        if len(sources) != 1 or sources[0].kind != 'visualization':
            raise ReportError('single_material_required', '此元素须选择一项具体的已保存可视化')
        source = sources[0]
        if not source.visualization_id or not source.revision:
            raise ReportError('visualization_revision_required', '必须选择可视化的固定修订')

        vid, rev = source.visualization_id, source.revision
        detail = await self.client.get(self._vis_item(actor, vid), credentials, {'revision': rev})
        if detail.get('project_id') != actor.project_id or detail.get('task_id') != actor.task_id:
            raise ReportError('control_scope_mismatch', '可视化配置归属与当前任务不匹配', 403)
        if detail.get('visualization_id') != vid or detail.get('revision') != rev:
            raise ReportError('visualization_revision_mismatch', '可视化修订与选择不一致', 409)
        associated = {str(j) for j in (detail.get('source_job_ids') or []) if j}
        if job.run_id and associated and job.run_id not in associated:
            raise ReportError('visualization_job_mismatch', '该可视化不属于当前选择的作业', 403)

        operation = await self._existing_export(actor, credentials, source, kind)
        target_fmt = operation['format']
        export_id = str(operation['export_id'])
        files = [f for f in (operation.get('files') or []) if isinstance(f, dict)]
        origin = {
            **provenance,
            'provider': 'control_vis_relay',
            'visualization_id': vid,
            'revision': rev,
            'export_id': export_id,
            'export_format': target_fmt,
        }

        if target_fmt == 'scene3d':
            manifest_entry = next((f for f in files if f.get('name') == 'scene.json'), None)
            if manifest_entry is None:
                raise ReportError('visualization_export_empty', '三维导出清单缺少 scene.json', 502)
            raw_manifest = await self._download_verified(actor, credentials, vid, export_id, manifest_entry)
            try:
                scene_manifest = json.loads(raw_manifest.decode('utf-8'))
            except (UnicodeDecodeError, ValueError) as error:
                raise ReportError('visualization_export_invalid', '三维场景清单 JSON 无效', 502) from error
            if scene_manifest.get('schema') != 1 or not isinstance(scene_manifest.get('objects'), list) or not scene_manifest['objects']:
                raise ReportError('visualization_export_invalid', '三维场景清单结构不完整', 502)
            raw_cam = scene_manifest.get('camera')
            if isinstance(raw_cam, dict):
                clean_cam = {k: raw_cam[k] for k in ('position', 'focal_point', 'view_up', 'parallel_projection', 'parallel_scale') if k in raw_cam and raw_cam[k] is not None}
                if clean_cam.get('parallel_scale') is not None and float(clean_cam['parallel_scale']) <= 0:
                    clean_cam.pop('parallel_scale', None)
                scene_manifest = {**scene_manifest, 'camera': clean_cam} if {'position', 'focal_point', 'view_up'} <= clean_cam.keys() else {k: v for k, v in scene_manifest.items() if k != 'camera'}
            by_name = {str(f.get('name')): f for f in files}
            stored_files = []
            for obj in scene_manifest['objects']:
                fname = str(obj.get('file') or '')
                if fname not in by_name:
                    raise ReportError('visualization_export_empty', f'三维导出缺少网格文件：{fname}', 502)
                vtp_bytes = await self._download_verified(actor, credentials, vid, export_id, by_name[fname])
                stored = self.blobs.put(vtp_bytes)
                stored_files.append({'name': fname, 'media_type': 'application/octet-stream', **stored})
            return {'kind': 'scene3d', 'scene': scene_manifest, 'configuration': detail, 'files': stored_files}, origin

        if target_fmt in {'mp4', 'webm'}:
            video_entry = next((f for f in files if PurePosixPath(str(f.get('name', ''))).suffix.lower() in {'.mp4', '.webm'}), None)
            if video_entry is None:
                raise ReportError('visualization_export_empty', '成功输出中没有视频文件', 502)
            raw = await self._download_verified(actor, credentials, vid, export_id, video_entry)
            details, cover = await asyncio.to_thread(probe_video, raw, self.blobs.pending)
            media_type = details['media_type']
            suffix = mimetypes.guess_extension(media_type) or PurePosixPath(str(video_entry['name'])).suffix or '.mp4'
            stored = self.blobs.put(raw)
            return {
                'kind': 'video',
                'metadata': details,
                'poster': 'poster.png',
                'configuration': detail,
                'files': [
                    {'name': 'media' + suffix, 'media_type': media_type, **stored},
                    {'name': 'poster.png', 'media_type': 'image/png', **self.blobs.put(cover)},
                ],
            }, origin

        if target_fmt == 'csv':
            csv_entry = next((f for f in files if str(f.get('name', '')).lower().endswith('.csv')), None)
            if csv_entry is None:
                raise ReportError('visualization_export_empty', '成功输出中没有 CSV 表格文件', 502)
            raw = await self._download_verified(actor, credentials, vid, export_id, csv_entry)
            rows = list(csv.reader(io.StringIO(raw.decode('utf-8', errors='replace'))))
            if not rows:
                raise ReportError('visualization_export_empty', '导出的 CSV 表格为空', 502)
            return {
                'kind': 'table',
                'columns': rows[0],
                'rows': rows[1:],
                'total_rows': max(0, len(rows) - 1),
                'parsed': True,
                'configuration': detail,
            }, origin

        png_entries = sorted(
            [f for f in files if str(f.get('name', '')).lower().endswith('.png')],
            key=lambda item: str(item.get('name', '')),
        )
        if not png_entries:
            raise ReportError('visualization_export_empty', '成功输出中没有 PNG 图片', 502)

        if target_fmt == 'png_sequence':
            if source.step is not None and 0 <= source.step < len(png_entries):
                selected_entries = [png_entries[source.step]]
            else:
                selected_entries = png_entries[:MAX_SEQUENCE_FRAMES]
            stored_frames = []
            for idx, entry in enumerate(selected_entries):
                raw = await self._download_verified(actor, credentials, vid, export_id, entry)
                cleaned = clean_image(raw)
                stored = self.blobs.put(cleaned)
                stored_frames.append({'name': f'frame_{idx:04d}.png', 'media_type': 'image/png', **stored})
            return {
                'kind': 'visualization',
                'sequence': len(stored_frames) > 1,
                'total_frames': len(png_entries),
                'configuration': detail,
                'files': stored_frames,
                'static': True,
            }, origin

        raw = await self._download_verified(actor, credentials, vid, export_id, png_entries[0])
        cleaned = clean_image(raw)
        stored = self.blobs.put(cleaned)
        return {
            'kind': 'visualization',
            'configuration': detail,
            'files': [{'name': 'visualization.png', 'media_type': 'image/png', **stored}],
            'static': True,
        }, origin
