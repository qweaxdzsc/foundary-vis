"""作业与素材目录的HTTP协议，不直接调用外部服务。"""
from typing import Literal

from fastapi import APIRouter, Request, Query

from ...contracts import Job, SourceRef
from ...contracts.document import Contract
from ...service.access import Permission

router = APIRouter(prefix='/report/api/projects/{project}/tasks/{task}', tags=['科学素材'])


class Preview(Contract):
    """预览使用逻辑来源，而不是任意URL或服务器路径。"""
    job: Job
    source: SourceRef


@router.get('/jobs')
async def jobs(request: Request, access: Permission):
    """从真实作业目录加载，不依赖MLflow是否开启。"""
    return await request.app.state.catalog.jobs(access.actor, access.credentials)


@router.get('/jobs/{run}/catalog')
async def catalog(request: Request, access: Permission, run: str, version_id: str, source: Literal['overview', 'metrics', 'images', 'artifacts', 'visualizations'] = 'overview', refresh: bool = False):
    """每个来源独立读取，目录不加载所有素材字节。"""
    job = Job(key=run, version_id=version_id, revision=1, run_id=run)
    return await request.app.state.catalog.catalog(access.actor, access.credentials, job, source, refresh=refresh)


@router.post('/preview')
async def preview(request: Request, access: Permission, body: Preview):
    """明确的预览请求不保存报告数据。"""
    return await request.app.state.catalog.preview(access.actor, access.credentials, body.job, body.source)
