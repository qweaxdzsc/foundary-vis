"""三维模型（含开源 CAD STEP/IGES、GLB/glTF/OFF）与点云（PLY/PCD/XYZ/PTS/LAS）读取、顶点补齐及三维渲染测试。"""

from __future__ import annotations

from pathlib import Path
import struct

import pytest
from fastapi.testclient import TestClient

from ai4e_viz.modules.dataAssets.serverFiles import CASE_DIR
from ai4e_viz.modules.visPhysField.modules.fieldVisualization.displayStyle import DisplayStyle, validate_display_style
from ai4e_viz.modules.visPhysField.rendering import build_display, display_property
from ai4e_viz.readers.mesh import inspect_mesh, read_mesh
from ai4e_viz.readers.pointcloud import is_point_cloud
from ai4e_viz.service.api import app
from ai4e_viz.service.runtime import Runtime


@pytest.mark.parametrize(
    "rel_path",
    [
        "model3d/cad_frustum.step",
        "model3d/cad_sleeve.stp",
        "model3d/cad_nozzle.iges",
        "model3d/cad_sphere.igs",
    ],
)
def test_cad_step_and_iges_tessellation_and_fields(rel_path):
    """STEP/STP/IGES/IGS 经 OpenCASCADE 自适应剖分后具备有效三角面片与 solid_id/face_id 单元字段。"""
    mesh = read_mesh(CASE_DIR / rel_path)
    assert mesh.GetNumberOfPoints() > 10
    assert mesh.GetNumberOfCells() > 10
    assert not is_point_cloud(mesh)
    info = inspect_mesh(CASE_DIR / rel_path)
    cell_fields = {f["name"] for f in info["fields"] if f["association"] == "cell"}
    assert {"solid_id", "face_id"}.issubset(cell_fields)


@pytest.mark.parametrize(
    "rel_path",
    [
        "model3d/mounting_flange.stl",
        "model3d/torus_ring.obj",
        "model3d/colored_polyhedron.ply",
        "model3d/aerospace_capsule.glb",
        "model3d/stepped_bracket.gltf",
        "model3d/geodesic_shell.off",
    ],
)
def test_standard_3d_models_read_cleanly(rel_path):
    """通用三维模型格式可正常读为非空面片网格。"""
    mesh = read_mesh(CASE_DIR / rel_path)
    assert mesh.GetNumberOfPoints() >= 8
    assert mesh.GetNumberOfCells() >= 4
    assert not is_point_cloud(mesh)


@pytest.mark.parametrize(
    "rel_path,expected_field",
    [
        ("pointcloud/terrain_rgb.ply", "RGB"),
        ("pointcloud/helix_scan.pcd", "intensity"),
        ("pointcloud/gaussian_peak.xyz", "intensity"),
        ("pointcloud/pipe_scan.pts", "Intensities"),
        ("pointcloud/urban_lidar.las", "classification"),
    ],
)
def test_pointcloud_readers_ensure_vertices_and_default_point_display(rel_path, expected_field):
    """全部 5 种点云自动补齐顶点单元、保留标量/真彩属性，并默认以点云模式与 5px 点大小装配。"""
    mesh = read_mesh(CASE_DIR / rel_path)
    assert mesh.GetNumberOfPoints() >= 100
    assert mesh.GetNumberOfCells() >= 1
    assert is_point_cloud(mesh)
    info = inspect_mesh(CASE_DIR / rel_path)
    point_fields = {f["name"] for f in info["fields"] if f["association"] == "point"}
    assert expected_field in point_fields

    actor, _ = build_display(mesh, {"visible": True, "style": {"mode": "surface"}})
    assert actor.GetProperty().GetRepresentationAsString() == "Points"
    assert actor.GetProperty().GetPointSize() == pytest.approx(7.0)
    # 含 RGB/Color 数组时在未指定标量场的情况下启用真彩色直绘。
    if any(n.lower() in ("rgb", "rgba", "colors", "color") for n in point_fields):
        assert actor.GetMapper().GetScalarVisibility() == 1


