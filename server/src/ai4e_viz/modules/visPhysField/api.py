"""三维物理场统一HTTP适配层。

全部二级业务共用此Router，由 ``server.api`` 统一注册，禁止二级模块重复建立路由。
"""
from contextlib import suppress
from typing import Annotated
from fastapi import Path, Query, Body

import asyncio
from starlette.websockets import WebSocketDisconnect
from fastapi.responses import JSONResponse, Response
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
    fencing_token: int | None = Field(default=None, ge=0, description='当前编辑锁栅栏令牌（可选）。')


class ExampleOpen(BaseModel):
    """案例只能通过包内稳定身份选择。"""

    model_config = ConfigDict(extra='forbid')
    context_id: str = Field(description='可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。')
    example_id: str = Field(description='内置案例标识，先通过案例列表查询。')
    fencing_token: int | None = Field(default=None, ge=0, description='当前编辑锁栅栏令牌（可选）。')

from fastapi import Request, WebSocket
from ai4e_viz.infrastructure.web.proxy import http_proxy, websocket_proxy
from ai4e_viz.modules.visSession import WorkspaceLockedError, WorkspaceRestoreIncomplete

from . import default_spec
from .contracts import (
    ActiveSessionList,
    BatchCommandRequest,
    RenderConnection,
    RenderConnectionRequest,
    SessionCommand,
    SessionQuery,
    SessionRenderRequest,
    SessionState,
    TypedSessionState,
    Version2SessionCommand,
    WorkspaceLockRequest,
    WorkspaceLockResponse,
    WorkspaceReleaseRequest,
    WorkspaceReleaseResponse,
    WorkspaceRestoreRequest,
    WorkspaceRestoreResponse,
    WorkspaceSaveRequest,
    WorkspaceSaveResponse,
    WorkspaceUiUpdateRequest,
)


@router.get(
    "/api/phys/sessions",
    response_model=ActiveSessionList,
    summary='列出当前上下文的存活工作区',
    response_description='按最近活跃时间返回当前上下文存活会话摘要（不含渲染连接密钥）。',
)
def list_sessions(
    request: Request,
    context_id: Annotated[str, Query(description='可信上下文标识。由启动配置或受控登记取得；仅列出该上下文下的存活会话。')],
):
    """按上下文列出存活物理场会话摘要，供外部接入用户当前工作区。"""
    runtime = request.app.state.runtime
    runtime.context(context_id)
    return {'items': runtime.sessions.list_for_context(context_id)}


class RestoreIssue(BaseModel):
    """严格恢复时缺失的对象和原因，不含存储路径。"""

    kind: str
    id: str
    reason: str


class RestoreConflict(BaseModel):
    """无法完整恢复工作区时不会创建部分会话。"""

    code: str = "workspace_restore_incomplete"
    issues: list[RestoreIssue]


