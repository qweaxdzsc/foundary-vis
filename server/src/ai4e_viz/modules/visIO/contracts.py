"""现有输出任务清单的唯一公开响应模型，不改变存储或执行语义。"""

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class ExportProgress(BaseModel):
    """生产器已经完成的帧数与计划总数，进度不是单个百分比数值。"""
    model_config = ConfigDict(extra='allow')
    completed: int = Field(description='已完成的输出帧数。')
    total: int = Field(description='计划输出的总帧数。')


class ExportFile(BaseModel):
    """已提交输出文件的名称、字节数和内容摘要。"""
    model_config = ConfigDict(extra='allow')
    name: str = Field(description='对象或文件的显示名称。')
    size: int = Field(description='文件字节数。')
    sha256: str = Field(description='已提交文件的SHA-256内容摘要。')


class ExportJob(BaseModel):
    """保存修订下的输出清单，保留历史额外字段且不虚构缺省进度。"""
    model_config = ConfigDict(extra='allow')
    export_id: str = Field(description='输出任务标识。')
    visualization_id: str = Field(description='已保存的可视化配置标识。')
    revision: int = Field(description='固定配置修订号；读取时省略表示最新修订。')
    content_hash: str = Field(description='固定配置修订的内容摘要。')
    status: Literal['running','succeeded','failed','canceled'] = Field(description='当前状态，具体可选值见枚举。')
    format: str = Field(description='文件或输出格式。')
    files: list[ExportFile] = Field(description='已成功提交的输出文件清单。')
    progress: ExportProgress | None = Field(default=None, description='输出任务帧进度；未提供时不虚构百分比。')
    error: str | None = Field(default=None, description='失败原因；未失败时可省略或为null。')


class SurfaceSelection(BaseModel):
    """选择一个已授权的作业网格或一个工作区/命名配置中的固定对象，不接受文件路径。"""
    model_config = ConfigDict(extra='forbid')
    context_id: str = Field(min_length=1, max_length=512)
    job_id: str = Field(min_length=1, max_length=256)
    version_id: str = Field(min_length=1, max_length=256)
    artifact_id: str | None = Field(default=None, min_length=1, max_length=512)
    visualization_id: str | None = Field(default=None, pattern=r'^[a-zA-Z0-9_-]{1,128}$')
    revision: int | None = Field(default=None, ge=1)
    node: str | None = Field(default=None, min_length=1, max_length=1024)


class BatchOperationStatus(BaseModel):
    """批处理持久化结果，只有完成状态携带工作区修订与命令别名。"""

    request_id: str
    status: Literal["none", "running", "completed", "failed"]
    workspace_revision: int | None = None
    scene_revision: int | None = None
    aliases: dict | None = None
    objects: list[dict] | None = None
    applied_count: int | None = None
    atomicity: str | None = None
    protocol_version: int | None = None
    rolled_back: bool | None = None
