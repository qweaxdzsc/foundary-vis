"""三维圆柱体场的几何与数值验收，不用非空网格替代科学正确性。"""

from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest
import vtk
from vtk.util.numpy_support import vtk_to_numpy

from ai4e_viz.modules.visEngine import apply_filter, probe, sample_line
from ai4e_viz.modules.dataAssets import source_fingerprint
from ai4e_viz.modules.visPhysField import Scene, default_spec


@pytest.fixture(scope="module")
def cylinder(tmp_path_factory):
    """生成与真实浏览器使用的同规格三维体网格及可解析真值场。"""
    directory = tmp_path_factory.mktemp("cylinder")
    script = Path(__file__).resolve().parents[3] / "tests/browser/make-cfd.py"
    subprocess.run([sys.executable, str(script), str(directory)], check=True, capture_output=True)
    path = directory / "cylinder-flow-3d.vtk"
    reader = vtk.vtkUnstructuredGridReader()
    reader.SetFileName(str(path))
    reader.Update()
    return path, reader.GetOutput()


def points(mesh):
    """读取真实输出顶点坐标，以几何方程核验过滤结果。"""
    assert mesh.GetNumberOfPoints() > 0
    return vtk_to_numpy(mesh.GetPoints().GetData())


@pytest.mark.parametrize("axis", range(3))
def test_slice_points_lie_on_requested_plane(cylinder, axis):
    """普通切面每个顶点都必须位于指定平面，不得返回外表面或旧结果。"""
    _, mesh = cylinder
    origin = [1.25, .7, .25]
    normal = [int(i == axis) for i in range(3)]
    cut = apply_filter(mesh, {"type": "slice", "parameters": {
        "origin": origin, "normal": normal, "crinkle": False}})
    assert np.max(np.abs(points(cut)[:, axis] - origin[axis])) < 1e-8
    assert cut.GetNumberOfCells() < mesh.GetNumberOfCells()


def test_crinkle_contains_only_intersecting_cell_band(cylinder):
    """皱折切面只保留与平面相交的整格外表面，不是全部体网格。"""
    _, mesh = cylinder
    cut = apply_filter(mesh, {"type": "slice", "parameters": {
        "origin": [1.25, 0, 0], "normal": [1, 0, 0], "crinkle": True}})
    xyz = points(cut)
    assert 0 < cut.GetNumberOfCells() < mesh.GetNumberOfCells() / 4
    assert np.max(np.abs(xyz[:, 0] - 1.25)) < .4
    assert any(cut.GetCell(i).GetNumberOfPoints() == 4 for i in range(cut.GetNumberOfCells()))


@pytest.mark.parametrize("reverse", [False, True])
def test_clip_keeps_requested_half_space(cylinder, reverse):
    """非皱折剖切的所有点均在选择的半空间，反侧开关确实改变保留区域。"""
    _, mesh = cylinder
    cut = apply_filter(mesh, {"type": "clip", "parameters": {
        "origin": [1.25, 0, 0], "normal": [1, 0, 0], "inside_out": reverse}})
    x = points(cut)[:, 0]
    assert (x.max() <= 1.25 + 1e-8) if reverse else (x.min() >= 1.25 - 1e-8)


@pytest.mark.parametrize("reverse", [False, True])
def test_crinkle_clip_keeps_same_side_as_regular_clip(cylinder, reverse):
    """皱折只改变边界单元是否完整保留，不能反转剖切半空间。"""
    _, mesh = cylinder
    result = apply_filter(mesh, {"type": "clip", "parameters": {
        "origin": [1.25, 0, 0], "normal": [1, 0, 0], "inside_out": reverse, "crinkle": True}})
    assert result.GetNumberOfCells() > 0
    for i in range(result.GetNumberOfCells()):
        low, high, *_ = result.GetCell(i).GetBounds()
        assert (low <= 1.25 + 1e-8) if reverse else (high >= 1.25 - 1e-8)
    x = points(result)[:, 0]
    assert (x.max() < 1.65 and x.min() == -4) if reverse else (x.min() > .85 and x.max() == 4)


def test_isosurface_matches_scalar_and_coordinate_truth(cylinder):
    """等值面顶点的插值字段及真实坐标同时满足 x+2y+3z=2。"""
    _, mesh = cylinder
    result = apply_filter(mesh, {"type": "isosurface", "parameters": {
        "field": {"name": "LinearTruth"}, "values": [2]}})
    xyz = points(result)
    assert np.max(np.abs(xyz @ [1, 2, 3] - 2)) < 1e-7
    assert np.max(np.abs(vtk_to_numpy(result.GetPointData().GetArray("LinearTruth")) - 2)) < 1e-10


