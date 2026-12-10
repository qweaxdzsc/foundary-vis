"""由用户主动选择证据，并验证Studio既有Agent返回的结构化建议。"""
from fastapi import APIRouter, Request
from pydantic import Field
from ...contracts.document import Contract, Identifier
from ...service.access import Permission

router = APIRouter(prefix='/report/api/projects/{project}/tasks/{task}/reports/{report_id}/drafting', tags=['科学起草'])


class EvidenceRequest(Contract):
    """只能请求当前报告实际引用的证据。"""
    snapshots: list[Identifier] = Field(min_length=1, max_length=50)


class SuggestionRequest(EvidenceRequest):
    """文本与数值分段，数值片段必须携带证据身份。"""
    digest: str = Field(pattern=r'^[a-f0-9]{64}$')
    blocks: list[dict] = Field(min_length=1, max_length=100)


@router.post('/evidence')
def evidence(request: Request, access: Permission, report_id: str, body: EvidenceRequest):
    """返回脱敏证据包，此动作本身不调用模型或发送消息。"""
    return request.app.state.drafting.evidence(access.actor, report_id, body.snapshots)


@router.post('/validate')
def validate(request: Request, access: Permission, report_id: str, body: SuggestionRequest):
    """合法建议仍只是预览，接受须走正常草稿命令和修订校验。"""
    return request.app.state.drafting.validate(access.actor, report_id, body.snapshots, body.digest, body.blocks)
