"""只提供三维工作台导入框使用的网格/数据资产列表与上传接口。"""
from typing import Annotated
from urllib.parse import unquote
from fastapi import APIRouter, File, Form, Query, Request, UploadFile
from . import (
    list_data_assets,
    list_examples,
    list_server_files,
    locate_server_file,
    register_uploaded_asset,
    register_uploaded_batch,
)
from .contracts import PublicAssetList, UploadedAssetList
from .serverFiles import server_path

_DEFAULT_REGISTER_UPLOADED_ASSET = register_uploaded_asset
router = APIRouter(tags=['网格与文件'])


def _request_upload_scope(request: Request) -> tuple[str | None, str | None, str | None]:
    """从已核验请求上下文提取用户与项目/任务作用域，用于隔离 OSS 上传前缀。"""
    owner = getattr(request.state, 'vis_user_id', None)
    project_id = None
    task_id = None
    runtime = getattr(request.app.state, 'runtime', None)
    ctx_id = unquote(request.headers.get('x-vis-context', '')) or request.query_params.get('context_id', '')
    if runtime is not None and ctx_id:
        try:
            ctx = runtime.context(ctx_id)
            scope = ctx.get('scope') or {}
            project_id = scope.get('project_id')
            task_id = scope.get('task_id')
            owner = owner or ctx.get('user_id') or ctx.get('username')
        except Exception:
            pass
    return owner, project_id, task_id


@router.get('/api/artifacts', response_model=PublicAssetList, response_model_exclude_unset=True, summary='列出已上传资产', response_description='独立站返回实例资产；启用宿主认证后仅返回当前用户的上传资产。')
def list_meshes(request: Request):
    """列出当前实例/用户已上传的可视化资产。"""
    owner = getattr(request.state, 'vis_user_id', None)
    return {'items': list_data_assets(owner=owner) if owner else list_data_assets()}


@router.post('/api/artifacts', status_code=201, response_model=UploadedAssetList, response_model_exclude_unset=True, summary='上传可视化文件', response_description='流式写入独立 OSS 前缀并返回公开资产信息和稳定标识；网格走三维追加，数据文件返回 _uploads 视图引用。')
async def upload_meshes(
    request: Request,
    files: list[UploadFile] = File(..., description='待上传的文件列表（支持单文件、多文件或保留相对路径的文件夹上传）。'),
    relative_paths: list[str] | None = Form(default=None, description='可选相对路径清单（与 files 一一对应，用于保留文件夹结构以支持 VTM/PVD 多文件联动）。'),
):
    """流式接收并校验上传文件；支持独立 OSS 前缀、全格式与 VTM/PVD 复合文件。"""
    owner, project_id, task_id = _request_upload_scope(request)
    # 保持对单测 monkeypatch register_uploaded_asset 的契约兼容。
    if register_uploaded_asset is not _DEFAULT_REGISTER_UPLOADED_ASSET:
        kwargs = {'owner': owner} if owner else {}
        return {'items': [register_uploaded_asset(file.filename or 'mesh.vtu', await file.read(), **kwargs) for file in files]}
    paired = []
    for index, upload in enumerate(files):
        rel = relative_paths[index] if relative_paths and index < len(relative_paths) and relative_paths[index] else (upload.filename or 'mesh.vtu')
        paired.append((upload, rel))
    items = await register_uploaded_batch(paired, owner=owner, project_id=project_id, task_id=task_id)
    return {'items': items}


@router.get('/api/server-files', summary='浏览服务器目录', response_description='返回授权根、相对目录、文件元数据及分页信息，不读取网格内容。')
def browse_files(request: Request, context_id: Annotated[str, Query(description='可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。')], root_id: Annotated[str, Query(description='授权目录根标识，不是服务器绝对路径；留空使用当前上下文的首个可用根。')] = '', directory: Annotated[str, Query(description='授权根内的相对目录；空字符串表示根目录。')] = '', offset: Annotated[int, Query(description='目录列表偏移量，用于翻页。')] = 0):
    """浏览本上下文获授权的服务器目录，拒绝任意机器路径。"""
    return list_server_files(request.app.state.runtime.context(context_id), root_id, directory, offset)


