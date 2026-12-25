"""定义可版本化报告文档；身份、来源、设置和布局分开保存。"""
import json
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

Identifier = Annotated[str, StringConstraints(min_length=1, max_length=128, pattern=r'^[A-Za-z0-9_.:@-]+$')]


class Contract(BaseModel):
    """所有业务数据拒绝未声明的顶层字段。"""
    model_config = ConfigDict(extra='forbid')


class Job(Contract):
    """报告内加载的作业身份与稳定呈现配置。"""
    key: Identifier
    version_id: Identifier
    revision: int = Field(ge=1)
    run_id: Identifier | None = None
    compilation_id: Identifier | None = None
    display_name: str = Field(default='', max_length=200)
    version_name: str = Field(default='', max_length=200)
    color: str = Field(default='#1677ff', pattern=r'^#[0-9a-fA-F]{6}$')
    status: str = Field(default='', max_length=64)
    created_at: str | None = Field(default=None, max_length=64)


class SourceRef(Contract):
    """跨作业可复用的逻辑选择条件，不把上游文件ID当来源身份。"""
    kind: Literal['run', 'compilation', 'environment', 'metric', 'monitor-image', 'artifact', 'visualization', 'geometry', 'upload']
    step_id: str | None = Field(default=None, max_length=512)
    call_path: str | None = Field(default=None, max_length=1024)
    case: str | None = Field(default=None, max_length=512)
    attempt: int | Literal['latest'] = 'latest'
    key: str | None = Field(default=None, max_length=1024)
    path: str | None = Field(default=None, max_length=2048)
    visualization_id: Identifier | None = None
    export_id: Identifier | None = None
    revision: int | None = Field(default=None, ge=1)
    step: int | None = None

    @field_validator('path')
    @classmethod
    def relative_path(cls, value: str | None) -> str | None:
        """限定步骤内相对路径，拒绝上游注入的绝对路径和穿越。"""
        if value is not None and (not value or value.startswith('/') or '\\' in value or any(part in {'', '.', '..'} for part in value.split('/')) or any(ord(char) < 32 for char in value)):
            raise ValueError('产物必须使用步骤内的安全相对路径')
        return value


class Tile(Contract):
    """导入左侧的素材条件；实际文件身份只在快照来源中保存。"""
    id: Identifier
    type: str = Field(min_length=1, max_length=64)
    label: str = Field(default='', max_length=200)
    source: SourceRef
    sources: list[SourceRef] = Field(default_factory=list, max_length=8)
    jobs: list[Identifier] = Field(default_factory=list, max_length=5)


class Layout(Contract):
    """十二列整数网格布局。"""
    x: int = Field(default=0, ge=0, le=11)
    y: int = Field(default=0, ge=0, le=100000)
    w: int = Field(default=6, ge=1, le=12)
    h: int = Field(default=8, ge=1, le=10000)

    @model_validator(mode='after')
    def inside_canvas(self):
        """元素不能伸出画布右侧，不擅自修正用户数据。"""
        if self.x + self.w > 12:
            raise ValueError('元素超出十二列画布')
        return self


class Element(Contract):
    """保存元素的呈现声明与不可变快照引用。"""
    id: Identifier
    type: str = Field(min_length=1, max_length=64)
    version: int = Field(default=1, ge=1, le=1000)
    layout: Layout = Field(default_factory=Layout)
    jobs: list[Identifier] = Field(default_factory=list, max_length=5)
    settings: dict[str, Any] = Field(default_factory=dict)
    sources: list[SourceRef] = Field(default_factory=list, max_length=8)
    snapshots: dict[str, Identifier] = Field(default_factory=dict)

    @field_validator('settings')
    @classmethod
    def finite_settings(cls, value: dict) -> dict:
        """设置只允许有限JSON数据，保留未知元素的原始设置。"""
        try:
            encoded = json.dumps(value, allow_nan=False, ensure_ascii=False)
        except (TypeError, ValueError) as error:
            raise ValueError('元素设置必须为有限JSON数据') from error
        if len(encoded.encode()) > 1024 * 1024:
            raise ValueError('单个元素设置过大')
        return value


class Document(Contract):
    """报告可编辑文档，科学内容只通过快照身份引用。"""
    schema_version: Literal[1] = Field(default=1, alias='schema')
    model_config = ConfigDict(extra='forbid', populate_by_name=True)
    jobs: list[Job] = Field(default_factory=list, max_length=200)
    current_job: Identifier | None = None
    tiles: list[Tile] = Field(default_factory=list, max_length=2000)
    elements: list[Element] = Field(default_factory=list, max_length=1000)

    @model_validator(mode='after')
    def valid_references(self):
        """检查文档内部身份和重复项，外部任务权限由应用层核验。"""
        for values, description in [(self.jobs, '作业'), (self.tiles, '素材'), (self.elements, '元素')]:
            identities = [value.key if isinstance(value, Job) else value.id for value in values]
            if len(set(identities)) != len(identities):
                raise ValueError(f'{description}身份重复')
        jobs = {job.key for job in self.jobs}
        if self.current_job is not None and self.current_job not in jobs:
            raise ValueError('当前作业不在已加载列表')
        # 元素保留自己的来源：移除左侧作业不能让已固化元素失效。
        return self

    def snapshot_ids(self) -> set[str]:
        """提取显式引用，用于保存事务的权限验证和引用保留。"""
        return {snapshot for element in self.elements for snapshot in element.snapshots.values()}