@router.post(
    "/api/phys/sessions", summary="创建可视化工作区",
    response_description="返回工作区标识、连接资料、初始快照与任务锁状态。",
    responses={409: {"model": RestoreConflict, "description": "工作区内容无法完整恢复"}},
)
def create_session(request: Request, body: Annotated[dict, Body(
    description="context_id 必填。委托私有读取需 read_only=true、restore_task_workspace=true 和固定工作区修订。",
    json_schema_extra={"properties": {
        "context_id": {"type": "string"},
        "read_only": {"type": "boolean", "description": "仅委托。创建不持有编辑锁的私有会话。"},
        "strict_restore": {"type": "boolean", "description": "委托恢复始终严格，网页可选择开启。"},
        "restore_task_workspace": {"type": "boolean"},
        "workspace_revision": {"type": "integer", "minimum": 1},
        "renderer": {"type": "string"}, "spec": {"type": "object"}, "client_source": {"type": "string"},
    }},
)]):
    """建立独立工作区，可显式提供配置或按需从 OSS 恢复当前任务共享工作区。"""
    runtime = request.app.state.runtime
    context = runtime.context(body.get("context_id"))
    spec = body.get("spec") or default_spec([])
    if body.get("renderer"):
        spec = {**spec, "renderer": body["renderer"]}
    for flag in ("restore_task_workspace", "strict_restore", "read_only"):
        if flag in body and type(body[flag]) is not bool:
            raise ValueError("invalid_" + flag)
    restore_flag = body.get("restore_task_workspace", False)
    delegated = context.get("auth_mode") == "delegated"
    if body.get("read_only") and not delegated:
        raise PermissionError("delegation_required")
    if body.get("strict_restore") and not restore_flag:
        raise ValueError("strict_restore_requires_workspace")
    if delegated and restore_flag and body.get("strict_restore") is False:
        raise ValueError("delegated_strict_restore_required")
    workspace_revision = body.get("workspace_revision")
    if workspace_revision is not None and (type(workspace_revision) is not int or workspace_revision < 1):
        raise ValueError("invalid_workspace_revision")
    client_source = "studio" if body.get("client_source") == "studio" else "standalone"
    if delegated:
        client_source = 'mcp'
        from copy import deepcopy
        from ai4e_viz.modules.dataAssets import request_grant
        grant = request_grant.get()
        if not grant or body.get('spec'):
            raise PermissionError('delegated_spec_forbidden')
        context = deepcopy(context)
        context['_session_operation'] = grant.operation_id
        if body.get('read_only') is True:
            if not grant or grant.action != 'vis.read' or not restore_flag or not workspace_revision or body.get('spec'):
                raise PermissionError('private_revision_required')
            context['_private_operation'] = grant.operation_id
            context['scope']['writable'] = False
    try:
        return runtime.sessions.create(
            context,
            spec,
            restore_task_workspace=restore_flag,
            strict_restore=restore_flag and (delegated or body.get("strict_restore", False)),
            workspace_revision=workspace_revision,
            client_source=client_source,
            warmup=client_source == "studio" and body.get("warmup") is True,
        )
    except WorkspaceRestoreIncomplete as exc:
        return JSONResponse(RestoreConflict(issues=exc.issues).model_dump(), status_code=409)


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
        return request.app.state.runtime.sessions.command(
            identity,
            body.context_id,
            command,
            fencing_token=body.fencing_token,
        )
    except WorkspaceLockedError as exc:
        if body.protocol_version != 2:
            raise
        return JSONResponse(
            {
                'protocol_version': 2,
                'request_id': body.request_id,
                'detail': exc.message,
                'code': exc.code,
                'lock': exc.lock,
                'error': {'code': exc.code, 'message': exc.message, 'lock': exc.lock},
            },
            status_code=exc.status,
        )
    except (ValueError, KeyError, FileNotFoundError, PermissionError) as exc:
        if body.protocol_version != 2:
            raise
        code = str(exc).strip("'")
        status = 403 if isinstance(exc, PermissionError) or code == 'phys_session_context_mismatch' else 404 if isinstance(exc, (KeyError, FileNotFoundError)) else 409 if 'conflict' in code else 422
        return JSONResponse({'protocol_version': 2, 'request_id': body.request_id,
                             'error': {'code': code, 'message': code}}, status_code=status)


