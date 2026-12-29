"""把同源请求转成已验证任务身份，不从消息或查询参数取权限。"""
from dataclasses import dataclass
from http.cookies import SimpleCookie, CookieError
import secrets
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Request, Depends

from ..adapters.control import Actor, Credentials
from ..adapters.control.delegation import Denied, Grant, bearer
from ..infrastructure.errors import ReportError


@dataclass(frozen=True)
class Access:
    """一个HTTP请求的已验证身份及仅内存凭据。"""
    actor: Actor
    credentials: Credentials


# 每个新路由必须显式归类，不能按 HTTP 动词推断导出、下载、模板或工具权限。
_ENDPOINTS = {
    "task_context": ("R01", "read"), "jobs": ("R02", "read"), "catalog": ("R03", "read"),
    "list_reports": ("R05", "read"), "create_report": ("R06", "create"),
    "read_report": ("R08", "read"), "rename_report": ("R09", "edit"),
    "save_draft": ("R10", "edit"), "duplicate_report": ("R11", "create"),
    "create_export": ("R15", "export"), "export_status": ("R16", "read"),
    "export_file": ("R17", "download"), "mcp": ("R18", None),
    "operation": ("R19", "read"), "resume": ("R21", "edit"),
    "create_snapshot": ("R26", "edit"), "read_snapshot": ("R27", "read"),
    "upload": ("R29", "edit"), "listing": ("R30", "read"), "apply": ("R34", "read"),
}


async def delegated_access(request, project, task, origin):
    """按真实路由和实际工具派发授权，忽略请求中的主体、角色声明。"""
    try:
        token = bearer(request.headers, 'REPORT', origin)
        name = request.scope['route'].name
        if name in {"delete_report", "publish", "delete", "update", "cancel"}:
            raise ReportError("confirmation_required", "该操作需要可信人工确认，当前未开放", 403)
        endpoint, action = _ENDPOINTS.get(name, (None, None))
        report = "new" if name == "create_report" else request.path_params.get("report_id")
        if name in {"read_report", "save_draft", "rename_report", "duplicate_report"}:
            report = request.path_params.get("identity")
        resource = {"route": name, "endpoint": endpoint, "report": report}
        if name == 'mcp':
            body = await request.json()
            if not isinstance(body, dict):
                raise Denied(403)
            params = body.get('params') if isinstance(body.get('params'), dict) else {}
            tool = params.get('name') if body.get('method') == 'tools/call' else None
            args = params.get('arguments') if isinstance(params.get('arguments'), dict) else {}
            if body.get('method') != 'tools/call':
                raise Denied(403)
            elif isinstance(tool, str):
                action = {'report.apply': 'edit', 'report.query': 'edit' if 'job' in args or 'refresh' in args else 'read',
                          'report.inspect': 'inspect', 'report.discover': 'read',
                          'report.export': 'export'}.get(tool)
                resource.update(operation=tool, tool=tool, **{k: args[k] for k in ('job', 'items', 'catalog', 'export_id', 'retry_of', 'operation_id', 'refresh', 'candidate', 'element_id', 'render', 'preview_id', 'expected_revision', 'bind_jobs') if k in args})
        elif name in ('create_report','save_draft'):
            body = await request.json()
            doc = body.get('document') if isinstance(body,dict) else None
            if isinstance(doc,dict) and isinstance(doc.get('jobs'),list):
                resource['jobs'] = [{k:j[k] for k in ('version_id','run_id','revision') if k in j}
                                    for j in doc['jobs'][:200] if isinstance(j,dict)]
        elif name in ('create_snapshot', 'preview', 'create_export'):
            body = await request.json()
            if not isinstance(body, dict):
                raise Denied(403)
            resource.update({k: body[k] for k in ('job', 'kind', 'sources', 'source', 'format', 'publication') if k in body})
        elif name in ('create', 'update', 'publish'):
            body = await request.json()
            if not isinstance(body, dict):
                raise Denied(403)
            resource.update({k: body[k] for k in ('report_id', 'report_revision', 'expected_revision') if k in body})
        elif name == 'catalog':
            resource.update({k: request.query_params[k] for k in ('version_id', 'source') if k in request.query_params})
        if not action:
            raise Denied(403)
        grant = Grant('report', token, 'report.' + action, resource)
        await grant.verify(project, task)
        user, workspace, _, _ = grant.subject
        writable = action in {'edit', 'create', 'delete', 'restore', 'template', 'publish'}
        return Access(Actor(user, project, task, writable, grant.archived, workspace,
                            can_export=action == 'export'), Credentials.delegated(grant))
    except Denied as exc:
        raise ReportError(exc.code, '委托无效、权限不足或核验服务不可用', exc.status) from None


async def task_access(request: Request, project: str, task: str) -> Access:
    """鉴权覆盖每个任务资源，包括GET下载与在途操作查询。"""
    settings = request.app.state.settings
    if 'authorization' in request.headers:
        return await delegated_access(request, project, task, settings.public_origin)
    cookie = request.headers.get('cookie', '')
    values = SimpleCookie()
    try:
        values.load(cookie)
    except CookieError as error:
        raise ReportError('login_required', '请登录后打开报告', 401) from error
    csrf_cookie = values.get(settings.csrf_cookie)
    expected = csrf_cookie.value if csrf_cookie else ''
    supplied = request.headers.get('x-csrf-token', '')
    origin = request.headers.get('origin')
    fetch_site = request.headers.get('sec-fetch-site', '')
    if fetch_site in {'cross-site', 'same-site'}:
        raise ReportError('same_origin_required', '报告仅接受同源访问', 403)
    if origin and origin.rstrip('/') != settings.public_origin:
        raise ReportError('same_origin_required', '报告仅接受同源访问', 403)
    # 局域网HTTP浏览器不发送Fetch Metadata；只读资源须以精确同源Referer补证，不能放宽写入或跨站请求。
    if not supplied and request.method in {'GET', 'HEAD'}:
        same_origin = fetch_site == 'same-origin'
        if not fetch_site:
            try:
                referrer = urlsplit(request.headers.get('referer', ''))
                same_origin = f'{referrer.scheme}://{referrer.netloc}' == settings.public_origin
            except ValueError:
                same_origin = False
        if same_origin:
            supplied = expected
    if not cookie or not expected:
        raise ReportError('login_required', '请登录后打开报告', 401)
    if not supplied or not secrets.compare_digest(expected.encode(), supplied.encode()):
        raise ReportError('csrf_required', '登录校验失败，请刷新后重试', 403)
    credentials = Credentials(cookie, supplied)
    control = request.app.state.control
    listing = request.method == 'GET' and request.scope['route'].name in {'task_context', 'list_reports'}
    verify = control.verify_list if listing else control.verify
    actor = await verify(project, task, credentials)
    return Access(actor, credentials)


Permission = Annotated[Access, Depends(task_access)]
