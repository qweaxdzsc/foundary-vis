"""团队模板协议，所有动作沿用当前任务核验身份。"""
from fastapi import APIRouter, Request
from pydantic import Field
from ...contracts import Job
from ...contracts.document import Contract, Identifier
from ...service.access import Permission

router = APIRouter(prefix='/report/api/projects/{project}/tasks/{task}/templates', tags=['团队模板'])


class SaveTemplate(Contract):
    """从报告固定修订提取结构，禁止客户端直接提交快照或模板正文。"""
    name: str = Field(min_length=1, max_length=200)
    report_id: Identifier
    report_revision: int = Field(ge=1)
    expected_revision: int | None = Field(default=None, ge=1)


class ApplyTemplate(Contract):
    """目标作业身份还要经过Control核验，模板不授予跨任务访问。"""
    jobs: list[Job] = Field(default_factory=list, max_length=5)


class DeleteTemplate(Contract):
    """删除必须基于读到的模板修订。"""
    expected_revision: int = Field(ge=1)


@router.get('')
def listing(request: Request, access: Permission):
    """列出已核验团队的结构模板。"""
    return request.app.state.templates.list(access.actor)


@router.post('', status_code=201)
def create(request: Request, access: Permission, body: SaveTemplate):
    """首次保存只存结构，不复制原任务科学数据。"""
    return request.app.state.templates.save(access.actor, body.name, body.report_id, body.report_revision)


@router.put('/{identity}')
def update(request: Request, access: Permission, identity: str, body: SaveTemplate):
    """更新独立模板修订。"""
    return request.app.state.templates.save(access.actor, body.name, body.report_id, body.report_revision, identity=identity, expected=body.expected_revision)


@router.delete('/{identity}')
def delete(request: Request, access: Permission, identity: str, body: DeleteTemplate):
    """删除后既有报告仍保留自己的文档。"""
    return request.app.state.templates.delete(access.actor, identity, body.expected_revision)


@router.post('/{identity}/apply')
async def apply(request: Request, access: Permission, identity: str, body: ApplyTemplate):
    """先核验每个目标作业，再返回需要重新固化的草稿结构。"""
    await request.app.state.catalog.validate_jobs(access.actor, access.credentials, body.jobs)
    return request.app.state.templates.apply(access.actor, identity, body.jobs)
