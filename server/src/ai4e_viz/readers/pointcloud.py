"""点云读取器（PCD / XYZ / LAS）与纯点云顶点单元补齐，零额外重依赖。"""

from __future__ import annotations

import re
import struct
from pathlib import Path

import numpy as np

POINTCLOUD_CUSTOM_SUFFIXES = frozenset({".pcd", ".xyz", ".las"})


def is_point_cloud(mesh) -> bool:
    """判断 VTK 数据集是否为不含面片/线段的纯点云。"""
    if mesh is None or not mesh.IsA("vtkPolyData"):
        return False
    return (
        mesh.GetNumberOfPoints() > 0
        and mesh.GetNumberOfPolys() == 0
        and mesh.GetNumberOfLines() == 0
        and mesh.GetNumberOfStrips() == 0
    )


def ensure_vertex_cells(mesh):
    """为只有点坐标、没有拓扑单元的 vtkPolyData 补齐顶点单元，避免三维管线不可见。"""
    if mesh is None or not mesh.IsA("vtkPolyData"):
        return mesh
    n_pts = int(mesh.GetNumberOfPoints())
    if n_pts <= 0 or int(mesh.GetNumberOfCells()) > 0:
        return mesh
    import vtk
    from vtk.util.numpy_support import numpy_to_vtkIdTypeArray

    offsets = np.arange(n_pts + 1, dtype=np.int64)
    conn = np.arange(n_pts, dtype=np.int64)
    verts = vtk.vtkCellArray()
    verts.SetData(
        numpy_to_vtkIdTypeArray(np.ascontiguousarray(offsets), deep=True),
        numpy_to_vtkIdTypeArray(np.ascontiguousarray(conn), deep=True),
    )
    mesh.SetVerts(verts)
    return mesh


def _build_point_polydata(xyz: np.ndarray, arrays: dict[str, np.ndarray]):
    """由坐标数组与属性字典构造带顶点单元的 vtkPolyData。"""
    import vtk
    from vtk.util.numpy_support import numpy_to_vtk

    coords = np.asarray(xyz, dtype=np.float64)
    if coords.ndim != 2 or coords.shape[1] != 3 or coords.shape[0] == 0:
        raise ValueError("empty_or_invalid_mesh")
    # 坐标幅值过大（如测绘 UTM）时保持 float64 避免精度塌陷。
    if float(np.max(np.abs(coords))) < 1e5:
        coords = coords.astype(np.float32)

    vtk_pts = vtk.vtkPoints()
    vtk_pts.SetData(numpy_to_vtk(np.ascontiguousarray(coords), deep=True))

    poly = vtk.vtkPolyData()
    poly.SetPoints(vtk_pts)
    for name, values in arrays.items():
        arr_np = np.ascontiguousarray(values)
        vtk_arr = numpy_to_vtk(arr_np, deep=True)
        vtk_arr.SetName(name)
        poly.GetPointData().AddArray(vtk_arr)
    return ensure_vertex_cells(poly)


def _unpack_pcl_rgb(raw: np.ndarray, *, with_alpha: bool = False) -> np.ndarray:
    """将 PCL 打包在 float32/uint32 中的 rgb/rgba 还原为 uint8 多分量数组。"""
    bits = raw.view(np.uint32) if raw.dtype == np.float32 else raw.astype(np.uint32)
    r = ((bits >> 16) & 0xFF).astype(np.uint8)
    g = ((bits >> 8) & 0xFF).astype(np.uint8)
    b = (bits & 0xFF).astype(np.uint8)
    if with_alpha:
        a = ((bits >> 24) & 0xFF).astype(np.uint8)
        return np.stack([r, g, b, a], axis=-1)
    return np.stack([r, g, b], axis=-1)


def _lzf_decompress(src: bytes, expected_size: int) -> bytes:
    """纯 Python LZF 解压，用于支持 PCL PCD binary_compressed 载荷。"""
    out = bytearray()
    i = 0
    n = len(src)
    while i < n:
        ctrl = src[i]
        i += 1
        if ctrl < 32:
            length = ctrl + 1
            out.extend(src[i:i + length])
            i += length
        else:
            length = ctrl >> 5
            ref = len(out) - ((ctrl & 0x1F) << 8) - 1
            if length == 7:
                length += src[i]
                i += 1
            ref -= src[i]
            i += 1
            length += 2
            if ref < 0:
                raise ValueError("PCD 压缩数据损坏")
            for _ in range(length):
                out.append(out[ref])
                ref += 1
    if expected_size > 0 and len(out) != expected_size:
        raise ValueError("PCD 压缩载荷长度不匹配")
    return bytes(out)


