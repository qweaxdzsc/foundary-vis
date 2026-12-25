"""通用工具输入。每个工具的 MCP Schema 和实际执行共用同一份严格契约。"""

import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, model_validator

from ...contracts.document import Contract, Identifier, Job
from .elements import Box, Clone, Insert, Patch, Resize

CHARTS = json.loads(Path(__file__).with_name("charts.json").read_text())
Metric = Annotated[str, Field(min_length=1, max_length=1024)]


class Discover(Contract):
    """列出当前画布与固定数据。传 job 才按需查询该作业的目录。"""

    job: Identifier | None = None
    catalog: Literal["metrics", "artifacts", "visualizations"] = "metrics"
    compact: bool = False
    preset: Identifier | None = None
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=40, ge=1, le=100)


Reference = Annotated[str, Field(min_length=1, max_length=160)]
Compare = Annotated[
    list[Reference], Field(max_length=4, description="追加同报告其他作业的同指标快照，至多 5 个作业。")
]


class RefreshRequest(Contract):
    expected_revision: int = Field(ge=1)
    request_id: Identifier
    elements: list[Identifier] = Field(min_length=1,max_length=50)


class Query(Contract):
    """提供 data_ref 查询统计，或用 job 和目录条目 ID 显式申请固化后凭 operation_id 回查。"""

    data_ref: str | None = Field(default=None, max_length=160)
    job: Identifier | None = None
    catalog: Literal["metrics", "artifacts", "visualizations"] = "metrics"
    items: list[Identifier] = Field(default_factory=list, max_length=8)
    request_id: Identifier | None = None
    operation_id: Identifier | None = None
    refresh: RefreshRequest | None = None
    metrics: list[Metric] | None = Field(default=None, min_length=1, max_length=8)
    step_range: tuple[int, int] | None = None
    scope: Literal["view", "snapshot"] = Field(
        default="view", description="默认沿用元素指标、步号和表格列。snapshot 从原始快照开始。显式筛选优先。"
    )
    suggest: bool = Field(
        default=False, description="历史曲线返回可交给 report.apply 试算的整组排版方案，不写入。"
    )
    compare_refs: Compare = Field(default_factory=list)
    sample: int = Field(default=3, ge=0, le=20)

    @model_validator(mode="after")
    def target(self):
        """三种调用用途互斥，防止误把统计查询变成取数。"""
        if self.refresh:
            if self.model_fields_set != {'refresh'}:
                raise ValueError("刷新预览不能与查询或取数混用")
            return self
        if sum(map(bool, [self.data_ref, self.job, self.operation_id])) != 1:
            raise ValueError("请选择一个查询对象")
        if self.job and (self.suggest or self.compare_refs):
            raise ValueError("请在完成固化后申请对比与排版建议")
        if self.job and (not self.items or not self.request_id or self.metrics or self.step_range):
            raise ValueError("固化需要 items 和 request_id，筛选在固化后进行")
        if not self.job and (self.items or self.request_id):
            raise ValueError("只有固化时可指定 items 和 request_id")
        return self


class Placement(Contract):
    """十二列栅格。默认追加到底部，定位时明确指定坐标。"""

    place: Literal["append", "at"] = "append"
    x: int = Field(default=0, ge=0, le=11)
    y: int | None = Field(default=None, ge=0, le=100000)
    w: int = Field(default=12, ge=4, le=12)
    h: int = Field(default=10, ge=7, le=100)

    @model_validator(mode="after")
    def coordinates(self):
        """拒绝含糊位置和越界布局。"""
        if (self.place == "at") != (self.y is not None) or self.x + self.w > 12:
            raise ValueError("请检查 place、坐标和宽度")
        return self


