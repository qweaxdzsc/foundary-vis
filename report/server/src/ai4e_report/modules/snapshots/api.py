"""固化操作、读取及文件下载协议，所有入口绑定任务权限。"""
from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import Field

from ...contracts import Job, SourceRef
from ...contracts.document import Contract, Identifier
from ...service.access import Permission

router = APIRouter(prefix='/report/api/projects/{project}/tasks/{task}/reports/{report_id}', tags=['报告快照'])


class SnapshotRequest(Contract):
    """服务端白名单确定生产器，客户端不能提交脚本或任意URL。"""
    request_id: Identifier
    kind: Literal['job-info', 'steps', 'environment', 'key-metrics', 'workflow-canvas', 'parameters', 'yaml', 'metric-curve', 'image', 'table', 'visualization', 'scene3d', 'video']
    job: Job
    sources: list[SourceRef] = Field(default_factory=list, max_length=8)


@router.post('/snapshots', status_code=202)
async def create_snapshot(request: Request, access: Permission, report_id: str, body: SnapshotRequest):
    """异步收集完整数据；202只是操作已受理。"""
    return await request.app.state.snapshots.create(access.actor, access.credentials, report_id, body.request_id, body.model_dump(exclude={'request_id'}))


@router.get('/snapshots/{identity}')
def read_snapshot(request: Request, access: Permission, report_id: str, identity: str):
    """只有当前报告实际引用的已提交内容可以读取。"""
    return request.app.state.snapshots.read(access.actor, report_id, identity)


@router.get('/snapshots/{identity}/files/{name}')
def read_file(request: Request, access: Permission, report_id: str, identity: str, name: str):
    """根据成功清单下载字节，不公开裸文件系统路径。"""
    metadata, data = request.app.state.snapshots.file(access.actor, report_id, identity, name)
    return Response(data, media_type=metadata.get('media_type', 'application/octet-stream'))


@router.get('/operations/{identity}')
def operation(request: Request, access: Permission, report_id: str, identity: str):
    """返回可恢复状态和点数/页数，不返回检查点或凭据。"""
    return request.app.state.snapshots.operation(access.actor, report_id, identity)


@router.post('/operations/{identity}/resume', status_code=202)
async def resume(request: Request, access: Permission, report_id: str, identity: str):
    """新登录后使用当前用户凭据续取。"""
    return await request.app.state.snapshots.resume(access.actor, access.credentials, report_id, identity)


@router.post('/operations/{identity}/cancel')
async def cancel(request: Request, access: Permission, report_id: str, identity: str):
    """取消不会删除旧快照或撤下已有元素。"""
    return await request.app.state.snapshots.cancel(access.actor, report_id, identity)


@router.post('/uploads', status_code=201)
async def upload(request: Request, access: Permission, report_id: str, kind: Literal['image', 'video']):
    """原始请求流有总量限制；内容真实探测，不接收文件系统路径。"""
    from ...infrastructure.errors import ReportError
    access.actor.require_edit()
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > request.app.state.settings.max_snapshot_bytes:
            raise ReportError('upload_too_large', '上传媒体超过报告实例大小限制', 413)
        chunks.append(chunk)
    await access.credentials.recheck()
    import asyncio
    return await asyncio.to_thread(request.app.state.snapshots.upload, access.actor, report_id, b''.join(chunks), kind, credentials=access.credentials)
