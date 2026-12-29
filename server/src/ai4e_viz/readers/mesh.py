"""读取 VTK 数据结构并保留块、点场、单元场和几何归属。"""

from pathlib import Path
import xml.etree.ElementTree as ET

from .cad import CAD_SUFFIXES, read_cad
from .pointcloud import POINTCLOUD_CUSTOM_SUFFIXES, ensure_vertex_cells, read_las, read_pcd, read_xyz

VTKHDF_SUFFIXES = frozenset({".vtkhdf", ".vtkh5", ".h5", ".hdf5"})
_VTKHDF_TIME_CACHE: dict[tuple, list[tuple[float, int]]] = {}


def _stat_key(path: Path, extra: str = "") -> tuple:
    """按文件真实路径、修改时间与大小构造缓存键，内容变更后自动失效。"""
    resolved = Path(path).resolve()
    try:
        st = resolved.stat()
        stamp = (st.st_mtime_ns, st.st_size)
    except OSError:
        stamp = (None, None)
    return (str(resolved), extra, stamp)


def vtkhdf_time_steps(path: Path, reader: str | None = None) -> list[tuple[float, int]]:
    """轻量读取 VTKHDF 头信息中的多时间步清单（物理时间, 步号）；静态文件返回空列表。"""
    target = Path(path)
    if reader != "vtkhdf" and target.suffix.lower() not in VTKHDF_SUFFIXES:
        return []
    key = _stat_key(target, reader or "")
    cached = _VTKHDF_TIME_CACHE.get(key)
    if cached is not None:
        return list(cached)
    import vtk

    instance = vtk.vtkHDFReader()
    instance.SetFileName(str(target))
    instance.UpdateInformation()
    steps = int(instance.GetNumberOfSteps())
    if steps <= 1:
        _VTKHDF_TIME_CACHE[key] = []
        return []
    out_info = instance.GetOutputInformation(0)
    ts_key = vtk.vtkStreamingDemandDrivenPipeline.TIME_STEPS()
    if out_info is not None and out_info.Has(ts_key) and out_info.Length(ts_key) == steps:
        raw_pairs = [(float(out_info.Get(ts_key, idx)), idx) for idx in range(steps)]
    else:
        raw_pairs = [(float(idx), idx) for idx in range(steps)]
    # 按物理时间升序排列，同一时间戳保留首个步号，确保时间轴严格单调。
    seen: set[float] = set()
    ordered: list[tuple[float, int]] = []
    for time_value, step_index in sorted(raw_pairs, key=lambda item: (item[0], item[1])):
        if time_value in seen:
            continue
        seen.add(time_value)
        ordered.append((time_value, step_index))
    _VTKHDF_TIME_CACHE[key] = list(ordered)
    return ordered


