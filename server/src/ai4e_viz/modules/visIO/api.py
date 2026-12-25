"""三维配置和输出接口；不装配通用图表、推荐或报告 API。"""
import secrets
from typing import Annotated, Literal
from fastapi import Path, Query, Body, Header, HTTPException
from fastapi import APIRouter,Request
from fastapi.responses import FileResponse, Response
from . import list_assets,read_asset
from .application import save_scoped, list_configurations_with_exports
from .contracts import ExportJob, SurfaceSelection
from .surfaces import asset_listing, surface_bytes, workspace_data
from .internal import (
    create_task_visualization_export,
    get_task_visualization_export,
    list_task_visualization_exports,
    list_task_visualizations,
    read_task_visualization,
    resolve_task_visualization_export_file,
)
from ai4e_viz.modules.visPhysField.contracts import TaskWorkspaceInfo
router=APIRouter(tags=['配置与导出'])


def _require_control_token(request: Request, x_control_token: str) -> None:
    """内部中转接口只认固定服务端控制令牌，拒绝浏览器会话直接访问。"""
    expected = request.app.state.runtime.control_token
    if not x_control_token or not secrets.compare_digest(x_control_token.encode(), expected.encode()):
        raise HTTPException(403, 'vis_control_token_required')


@router.get(
    '/api/task-workspace',
    response_model=TaskWorkspaceInfo,
    summary='查询任务级共享工作区摘要与锁状态',
    response_description='返回当前授权任务在 OSS 上的最新/指定修订元数据、历史修订清单与实时单人编辑锁状态。',
)
def read_task_workspace(
    request: Request,
    context_id: Annotated[str, Query(description='可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。')],
    revision: Annotated[int | None, Query(ge=1, description='指定查询的修订号；省略表示最新修订。')] = None,
    session_id: Annotated[str | None, Query(description='可选当前会话标识，用于返回 is_owner 判断。')] = None,
):
    """Studio 嵌入页与独立页入口统一调用本接口，探测当前任务是否已有可继续的 OSS 工作区及锁占用状态。"""
    runtime = request.app.state.runtime
    context = runtime.context(context_id)
    return runtime.sessions.task_workspace_info(context, revision=revision, current_session_id=session_id)


@router.get('/api/visualizations', summary='列出已保存可视化配置', response_description='返回当前授权项目和任务作用域内的配置列表。')
def list_configurations(request:Request,context_id:Annotated[str, Query(description='可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。')], include_exports: bool = False, include_assets: bool = False):
    """列出独立工作台的已保存配置。"""
    context = request.app.state.runtime.context(context_id)
    scope = context['scope']
    items = list_configurations_with_exports(scope) if include_exports else list_assets(scope)
    return {'items': items, **({'assets': asset_listing(context, items)} if include_assets else {})}


@router.post('/api/task-workspace/surface', summary='读取已授权的网格或派生对象表面', response_class=Response,
             responses={200: {'content': {'application/octet-stream': {}}, 'description': '首行 JSON 清单，随后按清单顺序排列 VTP 文件字节。'}})
def read_surface(request: Request, selection: SurfaceSelection):
    """只读投影固定对象，既不打开工作台也不保存导出。"""
    context = request.app.state.runtime.context(selection.context_id)
    return Response(surface_bytes(context, selection), media_type='application/octet-stream')


@router.get('/api/task-workspace/data', summary='读取自动保存的媒体或表格分页')
def read_workspace_data(request: Request, context_id: str, job_id: str, version_id: str,
                        kind: Literal['image', 'video', 'table'], revision: int = Query(ge=1), index: int = Query(ge=0),
                        offset: int = Query(0, ge=0), limit: int = Query(200, ge=1, le=10000)):
    """不允许用户提交服务端路径，只读经过重新授权的修订成员。"""
    from ai4e_viz.modules.dataAssets import MEDIA_SUFFIXES, PREVIEW_DATA_SUFFIXES, preview_data_file, server_path
    context = request.app.state.runtime.context(context_id)
    asset = workspace_data(context, revision, index, job_id, version_id, kind)
    _, file = server_path(context, asset['root_id'], asset['path'], suffixes=MEDIA_SUFFIXES | PREVIEW_DATA_SUFFIXES)
    if file.suffix.lower() in MEDIA_SUFFIXES:
        return FileResponse(file, filename=file.name)
    return preview_data_file(file, '', offset, limit)