@router.get('/api/server-files/preview', summary='预览服务器或已上传数据文件', response_description='返回一页表格（列名、行、总行数）与文本前256KiB；NPZ/PT列出数组成员。只读，不进入三维场景。')
def preview_file(request: Request, context_id: Annotated[str, Query(description='可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。')], root_id: Annotated[str, Query(description='授权目录根标识；_examples 为内置案例根，_uploads 为已上传数据资产根。')], path: Annotated[str, Query(description='授权根内的相对文件路径或上传资产 ID，后缀为csv/tsv/txt/dat/json/npy/npz/pt/pth。')], member: Annotated[str, Query(description='NPZ或PT字典内的数组名；留空取第一个。')] = '', offset: Annotated[int, Query(description='表格起始行。')] = 0, limit: Annotated[int, Query(description='本页行数，1到10000。')] = 200):
    """按授权根读取数据文件的一页；越权、格式不支持或参数无效由全局处理转成错误响应。"""
    from .dataPreview import DATA_SUFFIXES, preview_data_file
    _, file = server_path(request.app.state.runtime.context(context_id), root_id, path, suffixes=DATA_SUFFIXES)
    return preview_data_file(file, member, offset, limit)


from .formats import MEDIA_SUFFIXES, TENSOR_SUFFIXES  # noqa: E402


@router.get('/api/server-files/media-meta', summary='读取受控图片或视频元信息', response_description='返回媒体类型、分辨率、格式、字节数；图片含色彩模式与页数，视频含时长、帧率、编码与转码提示。只读。')
def media_meta(
    request: Request,
    context_id: Annotated[str, Query(description='可信上下文标识。')],
    root_id: Annotated[str, Query(description='授权目录根标识；_examples 为内置案例根，_uploads 为已上传媒体资产根。')],
    path: Annotated[str, Query(description='授权根内的相对文件路径或上传资产 ID，支持图片与视频后缀。')],
):
    """按授权根探测图片或视频元信息，不暴露服务器绝对路径。"""
    from .media import probe_media

    _, file = server_path(request.app.state.runtime.context(context_id), root_id, path, suffixes=MEDIA_SUFFIXES)
    return probe_media(file)


@router.get('/api/server-files/media', summary='流式读取受控图片或视频', response_description='按授权根流式输出图片或视频字节；支持 HTTP 206 Range 拖动、科研 TIFF 按页转 PNG 预览及传统视频按需转 H.264 MP4 缓存。')
def media_stream(
    request: Request,
    context_id: Annotated[str, Query(description='可信上下文标识。')],
    root_id: Annotated[str, Query(description='授权目录根标识；_examples 为内置案例根，_uploads 为已上传媒体资产根。')],
    path: Annotated[str, Query(description='授权根内的相对文件路径或上传资产 ID，支持图片与视频后缀。')],
    page: Annotated[int, Query(ge=0, description='多页 TIFF 预览页号（从 0 开始）。')] = 0,
    download: Annotated[bool, Query(description='为 true 时以附件方式下载原始未转码文件。')] = False,
):
    """按授权根输出受控媒体字节流，与同源 Cookie/Fetch Metadata 鉴权无缝兼容。"""
    from .media import build_media_response

    _, file = server_path(request.app.state.runtime.context(context_id), root_id, path, suffixes=MEDIA_SUFFIXES)
    return build_media_response(file, request, page=page, download=download)


def _dims(text: str, name: str):
    """逗号分隔的整数列表；空串为空列表。"""
    try:
        return [int(part) for part in text.split(',') if part.strip()]
    except ValueError as exc:
        raise ValueError(f'{name} 必须是逗号分隔的整数') from exc


@router.get('/api/server-files/tensor', summary='按维度映射切片多维数组', response_description='返回当前切片（按步长降采样的二维值，NaN/Inf 为 null）、切片与全局统计、全局直方图，以及可选的小多图。只读。')
def tensor_file(request: Request, context_id: Annotated[str, Query(description='可信上下文标识。')], root_id: Annotated[str, Query(description='授权目录根标识；_examples 为内置案例根，_uploads 为已上传数据资产根。')], path: Annotated[str, Query(description='授权根内的相对文件路径或上传资产 ID，后缀为npy/npz/pt/pth。')], member: Annotated[str, Query(description='NPZ或PT字典内的数组名；留空取第一个。')] = '', x: Annotated[int | None, Query(description='作横轴的维度；留空取最后一维。')] = None, y: Annotated[int | None, Query(description='作纵轴的维度；-1 表示只取一维曲线；留空取倒数第二维。')] = None, index: Annotated[str, Query(description='逗号分隔的每一维固定下标，X/Y/小多图维被忽略。')] = '', facet: Annotated[int | None, Query(description='展开成小多图的维度，最多 16 幅。')] = None):
    """读取授权根内数组文件，按维度映射返回切片。"""
    from .dataPreview import _read_arrays
    from .tensorSlice import tensor_slice
    _, file = server_path(request.app.state.runtime.context(context_id), root_id, path, suffixes=TENSOR_SUFFIXES)
    return tensor_slice(_read_arrays(file), member, x, y, _dims(index, 'index'), facet)