def read_pcd(path: Path):
    """读取 PCL .pcd 点云（支持 ASCII、binary、binary_compressed），保留强度与 RGB。"""
    raw = Path(path).read_bytes()
    header: dict[str, list[str]] = {}
    pos = 0
    data_mode = ""
    while pos < len(raw):
        nl = raw.find(b"\n", pos)
        if nl < 0:
            line_bytes = raw[pos:]
            pos = len(raw)
        else:
            line_bytes = raw[pos:nl]
            pos = nl + 1
        text = line_bytes.decode("ascii", errors="replace").strip()
        if not text or text.startswith("#"):
            continue
        parts = text.split()
        key = parts[0].upper()
        header[key] = parts[1:]
        if key == "DATA":
            data_mode = parts[1].lower() if len(parts) > 1 else ""
            break

    fields = header.get("FIELDS") or []
    sizes = [int(v) for v in (header.get("SIZE") or [])]
    types = [v.upper() for v in (header.get("TYPE") or [])]
    counts = [int(v) for v in (header.get("COUNT") or ["1"] * len(fields))]
    if not fields or len(sizes) != len(fields) or len(types) != len(fields) or len(counts) != len(fields):
        raise ValueError("PCD 文件头字段定义不完整")

    n_points = int((header.get("POINTS") or ["0"])[0])
    if n_points <= 0:
        w = int((header.get("WIDTH") or ["0"])[0])
        h = int((header.get("HEIGHT") or ["1"])[0])
        n_points = w * h
    if n_points <= 0:
        raise ValueError("empty_or_invalid_mesh")

    type_map = {
        ("F", 4): np.float32,
        ("F", 8): np.float64,
        ("I", 1): np.int8,
        ("I", 2): np.int16,
        ("I", 4): np.int32,
        ("I", 8): np.int64,
        ("U", 1): np.uint8,
        ("U", 2): np.uint16,
        ("U", 4): np.uint32,
        ("U", 8): np.uint64,
    }
    payload = raw[pos:]
    columns: dict[str, np.ndarray] = {}

    if data_mode == "ascii":
        rows = []
        for line in payload.decode("utf-8", errors="replace").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            rows.append([float(tok) for tok in stripped.split()])
        if not rows:
            raise ValueError("empty_or_invalid_mesh")
        mat = np.asarray(rows, dtype=np.float64)
        col = 0
        for name, sz, tp, cnt in zip(fields, sizes, types, counts):
            dt = type_map.get((tp, sz), np.float32)
            chunk = mat[:, col:col + cnt]
            columns[name] = chunk[:, 0].astype(dt) if cnt == 1 else chunk.astype(dt)
            col += cnt
    elif data_mode == "binary":
        dtype_fields = []
        for idx, (name, sz, tp, cnt) in enumerate(zip(fields, sizes, types, counts)):
            dt = type_map.get((tp, sz))
            if dt is None:
                raise ValueError(f"不支持的 PCD 字段类型：{tp}{sz}")
            uniq = f"f{idx}_{name}"
            dtype_fields.append((uniq, dt) if cnt == 1 else (uniq, dt, (cnt,)))
        rec_dtype = np.dtype(dtype_fields)
        needed = rec_dtype.itemsize * n_points
        if len(payload) < needed:
            raise ValueError("PCD 二进制载荷长度不足")
        table = np.frombuffer(payload[:needed], dtype=rec_dtype, count=n_points)
        for idx, name in enumerate(fields):
            columns[name] = np.array(table[f"f{idx}_{name}"])
    elif data_mode == "binary_compressed":
        if len(payload) < 8:
            raise ValueError("PCD 压缩头长度不足")
        comp_size, uncomp_size = struct.unpack("<II", payload[:8])
        decompressed = _lzf_decompress(payload[8:8 + comp_size], uncomp_size)
        offset = 0
        for name, sz, tp, cnt in zip(fields, sizes, types, counts):
            dt = type_map.get((tp, sz))
            if dt is None:
                raise ValueError(f"不支持的 PCD 字段类型：{tp}{sz}")
            nbytes = n_points * sz * cnt
            arr = np.frombuffer(decompressed[offset:offset + nbytes], dtype=dt)
            columns[name] = arr.reshape(n_points, cnt) if cnt > 1 else arr
            offset += nbytes
    else:
        raise ValueError(f"不支持的 PCD 数据模式：{data_mode or '未知'}")

    lower_map = {k.lower(): k for k in columns}
    if not all(axis in lower_map for axis in ("x", "y", "z")):
        raise ValueError("PCD 缺少 x/y/z 坐标字段")
    xyz = np.stack(
        [columns[lower_map["x"]], columns[lower_map["y"]], columns[lower_map["z"]]],
        axis=-1,
    ).astype(np.float64)

    point_arrays: dict[str, np.ndarray] = {}
    consumed = {lower_map["x"], lower_map["y"], lower_map["z"]}

    if all(n in lower_map for n in ("normal_x", "normal_y", "normal_z")):
        nx, ny, nz = lower_map["normal_x"], lower_map["normal_y"], lower_map["normal_z"]
        point_arrays["normals"] = np.stack([columns[nx], columns[ny], columns[nz]], axis=-1).astype(np.float32)
        consumed.update({nx, ny, nz})

    for rgb_key, has_a in (("rgba", True), ("rgb", False)):
        if rgb_key in lower_map:
            orig = lower_map[rgb_key]
            arr = columns[orig]
            point_arrays["RGBA" if has_a else "RGB"] = _unpack_pcl_rgb(arr, with_alpha=has_a)
            consumed.add(orig)

    for name, arr in columns.items():
        if name in consumed or name == "_":
            continue
        point_arrays[name] = arr.astype(np.float32) if arr.dtype == np.float64 else arr

    return _build_point_polydata(xyz, point_arrays)


