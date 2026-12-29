"""任务级监控目录及完整指标历史；抽样永不进入科学快照。"""
import asyncio
import hashlib
import json
import math
import re
from urllib.parse import quote, unquote

from ...contracts import Job, SourceRef
from ...infrastructure.errors import ReportError
from .client import Actor, ControlClient, Credentials
from .resources import run_path, task_path


class ControlMonitoring:
    """所有监控请求共享实例并发槽，单次取数可保存无凭据检查点。"""

    def __init__(self, client: ControlClient):
        """监控不创建第二个HTTP客户端或直连MLflow。"""
        self.client = client

    async def _get(self, path, credentials, params=None):
        """对繁忙做有界退避，不占用并发槽睡眠。"""
        for attempt in range(4):
            try:
                async with self.client.monitoring_slots:
                    return await self.client.get(path, credentials, params)
            except ReportError as error:
                if error.status not in {429, 503} or attempt == 3:
                    raise
                await asyncio.sleep(0.25 * 2 ** attempt)

    async def records(self, actor: Actor, job: Job, credentials: Credentials) -> dict:
        """必须用任务级目录过滤；作业级100条入口会漏掉最后的训练记录。"""
        if not job.run_id or not re.fullmatch(r'[A-Za-z0-9_.:@-]+', job.run_id):
            raise ReportError('run_required', '监控素材需要真实作业')
        result = await self._get(task_path(actor) + '/monitoring', credentials, {'limit': 200, 'filter': "tags.`awf.job_id` = '" + job.run_id + "'"})
        matched = [item for item in result.get('jobs', []) if item.get('id') == job.run_id and item.get('version_id') == job.version_id]
        return {'state': result.get('status', 'unavailable'), 'records': matched[0].get('tracking_runs', []) if matched else [], 'truncated': bool(result.get('truncated'))}

    def _matches(self, record: dict, source: SourceRef) -> bool:
        """同名工况或重试只选明确来源，不把不同运行轨迹混在一起。"""
        path = record.get('call_path') or record.get('name', '')
        if source.call_path is not None and path != source.call_path:
            return False
        if source.step_id is not None and path.split('/')[0] != source.step_id:
            return False
        if source.case is not None and record.get('case') != source.case:
            return False
        if source.attempt != 'latest' and record.get('attempt') != source.attempt:
            return False
        return True

    @staticmethod
    def latest_records(records, *, prefer_batch=False):
        """按步骤和工况分别取最近尝试，确保目录与完整刷新选择相同的跟踪记录。"""
        latest = {}
        for record in records:
            key = (record.get('call_path') or record.get('name', ''), record.get('case'))
            # CAE 的批次和子工况共享 call_path，且 Control 可能不返回 case 字段。
            # 同次尝试优先用含各工况曲线的批次，避免被最后启动的单个工况覆盖。
            # 子工况的监控图片只保存在子运行，图片目录和取图仍按原有时间顺序选择。
            batch = prefer_batch and any(tag.get('key') == 'awf.runtime.cae_role' and tag.get('value') == 'batch'
                        for tag in record.get('tags') or [])
            start = record.get('start_time')
            # 兼容数值时间戳（包括 0）、ISO 时间和缺失时间，避免混合类型直接比较。
            timestamp = (2, start) if isinstance(start, str) and start else (1, start) if isinstance(start, (int, float)) else (0, 0)
            rank = (record.get('attempt', 1), batch, timestamp, record.get('id') or '')
            if key not in latest or rank > latest[key][0]:
                latest[key] = (rank, record)
        return {key: value[1] for key, value in latest.items()}

    async def resolve(self, actor: Actor, job: Job, source: SourceRef, credentials: Credentials) -> dict:
        """通过逻辑条件重新解析本作业记录，快照另存实际记录身份。"""
        catalog = await self.records(actor, job, credentials)
        records = [record for record in catalog['records'] if self._matches(record, source)]
        if source.kind == 'metric':
            records = [record for record in records if any(item.get('key') == source.key for item in record.get('metrics', []))]
        if not records:
            raise ReportError('material_not_available', '该作业没有此项监控素材', 404)
        latest = self.latest_records(records, prefer_batch=source.kind == 'metric')
        if len(latest) > 1:
            raise ReportError('ambiguous_monitor_source', '同名指标来自多个步骤或工况，请明确选择来源', 409)
        return next(iter(latest.values()))

    async def catalog(self, actor: Actor, job: Job, credentials: Credentials) -> dict:
        """只取名称、最后值和来源，不为每项加载全部曲线。"""
        catalog = await self.records(actor, job, credentials)
        items = []
        for (path, case), record in self.latest_records(catalog['records'], prefer_batch=True).items():
            tags = {item['key']: item['value'] for item in record.get('tags', [])}
            for metric in record.get('metrics', []):
                key = metric['key']
                source = SourceRef(kind='metric', call_path=path, case=case, key=key)
                identity = hashlib.sha256(source.model_dump_json().encode()).hexdigest()[:24]
                items.append({'id': identity, 'name': f'{key} · {case}' if case else key, 'group': path + '/' + (key.rsplit('/', 1)[0] if '/' in key else '其他指标'), 'type': 'metric-curve', 'last_value': metric.get('value'), 'step': metric.get('step'), **({'points_count': metric.get('points_count') or metric.get('count')} if (metric.get('points_count') or metric.get('count')) is not None else {}), 'unit': tags.get('unit.' + key), 'source': source.model_dump(exclude_none=True), 'read_state': 'ready'})
        state = catalog['state']
        reason_map = {
            'disabled': ('monitoring_disabled', '当前控制服务未启用 MLflow 监控'),
            'unavailable': ('monitoring_unavailable', 'MLflow 监控服务暂不可用，请稍后重试'),
        }
        extra = {'reason_code': reason_map[state][0], 'reason': reason_map[state][1]} if state in reason_map else {}
        return {'items': items, 'state': state, 'truncated': catalog['truncated'], **extra}

    async def runtime_tags(self, actor: Actor, job: Job, credentials: Credentials) -> dict:
        """从任务监控记录提取 Control 白名单透传的运行时/资源/实例标签，禁用或不可用时如实降级。"""
        prefixes = ('awf.runtime.', 'awf.resource.', 'awf.instance.')
        keep_keys = {'awf.monitor_protocol', 'awf.call_path', 'awf.experiment_name'}
        try:
            catalog = await self.records(actor, job, credentials)
        except ReportError as error:
            if error.status in {401, 403}:
                raise
            return {'state': 'unavailable', 'tags': {}, 'reason_code': error.code, 'reason': error.message}
        state = catalog['state']
        if state != 'ready':
            reason = '当前控制服务未启用 MLflow 监控' if state == 'disabled' else 'MLflow 监控服务暂不可用'
            return {'state': state, 'tags': {}, 'reason_code': 'monitoring_' + state, 'reason': reason}
        tags: dict[str, str] = {}
        for record in catalog['records']:
            for item in record.get('tags', []):
                key = str(item.get('key') or '')
                if key in keep_keys or key.startswith(prefixes):
                    tags[key] = str(item.get('value') or '')
        return {'state': 'ready', 'tags': tags}

    async def preview(self, actor, job, source, credentials):
        """预览只加载抽样，返回明确标记防止被当成完整历史。"""
        record = await self.resolve(actor, job, source, credentials)
        path = run_path(actor, job) + '/monitoring/' + quote(record['id'], safe='') + '/metric-samples'
        result = await self._get(path, credentials, {'key': source.key, 'max_results': 320})
        return {'sampled': True, 'points': result.get('metrics', [])}

    async def history(self, actor, job, source, credentials, checkpoint):
        """逐页取完原始点；每页提交检查点后才前进游标。"""
        record = await self.resolve(actor, job, source, credentials)
        path = run_path(actor, job) + '/monitoring/' + quote(record['id'], safe='') + '/metric-history'
        # 一个逻辑来源在续取期间必须保持同一实际记录，不能自动换到新的尝试。
        cache_key = hashlib.sha256(source.model_dump_json().encode()).hexdigest()
        saved = checkpoint.load(cache_key) or {'record_id': record['id'], 'pages': [], 'next': None, 'complete': False}
        if saved['record_id'] != record['id']:
            raise ReportError('monitor_source_changed', '重试来源已改变，请重新开始固化', 409)
        pages = saved['pages']
        token = saved['next']
        seen = set(saved.get('seen', []))
        while not saved['complete']:
            params = {'key': source.key, 'max_results': 1000}
            if token:
                params['page_token'] = token
            result = await self._get(path, credentials, params)
            points = result.get('metrics')
            if not isinstance(points, list):
                raise ReportError('monitor_protocol_error', '指标分页响应不完整', 502)
            next_token = result.get('next_page_token') or None
            if next_token and (next_token == token or next_token in seen):
                raise ReportError('monitor_cursor_loop', '指标分页游标重复，未将部分结果当作完整数据', 502)
            pages.append(points)
            if token:
                seen.add(token)
            saved = {'record_id': record['id'], 'pages': pages, 'next': next_token, 'seen': list(seen), 'complete': next_token is None}
            checkpoint.save(cache_key, saved, progress={'pages': len(pages), 'points': sum(len(page) for page in pages)})
            token = next_token
        tags = {item['key']: item['value'] for item in record.get('tags', [])}
        return {'key': source.key, 'points': [point for page in pages for point in page], 'unit': tags.get('unit.' + str(source.key)), 'axis': tags.get('awf.metric_axis.' + str(source.key), 'step'), 'tracking_run_id': record['id'], 'call_path': record.get('call_path') or source.call_path, 'case': record.get('case') or source.case, 'attempt': record.get('attempt', 1), 'complete': True}
