"""只读取本报告有权访问的固定快照，统计不写回，永不把完整原始数组塞进工具目录。"""

import math
import re
from statistics import fmean

from ...contracts.document import Element, SourceRef
from ...infrastructure.errors import ReportError
from .contracts import CHARTS

KINDS = {"metric-curve", "curve-overlay", "table", "key-metrics", "metric-comparison"}


def binding(el):
    """从来源找到底层数据类型，不以元素名称猜测。"""
    return el.settings.get("binding") if el.type == "echarts" else el.type


def usable(el):
    """未完成固化和部分作业结果不能成为数据源。"""
    return (
        isinstance(binding(el), str)
        and binding(el) in KINDS
        and el.jobs
        and all(el.snapshots.get(j) for j in el.jobs)
        and not el.settings.get("operation_ids")
        and not el.settings.get("operation_id")
    )


def number(raw):
    """与浏览器一致地跳过缺失、布尔和非有限值。"""
    if isinstance(raw, str) and not re.fullmatch(
        r"[+-]?(?:[0-9]+(?:[.][0-9]*)?|[.][0-9]+)(?:[Ee][+-]?[0-9]+)?", raw.strip()
    ):
        return None
    try:
        value = float(raw) if isinstance(raw, (str, int, float)) and not isinstance(raw, bool) else None
    except (ValueError, OverflowError):
        return None
    return value if value is not None and math.isfinite(value) else None


def metric_names(lines):
    """同名历史按步骤与工况区分，旧快照缺少来源时保留稳定序号。"""
    raw = [line["key"] for line in lines]
    used = set(raw)
    for line in lines:
        key = line["key"]
        if raw.count(key) == 1:
            yield key
            continue
        base = " · ".join(filter(None, (key, line.get("call_path"), line.get("case"))))
        name, index = base, 1
        while name in used:
            name = f"{base} ({index})"
            index += 1
        used.add(name)
        yield name


def chart_item(item):
    """文本与 JSON 文档没有表格轴映射。仅隐藏确定不支持的输入。"""
    path = (item.get("source") or {}).get("path") or ""
    return item["type"] == "metric-curve" or (
        item["type"] == "table" and not path.lower().endswith((".json", ".txt"))
    )


def series(data, settings):
    """返回名称、单位和横纵轴对。采样按原顺序保留重复步号。"""
    keys, limits = settings.get("metrics"), settings.get("step_range")
    if data.get("kind") == "metric-curve":
        if limits and limits[0] > limits[1]:
            raise ReportError("invalid_range", "起始步不能超过结束步", 422)
        lines = data["series"]
        names = list(metric_names(lines))
        if keys and (len(set(keys)) != len(keys) or set(keys) - set(names) - {line["key"] for line in lines}):
            raise ReportError("unknown_metric", "选择的指标不存在或重复", 422)
        for name, line in zip(names, lines):
            if not keys or name in keys or line["key"] in keys:
                yield (
                    name,
                    line.get("unit"),
                    [
                        (p["step"], number(p["value"]))
                        for p in line["points"]
                        if not limits or limits[0] <= p["step"] <= limits[1]
                    ],
                )
    elif keys or limits:
        raise ReportError("not_history", "仅历史曲线可筛选指标与步号", 422)
    elif data.get("kind") == "table":
        cols, rows = data["columns"], data["rows"]
        x = settings.get("columnX", 0)
        ys = (
            settings.get("columnsY")
            or [
                i
                for i in range(len(cols))
                if i != x and any(i < len(row) and number(row[i]) is not None for row in rows)
            ][:8]
        )
        if x >= len(cols) or len(set(ys)) != len(ys) or any(i >= len(cols) or x == i for i in ys):
            raise ReportError("invalid_columns", "请检查表格分类及数值列", 422)
        for y in ys:
            yield (
                cols[y],
                None,
                [
                    (str(r[x]), number(r[y]) if y < len(r) else None)
                    for r in rows
                    if x < len(r) and r[x] is not None and str(r[x]).strip()
                ],
            )
    elif data.get("kind") == "key-metrics":
        units = {m["unit"] for m in data["metrics"] if m.get("unit")}
        if len(units) > 1:
            raise ReportError("unit_mismatch", "关键指标包含多种单位，请改用指标表或选择同单位的历史", 422)
        yield (
            "指标值",
            next(iter(units), None),
            [
                (
                    " / ".join(str(m[k]) for k in ["call_path", "case", "key", "unit"] if m.get(k)),
                    number(m["value"]),
                )
                for m in data["metrics"]
            ],
        )
    else:
        raise ReportError("not_tabular", "仅支持曲线、关键指标与有数值列的表格", 422)


def stats(key, unit, rows, sample):
    """汇总时报告有效点数量，缺失记录不填零。"""
    vals = [(x, y) for x, y in rows if y is not None]
    result = {
        "field": key,
        "unit": unit,
        "count": len(vals),
        "missing": len(rows) - len(vals),
        "sample": rows[:sample],
    }
    if vals:
        result.update(
            min=min(vals, key=lambda p: p[1]),
            max=max(vals, key=lambda p: p[1]),
            mean=fmean(v for _, v in vals),
            last=vals[-1],
        )
    return result


