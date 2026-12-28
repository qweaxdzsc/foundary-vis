"""物理场输出生产器，只在显式请求时写入分配的暂存目录。"""

import csv
import json
from pathlib import Path

import vtk

from .modules.fieldVisualization.view import camera_spec
from .scene import Scene

MAX_SCENE3D_SURFACE_POINTS = 5_000_000


def _extract_polydata(mesh):
    """把任意 VTK 数据集或复合数据集抽取为可序列化表面 vtkPolyData。"""
    if mesh is None:
        return None
    if mesh.IsA("vtkPolyData"):
        return mesh
    if mesh.IsA("vtkCompositeDataSet"):
        geom = vtk.vtkCompositeDataGeometryFilter()
        geom.SetInputData(mesh)
        geom.Update()
        return geom.GetOutput()
    surface = vtk.vtkDataSetSurfaceFilter()
    surface.SetInputData(mesh)
    surface.Update()
    return surface.GetOutput()


def _export_scene3d(scene, options: dict, output: Path) -> list[Path]:
    """按固定修订输出报告三维组件契约（scene.json + 多对象 .vtp 表面网格），严格守五百万点预算。"""
    views = scene.spec.get("views") or [{"id": 0}]
    target_view_id = options.get("view", views[0]["id"])
    view_idx = next((i for i, v in enumerate(views) if v["id"] == target_view_id), None)
    if view_idx is None:
        raise ValueError("export_view_missing")

    renderer = scene.renderers[view_idx] if view_idx < len(scene.renderers) else None
    background = list(renderer.GetBackground()) if renderer is not None else list(views[view_idx].get("background", [1.0, 1.0, 1.0]))
    raw_camera = camera_spec(renderer.GetActiveCamera()) if renderer is not None else views[view_idx].get("camera")
    camera = None
    if isinstance(raw_camera, dict) and all(isinstance(raw_camera.get(k), (list, tuple)) and len(raw_camera[k]) == 3 for k in ("position", "focal_point", "view_up")):
        camera = {
            "position": [float(v) for v in raw_camera["position"]],
            "focal_point": [float(v) for v in raw_camera["focal_point"]],
            "view_up": [float(v) for v in raw_camera["view_up"]],
            "parallel_projection": bool(raw_camera.get("parallel_projection", False)),
        }
        ps = raw_camera.get("parallel_scale")
        if isinstance(ps, (int, float)) and ps > 0:
            camera["parallel_scale"] = float(ps)

    max_points = int(options.get("max_surface_points", MAX_SCENE3D_SURFACE_POINTS))
    total_points = 0
    objects: list[dict] = []
    written: list[Path] = []
    source_names = {s["id"]: s.get("name") or s["id"] for s in (scene.spec.get("sources") or []) if isinstance(s, dict) and s.get("id")}

    for idx, layer in enumerate(scene.spec.get("layers") or []):
        if not layer.get("visible", True):
            continue
        layer_view = layer.get("view", views[0]["id"])
        if layer_view != target_view_id:
            continue
        mesh = scene.datasets.get(layer.get("input"))
        # 取实际显示的标量和颜色表，保留分量、模长、用户指定范围和色带。
        actor = scene.actors.get(layer.get("id"))
        mapper = actor.GetMapper() if actor is not None else None
        field = layer.get("field") or {}
        if field and mapper and mapper.GetInput() is not None:
            mesh = mapper.GetInput()
        poly = _extract_polydata(mesh)
        if poly is None or poly.GetNumberOfPoints() == 0:
            continue
        pts = int(poly.GetNumberOfPoints())
        total_points += pts
        if total_points > max_points:
            raise ValueError("scene3d_point_budget_exceeded")

        filename = f"object_{idx}.vtp"
        vtp_path = output / filename
        writer = vtk.vtkXMLPolyDataWriter()
        writer.SetFileName(str(vtp_path))
        writer.SetInputData(poly)
        writer.SetDataModeToAscii()
        writer.SetCompressorTypeToNone()
        if writer.Write() == 0 or not vtp_path.is_file() or vtp_path.stat().st_size == 0:
            raise ValueError("scene3d_export_failed")
        written.append(vtp_path)

        style = layer.get("style") or {}
        obj: dict = {
            "id": str(layer.get("id") or f"obj-{idx}"),
            "name": str(layer.get("name") or source_names.get(layer.get("input"), layer.get("input") or f"对象 {idx + 1}")),
            "file": filename,
            "visible": True,
        }
        if isinstance(style.get("opacity"), (int, float)):
            obj["opacity"] = float(style["opacity"])
        if isinstance(style.get("color"), list) and len(style["color"]) == 3:
            obj["color"] = [float(c) for c in style["color"]]
        array_name = field.get("name") if isinstance(field, dict) else None
        if array_name:
            raw_assoc = str(field.get("association") or "point").lower()
            assoc = "cells" if raw_assoc.startswith("cell") else "points"
            attrs = poly.GetCellData() if assoc == "cells" else poly.GetPointData()
            arr = attrs.GetArray(array_name)
            if arr is None or arr.GetNumberOfComponents() != 1:
                if not attrs.GetArray("__vis_scalar"):
                    assoc = "points" if assoc == "cells" else "cells"
                    attrs = poly.GetPointData() if assoc == "points" else poly.GetCellData()
                arr = attrs.GetArray("__vis_scalar")
                if arr is None:
                    raise ValueError("scene3d_field_missing")
                obj["field_label"] = f"{array_name} ({field.get('component', 'magnitude')})"
                array_name = "__vis_scalar"
            obj.update(array=str(array_name), association=assoc)
            lut = mapper.GetLookupTable() if mapper else None
            if lut and lut.IsA("vtkLookupTable") and 2 <= lut.GetNumberOfTableValues() <= 256:
                obj["palette"] = [list(lut.GetTableValue(i)[:3]) for i in range(lut.GetNumberOfTableValues())]
                obj["range"] = list(mapper.GetScalarRange())
            else:
                obj["range"] = list((layer.get("color") or {}).get("range") or arr.GetRange())
        objects.append(obj)

    if not objects:
        raise ValueError("scene3d_empty_scene")

    manifest = {
        "schema": 1,
        "objects": objects,
        "background": [float(c) for c in background[:3]],
        **({"camera": camera} if isinstance(camera, dict) else {}),
    }
    scene_path = output / "scene.json"
    scene_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return [scene_path, *written]


