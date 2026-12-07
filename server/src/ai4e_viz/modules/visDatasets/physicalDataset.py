"""完整网格、显式点云和时间数据读取；不使用预览抽稀结果计算。"""

import math
import xml.etree.ElementTree as ET
from copy import deepcopy
from pathlib import Path

from ai4e_viz.modules.dataAssets import resolve_external, verify_dependency_member
from ai4e_viz.readers.mesh import VTKHDF_SUFFIXES, vtkhdf_time_steps

# 命名块与 PVD 清单只随文件身份变化；工作台每次刷新或播帧都问一次，不能每次从盘重读整网。
_NAMED_BLOCK_CACHE: dict[tuple, list[dict]] = {}
_PVD_ENTRY_CACHE: dict[tuple, list[tuple[float, str]]] = {}


def _named_block_cache_key(path, reader: str | None):
    """路径、阅读器和修改时间共同决定缓存项，内容变了必须重新列出。"""
    resolved = Path(path)
    try:
        stat = resolved.stat()
        stamp = (stat.st_mtime_ns, stat.st_size)
    except OSError:
        stamp = (None, None)
    return (str(resolved), reader or "", stamp)


def pvd_entries(path: Path) -> list[tuple[float, str]]:
    """解析并缓存 PVD 的 (timestep, file) 条目清单。"""
    resolved = Path(path).resolve()
    key = _named_block_cache_key(resolved, "pvd")
    cached = _PVD_ENTRY_CACHE.get(key)
    if cached is not None:
        return list(cached)
    entries: list[tuple[float, str]] = []
    for elem in ET.parse(resolved).iter("DataSet"):
        file_ref = elem.attrib.get("file")
        if not file_ref:
            continue
        raw_t = elem.attrib.get("timestep")
        if raw_t is None:
            continue
        entries.append((float(raw_t), file_ref))
    _PVD_ENTRY_CACHE[key] = list(entries)
    return entries


# PVD（XML float64）与 VTKHDF（HDF5 float32）混用时存在 ~1e-7 量级单精度尾差，统一用 1e-6 相对容差对齐。
TIME_REL_TOL = 1e-6
TIME_ABS_TOL = 1e-9


def _match_time(selected: float, times: list[float]) -> float | None:
    """精确优先匹配物理时间，其次采用单精度容差对齐跨格式精度误差；真正缺帧返回 None。"""
    if selected in times:
        return selected
    best = min(times, key=lambda value: abs(value - selected))
    if math.isclose(best, selected, rel_tol=TIME_REL_TOL, abs_tol=TIME_ABS_TOL):
        return best
    return None


def source_times(binding: dict) -> list[float]:
    """读取明确时间清单（PVD、VTKHDF 或显式帧序列），静态数据不虚构时间。"""
    path = Path(binding["path"])
    suffix = path.suffix.lower()
    if suffix == ".pvd":
        return sorted({t for t, _ in pvd_entries(path)})
    if suffix in VTKHDF_SUFFIXES or binding.get("reader") == "vtkhdf":
        return [t for t, _ in vtkhdf_time_steps(path, binding.get("reader"))]
    return sorted(float(x["time"]) for x in binding.get("frames", []))


def resolve_physical_target(source: dict, bindings: list[dict], time: float | None = None):
    """时间索引、VTKHDF 步号与直接来源统一解析到精确目标（路径, 步号, 时间数组）。"""
    binding = resolve_external(source, bindings, verify_all_dependencies=False)
    path = Path(binding["path"])
    suffix = path.suffix.lower()
    times = source_times(binding)
    step: int | None = None
    if times:
        requested = times[0] if time is None else float(time)
        selected = _match_time(requested, times)
        if selected is None:
            raise ValueError("missing_time_frame")
        if suffix == ".pvd":
            entries = [
                file_ref
                for t, file_ref in pvd_entries(path)
                if math.isclose(t, selected, rel_tol=TIME_REL_TOL, abs_tol=TIME_ABS_TOL)
            ]
            part = source.get("part", 0)
            if part >= len(entries):
                raise ValueError("invalid_time_part")
            from ai4e_viz.infrastructure.storage.atomic import contained

            target = contained(path.parent, entries[part])
            verify_dependency_member(binding, path.parent, target)
            path = target
        elif suffix in VTKHDF_SUFFIXES or source.get("reader") == "vtkhdf":
            pairs = vtkhdf_time_steps(path, source.get("reader"))
            matched = next(
                (idx for t, idx in pairs if math.isclose(t, selected, rel_tol=TIME_REL_TOL, abs_tol=TIME_ABS_TOL)),
                None,
            )
            if matched is None:
                raise ValueError("missing_time_frame")
            step = matched
        else:
            frame = next(
                f for f in binding["frames"]
                if math.isclose(float(f["time"]), selected, rel_tol=TIME_REL_TOL, abs_tol=TIME_ABS_TOL)
            )
            path = Path(frame["path"])
            from ai4e_viz.modules.dataAssets import source_fingerprint

            if source_fingerprint(path) != frame["revision"]:
                raise ValueError("source_revision_mismatch")
    return path, step, times