@router.post(
    "/api/phys/sessions/{identity}/commands/batch",
    summary='执行批处理事务命令',
    response_description='单次事务顺序执行多步声明式命令，支持受控加载、别名引用、默认值合并、幂等重放与原子回滚。',
)
def batch_commands(
    identity: Annotated[str, Path(description='工作区会话标识，创建工作区时返回。')],
    request: Request,
    body: Annotated[BatchCommandRequest, Body(description='v2 批处理请求：包含 request_id、atomicity 与有序命令列表。')],
):
    """在单次事务中编排文件加载、三维对象构建与工作台界面更新，修订号按批合并递增。"""
    from .application import _batch_error_status, execute_batch_commands

    from ai4e_viz.modules.dataAssets import request_grant
    grant = request_grant.get()
    if grant and body.request_id != grant.operation_id:
        return JSONResponse({'code': 'operation_id_conflict'}, status_code=409)
    try:
        result = execute_batch_commands(request.app.state.runtime, identity, body)
    except WorkspaceLockedError as exc:
        return JSONResponse(
            {
                'protocol_version': 2,
                'request_id': body.request_id,
                'atomicity': body.atomicity,
                'rolled_back': True,
                'detail': exc.message,
                'code': exc.code,
                'lock': exc.lock,
                'error': {'code': exc.code, 'message': exc.message, 'lock': exc.lock},
            },
            status_code=exc.status,
        )
    except (ValueError, KeyError, FileNotFoundError, PermissionError) as exc:
        code, message, status = _batch_error_status(exc)
        return JSONResponse(
            {
                'protocol_version': 2,
                'request_id': body.request_id,
                'atomicity': body.atomicity,
                'rolled_back': True,
                'error': {'code': code, 'message': message},
            },
            status_code=status,
        )
    if result.get('batch_error'):
        status = int(result.pop('http_status', 422))
        return JSONResponse(result, status_code=status)
    return result


@router.post(
    "/api/phys/sessions/{identity}/render",
    summary='实时抓帧导出当前会话画面',
    response_description='直接从活跃会话内存 VTK 场景渲染 PNG 二进制图像，不落库且不修改会话修订号。',
    responses={
        200: {
            'content': {'image/png': {}},
            'description': 'PNG 二进制图像；响应头携带 X-VIS-Scene-Revision、X-VIS-Presentation-Revision 与 X-VIS-Ui-Revision。',
        }
    },
)
def render_session_image(
    identity: Annotated[str, Path(description='工作区会话标识，创建工作区时返回。')],
    request: Request,
    body: Annotated[SessionRenderRequest, Body(description='抓帧参数：支持指定单视口、分辨率、透明背景及临时视角覆盖。')],
):
    """只读无头抓帧接口，用于快速获取后端实时渲染画面，临时相机覆盖后自动恢复。"""
    payload = {
        'operation': 'render_image',
        'view_id': body.view_id,
        'width': body.width,
        'height': body.height,
        'transparent': body.transparent,
        'camera': body.camera.model_dump(exclude_none=True) if body.camera is not None else None,
        'direction': body.direction,
    }
    result = request.app.state.runtime.sessions.command(identity, body.context_id, payload)
    headers = {
        'X-VIS-Scene-Revision': str(result['scene_revision']),
        'X-VIS-Presentation-Revision': str(result['presentation_revision']),
        'X-VIS-Ui-Revision': str(result.get('ui_revision', 0)),
        'Cache-Control': 'no-store',
    }
    return Response(content=result['png'], media_type='image/png', headers=headers)


@router.put(
    "/api/phys/sessions/{identity}/workspace-ui",
    summary='同步工作台布局与非三维数据窗口状态',
    response_description='合并更新 workspace_ui 并仅递增 ui_revision，不改变三维场景修订也不触发三维重绘。',
)
def update_workspace_ui(
    identity: Annotated[str, Path(description='工作区会话标识，创建工作区时返回。')],
    request: Request,
    body: Annotated[WorkspaceUiUpdateRequest, Body(description='工作台布局、焦点窗口与非三维数据窗口同步载荷。')],
):
    """独立界面状态同步通道，与三维渲染同步链物理隔离。"""
    payload = {
        'operation': 'workspace_ui_update',
        'client_id': body.client_id,
        'expected_ui_revision': body.expected_ui_revision,
        'workspace_ui': body.workspace_ui.model_dump(exclude_none=True),
    }
    try:
        return request.app.state.runtime.sessions.command(
            identity,
            body.context_id,
            payload,
            fencing_token=body.fencing_token,
        )
    except ValueError as exc:
        if str(exc) == 'ui_revision_conflict':
            return JSONResponse({'error': {'code': 'ui_revision_conflict', 'message': 'ui_revision_conflict'}}, status_code=409)
        raise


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