def csv_value(value):
    """单分量字段写数值单元格，矢量保留分量列表，缺失保持空值。"""
    return value[0] if isinstance(value, list) and len(value) == 1 else value


def capture(scene, path: Path, width=1280, height=720, transparent=False):
    """从同一 VTK 场景捕获固定尺寸 PNG。"""
    if not 64 <= width <= 8192 or not 64 <= height <= 8192:
        raise ValueError("export_size_out_of_range")
    scene.window.SetSize(width, height)
    scene.window.SetAlphaBitPlanes(1 if transparent else 0)
    for renderer in scene.renderers:
        renderer.SetBackgroundAlpha(0 if transparent else 1)
    scene.window.Render()
    image = vtk.vtkWindowToImageFilter()
    image.SetInput(scene.window)
    if transparent:
        image.SetInputBufferTypeToRGBA()
    image.ReadFrontBufferOff()
    image.Update()
    writer = vtk.vtkPNGWriter()
    writer.SetFileName(str(path))
    writer.SetInputConnection(image.GetOutputPort())
    writer.Write()
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError("image_export_failed")


def produce(bindings: list, spec: dict, options: dict, output: Path, progress=None) -> list[Path]:
    """固定配置/时间/相机轨迹生成 PNG、CSV、PNG 序列或 MP4。"""
    scene = Scene(bindings, spec)
    try:

        def select_view():
            """时间更新会重装 renderer，每帧重新选择固定视图。"""
            scene.window.SetSize(int(options.get("width", 1280)), int(options.get("height", 720)))
            if options.get("view") is None:
                scene.add_annotations()
                return
            view_id = options["view"]
            indices = [i for i, v in enumerate(scene.spec["views"]) if v["id"] == view_id]
            if not indices:
                raise ValueError("export_view_missing")
            index = indices[0]
            for i, renderer in enumerate(scene.renderers):
                renderer.SetDraw(i == index)
                if i == index:
                    renderer.SetViewport(0, 0, 1, 1)
            scene.add_annotations()

        kind = options["format"]
        transparent = options.get("transparent_background", False)
        if not isinstance(transparent, bool):
            raise ValueError("invalid_transparent_background")  # noqa: TRY004 - 请求校验沿用业务 ValueError 协议。
        if transparent and kind not in ("png", "png_sequence"):
            raise ValueError("transparent_format_not_supported")
        if kind == "csv":
            chart = options.get("chart") or {}
            if options.get("operation") == "plot_over_line" or options.get("kind") == "plot_over_line":
                path = output / "line_chart.csv"
                from .modules.dataOverview.lineChart import line_chart_table

                source_id = options.get('source') or chart.get('source')
                node = next((n for n in scene.spec['pipeline'] if n['id'] == source_id and n['type'] == 'plot_over_line'), None)
                if node:
                    mesh = scene.datasets.get(node['id'])
                    rows = list(getattr(mesh, '_vis_line_rows', []) or [])
                    settings = {**node.get('chart', {}), **{key: options[key] for key in ('x_array', 'y_arrays') if key in options}}
                else:
                    if not options.get('input') or not (options.get('point1') or options.get('start')) or not (options.get('point2') or options.get('end')):
                        raise ValueError('line_chart_requires_source_descriptor')
                    rows = scene.command({'operation': 'plot_over_line', 'input': options['input'],
                                          'point1': options.get('point1') or options.get('start'),
                                          'point2': options.get('point2') or options.get('end'),
                                          'resolution': int(options.get('resolution', 1000)),
                                          'fields': options.get('fields')})['rows']
                    settings = options
                headers, body = line_chart_table(rows, settings.get('x_array') or 'arc_length', list(settings.get('y_arrays') or []))
                # 兼容旧客户端交表格，但必须与固定修订真实重建结果完全相符。
                if chart.get('headers') is not None and (chart['headers'] != headers or chart.get('body') != body):
                    raise ValueError('line_chart_data_conflict')
                with path.open("w", newline="", encoding="utf-8") as stream:
                    writer = csv.writer(stream)
                    writer.writerow(headers)
                    for row in body:
                        writer.writerow(["" if cell is None else cell for cell in row])
                return [path]
            rows = scene.command(
                {
                    "operation": options.get("operation", "probe"),
                    "input": options["input"],
                    "positions": options["positions"],
                    **({"fields": options["fields"]} if "fields" in options else {}),
                }
            )["rows"]
            fields = sorted(
                {key for row in rows for key in (row.get("fields") or row.get("values") or {})}
            )
            path = output / "probe.csv"
            with path.open("w", newline="", encoding="utf-8") as stream:
                writer = csv.writer(stream)
                writer.writerow(["time", "x", "y", "z", "valid", *fields])
                for row in rows:
                    writer.writerow(
                        [
                            row.get("time"),
                            *row["position"],
                            row["valid"],
                            *(
                                csv_value((row.get("fields") or row.get("values") or {}).get(key))
                                for key in fields
                            ),
                        ]
                    )
            return [path]
        width, height = int(options.get("width", 1280)), int(options.get("height", 720))
        if kind == "png":
            path = output / "view.png"
            select_view()
            capture(scene, path, width, height, transparent)
            return [path]
        if kind == "vtp":
            # 直接取科学数据集，避免显示映射消掉未选中的物理字段。
            poly = _extract_polydata(scene.datasets.get(options["node"]))
            if poly is None or not poly.GetNumberOfPoints():
                raise ValueError("empty_vtp_selection")
            path = output / "selection.vtp"
            writer = vtk.vtkXMLPolyDataWriter()
            writer.SetInputData(poly)
            writer.SetFileName(str(path))
            if not writer.Write():
                raise ValueError("vtp_export_failed")
            return [path]
        if kind == "scene3d":
            return _export_scene3d(scene, options, output)
        if kind not in ("png_sequence", "mp4"):
            raise ValueError("unsupported_export_format")
        times = options.get("times") or scene.times or [None]
        import math

        if scene.times and any(
            not any(math.isclose(float(t), float(st), rel_tol=1e-6, abs_tol=1e-9) for st in scene.times)
            for t in times
        ):
            raise ValueError("export_time_not_in_dataset")
        cameras = options.get("cameras", [])
        total = max(len(times), len(cameras))
        if total > 10000:
            raise ValueError("too_many_export_frames")
        active_source = scene.spec.get("time", {}).get("active_source")
        paths = []
        for i in range(total):
            time = times[min(i, len(times) - 1)]
            if time is not None:
                scene.command({
                    "operation": "time",
                    "value": time,
                    **({"source": active_source} if active_source else {}),
                })
            if cameras:
                scene.command({"operation": "camera", "camera": cameras[min(i, len(cameras) - 1)]})
            path = output / f"frame-{i:06d}.png"
            select_view()
            capture(scene, path, width, height, transparent)
            paths.append(path)
            if progress:
                progress(i + 1, total)
        if kind == "mp4":
            import imageio.v2 as imageio

            fps = int(options.get("fps", 24))
            if not 1 <= fps <= 120:
                raise ValueError("invalid_export_fps")
            video = output / "animation.mp4"
            with imageio.get_writer(video, fps=fps, codec="libx264", macro_block_size=2) as writer:
                for path in paths:
                    writer.append_data(imageio.imread(path))
            for path in paths:
                path.unlink()
            return [video]
        return paths
    finally:
        scene.close()