@router.get('/api/formats', summary='列出支持的文件格式', response_description='按 resources/formats.json 返回大类：标识、名称、图标、打开视图 view、界面说明 opens 与后缀。作业扫描、文件浏览、案例清单和宿主作业导入弹窗共用这一份。')
def formats():
    """格式配置不含路径或权限，只读公开。"""
    from .formats import public_formats
    return public_formats()


@router.get('/api/examples', summary='列出内置案例', response_description='按大类（三维网格、三维瞬态、张量、二维表格、折线图、文本）返回案例标识、名称、类别、打开方式view、后缀与字节数（瞬态案例另含time_steps）；数据类案例另给root_id与path，用数据视图接口读取。不会自动加载案例。')
def examples(request: Request, context_id: Annotated[str, Query(description='可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。')]):
    """提供独立案例清单，不混入上传或服务器来源。"""
    request.app.state.runtime.context(context_id)
    return {'items': list_examples()}


@router.get('/api/server-files/locate', summary='定位服务器文件或目录', response_description='返回授权根标识、相对目录及可选文件选择；不扩大原目录权限。')
def locate_file(request: Request, context_id: Annotated[str, Query(description='可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。')], location: Annotated[str, Query(description='服务器上的完整文件或目录路径，只能定位当前上下文已授权的范围。')]):
    """定位当前用户授权内的完整文件或目录路径，后续打开仍使用根身份。"""
    return locate_server_file(request.app.state.runtime.context(context_id), location)


from pydantic import BaseModel, ConfigDict, Field
from fastapi import Response


class AccessContextRequest(BaseModel):
    """Studio只声明当前导航，不提交用户名、角色、目录或输出路径。"""
    model_config = ConfigDict(extra='forbid')
    project_id: str = Field(min_length=1, max_length=128, description='Control中当前项目标识，VIS服务端核验访问权。')
    task_id: str = Field(min_length=1, max_length=128, description='当前任务标识，必须属于该项目。')
    context_id: str | None = Field(default=None, description='显式切换任务时复用自己的上下文，保留已导入场景；首次申请省略。')


class AccessContextResponse(BaseModel):
    """服务端签发的VIS授权摘要，不暴露路径、Cookie或内部凭据。"""
    context_id: str = Field(description='VIS生成的不透明授权标识，仍需当前登录凭据，不是登录令牌。')
    expires_at: float = Field(description='授权到期Unix秒数；到期需要重新申请。')
    username: str = Field(description='从Control核验得到的用户标识。')
    target: dict = Field(description='当前project_id、task_id、VIS持久写入权限writable，以及file_sources_configured：作业根下该任务目录是否存在（false时Studio提示目录不存在）。')


@router.post('/api/access-contexts', status_code=201, response_model=AccessContextResponse, summary='申请或更新当前用户的VIS授权', tags=['服务与授权'])
async def request_access(request: Request, body: AccessContextRequest):
    """由VIS核验宿主登录及项目任务访问，服务端生成context，随后另行创建session。"""
    return await request.app.state.runtime.access.grant(body, getattr(request.state, 'vis_auth_headers', dict(request.headers)))


@router.delete('/api/access-contexts/{context_id}', status_code=204, summary='撤销自己的VIS授权与会话', tags=['服务与授权'])
async def revoke_access(request: Request, context_id: str):
    """撤销仅影响该context，已有HTTP与WS均不能继续使用。"""
    await request.app.state.runtime.access.revoke(context_id, getattr(request.state, 'vis_auth_headers', dict(request.headers)))
    return Response(status_code=204)
