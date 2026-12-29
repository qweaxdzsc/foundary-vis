"""读取任务作业、固定编译结果、步骤名称和运行环境，不以当前版本替代运行事实。"""
import asyncio
from urllib.parse import quote

from ...contracts import Job
from ...infrastructure.errors import ReportError
from .run_details import Details, environment, step_attempts
from .client import Actor, ControlClient, Credentials, unwrap


def task_path(actor: Actor) -> str:
    """仅由已核验身份构造任务资源前缀。"""
    return '/foundry/projects/' + quote(actor.project_id, safe='') + '/tasks/' + quote(actor.task_id, safe='')


def version_path(actor: Actor, version: str) -> str:
    """作业和编译路径始终带版本，不假设全局作业URL。"""
    return task_path(actor) + '/versions/' + quote(version, safe='')


def run_path(actor: Actor, job: Job) -> str:
    """没有运行的版本不冒充作业。"""
    if not job.run_id:
        raise ReportError('run_required', '此素材需要选择一次真实运行')
    return version_path(actor, job.version_id) + '/runs/' + quote(job.run_id, safe='')


class ControlResources:
    """科学运行事实适配；隔离 Control 响应字段差异，调用方通过公开对象取数。"""

    def __init__(self, client: ControlClient):
        """复用固定HTTP客户端，不持有用户身份。"""
        self.client = client
        self.slots = asyncio.Semaphore(4)

    async def jobs(self, actor: Actor, credentials: Credentials) -> dict:
        """无MLflow记录的作业也来自版本作业列表，补传真实版本描述字段。"""
        versions = await self.client.get(task_path(actor) + '/versions', credentials, {'state': 'all'})
        versions = versions.get('data', [])
        if not isinstance(versions, list):
            raise ReportError('control_protocol_error', '控制服务版本列表格式无效', 502)

        async def read_version(version):
            """并发有界地取每个版本的现有作业上限，明确返回截断。"""
            identity = version.get('version_id')
            if not identity or version.get('project_id') != actor.project_id or version.get('task_id') != actor.task_id:
                raise ReportError('control_scope_mismatch', '版本目录含不匹配的任务身份', 502)
            async with self.slots:
                result = await self.client.get(version_path(actor, identity) + '/runs', credentials, {'limit': 100})
            items = result.get('data', [])
            if not isinstance(items, list):
                raise ReportError('control_protocol_error', '控制服务作业列表格式无效', 502)
            return {
                'version_id': identity,
                'name': version.get('name', identity),
                'description': version.get('description') or '',
                'revision': version.get('revision', 1),
                'jobs': items,
                'truncated': len(items) >= 100,
            }

        rows = await asyncio.gather(*(read_version(version) for version in versions))
        return {
            'versions': rows,
            'truncated': any(row['truncated'] for row in rows),
            'reason': '单个版本的现有作业接口最多返回100项；已达到上限的版本不能保证目录完整' if any(row['truncated'] for row in rows) else None,
        }

    async def run(self, actor: Actor, job: Job, credentials: Credentials) -> dict:
        """核验作业与任务版本一致，不能相信浏览器给的编译ID。"""
        result = unwrap(await self.client.get(run_path(actor, job), credentials))
        if result.get('id') != job.run_id or result.get('project_id') != actor.project_id or result.get('task_id') != actor.task_id or result.get('version_id') != job.version_id:
            raise ReportError('control_scope_mismatch', '作业不属于当前任务和版本', 403)
        return result

    async def steps(self, actor: Actor, job: Job, credentials: Credentials) -> dict:
        """读取作业步骤并按固定编译画布补齐可读节点名，缺编译时回退 step_id。"""
        run = dict(await self.run(actor, job, credentials))
        raw_steps = run.get('steps') or []
        if run.get('compute_access') == 'active' or (not raw_steps and 'compute_access' not in run):
            try:
                raw_steps = await step_attempts(Details(self.client, run_path(actor, job), credentials), raw_steps)
            except ReportError as error:
                if error.status in {401, 403}:
                    raise
                run['steps_warning'] = error.message
        mappings = {}
        if not isinstance(raw_steps, list) or not raw_steps:
            return run
        node_names: dict[str, str] = {}
        if run.get('compilation_id'):
            try:
                compilation = await self.compilation(actor, job, credentials)
                mappings = {s['step_id']: s.get('node_id') for s in compilation.get('steps',[]) if s.get('step_id')}
                document = compilation.get('document') if isinstance(compilation, dict) else None
                for node in (document.get('nodes') or []) if isinstance(document, dict) else []:
                    if isinstance(node, dict) and node.get('id') and node.get('name'):
                        node_names[str(node['id'])] = str(node['name'])
            except ReportError as error:
                if error.code=='compilation_access_denied':
                    run['steps_warning']='无编译读取权限，仅展示已有运行记录'
                elif error.status in {401, 403}:
                    raise
        enriched = []
        for item in raw_steps:
            if not isinstance(item, dict):
                continue
            node_id = str(item.get('node_id') or '')
            step_name = item.get('name') or node_names.get(node_id or mappings.get(item.get('step_id')) or item.get('step_id')) or item.get('step_id')
            enriched.append({**item, 'name': step_name})
        run['steps'] = enriched
        return run

    async def _revision(self, actor: Actor, job: Job, credentials: Credentials, revision: int) -> dict:
        """显式请求 v2 文档，并核对固定修订，绝不读取当前草稿。"""
        path = version_path(actor, job.version_id) + '/revisions/' + str(revision)
        result = unwrap(await self.client.get(path, credentials, {'document_schema': 'foundry.workflow/v2'}))
        if (result.get('project_id'), result.get('task_id'), result.get('version_id'), result.get('revision')) != (
            actor.project_id, actor.task_id, job.version_id, revision
        ):
            raise ReportError('control_scope_mismatch', '历史修订与作业不匹配', 403)
        return result

    async def compilation(self, actor: Actor, job: Job, credentials: Credentials, *, include_document=True) -> dict:
        """画布缺失时只补同一次运行的固定修订。YAML 始终取编译记录。"""
        if not job.run_id:
            return await self._revision(actor, job, credentials, job.revision)
        run = await self.run(actor, job, credentials)
        identity = run.get('compilation_id')
        revision = run.get('revision')
        result = {}
        if identity:
            path = version_path(actor, job.version_id) + '/compilations/' + quote(identity, safe='')
            try:
                result = unwrap(await self.client.get(path, credentials))
            except ReportError as error:
                if credentials and credentials.grant and error.code == 'task_access_denied':
                    await credentials.recheck()
                    await self.run(actor,job,credentials)
                    raise ReportError('compilation_access_denied','未授权读取本次作业的编译内容',403) from error
                if error.status != 404 or not include_document:
                    raise
            else:
                if result.get('id') != identity or (revision and result.get('revision') != revision):
                    raise ReportError('control_scope_mismatch', '编译结果身份或修订不匹配', 502)
                if (result.get('project_id'), result.get('task_id'), result.get('version_id')) != (
                    actor.project_id, actor.task_id, job.version_id
                ):
                    raise ReportError('control_scope_mismatch', '编译结果不属于当前任务和版本', 403)

        document = result.get('document')
        if include_document and isinstance(revision, int) and not (isinstance(document, dict) and document.get('nodes')):
            try:
                fixed = await self._revision(actor, job, credentials, revision)
            except ReportError as error:
                if error.status != 404 or not result:
                    raise
            else:
                if not result or (fixed.get('document') or {}).get('nodes'):
                    result = {**(result or fixed), 'document': fixed.get('document'), 'document_source': 'revision'}
        if not result:
            raise ReportError('compilation_unavailable', '该作业没有可读取的编译记录', 409)
        doc = result.get('document') or {}
        if include_document and doc.get('schema_version'):
            nodes = doc.get('nodes', [])
            ids = {item.get('id') for item in nodes if isinstance(item, dict)}
            if (None in ids or len(ids) != len(nodes)
                    or any(not isinstance(item.get('parameters',{}),dict) for item in nodes)
                    or any(edge.get('source') not in ids or edge.get('target') not in ids for edge in doc.get('edges',[]))):
                raise ReportError('invalid_workflow', '固定工作流的节点、参数或连线无效', 502)
        return result

    async def environment(self, actor: Actor, job: Job, credentials: Credentials, *, monitoring=None) -> dict:
        """优先读取最新Control环境查询，同时汇总作业执行规格与监控白名单标签，不填造缺失事实。"""
        run = await self.run(actor, job, credentials)
        source_states: dict[str, dict] = {'run': {'state': 'ready'}}
        reader = Details(self.client, run_path(actor, job), credentials)
        details_payload, details_meta, source_states['details'] = await environment(reader, run)

        runtime_tags: dict[str, str] = {}
        if monitoring is not None:
            tag_result = await monitoring.runtime_tags(actor, job, credentials)
            runtime_tags = tag_result.get('tags', {})
            source_states['monitoring'] = {
                key: tag_result[key]
                for key in ('state', 'reason_code', 'reason')
                if key in tag_result and tag_result[key] is not None
            }

        return {
            'execution': run.get('execution'),
            'resolved_execution': run.get('resolved_execution'),
            'compute_origin': run.get('compute_origin'),
            'revision': run.get('revision'),
            'external_refs': run.get('external_refs'),
            'details': details_payload,
            'details_meta': details_meta,
            'runtime_tags': runtime_tags,
            'source_states': source_states,
        }
