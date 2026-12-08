"""声明式场景装配；一次 Apply 成功后才替换现有视图。"""

import json
import math
from collections import OrderedDict
from copy import deepcopy

import vtk

from ai4e_viz.modules.visDatasets import describe_physical, load_physical
from ai4e_viz.modules.visEngine import apply_paraview_light_kit, entity, sync_shadow_camera_aspect
from ai4e_viz.modules.visTaskManage import balanced_layout, layout_rectangles, normalize_physical_spec, validate_file_spec


def default_spec(sources: list[dict]) -> dict:
    """构造无隐式对齐、无相机联动的初始工作台配置。"""
    return normalize_physical_spec(
        {
            "schema_version": 1,
            "kind": "phys_field",
            "sources": sources,
            "pipeline": [],
            "layers": [
                {"id": "layer-" + s["id"], "input": s["id"], "visible": True, "view": 0}
                for s in sources
            ],
            "views": [{"id": 0}],
            "link_groups": [],
            "time": {},
            "renderer": "local",
            "implementation": {"engine": "vtk", "schema": 1},
        }
    )


from .modules.fieldVisualization.view import camera_spec, set_camera


def camera_link_unit_notice(sources: list[dict]) -> str:
    """已声明坐标单位不一致时提示，不阻止全体窗口共用相机。"""
    units: set[str] = set()
    for source in sources:
        space = source.get("coordinate_space")
        if not isinstance(space, dict):
            continue
        unit = str(space.get("unit") or "").strip()
        if unit:
            units.add(unit)
    if len(units) > 1:
        return "相机已联动；来源单位不一致：" + "、".join(sorted(units))
    return ""