_XYZ_SPLIT = re.compile(r"[\s,;]+")


def read_xyz(path: Path):
    """读取通用文本点云 .xyz（兼容注释头、首行点数、可选列名与强度/RGB 附加列）。"""
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    headers: list[str] | None = None
    rows: list[list[float]] = []

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith("//"):
            continue
        tokens = [t for t in _XYZ_SPLIT.split(line) if t]
        if not tokens:
            continue
        # 首行可能是单个整数（点数声明）或列名表头。
        if not rows:
            if len(tokens) == 1:
                try:
                    int(tokens[0])
                    continue
                except ValueError:
                    pass
            try:
                nums = [float(t) for t in tokens]
            except ValueError:
                headers = [t.strip() for t in tokens]
                continue
            if len(nums) >= 3:
                rows.append(nums)
            continue
        try:
            nums = [float(t) for t in tokens]
        except ValueError:
            continue
        if len(nums) >= 3:
            rows.append(nums)

    if not rows:
        raise ValueError("empty_or_invalid_mesh")
    ncols = min(len(r) for r in rows)
    mat = np.asarray([r[:ncols] for r in rows], dtype=np.float64)
    xyz = mat[:, :3]
    extra = mat[:, 3:]
    point_arrays: dict[str, np.ndarray] = {}

    if extra.shape[1] > 0:
        if headers and len(headers) >= 3 + extra.shape[1]:
            names = [h.lower() for h in headers[3:3 + extra.shape[1]]]
            if all(c in names for c in ("r", "g", "b")):
                ri, gi, bi = names.index("r"), names.index("g"), names.index("b")
                rgb = extra[:, [ri, gi, bi]]
                if float(np.max(rgb)) <= 1.0 and float(np.min(rgb)) >= 0.0:
                    rgb = np.round(rgb * 255.0)
                point_arrays["RGB"] = np.clip(rgb, 0, 255).astype(np.uint8)
                for idx, orig in enumerate(headers[3:3 + extra.shape[1]]):
                    if idx not in (ri, gi, bi):
                        point_arrays[orig] = extra[:, idx].astype(np.float32)
            else:
                for idx, orig in enumerate(headers[3:3 + extra.shape[1]]):
                    point_arrays[orig] = extra[:, idx].astype(np.float32)
        elif extra.shape[1] == 1:
            point_arrays["intensity"] = extra[:, 0].astype(np.float32)
        elif extra.shape[1] == 3:
            if float(np.min(extra)) >= 0.0 and float(np.max(extra)) <= 255.0 and np.allclose(extra, np.round(extra)):
                point_arrays["RGB"] = extra.astype(np.uint8)
            else:
                point_arrays["normals"] = extra.astype(np.float32)
        elif extra.shape[1] >= 4:
            rgb = extra[:, :3]
            if float(np.min(rgb)) >= 0.0 and float(np.max(rgb)) <= 255.0:
                if float(np.max(rgb)) <= 1.0:
                    rgb = np.round(rgb * 255.0)
                point_arrays["RGB"] = np.clip(rgb, 0, 255).astype(np.uint8)
                point_arrays["intensity"] = extra[:, 3].astype(np.float32)
            else:
                for idx in range(extra.shape[1]):
                    point_arrays[f"attr_{idx}"] = extra[:, idx].astype(np.float32)

    return _build_point_polydata(xyz, point_arrays)


