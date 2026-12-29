"""从当前查询范围生成可试算的报告操作，不调用模型，不创建快照或写入报告。"""

from uuid import uuid4

from .contracts import Apply


def suggest(doc, revision, ref, view, parts, compare):
    """按实测数值、有效步号和单位选图。只生成可通过现有编辑契约的变更。"""
    if not parts:
        return {"reason": "没有历史数据"}
    if len({unit for _, unit, _ in parts if unit}) > 1:
        return {"reason": "系列单位不同，请分别绘图或选用双轴图"}
    steps = set()
    counts = []
    lo, hi = float("inf"), float("-inf")
    for _, _, rows in parts:
        count = 0
        for step, value in rows:
            if value is None:
                continue
            count += 1
            lo = min(lo, value)
            hi = max(hi, value)
            steps.add(step)
        if not count:
            return {"reason": "部分系列缺少有效值"}
        counts.append(count)
    axis = "log" if lo > 0 and hi / lo >= 100 else "linear"
    limits = view.get("step_range")
    span = f" · {limits[0]}–{limits[1]} 步" if limits else ""
    base = {"op": "chart.add", "data_ref": ref, "metrics": view.get("metrics"), "step_range": limits, "y": axis}
    if compare:
        base["compare_refs"] = compare
    ops = [{**base, "preset": "line", "title": "变化趋势" + span}]
    size = max(2, (len(steps) + 3) // 4)
    if size < len(steps):
        ordered = sorted(steps)
        start, end = ordered[-size], ordered[-1]
        if all(any(x >= start and y is not None for x, y in rows) for _, _, rows in parts):
            ops.append(
                {
                    **base,
                    "preset": "area",
                    "title": f"末段细节 · {start}–{end} 步",
                    "y": "linear",
                    "step_range": [start, end],
                }
            )
    if min(counts) >= 4:
        ops.append({**base, "preset": "boxplot", "title": "样本分布" + span})
    bottom = max((el.layout.y + el.layout.h for el in doc.elements), default=0)
    if bottom + 21 > 100000 or len(doc.elements) + len(ops) > 1000:
        return {"reason": "画布空间不足，请先整理报告"}
    for i, op in enumerate(ops):
        half = len(parts) <= 3 and len(ops) == 3 and i > 0
        op["layout"] = {
            "place": "at",
            "x": 6 if i == 2 and half else 0,
            "y": bottom + (11 if i else 0) + (10 if i == 2 and not half else 0),
            "w": 6 if half else 12,
            "h": 10 if i else 11,
        }
    args = Apply(request_id="analysis_" + uuid4().hex, expected_revision=revision, operations=ops, dry_run=True)
    return {"apply": args.model_dump(mode="json", exclude_unset=True), "step_count": len(steps), "axis": axis}
