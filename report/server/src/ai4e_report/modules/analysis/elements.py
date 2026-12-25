"""全元素安全编辑：尺寸读取登记表，数据只能来自本报告已授权的快照。"""

import json
from pathlib import Path
from typing import Literal

from pydantic import Field

from ...contracts.document import Contract, Identifier, Layout, SourceRef
from ...infrastructure.errors import ReportError

ELEMENTS = {d["type"]: d for d in json.loads(Path(__file__).with_name("elements.json").read_text())}
TEXT = {"text", "heading", "conclusion", "cover"}
COMPARISONS = {
    "workflow-diff": "workflow-canvas",
    "change-list": "workflow-canvas",
    "yaml-diff": "yaml",
    "parameter-diff": "parameters",
    "curve-overlay": "metric-curve",
    "metric-comparison": "key-metrics",
}


class Box(Contract):
    """可省略宽高，移动时沿用原尺寸，新增时使用登记尺寸。"""

    place: Literal["append", "at"] = "append"
    x: int = Field(default=0, ge=0, le=11)
    y: int | None = Field(default=None, ge=0, le=100000)
    w: int | None = Field(default=None, ge=1, le=12)
    h: int | None = Field(default=None, ge=1, le=10000)


class Resize(Contract):
    """保留左上角，按元素最小尺寸调整宽高。"""

    op: Literal["element.resize"]
    id: Identifier
    w: int | None = Field(default=None, ge=1, le=12)
    h: int | None = Field(default=None, ge=1, le=10000)


class Fields(Contract):
    """接收有限属性。正文以纯文本替换，不执行 HTML 或脚本。"""

    title: str | None = Field(default=None, min_length=1, max_length=200)
    text: str | None = Field(default=None, max_length=50000)
    showTitle: bool | None = None
    showSource: bool | None = None
    snapshots: dict[Identifier, Identifier] | None = Field(default=None, min_length=1, max_length=5)


class Insert(Fields):
    """使用已固化的作业快照创建原生元素，ECharts 仍走 chart.add。"""

    op: Literal["element.add"]
    type: str = Field(json_schema_extra={"enum": sorted(set(ELEMENTS) - {"echarts"})})
    layout: Box = Field(default_factory=Box)


class Patch(Contract):
    """仅更新明确指定的内容、标题、显隐和数据绑定。"""

    op: Literal["element.update"]
    id: Identifier
    set: Fields


class Clone(Contract):
    """复制原元素并分配独立身份，共享不可变的科学快照。"""

    op: Literal["element.clone"]
    id: Identifier
    layout: Box = Field(default_factory=Box)


def definition(kind):
    """拒绝未登记的元素，不猜测第三方扩展的参数。"""
    if kind not in ELEMENTS:
        raise ReportError("unknown_element", "请选择已登记的元素类型", 422)
    return ELEMENTS[kind]


def arrange(el, box, others, *, new=False):
    """沿用十二列网格中的最小尺寸，移动旧小元素不强制放大。"""
    spec = definition(el.type)
    width = box.w or (spec["w"] if new else el.layout.w)
    height = box.h or (spec["h"] if new else el.layout.h)
    if (
        (box.place == "at") != (box.y is not None)
        or box.x + width > 12
        or ((new or box.w is not None) and width < spec["minW"])
        or ((new or box.h is not None) and height < spec["minH"])
    ):
        raise ReportError("invalid_layout", "坐标不明确、超出画布或小于元素最小尺寸", 422)
    y = box.y if box.y is not None else max((e.layout.y + e.layout.h for e in others), default=0)
    el.layout = Layout(x=box.x, y=y, w=width, h=height)


def rebind(el, refs, src):
    """从快照重建作业来源，逐项核验作业、版本、类型和跨作业选择条件。"""
    kind = el.type
    spec = definition(kind)
    if kind.startswith("upload-"):
        if set(refs) != {"upload"}:
            raise ReportError("invalid_upload", "上传素材需指定 upload 引用", 422)
        snap = src.load(refs["upload"])
        if snap["provenance"].get("provider") != "upload" or snap["kind"] != kind[7:]:
            raise ReportError("invalid_upload", "请使用匹配的上传素材", 422)
    else:
        if kind == "echarts" or not spec["jobMin"] or not spec["jobMin"] <= len(refs) <= spec["jobMax"]:
            raise ReportError("invalid_binding", "请检查元素所需的作业数量和数据类型", 422)
        jobs = {j.key: j for j in src.doc.jobs}
        shared = None
        labels, colors = {}, {}
        for key, sid in refs.items():
            snap = src.load(sid)
            job, origin = jobs.get(key), snap["provenance"]
            if (
                not job
                or snap["kind"] != COMPARISONS.get(kind, kind)
                or (origin.get("version_id"), origin.get("run_id")) != (job.version_id, job.run_id)
            ):
                raise ReportError("source_mismatch", "快照类型或作业版本不匹配", 422)
            sources = [SourceRef.model_validate(s) for s in origin.get("sources", [])]
            if shared is not None and shared != sources:
                raise ReportError("source_mismatch", "对比作业的数据选择条件不一致", 422)
            shared = sources
            labels[key], colors[key] = job.display_name or job.run_id or key, job.color
        el.jobs, el.sources = list(refs), shared
        el.settings.update(job_labels=labels, job_colors=colors)
    el.snapshots = refs
    for key in ("template_missing_source", "extent", "refreshTarget"):
        el.settings.pop(key, None)


def edit_fields(el, fields, src, *, new=False):
    """修改已有属性时保留未指定的格式和数据。"""
    spec = definition(el.type)
    if new:
        el.settings.update(title=spec["name"], showTitle=True, showSource=True)
        if (spec["jobMin"] or el.type.startswith("upload-")) and not fields.snapshots:
            raise ReportError("missing_snapshot", "新建科学元素必须绑定快照", 422)
    elif not fields.model_dump(exclude_none=True):
        raise ReportError("empty_change", "请指定需要修改的字段", 422)
    if fields.snapshots:
        rebind(el, fields.snapshots, src)
    if fields.title is not None:
        el.settings.update(title=fields.title, customTitle=True)
    for name in ("showTitle", "showSource"):
        if getattr(fields, name) is not None:
            el.settings[name] = getattr(fields, name)
    if fields.text is not None or (new and el.type in TEXT):
        if el.type not in TEXT:
            raise ReportError("invalid_text", "仅正文类元素可以修改文字内容", 422)
        text = fields.text if fields.text is not None else fields.title or spec["name"]
        node = {"type": "heading", "attrs": {"level": 2}} if el.type == "heading" else {"type": "paragraph"}
        el.settings["content"] = {
            "type": "doc",
            "content": [
                {**node, "content": [{"type": "text", "text": line}] if line else []}
                for line in text.split("\n")
            ],
        }
