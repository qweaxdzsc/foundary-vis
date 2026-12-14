"""MLflow按逻辑名称合并图像步骤；所有字节仍经Control读取。"""
import base64
import hashlib
from pathlib import PurePosixPath
import re
from urllib.parse import quote, unquote

from ...contracts import SourceRef
from ...infrastructure.errors import ReportError
from ...infrastructure.media import clean_image
from .resources import run_path


class MonitorImages:
    """复用监控目录、并发上限和当前凭据，不创建MLflow直连。"""

    def __init__(self, monitoring, blobs):
        """底层网络能力由已固定地址的Control客户端提供。"""
        self.monitoring, self.blobs = monitoring, blobs

    async def files(self, actor, job, record, credentials):
        """逐层列images目录；目录异常或上限都不能伪装成完整清单。"""
        root = run_path(actor, job) + '/monitoring/' + quote(record['id'], safe='')
        pending, seen, rows = ['images'], set(), []
        while pending:
            path = pending.pop(0)
            if path in seen:
                raise ReportError('image_directory_loop', '监控图像目录重复', 502)
            seen.add(path)
            if len(seen) > 10000:
                raise ReportError('image_directory_limit', '监控图像目录过大，请缩小选择范围', 413)
            try:
                value = await self.monitoring._get(root + '/artifacts', credentials, {'path': path})
            except ReportError as error:
                if error.status == 404 and path == 'images':
                    return root, []
                raise
            for item in value.get('files', []):
                file_path = item.get('path', '')
                SourceRef(kind='monitor-image', path=file_path)
                if not file_path.startswith(path + '/'):
                    raise ReportError('image_directory_mismatch', '监控图像路径不在请求目录中', 502)
                if item.get('is_dir'):
                    pending.append(file_path)
                else:
                    rows.append(item)
        return root, rows

    def parse(self, path):
        """解析MLflow图像文件名；同时兼容新版 + 与旧版 % 分隔符。"""
        match = re.fullmatch(r'images/(.+?)[+%]step[+%](-?\d+)[+%]timestamp[+%](\d+)(?:[+%][^/]*)?\.(?:png|jpg|jpeg|webp)', path, re.I)
        if not match:
            return None
        lower = path.lower()
        return {'key': unquote(match[1]).replace('~', '/'), 'step': int(match[2]), 'timestamp': int(match[3]), 'thumbnail': '+compressed.' in lower or '%compressed.' in lower, 'path': path}

    async def catalog(self, actor, job, credentials):
        """多个时间步合并为一项，保留可选步列表和逻辑步骤来源。"""
        listing = await self.monitoring.records(actor, job, credentials)
        latest = {}
        for record in listing['records']:
            path = record.get('call_path') or record.get('name', '')
            if path not in latest or (record.get('attempt', 1), record.get('start_time') or 0) > (latest[path].get('attempt', 1), latest[path].get('start_time') or 0):
                latest[path] = record
        items = []
        for path, record in latest.items():
            _, files = await self.files(actor, job, record, credentials)
            grouped = {}
            for file in files:
                image = self.parse(file['path'])
                if image and not image['thumbnail']:
                    grouped.setdefault(image['key'], set()).add(image['step'])
            for key, steps in grouped.items():
                source = SourceRef(kind='monitor-image', call_path=path, key=key)
                items.append({'id': hashlib.sha256(source.model_dump_json().encode()).hexdigest()[:24], 'name': key, 'type': 'image', 'group': path + '/' + str(PurePosixPath(key).parent), 'source': source.model_dump(exclude_none=True), 'steps': sorted(steps), 'step': max(steps), 'read_state': 'ready'})
        state = listing['state']
        reason_map = {
            'disabled': ('monitoring_disabled', '当前控制服务未启用 MLflow 监控'),
            'unavailable': ('monitoring_unavailable', 'MLflow 监控服务暂不可用，请稍后重试'),
        }
        extra = {'reason_code': reason_map[state][0], 'reason': reason_map[state][1]} if state in reason_map else {}
        return {'items': items, 'state': state, 'truncated': listing['truncated'], **extra}

    async def read(self, actor, job, source, credentials, *, thumbnail=False):
        """每次通过逻辑条件重新解析记录和步骤，不信任浏览器提交文件路径。"""
        record = await self.monitoring.resolve(actor, job, source, credentials)
        root, files = await self.files(actor, job, record, credentials)
        candidates = [value for file in files if (value := self.parse(file['path'])) and value['key'] == source.key]
        if not candidates:
            raise ReportError('image_not_available', '此作业没有该监控图像', 404)
        step = source.step if source.step is not None else max(value['step'] for value in candidates)
        candidates = [value for value in candidates if value['step'] == step and value['thumbnail'] == thumbnail]
        if not candidates and thumbnail:
            return await self.read(actor, job, source, credentials, thumbnail=False)
        if not candidates:
            raise ReportError('image_step_not_available', '此监控图像没有所选步骤', 404)
        image = max(candidates, key=lambda value: value['timestamp'])
        async with self.monitoring.client.monitoring_slots:
            raw = await self.monitoring.client.bytes(root + '/artifact', credentials, params={'path': image['path']})
        return clean_image(raw), {**image, 'tracking_run_id': record['id'], 'call_path': record.get('call_path'), 'attempt': record.get('attempt', 1)}

    async def preview(self, actor, job, source, credentials):
        """缩略图只供目录预览，不保存为报告科学原图。"""
        content, metadata = await self.read(actor, job, source, credentials, thumbnail=True)
        return {'thumbnail': 'data:image/png;base64,' + base64.b64encode(content).decode(), 'step': metadata['step'], 'sampled': True}

    async def collect(self, actor, job, source, credentials, provenance):
        """固化指定步原图和实际来源身份，后续换步生成新快照。"""
        content, metadata = await self.read(actor, job, source, credentials)
        stored = self.blobs.put(content)
        return {'kind': 'image', 'step': metadata['step'], 'files': [{'name': 'monitor.png', 'media_type': 'image/png', **stored}]}, {**provenance, **metadata}