@router.get('/api/phys/sessions/{identity}', response_model=TypedSessionState, response_model_exclude_unset=True, summary='读取工作区权威状态', response_description='返回科学场景、瞬态呈现、各自修订及当前任务锁快照；用于断线或事件缺口恢复。')
def session_state(identity: Annotated[str, Path(description='工作区会话标识，创建工作区时返回。')], context_id: Annotated[str, Query(description='可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。')], request: Request):
    """断线恢复读取权威快照与任务编辑锁状态，不依赖浏览器控件。"""
    return request.app.state.runtime.sessions.state_with_workspace(identity, context_id)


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
    """事件只通知修订；由会话变更即时唤醒并保留 1s 兜底，断线或缺口后调用快照恢复。"""
    sessions = websocket.app.state.runtime.sessions
    try:
        waiter = sessions.subscribe_events(identity, context_id)
    except (ValueError, KeyError):
        await websocket.close(code=1008)
        return
    _, wake = waiter
    recv_task: asyncio.Task | None = None
    try:
        await websocket.accept()
        previous = -1
        recv_task = asyncio.create_task(websocket.receive())
        while True:
            # 先清空唤醒标志再读取 worker 状态，避免读取期间的并发变更遗漏。
            wake.clear()
            state = await asyncio.to_thread(sessions.command, identity, context_id, {'operation': 'event_state'})
            if state['event_seq'] != previous:
                payload = {
                    'type': 'state_changed',
                    'event_seq': state['event_seq'],
                    'scene_revision': state['scene_revision'],
                    'presentation_revision': state['presentation_revision'],
                }
                if state.get('ui_revision', 0) > 0:
                    payload['ui_revision'] = state['ui_revision']
                await websocket.send_json(payload)
                previous = state['event_seq']
            for task_event in sessions.drain_task_events(identity):
                await websocket.send_json(task_event)
            if wake.is_set():
                continue
            wake_task = asyncio.create_task(wake.wait())
            done, _ = await asyncio.wait({wake_task, recv_task}, timeout=1.0, return_when=asyncio.FIRST_COMPLETED)
            if wake_task not in done:
                wake_task.cancel()
                with suppress(asyncio.CancelledError):
                    await wake_task
            if recv_task in done:
                incoming = recv_task.result()
                if incoming['type'] == 'websocket.disconnect':
                    return
                recv_task = asyncio.create_task(websocket.receive())
    except (WebSocketDisconnect, RuntimeError, ValueError, KeyError):
        with suppress(RuntimeError, WebSocketDisconnect):
            await websocket.close(code=1011)
    finally:
        sessions.unsubscribe_events(identity, waiter)
        if recv_task is not None and not recv_task.done():
            recv_task.cancel()
            with suppress(asyncio.CancelledError, WebSocketDisconnect, RuntimeError):
                await recv_task


@router.delete("/api/phys/sessions/{identity}", summary='关闭可视化工作区', response_description='关闭会话并释放其工作进程和渲染资源。')
def close(identity: Annotated[str, Path(description='工作区会话标识，创建工作区时返回。')], request: Request, context_id: Annotated[str, Query(description='可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。')]):
    """显式关闭工作区。"""
    return request.app.state.runtime.sessions.close(identity, context_id)


@router.post("/api/phys/sessions/{identity}/heartbeat", summary='维持工作区租约与任务编辑锁续期', response_description='返回alive状态、最新已保存修订与实时任务锁状态；持锁满 30 秒无新改动时自动刷盘并释放锁。')
def heartbeat(identity: Annotated[str, Path(description='工作区会话标识，创建工作区时返回。')], request: Request, body: Annotated[dict, Body(description='租约参数：context_id必填；可选携带fencing_token同步续约编辑锁。')]):
    """活动页面刷新租约并顺带续约任务单人锁；关闭页面或空闲 30 秒自动刷盘释锁。"""
    raw_token = body.get("fencing_token")
    fencing_token = int(raw_token) if raw_token is not None else None
    return request.app.state.runtime.sessions.heartbeat(
        identity,
        body.get("context_id"),
        fencing_token=fencing_token,
    )