def test_contour_is_line_on_slice_and_scalar_levels(cylinder):
    """等高线是切面上的线，不是等值面；每个点均满足其等值标量。"""
    _, mesh = cylinder
    cut = apply_filter(mesh, {"type": "slice", "parameters": {
        "origin": [0, 0, .25], "normal": [0, 0, 1], "crinkle": False}})
    result = apply_filter(cut, {"type": "contour", "parameters": {
        "field": {"name": "LinearTruth"}, "values": [-2, 0, 2]}})
    xyz = points(result)
    assert result.GetNumberOfLines() > 0 and result.GetNumberOfPolys() == 0
    assert np.max(np.abs(xyz[:, 2] - .25)) < 1e-8
    assert np.max(np.min(np.abs((xyz @ [1, 2, 3])[:, None] - [-2, 0, 2]), axis=1)) < 1e-7


def test_probe_and_line_match_true_values_and_invalid_hole(cylinder):
    """点采样验证速度压力真值，线采样逐点核验线性场，圆柱内部必须无效。"""
    _, mesh = cylinder
    row, hole = probe(mesh, [[2, 0, 0], [0, 0, 0]])
    assert row["valid"] and not hole["valid"]
    assert row["values"]["Velocity"] == pytest.approx([.9375, 0, 0], abs=1e-8)
    assert row["values"]["Pressure"] == pytest.approx([.12109375], abs=1e-8)
    rows = sample_line(mesh, [1, 1, 0], [3, 1, 0], 20)
    assert len(rows) == 20 and all(row["valid"] for row in rows)
    # VTK探针采样点目前采用单精度坐标，误差阈值按实际坐标精度而非非空数据判定。
    for row in rows:
        assert row["values"]["LinearTruth"][0] == pytest.approx(row["position"][0] + 2, abs=1e-6)


def test_streamlines_curve_around_cylinder_and_vectors_point_with_flow(cylinder):
    """流线具备弯曲和真实积分时间，箭头方向数组与对应速度一致。"""
    _, mesh = cylinder
    field = {"name": "Velocity"}
    stream = apply_filter(mesh, {"type": "streamline", "parameters": {
        "field": field, "seed_start": [-2, -1, 0], "seed_end": [-2, 1, 0],
        "seeds": 12, "length": 8, "direction": "both"}})
    xyz = points(stream)
    assert stream.GetNumberOfLines() >= 12
    assert np.linalg.norm(xyz[:, :2], axis=1).min() >= .49
    assert np.ptp(xyz[:, 0]) > 4
    assert stream.GetPointData().GetArray("IntegrationTime").GetRange()[1] > 1
    arrows = apply_filter(mesh, {"type": "glyph", "parameters": {
        "field": field, "scale": .35, "stride": 80, "scale_mode": "vector"}})
    assert arrows.GetNumberOfPolys() > 100
    direction = vtk_to_numpy(arrows.GetPointData().GetArray("GlyphVector"))
    assert direction[:, 0].max() > 1 and np.abs(direction[:, 1]).max() > .1


def test_new_analysis_visibility_is_atomic_and_view_local(cylinder):
    """成功才隐藏当前窗口输入；失败、其他窗口及后来独立眼睛操作不传播。"""
    path, _ = cylinder
    ref = {"asset_id": "cylinder", "revision": source_fingerprint(path)}
    scene = Scene([{"ref": ref, "path": str(path)}], default_spec([{"id": "cfd", "ref": ref}]))
    try:
        scene.command({"operation": "view_create", "view": 0, "direction": "horizontal"})
        before = scene.snapshot()["spec"]
        command = {"operation": "object_create", "id": "slice", "input": "base-cfd", "type": "slice", "view": 0,
                   "parameters": {"origin": [1.25, 0, 0], "normal": [0, 0, 0]}}
        with pytest.raises(ValueError, match="零|zero"):
            scene.command(command)
        assert scene.snapshot()["spec"] == before
        command["parameters"]["normal"] = [1, 0, 0]
        scene.command(command)
        layers = scene.spec["layers"]
        assert not next(l for l in layers if l["input"] == "base-cfd" and l["view"] == 0)["visible"]
        assert next(l for l in layers if l["input"] == "base-cfd" and l["view"] != 0)["visible"]
        scene.command({"operation": "display", "id": "base-cfd", "view": 0, "visible": True})
        scene.command({"operation": "display", "id": "slice", "view": 0, "visible": False})
        assert next(l for l in scene.spec["layers"] if l["input"] == "base-cfd" and l["view"] == 0)["visible"]
        scene.command({"operation": "object_create", "id": "iso", "input": "base-cfd", "type": "isosurface", "view": 0,
                       "parameters": {"field": {"name": "LinearTruth"}, "values": [2]}})
        layer = next(l for l in scene.spec["layers"] if l["input"] == "iso")
        assert layer["field"]["name"] == "LinearTruth"
        assert scene.actors[layer["id"]].GetMapper().GetScalarVisibility()
    finally:
        scene.close()
