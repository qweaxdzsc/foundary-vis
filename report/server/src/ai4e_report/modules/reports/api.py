"""报告HTTP协议适配，不在路由执行SQL。"""
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field

from ...contracts.document import Contract, Document, Identifier
from ...service.access import Permission

router = APIRouter(prefix='/report/api/projects/{project}/tasks/{task}', tags=['任务报告'])


class Command(Contract):
    """所有修改都有稳定请求身份，便于安全重试。"""
    request_id: Identifier


class RevisionCommand(Command):
    """基于已读取修订的修改意图。"""
    expected_revision: int = Field(ge=1)


class CreateReport(Command):
    """第一次实际编辑时提交初始文档。"""
    name: str = Field(default='未命名报告', min_length=1, max_length=200)
    document: Document = Field(default_factory=Document)


class SaveDraft(RevisionCommand):
    """保存布局、设置与快照引用。"""
    document: Document
    name: str | None = Field(default=None, min_length=1, max_length=200)


class RenameReport(RevisionCommand):
    """带修订的名称修改。"""
    name: str = Field(min_length=1, max_length=200)


class ReportMetadata(Contract):
    """可检索报告元数据，不把整个文档塞进列表。"""
    id: str
    project_id: str
    task_id: str
    name: str
    revision: int
    created_by: str
    updated_by: str
    created_at: str
    updated_at: str
    deleted_at: str | None


class ReportRecord(ReportMetadata):
    """详情与保存响应的完整类型契约。"""
    document: Document
    capabilities: dict[str, bool] = Field(default_factory=dict)


class ReportListItem(ReportMetadata):
    """列表显示已加载作业的检索投影。"""
    jobs: list[dict[str, str | None]]


class ReportPage(Contract):
    """每页20份的查询结果。"""
    items: list[ReportListItem]
    total: int
    page: int
    page_size: int


@router.get('/context')
def task_context(request: Request, access: Permission):
    """筛选和可编辑状态不由宿主角色或当前列表页推断。"""
    return request.app.state.reports.context(access.actor)


@router.get('/reports', response_model=ReportPage)
def list_reports(request: Request, access: Permission, q: str = Query(default='', max_length=200), version: list[str] = Query(default=[]), updater: str | None = None, deleted: bool = False, sort: str = 'updated_at', direction: str = 'desc', page: int = Query(default=1, ge=1, le=100000)):
    """查询当前任务的报告，权限和范围由依赖确定。"""
    return request.app.state.reports.list(access.actor, query=q, versions=version, updater=updater, deleted=deleted, sort=sort, direction=direction, page=page)


@router.post('/reports', status_code=201, response_model=ReportRecord)
async def create_report(request: Request, access: Permission, body: CreateReport):
    """创建第一份非空意图的报告，后端仍验证完整文档。"""
    access.actor.require_edit()
    await request.app.state.catalog.validate_jobs(access.actor, access.credentials, body.document.jobs)
    await access.credentials.recheck()
    return request.app.state.reports.create(access.actor, body.name, body.document, body.request_id)


@router.get('/reports/{identity}', response_model=ReportRecord)
def read_report(request: Request, access: Permission, identity: str):
    """只读当前任务中的报告，不向其他任务泄露存在性。"""
    result = request.app.state.reports.read(access.actor, identity)
    result['capabilities'] = {'edit': access.actor.can_edit and not access.actor.archived, 'export': access.actor.can_export}
    return result


@router.put('/reports/{identity}/draft', response_model=ReportRecord)
async def save_draft(request: Request, access: Permission, identity: str, body: SaveDraft):
    """原子保存草稿并交还新修订。"""
    access.actor.require_edit()
    await request.app.state.catalog.validate_jobs(access.actor, access.credentials, body.document.jobs)
    await access.credentials.recheck()
    if access.credentials.grant:
        from .mutation_policy import check_replacement
        current = request.app.state.reports.read(access.actor, identity)
        if current['revision'] == body.expected_revision:
            check_replacement(current, body.document)
    return request.app.state.reports.save(access.actor, identity, body.expected_revision, body.document, body.request_id, name=body.name)


@router.patch('/reports/{identity}', response_model=ReportRecord)
async def rename_report(request: Request, access: Permission, identity: str, body: RenameReport):
    """重命名也不得覆盖其他编辑者修订。"""
    await access.credentials.recheck()
    return request.app.state.reports.rename(access.actor, identity, body.expected_revision, body.name, body.request_id)


@router.post('/reports/{identity}/duplicate', status_code=201, response_model=ReportRecord)
async def duplicate_report(request: Request, access: Permission, identity: str, body: Command):
    """复制布局与引用，不复制快照文件。"""
    await access.credentials.recheck()
    return request.app.state.reports.duplicate(access.actor, identity, body.request_id)


@router.delete('/reports/{identity}', response_model=ReportRecord)
def delete_report(request: Request, access: Permission, identity: str, body: RevisionCommand):
    """软删除后仍保留恢复所需资源。"""
    return request.app.state.reports.deletion(access.actor, identity, body.expected_revision, body.request_id)


@router.post('/reports/{identity}/restore', response_model=ReportRecord)
def restore_report(request: Request, access: Permission, identity: str, body: RevisionCommand):
    """在宽限期内恢复同一份报告。"""
    return request.app.state.reports.deletion(access.actor, identity, body.expected_revision, body.request_id, restore=True)