@router.get('/api/visualizations/{visualization_id}', summary='读取可视化配置修订', response_description='返回指定固定修订；省略revision时读取最新修订。')
def read_configuration(visualization_id:Annotated[str, Path(description='已保存的可视化配置标识。')],request:Request,context_id:Annotated[str, Query(description='可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。')],revision:Annotated[int|None, Query(description='固定配置修订号；读取时省略表示最新修订。')]=None):
    """读取固定修订；不创建报告表现或重新推荐方法。"""
    return read_asset(request.app.state.runtime.context(context_id)['scope'],visualization_id,revision)


@router.post('/api/visualizations',status_code=201, summary='保存可视化配置', response_description='返回配置身份、修订及内容摘要；保存来源引用和参数，不复制原网格。')
def save_configuration(request:Request,payload:dict=Body(..., description='保存参数：context_id、name、spec、request_id；更新已有配置另传visualization_id与expected_revision。只保存引用和配置。')):
    """来源身份校验后保存当前三维配置。"""
    return save_scoped(request.app.state.runtime.context(payload.get('context_id')),payload)


@router.post('/api/visualizations/{visualization_id}/exports', status_code=202, response_model=ExportJob, response_model_exclude_unset=True, summary='创建固定修订输出任务', response_description='返回输出任务清单，随后轮询状态；只对指定已保存修订生成产物。')
def export_task_visualization(visualization_id: Annotated[str, Path(description='已保存的可视化配置标识。')], request: Request, payload: dict = Body(..., description='输出参数：context_id、revision、options。options.format为png/csv/png_sequence/mp4，其他尺寸、帧率和时间范围按所选格式能力设置。')):
    """显式生成固定修订输出。"""
    runtime = request.app.state.runtime
    context = runtime.context(payload.get('context_id'))
    if visualization_id == 'workspace':
        from ai4e_viz.modules.visSession import prepare_restore_plan
        from .internal import _workspace_record
        from .surfaces import workspace
        revision = payload.get('revision')
        if type(revision) is not int or revision < 1 or not context['scope']['writable']:
            raise PermissionError('workspace_export_requires_revision_and_permission')
        saved = workspace(context, revision)
        plan = prepare_restore_plan(context, saved)
        if plan['restore_warnings']:
            raise ValueError('workspace_source_unavailable')
        record = _workspace_record(saved['project_id'], saved['task_id'], saved)
        record['spec'] = plan['spec']
        return runtime.exports.create({**context, 'bindings':plan['bindings']}, visualization_id,
                                      revision, payload['options'], saved_override=record)
    return runtime.exports.create(context, visualization_id, payload['revision'], payload['options'])



@router.get('/api/visualizations/{visualization_id}/exports/{export_id}', response_model=ExportJob, response_model_exclude_unset=True, summary='查询输出任务状态', response_description='返回运行、成功、失败或取消状态、帧进度及已提交文件清单。')
def export_status(visualization_id: Annotated[str, Path(description='已保存的可视化配置标识。')], export_id: Annotated[str, Path(description='输出任务标识。')], request: Request, context_id: Annotated[str, Query(description='可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。')]):
    """输出状态与保存修订独立。"""
    from . import get_export
    return get_export(request.app.state.runtime.context(context_id)['scope'], visualization_id, export_id)



@router.post('/api/visualizations/{visualization_id}/exports/{export_id}/cancel', response_model=ExportJob, response_model_exclude_unset=True, summary='取消输出任务', response_description='返回取消后的任务清单；不删除已有成功修订或原始网格。')
def cancel_export(visualization_id: Annotated[str, Path(description='已保存的可视化配置标识。')], export_id: Annotated[str, Path(description='输出任务标识。')], request: Request, payload: dict = Body(..., description='取消参数：context_id必须与任务所在授权作用域一致。')):
    """取消任务输出。"""
    runtime = request.app.state.runtime
    return runtime.exports.cancel(runtime.context(payload.get('context_id'))['scope'], visualization_id, export_id)



@router.get('/api/visualizations/{visualization_id}/exports/{export_id}/files/{name}', summary='下载已提交输出文件', response_description='返回成功清单中的文件字节及下载文件名；未提交文件拒绝下载。')
def download_export(visualization_id: Annotated[str, Path(description='已保存的可视化配置标识。')], export_id: Annotated[str, Path(description='输出任务标识。')], name: Annotated[str, Path(description='输出成功清单中的文件名，不能使用任意路径。')], request: Request, context_id: Annotated[str, Query(description='可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。')]):
    """只下载成功清单中的文件，禁止任意路径访问。"""
    from fastapi.responses import FileResponse
    from . import get_export, export_root
    scope = request.app.state.runtime.context(context_id)['scope']
    manifest = get_export(scope, visualization_id, export_id)
    if manifest['status'] != 'succeeded' or name not in [f['name'] for f in manifest['files']]:
        raise ValueError('export_file_not_committed')
    return FileResponse(export_root(scope, visualization_id, export_id, for_read=True)/name, filename=name)