class Style(Contract):
    """仅允许表现、字段与数据引用；不接受脚本、原始数据或外部资源。"""

    data_ref: str | None = Field(default=None, min_length=1, max_length=160)
    compare_refs: Compare = Field(default_factory=list)
    preset: str | None = Field(default=None, json_schema_extra={"enum": list(CHARTS)})
    title: str | None = Field(default=None, min_length=1, max_length=200)
    metrics: list[Metric] | None = Field(default=None, min_length=1, max_length=8)
    step_range: tuple[int, int] | None = None
    columnX: int | None = Field(default=None, ge=0)
    columnsY: list[Annotated[int, Field(ge=0)]] | None = Field(default=None, min_length=1, max_length=8)
    y: Literal["log", "linear"] | None = None
    smooth: bool | None = None
    legend: bool | None = None
    grid: bool | None = None
    colors: list[Annotated[str, Field(pattern="^#[0-9a-fA-F]{6}$")]] | None = Field(
        default=None, min_length=1, max_length=8
    )
    layout: Placement | None = None

    @model_validator(mode="after")
    def known(self):
        """字段约束在落盘前执行。"""
        if self.compare_refs and not self.data_ref:
            raise ValueError("追加作业必须同时指定基准数据引用")
        if self.preset is not None and self.preset not in CHARTS:
            raise ValueError("未知图表")
        for key in self.model_fields_set - {"metrics", "step_range", "columnsY"}:
            if getattr(self, key) is None:
                raise ValueError("此字段不能清空")
        return self


class Add(Style):
    """新图沿用引用元素的指标、步号及表列。metrics、step_range、columnsY 可传 null 重置。"""

    op: Literal["chart.add"]
    data_ref: str = Field(min_length=1, max_length=160)
    preset: str = Field(json_schema_extra={"enum": list(CHARTS)})


class Update(Contract):
    """仅合并显式指定的属性，保留编辑器已有布局。"""

    op: Literal["chart.update"]
    id: Identifier
    set: Style


class Move(Contract):
    """移动或缩放画布元素。"""

    op: Literal["element.move"]
    id: Identifier
    layout: Box


class Remove(Contract):
    """显式删除画布元素，保留历史快照。"""

    op: Literal["element.remove"]
    id: Identifier


class Apply(Contract):
    """一次批量操作仅生成一个新修订。"""

    request_id: Identifier
    expected_revision: int = Field(ge=1)
    operations: list[Annotated[Add | Update | Move | Remove | Insert | Patch | Clone | Resize, Field(discriminator="op")]] = Field(
        default_factory=list, max_length=50
    )
    candidate: Identifier | None = None
    bind_jobs: list[Job] = Field(default_factory=list,max_length=5)
    dry_run: bool = False

    @model_validator(mode="after")
    def mode(self):
        if bool(self.candidate) == bool(self.operations or self.bind_jobs):
            raise ValueError("请选择确认刷新或批量编辑其中一种方式")
        return self


class Inspect(Contract):
    """默认检查结构。render=true 保留首屏，传 segment 从 1 分段查看全文，element_id 可裁剪指定元素。"""

    render: bool = False
    image_mode: Literal["inline","reference","none"] = "inline"
    preview_id: Identifier | None = None
    segment: int | None = Field(default=None, ge=1)
    element_id: Identifier | None = None
    width: int | None = Field(default=None, ge=480, le=1600)
    expected_revision: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def capture(self):
        """渲染参数不允许被结构检查静默忽略。"""
        if self.preview_id and (self.expected_revision is None or self.model_fields_set - {'preview_id','expected_revision'}):
            raise ValueError("按引用取图必须只提供对应修订和预览编号")
        if not self.render and any(v is not None for v in (self.segment, self.element_id, self.width)):
            raise ValueError("指定预览区域时需启用 render")
        return self


class Export(Contract):
    """按修订导出，或传 export_id 查进度。"""

    export_id: Identifier | None = None
    retry_of: Identifier | None = None
    expected_revision: int | None = Field(default=None, ge=1)
    request_id: Identifier | None = None
    format: Literal["html", "zip", "pdf", "docx", "pptx"] | None = None

    @model_validator(mode="after")
    def command(self):
        """新建和查进度不能混用。"""
        values = [self.expected_revision, self.request_id, self.format]
        if (self.export_id and (any(values) or self.retry_of)) or (not self.export_id and not all(values)):
            raise ValueError("须提供 export_id 或完整的导出参数")
        return self
