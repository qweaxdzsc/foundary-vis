"""报告工具的公共用例。协议层只转入已认证用户，不根据模型输出增授权限。"""

from itertools import combinations
from uuid import uuid4

from ...contracts.document import Document, Element, Layout, SourceRef
from ...infrastructure.errors import ReportError
from .contracts import CHARTS, Add, Move, Placement, Remove, Update
from .data import (
    Sources,
    binding,
    chart_item,
    metric_names,
    series,
    stats,
    usable,
    validate_chart,
)
from .recommendations import suggest


def overlaps(elements):
    """返回十二列画布中实际相交的矩形对，边缘接触不算重叠。"""
    for a, b in combinations(elements, 2):
        x, y = a.layout, b.layout
        if x.x < y.x + y.w and y.x < x.x + x.w and x.y < y.y + y.h and y.y < x.y + x.h:
            yield (a.id, b.id)


def position(place, others):
    """使用底部追加或显式栅格位置，禁止无声覆盖已有内容。"""
    y = place.y if place.place == "at" else max((e.layout.y + e.layout.h for e in others), default=0)
    return Layout(x=place.x, y=y, w=place.w, h=place.h)


def data_view(el):
    """只继承明确的字段和步号选择，不复制缩放、样式、采集状态。"""
    return {k: el.settings[k] for k in ("metrics", "step_range", "columnX", "columnsY") if k in el.settings}


def change(el, values, sources):
    """局部修改仅触及指定属性；换源时清理旧映射与交互范围。"""
    settings = el.settings
    compare = values.pop("compare_refs", [])
    if "data_ref" in values:
        settings.pop("extent", None)
        origin = sources.compare(values.pop("data_ref"), compare)
        view = data_view(origin)
        labels = origin.settings.get("job_labels")
        el.jobs = list(origin.jobs)
        el.sources = list(origin.sources)
        el.snapshots = dict(origin.snapshots)
        for key in [
            "columnX",
            "columnsY",
            "metrics",
            "step_range",
            "operation_ids",
            "operation_id",
            "job_labels",
            "option",
        ]:
            settings.pop(key, None)
        settings["binding"] = binding(origin)
        settings.update(view)
        if labels:
            settings["job_labels"] = labels
    if {"step_range", "metrics", "preset", "columnsY", "columnX"} & values.keys():
        settings.pop("extent", None)
    if "title" in values:
        settings["customTitle"] = True
    for k, v in values.items():
        if v is None:
            settings.pop(k, None)
        else:
            settings[k] = v
    if not usable(el):
        raise ReportError("incomplete_chart", "元素尚未绑定完整快照", 422)
    try:
        validate_chart(el, sources.rows(el))
    except (KeyError, TypeError, IndexError, ValueError, AttributeError) as exc:
        raise ReportError("invalid_chart", "请检查图表配置和数据映射", 422) from exc


def edit(doc, cmd, sources):
    """在独立副本批量演算，最后完整校验；任意一步失败不得部分提交。"""
    touched = []
    before = set(overlaps(doc.elements))
    for op in cmd.operations:
        if isinstance(op, Add):
            el = Element(
                id="el_" + uuid4().hex,
                type="echarts",
                layout=position(op.layout or Placement(), doc.elements),
                settings={"title": CHARTS[op.preset]["label"], "showTitle": True, "showSource": True},
            )
            change(el, op.model_dump(exclude_unset=True, exclude={"op", "layout"}), sources)
            doc.elements.append(el)
        else:
            el = next((el for el in doc.elements if el.id == op.id), None)
            if not el:
                raise ReportError("element_not_found", "报告中没有这个元素", 404)
            if el.settings.get("operation_ids") or el.settings.get("operation_id"):
                raise ReportError("snapshot_operation_pending", "请等待元素固化完成", 409)
            if isinstance(op, Remove):
                doc.elements.remove(el)
            else:
                placement = op.layout if isinstance(op, Move) else op.set.layout
                if placement:
                    el.layout = position(placement, [e for e in doc.elements if e.id != el.id])
                if isinstance(op, Update):
                    if el.type != "echarts" or not op.set.model_fields_set:
                        raise ReportError("invalid_chart_update", "请选择数据图表和要修改的属性", 422)
                    change(el, op.set.model_dump(exclude_unset=True, exclude={"layout"}), sources)
        touched.append(el.id)
    if set(overlaps(doc.elements)) - before:
        raise ReportError("layout_overlap", "布局与现有元素重叠，请改用 append 或调整坐标", 422)
    return Document.model_validate(doc.model_dump(by_alias=True)), touched