@router.post('/api/visualizations/{visualization_id}/recordings', response_model=ExportJob, response_model_exclude_unset=True, summary='保存浏览器录制视频', response_description='接收WebM原始字节并返回输出清单；上限256MiB。')
async def upload_recording(visualization_id: Annotated[str, Path(description='已保存的可视化配置标识。')], request: Request, context_id: Annotated[str, Query(description='可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。')], revision: Annotated[int, Query(description='本次录制所属的已保存配置修订号，必须明确指定。')]):
    """显式录制上传到当前任务。"""
    from . import recording
    content = bytearray()
    async for chunk in request.stream():
        content.extend(chunk)
        if len(content) > 256*1024*1024:
            raise ValueError('recording_too_large')
    from ai4e_viz.modules.dataAssets import request_grant, recheck_grant
    await recheck_grant(request_grant.get())
    return recording(request.app.state.runtime.context(context_id)['scope'], visualization_id, revision, bytes(content))


@router.get('/api/internal/projects/{project_id}/tasks/{task_id}/visualizations', include_in_schema=False)
def internal_list_visualizations(
    project_id: str,
    task_id: str,
    request: Request,
    run_id: str | None = None,
    version_id: str | None = None,
    x_control_token: str = Header(default=''),
):
    """供 Control 服务端按项目任务列举已保存可视化与任务共享工作区。"""
    _require_control_token(request, x_control_token)
    return {'items': list_task_visualizations(project_id, task_id, run_id=run_id, version_id=version_id)}


@router.get('/api/internal/projects/{project_id}/tasks/{task_id}/visualizations/{visualization_id}', include_in_schema=False)
def internal_read_visualization(
    project_id: str,
    task_id: str,
    visualization_id: str,
    request: Request,
    revision: int | None = None,
    x_control_token: str = Header(default=''),
):
    """供 Control 服务端读取指定可视化或工作区的固定修订配置。"""
    _require_control_token(request, x_control_token)
    return read_task_visualization(project_id, task_id, visualization_id, revision=revision)


@router.get('/api/internal/projects/{project_id}/tasks/{task_id}/visualizations/{visualization_id}/exports', include_in_schema=False)
def internal_list_exports(
    project_id: str,
    task_id: str,
    visualization_id: str,
    request: Request,
    revision: int | None = None,
    x_control_token: str = Header(default=''),
):
    """供 Control 服务端列举已有导出与录制清单，优先复用成品。"""
    _require_control_token(request, x_control_token)
    return {'items': list_task_visualization_exports(project_id, task_id, visualization_id, revision=revision)}


@router.post('/api/internal/projects/{project_id}/tasks/{task_id}/visualizations/{visualization_id}/exports', status_code=202, response_model=ExportJob, response_model_exclude_unset=True, include_in_schema=False)
def internal_create_export(
    project_id: str,
    task_id: str,
    visualization_id: str,
    request: Request,
    payload: dict = Body(...),
    x_control_token: str = Header(default=''),
):
    """供 Control 服务端按固定修订触发全格式（含 scene3d）无头导出。"""
    _require_control_token(request, x_control_token)
    return create_task_visualization_export(
        request.app.state.runtime,
        project_id,
        task_id,
        visualization_id,
        revision=int(payload['revision']),
        options=payload['options'],
    )


@router.get('/api/internal/projects/{project_id}/tasks/{task_id}/visualizations/{visualization_id}/exports/{export_id}', response_model=ExportJob, response_model_exclude_unset=True, include_in_schema=False)
def internal_export_status(
    project_id: str,
    task_id: str,
    visualization_id: str,
    export_id: str,
    request: Request,
    x_control_token: str = Header(default=''),
):
    """供 Control 服务端轮询异步导出任务状态。"""
    _require_control_token(request, x_control_token)
    return get_task_visualization_export(project_id, task_id, visualization_id, export_id)


@router.get('/api/internal/projects/{project_id}/tasks/{task_id}/visualizations/{visualization_id}/exports/{export_id}/files/{name}', include_in_schema=False)
def internal_download_export(
    project_id: str,
    task_id: str,
    visualization_id: str,
    export_id: str,
    name: str,
    request: Request,
    x_control_token: str = Header(default=''),
):
    """供 Control 服务端受控下载已提交导出文件字节。"""
    _require_control_token(request, x_control_token)
    path = resolve_task_visualization_export_file(project_id, task_id, visualization_id, export_id, name)
    return FileResponse(path, filename=name)