def resolve_physical_path(source: dict, bindings: list[dict], time: float | None = None):
    """兼容既有只取路径与时间数组的调用方。"""
    path, _, times = resolve_physical_target(source, bindings, time)
    return path, times


def load_physical(source: dict, bindings: list[dict], time: float | None = None):
    """精确选择时间和块，数组必须声明几何与实体身份。"""
    path, step, times = resolve_physical_target(source, bindings, time)
    if source.get("geometry"):
        from ai4e_viz.conversion.tensor_points import read_tensor_points

        mesh = read_tensor_points(path, source["geometry"])
    else:
        from ai4e_viz.readers.mesh import read_mesh

        mesh = read_mesh(path, source.get("block"), source.get("reader"), step=step)
    for count, attributes in [
        (mesh.GetNumberOfPoints(), mesh.GetPointData()),
        (mesh.GetNumberOfCells(), mesh.GetCellData()),
    ]:
        for i in range(attributes.GetNumberOfArrays()):
            array = attributes.GetArray(i)
            if array is not None and array.GetNumberOfTuples() != count:
                raise ValueError("physical_field_entity_count_mismatch")
    return mesh, times


def describe_physical(mesh) -> dict:
    """按 VTK 修改时间复用画像，返回副本避免表单污染后续读取。"""
    stamp = mesh.GetMTime()
    cached = getattr(mesh, "_vis_profile", None)
    if cached is not None and cached[0] == stamp:
        return deepcopy(cached[1])
    fields = []
    for association, arrays in [("point", mesh.GetPointData()), ("cell", mesh.GetCellData())]:
        for i in range(arrays.GetNumberOfArrays()):
            a = arrays.GetArray(i)
            if a:
                fields.append(
                    {
                        "name": a.GetName(),
                        "association": association,
                        "components": a.GetNumberOfComponents(),
                        "range": list(a.GetRange(-1)),
                    }
                )
    profile = {
        "points": mesh.GetNumberOfPoints(),
        "cells": mesh.GetNumberOfCells(),
        "bounds": list(mesh.GetBounds()),
        "dimension": max(
            (mesh.GetCell(i).GetCellDimension() for i in range(mesh.GetNumberOfCells())), default=0
        ),
        "fields": fields,
    }
    mesh._vis_profile = (stamp, profile)
    return deepcopy(profile)


def list_named_blocks(path, reader: str | None = None) -> list[dict]:
    """只列出带名称的二维块，不把多块合并进显示网格。"""
    key = _named_block_cache_key(path, reader)
    cached = _NAMED_BLOCK_CACHE.get(key)
    if cached is not None:
        return [dict(item) for item in cached]

    from pathlib import Path

    import vtk
    from ai4e_viz.readers.mesh import _read

    mesh = _read(Path(path), reader)
    if not mesh.IsA("vtkCompositeDataSet"):
        _NAMED_BLOCK_CACHE[key] = []
        return []
    iterator = mesh.NewIterator()
    iterator.InitTraversal()
    surfaces = []
    index = 0
    while not iterator.IsDoneWithTraversal():
        part = iterator.GetCurrentDataObject()
        meta = iterator.GetCurrentMetaData()
        name = ""
        if meta is not None and meta.Has(vtk.vtkCompositeDataSet.NAME()):
            name = meta.Get(vtk.vtkCompositeDataSet.NAME()) or ""
        iterator.GoToNextItem()
        current = index
        index += 1
        if part is None or not name or not hasattr(part, "GetNumberOfCells"):
            continue
        dimension = max(
            (part.GetCell(i).GetCellDimension() for i in range(part.GetNumberOfCells())),
            default=0,
        )
        if dimension > 2 or part.GetNumberOfPoints() <= 0:
            continue
        surfaces.append(
            {
                "block": current,
                "name": name,
                "dimension": dimension,
                "points": part.GetNumberOfPoints(),
                "cells": part.GetNumberOfCells(),
            }
        )
    _NAMED_BLOCK_CACHE[key] = [dict(item) for item in surfaces]
    return surfaces


def list_named_surfaces(path, mesh=None, reader: str | None = None) -> list[dict]:
    """授权文件中的命名二维块，以及当前网格上的文字分区。"""
    from ai4e_viz.modules.visEngine import list_named_regions

    items = []
    if path:
        for block in list_named_blocks(path, reader):
            items.append(
                {
                    "kind": "block",
                    "name": block["name"],
                    "index": block["block"],
                    "text": f"{block['name']}（网格块）",
                    "value": f"block:{block['block']}:{block['name']}",
                }
            )
    if mesh is not None:
        for region in list_named_regions(mesh):
            items.append(
                {
                    "kind": "patch",
                    "name": region["name"],
                    "text": f"{region['name']}（分区）",
                    "value": f"patch:{region['name']}",
                }
            )
    return items