@router.post(
    "/api/phys/sessions/{identity}/workspace/lock",
    response_model=WorkspaceLockResponse,
    summary='申请、续约或接管任务唯一编辑锁',
    response_description='返回最新栅栏令牌与锁状态；接管前自动把原持锁会话强刷至 OSS，并把本会话对齐到最新修订。',
)
def workspace_lock(
    identity: Annotated[str, Path(description='工作区会话标识，创建工作区时返回。')],
    request: Request,
    body: Annotated[WorkspaceLockRequest, Body(description='锁动作请求：acquire 申请、renew 续约、takeover 强刷原会话并接管编辑。')],
):
    """Studio 与独立页共用的任务级单人编辑租约锁控制接口。"""
    sessions = request.app.state.runtime.sessions
    if body.action == 'renew':
        result = sessions.renew_lock(identity, body.context_id, fencing_token=body.fencing_token)
        return {
            'acquired': result['renewed'],
            'renewed': result['renewed'],
            'idle_released': result['idle_released'],
            'fencing_token': result['fencing_token'],
            'lock': result['lock'],
            'synced_revision': None,
            'state': None,
            'restore_warnings': [],
        }
    result = sessions.acquire_lock(identity, body.context_id, takeover=(body.action == 'takeover'))
    return {
        'acquired': result['acquired'],
        'renewed': False,
        'idle_released': False,
        'fencing_token': result['fencing_token'],
        'lock': result['lock'],
        'synced_revision': result['synced_revision'],
        'state': result['state'],
        'restore_warnings': result['restore_warnings'],
    }


@router.post(
    "/api/phys/sessions/{identity}/workspace/save",
    response_model=WorkspaceSaveResponse,
    summary='将当前工作区快照落盘至 OSS 任务修订',
    response_description='校验单人锁与栅栏令牌后生成不可变 OSS 修订，内容无变化时自动去重。',
)
def workspace_save(
    identity: Annotated[str, Path(description='工作区会话标识，创建工作区时返回。')],
    request: Request,
    body: Annotated[WorkspaceSaveRequest, Body(description='自动保存或手动保存请求，携带当前 fencing_token 与触发原因。')],
):
    """供前端防抖、maxWait、30s 周期兜底、切页 keepalive 与显式保存调用的 OSS 落盘接口。"""
    return request.app.state.runtime.sessions.save_workspace(
        identity,
        body.context_id,
        fencing_token=body.fencing_token,
        reason=body.reason,
        auto_acquire=False,
    )


@router.post(
    "/api/phys/sessions/{identity}/workspace/release",
    response_model=WorkspaceReleaseResponse,
    summary='完成编辑：先刷盘再释放任务编辑锁',
    response_description='先将当前会话未落盘改动刷盘 OSS，再递增栅栏令牌释放锁并广播同任务在线会话。',
)
def workspace_release(
    identity: Annotated[str, Path(description='工作区会话标识，创建工作区时返回。')],
    request: Request,
    body: Annotated[WorkspaceReleaseRequest, Body(description='释锁请求，包含 context_id 与可选 fencing_token。')],
):
    """用户点击「完成编辑」或退出页面时主动刷盘并释放单人编辑锁。"""
    return request.app.state.runtime.sessions.release_lock(
        identity,
        body.context_id,
        fencing_token=body.fencing_token,
    )