def _read(path: Path, reader: str | None = None, step: int | None = None):
    import vtk

    suffix = reader or path.suffix.lower()
    if suffix in CAD_SUFFIXES:
        return read_cad(path)
    if suffix == ".pcd":
        return read_pcd(path)
    if suffix == ".xyz":
        return read_xyz(path)
    if suffix == ".las":
        return read_las(path)

    readers = {
        ".vtk": vtk.vtkDataSetReader,
        ".vtp": vtk.vtkXMLPolyDataReader,
        ".vtu": vtk.vtkXMLUnstructuredGridReader,
        ".vtkhdf": vtk.vtkHDFReader,
        ".vtkh5": vtk.vtkHDFReader,
        ".h5": vtk.vtkHDFReader,
        ".hdf5": vtk.vtkHDFReader,
        ".vti": vtk.vtkXMLImageDataReader,
        ".vts": vtk.vtkXMLStructuredGridReader,
        ".vtr": vtk.vtkXMLRectilinearGridReader,
        ".vtm": vtk.vtkXMLMultiBlockDataReader,
        ".pvtu": vtk.vtkXMLPUnstructuredGridReader,
        ".pvtp": vtk.vtkXMLPPolyDataReader,
        ".pvti": vtk.vtkXMLPImageDataReader,
        ".pvtr": vtk.vtkXMLPRectilinearGridReader,
        ".pvts": vtk.vtkXMLPStructuredGridReader,
        ".stl": vtk.vtkSTLReader,
        ".ply": vtk.vtkPLYReader,
        ".obj": vtk.vtkOBJReader,
        ".glb": vtk.vtkGLTFReader,
        ".gltf": vtk.vtkGLTFReader,
        ".off": vtk.vtkOFFReader,
        ".pts": vtk.vtkPTSReader,
        "vtkhdf": vtk.vtkHDFReader,
    }
    factory = readers.get(suffix)
    if not factory:
        raise ValueError("unsupported_mesh_format")
    instance = factory()
    instance.SetFileName(str(path))
    if path.suffix.lower() == ".vtk":
        instance.ReadAllScalarsOn()
        instance.ReadAllVectorsOn()
    if suffix in (".glb", ".gltf") and hasattr(instance, "ApplyDeformationsToGeometryOn"):
        instance.ApplyDeformationsToGeometryOn()
    if step is not None:
        if isinstance(step, bool) or not isinstance(step, int) or step < 0:
            raise ValueError("invalid_time_step")
        if hasattr(instance, "SetStep"):
            instance.SetStep(step)
    instance.Update()
    data = instance.GetOutput()
    if data is None:
        raise ValueError("empty_or_invalid_mesh")
    return data


def _leaf_name(iterator):
    """复合块名称来自元数据，无名块不编造。"""
    import vtk

    meta = iterator.GetCurrentMetaData()
    if meta is None or not meta.Has(vtk.vtkCompositeDataSet.NAME()):
        return ""
    return meta.Get(vtk.vtkCompositeDataSet.NAME()) or ""


def _leaves(data):
    iterator = data.NewIterator()
    iterator.InitTraversal()
    leaves = []
    while not iterator.IsDoneWithTraversal():
        current = iterator.GetCurrentDataObject()
        if current is not None:
            leaves.append((current, _leaf_name(iterator)))
        iterator.GoToNextItem()
    return leaves


def _merge_leaves(parts):
    """未指定单块时将多个有效子块合并为统一网格，支持本地与远程渲染。"""
    import vtk

    if all(part.IsA("vtkPolyData") for part in parts):
        appender = vtk.vtkAppendPolyData()
        for part in parts:
            appender.AddInputData(part)
        appender.Update()
        return appender.GetOutput()
    appender = vtk.vtkAppendFilter()
    for part in parts:
        appender.AddInputData(part)
    appender.Update()
    return appender.GetOutput()


def composite_blocks(path: Path, reader: str | None = None) -> list[dict]:
    """列出复合文件（.vtm 或指向 .vtm 的 .pvd）中的非空叶子块元数据。"""
    target = Path(path)
    if target.suffix.lower() == ".pvd":
        try:
            first = next(ET.parse(target).iter("DataSet"), None)
        except ET.ParseError:
            return []
        if first is None or not first.attrib.get("file"):
            return []
        member = (target.parent / first.attrib["file"]).resolve()
        if not member.is_relative_to(target.parent.resolve()) or not member.is_file():
            return []
        target = member
    if target.suffix.lower() != ".vtm":
        return []
    mesh = _read(target, reader)
    if not mesh.IsA("vtkCompositeDataSet"):
        return []
    blocks = []
    for index, (part, name) in enumerate(_leaves(mesh)):
        if not hasattr(part, "GetNumberOfPoints") or part.GetNumberOfPoints() <= 0:
            continue
        blocks.append(
            {
                "block": index,
                "name": name or f"块 {index + 1}",
                "points": part.GetNumberOfPoints(),
                "cells": part.GetNumberOfCells() if hasattr(part, "GetNumberOfCells") else 0,
            }
        )
    return blocks


