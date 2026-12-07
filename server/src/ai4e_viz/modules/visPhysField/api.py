"""三维物理场统一HTTP适配层。

全部二级业务共用此Router，由 ``server.api`` 统一注册，禁止二级模块重复建立路由。
"""
from typing import Annotated
from fastapi import Path, Query, Body

import asyncio
from starlette.websockets import WebSocketDisconnect
from fastapi.responses import JSONResponse
from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

router = APIRouter(tags=['物理场会话'])


class FileOpen(BaseModel):
    """浏览器只提交授权根身份及相对文件名。"""

    model_config = ConfigDict(extra='forbid')
    context_id: str = Field(description='可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。')
    root_id: str = Field(description='授权目录根标识，不是服务器绝对路径；留空使用当前上下文的首个可用根。')
    path: str = Field(min_length=1, description='授权根内的相对文件路径；不接受任意服务器绝对路径。')
    block: int | None = Field(default=None, ge=0, strict=True, description='复合数据中的块序号，从0开始；省略按原读取逻辑选择。')


class ExampleOpen(BaseModel):
    """案例只能通过包内稳定身份选择。"""

    model_config = ConfigDict(extra='forbid')
    context_id: str = Field(description='可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。')
    example_id: str = Field(description='内置案例标识，先通过案例列表查询。')

from fastapi import Request, WebSocket
from ai4e_viz.infrastructure.web.proxy import http_proxy, websocket_proxy

from . import default_spec
from .contracts import SessionCommand, SessionQuery, RenderConnectionRequest, RenderConnection, SessionState, Version2SessionCommand, TypedSessionState


@router.post("/api/phys/sessions", summary='创建可视化工作区', response_description='返回工作区标识、连接资料和初始快照；没有spec时为空场景。')
def create_session(request: Request, body: Annotated[dict, Body(description='创建参数：context_id必填；renderer可选local/remote；spec可选完整科学配置，省略时创建空场景。')]):
    """建立独立工作区，可显式提供配置或使用受控来源。"""
    runtime = request.app.state.runtime
    context = runtime.context(body.get("context_id"))
    spec = body.get("spec") or default_spec([])
    if body.get("renderer"):
        spec = {**spec, "renderer": body["renderer"]}
    return runtime.sessions.create(context, spec)


@router.post("/api/phys/sessions/{identity}/commands", summary='执行统一业务命令', response_description='返回更新后的会话状态和操作结果；v2错误保留request_id及实际错误状态。')
def command(identity: Annotated[str, Path(description='工作区会话标识，创建工作区时返回。')], request: Request, body: Annotated[Version2SessionCommand | SessionCommand, Body(description='当前操作的请求体，字段与约束见下方模型。')]):
    """旧调用保持原结果，v2使用唯一业务事务和可查询请求身份。

    chart_update是源级轴设置，更新采样对象和所有引用该源的折线图窗；
    view仅表示调用上下文，在三维视图属性区调用也会同步图窗。
    view_update(settings.chart)只覆盖指定图窗，不修改采样源或其他图窗；
    后续显式chart_update会再次统一该源全部图窗。换轴不重算采样点。
    """
    command = body.command.model_dump(exclude_none=True, exclude_unset=True) if isinstance(body, Version2SessionCommand) else body.command
    if body.protocol_version == 2:
        command = {'operation': 'session_command', 'command': command,
                   'request_id': body.request_id, 'expected_scene_revision': body.expected_scene_revision}
    try:
        return request.app.state.runtime.sessions.command(identity, body.context_id, command)
    except (ValueError, KeyError, FileNotFoundError, PermissionError) as exc:
        if body.protocol_version != 2:
            raise
        code = str(exc).strip("'")
        status = 403 if isinstance(exc, PermissionError) or code == 'phys_session_context_mismatch' else 404 if isinstance(exc, (KeyError, FileNotFoundError)) else 409 if 'conflict' in code else 422
        return JSONResponse({'protocol_version': 2, 'request_id': body.request_id,
                             'error': {'code': code, 'message': code}}, status_code=status)


@router.get('/api/capabilities', summary='查询业务与渲染能力', response_description='返回协议、分析工具、渲染模式、窗口及输出限制；不等于GPU健康检查。')
def capabilities():
    """声明产品业务能力与渲染限制，不等同于VTK/EGL健康检查。"""
    import sys
    return {'protocol_versions': [1, 2], 'render_protocol_version': '1', 'platform': sys.platform,
            'render_modes': ['local', 'remote'], 'maximum_views': 4,
            'filters': ['surface', 'slice', 'clip', 'glyph', 'streamline', 'isosurface', 'contour', 'plot_over_line'],
            'remote_only': ['surface_lic', 'shadows'],
            'queries': ['object_defaults', 'field_info', 'scene_pick', 'chart_data', 'request_status'],
            'commands': ['preview_update', 'preview_clear', 'presentation_update', 'playback', 'chart_update'],
            'exports': {'formats': ['png', 'csv', 'png_sequence', 'mp4'], 'recording': 'webm', 'width': {'min': 64, 'max': 8192}, 'height': {'min': 64, 'max': 8192}, 'fps': {'min': 1, 'max': 120}, 'transparent_formats': ['png','png_sequence']},
            'authorization': 'verified_host_identity_or_standalone_trusted_context', 'upload_scope': 'user_in_host_mode'}


