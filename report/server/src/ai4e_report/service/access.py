"""把同源请求转成已验证任务身份，不从消息或查询参数取权限。"""
from dataclasses import dataclass
from http.cookies import SimpleCookie, CookieError
import secrets
from typing import Annotated

from fastapi import Request, Depends

from ..adapters.control import Actor, Credentials
from ..infrastructure.errors import ReportError


@dataclass(frozen=True)
class Access:
    """一个HTTP请求的已验证身份及仅内存凭据。"""
    actor: Actor
    credentials: Credentials


async def task_access(request: Request, project: str, task: str) -> Access:
    """鉴权覆盖每个任务资源，包括GET下载与在途操作查询。"""
    settings = request.app.state.settings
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
    # img/video和浏览器下载不能附加请求头，仅同源浏览器可由双提交Cookie补齐。
    if not supplied and fetch_site == 'same-origin' and request.method in {'GET', 'HEAD'}:
        supplied = expected
    if not cookie or not expected:
        raise ReportError('login_required', '请登录后打开报告', 401)
    if not supplied or not secrets.compare_digest(expected.encode(), supplied.encode()):
        raise ReportError('csrf_required', '登录校验失败，请刷新后重试', 403)
    credentials = Credentials(cookie, supplied)
    actor = await request.app.state.control.verify(project, task, credentials)
    return Access(actor, credentials)


Permission = Annotated[Access, Depends(task_access)]
