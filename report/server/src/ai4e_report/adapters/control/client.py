"""以当前用户身份读取Control，服务地址只来自启动配置。"""
import asyncio
import hashlib
from dataclasses import dataclass, field
from urllib.parse import quote
from uuid import uuid4

import httpx

from ...infrastructure.config import Settings
from ...infrastructure.errors import ReportError
from ...infrastructure.http_auth import isolate_bearer
from .delegation import Denied, Grant


@dataclass(frozen=True)
class Credentials:
    """仅在本次请求或在途取数的内存中保存凭据。"""
    cookie: str = field(repr=False)
    csrf: str = field(repr=False)

    grant: Grant | None = field(default=None, repr=False, compare=False)
    nonce: str = field(default='', repr=False)

    @classmethod
    def delegated(cls, grant):
        """独立请求不共享目录、来源或 VIS 上下文缓存。"""
        return cls('', '', grant, uuid4().hex)

    def cache_key(self):
        """委托按请求隔离，原有网页凭据只保留摘要。"""
        return self.nonce if self.grant else hashlib.sha256((self.cookie + '\0' + self.csrf).encode()).hexdigest()

    async def recheck(self):
        """队列消费、长操作和提交前复验原动作、主体与任务。"""
        if self.grant:
            try:
                await self.grant.verify(*self.grant.subject[2:])
            except Denied as exc:
                raise ReportError('delegation_rejected', '委托已失效或权限不足', exc.status) from None

    def headers(self, target='control', url='') -> dict[str, str]:
        """网页沿用会话，委托必须有对应下游独立授权。"""
        if self.grant:
            try:
                return self.grant.headers(target, url)
            except Denied as exc:
                raise ReportError('delegation_downstream', '下游读取授权不可用', exc.status) from None
        return {'cookie': self.cookie, 'x-csrf-token': self.csrf}


@dataclass(frozen=True)
class Actor:
    """从Control验证得到的当前任务权限事实。"""
    user_id: str
    project_id: str
    task_id: str
    can_edit: bool
    archived: bool
    workspace_id: str | None = None
    platform_admin: bool = False
    can_export: bool = True

    def require_edit(self):
        """写权限由服务端事实判定，归档时不可写。"""
        if self.archived or not self.can_edit:
            raise ReportError('report_read_only', '当前任务只允许阅读和导出报告', 403)


def unwrap(value: dict) -> dict:
    """展开Control既有响应外壳，保留没有外壳的资源。"""
    return value['data'] if isinstance(value.get('data'), dict) else value