def validate_chart(el, data):
    """在保存时检查指标、表列、对齐、对数刻度以及构成图限制。"""
    settings = el.settings
    kind = settings.get("preset", "line")
    if not isinstance(kind, str) or kind not in CHARTS:
        raise ReportError("unknown_preset", "未知图表", 422)
    spec = CHARTS[kind]
    parts = [p for d in data for p in series(d, settings)]
    categorical = data[0]["kind"] != "metric-curve"
    if data[0]["kind"] != "table" and any(settings.get(k) is not None for k in ["columnX", "columnsY"]):
        raise ReportError("invalid_columns", "只有表格能选择列", 422)
    if not parts or any(not any(y is not None for _, y in rows) for _, _, rows in parts):
        raise ReportError("empty_series", "请检查字段、数值与步号区间", 422)
    if kind not in ("combo", "parallel") and len({p[1] for p in parts if p[1]}) > 1:
        raise ReportError("unit_mismatch", "单位不同，请选择双轴图或平行坐标", 422)
    if spec["aligned"]:
        axis = [r[0] for r in parts[0][2]]
        if any([r[0] for r in p[2]] != axis for p in parts[1:]):
            raise ReportError("unaligned_series", "该图表需要一致的采样点", 422)
    if kind == "parallel" and not any(
        all(part[2][i][1] is not None for part in parts) for i in range(len(parts[0][2]))
    ):
        raise ReportError("empty_series", "没有完整平行坐标样本", 422)
    override = (settings.get("option") or {}).get("yAxis") or {}
    if (
        (spec["axes"] or kind == "boxplot")
        and override.get("type", settings.get("y")) == "log"
        and (
            kind in ("stacked", "stackedArea")
            or any(v is not None and v <= 0 for _, _, rows in parts for _, v in rows)
        )
    ):
        raise ReportError("nonpositive_log", "对数轴不能用于堆叠或非正值", 422)
    count = len(parts)
    if not spec["axes"] and kind not in ("parallel", "boxplot", "heatmap"):
        if categorical and count != 1:
            raise ReportError("category_columns", "分类图只支持一个数值列", 422)
        rows = parts[0][2] if categorical else [(str(i), p[2][-1][1]) for i, p in enumerate(parts)]
        count = len(rows)
        if (
            count > 80
            or len({name for name, _ in rows}) != count
            or any(y is None or y < 0 for _, y in rows)
            or not any(y for _, y in rows)
            or kind == "sankey"
            and any(x == "总量" for x, _ in rows)
        ):
            raise ReportError("invalid_categories", "分类须唯一、非负且总和大于零，最多80项", 422)
    if count < spec["min_series"] or count > spec.get("max_series", 1000):
        raise ReportError("series_count", "系列或维度数量不满足此图要求", 422)


class Sources:
    """一次请求内复用已鉴权的固定数据引用。"""

    def __init__(self, snapshots, actor, rid, doc):
        """数据引用绑定当前报告，禁止跨任务或任意路径输入。"""
        self.snapshots, self.actor, self.rid, self.doc = snapshots, actor, rid, doc
        self.cache = {}

    def load(self, sid):
        """快照门面再次核验报告引用关系。"""
        if sid not in self.cache:
            self.cache[sid] = self.snapshots.read(self.actor, self.rid, sid)
        return self.cache[sid]

    def resolve(self, ref):
        """复用画布元素，或查找本报告刚完成的采集操作。"""
        if ref.startswith("operation:"):
            op = self.snapshots.operation(self.actor, self.rid, ref.split(":", 1)[1])
            if op["status"] != "succeeded":
                raise ReportError("not_ready", "固化未成功", 409)
            sid = op["snapshot_id"]
            snap = self.load(sid)
            origin = snap["provenance"]
            job = next(
                (
                    j
                    for j in self.doc.jobs
                    if j.run_id == origin.get("run_id") and j.version_id == origin.get("version_id")
                ),
                None,
            )
            if job and snap["data"].get("kind") in KINDS:
                return Element(
                    id="source",
                    type=snap["data"]["kind"],
                    jobs=[job.key],
                    snapshots={job.key: sid},
                    sources=[SourceRef.model_validate(v) for v in origin["sources"]],
                )
        for el in self.doc.elements:
            if ref == "element:" + el.id and usable(el):
                return el
        raise ReportError("unknown_source", "未找到本报告的可用数据源", 404)

    def compare(self, ref, additional):
        """同报告跨作业对比，不允许重复作业或将不同工况当作同一组指标。"""
        origin = self.resolve(ref)
        if not additional:
            return origin
        combined = origin.model_copy(deep=True)
        labels = dict(origin.settings.get("job_labels") or {})
        for item in additional:
            other = self.resolve(item)
            if (
                binding(origin) not in {"metric-curve", "curve-overlay"}
                or binding(other) not in {"metric-curve", "curve-overlay"}
                or not origin.sources
                or other.sources != origin.sources
            ):
                raise ReportError("different_metrics", "作业对比要求相同的历史指标、步骤、工况和顺序", 422)
            if set(combined.jobs).intersection(other.jobs) or len(combined.jobs) + len(other.jobs) > 5:
                raise ReportError("invalid_jobs", "作业不能重复，最多比较五个作业", 422)
            combined.jobs.extend(other.jobs)
            combined.snapshots.update({key: other.snapshots[key] for key in other.jobs})
            labels.update(
                {
                    key: value
                    for key, value in (other.settings.get("job_labels") or {}).items()
                    if key in other.jobs
                }
            )
        combined.settings["job_labels"] = labels
        return combined

    def rows(self, el):
        """多作业沿报告顺序返回。"""
        return [self.load(el.snapshots[j])["data"] for j in el.jobs]
