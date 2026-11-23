"""只提供三维工作台导入框使用的网格列表与上传接口。"""
from fastapi import APIRouter,File,UploadFile,Request
from . import list_data_assets,register_uploaded_asset,list_server_files,list_examples

router=APIRouter(tags=['mesh-input'])


@router.get('/api/artifacts')
def list_meshes():
    """列出当前独立实例中上传的网格。"""
    return {'items':list_data_assets()}


@router.post('/api/artifacts',status_code=201)
async def upload_meshes(files:list[UploadFile]=File(...)):
    """使用原工作台上传表单登记网格文件。"""
    return {'items':[register_uploaded_asset(file.filename or 'mesh.vtu',await file.read()) for file in files]}


@router.get('/api/server-files')
def browse_files(request:Request, context_id:str, root_id:str='', directory:str='', offset:int=0):
    """浏览本上下文获授权的服务器目录，拒绝任意机器路径。"""
    return list_server_files(request.app.state.runtime.context(context_id),root_id,directory,offset)


@router.get('/api/examples')
def examples(request:Request, context_id:str):
    """提供独立案例清单，不混入上传或服务器来源。"""
    request.app.state.runtime.context(context_id)
    return {'items':list_examples()}