def test_pcd_ascii_and_xyz_rgb_and_laz_rejection(tmp_path):
    """覆盖 ASCII PCD、带 RGB 列的 XYZ，以及压缩 LAZ 给出明确中文拒绝。"""
    ascii_pcd = tmp_path / "sample.pcd"
    ascii_pcd.write_text(
        "VERSION 0.7\nFIELDS x y z intensity\nSIZE 4 4 4 4\nTYPE F F F F\nCOUNT 1 1 1 1\n"
        "WIDTH 3\nHEIGHT 1\nPOINTS 3\nDATA ascii\n"
        "0 0 0 10\n1 0 0 20\n0 1 1 30\n",
        encoding="utf-8",
    )
    m_pcd = read_mesh(ascii_pcd)
    assert m_pcd.GetNumberOfPoints() == 3 and m_pcd.GetNumberOfCells() == 3

    rgb_xyz = tmp_path / "colored.xyz"
    rgb_xyz.write_text("2\n0 0 0 255 0 0\n1 1 1 0 255 0\n", encoding="utf-8")
    m_xyz = read_mesh(rgb_xyz)
    assert m_xyz.GetNumberOfPoints() == 2
    assert m_xyz.GetPointData().GetArray("RGB") is not None

    fake_laz = tmp_path / "compressed.las"
    hdr = bytearray(227)
    hdr[0:4] = b"LASF"
    struct.pack_into("<BB", hdr, 24, 1, 2)
    struct.pack_into("<H", hdr, 94, 227)
    struct.pack_into("<I", hdr, 96, 227)
    struct.pack_into("<B", hdr, 104, 130)  # 点格式 >= 128 标识 LAZ 压缩
    struct.pack_into("<H", hdr, 105, 26)
    struct.pack_into("<I", hdr, 107, 1)
    fake_laz.write_bytes(bytes(hdr) + b"\x00" * 26)
    with pytest.raises(ValueError, match="LAZ"):
        read_mesh(fake_laz)


def test_point_display_style_validation():
    """points 显示模式与 point_size 合法范围校验。"""
    validated = validate_display_style(DisplayStyle(representation="points", point_size=9.0))
    assert validated.representation == "points" and validated.point_size == 9.0
    prop = display_property({"mode": "points", "point_size": 12})
    assert prop.GetRepresentationAsString() == "Points"
    assert prop.GetPointSize() == pytest.approx(12.0)
    with pytest.raises(ValueError, match="点大小"):
        validate_display_style(DisplayStyle(representation="points", point_size=0))
    with pytest.raises(ValueError, match="invalid_point_size"):
        display_property({"mode": "points", "point_size": 50})


def test_pointcloud_uint8_scalar_uses_map_scalars():
    """uint8 标量场（如 LAS classification）着色时必须强制走色表映射，避免 VTK/vtk.js 当直接像素值变黑。"""
    import vtk

    mesh = read_mesh(CASE_DIR / "pointcloud/urban_lidar.las")
    actor, legend = build_display(
        mesh,
        {
            "visible": True,
            "field": {"name": "classification", "association": "point"},
            "style": {"mode": "points", "point_size": 10},
        },
    )
    mapper = actor.GetMapper()
    assert mapper.GetScalarVisibility() == 1
    assert mapper.GetColorMode() == vtk.VTK_COLOR_MODE_MAP_SCALARS
    assert legend is not None

    # 真实离屏渲染检查：着色后的点云必须出现明显彩色（非全黑）像素。
    win = vtk.vtkRenderWindow()
    win.SetOffScreenRendering(1)
    win.SetSize(160, 120)
    ren = vtk.vtkRenderer()
    ren.SetBackground(0.05, 0.06, 0.08)
    ren.AddActor(actor)
    ren.ResetCamera()
    win.AddRenderer(ren)
    try:
        win.Render()
        w2i = vtk.vtkWindowToImageFilter()
        w2i.SetInput(win)
        w2i.Update()
        scalars = w2i.GetOutput().GetPointData().GetScalars()
        bright = 0
        for idx in range(scalars.GetNumberOfTuples()):
            r, g, b = scalars.GetTuple3(idx)
            if max(r, g, b) > 90:
                bright += 1
        assert bright > 30
    finally:
        win.RemoveRenderer(ren)
        win.Finalize()


def test_cad_and_pointcloud_offscreen_render_smoke():
    """在真实会话中导入 STEP 开源 CAD 与 LAS 点云，验证无头离屏渲染均能产出有效 PNG。"""
    app.state.runtime = Runtime()
    cid = app.state.runtime.register(
        {
            "username": "tester",
            "scope": {"scope_id": "p:t", "project_id": "p", "task_id": "t", "root": "/tmp/ai4e-vis-cad-render", "writable": False},
            "sources": [],
            "bindings": [],
            "file_roots": {},
        }
    )["context_id"]
    with TestClient(app) as client:
        sid = client.post("/api/phys/sessions", json={"context_id": cid}).json()["session_id"]
        try:
            for ex_id in ("model3d-step-block", "pointcloud-las-lidar"):
                res = client.post(f"/api/phys/sessions/{sid}/examples", json={"context_id": cid, "example_id": ex_id})
                assert res.status_code == 200, res.text
            img = client.post(
                f"/api/phys/sessions/{sid}/render",
                json={"context_id": cid, "width": 200, "height": 150},
            )
            assert img.status_code == 200, img.text
            assert img.content[:8] == b"\x89PNG\r\n\x1a\n"
            assert len(img.content) > 500
        finally:
            client.delete(f"/api/phys/sessions/{sid}", params={"context_id": cid})
