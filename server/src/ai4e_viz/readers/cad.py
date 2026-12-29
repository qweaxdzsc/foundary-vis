"""开源 CAD（STEP/IGES）无头读取与自适应三角网格剖分，统一转为 VTK 多边形网格。"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np

CAD_SUFFIXES = frozenset({".step", ".stp", ".iges", ".igs"})


def _load_ocp_modules():
    """延迟加载 OpenCASCADE Python 绑定，缺失时给出可读中文提示。"""
    try:
        from OCP.Bnd import Bnd_Box
        from OCP.BRep import BRep_Tool
        from OCP.BRepBndLib import BRepBndLib
        from OCP.BRepMesh import BRepMesh_IncrementalMesh
        from OCP.IFSelect import IFSelect_RetDone
        from OCP.IGESControl import IGESControl_Reader
        from OCP.STEPControl import STEPControl_Reader
        from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED, TopAbs_SOLID
        from OCP.TopExp import TopExp_Explorer
        from OCP.TopLoc import TopLoc_Location
        from OCP.TopoDS import TopoDS
    except ImportError as exc:
        raise ValueError("缺少开源 CAD 依赖 cadquery-ocp，无法解析 STEP/IGES 文件") from exc
    return {
        "Bnd_Box": Bnd_Box,
        "BRep_Tool": BRep_Tool,
        "BRepBndLib": BRepBndLib,
        "BRepMesh_IncrementalMesh": BRepMesh_IncrementalMesh,
        "IFSelect_RetDone": IFSelect_RetDone,
        "IGESControl_Reader": IGESControl_Reader,
        "STEPControl_Reader": STEPControl_Reader,
        "TopAbs_FACE": TopAbs_FACE,
        "TopAbs_REVERSED": TopAbs_REVERSED,
        "TopAbs_SOLID": TopAbs_SOLID,
        "TopExp_Explorer": TopExp_Explorer,
        "TopLoc_Location": TopLoc_Location,
        "TopoDS": TopoDS,
    }


def _collect_face_solid_ids(shape, ocp) -> list[tuple[object, int, int]]:
    """遍历实体与自由曲面，为每个去重后的拓扑面分配稳定的 (面对象, solid_id, face_id)，兼容 OCCT 7/8。"""
    ordered: list[tuple[object, int, int]] = []
    seen_faces: list[object] = []
    to_face = getattr(ocp["TopoDS"], "Face_s", None) or ocp["TopoDS"].Face

    def _find_or_add(face) -> int | None:
        for existing in seen_faces:
            if face.IsSame(existing):
                return None
        seen_faces.append(face)
        return len(seen_faces)

    solid_explorer = ocp["TopExp_Explorer"](shape, ocp["TopAbs_SOLID"])
    solid_idx = 0
    while solid_explorer.More():
        solid_idx += 1
        solid = solid_explorer.Current()
        face_explorer = ocp["TopExp_Explorer"](solid, ocp["TopAbs_FACE"])
        while face_explorer.More():
            face = to_face(face_explorer.Current())
            face_id = _find_or_add(face)
            if face_id is not None:
                ordered.append((face, solid_idx, face_id))
            face_explorer.Next()
        solid_explorer.Next()

    # 补充 IGES/STEP 中的自由曲面（未归属任何实体）
    free_explorer = ocp["TopExp_Explorer"](shape, ocp["TopAbs_FACE"])
    while free_explorer.More():
        face = to_face(free_explorer.Current())
        face_id = _find_or_add(face)
        if face_id is not None:
            ordered.append((face, 0, face_id))
        free_explorer.Next()

    return ordered


def read_cad(path: Path):
    """读取 .step/.stp/.iges/.igs 文件并自适应三角剖分为带 solid_id/face_id 的 vtkPolyData。"""
    import vtk
    from vtk.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray

    target = Path(path)
    suffix = target.suffix.lower()
    if suffix not in CAD_SUFFIXES:
        raise ValueError("unsupported_cad_format")

    ocp = _load_ocp_modules()
    reader = ocp["STEPControl_Reader"]() if suffix in (".step", ".stp") else ocp["IGESControl_Reader"]()
    status = reader.ReadFile(str(target))
    if status != ocp["IFSelect_RetDone"]:
        raise ValueError(f"CAD 文件读取失败（{target.name}）")
    reader.TransferRoots()
    shape = reader.OneShape()
    if shape is None or shape.IsNull():
        raise ValueError("empty_or_invalid_mesh")

    # 按模型包围盒对角线自适应选择线性弦高容差，兼顾曲面平滑与面片体积。
    bbox = ocp["Bnd_Box"]()
    bnd_add = getattr(ocp["BRepBndLib"], "Add_s", None) or ocp["BRepBndLib"].Add
    bnd_add(shape, bbox)
    if bbox.IsVoid():
        raise ValueError("empty_or_invalid_mesh")
    cmin, cmax = bbox.CornerMin(), bbox.CornerMax()
    diag = math.sqrt((cmax.X() - cmin.X()) ** 2 + (cmax.Y() - cmin.Y()) ** 2 + (cmax.Z() - cmin.Z()) ** 2)
    linear_deflection = max(diag * 0.004, 1e-4) if diag > 0 else 1e-3
    ocp["BRepMesh_IncrementalMesh"](shape, linear_deflection, False, 0.35, True)

    all_points: list[tuple[float, float, float]] = []
    all_triangles: list[tuple[int, int, int]] = []
    solid_ids: list[int] = []
    face_ids: list[int] = []
    get_tri = getattr(ocp["BRep_Tool"], "Triangulation_s", None) or ocp["BRep_Tool"].Triangulation

    for face, solid_id, face_id in _collect_face_solid_ids(shape, ocp):
        location = ocp["TopLoc_Location"]()
        tri = get_tri(face, location)
        if tri is None or tri.NbNodes() <= 0 or tri.NbTriangles() <= 0:
            continue
        trsf = location.Transformation()
        reversed_face = face.Orientation() == ocp["TopAbs_REVERSED"]
        offset = len(all_points)
        for i in range(1, tri.NbNodes() + 1):
            pt = tri.Node(i).Transformed(trsf)
            all_points.append((pt.X(), pt.Y(), pt.Z()))
        for i in range(1, tri.NbTriangles() + 1):
            n1, n2, n3 = tri.Triangle(i).Get()
            i1, i2, i3 = offset + n1 - 1, offset + n2 - 1, offset + n3 - 1
            all_triangles.append((i1, i3, i2) if reversed_face else (i1, i2, i3))
            solid_ids.append(solid_id)
            face_ids.append(face_id)

    if not all_points or not all_triangles:
        raise ValueError("empty_or_invalid_mesh")

    pts_np = np.asarray(all_points, dtype=np.float64)
    if float(np.max(np.abs(pts_np))) < 1e5:
        pts_np = pts_np.astype(np.float32)

    vtk_pts = vtk.vtkPoints()
    vtk_pts.SetData(numpy_to_vtk(np.ascontiguousarray(pts_np), deep=True))

    tri_np = np.asarray(all_triangles, dtype=np.int64)
    n_tri = len(tri_np)
    offsets = np.arange(0, n_tri * 3 + 1, 3, dtype=np.int64)
    polys = vtk.vtkCellArray()
    polys.SetData(
        numpy_to_vtkIdTypeArray(np.ascontiguousarray(offsets), deep=True),
        numpy_to_vtkIdTypeArray(np.ascontiguousarray(tri_np.ravel()), deep=True),
    )

    poly = vtk.vtkPolyData()
    poly.SetPoints(vtk_pts)
    poly.SetPolys(polys)

    solid_arr = numpy_to_vtk(np.ascontiguousarray(np.asarray(solid_ids, dtype=np.int32)), deep=True)
    solid_arr.SetName("solid_id")
    face_arr = numpy_to_vtk(np.ascontiguousarray(np.asarray(face_ids, dtype=np.int32)), deep=True)
    face_arr.SetName("face_id")
    poly.GetCellData().AddArray(solid_arr)
    poly.GetCellData().AddArray(face_arr)

    # 按特征角切分尖锐棱边并保留平滑曲面法向，确保 CAD 倒角与平面光照清晰。
    normals = vtk.vtkPolyDataNormals()
    normals.SetInputData(poly)
    normals.SplittingOn()
    normals.SetFeatureAngle(35.0)
    normals.ConsistencyOff()
    normals.AutoOrientNormalsOff()
    normals.ComputePointNormalsOn()
    normals.ComputeCellNormalsOff()
    normals.Update()
    return normals.GetOutput()