@router.post(
    "/api/phys/sessions/{identity}/workspace/restore",
    response_model=WorkspaceRestoreResponse,
    summary='同步当前会话至 OSS 任务工作区最新或指定修订',
    response_description='按当前登录用户权限实时重建可信绑定与工作台窗口，不抢占他人编辑锁。',
)
def workspace_restore(
    identity: Annotated[str, Path(description='工作区会话标识，创建工作区时返回。')],
    request: Request,
    body: Annotated[WorkspaceRestoreRequest, Body(description='恢复请求；revision 省略表示同步 OSS 最新修订。')],
):
    """浏览态用户收到协作者保存新版本提醒后，一键刷新加载最新已保存工作区。"""
    return request.app.state.runtime.sessions.restore_workspace(
        identity,
        body.context_id,
        revision=body.revision,
    )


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

    raw_token = body.get("fencing_token")
    return append_registered_source(
        request.app.state.runtime,
        identity,
        body["context_id"],
        body["asset_id"],
        body.get("member", ""),
        fencing_token=int(raw_token) if raw_token is not None else None,
    )


@router.post('/api/phys/sessions/{identity}/files', summary='原位打开服务器结果文件', response_description='返回加载后的场景快照；不上传、不复制、不移动原文件。')
def open_file(identity:Annotated[str, Path(description='工作区会话标识，创建工作区时返回。')], request:Request, body:Annotated[FileOpen, Body(description='当前操作的请求体，字段与约束见下方模型。')]):
    """把授权目录内的结果文件原位加载到当前工作区。"""
    from .application import append_file_source

    return append_file_source(
        request.app.state.runtime,
        identity,
        body.context_id,
        root_id=body.root_id,
        path=body.path,
        block=body.block,
        fencing_token=body.fencing_token,
    )


@router.post('/api/phys/sessions/{identity}/examples', summary='导入指定内置案例', response_description='返回添加案例后的场景快照，仅在用户明确选择时执行。')
def import_example(identity:Annotated[str, Path(description='工作区会话标识，创建工作区时返回。')], request:Request, body:Annotated[ExampleOpen, Body(description='当前操作的请求体，字段与约束见下方模型。')]):
    """用户明确选择后才将案例加入当前工作区。"""
    from .application import append_file_source

    return append_file_source(
        request.app.state.runtime,
        identity,
        body.context_id,
        example_id=body.example_id,
        fencing_token=body.fencing_token,
    )


class JobImport(BaseModel):
    """一次明确选择的已授权作业产物。"""
    model_config = ConfigDict(extra='forbid')
    context_id: str = Field(description='与会话相同的可信上下文。')
    request_id: str = Field(min_length=1, max_length=128, description='本次导入意图的唯一身份，重放不会重复追加。')
    artifact_ids: list[str] = Field(min_length=1, description='从当前授权作业索引选中的产物身份；数量不设上限。')
    fencing_token: int | None = Field(default=None, ge=0, description='当前编辑锁栅栏令牌（可选）。')


@router.get('/api/job-results/summary', summary='列出授权任务的作业产物轻量摘要', tags=['服务与授权'])
async def list_job_results_summary(request: Request, context_id: str):
    """按版本与作业返回支持文件总数及格式大类计数，供红点计数与首屏懒加载使用。"""
    from starlette.concurrency import run_in_threadpool
    from ai4e_viz.modules.dataAssets import AccessDenied, active_access_context, authorize_context, job_results_summary
    prepared = getattr(request.state, 'vis_summary', None)
    if prepared is None:
        return await run_in_threadpool(job_results_summary, request.app.state.runtime.context(context_id))
    snapshot, lock = prepared
    result = await run_in_threadpool(job_results_summary, snapshot)
    async with lock:
        # 慢盘扫描期间允许显隐、切任务、撤销。复核完成之前不提交任何产物信息。
        verified = await authorize_context(context_id, request.state.vis_auth_headers)
        current = active_access_context(context_id)
        if any(record['user_id'] != request.state.vis_user_id or record['active_task'] != snapshot['scope']
               for record in (verified, current)):
            raise AccessDenied(403, 'vis_context_mismatch')
        return result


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
    return import_job_results(
        request.app.state.runtime,
        identity,
        body.context_id,
        body.artifact_ids,
        body.request_id,
        fencing_token=body.fencing_token,
    )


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