@router.get('/api/phys/sessions/{identity}', response_model=TypedSessionState, response_model_exclude_unset=True, summary='读取工作区权威状态', response_description='返回科学场景、瞬态呈现及各自修订；用于断线或事件缺口恢复。')
def session_state(identity: Annotated[str, Path(description='工作区会话标识，创建工作区时返回。')], context_id: Annotated[str, Query(description='可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。')], request: Request):
    """断线恢复读取权威快照，不依赖浏览器控件。"""
    return request.app.state.runtime.sessions.command(identity, context_id, {'operation': 'session_state'})


@router.post('/api/phys/sessions/{identity}/queries', summary='执行只读科学查询', response_description='返回对应查询的结果，例如字段范围、拾取、采样或图表；不改变正式配置。')
def query(identity: Annotated[str, Path(description='工作区会话标识，创建工作区时返回。')], request: Request, body: Annotated[SessionQuery, Body(description='当前操作的请求体，字段与约束见下方模型。')]):
    """查询复用同一场景，不允许夹带写入命令。"""
    return request.app.state.runtime.sessions.command(identity, body.context_id, body.query.model_dump(exclude_none=True))


@router.post('/api/phys/sessions/{identity}/render-connections', response_model=RenderConnection, summary='申请视图渲染连接', response_description='返回当前会话指定视图的受控WS地址与凭据；不得泄露到日志。')
def render_connection(identity: Annotated[str, Path(description='工作区会话标识，创建工作区时返回。')], request: Request, body: Annotated[RenderConnectionRequest, Body(description='当前操作的请求体，字段与约束见下方模型。')]):
    """只对验证过的上下文、会话和业务视图发连接资料。"""
    sessions = request.app.state.runtime.sessions
    item = sessions.get(identity, body.context_id)
    result = sessions.command(identity, body.context_id, {'operation': 'render_connection', 'view_id': body.view_id, 'mode': body.mode})
    state = sessions.command(identity, body.context_id, {'operation': 'session_state'})
    return {**result, 'ws_url': f'/api/phys/view/{body.context_id}/{identity}/ws', 'secret': item['secret'], 'revision': state['scene_revision']}


@router.websocket('/api/phys/sessions/{identity}/events')
async def events(identity: str, websocket: WebSocket, context_id: str):
    """事件只通知修订；断线或缺口后调用快照恢复，不冒充永久账本。"""
    sessions = websocket.app.state.runtime.sessions
    try:
        sessions.get(identity, context_id)
    except (ValueError, KeyError):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    previous = -1
    try:
        while True:
            state = await asyncio.to_thread(sessions.command, identity, context_id, {'operation': 'event_state'})
            if state['event_seq'] != previous:
                await websocket.send_json({'type': 'state_changed', 'event_seq': state['event_seq'], 'scene_revision': state['scene_revision'], 'presentation_revision': state['presentation_revision']})
                previous = state['event_seq']
            try:
                incoming = await asyncio.wait_for(websocket.receive(), timeout=.2)
                if incoming['type'] == 'websocket.disconnect':
                    return
            except asyncio.TimeoutError:
                pass
    except (WebSocketDisconnect, RuntimeError, ValueError, KeyError):
        from contextlib import suppress
        with suppress(RuntimeError, WebSocketDisconnect):
            await websocket.close(code=1011)


@router.delete("/api/phys/sessions/{identity}", summary='关闭可视化工作区', response_description='关闭会话并释放其工作进程和渲染资源。')
def close(identity: Annotated[str, Path(description='工作区会话标识，创建工作区时返回。')], request: Request, context_id: Annotated[str, Query(description='可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。')]):
    """显式关闭工作区。"""
    return request.app.state.runtime.sessions.close(identity, context_id)


@router.post("/api/phys/sessions/{identity}/heartbeat", summary='维持工作区租约', response_description='返回alive状态；停止心跳后按现有租约策略回收。')
def heartbeat(identity: Annotated[str, Path(description='工作区会话标识，创建工作区时返回。')], request: Request, body: Annotated[dict, Body(description='租约参数：context_id必须与会话所属上下文一致。')]):
    """活动页面刷新租约；关闭页面后自然回收。"""
    request.app.state.runtime.sessions.get(identity, body.get("context_id"))
    return {"status": "alive"}


@router.get("/api/phys/view/{context_id}/{identity}/{path:path}", operation_id="render_http_get", summary='访问会话渲染资源', response_description='透传本会话Trame协议资源；普通业务操作应使用统一命令与查询。')
@router.post("/api/phys/view/{context_id}/{identity}/{path:path}", operation_id="render_http_post", summary='访问会话渲染资源', response_description='透传本会话Trame协议资源；普通业务操作应使用统一命令与查询。')
async def view(context_id: Annotated[str, Path(description='可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。')], identity: Annotated[str, Path(description='工作区会话标识，创建工作区时返回。')], path: Annotated[str, Path(description='会话worker内的渲染协议资源相对路径，不是服务器文件路径。')], request: Request):
    """提供受上下文约束的 Trame 页面和静态资源。"""
    item = request.app.state.runtime.sessions.get(identity, context_id)
    return await http_proxy(request, f"http://127.0.0.1:{item['port']}", path)


