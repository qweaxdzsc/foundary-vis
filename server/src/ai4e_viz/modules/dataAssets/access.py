"""宿主访问应用门面：验证已有账户授权，只维护VIS上下文与存储作用域。"""
import asyncio
from contextvars import ContextVar
import hashlib
import json
import logging
import os
import re
import time
from pathlib import Path
from urllib.parse import quote, urlsplit
import httpx
from .repository import get_access_context, save_access_context, source_context_history

logger = logging.getLogger(__name__)
TASK_SEGMENT = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,127}')
_VERIFY_CACHE: dict[tuple[str, str, str, str, str], tuple[float, dict]] = {}
_VERIFY_CACHE_MAX = 1024
_BYPASS_VERIFY_CACHE: ContextVar[bool] = ContextVar('vis_bypass_verify_cache', default=False)


def clear_verify_cache():
    """清空Control短期鉴权缓存（主要用于测试隔离）。"""
    _VERIFY_CACHE.clear()


def _verify_cache_ttl():
    """可选的短期正向鉴权缓存秒数；默认0关闭，生产可设3~5秒大幅降低Control回源压力。"""
    try:
        return max(0.0, float(os.getenv('AI4E_VIS_AUTH_CACHE_SECONDS', '0')))
    except ValueError:
        return 0.0


def _evict_auth_cache(base, cookie_hash, csrf_hash):
    """鉴权失败时立即驱逐同一凭据的所有缓存项。"""
    for key in [k for k in _VERIFY_CACHE if k[0] == base and k[1] == cookie_hash and k[2] == csrf_hash]:
        _VERIFY_CACHE.pop(key, None)


class AccessDenied(Exception):
    """保留认证、权限和上游不可用的明确HTTP状态。"""
    def __init__(self, status, code):
        """错误信息不包含Cookie、目录或内部请求响应。"""
        self.status, self.code = status, code
        super().__init__(code)


def access_enabled():
    """独立站保持原授权模式，宿主模式必须显式配置Control验证源。"""
    return bool(os.getenv('AI4E_VIS_CONTROL_URL', '').strip())


async def verify_control(headers, project_id, task_id):
    """通过Control现有只读接口验证Cookie与项目任务权限，不接收客户端角色。"""
    base = os.getenv('AI4E_VIS_CONTROL_URL', '').rstrip('/')
    parsed = urlsplit(base)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.query or parsed.fragment:
        raise AccessDenied(503, 'vis_control_not_configured')
    forwarded = {key: headers[key] for key in ('cookie', 'x-csrf-token') if headers.get(key)}
    if not forwarded.get('cookie') or not forwarded.get('x-csrf-token'):
        raise AccessDenied(401, 'vis_login_required')
    ttl = _verify_cache_ttl()
    cookie_hash = hashlib.sha256(forwarded['cookie'].encode()).hexdigest()
    csrf_hash = hashlib.sha256(forwarded['x-csrf-token'].encode()).hexdigest()
    cache_key = (base, cookie_hash, csrf_hash, project_id, task_id)
    now = time.monotonic()
    if not _BYPASS_VERIFY_CACHE.get() and ttl > 0:
        cached = _VERIFY_CACHE.get(cache_key)
        if cached and cached[0] > now:
            return dict(cached[1])
        if cached:
            _VERIFY_CACHE.pop(cache_key, None)
    async with httpx.AsyncClient(timeout=10, follow_redirects=False, trust_env=False) as client:
        async def read(path):
            """身份失败与服务失败分别处理，绝不回落为默认用户。"""
            try:
                response = await client.get(base+path, headers=forwarded)
            except httpx.HTTPError as exc:
                raise AccessDenied(503, 'vis_control_unavailable') from exc
            if response.status_code in (401, 403, 404):
                raise AccessDenied(401 if response.status_code == 401 else 403, 'vis_control_access_denied')
            if response.status_code != 200:
                raise AccessDenied(503, 'vis_control_unavailable')
            try:
                value = response.json()
            except ValueError as exc:
                raise AccessDenied(503, 'vis_control_invalid_response') from exc
            if not isinstance(value, dict):
                raise AccessDenied(503, 'vis_control_invalid_response')
            return value
        results = await asyncio.gather(
            read('/account/profile'),
            read('/foundry/projects/'+quote(project_id, safe='')),
            read('/foundry/projects/'+quote(project_id, safe='')+'/tasks/'+quote(task_id, safe='')),
            return_exceptions=True,
        )
    errors = [item for item in results if isinstance(item, BaseException)]
    if errors:
        auth_errors = [err for err in errors if isinstance(err, AccessDenied)]
        chosen = next((err for err in auth_errors if err.status == 401), auth_errors[0] if auth_errors else errors[0])
        if isinstance(chosen, AccessDenied) and chosen.status in (401, 403):
            _evict_auth_cache(base, cookie_hash, csrf_hash)
        raise chosen
    profile, project, task = results
    if not isinstance(profile.get('id'), str) or not profile['id'] or project.get('id') != project_id or task.get('project_id') != project_id or task.get('task_id') != task_id:
        raise AccessDenied(403, 'vis_control_scope_mismatch')
    writable = task.get('capabilities', {}).get('edit', {}).get('allowed') is True
    verified = {'user_id': profile['id'], 'writable': writable}
    if ttl > 0:
        if len(_VERIFY_CACHE) >= _VERIFY_CACHE_MAX:
            expired = [k for k, (exp, _) in _VERIFY_CACHE.items() if exp <= now]
            for k in expired:
                _VERIFY_CACHE.pop(k, None)
            if len(_VERIFY_CACHE) >= _VERIFY_CACHE_MAX:
                _VERIFY_CACHE.pop(next(iter(_VERIFY_CACHE)), None)
        _VERIFY_CACHE[cache_key] = (time.monotonic() + ttl, dict(verified))
    return verified