class Scene:
    """工作区独占 VTK 数据与渲染窗口，保存只返回配置。"""

    def __init__(self, bindings: list[dict], spec: dict):
        """创建独立管线；窗口只在渲染或明确导出时使用。"""
        self.bindings = bindings
        self.mesh_cache = OrderedDict()
        self.geometries = {}
        self.last_extraction = None
        self.filter_cache = {}
        self.decorations = []
        self.legends = {}
        self.renderer_pool = []
        self.camera_pool = []
        self.decoration_pool = []
        self.annotation_pool = []
        self.camera_observers = []
        self.window = vtk.vtkRenderWindow()
        self.window.SetOffScreenRendering(1)
        self.window.SetSize(1280, 720)
        self.window.SetMultiSamples(0)
        self.renderers = []
        self.datasets = {}
        self.spec = {}
        self.times = []
        self.source_times: dict[str, list[float]] = {}
        self.all_times: list[float] = []
        self.missing = []
        self.seed_actors = {}
        self.preview_seed_owner = None
        self.plane_widget_actors = []
        self.plane_widget_handles = {}
        self.plane_view_id = None
        self.plane_hit_geometry = {}
        self.camera_link_notice = ""
        self.apply(spec)

    @staticmethod
    def _merge_times(raw_values: list[float]) -> list[float]:
        """按浮点容差升序去重时间数组，兼容 PVD(float64) 与 VTKHDF(float32)。"""
        merged: list[float] = []
        for value in sorted(float(v) for v in raw_values):
            if merged and math.isclose(value, merged[-1], rel_tol=1e-6, abs_tol=1e-9):
                continue
            merged.append(value)
        return merged

    @staticmethod
    def source_time(spec: dict, source_id: str) -> float | None:
        """读取指定来源当前应加载的物理时间；优先取独立时间映射，缺省回退顶层 time.value。"""
        time_spec = spec.get("time") or {}
        per_source = time_spec.get("per_source")
        if isinstance(per_source, dict) and source_id in per_source and per_source[source_id] is not None:
            return float(per_source[source_id])
        value = time_spec.get("value")
        return None if value is None else float(value)

    def apply(self, spec: dict) -> dict:
        """先完整验证和计算，再提交显示；无效 Apply 不破坏旧画面。"""
        spec = normalize_physical_spec(validate_file_spec(spec))
        self.reconcile_lic_renderers(spec)
        if self.spec and self.spec.get("renderer", "local") != spec.get("renderer", "local"):
            raise ValueError("renderer_change_requires_new_session")
        views = spec["views"] if "views" in spec else [{"id": 0}]
        spec["views"] = views
        spec.setdefault("time", {})
        view_indices = {v["id"]: i for i, v in enumerate(views)}
        rectangles = layout_rectangles(spec.get("layout"))
        if spec.get("renderer", "local") not in ("local", "remote"):
            raise ValueError("invalid_renderer")
        datasets, missing = {}, []
        from ai4e_viz.modules.dataAssets import resolve_external
        from ai4e_viz.modules.visDatasets import source_times as read_source_times

        # 逐来源读取独立时间轴；不同工况时间戳互不干扰，避免切帧或播放时隐藏其他模型。
        declared_by_source: dict[str, list[float]] = {}
        all_raw_times: list[float] = []
        for source in spec["sources"]:
            binding = resolve_external(source, self.bindings, verify_all_dependencies=False)
            ts = self._merge_times(read_source_times(binding))
            if ts:
                declared_by_source[source["id"]] = ts
                all_raw_times.extend(ts)
        all_times = self._merge_times(all_raw_times)
        time_spec = spec["time"]
        temporal_ids = list(declared_by_source.keys())
        if not temporal_ids:
            time_spec.pop("value", None)
            time_spec.pop("active_source", None)
            time_spec.pop("per_source", None)
        else:
            raw_per = time_spec.get("per_source")
            per_source: dict[str, float] = (
                {
                    sid: float(val)
                    for sid, val in raw_per.items()
                    if sid in declared_by_source and val is not None
                }
                if isinstance(raw_per, dict)
                else {}
            )
            active_source = time_spec.get("active_source")
            if active_source not in declared_by_source:
                active_source = temporal_ids[0]
            legacy_value = time_spec.get("value")
            for sid in temporal_ids:
                if sid in per_source:
                    continue
                ts = declared_by_source[sid]
                if sid == active_source and legacy_value is not None:
                    per_source[sid] = float(legacy_value)
                elif (
                    legacy_value is not None
                    and not raw_per
                    and any(math.isclose(float(legacy_value), t, rel_tol=1e-6, abs_tol=1e-9) for t in ts)
                ):
                    # 兼容旧保存配置仅写顶层 time.value：有匹配帧的来源对齐到该时刻，无匹配帧的驻留首帧不消失。
                    per_source[sid] = float(legacy_value)
                else:
                    per_source[sid] = ts[0]
            time_spec["active_source"] = active_source
            time_spec["per_source"] = per_source
            time_spec["value"] = per_source[active_source]
        cache_limit = max(16, len(spec["sources"]) * 4)
        for source in spec["sources"]:
            try:
                sid = source["id"]
                selected_time = time_spec["per_source"][sid] if sid in declared_by_source else None
                cache_key = json.dumps([source, selected_time], sort_keys=True)
                if cache_key in self.mesh_cache:
                    mesh = self.mesh_cache[cache_key]
                    self.mesh_cache.move_to_end(cache_key)
                else:
                    mesh, loaded_times = load_physical(source, self.bindings, selected_time)
                    if loaded_times:
                        declared_by_source[sid] = self._merge_times(loaded_times)
                    from ai4e_viz.modules.visEngine import reuse_geometry

                    geometry_key = json.dumps(source, sort_keys=True)
                    self.geometries[geometry_key] = reuse_geometry(
                        mesh, self.geometries.get(geometry_key)
                    )
                    self.mesh_cache[cache_key] = mesh
                    while len(self.mesh_cache) > cache_limit:
                        self.mesh_cache.popitem(last=False)
            except ValueError as exc:
                if str(exc) != "missing_time_frame":
                    raise
                missing.append(source["id"])
                continue
            datasets[source["id"]] = mesh
        staged_cache = {}
        for node in spec.get("pipeline", []):
            if node["id"] in datasets:
                raise ValueError("duplicate_pipeline_identity")
            if node["input"] in missing:
                missing.append(node["id"])
                continue
            if node["input"] not in datasets:
                raise ValueError("pipeline_input_missing_or_cycle")
            from .modules.fieldVisualization.cutAnalysis import execute_analysis
            from .modules.fieldVisualization.vectorField import execute_vector

            operation = execute_vector if node["type"] == "glyph" else execute_analysis
            mesh = datasets[node["input"]]
            seed_mesh = self.resolve_seed_mesh(node, datasets, spec)
            # 基础显示保留完整体网格；只有显式等高线在其表面提取。
            key = (
                id(mesh),
                id(seed_mesh) if seed_mesh is not None else None,
                json.dumps([node["type"], node.get("parameters", {})], sort_keys=True),
            )
            cached = self.filter_cache.get(node["id"])
            if node["type"] == "surface":
                result = mesh
            elif cached and cached[0] == key:
                result = cached[1]
            else:
                if node["type"] == "contour" and any(
                    n["id"] == node["input"] and n["type"] == "surface" for n in spec["pipeline"]
                ):
                    from ai4e_viz.modules.visEngine import apply_filter

                    mesh = apply_filter(mesh, {"type": "surface"})
                result = (
                    operation(mesh, node, seed_mesh)
                    if node["type"] != "glyph"
                    else operation(mesh, node)
                )
            datasets[node["id"]] = result
            staged_cache[node["id"]] = (key, result, mesh)
        renderers, actors = [], {}
        for i, view in enumerate(views):
            renderer = vtk.vtkRenderer()
            renderer.SetBackground(view.get("background", [0.14, 0.21, 0.29]))
            renderer.SetViewport(rectangles[view["id"]])
            renderers.append(renderer)
        layer_ids = set()
        for layer in spec.get("layers", []):
            if layer["id"] in layer_ids:
                raise ValueError("duplicate_layer_identity")
            layer_ids.add(layer["id"])
            if layer["input"] in missing:
                continue
            if layer["input"] not in datasets:
                raise ValueError("layer_input_missing")
            view_id = layer.get("view", views[0]["id"] if views else None)
            if view_id not in view_indices:
                raise ValueError("layer_view_missing")
            view = view_indices[view_id]
            if views[view].get("type", "render") == "line_chart":
                continue
            actor, legend = self.build_display(datasets[layer["input"]], layer)
            renderers[view].AddActor(actor)
            if legend:
                renderers[view].AddViewProp(legend)
            actors[layer["id"]] = actor
        for i, renderer in enumerate(renderers):
            renderer.ResetCamera()
            if not views[i].get("camera"):
                camera = renderer.GetActiveCamera()
                focal = camera.GetFocalPoint()
                distance = camera.GetDistance()
                camera.SetPosition([focal[j] + distance for j in range(3)])
                camera.SetViewUp(0, 0, 1)
                renderer.ResetCamera()
            if views[i].get("camera"):
                set_camera(renderer.GetActiveCamera(), views[i]["camera"])
            if views[i].get("shadows"):
                if views[i].get('renderer', spec.get('renderer', 'local')) != "remote":
                    raise ValueError("shadows_require_remote_renderer")
                from ai4e_viz.modules.visEngine import enable_shadows

                enable_shadows(renderer)
        # 相机联动覆盖当前全部窗口；缺共同坐标空间 ID 不再拒绝，单位不一致只提示。
        camera_link_notice = ""
        for group in spec.get("link_groups", []):
            ids = group.get("views", [])
            if not ids or any(i not in view_indices for i in ids):
                raise ValueError("invalid_camera_link")
            notice = camera_link_unit_notice(spec.get("sources") or [])
            if notice:
                camera_link_notice = notice
            for i in ids[1:]:
                renderers[view_indices[i]].SetActiveCamera(
                    renderers[view_indices[ids[0]]].GetActiveCamera()
                )
        self.preflight_lic_frames(spec, renderers, datasets)
        # Trame 对 renderer 注册释放回调；持续复用至工作区关闭，避免同步过程中析构。
        for camera, observer in self.camera_observers:
            camera.RemoveObserver(observer)
        self.camera_observers = []
        for old in self.renderers + self.decorations:
            self.window.RemoveRenderer(old)
        persistent = []
        for i, candidate in enumerate(renderers):
            if i == len(self.renderer_pool):
                self.renderer_pool.append(vtk.vtkRenderer())
                self.camera_pool.append(vtk.vtkCamera())
            renderer = self.renderer_pool[i]
            sync_shadow_camera_aspect(renderer, enabled=False)
            if renderer.GetPass() is not None:
                self.window.MakeCurrent()
                renderer.GetPass().ReleaseGraphicsResources(self.window)
            renderer.RemoveAllViewProps()
            renderer.SetViewport(candidate.GetViewport())
            renderer.SetBackground(candidate.GetBackground())
            # Trame 会把首视图的相机身份缓存到客户端，更新必须保留身份。
            self.camera_pool[i].DeepCopy(candidate.GetActiveCamera())
            renderer.SetActiveCamera(self.camera_pool[i])
            renderer.SetPass(candidate.GetPass())
            renderer.SetDraw(views[i].get("type", "render") != "line_chart")
            # 持久渲染器不拷贝候选灯；每次提交按 ParaView 默认套件补灯。
            apply_paraview_light_kit(renderer)
            props = candidate.GetViewProps()
            props.InitTraversal()
            for _ in range(props.GetNumberOfItems()):
                renderer.AddViewProp(props.GetNextProp())
            self.window.AddRenderer(renderer)
            persistent.append(renderer)
        renderers = persistent
        for group in spec.get("link_groups", []):
            camera = renderers[view_indices[group["views"][0]]].GetActiveCamera()
            for identity in group["views"][1:]:
                renderers[view_indices[identity]].SetActiveCamera(camera)
        for renderer in renderers:
            sync_shadow_camera_aspect(renderer)
        self.renderers, self.actors, self.datasets = renderers, actors, datasets
        active_source = spec.get("time", {}).get("active_source")
        self.source_times = declared_by_source
        self.all_times = all_times
        self.times = list(declared_by_source.get(active_source, [])) if active_source else []
        self.spec, self.missing = deepcopy(spec), missing
        self.camera_link_notice = camera_link_notice
        self.filter_cache = staged_cache
        self.attach_streamline_seeds()
        self.add_annotations()
        return self.snapshot()

    @staticmethod
    def build_display(mesh, layer):
        """构建候选显示对象，数值处理由相应业务能力负责。"""
        from .rendering import build_display

        return build_display(mesh, layer)

    @staticmethod
    def visible_lic(spec, identity):
        """远程需求按每个业务视图的可见LIC层判定。"""
        return any(layer['view'] == identity and layer.get('visible', True)
                   and (layer.get('style') or {}).get('mode') == 'surface_lic'
                   for layer in spec.get('layers', []))

    def reconcile_lic_renderers(self, spec):
        """LIC与渲染模式同属一次候选事务；恢复来源随配置保存。

        已保存的旧remote LIC没有恢复键时不猜测其历史来源。旧local LIC
        首次装配仍须接管remote；文件本身不被回写。阴影继续要求remote。
        """
        old_views = {view['id']: view for view in self.spec.get('views', [])}
        for view in spec['views']:
            active = self.visible_lic(spec, view['id'])
            previous = old_views.get(view['id'])
            previous_active = self.visible_lic(self.spec, view['id']) if previous else False
            mode = view.get('renderer', spec.get('renderer', 'local'))
            if active:
                if 'lic_restore_renderer' not in view and (
                    mode != 'remote' or (previous is not None and not previous_active)
                ):
                    view['lic_restore_renderer'] = mode
                view['renderer'] = 'remote'
            elif 'lic_restore_renderer' in view:
                restore = view.pop('lic_restore_renderer')
                view['renderer'] = 'remote' if view.get('shadows') else restore

    def preflight_lic_frames(self, spec, renderers, datasets=None):
        """所有候选LIC窗口真实首帧通过后才允许提交场景。"""
        from .rendering import validate_remote_frame
        datasets = self.datasets if datasets is None else datasets
        for index, view in enumerate(spec['views']):
            if self.visible_lic(spec, view['id']):
                displays = [(datasets[layer['input']], layer) for layer in spec['layers']
                            if layer['view'] == view['id'] and layer['input'] in datasets]
                validate_remote_frame(renderers[index], displays, bool(view.get('shadows')))

    def add_annotations(self):
        """注记在真实渲染管线内构建，截图和视频共用。"""
        from .rendering import add_annotations

        # 恢复相机后旧近远裁剪面不再有效；联动相机覆盖所有可见视图的合并边界。
        groups = {}
        for renderer in self.renderers:
            bounds = renderer.ComputeVisiblePropBounds()
            if not renderer.GetDraw() or bounds[0] > bounds[1]:
                continue
            camera = renderer.GetActiveCamera()
            group = groups.setdefault(camera, {"renderer": renderer, "bounds": list(bounds)})
            for axis in range(3):
                group["bounds"][2 * axis] = min(group["bounds"][2 * axis], bounds[2 * axis])
                group["bounds"][2 * axis + 1] = max(
                    group["bounds"][2 * axis + 1], bounds[2 * axis + 1]
                )
        for group in groups.values():
            group["renderer"].ResetCameraClippingRange(group["bounds"])
        for camera, observer in self.camera_observers:
            camera.RemoveObserver(observer)
        self.camera_observers = []
        for renderer in self.decorations:
            self.window.RemoveRenderer(renderer)
        from .rendering import arrange_legends

        for renderer in self.renderers:
            arrange_legends(renderer)
        add_annotations(self)
        # 重排文字会清空注记层；恢复已有手柄，不能让窗口缩放使操作轴消失。
        for actor in self.plane_widget_actors:
            if actor._plane_handle.startswith(("axis_", "rotate_")):
                index = next(
                    (
                        i
                        for i, v in enumerate(self.spec["views"])
                        if v["id"] == getattr(self, "plane_view_id", None)
                    ),
                    None,
                )
                if index is not None:
                    self.annotation_pool[index].AddActor(actor)

        for actor in getattr(self, "preview_actors", []):
            for index, view in enumerate(self.spec["views"]):
                if view["id"] == getattr(self, "preview_view_id", None):
                    self.annotation_pool[index].AddActor(actor)

    def remove_objects(self, spec, affected):
        """验证删除声明后只撤下相关显示，保留窗口、相机及其他映射身份。"""
        spec = normalize_physical_spec(validate_file_spec(spec))
        self.reconcile_lic_renderers(spec)
        for layer in self.spec["layers"]:
            if layer["input"] not in affected:
                continue
            renderer = self.renderers[
                next(i for i, v in enumerate(self.spec["views"]) if v["id"] == layer["view"])
            ]
            actor = self.actors.pop(layer["id"], None)
            if actor is not None:
                renderer.RemoveActor(actor)
                if getattr(actor, "_legend", None):
                    renderer.RemoveViewProp(actor._legend)
            for actor in self.seed_actors.pop(layer["id"], []):
                renderer.RemoveActor(actor)
        for key in list(self.probe_actors):
            if key[0] in affected:
                parts = self.probe_actors.pop(key)
                for actors in parts.values():
                    for actor in actors if isinstance(actors, list) else [actors]:
                        for renderer in self.decorations:
                            renderer.RemoveViewProp(actor)
                self.probe_rows.pop(key[0], None)
        self.clear_plane_widget()
        self.show_selection(None)
        self.clear_preview()
        self.datasets = {k: v for k, v in self.datasets.items() if k not in affected}
        self.filter_cache = {k: v for k, v in self.filter_cache.items() if k not in affected}
        self.missing = [k for k in self.missing if k not in affected]
        if any(source["id"] in affected for source in self.spec["sources"]):
            self.mesh_cache.clear()
            self.geometries.clear()
        if not spec["sources"]:
            self.times = []
            self.source_times = {}
            self.all_times = []
            time_spec = spec.setdefault("time", {})
            time_spec.pop("value", None)
            time_spec.pop("active_source", None)
            time_spec.pop("per_source", None)
        elif any(source["id"] in affected for source in self.spec["sources"]):
            from ai4e_viz.modules.dataAssets import resolve_external
            from ai4e_viz.modules.visDatasets import source_times as read_source_times

            remaining_by_source: dict[str, list[float]] = {}
            remaining_all: list[float] = []
            for source in spec["sources"]:
                ts = self._merge_times(
                    read_source_times(resolve_external(source, self.bindings, verify_all_dependencies=False))
                )
                if ts:
                    remaining_by_source[source["id"]] = ts
                    remaining_all.extend(ts)
            self.source_times = remaining_by_source
            self.all_times = self._merge_times(remaining_all)
            time_spec = spec.setdefault("time", {})
            if not remaining_by_source:
                self.times = []
                time_spec.pop("value", None)
                time_spec.pop("active_source", None)
                time_spec.pop("per_source", None)
            else:
                per_source = {
                    sid: float(val)
                    for sid, val in (time_spec.get("per_source") or {}).items()
                    if sid in remaining_by_source and val is not None
                }
                for sid, ts in remaining_by_source.items():
                    if sid not in per_source:
                        per_source[sid] = ts[0]
                active = time_spec.get("active_source")
                if active not in remaining_by_source:
                    active = next(iter(remaining_by_source))
                time_spec["active_source"] = active
                time_spec["per_source"] = per_source
                time_spec["value"] = per_source[active]
                self.times = list(remaining_by_source[active])
                if not any(
                    math.isclose(float(time_spec["value"]), t, rel_tol=1e-6, abs_tol=1e-9)
                    for t in self.times
                ):
                    nearest = min(self.times, key=lambda t: abs(t - float(time_spec["value"])))
                    per_source[active] = nearest
                    time_spec["value"] = nearest
                    return self.apply(spec)
        self.spec = spec
        from .rendering import arrange_legends

        for renderer in self.renderers:
            arrange_legends(renderer)
        return self.snapshot()

    def show_selection(self, identity, view_id=None):
        """以独立轮廓强调当前资产，绝不覆盖物理量映射。"""
        previous = getattr(self, "selection_actor", None)
        if previous is not None:
            for renderer in self.renderers:
                renderer.RemoveActor(previous)
        self.selection_actor = None
        layer = next(
            (
                l
                for l in self.spec["layers"]
                if l["input"] == identity and l["view"] == view_id and l.get("visible", True)
            ),
            None,
        )
        if not layer or identity not in self.datasets:
            return
        outline = vtk.vtkOutlineFilter()
        outline.SetInputData(self.datasets[identity])
        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputConnection(outline.GetOutputPort())
        actor = vtk.vtkActor()
        actor.SetMapper(mapper)
        actor.GetProperty().SetColor(1, 0.81, 0.36)
        actor.GetProperty().SetLineWidth(2)
        actor.GetProperty().LightingOff()
        actor.SetUseBounds(False)
        actor.PickableOff()
        self.renderers[
            next(i for i, v in enumerate(self.spec["views"]) if v["id"] == view_id)
        ].AddActor(actor)
        self.selection_actor = actor

    def clear_preview(self):
        """释放临时附件并按当前声明恢复被替代的正式种子，不改保存参数。"""
        for actor in getattr(self, "preview_actors", []):
            for renderer in self.renderers + self.decorations:
                renderer.RemoveActor(actor)
        self.preview_actors = []
        self.preview_seed_owner = None
        for layer in self.spec.get("layers", []):
            for actor in self.seed_actors.get(layer["id"], []):
                actor.SetVisibility(self.seed_visibility(layer))

    def show_preview(self, mesh, view_id, *, point=False, samples=None, outline=None, owner_id=None):
        """候选种子与探针共用不可拾取的轻量附件。"""
        from .rendering import build_seed_actor

        actor = build_seed_actor(mesh)
        if point:
            actor.GetProperty().SetRepresentationToSurface()
        actor.GetProperty().LightingOff()
        self.clear_preview()
        self.preview_view_id = view_id
        if owner_id:
            # 只替换本对象本窗口的种子；保留流线结果与其他对象/窗口。
            self.preview_seed_owner = (owner_id, view_id)
            for layer in self.spec.get("layers", []):
                if (layer["input"], layer["view"]) == self.preview_seed_owner:
                    for seed in self.seed_actors.get(layer["id"], []):
                        seed.SetVisibility(False)
        # 编辑候选位于注记层，体网格内部的种子仍清晰可见。
        renderer = self.annotation_pool[
            next(i for i, v in enumerate(self.spec["views"]) if v["id"] == view_id)
        ]
        renderer.AddActor(actor)
        self.preview_actors = [actor]
        if samples is not None:
            points = vtk.vtkPolyData()
            points.SetPoints(samples.GetPoints())
            vertices = vtk.vtkCellArray()
            for index in range(points.GetNumberOfPoints()):
                vertices.InsertNextCell(1)
                vertices.InsertCellPoint(index)
            points.SetVerts(vertices)
            dots = build_seed_actor(points)
            dots.GetProperty().LightingOff()
            renderer.AddActor(dots)
            self.preview_actors.append(dots)
        if outline is not None:
            surface = vtk.vtkDataSetSurfaceFilter()
            surface.SetInputData(outline)
            surface.Update()
            actor = build_seed_actor(surface.GetOutput())
            actor.GetProperty().LightingOff()
            renderer.AddActor(actor)
            self.preview_actors.append(actor)

    def update_display(self, spec, layer_id):
        """只更换显示数据和属性，不执行上游过滤器，不重置相机。"""
        spec = normalize_physical_spec(validate_file_spec(spec))
        self.reconcile_lic_renderers(spec)
        layer = next(l for l in spec["layers"] if l["id"] == layer_id)
        if layer["input"] in self.missing:
            self.spec = spec
            return self.snapshot()
        old_layer = next((l for l in self.spec["layers"] if l["id"] == layer_id), {})
        actor = self.actors.get(layer_id)
        if (
            actor is not None
            and old_layer.get("field") == layer.get("field")
            and old_layer.get("color") == layer.get("color")
            and (old_layer.get("style") or {}).get("mode")
            == (layer.get("style") or {}).get("mode")
            and (old_layer.get("style") or {}).get("lic")
            == (layer.get("style") or {}).get("lic")
            and (old_layer.get("style") or {}).get("streamline")
            == (layer.get("style") or {}).get("streamline")
            and (layer.get('style') or {}).get('mode') != 'surface_lic'
        ):
            from .rendering import display_property

            prop = display_property(layer.get("style", {}))
            actor.SetProperty(prop)
            self.spec = spec
            self.set_layer_visibility(layer_id, layer.get("visible", True))
            return self.snapshot()
        candidate, legend = self.build_display(self.datasets[layer["input"]], layer)
        renderer = self.renderers[
            next(i for i, v in enumerate(spec["views"]) if v["id"] == layer["view"])
        ]
        actor = self.actors.get(layer_id)
        if self.visible_lic(spec, layer['view']):
            self.preflight_lic_frames(spec, self.renderers)
        if actor:
            if getattr(actor, "_legend", None):
                renderer.RemoveViewProp(actor._legend)
            if actor.GetMapper().GetClassName() != candidate.GetMapper().GetClassName():
                actor.SetMapper(candidate.GetMapper())
            else:
                # 保持客户端 mapper 身份，字段选择只替换其输入与映射设置。
                from .rendering import copy_display_mapper

                actor.GetMapper().ShallowCopy(candidate.GetMapper())
                actor.GetMapper().SetInputData(candidate.GetMapper().GetInput())
                copy_display_mapper(actor.GetMapper(), candidate.GetMapper(), layer)
            actor.SetProperty(candidate.GetProperty())
            actor.SetVisibility(candidate.GetVisibility())
            actor._legend = legend
        else:
            actor = candidate
            renderer.AddActor(actor)
            self.actors[layer_id] = actor
        if legend:
            renderer.AddViewProp(legend)
        from .rendering import arrange_legends

        arrange_legends(renderer)
        # 建图成功后才提交层声明；LIC 失败时调用方回退上一画面，不留半成品层。
        self.spec = spec
        self.set_layer_visibility(layer_id, layer.get("visible", True))
        return self.snapshot()

    def seed_visibility(self, layer):
        """正式种子服从眼睛与独立显隐，预览期间仅让位给本对象最新候选。"""
        return (layer.get("visible", True)
                and layer.get("helpers", {}).get("seeds_visible", True)
                and self.preview_seed_owner != (layer["input"], layer["view"]))

    def set_layer_visibility(self, layer_id, visible):
        """只改已有 actor 显隐，不重建映射、不过滤、不重读网格。"""
        layer = next(item for item in self.spec.get("layers", []) if item["id"] == layer_id)
        enabled = bool(visible)
        layer["visible"] = enabled
        actor = self.actors.get(layer_id)
        if actor is not None:
            actor.SetVisibility(enabled)
            legend = getattr(actor, "_legend", None)
            if legend is not None:
                legend.SetVisibility(enabled and layer.get("color", {}).get("legend", True))
        for seed in self.seed_actors.get(layer_id, []):
            seed.SetVisibility(self.seed_visibility(layer))
        return {"id": layer_id, "visible": enabled}

    def uses_surface_lic(self):
        """当前可见层是否含 Surface LIC，用于同一会话切换远程出图。"""
        return any(
            (layer.get("style") or {}).get("mode") == "surface_lic" and layer.get("visible", True)
            for layer in self.spec.get("layers", [])
        )

    def set_probe_visibility(self, identity, view_id, visible=None, label=None):
        """只更新所属视图的 Probe 附件，不重新采样或应用计算管线。"""
        probe = next(p for p in self.spec["probes"] if p["id"] == identity)
        if view_id not in [v["id"] for v in self.spec["views"]]:
            raise ValueError("view_missing")
        settings = probe.setdefault("views", {}).setdefault(str(view_id), {})
        if visible is not None:
            settings["visible"] = bool(visible)
        if label is not None:
            settings["label"] = bool(label)
        parts = self.probe_actors.get((identity, view_id), {})
        enabled = settings.get("visible", False)
        for actor in parts.get("marker", []):
            actor.SetVisibility(enabled)
        for actor in parts.get("labels", []):
            actor.SetVisibility(enabled and settings.get("label", True))
        return {"id": identity, "view": view_id, **settings}

    def root_source_id(self, spec, identity):
        """沿处理链回到原始来源，命名块仍从同一授权文件读取。"""
        nodes = {n["id"]: n for n in spec.get("pipeline", [])}
        current = identity
        while current in nodes:
            current = nodes[current]["input"]
        return current

    def resolve_seed_mesh(self, node, datasets, spec):
        """对象树表面或授权文件命名面；内核不自己读路径。"""
        params = node.get("parameters") or {}
        if node.get("type") != "streamline" or (params.get("seed_type") or "line") != "surface":
            return None
        seed = params.get("seed_surface") or {}
        kind = seed.get("kind")
        if kind == "object":
            mesh = datasets.get(seed.get("id"))
            if mesh is None:
                raise ValueError("invalid_seed_surface")
            return mesh
        if kind == "patch":
            from ai4e_viz.modules.visEngine import extract_named_region

            for candidate in (
                datasets.get(node["input"]),
                datasets.get(self.root_source_id(spec, node["input"])),
            ):
                if candidate is None:
                    continue
                try:
                    return extract_named_region(candidate, seed["name"])
                except ValueError:
                    continue
            raise ValueError("named_region_missing")
        if kind == "block":
            from ai4e_viz.readers.mesh import read_mesh
            from ai4e_viz.modules.visDatasets import resolve_physical_path

            source = next(
                s for s in spec["sources"] if s["id"] == self.root_source_id(spec, node["input"])
            )
            path, _ = resolve_physical_path(source, self.bindings, self.source_time(spec, source["id"]))
            return read_mesh(path, int(seed["index"]), source.get("reader"))
        raise ValueError("missing_seed_source")

    def attach_streamline_seeds(self):
        """已应用流线在同视图画种子，不参与适窗，不能点选。"""
        from ai4e_viz.modules.visEngine import seed_preview_mesh, build_seed_source

        from .rendering import build_seed_actor

        self.seed_actors = {}
        self.clear_plane_widget()
        for layer in self.spec.get("layers", []):
            node = next(
                (n for n in self.spec.get("pipeline", []) if n["id"] == layer["input"]), None
            )
            if not node or node["type"] != "streamline":
                continue
            view = next(i for i, v in enumerate(self.spec["views"]) if v["id"] == layer["view"])
            preview = seed_preview_mesh(
                node.get("parameters", {}),
                self.resolve_seed_mesh(node, self.datasets, self.spec),
            )
            actor = build_seed_actor(preview)
            visible = self.seed_visibility(layer)
            actor.SetVisibility(visible)
            self.renderers[view].AddActor(actor)
            self.seed_actors.setdefault(layer["id"], []).append(actor)
            samples = build_seed_source(node.get("parameters", {}),
                                        self.resolve_seed_mesh(node, self.datasets, self.spec))
            if node.get("parameters", {}).get("seed_type") == "surface":
                surface = vtk.vtkDataSetSurfaceFilter()
                surface.SetInputData(self.resolve_seed_mesh(node, self.datasets, self.spec))
                surface.Update()
                dots = build_seed_actor(surface.GetOutput())
            else:
                dots = build_seed_actor(samples, points=True)
            dots.GetProperty().LightingOff()
            dots.SetVisibility(visible)
            self.renderers[view].AddActor(dots)
            self.seed_actors[layer["id"]].append(dots)

    def seed_surface_items(self, exclude=None):
        """属性下拉：对象树表面加文件命名块/文字分区。"""
        from ai4e_viz.modules.visDatasets import list_named_surfaces

        items = []
        for node in self.spec.get("pipeline", []):
            if node["id"] == exclude or node["type"] not in (
                "surface",
                "slice",
                "contour",
                "isosurface",
            ):
                continue
            mesh = self.datasets.get(node["id"])
            if mesh is None or mesh.GetNumberOfPoints() <= 0:
                continue
            dimension = describe_physical(mesh).get("dimension", 0)
            if dimension > 2:
                continue
            items.append({"text": f"{node['name']}（对象）", "value": f"object:{node['id']}"})
        seen = {item["value"] for item in items}
        for source in self.spec.get("sources", []):
            from ai4e_viz.modules.visDatasets import resolve_physical_path

            try:
                path, _ = resolve_physical_path(source, self.bindings, self.source_time(self.spec, source["id"]))
            except Exception:  # noqa: BLE001, S112 - 缺绑定只少一项，不阻断其他表面。
                continue
            for item in list_named_surfaces(
                path,
                self.datasets.get(source["id"]),
                source.get("reader"),
            ):
                if item["value"] in seen:
                    continue
                items.append({"text": item["text"], "value": item["value"]})
                seen.add(item["value"])
        return items

    def show_plane_widget(self, origin, normal, bounds, view_id=None, handles=None):
        """选中切面或草稿种子/线段时挂手柄，不写配置、不计算。"""
        from ai4e_viz.modules.visEngine import plane_widget_geometry

        from .rendering import build_plane_handle_actor

        if not self.renderers:
            return
        view_id = self.spec["views"][0]["id"] if view_id is None else view_id
        renderer = self.renderers[
            next(i for i, v in enumerate(self.spec["views"]) if v["id"] == view_id)
        ]
        handles = handles if handles is not None else plane_widget_geometry(origin, normal, bounds)
        actors = [build_plane_handle_actor(mesh, name) for name, mesh in handles.items()]
        # 参数或构造失败时保留上次有效手柄，与正式切面结果一起继续可用。
        self.clear_plane_widget()
        self.plane_widget_handles = handles
        self.plane_view_id = view_id
        self.plane_hit_geometry = {}
        for name, mesh in handles.items():
            if not name.startswith(("axis_", "rotate_")):
                continue
            triangles = vtk.vtkTriangleFilter()
            triangles.SetInputData(mesh)
            triangles.Update()
            poly = triangles.GetOutput()
            values = []
            for index in range(poly.GetNumberOfCells()):
                cell = poly.GetCell(index)
                if cell.GetNumberOfPoints() == 3:
                    for j in range(3):
                        values.extend(poly.GetPoint(cell.GetPointId(j)))
            self.plane_hit_geometry[name] = values
        overlay = self.annotation_pool[
            next(i for i, v in enumerate(self.spec["views"]) if v["id"] == view_id)
        ]
        for actor in actors:
            # 手柄位于注记层，模型遮挡不会让用户看不到已命中的操作轴。
            (
                overlay if actor._plane_handle.startswith(("axis_", "rotate_")) else renderer
            ).AddActor(actor)
            self.plane_widget_actors.append(actor)

    def clear_plane_widget(self):
        """取消选中或重建场景时撤下平面附件，并同步清理所有渲染池与命中几何。"""
        seen: set[int] = set()
        for renderer in self.renderers + self.decorations + self.renderer_pool + self.annotation_pool:
            key = id(renderer)
            if key in seen:
                continue
            seen.add(key)
            for actor in self.plane_widget_actors:
                renderer.RemoveActor(actor)
        self.plane_widget_actors = []
        self.plane_widget_handles = {}
        self.plane_view_id = None
        self.plane_hit_geometry = {}

    def pick_plane_widget(self, ray):
        """命中手柄名称，未点到返回空。"""
        from ai4e_viz.modules.visEngine import pick_plane_handle

        if not self.plane_widget_handles:
            return None
        return pick_plane_handle(self.plane_widget_handles, ray)

    def snapshot(self) -> dict:
        """返回轻量配置与字段画像，绝不返回场数组。"""
        spec = deepcopy(self.spec)
        for i, renderer in enumerate(self.renderers):
            spec["views"][i]["camera"] = camera_spec(renderer.GetActiveCamera())
        return {
            "spec": spec,
            "datasets": {key: describe_physical(mesh) for key, mesh in self.datasets.items()},
            "times": self.times,
            "source_times": deepcopy(self.source_times),
            "missing": self.missing,
            "extraction": self.last_extraction,
            "probes": getattr(self, "probe_rows", {}),
            "seed_surfaces": self.seed_surface_items(),
            "attachments": {
                "seeds": {
                    key: any(actor.GetVisibility() for actor in actors)
                    for key, actors in self.seed_actors.items()
                },
                "plane_widget": {
                    "visible": bool(self.plane_widget_actors),
                    "handles": sorted(self.plane_widget_handles),
                },
            },
            "camera_link_notice": self.camera_link_notice,
        }

    def command(self, command: dict) -> dict:
        """UI 和脚本共用命令入口。"""
        from .commands import execute

        result = execute(self, command)
        if result is not None:
            return result
        operation = command["operation"]
        if operation == "apply":
            return self.apply(command["spec"])
        if operation == "snapshot":
            return self.snapshot()
        if operation == "pick":
            from ai4e_viz.modules.visEngine import pick_ray

            return pick_ray(
                self.datasets[command["input"]], command["ray"], command.get("association", "cell")
            )
        if operation == "append_sources":
            before = self.bindings
            spec = self.snapshot()["spec"]
            had_sources = bool(spec["sources"])
            # 空工作区的占位相机与旧时间步不代表新文件视角，首次打开后应重置到新网格及其首帧。
            if not had_sources:
                for view in spec['views']:
                    view.pop('camera', None)
                time_spec = spec.setdefault("time", {})
                time_spec.pop("value", None)
                time_spec.pop("active_source", None)
                time_spec.pop("per_source", None)
            self.bindings = before + command["bindings"]
            try:
                # 新导入瞬态来源初始化为各自首帧，保留既有来源当前时刻互不干扰，避免其他工况缺帧消失。
                from ai4e_viz.modules.dataAssets import resolve_external
                from ai4e_viz.modules.visDatasets import source_times as read_source_times

                time_spec = spec.setdefault("time", {})
                per_source = dict(time_spec.get("per_source") or {})
                new_temporal_ids: list[str] = []
                for source in command["sources"]:
                    ts = self._merge_times(
                        read_source_times(resolve_external(source, self.bindings, verify_all_dependencies=False))
                    )
                    if ts:
                        per_source[source["id"]] = ts[0]
                        new_temporal_ids.append(source["id"])
                if new_temporal_ids:
                    time_spec["per_source"] = per_source
                    # 新导入瞬态来源后默认把时间轴切换到最新导入的瞬态来源（单批多源取首个），既有来源保持各自停驻帧。
                    active = new_temporal_ids[0]
                    time_spec["active_source"] = active
                    time_spec["value"] = per_source[active]
                # 网格进第一个三维视图；视图都关掉了就新建一个，资产不会因此丢失。
                target = next((v["id"] for v in spec["views"] if v.get("type", "render") == "render"), None)
                if target is None:
                    if len(spec["views"]) >= 4:
                        raise ValueError("maximum_four_views")
                    target = max((v["id"] for v in spec["views"]), default=-1) + 1
                    spec["views"].append({"id": target, "name": f"RenderView{target + 1}", "type": "render"})
                    spec["layout"] = balanced_layout([v["id"] for v in spec["views"]]) if spec.get("layout") else {"view": target}
                    for probe in spec.get("probes", []):
                        probe.setdefault("views", {})[str(target)] = {"visible": False}
                for source in command["sources"]:
                    spec["sources"].append(source)
                    base = "base-" + source["id"]
                    spec["pipeline"].append(
                        {
                            "id": base,
                            "name": "基础显示",
                            "type": "surface",
                            "input": source["id"],
                            "parameters": {},
                        }
                    )
                    spec["layers"].append(
                        {
                            "id": "layer-" + source["id"],
                            "input": base,
                            "view": target,
                            "visible": True,
                        }
                    )
                return self.apply(spec)
            except Exception:
                self.bindings = before
                raise
        if operation == "temporal":
            from .modules.dataExtraction.temporal import sample_history

            if command["input"] not in [s["id"] for s in self.spec["sources"]]:
                self.last_extraction = {
                    key: command[key] for key in ("operation", "input", "positions")
                }
                saved = self.snapshot()["spec"]
                root_id = self.root_source_id(self.spec, command["input"])
                rows = []
                try:
                    for time in self.all_times:
                        self.command({"operation": "time", "source": root_id, "value": time})
                        if command["input"] in self.missing:
                            rows.extend(
                                {
                                    "position": p,
                                    "values": None,
                                    "fields": None,
                                    "valid": False,
                                    "status": "missing_frame",
                                    "time": time,
                                }
                                for p in command["positions"]
                            )
                        else:
                            rows.extend(
                                {**r, "time": time}
                                for r in self.command({**command, "operation": "probe"})["rows"]
                            )
                finally:
                    self.apply(saved)
                    self.last_extraction = {
                        key: command[key] for key in ("operation", "input", "positions")
                    }
                return {"rows": rows}
            source = next(s for s in self.spec["sources"] if s["id"] == command["input"])
            self.last_extraction = {
                key: command[key] for key in ("operation", "input", "positions")
            }
            return {"rows": sample_history(source, self.bindings, command["positions"])}
        if operation in ("probe", "entity"):
            mesh = self.datasets[command["input"]]
            if operation == "probe":
                from .modules.dataExtraction.spatial import sample_positions

                self.last_extraction = {
                    key: command[key] for key in ("operation", "input", "positions")
                }
                rows = sample_positions(mesh, command["positions"])
                if command.get("fields") is not None:
                    # 显式选择只返回所选量；未传fields的既有调用仍返回全部场。
                    selected = command["fields"]
                    rows = [{**row, "fields": {key: value for key, value in (row.get("fields") or {}).items()
                                                if key in selected},
                             "values": {key: value for key, value in (row.get("fields") or {}).items()
                                                if key in selected}} for row in rows]
                return {"rows": rows}
            return entity(mesh, command["association"], int(command["id"]))
        if operation == "time":
            spec = self.snapshot()["spec"]
            time_spec = spec.setdefault("time", {})
            value = float(command["value"])
            explicit_source = command.get("source")
            if explicit_source is not None:
                if explicit_source not in self.source_times:
                    raise ValueError("time_source_missing")
                per_source = dict(time_spec.get("per_source") or {})
                per_source[explicit_source] = value
                time_spec["active_source"] = explicit_source
                time_spec["per_source"] = per_source
                time_spec["value"] = value
            else:
                active = time_spec.get("active_source")
                per_source = dict(time_spec.get("per_source") or {})
                if active and active in self.source_times:
                    per_source[active] = value
                    # 未指定来源的兼容时间命令：与目标时刻重合的其他来源可同步更新，不重合的保留各自当前帧不消失。
                    for sid, ts in self.source_times.items():
                        if sid == active:
                            continue
                        if any(math.isclose(value, t, rel_tol=1e-6, abs_tol=1e-9) for t in ts):
                            per_source[sid] = value
                    time_spec["per_source"] = per_source
                time_spec["value"] = value
            return self.apply(spec)
        if operation == "camera":
            if not self.spec["views"]:
                raise ValueError("no_view")
            renderer = self.renderers[
                next(
                    i
                    for i, v in enumerate(self.spec["views"])
                    if v["id"] == command.get("view", self.spec["views"][0]["id"])
                )
            ]
            camera = renderer.GetActiveCamera()
            if command.get("camera"):
                set_camera(camera, command["camera"])
            elif command.get("direction"):
                direction = command["direction"]
                vectors = {
                    "+x": (1, 0, 0),
                    "-x": (-1, 0, 0),
                    "+y": (0, 1, 0),
                    "-y": (0, -1, 0),
                    "+z": (0, 0, 1),
                    "-z": (0, 0, -1),
                    "iso": (1, 1, 1),
                }
                delta = vectors[direction]
                focal = camera.GetFocalPoint()
                distance = max(camera.GetDistance(), 1)
                camera.SetPosition([focal[i] + delta[i] * distance for i in range(3)])
                camera.SetViewUp(0, 0, 1) if direction.endswith(("x", "y")) else camera.SetViewUp(
                    0, 1, 0
                )
                renderer.ResetCamera()
            else:
                renderer.ResetCamera()
            self.add_annotations()
            return self.snapshot()
        raise ValueError("unknown_phys_command")

    def close(self) -> None:
        """释放窗口所属本地资源。"""
        self.window.MakeCurrent()
        for renderer in self.renderer_pool:
            sync_shadow_camera_aspect(renderer, enabled=False)
            renderer.ReleaseGraphicsResources(self.window)
        self.window.Finalize()
