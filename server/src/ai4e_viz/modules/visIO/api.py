"""三维配置和输出接口；不装配通用图表、推荐或报告 API。"""
from typing import Annotated
from fastapi import Path, Query, Body
from fastapi import APIRouter,Request
from . import list_assets,read_asset
from .application import save_scoped
from .contracts import ExportJob
from ai4e_viz.modules.visPhysField.contracts import TaskWorkspaceInfo
router=APIRouter(tags=['配置与导出'])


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
def list_configurations(request:Request,context_id:Annotated[str, Query(description='可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。')]):
    """列出独立工作台的已保存配置。"""
    return {'items':list_assets(request.app.state.runtime.context(context_id)['scope'])}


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
    return runtime.exports.create(runtime.context(payload.get('context_id')), visualization_id, payload['revision'], payload['options'])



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
    return FileResponse(export_root(scope, visualization_id, export_id)/name, filename=name)



@router.post('/api/visualizations/{visualization_id}/recordings', response_model=ExportJob, response_model_exclude_unset=True, summary='保存浏览器录制视频', response_description='接收WebM原始字节并返回输出清单；上限256MiB。')
async def upload_recording(visualization_id: Annotated[str, Path(description='已保存的可视化配置标识。')], request: Request, context_id: Annotated[str, Query(description='可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。')], revision: Annotated[int, Query(description='本次录制所属的已保存配置修订号，必须明确指定。')]):
    """显式录制上传到当前任务。"""
    from . import recording
    content = bytearray()
    async for chunk in request.stream():
        content.extend(chunk)
        if len(content) > 256*1024*1024:
            raise ValueError('recording_too_large')
    return recording(request.app.state.runtime.context(context_id)['scope'], visualization_id, revision, bytes(content))

