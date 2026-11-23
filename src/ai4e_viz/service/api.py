"""独立三维工作台装配：网格输入、配置、物理会话和静态前端。"""
import asyncio
import secrets
from contextlib import asynccontextmanager,suppress
from fastapi import FastAPI,HTTPException,Header
from pydantic import BaseModel, ConfigDict, Field
from fastapi.responses import JSONResponse,RedirectResponse
from fastapi.staticfiles import StaticFiles
from ai4e_viz.infrastructure.config import REPOSITORY_ROOT
from ai4e_viz.modules.dataAssets.api import router as inputs
from ai4e_viz.modules.visIO.api import router as configurations
from ai4e_viz.modules.visPhysField.api import router as physical
from .runtime import Runtime


@asynccontextmanager
async def lifespan(app):
    """定期回收断连会话，退出时关闭工作进程。"""
    async def reap():
        """按原工作台的租约策略回收独立 Trame 进程。"""
        while True:
            await asyncio.sleep(30)
            app.state.runtime.sessions.reap()
    task=asyncio.create_task(reap())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        app.state.runtime.shutdown()


app=FastAPI(title='Dojo 三维物理场工作台',lifespan=lifespan)
app.state.runtime=Runtime()
for router in (inputs,configurations,physical):
    app.include_router(router)


@app.exception_handler(ValueError)
async def invalid(request,exc):
    """配置冲突与参数错误保留可读协议。"""
    return JSONResponse({'detail':str(exc)},status_code=409 if 'conflict' in str(exc) else 422)


@app.exception_handler(KeyError)
@app.exception_handler(FileNotFoundError)
async def missing(request,exc):
    """缺失来源或配置不冒充成功。"""
    return JSONResponse({'detail':str(exc)},status_code=404)


@app.exception_handler(PermissionError)
async def forbidden(request,exc):
    """读取权限错误对使用者可见，响应不泄露机器路径。"""
    return JSONResponse({'detail':'服务没有读取该文件或目录的权限'},status_code=403)


@app.get('/api/health')
def health():
    """只报告独立工作台进程可用，不初始化平台示例目录。"""
    return {'ok':True,'service':'dojo-physical-workbench'}


@app.get('/api/bootstrap')
def bootstrap():
    """向独立浏览器交接启动时绑定的不透明上下文。"""
    identity=getattr(app.state,'default_context_id',None)
    if not identity:
        raise HTTPException(503,'请通过启动 context 提供网格来源。')
    return {'context_id':identity}


@app.get('/api/contexts/{identity}')
def context_summary(identity:str):
    """只公开来源身份和保存作用域，不暴露机器路径。"""
    value=app.state.runtime.context(identity)
    return {'context_id':identity,'username':value.get('username'),'sources':value['sources'],'target':{key:value.get('scope',{}).get(key) for key in ('project_id','task_id','writable')}}


class ContextGrant(BaseModel):
    """可信调用方为单次工作台授权，浏览器不得自行登记目录。"""
    model_config = ConfigDict(extra='forbid')
    username: str = Field(min_length=1, max_length=128)
    file_roots: dict = Field(default_factory=dict)
    scope: dict = Field(default_factory=dict)
    sources: list[dict] = Field(default_factory=list)
    bindings: list[dict] = Field(default_factory=list)


@app.post('/api/contexts', status_code=201)
def register_context(body: ContextGrant, authorization: str = Header(default='')):
    """仅可信宿主持控制凭据注册用户目录，返回定向交付的工作台能力。"""
    expected = ('Bearer ' + app.state.runtime.control_token).encode()
    if not secrets.compare_digest(authorization.encode(), expected):
        raise HTTPException(403, '需要可信宿主授权')
    value = app.state.runtime.register(body.model_dump())
    return {**value, 'workspace_url': '/workspace/?context=' + value['context_id']}


@app.get('/')
def home():
    """稳定入口直接打开三维工作台。"""
    return RedirectResponse('/workspace/')


app.mount('/workspace',StaticFiles(directory=REPOSITORY_ROOT/'trameUI/client',html=True),name='physical-workbench')