def active_access_context(context_id):
    """每次读取撤销和有效期，不能以内存缓存绕过持久授权。"""
    value = get_access_context(context_id)
    if not value or value.get('revoked') or value['expires_at'] <= time.time():
        raise AccessDenied(403, 'vis_context_expired_or_revoked')
    return value


def remember_context_sources(context):
    """持久保存已成功加载的绑定及其原任务；不复制网格或保存登录凭据。"""
    if context.get('user_id'):
        for binding in context['bindings']:
            binding.setdefault('access_task', dict(context['active_task']))
        save_access_context(context)


def runs_root():
    """作业根与 Compute 同一约定：AI4E_VIS_RUNS_ROOT 优先，否则 AI4E_VIS_WORK_ROOT/runs/id；未配置或非绝对路径为空。"""
    runs = os.getenv('AI4E_VIS_RUNS_ROOT', '').strip()
    work = os.getenv('AI4E_VIS_WORK_ROOT', '').strip()
    value = runs or (str(Path(work)/'runs'/'id') if work else '')
    if not value or not Path(value).is_absolute():
        logger.warning('VIS作业根未配置或不是绝对路径，Studio任务目录一律为空')
        return None
    return Path(value)


def task_policy(target):
    """授权以Control为准，VIS不审批目录：只把 作业根/项目/任务 换算成目录，存在就显示，不存在为空。"""
    empty = {'scope': target, 'file_roots': {}, 'job_root': None}
    root = runs_root()
    # 标识只能是单段名称，拼路径时不能跳出作业根。
    if root is None or not all(isinstance(target[k], str) and TASK_SEGMENT.fullmatch(target[k]) for k in ('project_id', 'task_id')):
        return empty
    task_dir = root/target['project_id']/target['task_id']
    if not task_dir.is_dir():
        return empty
    from .serverFiles import normalize_file_roots
    try:
        roots = normalize_file_roots({'runs': {'name': '作业结果', 'path': str(task_dir)}})
    except ValueError:
        return empty
    return {'scope': target, 'file_roots': roots, 'job_root': 'runs'}


async def authorize_context(context_id, headers):
    """当前用户必须仍能访问场景中所有已授权任务，防止换任务绕过撤权。"""
    value = active_access_context(context_id)
    for target in value['authorized_tasks']:
        identity = await verify_control(headers, target['project_id'], target['task_id'])
        if identity['user_id'] != value['user_id']:
            raise AccessDenied(403, 'vis_context_user_mismatch')
        if target == value['active_task']:
            value['scope']['writable'] = identity['writable']
    return value