class AnalysisService:
    """所有工具通过报告、作业目录、快照与导出公开门面协作。"""

    def __init__(self, reports, snapshots, catalog, exports):
        """注入现有服务，不新建数据库。"""
        self.reports, self.snapshots, self.catalog, self.exports = reports, snapshots, catalog, exports

    async def execute(self, name, access, rid, body):
        """一次调用只操作路由已核验的一份报告。"""
        actor = access.actor
        report = self.reports.read(actor, rid)
        rev = report["revision"]
        doc = Document.model_validate(report["document"])
        src = Sources(self.snapshots, actor, rid, doc)
        if name == "report.apply":
            actor.require_edit()
            intent = body.model_dump(mode="json", exclude_unset=True)
            replay = self.reports.replay_edit(actor, rid, body.request_id, intent)
            if replay:
                return self.result(replay, body)
            if rev != body.expected_revision:
                raise ReportError("revision_conflict", "请读取最新报告后再修改", 409, current_revision=rev)
            updated, ids = edit(doc, body, src)
            if body.dry_run:
                return {"revision": rev, "valid": True, "dry_run": True, "operation_count": len(ids)}
            await self.catalog.validate_jobs(actor, access.credentials, updated.jobs)
            result = self.reports.save(actor, rid, rev, updated, body.request_id, intent=intent)
            return self.result(result, body)
        if name == "report.export":
            if body.export_id:
                return self.exports.read(actor, rid, body.export_id)
            return await self.exports.create(actor, rid, body.expected_revision, body.format, body.request_id)
        elements = [
            {
                "id": e.id,
                "type": e.type,
                "title": str(e.settings.get("title", ""))[:200],
                "layout": e.layout.model_dump(),
                **({"preset": e.settings.get("preset")} if e.type == "echarts" else {}),
            }
            for e in doc.elements
        ]
        if name == "report.inspect":
            issues = [{"code": "overlap", "ids": pair} for pair in overlaps(doc.elements)]
            for el in doc.elements:
                if el.type != "echarts":
                    continue
                if not usable(el):
                    issues.append({"code": "missing_snapshot", "id": el.id})
                    continue
                try:
                    validate_chart(el, src.rows(el))
                except ReportError as exc:
                    issues.append({"code": exc.code, "id": el.id})
                except (KeyError, TypeError, IndexError, ValueError, AttributeError):
                    issues.append({"code": "invalid_chart", "id": el.id})
            out = {"revision": rev, "issues": issues[:100], "element_count": len(elements)}
            if body.render:
                out.update(await self.exports.inspect(actor, report))
                out["issues"] += [
                    {"code": "overflow", "id": box["id"]} for box in out["boxes"] if box["overflow"]
                ]
            return out
        job = None
        if body.job:
            if name == "report.query":
                actor.require_edit()
            job = next((j for j in doc.jobs if j.key == body.job), None)
            if not job:
                raise ReportError("job_not_found", "请从报告已加载作业中选择", 404)
            cat = await self.catalog.catalog(actor, access.credentials, job, body.catalog)
        if name == "report.discover":
            page = slice(body.offset, body.offset + body.limit)
            datasets = []
            for el in doc.elements[page]:
                if not usable(el):
                    continue
                data = src.rows(el)
                if any(d.get("kind") not in ("metric-curve", "table", "key-metrics") for d in data):
                    continue
                fields = []
                for key, d in zip(el.jobs, data):
                    fields.append(
                        {
                            "job": key,
                            "kind": d["kind"],
                            "columns": d.get("columns", [])[:100],
                            "metrics": [
                                {
                                    "key": name,
                                    "points": len(line["points"]),
                                    "unit": line.get("unit"),
                                    "call_path": line.get("call_path"),
                                    "case": line.get("case"),
                                }
                                for name, line in zip(metric_names(d.get("series", [])), d.get("series", []))
                            ],
                            "rows": len(d.get("rows", d.get("metrics", []))),
                        }
                    )
                datasets.append(
                    {
                        "ref": "element:" + el.id,
                        "fields": fields,
                        "view": {
                            k: el.settings[k]
                            for k in ("metrics", "y", "step_range", "columnX", "columnsY", "smooth", "legend")
                            if k in el.settings
                        },
                    }
                )
            out = {
                "revision": rev,
                "editable": actor.can_edit and not actor.archived,
                "element_count": len(elements),
                "elements": elements[page],
                "datasets": datasets,
                "charts": CHARTS,
                "jobs": [{"key": j.key, "name": j.display_name, "version": j.version_id} for j in doc.jobs],
            }
            if job:
                eligible = [i for i in cat["items"] if chart_item(i)]
                out.update(
                    catalog_state=cat.get("state"),
                    truncated=cat.get("truncated", False),
                    item_count=len(eligible),
                    items=[
                        {k: i.get(k) for k in ("id", "name", "type", "group", "unit")} for i in eligible[page]
                    ],
                )
            return out
        if job:
            actor.require_edit()
            items = {i["id"]: i for i in cat["items"]}
            if len(set(body.items)) != len(body.items) or any(i not in items for i in body.items):
                raise ReportError("invalid_item", "只能选择该作业目录中的条目且不能重复", 422)
            selected = [items[i] for i in body.items]
            kind = selected[0]["type"]
            if not (
                all(i["type"] == "metric-curve" for i in selected)
                or len(selected) == 1
                and kind == "table"
                and chart_item(selected[0])
            ):
                raise ReportError("not_tabular", "请选择历史指标或一份表格", 422)
            payload = {
                "job": job.model_dump(),
                "kind": kind,
                "sources": [SourceRef.model_validate(i["source"]).model_dump() for i in selected],
            }
            return await self.snapshots.create(actor, access.credentials, rid, body.request_id, payload)
        ref = body.data_ref
        if body.operation_id:
            op = self.snapshots.operation(actor, rid, body.operation_id)
            if op["status"] != "succeeded":
                return op
            ref = "operation:" + body.operation_id
        origin = src.compare(ref, body.compare_refs)
        view = data_view(origin) if body.scope == "view" else {}
        for field in ("metrics", "step_range"):
            if field in body.model_fields_set:
                view[field] = getattr(body, field)
        results = []
        histories = []
        for key, d in zip(origin.jobs, src.rows(origin)):
            try:
                parts = list(series(d, view))
            except (TypeError, KeyError, IndexError, ValueError, AttributeError) as exc:
                raise ReportError("invalid_chart", "来源筛选无效，请尝试查询完整快照", 422) from exc
            if body.suggest and d.get("kind") == "metric-curve":
                histories.extend(parts)
            results.append(
                {
                    "job": key,
                    "columns": d.get("columns", [])[:100],
                    "series": [stats(k, u, r, body.sample) for k, u, r in parts],
                }
            )
        answer = {"revision": rev, "data_ref": ref, "status": "succeeded", "view": view, "results": results}
        if body.suggest:
            answer["suggestion"] = suggest(doc, rev, ref, view, histories, body.compare_refs)
        return answer

    @staticmethod
    def result(report, body):
        """追加创建的 ID 按操作顺序返回，幂等重放与首次结果一致。"""
        count = sum(isinstance(op, Add) for op in body.operations)
        elements = report["document"]["elements"]
        return {
            "revision": report["revision"],
            "added": [e["id"] for e in elements[-count:]] if count else [],
            "changed": [op.id for op in body.operations if not isinstance(op, Add)],
        }
