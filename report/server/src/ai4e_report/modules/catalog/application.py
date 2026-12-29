"""分别列目录、预览和收集，来源失败不拖垮其他素材。"""
import asyncio
import hashlib
import json

from ...adapters.control.resources import ControlResources
from ...adapters.control.monitoring import ControlMonitoring
from ...adapters.control.images import MonitorImages
from ...contracts import Job, SourceRef
from ...infrastructure.errors import ReportError
from ...infrastructure.redaction import redact_yaml
from ...infrastructure.cache import CatalogCache
from .metrics import evaluation_metrics


class CatalogService:
    """统一素材门面，对外不暴露底层临时提供方身份。"""

    def __init__(self, control, blobs, artifacts=None, visualizations=None):
        """分别装配作业产物与可视化提供方，互不冲突，不访问VIS内部类。"""
        self.resources = ControlResources(control)
        self.monitoring = ControlMonitoring(control)
        self.images = MonitorImages(self.monitoring, blobs)
        self.blobs = blobs
        self.artifacts = artifacts
        self.visualizations = visualizations if visualizations is not None else artifacts
        self.cache = CatalogCache()
        self.running_ttl = control.settings.running_catalog_ttl

    async def validate_jobs(self, actor, credentials, jobs):
        """文档或模板中的外部作业身份全部由Control核验，不信任浏览器。"""
        async def validate(job):
            """运行只用自身编译身份，未运行版本必须固定历史修订。"""
            async with self.resources.slots:
                if job.run_id:
                    value = await self.resources.run(actor, job, credentials)
                    if job.compilation_id and job.compilation_id != value.get('compilation_id'):
                        raise ReportError('compilation_mismatch', '所选编译记录不属于此作业', 403)
                else:
                    await self.resources.compilation(actor, job, credentials)
        await asyncio.gather(*(validate(job) for job in jobs))

    async def jobs(self, actor, credentials):
        """加载任务所有当前接口可列出的版本作业。"""
        return await self.resources.jobs(actor, credentials)

    async def catalog(self, actor, credentials, job, source, *, refresh=False):
        """缓存前仍核验作业；运行中15秒，已结束长缓存且可手动刷新。"""
        run = await self.resources.run(actor, job, credentials)
        key = self.cache.key(actor, credentials, job, 'catalog:' + source)
        if refresh:
            self.cache.remove(key)
            kind = {'metrics': 'metric', 'images': 'monitor-image', 'visualizations': 'visualization', 'artifacts': 'artifact'}.get(source)
            if kind:
                self.cache.remove_previews(key, kind)
        cached = self.cache.read(key)
        if cached is not None:
            return cached
        value = await self._catalog(actor, credentials, job, source)
        if source=='overview' and credentials and credentials.grant and run.get('compilation_id'):
            try:
                await self.resources.compilation(actor,job,credentials,include_document=False)
            except ReportError as error:
                if error.code != 'compilation_access_denied':
                    raise
                for item in value['items']:
                    if item['source']['kind']=='compilation':
                        item.update(read_state='unavailable',reason=error.message)
                    elif item['type']=='steps':
                        item.update(read_state='partial',reason='仅展示现有的步骤记录')
        if value.get('state') != 'unavailable':
            ttl = self.running_ttl if source == 'visualizations' or run.get('status') not in {'succeeded', 'failed', 'canceled', 'completed'} else 3600
            self.cache.write(key, value, ttl)
        return value

    async def _catalog(self, actor, credentials, job, source):
        """调用方独立请求各来源；授权失败不包装成空列表。"""
        try:
            if source == 'metrics':
                return await self.monitoring.catalog(actor, job, credentials)
            if source == 'images':
                return await self.images.catalog(actor, job, credentials)
            if source == 'overview':
                return {'state': 'ready', 'items': [{'id': kind, 'name': name, 'type': kind, 'source': {'kind': ref}, 'read_state': 'ready'} for kind, name, ref in [('job-info', '作业信息', 'run'), ('key-metrics', '关键指标', 'run'), ('steps', '步骤与用时', 'run'), ('environment', '运行环境', 'environment'), ('workflow-canvas', '工作流画布', 'compilation'), ('parameters', '参数表', 'compilation'), ('yaml', 'YAML原文', 'compilation')]], 'truncated': False}
            if source == 'visualizations' and self.visualizations:
                return await self.visualizations.catalog(actor, credentials, job, source)
            if source in {'artifacts', 'images'} and self.artifacts:
                return await self.artifacts.catalog(actor, credentials, job, source)
            raise ReportError('source_not_available', '此来源尚未提供可读取的接口', 503)
        except ReportError as error:
            if error.status in {401, 403} or (error.status == 503 and credentials and credentials.grant):
                raise
            return {'state': 'unavailable', 'items': [], 'truncated': False, 'reason_code': error.code, 'reason': error.message}

    async def preview(self, actor, credentials, job, source):
        """预览不建立快照，也不写入报告。"""
        run = await self.resources.run(actor, job, credentials)
        key = self.cache.key(actor, credentials, job, f'preview:{source.kind}:' + source.model_dump_json())
        value = self.cache.read(key)
        if value is not None:
            return value
        value = await self._preview(actor, credentials, job, source)
        self.cache.write(key, value, 3600 if run.get('status') in {'succeeded', 'failed', 'canceled', 'completed'} else self.running_ttl)
        return value

    async def _preview(self, actor, credentials, job, source):
        """只加载这一屏明确选择的抽样或缩略图。"""
        if source.kind == 'metric':
            return await self.monitoring.preview(actor, job, source, credentials)
        if source.kind == 'monitor-image':
            return await self.images.preview(actor, job, source, credentials)
        if source.kind == 'visualization' and self.visualizations:
            return await self.visualizations.preview(actor, credentials, job, source)
        if self.artifacts:
            return await self.artifacts.preview(actor, credentials, job, source)
        raise ReportError('preview_not_available', '此素材暂不能预览', 503)

    async def collect(self, actor, credentials, payload, checkpoint):
        """完整收集后交给快照模块脱敏提交，不在此写快照表。"""
        job = Job.model_validate(payload['job'])
        sources = [SourceRef.model_validate(value) for value in payload['sources']]
        kind = payload['kind']
        if not job.run_id and kind not in {'workflow-canvas', 'parameters', 'yaml'}:
            raise ReportError('run_required', '此素材需要选择一次真实运行')
        run = await self.resources.run(actor, job, credentials) if job.run_id else None
        provenance = {'version_id': job.version_id, 'run_id': job.run_id, 'job_name': job.display_name, 'status': run.get('status') if run else None, 'sources': payload['sources'], 'provider': 'control'}
        if kind == 'job-info':
            return {'kind': kind, 'run': run}, provenance
        if kind == 'steps':
            step_run = await self.resources.steps(actor, job, credentials)
            data = {'kind': kind, 'run': step_run}
            # 监控记录可能并行、跨日期，不能替代步骤或用于计算作业总耗时。
            if not step_run.get('steps'):
                try:
                    catalog = await self.monitoring.records(actor, job, credentials)
                except ReportError as error:
                    if error.status in {401, 403} or (error.status == 503 and credentials and credentials.grant):
                        raise
                    data['monitoring_state'] = 'unavailable'
                else:
                    data['monitoring_state'] = 'truncated' if catalog['truncated'] else catalog['state']
                    if data['monitoring_state'] == 'ready':
                        fields = ('name', 'call_path', 'status', 'start_time', 'end_time')
                        data['tracking_runs'] = [{key: item.get(key) for key in fields} for item in catalog['records']]
            if not step_run.get('steps') or step_run.get('steps_warning'):
                provenance['missing_input'] = 'steps'
            return data, provenance
        if kind in {'workflow-canvas', 'parameters', 'yaml'}:
            compilation = await self.resources.compilation(actor, job, credentials, include_document=kind != 'yaml')
            compilation = dict(compilation)
            text = compilation.pop('awf_yaml', None)
            if kind == 'yaml':
                compilation.pop('document', None)
            # 画布右侧的 YAML 与原文元素共用同一次编译的摘要校验和脱敏逻辑。
            if kind in {'yaml', 'workflow-canvas'}:
                state, safe = 'missing', ''
                if isinstance(text, str) and text.strip():
                    digest = compilation.get('yaml_sha256')
                    if not digest:
                        state = 'unverified'
                    elif hashlib.sha256(text.encode()).hexdigest() != digest:
                        state = 'mismatch'
                    else:
                        safe = redact_yaml(text)
                        state = 'verified'
                        if safe.startswith('[原文无法安全解析') or safe.strip() == 'null\n...':
                            state, safe = 'invalid', ''
                compilation.update(awf_yaml=safe, yaml_state=state)
                provenance.update(yaml_state=state, redacted=bool(safe))
            provenance.update({'compilation_id': compilation.get('id'), 'revision': compilation.get('revision')})
            if compilation.get('document_source') == 'revision' or not job.run_id:
                provenance['document_source'] = 'revision'
            document = compilation.get('document')
            has_nodes = isinstance(document, dict) and bool(document.get('nodes'))
            if not (compilation.get('awf_yaml') if kind == 'yaml' else has_nodes):
                provenance['missing_input'] = 'yaml' if kind == 'yaml' else 'nodes'
            return {'kind': kind, 'compilation': compilation}, provenance
        if kind == 'environment':
            env = await self.resources.environment(actor, job, credentials, monitoring=self.monitoring)
            if env['source_states']['details']['state'] != 'ready':
                provenance['missing_input'] = 'environment'
            return {'kind': kind, 'environment': env}, provenance
        if kind == 'key-metrics':
            try:
                records = await self.monitoring.records(actor, job, credentials)
            except ReportError as error:
                if error.status in {401, 403} or (error.status == 503 and credentials and credentials.grant):
                    raise
                records = {'state': 'unavailable', 'records': [], 'truncated': False, 'reason_code': error.code, 'reason': error.message}
            if records['truncated']:
                raise ReportError('monitor_directory_incomplete', '监控目录被截断，不能固化为完整关键指标', 409)
            values, latest = [], {}
            states = {'monitoring': {key: records[key] for key in ['state', 'reason_code', 'reason'] if key in records}}
            for record in records['records']:
                key = (record.get('call_path') or record.get('name'), record.get('case'))
                if key not in latest or (record.get('attempt', 1), str(record.get('start_time') or '')) > (latest[key].get('attempt', 1), str(latest[key].get('start_time') or '')):
                    latest[key] = record
            for record in latest.values():
                tags = {item['key']: item['value'] for item in record.get('tags', [])}
                values.extend({'key': metric['key'], 'value': metric.get('value'), 'step': metric.get('step'), 'call_path': record.get('call_path'), 'case': record.get('case'), 'unit': tags.get('unit.' + metric['key']), 'source': 'monitoring', 'tracking_run_id': record['id']} for metric in record.get('metrics', []))
            if self.artifacts:
                try:
                    artifacts = await self.artifacts.catalog(actor, credentials, job, 'artifacts')
                except ReportError as error:
                    if error.status in {401, 403} or (error.status == 503 and credentials and credentials.grant):
                        raise
                    artifacts = {'state': 'unavailable', 'reason_code': error.code, 'items': []}
                states['evaluation_artifacts'] = {key: artifacts[key] for key in ['state', 'reason', 'reason_code'] if key in artifacts}
                if artifacts.get('truncated'):
                    raise ReportError('artifact_directory_incomplete', '评估产物目录被截断，不能固化为完整关键指标', 409)
                for item in artifacts.get('items', []):
                    source = SourceRef.model_validate(item['source'])
                    if source.path and source.path.rsplit('/', 1)[-1] == 'metrics.json':
                        data, origin = await self.artifacts.collect(actor, credentials, job, 'table', [source], checkpoint, provenance)
                        if data.get('kind') != 'json-result':
                            raise ReportError('evaluation_metrics_invalid', '评估metrics.json不是完整JSON对象', 422)
                        values.extend({**metric, 'call_path': source.step_id, 'path': source.path, 'source': 'evaluation_artifact', 'provider': origin.get('provider')} for metric in evaluation_metrics(data['value']))
            if all(state.get('state') == 'unavailable' for state in states.values()):
                raise ReportError('metric_sources_unavailable', '关键指标来源均暂不可用，请稍后重试', 503)
            return {'kind': kind, 'metrics': values, 'source_states': states}, provenance
        if kind == 'metric-curve':
            if not sources or any(source.kind != 'metric' for source in sources):
                raise ReportError('metric_sources_required', '曲线必须选择1–8项明确指标')
            series = []
            for source in sources:
                series.append(await self.monitoring.history(actor, job, source, credentials, checkpoint))
            return {'kind': kind, 'series': series}, provenance
        if kind == 'image' and len(sources) == 1 and sources[0].kind == 'monitor-image':
            return await self.images.collect(actor, job, sources[0], credentials, provenance)
        if sources and sources[0].kind in {'visualization', 'geometry'} and self.visualizations:
            return await self.visualizations.collect(actor, credentials, job, kind, sources, checkpoint, provenance)
        if self.artifacts:
            return await self.artifacts.collect(actor, credentials, job, kind, sources, checkpoint, provenance)
        raise ReportError('material_not_supported', '该素材的完整固化能力尚未就绪', 503)