@router.websocket("/api/phys/view/{context_id}/{identity}/{path:path}")
async def stream(context_id: str, identity: str, path: str, websocket: WebSocket):
    """实时连接保持工作区隔离。"""
    item = websocket.app.state.runtime.sessions.get(identity, context_id)
    await websocket_proxy(websocket, f"http://127.0.0.1:{item['port']}", path)


@router.post("/api/phys/sessions/{identity}/sources", summary='加载已上传网格', response_description='返回追加资产后的场景快照；保留原对象和相机。')
def append_registered(identity: Annotated[str, Path(description='工作区会话标识，创建工作区时返回。')], request: Request, body: Annotated[dict, Body(description='来源参数：context_id、asset_id必填；member可选资产内成员名。')]):
    """独立应用选择登记资产，宿主来源必须经过宿主控制通道。"""
    from .application import append_registered_source

    return append_registered_source(
        request.app.state.runtime,
        identity,
        body["context_id"],
        body["asset_id"],
        body.get("member", ""),
    )


@router.post('/api/phys/sessions/{identity}/files', summary='原位打开服务器结果文件', response_description='返回加载后的场景快照；不上传、不复制、不移动原文件。')
def open_file(identity:Annotated[str, Path(description='工作区会话标识，创建工作区时返回。')], request:Request, body:Annotated[FileOpen, Body(description='当前操作的请求体，字段与约束见下方模型。')]):
    """把授权目录内的结果文件原位加载到当前工作区。"""
    from .application import append_file_source

    return append_file_source(request.app.state.runtime,identity,body.context_id,root_id=body.root_id,path=body.path,block=body.block)


@router.post('/api/phys/sessions/{identity}/examples', summary='导入指定内置案例', response_description='返回添加案例后的场景快照，仅在用户明确选择时执行。')
def import_example(identity:Annotated[str, Path(description='工作区会话标识，创建工作区时返回。')], request:Request, body:Annotated[ExampleOpen, Body(description='当前操作的请求体，字段与约束见下方模型。')]):
    """用户明确选择后才将案例加入当前工作区。"""
    from .application import append_file_source

    return append_file_source(request.app.state.runtime,identity,body.context_id,example_id=body.example_id)


class JobImport(BaseModel):
    """一次明确选择的已授权作业产物。"""
    model_config = ConfigDict(extra='forbid')
    context_id: str = Field(description='与会话相同的可信上下文。')
    request_id: str = Field(min_length=1, max_length=128, description='本次导入意图的唯一身份，重放不会重复追加。')
    artifact_ids: list[str] = Field(min_length=1, description='从当前授权作业索引选中的产物身份；数量不设上限。')


@router.get('/api/job-results/summary', summary='列出授权任务的作业产物轻量摘要', tags=['服务与授权'])
def list_job_results_summary(request: Request, context_id: str):
    """按版本与作业返回支持文件总数及格式大类计数，供红点计数与首屏懒加载使用。"""
    from ai4e_viz.modules.dataAssets import job_results_summary
    return job_results_summary(request.app.state.runtime.context(context_id))


@router.get('/api/job-results', summary='列出授权任务的作业产物', tags=['服务与授权'])
def list_job_results(
    request: Request,
    context_id: str,
    version_id: Annotated[list[str] | None, Query(description='按版本过滤（可重复传多个）；留空返回全部版本')] = None,
    job_id: Annotated[list[str] | None, Query(description='按作业过滤（可重复传多个）；留空返回全部作业')] = None,
):
    """列出当前任务的作业产物：宿主模式现场按需读取Control授权任务的作业目录，否则读取可信宿主显式索引；不从前端路径推导权限。"""
    from ai4e_viz.modules.dataAssets import job_results
    return job_results(request.app.state.runtime.context(context_id), version_ids=version_id, job_ids=job_id)


@router.post('/api/phys/sessions/{identity}/job-imports', summary='批量追加作业产物')
def import_jobs(identity: str, request: Request, body: JobImport):
    """统一业务门面原子加载，失败保留原工作台，成功回读来源身份。"""
    from .application import import_job_results
    return import_job_results(request.app.state.runtime, identity, body.context_id, body.artifact_ids, body.request_id)


@router.get('/api/phys/sessions/{identity}/job-imports/{request_id}', summary='查询作业导入回执')
def job_import_receipt(identity: str, request_id: str, request: Request, context_id: str):
    """请求结果未知时只查询，不自动重复发起导入。"""
    from fastapi import HTTPException
    session = request.app.state.runtime.sessions.get(identity, context_id)
    with request.app.state.runtime.sessions.lock:
        receipt = session.get('job_import_receipts', {}).get(request_id)
        if not receipt:
            raise HTTPException(404, 'job_import_receipt_not_found')
        return receipt['receipt']
