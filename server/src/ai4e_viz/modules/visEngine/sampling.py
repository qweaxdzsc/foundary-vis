"""空间插值与实体查询是两个独立的数值操作。"""

import vtk


def sample_line(mesh, start, end, count=1000, fields=None) -> list[dict]:
    """沿线等距取值，横轴为弧长，域外点保留无效标记。"""
    import math

    if not isinstance(count, int) or isinstance(count, bool) or not 2 <= count <= 20000:
        raise ValueError("invalid_line_resolution")
    start = [float(x) for x in start]
    end = [float(x) for x in end]
    if len(start) != 3 or len(end) != 3 or not all(math.isfinite(x) for x in start + end):
        raise ValueError("invalid_line_points")
    span = math.sqrt(sum((end[i] - start[i]) ** 2 for i in range(3)))
    positions = [
        [start[j] + (end[j] - start[j]) * i / (count - 1) for j in range(3)] for i in range(count)
    ]
    rows = probe(mesh, positions)
    selected = {str(item) for item in fields or []}
    for index, row in enumerate(rows):
        row["distance"] = span * index / (count - 1)
        if selected and row.get("fields"):
            row["fields"] = {key: value for key, value in row["fields"].items() if key in selected}
            row["values"] = {
                key: value for key, value in (row.get("values") or {}).items() if key in selected
            }
    return rows


def _nudge_boundary(mesh, position):
    """点选拾取常落在体网格外表面上边界（如 z=z_max），VTK 半开区间判定会误报域外；仅对紧贴包络面的点微调入域。"""
    bounds = mesh.GetBounds()
    if not bounds or len(bounds) != 6 or bounds[1] < bounds[0]:
        return position
    adjusted = list(position)
    for axis in range(3):
        lo, hi = float(bounds[2 * axis]), float(bounds[2 * axis + 1])
        span = hi - lo
        if span <= 0:
            continue
        tol = max(span * 1e-6, 1e-12)
        eps = max(span * 1e-9, 1e-12)
        value = float(adjusted[axis])
        if hi - eps <= value <= hi + tol:
            adjusted[axis] = hi - eps
        elif lo - tol <= value <= lo + eps:
            adjusted[axis] = lo + eps
    return adjusted


def probe(mesh, positions: list) -> list[dict]:
    """域外位置保留 valid=false，不以零值冒充有效样本；双精度坐标避免 float32 舍入越出边界。"""
    points = vtk.vtkPoints()
    points.SetDataTypeToDouble()
    for position in positions:
        points.InsertNextPoint(_nudge_boundary(mesh, position))
    samples = vtk.vtkPolyData()
    samples.SetPoints(points)
    query = vtk.vtkProbeFilter()
    query.SetInputData(samples)
    query.SetSourceData(mesh)
    query.Update()
    data = query.GetOutput().GetPointData()
    mask = data.GetArray("vtkValidPointMask")
    # 显式前缀避免同名 PointData / CellData 被 vtkProbeFilter 覆盖。
    copy = mesh.NewInstance()
    copy.ShallowCopy(mesh)
    for association, getter in [("point", "GetPointData"), ("cell", "GetCellData")]:
        original = getattr(mesh, getter)()
        target = getattr(copy, getter)()
        target.Initialize()
        for j in range(original.GetNumberOfArrays()):
            a = original.GetArray(j)
            if a is None:
                continue
            named = a.NewInstance()
            named.DeepCopy(a)
            named.SetName(association + ":" + a.GetName())
            target.AddArray(named)
    qualified = vtk.vtkProbeFilter()
    qualified.SetInputData(samples)
    qualified.SetSourceData(copy)
    qualified.Update()
    typed = qualified.GetOutput().GetPointData()
    return [
        {
            "position": list(position),
            "valid": bool(mask.GetTuple1(i)),
            "values": {
                data.GetArrayName(j): list(data.GetArray(j).GetTuple(i))
                for j in range(data.GetNumberOfArrays())
                if data.GetArrayName(j) != "vtkValidPointMask" and data.GetArray(j)
            }
            if mask.GetTuple1(i)
            else None,
            "fields": {
                typed.GetArrayName(j): list(typed.GetArray(j).GetTuple(i))
                for j in range(typed.GetNumberOfArrays())
                if typed.GetArrayName(j) != "vtkValidPointMask" and typed.GetArray(j)
            }
            if mask.GetTuple1(i)
            else None,
        }
        for i, position in enumerate(positions)
    ]


def entity(mesh, association: str, identity: int) -> dict:
    """按当前网格实体序号查询，同时返回已有原始 ID 字段。"""
    if association not in ("point", "cell"):
        raise ValueError("invalid_entity_association")
    count = mesh.GetNumberOfPoints() if association == "point" else mesh.GetNumberOfCells()
    if not 0 <= identity < count:
        raise ValueError("entity_outside_range")
    attributes = mesh.GetPointData() if association == "point" else mesh.GetCellData()
    return {
        "association": association,
        "id": identity,
        "values": {
            attributes.GetArrayName(j): list(attributes.GetArray(j).GetTuple(identity))
            for j in range(attributes.GetNumberOfArrays())
        },
    }


def validate_pick_ray(ray):
    """几何内核校验两端三维有限坐标，不能把JSON对象当数组索引。"""
    import math
    from numbers import Real
    if not isinstance(ray,(list,tuple)) or len(ray) != 2:
        raise ValueError("invalid_pick_ray")
    if any(not isinstance(point,(list,tuple)) or len(point) != 3 or
           any(isinstance(value,bool) or not isinstance(value,Real) or not math.isfinite(value) for value in point)
           for point in ray):
        raise ValueError("invalid_pick_ray")
    if list(ray[0]) == list(ray[1]):
        raise ValueError("invalid_pick_ray")
    return [[float(value) for value in point] for point in ray]


def pick_ray(mesh, ray: list, association="cell") -> dict:
    """射线求交定位真实实体，区别于空间坐标的插值 Probe。"""
    ray = validate_pick_ray(ray)
    locator = vtk.vtkCellLocator()
    locator.SetDataSet(mesh)
    locator.BuildLocator()
    t, sub, cell = vtk.mutable(0.0), vtk.mutable(0), vtk.mutable(-1)
    position, pcoords = [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]
    found = locator.IntersectWithLine(ray[0], ray[1], 1e-6, t, position, pcoords, sub, cell)
    if not found:
        return {"valid": False, "values": None}
    identity = int(cell)
    if association == "point":
        points = vtk.vtkPointLocator()
        points.SetDataSet(mesh)
        points.BuildLocator()
        identity = points.FindClosestPoint(position)
    return {"valid": True, "position": position, **entity(mesh, association, identity)}
