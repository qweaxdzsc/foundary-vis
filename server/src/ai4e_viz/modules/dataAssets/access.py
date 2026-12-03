"""宿主访问应用门面：验证已有账户授权，只维护VIS上下文与存储作用域。"""
import hashlib
import json
import os
import time
from pathlib import Path
from urllib.parse import quote, urlsplit
import httpx
from .repository import get_access_context, save_access_context, source_context_history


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
        profile = await read('/account/profile')
        project = await read('/foundry/projects/'+quote(project_id, safe=''))
        task = await read('/foundry/projects/'+quote(project_id, safe='')+'/tasks/'+quote(task_id, safe=''))
    if not isinstance(profile.get('id'), str) or not profile['id'] or project.get('id') != project_id or task.get('project_id') != project_id or task.get('task_id') != task_id:
        raise AccessDenied(403, 'vis_control_scope_mismatch')
    writable = task.get('capabilities', {}).get('edit', {}).get('allowed') is True
    return {'user_id': profile['id'], 'writable': writable}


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


def task_policy(target):
    """缺少任务目录时返回空来源；已配置的目录仍须通过可信策略校验。"""
    empty = {'scope': target, 'file_roots': {}, 'job_results': []}
    path = os.getenv('AI4E_VIS_ACCESS_POLICY')
    if not path:
        return empty
    try:
        policy = json.loads(Path(path).read_text())
        selected = next((row for row in policy['tasks'] if all(row.get(k) == v for k, v in target.items())), None)
        if selected is None:
            return empty
        from .serverFiles import normalize_file_roots
        from .jobResults import job_results
        roots = normalize_file_roots(selected.get('file_roots', {}))
        result = {'scope': target, 'file_roots': roots, 'job_results': selected.get('job_results', []) if roots else []}
        job_results(result)
        return result
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise AccessDenied(503, 'vis_task_policy_invalid') from exc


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
        """装配上下文登记，不持有用户凭据。"""
        self.runtime = runtime

    async def grant(self, body, headers):
        """首次生成身份；显式切任务只扩充当前用户已验证的来源范围，保留场景。"""
        if not access_enabled():
            raise AccessDenied(503, 'vis_control_not_configured')
        identity = await verify_control(headers, body.project_id, body.task_id)
        previous = await authorize_context(body.context_id, headers) if body.context_id else None
        if previous and previous['user_id'] != identity['user_id']:
            raise AccessDenied(403, 'vis_context_user_mismatch')
        recovered = await self._recover_bindings(body, identity, headers) if not previous else None
        with self.runtime.sessions.lock:
            if previous:
                active_access_context(body.context_id)
            return self._grant_verified(body, identity, previous, recovered)

    async def _recover_bindings(self, body, identity, headers):
        """新context恢复可信来源映射，场景仍为空；每个原任务和原路径重新授权。"""
        from .application import resolve_data_asset_file
        from .serverFiles import EXAMPLES
        target = {'project_id': body.project_id, 'task_id': body.task_id}
        key = hashlib.sha256(json.dumps([identity['user_id'], body.project_id, body.task_id]).encode()).hexdigest()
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
                # 显式包案例和本人上传使用各自门面；不能借上传ID恢复其他人的路径。
                allowed = allowed or any(path == Path(value[1]).resolve() for value in EXAMPLES.values())
                if not allowed:
                    try:
                        _, uploaded = resolve_data_asset_file(binding['ref']['asset_id'], owner=identity['user_id'])
                        uploaded = Path(uploaded).resolve()
                        allowed = path == uploaded or (uploaded.is_dir() and path.is_relative_to(uploaded))
                    except (KeyError, ValueError, PermissionError, FileNotFoundError):
                        pass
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
        # 宿主只能采用任务级策略；缺省空清单不能继承独立站的全局目录。
        policy = task_policy(target)
        context = {**(self.runtime.context(body.context_id) if previous else {}),
                   'username': identity['user_id'], 'user_id': identity['user_id'],
                   'scope': {**target, 'root': str(Path(root)/key/'visualizations'), 'scope_id': key, 'writable': identity['writable']},
                   'file_roots': policy['file_roots'], 'job_results': policy['job_results']}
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
        value = await authorize_context(context_id, headers)
        self.revoke_trusted(context_id)

    def revoke_trusted(self, context_id):
        """可信控制通道回收指定授权；可处理已到期或已失去项目权限的记录。"""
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
