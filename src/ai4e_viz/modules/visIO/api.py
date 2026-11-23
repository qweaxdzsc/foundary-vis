"""三维配置和输出接口；不装配通用图表、推荐或报告 API。"""
from fastapi import APIRouter,Body,Request
from . import list_assets,read_asset
from .application import save_scoped
router=APIRouter(tags=['physical-config'])


@router.get('/api/visualizations')
def list_configurations(request:Request,context_id:str):
    """列出独立工作台的已保存配置。"""
    return {'items':list_assets(request.app.state.runtime.context(context_id)['scope'])}


@router.get('/api/visualizations/{visualization_id}')
def read_configuration(visualization_id:str,request:Request,context_id:str,revision:int|None=None):
    """读取固定修订；不创建报告表现或重新推荐方法。"""
    return read_asset(request.app.state.runtime.context(context_id)['scope'],visualization_id,revision)


@router.post('/api/visualizations',status_code=201)
def save_configuration(request:Request,payload:dict=Body(...)):
    """来源身份校验后保存当前三维配置。"""
    return save_scoped(request.app.state.runtime.context(payload.get('context_id')),payload)


@router.post('/api/visualizations/{visualization_id}/exports', status_code=202)
def export_task_visualization(visualization_id: str, request: Request, payload: dict = Body(...)):
    """显式生成固定修订输出。"""
    runtime = request.app.state.runtime
    return runtime.exports.create(runtime.context(payload.get('context_id')), visualization_id, payload['revision'], payload['options'])



@router.get('/api/visualizations/{visualization_id}/exports/{export_id}')
def export_status(visualization_id: str, export_id: str, request: Request, context_id: str):
    """输出状态与保存修订独立。"""
    from . import get_export
    return get_export(request.app.state.runtime.context(context_id)['scope'], visualization_id, export_id)



@router.post('/api/visualizations/{visualization_id}/exports/{export_id}/cancel')
def cancel_export(visualization_id: str, export_id: str, request: Request, payload: dict = Body(...)):
    """取消任务输出。"""
    runtime = request.app.state.runtime
    return runtime.exports.cancel(runtime.context(payload.get('context_id'))['scope'], visualization_id, export_id)



@router.get('/api/visualizations/{visualization_id}/exports/{export_id}/files/{name}')
def download_export(visualization_id: str, export_id: str, name: str, request: Request, context_id: str):
    """只下载成功清单中的文件，禁止任意路径访问。"""
    from fastapi.responses import FileResponse
    from . import get_export, export_root
    scope = request.app.state.runtime.context(context_id)['scope']
    manifest = get_export(scope, visualization_id, export_id)
    if manifest['status'] != 'succeeded' or name not in [f['name'] for f in manifest['files']]:
        raise ValueError('export_file_not_committed')
    return FileResponse(export_root(scope, visualization_id, export_id)/name, filename=name)



@router.post('/api/visualizations/{visualization_id}/recordings')
async def upload_recording(visualization_id: str, request: Request, context_id: str, revision: int):
    """显式录制上传到当前任务。"""
    from . import recording
    content = bytearray()
    async for chunk in request.stream():
        content.extend(chunk)
        if len(content) > 256*1024*1024:
            raise ValueError('recording_too_large')
    return recording(request.app.state.runtime.context(context_id)['scope'], visualization_id, revision, bytes(content))