class AccessContexts:
    """用现有Runtime登记来源，服务器决定目录和输出路径。"""
    def __init__(self, runtime):
        """装配上下文登记，不持有持久用户凭据。"""
        self.runtime = runtime
        # 仅在内存中记录最近一次通过Control鉴权的请求头，供同会话WS重检在token续期后平滑过渡；撤销即清空。
        self._latest_auth: dict[str, dict[str, str]] = {}
        self._pending_revokes: dict[str, asyncio.Task] = {}

    def remember_verified_auth(self, context_id, headers):
        """记录本上下文最新已通过鉴权的Cookie/CSRF，并取消待执行的401宽限撤销。"""
        if not context_id or not headers:
            return
        self._latest_auth[context_id] = {k: headers[k] for k in ('cookie', 'x-csrf-token') if headers.get(k)}
        pending = self._pending_revokes.pop(context_id, None)
        if pending and not pending.done():
            pending.cancel()

    def latest_auth(self, context_id):
        """读取当前上下文最新已验证的请求头，供长连接重检避开握手旧Cookie。"""
        value = self._latest_auth.get(context_id)
        return dict(value) if value else None

    def schedule_revoke_check(self, context_id, failed_auth, grace_seconds):
        """WS重检401时先断流并留出短暂宽限窗口，允许前端通过refresh-token续期而不误杀VTK进程。"""
        existing = self._pending_revokes.get(context_id)
        if existing and not existing.done():
            return

        async def delayed():
            try:
                await asyncio.sleep(grace_seconds)
                try:
                    active_access_context(context_id)
                except AccessDenied:
                    return
                candidate = self.latest_auth(context_id) or failed_auth
                token = _BYPASS_VERIFY_CACHE.set(True)
                try:
                    await authorize_context(context_id, candidate)
                except AccessDenied as exc:
                    if exc.status in (401, 403):
                        self.revoke_trusted(context_id)
                finally:
                    _BYPASS_VERIFY_CACHE.reset(token)
            finally:
                if self._pending_revokes.get(context_id) is asyncio.current_task():
                    self._pending_revokes.pop(context_id, None)

        self._pending_revokes[context_id] = asyncio.create_task(delayed())

    async def grant(self, body, headers):
        """首次生成身份；显式切任务只扩充当前用户已验证的来源范围，保留场景。"""
        if not access_enabled():
            raise AccessDenied(503, 'vis_control_not_configured')
        token = _BYPASS_VERIFY_CACHE.set(True)
        try:
            identity = await verify_control(headers, body.project_id, body.task_id)
            previous = await authorize_context(body.context_id, headers) if body.context_id else None
            if previous and previous['user_id'] != identity['user_id']:
                raise AccessDenied(403, 'vis_context_user_mismatch')
            recovered = await self._recover_bindings(body, identity, headers) if not previous else None
        finally:
            _BYPASS_VERIFY_CACHE.reset(token)
        with self.runtime.sessions.lock:
            if previous:
                active_access_context(body.context_id)
            granted = self._grant_verified(body, identity, previous, recovered)
        self.remember_verified_auth(granted['context_id'], headers)
        return granted

    async def _recover_bindings(self, body, identity, headers):
        """新context恢复可信来源映射，场景仍为空；每个原任务和原路径重新授权。"""
        from .application import resolve_data_asset_file
        from .serverFiles import CASE_DIR, CASES, EXAMPLES
        from .upload_storage import resolve_task_upload_path
        target = {'project_id': body.project_id, 'task_id': body.task_id}
        key = hashlib.sha256(json.dumps([identity['user_id'], body.project_id, body.task_id]).encode()).hexdigest()
        case_paths = {(CASE_DIR / item['path']).resolve() for item in CASES.values()}
        policies, tasks, bindings = {}, [target], {}
        for record in source_context_history(identity['user_id'], key):
            for binding in record.get('bindings', []):
                task = binding.get('access_task', record['active_task'])
                task_key = (task['project_id'], task['task_id'])
                if task_key not in policies:
                    try:
                        user = await verify_control(headers, *task_key)
                        if user['user_id'] != identity['user_id']:
                            raise AccessDenied(403, 'vis_context_user_mismatch')
                        policies[task_key] = task_policy(task)
                    except AccessDenied as exc:
                        if exc.status != 403:
                            raise
                        policies[task_key] = None
                policy = policies[task_key]
                if policy is None:
                    continue
                path = Path(binding['path']).resolve()
                allowed = any(path.is_relative_to(Path(root['path']).resolve()) for root in policy['file_roots'].values())
                # 显式包案例（含全部 61 个内置小案例）和任务内上传使用各自门面；不能借上传ID恢复其他任务的私人路径。
                allowed = allowed or any(path == Path(value[1]).resolve() for value in EXAMPLES.values()) or path in case_paths
                if not allowed:
                    try:
                        _, uploaded = resolve_data_asset_file(
                            binding['ref']['asset_id'],
                            owner=identity['user_id'],
                            project_id=task['project_id'],
                            task_id=task['task_id'],
                        )
                        uploaded = Path(uploaded).resolve()
                        allowed = path == uploaded or (uploaded.is_dir() and path.is_relative_to(uploaded))
                    except (KeyError, ValueError, PermissionError, FileNotFoundError):
                        oss_key = (binding.get('origin') or {}).get('relative_path') or ''
                        task_up = resolve_task_upload_path(oss_key, project_id=task['project_id'], task_id=task['task_id']) if oss_key else None
                        allowed = task_up is not None and path == task_up.resolve()
                if allowed:
                    bindings[json.dumps(binding['ref'], sort_keys=True)] = binding
                    if task not in tasks:
                        tasks.append(task)
        return {'bindings': list(bindings.values()), 'authorized_tasks': tasks}

    def _grant_verified(self, body, identity, previous, recovered):
        """原子发布目录和任务集合，避免与来源追加或另一次切换互相覆盖。"""
        target = {'project_id': body.project_id, 'task_id': body.task_id}
        root = os.getenv('AI4E_VIS_ACCESS_ROOT')
        if not root or not Path(root).is_absolute():
            raise AccessDenied(503, 'vis_output_scope_not_configured')
        key = hashlib.sha256(json.dumps([identity['user_id'], body.project_id, body.task_id]).encode()).hexdigest()
        # 宿主只用任务目录；不存在时为空，不继承独立站的全局目录。
        policy = task_policy(target)
        context = {**(self.runtime.context(body.context_id) if previous else {}),
                   'username': identity['user_id'], 'user_id': identity['user_id'],
                   'scope': {**target, 'root': str(Path(root)/key/'visualizations'), 'scope_id': key, 'writable': identity['writable']},
                   'file_roots': policy['file_roots'], 'job_root': policy['job_root'], 'job_results': []}
        if not previous:
            context['bindings'] = recovered['bindings']
            summary = self.runtime.register(context)
            context = self.runtime.contexts[summary['context_id']]
        else:
            context['context_id'] = body.context_id
        tasks = self.runtime.context(body.context_id)['authorized_tasks'] if previous else recovered['authorized_tasks']
        context.update(active_task=target, authorized_tasks=tasks if target in tasks else [*tasks, target],
                       expires_at=time.time()+max(60, int(os.getenv('AI4E_VIS_CONTEXT_TTL', '28800'))), revoked=False)
        save_access_context(context)
        if previous:
            # 保持会话引用同一个context对象，不重建VTK或清空已导入来源。
            self.runtime.contexts[body.context_id].update(context)
        return {'context_id': context['context_id'], 'expires_at': context['expires_at'], 'username': identity['user_id'],
                'target': {**target, 'writable': identity['writable'], 'file_sources_configured': bool(policy['file_roots'])}}

    async def revoke(self, context_id, headers):
        """当前拥有者主动释放授权，并回收其所有科学worker。"""
        token = _BYPASS_VERIFY_CACHE.set(True)
        try:
            await authorize_context(context_id, headers)
        finally:
            _BYPASS_VERIFY_CACHE.reset(token)
        self.revoke_trusted(context_id)

    def revoke_trusted(self, context_id):
        """可信控制通道回收指定授权；可处理已到期或已失去项目权限的记录。"""
        self._latest_auth.pop(context_id, None)
        pending = self._pending_revokes.pop(context_id, None)
        if pending and not pending.done():
            try:
                current = asyncio.current_task()
            except RuntimeError:
                current = None
            if pending is not current:
                pending.cancel()
        value = get_access_context(context_id)
        if value:
            value['revoked'] = True
            save_access_context(value)
        for sid, item in list(self.runtime.sessions.items.items()):
            if item['context']['context_id'] == context_id:
                self.runtime.sessions.close(sid, context_id)
        self.runtime.contexts.pop(context_id, None)

    def reap(self):
        """到期或撤销授权不因丢失浏览器心跳而继续占用科学worker。"""
        for sid, item in list(self.runtime.sessions.items.items()):
            context = item['context']
            if context.get('user_id'):
                try:
                    active_access_context(context['context_id'])
                except AccessDenied:
                    self.runtime.sessions.close(sid, context['context_id'])