def read_mesh(path: Path, block: int | None = None, reader: str | None = None, step: int | None = None):
    """读取单网格或复合网格；支持 VTKHDF 步号，指定 block 返回单块，未指定 block 时自动合并有效子块。"""
    mesh = _read(path, reader, step=step)
    if mesh.IsA("vtkCompositeDataSet"):
        leaves = _leaves(mesh)
        if block is not None:
            if not 0 <= int(block) < len(leaves):
                raise ValueError("invalid_block_selection")
            mesh = leaves[int(block)][0]
        else:
            valid = [
                part
                for part, _ in leaves
                if hasattr(part, "GetNumberOfPoints") and part.GetNumberOfPoints() > 0
            ]
            if not valid:
                raise ValueError("empty_or_invalid_mesh")
            mesh = valid[0] if len(valid) == 1 else _merge_leaves(valid)
    if not hasattr(mesh, "GetNumberOfPoints") or mesh.GetNumberOfPoints() == 0:
        raise ValueError("empty_or_invalid_mesh")
    return ensure_vertex_cells(mesh)


def _describe(mesh, prefix=""):
    fields = [
        {
            "id": prefix + "geometry:points",
            "field_id": prefix + "geometry:points",
            "name": "points",
            "association": "geometry",
            "shape": [mesh.GetNumberOfPoints(), 3],
            "dtype": "float",
            "components": 3,
            "unit": None,
        }
    ]
    for association, data in [
        ("point", mesh.GetPointData()),
        ("cell", mesh.GetCellData()),
        ("global", mesh.GetFieldData()),
    ]:
        for i in range(data.GetNumberOfArrays()):
            a = data.GetArray(i)
            if a is None:
                continue
            name = a.GetName() or f"array_{i}"
            fields.append(
                {
                    "id": f"{prefix}{association}:{name}",
                    "field_id": f"{prefix}{association}:{name}",
                    "name": name,
                    "association": association,
                    "shape": [a.GetNumberOfTuples(), a.GetNumberOfComponents()],
                    "dtype": a.GetDataTypeAsString(),
                    "components": a.GetNumberOfComponents(),
                    "unit": None,
                }
            )
    return {
        "kind": "mesh",
        "points": mesh.GetNumberOfPoints(),
        "cells": mesh.GetNumberOfCells(),
        "bounds": list(mesh.GetBounds()),
        "dataset_type": mesh.GetClassName(),
        "fields": fields,
    }


def inspect_mesh(path: Path, reader: str | None = None) -> dict:
    """检查实际字段和块目录；未知单位不猜测。"""
    mesh = _read(path, reader)
    if mesh.IsA("vtkCompositeDataSet"):
        blocks = [
            {"block": i, "name": name, **_describe(part, f"block:{i}:")}
            for i, (part, name) in enumerate(_leaves(mesh))
            if hasattr(part, "GetNumberOfPoints") and part.GetNumberOfPoints() > 0
        ]
        return {
            "kind": "mesh",
            "dataset_type": mesh.GetClassName(),
            "blocks": blocks,
            "fields": [],
            "requires_block_selection": False,
        }
    if not hasattr(mesh, "GetNumberOfPoints") or mesh.GetNumberOfPoints() == 0:
        raise ValueError("empty_or_invalid_mesh")
    return _describe(ensure_vertex_cells(mesh))


def list_named_blocks(path: Path, reader: str | None = None) -> list[dict]:
    """只列出带名称的二维块，不合并到显示网格。"""
    mesh = _read(path, reader)
    if not mesh.IsA("vtkCompositeDataSet"):
        return []
    surfaces = []
    for index, (part, name) in enumerate(_leaves(mesh)):
        if not name or not hasattr(part, "GetNumberOfCells"):
            continue
        dimension = max(
            (part.GetCell(i).GetCellDimension() for i in range(part.GetNumberOfCells())),
            default=0,
        )
        if dimension > 2 or part.GetNumberOfPoints() <= 0:
            continue
        surfaces.append(
            {
                "block": index,
                "name": name,
                "dimension": dimension,
                "points": part.GetNumberOfPoints(),
                "cells": part.GetNumberOfCells(),
            }
        )
    return surfaces