def read_las(path: Path):
    """纯 Python + NumPy 读取未压缩 ASPRS LAS 1.0–1.4 点云（保留强度、分类与 RGB）。"""
    raw = Path(path).read_bytes()
    if len(raw) < 227 or raw[:4] != b"LASF":
        raise ValueError("无效的 LAS 点云文件头")

    ver_major, ver_minor = struct.unpack_from("<BB", raw, 24)
    header_size = struct.unpack_from("<H", raw, 94)[0]
    offset_to_points = struct.unpack_from("<I", raw, 96)[0]
    point_format_raw = struct.unpack_from("<B", raw, 104)[0]
    if point_format_raw >= 128:
        raise ValueError("暂不支持 LAZ 压缩点云，请先解压为未压缩 LAS")
    point_format = point_format_raw & 0x3F
    record_len = struct.unpack_from("<H", raw, 105)[0]
    legacy_count = struct.unpack_from("<I", raw, 107)[0]
    sx, sy, sz = struct.unpack_from("<ddd", raw, 131)
    ox, oy, oz = struct.unpack_from("<ddd", raw, 155)

    # LAS 1.4 扩展 64 位点数位于字节偏移 247。
    if (ver_major, ver_minor) >= (1, 4) and header_size >= 375 and len(raw) >= 255:
        ext_count = struct.unpack_from("<Q", raw, 247)[0]
        n_points = ext_count if ext_count > 0 else legacy_count
    else:
        n_points = legacy_count

    if n_points <= 0 or record_len < 20 or offset_to_points + n_points * record_len > len(raw):
        raise ValueError("LAS 点云记录长度或点数无效")

    buf = np.frombuffer(raw, dtype=np.uint8, count=n_points * record_len, offset=offset_to_points).reshape(n_points, record_len)

    # 所有 LAS 点格式（0–10）前 14 字节布局一致：int32 X, int32 Y, int32 Z, uint16 intensity。
    xi = buf[:, 0:4].copy().view("<i4").ravel()
    yi = buf[:, 4:8].copy().view("<i4").ravel()
    zi = buf[:, 8:12].copy().view("<i4").ravel()
    intensity = buf[:, 12:14].copy().view("<u2").ravel().astype(np.float32)

    xyz = np.stack([xi * sx + ox, yi * sy + oy, zi * sz + oz], axis=-1)
    point_arrays: dict[str, np.ndarray] = {"intensity": intensity}

    # 分类字节位置：格式 0–5 在偏移 15（低 5 位），格式 6–10 在偏移 16。
    if point_format <= 5 and record_len > 15:
        point_arrays["classification"] = (buf[:, 15] & 0x1F).astype(np.uint8)
    elif point_format >= 6 and record_len > 16:
        point_arrays["classification"] = buf[:, 16].astype(np.uint8)

    # RGB 偏移：格式 2 为 20，格式 3/5 为 28，格式 7/8/10 为 30。
    rgb_offset = {2: 20, 3: 28, 5: 28, 7: 30, 8: 30, 10: 30}.get(point_format)
    if rgb_offset is not None and record_len >= rgb_offset + 6:
        r16 = buf[:, rgb_offset:rgb_offset + 2].copy().view("<u2").ravel()
        g16 = buf[:, rgb_offset + 2:rgb_offset + 4].copy().view("<u2").ravel()
        b16 = buf[:, rgb_offset + 4:rgb_offset + 6].copy().view("<u2").ravel()
        max_rgb = int(max(r16.max(initial=0), g16.max(initial=0), b16.max(initial=0)))
        if max_rgb > 255:
            rgb = np.stack([(r16 >> 8), (g16 >> 8), (b16 >> 8)], axis=-1).astype(np.uint8)
        else:
            rgb = np.stack([r16, g16, b16], axis=-1).astype(np.uint8)
        point_arrays["RGB"] = rgb

    return _build_point_polydata(xyz, point_arrays)
