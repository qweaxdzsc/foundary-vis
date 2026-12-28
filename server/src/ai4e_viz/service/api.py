"""独立VIS后端装配：统一业务HTTP与Trame渲染通信，不内置工作台前端。"""
from typing import Annotated
from fastapi import Path, Query, Body
import asyncio
import secrets
from contextlib import asynccontextmanager,suppress
from fastapi import FastAPI,HTTPException,Header
from pydantic import BaseModel, ConfigDict, Field
from fastapi.responses import JSONResponse,RedirectResponse
from ai4e_viz.modules.dataAssets.api import router as inputs
from ai4e_viz.modules.visIO.api import router as configurations
from ai4e_viz.modules.visPhysField.api import router as physical
from .runtime import Runtime
from .access import AccessMiddleware
from ai4e_viz.modules.dataAssets import AccessDenied, access_enabled
from ai4e_viz.modules.visSession import WorkspaceLockedError, WorkspaceRestoreIncomplete


@asynccontextmanager
async def lifespan(app):
    """定期回收断连会话，退出时关闭工作进程。"""
    async def reap():
        """按原工作台的租约策略回收独立 Trame 进程。"""
        while True:
            await asyncio.sleep(30)
            app.state.runtime.access.reap()
            app.state.runtime.sessions.reap()
    if access_enabled():
        app.state.runtime.sessions.enable_standby()
    task=asyncio.create_task(reap())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        app.state.runtime.shutdown()


app=FastAPI(
    title='AI4E 可视化后端接口',
    description='独立可视化后端：统一提供网格来源、科学场景、分析、保存与输出接口。React工作台、脚本及后续Agent复用同一业务能力。\n\n先取得可信context_id，再创建工作区并执行命令或查询。目录权限由可信上下文决定；控制令牌仅用于受控登记，不应交给浏览器。\n\nSwagger只列HTTP接口。事件WebSocket、Trame/WSLink几何与图像、实时相机协议另见仓库docs/api/README.md和contracts/rendering.json。',
    openapi_tags=[
        {'name':'服务与授权','description':'服务存活、默认上下文与可信宿主目录授权；不替代生产登录。'},
        {'name':'网格与文件','description':'上传网格、浏览和定位授权服务器文件、查询内置案例。'},
        {'name':'物理场会话','description':'工作区生命周期、统一业务命令、只读查询及双模式渲染连接。'},
        {'name':'配置与导出','description':'配置固定修订、图片/表格/动画输出、取消和下载。'},
    ], lifespan=lifespan)
app.state.runtime=Runtime()
app.add_middleware(AccessMiddleware)
for router in (inputs,configurations,physical):
    app.include_router(router)


@app.exception_handler(WorkspaceRestoreIncomplete)
async def incomplete_workspace(request, exc):
    """工作区读取、导出与会话创建使用同一份受控恢复诊断。"""
    return JSONResponse({'code':'workspace_restore_incomplete','issues':exc.issues}, status_code=409)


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


@app.exception_handler(WorkspaceLockedError)
async def workspace_locked(request, exc):
    """任务单人编辑锁冲突或栅栏令牌过期，统一返回 423 Locked 与最新锁快照。"""
    return JSONResponse(
        {
            'detail': exc.message,
            'code': exc.code,
            'lock': exc.lock,
            'error': {'code': exc.code, 'message': exc.message, 'lock': exc.lock},
        },
        status_code=exc.status,
    )


@app.get('/api/health', summary='检查后端存活', response_description='返回独立VIS进程存活信息；不代表VTK、GPU或文件系统已验收。', tags=['服务与授权'])
def health():
    """只报告独立工作台进程可用，不初始化平台示例目录。"""
    return {'ok':True,'service':'dojo-physical-workbench'}


@app.get('/api/bootstrap', summary='获取默认启动上下文', response_description='返回启动时登记的context_id；没有默认上下文时返回503。', tags=['服务与授权'])
def bootstrap():
    """向独立浏览器交接启动时绑定的不透明上下文。"""
    identity=getattr(app.state,'default_context_id',None)
    if not identity:
        raise HTTPException(503,'请通过启动 context 提供网格来源。')
    return {'context_id':identity}


