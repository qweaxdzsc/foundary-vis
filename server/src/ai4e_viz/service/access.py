"""统一HTTP与WebSocket授权适配，不把不透明context当成用户登录凭据。"""
import asyncio
import anyio
import json
import os
import secrets
from contextlib import nullcontext, suppress
from copy import deepcopy
from time import perf_counter
from http.cookies import SimpleCookie
from email.message import Message
from urllib.parse import unquote
from starlette.requests import Request
from .delegated_access import SELECTORS, delegated_headers
from starlette.responses import JSONResponse
from starlette.datastructures import Headers, QueryParams
from ai4e_viz.modules.dataAssets import AccessDenied, access_enabled, authorize_context, request_grant


def authenticated_headers(headers, *, websocket=False):
    """HTTP校验CSRF；浏览器WS从同源Cookie取配对值，严格检查Origin。"""
    result = {key: headers.get(key, '') for key in ('cookie', 'x-csrf-token')}
    cookies = SimpleCookie()
    try:
        cookies.load(result['cookie'])
    except Exception as exc:
        raise AccessDenied(401, 'vis_login_required') from exc
    csrf = cookies.get(os.getenv('AI4E_VIS_CSRF_COOKIE', 'foundry_control_csrf_token'))
    csrf = csrf.value if csrf else ''
    expected = os.getenv('AI4E_VIS_PUBLIC_ORIGIN', '').rstrip('/')
    origin = headers.get('origin', '')
    if origin and (not expected or origin != expected):
        raise AccessDenied(403, 'vis_origin_denied')
    if websocket:
        if not expected or origin != expected:
            raise AccessDenied(403, 'vis_origin_denied')
        result['x-csrf-token'] = csrf
    elif not result['x-csrf-token'] and headers.get('sec-fetch-site') == 'same-origin':
        # 浏览器直接下载不能自带CSRF头，只接受同源Fetch Metadata，不接受跨站导航。
        result['x-csrf-token'] = csrf
    if not csrf or not secrets.compare_digest(csrf.encode(), result['x-csrf-token'].encode()):
        raise AccessDenied(403, 'vis_csrf_required')
    return result


