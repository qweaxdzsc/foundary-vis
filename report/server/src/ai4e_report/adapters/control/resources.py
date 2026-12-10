"""读取任务作业、固定编译结果和环境，不以当前版本替代运行事实。"""
import asyncio
from urllib.parse import quote

from ...contracts import Job
from ...infrastructure.errors import ReportError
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
    """科学运行事实适配；调用方通过公开对象取数。"""

    def __init__(self, client: ControlClient):
        """复用固定HTTP客户端，不持有用户身份。"""
        self.client = client
        self.slots = asyncio.Semaphore(4)

    async def jobs(self, actor: Actor, credentials: Credentials) -> dict:
        """无MLflow记录的作业也来自版本作业列表，不会漏掉。"""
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
            return {'version_id': identity, 'name': version.get('name', identity), 'revision': version.get('revision', 1), 'jobs': items, 'truncated': len(items) >= 100}

        rows = await asyncio.gather(*(read_version(version) for version in versions))
        return {'versions': rows, 'truncated': any(row['truncated'] for row in rows), 'reason': '单个版本的现有作业接口最多返回100项；已达到上限的版本不能保证目录完整' if any(row['truncated'] for row in rows) else None}

    async def run(self, actor: Actor, job: Job, credentials: Credentials) -> dict:
        """核验作业与任务版本一致，不能相信浏览器给的编译ID。"""
        result = unwrap(await self.client.get(run_path(actor, job), credentials))
        if result.get('id') != job.run_id or result.get('project_id') != actor.project_id or result.get('task_id') != actor.task_id or result.get('version_id') != job.version_id:
            raise ReportError('control_scope_mismatch', '作业不属于当前任务和版本', 403)
        return result

    async def compilation(self, actor: Actor, job: Job, credentials: Credentials) -> dict:
        """取运行绑定的编译；未运行版本只读显式固定的历史修订。"""
        if job.run_id:
            run = await self.run(actor, job, credentials)
            identity = run.get('compilation_id')
            if not identity:
                raise ReportError('compilation_unavailable', '该作业没有可读取的编译记录', 409)
            result = unwrap(await self.client.get(version_path(actor, job.version_id) + '/compilations/' + quote(identity, safe=''), credentials))
            if result.get('id') != identity:
                raise ReportError('control_scope_mismatch', '编译结果身份不匹配', 502)
        else:
            result = unwrap(await self.client.get(version_path(actor, job.version_id) + '/revisions/' + str(job.revision), credentials))
        if result.get('project_id') != actor.project_id or result.get('task_id') != actor.task_id or result.get('version_id') != job.version_id:
            raise ReportError('control_scope_mismatch', '编译结果不属于当前任务和版本', 403)
        return result

    async def environment(self, actor: Actor, job: Job, credentials: Credentials) -> dict:
        """保留上游读取状态，部分环境信息不冒充完整环境。"""
        await self.run(actor, job, credentials)
        return await self.client.get(run_path(actor, job) + '/details', credentials, {'section': 'environment'})
