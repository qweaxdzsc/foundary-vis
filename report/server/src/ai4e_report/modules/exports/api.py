"""发布历史、固定修订导出、状态及受任务权限保护的下载。"""
from typing import Literal
from fastapi import APIRouter, Request, Response
from pydantic import Field
from ...contracts.document import Contract, Identifier
from ...service.access import Permission

router = APIRouter(prefix='/report/api/projects/{project}/tasks/{task}/reports/{report_id}', tags=['报告交付'])


class FixedCommand(Contract):
    """固定调用意图和草稿修订，不能悄悄导出另一个版本。"""
    request_id: Identifier
    expected_revision: int = Field(ge=1)


class ExportCommand(FixedCommand):
    """只允许已有导出格式，发布版选择同样受报告权限控制。"""
    format: Literal['html', 'pdf', 'zip', 'docx', 'pptx']
    publication: Identifier | None = None


@router.get('/publications')
def publications(request: Request, access: Permission, report_id: str):
    """返回当前任务报告的发布目录。"""
    return request.app.state.exports.publications(access.actor, report_id)


@router.post('/publications', status_code=201)
def publish(request: Request, access: Permission, report_id: str, body: FixedCommand):
    """发布为不可改写版本，不自动对外公开。"""
    return request.app.state.exports.publish(access.actor, report_id, body.expected_revision, body.request_id, credentials=access.credentials)


@router.get('/publications/{identity}/file')
def publication_file(request: Request, access: Permission, report_id: str, identity: str):
    """以附件下载历史HTML，避免在应用域执行离线脚本。"""
    return Response(request.app.state.exports.publication_html(access.actor, report_id, identity), media_type='text/html', headers={'Content-Disposition': 'attachment; filename="report-publication.html"'})


@router.get('/publications/{identity}/view')
def publication_view(request: Request, access: Permission, report_id: str, identity: str):
    """历史阅读保留任务鉴权，CSP沙箱隔离应用域且内容永远取固定HTML。"""
    return Response(request.app.state.exports.publication_html(access.actor, report_id, identity), media_type='text/html', headers={'Content-Security-Policy': "sandbox allow-scripts allow-downloads; frame-ancestors 'self'; object-src 'none'; base-uri 'none'"})


@router.post('/exports', status_code=202)
async def create_export(request: Request, access: Permission, report_id: str, body: ExportCommand):
    """导出允许阅读成员发起，202只是受理。"""
    return await request.app.state.exports.create(access.actor, report_id, body.expected_revision, body.format, body.request_id, body.publication, credentials=access.credentials)


@router.get('/exports/{identity}')
def export_status(request: Request, access: Permission, report_id: str, identity: str):
    """查询当前报告的固定修订导出状态。"""
    return request.app.state.exports.read(access.actor, report_id, identity)


@router.get('/exports/{identity}/file')
async def export_file(request: Request, access: Permission, report_id: str, identity: str):
    """下载只从成功清单取字节，文件名不来自客户端。"""
    format, content = request.app.state.exports.download(access.actor, report_id, identity)
    await access.credentials.recheck()
    media = {'html': 'text/html', 'pdf': 'application/pdf', 'zip': 'application/zip', 'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'pptx': 'application/vnd.openxmlformats-officedocument.presentationml.presentation'}[format]
    return Response(content, media_type=media, headers={'Content-Disposition': f'attachment; filename="report.{format}"'})