class AccessMiddleware:
    """在全部协议入口统一鉴权，长连接定期重核身份、撤权和过期。"""
    def __init__(self, app):
        """保留标准ASGI调用链，不创建第二个服务。"""
        self.app = app

    async def __call__(self, scope, receive, send):
        """同一context的HTTP授权、路由执行与任务切换共享异步事务边界。"""
        path = self._path(scope)
        if scope['type'] != 'http' or not access_enabled() or not path.startswith('/api/') or path == '/api/health':
            return await self._serve(scope, receive, send)
        headers = Headers(scope=scope)
        media = Message()
        media['content-type'] = headers.get('content-type', '')
        # 与FastAPI保持相同JSON判定：缺省、大小写和application/*+json都必须核对body context。
        is_json = not headers.get('content-type') or (media.get_content_maintype() == 'application' and (media.get_content_subtype() == 'json' or media.get_content_subtype().endswith('+json')))
        if is_json:
            body = await Request(scope, receive).body()
            try:
                parsed = json.loads(body)
                if isinstance(parsed, dict):
                    scope.setdefault('state', {})['vis_body_context'] = parsed.get('context_id')
                    if 'authorization' in headers:
                        selectors = {key: parsed[key] for key in SELECTORS if key in parsed}
                        if isinstance(parsed.get('commands'), list):
                            selectors['commands'] = [
                                {k: v for k,v in cmd.items() if k in SELECTORS or k in ('operation','id','input')}
                                for cmd in parsed['commands'][:50] if isinstance(cmd, dict)]
                        scope['state']['vis_selectors'] = selectors
            except ValueError:
                pass
            original_receive = receive
            replayed = False

            async def replay():
                """读取身份后完整交还请求体，JSON语法错误仍交给FastAPI。"""
                nonlocal replayed
                if not replayed:
                    replayed = True
                    return {'type':'http.request', 'body':body, 'more_body':False}
                return await original_receive()
            receive = replay
        parts = path.split('/')
        values = [unquote(headers.get('x-vis-context', '')), QueryParams(scope.get('query_string', b'')).get('context_id'), scope.get('state', {}).get('vis_body_context')]
        if path.startswith('/api/phys/view/'):
            values.append(parts[4])
        elif path.startswith(('/api/contexts/', '/api/access-contexts/')):
            values.append(parts[3])
        # 多处身份冲突由_serve拒绝；此处仅选锁，不会据此授予访问权。
        identity = next((value for value in values if isinstance(value, str) and value), None)
        # 操作回执只读持久授权快照，不排在同一上下文的长批处理后面。
        if scope['method'] == 'GET' and path.startswith('/api/task-workspace/operations/'):
            scope.setdefault('state', {})['vis_operation_query'] = True
            return await self._serve(scope, receive, send)
        if identity:
            locks = scope['app'].state.runtime.http_context_locks
            lock = locks.setdefault(identity, asyncio.Lock())
            scope.setdefault('state', {})['vis_started'] = perf_counter()
            if path == '/api/job-results/summary' and scope['method'] == 'GET' and not headers.get('x-control-token'):
                return await self._serve(scope, receive, send, summary_lock=lock)
            async with lock:
                return await self._serve(scope, receive, send)
        return await self._serve(scope, receive, send)

    @staticmethod
    def _path(scope):
        """统一处理带root_path的网关或ASGI挂载，不允许前缀跳过授权。"""
        path = scope.get('path', '')
        root = scope.get('root_path', '')
        return path[len(root):] if root and path.startswith(root+'/') else path

    async def _serve(self, scope, receive, send, *, summary_lock=None):
        """提取各现有接口的context并拒绝多处不一致，独立站行为保持兼容。"""
        path = self._path(scope)
        if scope['type'] in ('http', 'websocket') and path.startswith('/api/') and 'authorization' in Headers(scope=scope):
            if scope['type'] == 'websocket':
                return await send({'type': 'websocket.close', 'code': 1008})
            # 独立站原有可信登记使用自己的 Authorization，由该路由单独核对固定宿主凭据。
            if (not access_enabled() and path == '/api/contexts' and scope.get('method') == 'POST'
                    and len(Headers(scope=scope).getlist('authorization')) == 1
                    and 'cookie' not in Headers(scope=scope)):
                return await self.app(scope, receive, send)
            if not access_enabled():
                return await JSONResponse({'detail': 'vis_login_required'}, status_code=401)(scope, receive, send)
        if scope['type'] not in ('http', 'websocket') or not access_enabled() or not path.startswith('/api/') or path == '/api/health':
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        runtime = scope['app'].state.runtime
        token = headers.get('x-control-token', '')
        # 可信服务端控制通道仍使用既有令牌，绝不从浏览器上下文继承它。
        if 'authorization' not in headers and token and secrets.compare_digest(token.encode(), runtime.control_token.encode()):
            return await self.app(scope, receive, send)
        try:
            auth = (delegated_headers(scope, path, headers) if 'authorization' in headers
                    else authenticated_headers(headers, websocket=scope['type'] == 'websocket'))
            scope.setdefault('state', {})['vis_auth_headers'] = auth
            if path == '/api/bootstrap':
                raise AccessDenied(403, 'vis_dynamic_context_required')
            values = [unquote(headers.get('x-vis-context', '')), QueryParams(scope.get('query_string', b'')).get('context_id')]
            parts = path.split('/')
            if path.startswith('/api/phys/view/') or path.startswith('/api/contexts/'):
                values.append(parts[4] if path.startswith('/api/phys/view/') else parts[3])
            values.append(scope.get('state', {}).get('vis_body_context'))
            values = [value for value in values if value]
            if any(not isinstance(value, str) for value in values) or len(set(values)) > 1:
                raise AccessDenied(403, 'vis_context_mismatch')
            identity = values[0] if values else None
            if path == '/api/access-contexts' and scope['type'] == 'http' and scope['method'] == 'POST':
                # 申请接口自身从Control生成授权，不允许在此信任body身份。
                handle = request_grant.set(auth.get('grant'))
                try:
                    return await self.app(scope, receive, send)
                finally:
                    request_grant.reset(handle)
            if path == '/api/contexts':
                raise AccessDenied(403, 'vis_control_token_required')
            if identity and path.startswith('/api/access-contexts/') and identity != parts[3]:
                raise AccessDenied(403, 'vis_context_mismatch')
            if not identity and path.startswith('/api/access-contexts/'):
                identity = parts[3]
            if not identity:
                raise AccessDenied(401, 'vis_context_required')
            # 只读摘要仅在取得授权快照和提交结果时持锁。其他操作仍由外层锁覆盖整个请求。
            async with summary_lock or nullcontext():
                checked = perf_counter()
                value = await authorize_context(identity, auth)
                grant = auth.get('grant')
                if grant and grant.action == 'vis.takeover':
                    raise AccessDenied(403, 'delegated_takeover_forbidden')
                if grant and path.startswith('/api/phys/sessions/'):
                    item = runtime.sessions.items.get(parts[4])
                    if not item or item['context']['context_id'] != identity:
                        raise AccessDenied(403, 'session_not_accessible')
                    if item['context'].get('_session_operation') != grant.operation_id:
                        raise AccessDenied(403, 'session_operation_mismatch')
                    owner = item['context'].get('_private_operation')
                    if owner and (owner != grant.operation_id or grant.action not in ('vis.read','vis.render')):
                        raise AccessDenied(403, 'private_read_only')
                    if scope['method'] == 'DELETE' and grant.action == 'vis.read' and not owner:
                        raise AccessDenied(403, 'private_session_required')
                if scope['state'].get('vis_operation_query'):
                    if not grant or grant.action != 'vis.read':
                        raise AccessDenied(403, 'delegated_read_required')
                    scope['state']['vis_operation_root'] = value['scope'].get('root')
                else:
                    runtime.access.remember_verified_auth(identity, auth)
                    context = runtime.context(identity)
                    if scope['type'] == 'http':
                        context['scope']['writable'] = value['scope']['writable']
                scope.setdefault('state', {})['vis_user_id'] = value['user_id']
                authorized = perf_counter()
                if summary_lock is not None:
                    snapshot = deepcopy({key: context.get(key) for key in ('file_roots', 'job_root', 'job_results')})
                    snapshot['scope'] = dict(value['active_task'])
                    scope['state']['vis_summary'] = (snapshot, summary_lock)
            # 只读用户仍可临时科学操作与视口浏览，上传/保存/导出/工作区写锁属于持久写入。
            workspace_write = path.startswith('/api/phys/sessions/') and path.endswith(('/workspace/lock', '/workspace/save', '/workspace/release'))
            if scope['type'] == 'http' and scope['method'] in ('POST', 'PUT', 'PATCH') and (path == '/api/artifacts' or path.startswith('/api/visualizations') or workspace_write) and not value['scope']['writable'] and not (grant and grant.action == 'vis.export'):
                raise AccessDenied(403, 'vis_write_forbidden')
        except AccessDenied as exc:
            if scope['type'] == 'websocket':
                return await send({'type':'websocket.close', 'code':1008})
            return await JSONResponse({'detail':exc.code}, status_code=exc.status, headers={'Cache-Control':'private, no-store'})(scope, receive, send)
        if scope['type'] == 'http':
            async def private_send(message):
                """授权响应禁止被网关或浏览器跨用户缓存。"""
                if message['type'] == 'http.response.start':
                    message['headers'] = [(k,v) for k,v in message.get('headers',[]) if k.lower() != b'cache-control'] + [(b'cache-control',b'private, no-store')]
                    if 'vis_started' in scope['state']:
                        # 只记录分段时长，避免在响应里暴露身份、目录或会话信息。
                        queued = checked - scope['state']['vis_started']
                        timing = f'queue;dur={queued*1000:.1f}, auth;dur={(authorized-checked)*1000:.1f}, handler;dur={(perf_counter()-authorized)*1000:.1f}'
                        message['headers'].append((b'server-timing', timing.encode()))
                await send(message)
            handle = request_grant.set(auth.get('grant'))
            try:
                return await self.app(scope, receive, private_send)
            finally:
                request_grant.reset(handle)
        async def recheck():
            """即使连接没有业务消息，也不能无限持有已撤销权限。"""
            while True:
                await asyncio.sleep(max(.02, float(os.getenv('AI4E_VIS_AUTH_RECHECK_SECONDS', '10'))))
                current = runtime.access.latest_auth(identity) or auth
                try:
                    await authorize_context(identity, current)
                except AccessDenied as exc:
                    # 此监督只属于已握手成功的本人连接。登录或项目权限失效后回收worker，
                    # 不让登出后被拒绝的HTTP清理请求把科学进程一直留到空闲TTL。
                    # 403(撤权/撤销)立即回收；401(access_token可能刚到期)立即关WS，配置宽限秒数时允许前端refresh-token续期。
                    # 上游暂时不可用仍关闭连接，但不永久撤销有效授权。
                    if exc.status == 403:
                        runtime.access.revoke_trusted(identity)
                    elif exc.status == 401:
                        grace = max(0.0, float(os.getenv('AI4E_VIS_AUTH_REVOKE_GRACE_SECONDS', '0')))
                        if grace <= 0:
                            runtime.access.revoke_trusted(identity)
                        else:
                            runtime.access.schedule_revoke_check(identity, current, grace)
                    with suppress(RuntimeError):
                        await send({'type':'websocket.close', 'code':1008})
                    return
        tasks = [asyncio.create_task(self.app(scope, receive, send)), asyncio.create_task(recheck())]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                if not task.cancelled():
                    task.result()
        finally:
            for task in tasks:
                task.cancel()
            # Starlette/AnyIO取消域会重复取消等待；屏蔽清理阶段，确保子任务和监督循环退出。
            with anyio.CancelScope(shield=True):
                await asyncio.gather(*tasks, return_exceptions=True)