@app.get('/api/contexts/{identity}', summary='读取授权上下文摘要', response_description='返回用户、来源身份和项目任务摘要，不返回服务器目录或控制凭据。', tags=['服务与授权'])
def context_summary(identity:Annotated[str, Path(description='可信授权上下文标识，由启动配置或受控登记取得。')]):
    """只公开来源身份和保存作用域，不暴露机器路径。"""
    value=app.state.runtime.context(identity)
    return {'context_id':identity,'username':value.get('username'),'sources':value['sources'],'target':{key:value.get('scope',{}).get(key) for key in ('project_id','task_id','writable')}}


class ContextGrant(BaseModel):
    """可信调用方为单次工作台授权，浏览器不得自行登记目录。"""
    model_config = ConfigDict(extra='forbid')
    username: str = Field(min_length=1, max_length=128, description='可信调用方提供的用户标识；本字段本身不是登录凭据。')
    file_roots: dict = Field(default_factory=dict, description='本次允许浏览的目录清单，根标识映射到name/path。省略继承环境默认，空对象禁止浏览；覆盖而非追加。')
    scope: dict = Field(default_factory=dict, description='保存和输出作用域，包含root及项目、任务身份；由可信宿主指定，不向普通浏览器开放登记权限。')
    sources: list[dict] = Field(default_factory=list, description='初始受控网格来源清单；空列表创建空工作区。')
    job_results: list[dict] = Field(default_factory=list, description='可信宿主授权的作业产物索引，包含项目任务版本作业及根身份和相对文件名；不得由普通浏览器登记。')
    bindings: list[dict] = Field(default_factory=list, description='资源引用到真实存储的可信绑定，仅供后端解析。')


@app.post('/api/contexts', status_code=201, summary='登记可信用户与目录权限', response_description='返回本进程有效的context_id和工作台地址；需要服务器控制凭据，不是登录接口。', tags=['服务与授权'])
def register_context(body: Annotated[ContextGrant, Body(description='当前操作的请求体，字段与约束见下方模型。')], authorization: str = Header(default='', description='可信宿主控制凭据，格式为Bearer加空格和AI4E_VIS_CONTROL_TOKEN；不要交给普通浏览器。')):
    """仅可信宿主持控制凭据注册用户目录，返回定向交付的工作台能力。"""
    expected = ('Bearer ' + app.state.runtime.control_token).encode()
    if not secrets.compare_digest(authorization.encode(), expected):
        raise HTTPException(403, '需要可信宿主授权')
    value = app.state.runtime.register(body.model_dump(exclude_unset=True))
    return {**value, 'workspace_url': '/workspace/?context=' + value['context_id']}


@app.get('/', summary='跳转至工作台入口', response_description='重定向到/workspace/；完整页面由独立React前端提供。', tags=['服务与授权'])
def home():
    """稳定入口交给前端部署边界，后端本身不伪装可用工作台。"""
    return RedirectResponse('/workspace/')


@app.get('/workspace', summary='提示使用独立React前端', response_description='后端不提供工作台HTML，实际返回503及frontend_not_served错误。', tags=['服务与授权'])
@app.get('/workspace/{path:path}', summary='提示使用独立React前端', response_description='后端不提供工作台HTML，实际返回503及frontend_not_served错误。', tags=['服务与授权'])
def frontend_not_served(path: str = ''):
    """前端由独立React部署提供；误连纯API入口时明确报告不可用。"""
    return JSONResponse({'error': {'code': 'frontend_not_served',
                                  'message': '请通过独立React工作台入口访问可视化界面。'}}, status_code=503)


@app.exception_handler(AccessDenied)
async def access_denied(request, exc):
    """动态授权失败以明确状态返回，不泄露上游凭据。"""
    return JSONResponse({'detail':exc.code}, status_code=exc.status, headers={'Cache-Control':'private, no-store'})


@app.delete('/api/contexts/{identity}', status_code=204, summary='可信控制方撤销指定VIS授权', tags=['服务与授权'])
def revoke_trusted_context(identity:Annotated[str, Path(description='需要撤销的context_id，可用于权限收回或目录策略变更。')], x_control_token:str=Header('',description='服务端控制令牌，不得交给浏览器。')):
    """仅服务器控制令牌可以撤销其他用户的授权，旧会话同时释放。"""
    from fastapi import Response
    if not secrets.compare_digest(x_control_token.encode(), app.state.runtime.control_token.encode()):
        raise HTTPException(403,'vis_control_token_required')
    app.state.runtime.access.revoke_trusted(identity)
    return Response(status_code=204)