class ControlClient:
    """把协议失败转换为不泄露内部地址的稳定业务错误。"""

    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        """测试可注入受控HTTP传输，生产禁用环境代理以直连固定Control地址。"""
        self.settings = settings
        self.http = httpx.AsyncClient(base_url=settings.control_url + '/', transport=transport, timeout=httpx.Timeout(45, connect=10), follow_redirects=False, trust_env=False, event_hooks={'request': [isolate_bearer]})
        self._list_checks: dict[tuple[str, str, Credentials], asyncio.Task[Actor]] = {}
        self.monitoring_slots = asyncio.Semaphore(settings.monitoring_concurrency)

    async def close(self):
        """释放所有上游连接，不把凭据持久保存在客户端。"""
        checks = list(self._list_checks.values())
        for pending in checks:
            pending.cancel()
        if checks:
            await asyncio.gather(*checks, return_exceptions=True)
        await self.http.aclose()

    async def get(self, path: str, credentials: Credentials, params: dict | None = None) -> dict:
        """只读取固定Control下的相对路径，不跟随上游跳转。"""
        if not path.startswith('/') or path.startswith('//') or '://' in path:
            raise ReportError('invalid_control_path', '控制服务资源路径无效')
        try:
            response = await self.http.get(path.lstrip('/'), headers=credentials.headers(url=self.http.base_url), params=params)
        except httpx.HTTPError as error:
            raise ReportError('control_unavailable', '控制服务暂时不可用，请稍后重试', 503) from error
        if response.status_code == 401:
            raise ReportError('login_required', '登录已过期，请重新登录后继续', 401)
        if response.status_code == 403:
            raise ReportError('task_access_denied', '控制服务拒绝当前任务访问', 403)
        if response.status_code == 404:
            raise ReportError('control_resource_not_found', '控制服务未找到该资源', 404)
        if response.status_code == 409:
            try:
                detail = response.json()
            except ValueError:
                detail = None
            if isinstance(detail, dict) and detail.get('code') == 'foundry_compute_target_mismatch':
                raise ReportError('foundry_compute_target_mismatch', '原计算环境不可访问，当前仅保留作业记录', 409)
        if response.status_code in {429, 503}:
            raise ReportError('control_busy', '控制服务繁忙，请稍后重试', response.status_code)
        if not response.is_success:
            raise ReportError('control_protocol_error', '控制服务返回了不能使用的响应', 502)
        try:
            result = response.json()
        except ValueError as error:
            raise ReportError('control_protocol_error', '控制服务返回了无效的数据', 502) from error
        if not isinstance(result, dict):
            raise ReportError('control_protocol_error', '控制服务返回了无效的数据', 502)
        return result

    async def verify_list(self, project_id: str, task_id: str, credentials: Credentials) -> Actor:
        """列表和筛选条件只合并同一凭据、同一任务尚未完成的校验，结果不缓存。"""
        key = (project_id, task_id, credentials)
        pending = self._list_checks.get(key)
        if pending is None or pending.done():
            pending = asyncio.create_task(self.verify(project_id, task_id, credentials))
            self._list_checks[key] = pending

            def discard(completed):
                if self._list_checks.get(key) is completed:
                    del self._list_checks[key]
                if not completed.cancelled():
                    completed.exception()  # 取消所有请求时也消费失败，仍原样传递给等待者。

            pending.add_done_callback(discard)
        return await asyncio.shield(pending)

    async def verify(self, project_id: str, task_id: str, credentials: Credentials) -> Actor:
        """每次访问核验账户、项目及任务归属，不使用浏览器角色。"""
        project_path = '/foundry/projects/' + quote(project_id, safe='')
        values = await asyncio.gather(
            self.get('/account/profile', credentials),
            self.get(project_path, credentials),
            self.get(project_path + '/tasks/' + quote(task_id, safe=''), credentials),
        )
        profile, project, task = map(unwrap, values)
        if not profile.get('id') or project.get('id') != project_id or task.get('project_id') != project_id or task.get('task_id') != task_id:
            raise ReportError('control_scope_mismatch', '控制服务返回的任务范围不匹配', 403)
        for resource in (project, task):
            if resource.get('capabilities', {}).get('view', {}).get('allowed') is not True:
                raise ReportError('task_access_denied', '当前成员无权阅读该任务', 403)
        archived = any(resource.get('effective_state', resource.get('state')) == 'archived' for resource in (project, task))
        return Actor(str(profile['id']), project_id, task_id, task.get('capabilities', {}).get('edit', {}).get('allowed') is True, archived, project.get('workspace_id'), profile.get('platform_role') == 'admin')

    async def bytes(self, path, credentials, *, params=None, limit=20 * 1024 * 1024):
        """受控原图读取，逐块核对预算，不跟随重定向或输出底层异常。"""
        if not path.startswith('/') or path.startswith('//') or '://' in path:
            raise ReportError('invalid_control_path', '控制服务资源路径无效')
        try:
            async with self.http.stream('GET', path.lstrip('/'), headers=credentials.headers(url=self.http.base_url), params=params) as response:
                if response.status_code == 401:
                    raise ReportError('login_required', '登录已过期，请重新登录后继续', 401)
                if response.status_code == 403:
                    raise ReportError('task_access_denied', '控制服务拒绝当前素材访问', 403)
                if not response.is_success:
                    raise ReportError('control_material_unreadable', '控制服务暂不能读取此素材', 502)
                chunks, size = [], 0
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
                    if size > limit:
                        raise ReportError('material_too_large', '素材超过允许读取的大小', 413)
                    chunks.append(chunk)
                return b''.join(chunks)
        except httpx.HTTPError as error:
            raise ReportError('control_unavailable', '控制服务暂时不可用，请稍后重试', 503) from error
