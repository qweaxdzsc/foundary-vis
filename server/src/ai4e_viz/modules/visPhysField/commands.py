"""物理对象与视图命令；所有提交都经过同一场景事务。"""

from copy import deepcopy
from uuid import uuid4

from ai4e_viz.modules.visTaskManage import balanced_layout, normalize_physical_spec


def seed_surface_id(node):
    """流线引用的对象树种子面，文件命名块不进入删除依赖。"""
    seed = (node.get("parameters") or {}).get("seed_surface") or {}
    if seed.get("kind") == "object":
        return seed.get("id")
    return None


def descendants(spec, identity):
    """返回待删除对象及所有依赖对象，包含依赖它的 Probe 和流线种子面。"""
    found = {identity}
    changed = True
    while changed:
        changed = False
        for node in spec.get("pipeline", []) + spec.get("probes", []):
            depends = node.get("input") in found or seed_surface_id(node) in found
            if depends and node["id"] not in found:
                found.add(node["id"])
                changed = True
    return found


def split_leaf(tree, view, replacement):
    """替换指定叶子并保留其他视图的稳定身份。"""
    if tree.get("view") == view:
        return replacement
    if "children" in tree:
        return {**tree, "children": [split_leaf(c, view, replacement) for c in tree["children"]]}
    return tree


def remove_leaf(tree, view):
    """关闭视图时折叠其父分割，不删除任何计算对象。"""
    if tree.get("view") == view:
        return None
    if "children" not in tree:
        return tree
    children = [c for child in tree["children"] if (c := remove_leaf(child, view)) is not None]
    return children[0] if len(children) == 1 else {**tree, "children": children}


def execute(scene, command):
    """处理对象、布局及显示命令，未知命令返回 None 交由查询入口处理。"""
    op = command["operation"]
    if op == "plane_drag":
        from ai4e_viz.modules.visEngine import move_plane

        origin, normal = move_plane(
            command["origin"],
            command["normal"],
            command["handle"],
            command["start"],
            command["end"],
        )
        mesh = scene.datasets.get(command.get("input"))
        bounds = command.get("bounds") or (
            list(mesh.GetBounds()) if mesh is not None else [-1, 1, -1, 1, -1, 1]
        )
        scene.show_plane_widget(origin, normal, bounds, command.get("view"))
        return {"origin": origin, "normal": normal}
    if op == "plot_over_line":
        from ai4e_viz.modules.visEngine import sample_line

        mesh = scene.datasets.get(command["input"])
        if mesh is None:
            raise ValueError("plot_over_line_input_missing")
        rows = sample_line(
            mesh,
            command["point1"],
            command["point2"],
            int(command.get("resolution", 1000)),
            command.get("fields"),
        )
        scene.last_extraction = {"kind": "plot_over_line", "rows": rows}
        return {"rows": rows}
    if op == "probe_visibility":
        return scene.set_probe_visibility(
            command["id"], command["view"], command.get("visible"), command.get("label")
        )
    if op not in {
        "object_create",
        "object_update",
        "object_rename",
        "object_copy",
        "object_delete",
        "delete_preview",
        "display",
        "view_create",
        "view_close",
        "view_layout",
        "view_update",
        "link_views",
        "probe_create",
        "probe_update",
        "source_remove",
    }:
        return None
    if op == "display" and not any(
        key in command for key in ("field", "color", "style", "helpers")
    ):
        view = command["view"]
        identity = command["id"]
        layer = next(
            (
                item
                for item in scene.spec.get("layers", [])
                if item["input"] == identity and item["view"] == view
            ),
            None,
        )
        if layer is not None and layer["id"] in scene.actors:
            if (layer.get('style') or {}).get('mode') == 'surface_lic':
                # LIC显隐也会改变远程需求，必须与恢复元数据同属候选事务。
                spec = deepcopy(scene.spec)
                next(item for item in spec['layers'] if item['id'] == layer['id'])['visible'] = command.get('visible', True)
                return scene.update_display(spec, layer['id'])
            return scene.set_layer_visibility(layer["id"], command.get("visible", True))
    # 显示更新不需要重算画像或来源摘要；公开响应仍由场景返回完整快照。
    spec = deepcopy(scene.spec) if op == "display" else scene.snapshot()["spec"]
    objects = spec["pipeline"] + spec.get("probes", [])
    identity = command.get("id")
    node = next((n for n in objects if n["id"] == identity), None)
    if op == "delete_preview":
        affected = descendants(spec, identity)
        return {"affected": [n for n in objects if n["id"] in affected]}
    if op in ("object_create", "probe_create"):
        identity = command.get("id") or uuid4().hex
        node = {"id": identity, "name": command.get("name", identity), "input": command["input"]}
        if op == "probe_create":
            node.update(
                position=command["position"],
                fields=command.get("fields", []),
                views=deepcopy(
                    command.get(
                        "views",
                        {str(target): {"visible": True}}
                        if (
                            target := next(
                                (
                                    v["id"]
                                    for v in spec["views"]
                                    if v["id"] == command.get("view") and v.get("type", "render") == "render"
                                ),
                                next((v["id"] for v in spec["views"] if v.get("type", "render") == "render"), None),
                            )
                        )
                        is not None
                        else {},
                    )
                ),
            )
            spec["probes"].append(node)
        else:
            node.update(type=command["type"], parameters=deepcopy(command.get("parameters", {})))
            if command.get("chart"):
                node["chart"] = deepcopy(command["chart"])
            spec["pipeline"].append(node)
            display = deepcopy(command.get("display", {}))
            if node["type"] == "isosurface":
                # 等值面首次显示沿用计算场着色；显式纯色/显示草稿仍优先。
                display.setdefault("field", deepcopy(node["parameters"].get("field")))
            # 没有任何视图时只建对象，不建显示；之后在某个视图里点小眼睛再显示。
            layer_view = command.get("view")
            if layer_view is None and spec["views"]:
                layer_view = spec["views"][0]["id"]
            spec["layers"].append(
                {
                    "id": uuid4().hex,
                    "input": identity,
                    "view": layer_view,
                    "visible": True,
                    **display,
                }
            )
            # 新分析成功后显示结果，避免内部几何被输入实体遮住；只影响当前窗口。
            # 隐藏写入候选spec，与过滤结果一起提交，失败不能先撤下原图。
            if layer_view is None:
                spec["layers"].pop()
            elif node["type"] in {"slice", "clip", "isosurface", "glyph", "streamline"}:
                view = layer_view
                for layer in spec["layers"]:
                    if layer["input"] == node["input"] and layer["view"] == view:
                        layer["visible"] = False
    elif op in ("object_update", "probe_update", "object_rename", "object_copy"):
        if node is None:
            raise ValueError("object_missing")
        if op == "object_rename":
            if not str(command["name"]).strip():
                raise ValueError("object_name_required")
            node["name"] = str(command["name"]).strip()
        elif op == "object_update":
            node["parameters"] = deepcopy(command["parameters"])
            if "chart" in command:
                node["chart"] = deepcopy(command["chart"])
            if "display" in command:
                for layer in spec["layers"]:
                    if layer["input"] == identity and layer["view"] == command["view"]:
                        layer.update(deepcopy(command["display"]))
        elif op == "probe_update":
            for key in ("position", "fields", "views"):
                if key in command:
                    node[key] = deepcopy(command[key])
        else:
            copy = deepcopy(node)
            copy["id"] = uuid4().hex
            copy["name"] += " 副本"
            (spec["pipeline"] if "type" in node else spec["probes"]).append(copy)
            for layer in list(spec["layers"]):
                if layer["input"] == identity:
                    spec["layers"].append(
                        {**deepcopy(layer), "id": uuid4().hex, "input": copy["id"]}
                    )
    elif op in ("object_delete", "source_remove"):
        affected = descendants(spec, identity)
        if len(affected) > 1 and not command.get("cascade"):
            raise ValueError("dependent_objects_require_confirmation")
        spec["pipeline"] = [n for n in spec["pipeline"] if n["id"] not in affected]
        spec["probes"] = [n for n in spec["probes"] if n["id"] not in affected]
        spec["layers"] = [n for n in spec["layers"] if n["input"] not in affected]
        for view in spec['views']:
            chart = view.get('chart')
            if chart and chart.get('source') in affected:
                # 保留图窗、坐标轴与布局；空绑定沿用新建空图窗的正式表示。
                chart['source'] = ''
        if op == "source_remove":
            spec["sources"] = [s for s in spec["sources"] if s["id"] != identity]
        return scene.remove_objects(spec, affected)
    elif op == "display":
        view = command["view"]
        view_record = next((item for item in spec["views"] if item["id"] == view), {})
        node = next((item for item in spec["pipeline"] if item["id"] == identity), None)
        if view_record.get("type") == "line_chart" and (node or {}).get("type") != "plot_over_line":
            raise ValueError("line_chart_only_plot_over_line")
        layer = next(
            (l for l in spec["layers"] if l["input"] == identity and l["view"] == view), None
        )
        if layer is None:
            layer = {"id": uuid4().hex, "input": identity, "view": view, "visible": True}
            # 同一对象在其他窗口已有显示设置时照搬过来，新窗口只区分显隐，不退回默认颜色。
            source = next((l for l in spec["layers"] if l["input"] == identity), None)
            if source is not None:
                for key in ("field", "color", "style", "helpers"):
                    if key in source:
                        layer[key] = deepcopy(source[key])
            spec["layers"].append(layer)
        for key in ("field", "color", "style", "visible", "helpers"):
            if key in command:
                layer[key] = deepcopy(command[key])
        return scene.update_display(spec, layer["id"])
    elif op == "view_create":
        if len(spec["views"]) >= 4:
            raise ValueError("maximum_four_views")
        current = command.get("view")
        new_id = max((v["id"] for v in spec["views"]), default=-1) + 1
        view_type = command.get("view_type") or "render"
        if view_type not in ("render", "line_chart"):
            raise ValueError("invalid_view_type")
        # 空白视图不复制任何显示，用户在左侧逐个点小眼睛放进来；所有视图都关掉后也能新建。
        blank = bool(command.get("blank")) or not spec["views"]
        current_view = next((v for v in spec["views"] if v["id"] == current), None)
        if current_view is None and spec["views"]:
            current_view = spec["views"][0]
            current = current_view["id"]
        if view_type == "line_chart":
            view = {
                "id": new_id,
                "name": f"LineChartView{new_id + 1}",
                "type": "line_chart",
                "background": deepcopy((current_view or {}).get("background", [1, 1, 1])),
                "chart": {
                    "source": command.get("source") or "",
                    "x_array": command.get("x_array") or "arc_length",
                    "y_arrays": list(command.get("y_arrays") or []),
                },
            }
        else:
            render_src = next(
                (item for item in spec["views"] if item.get("type", "render") == "render"),
                current_view,
            )
            view = deepcopy(render_src) if render_src else {}
            view.update(id=new_id, name=f"RenderView{new_id + 1}", type="render")
            view.pop("chart", None)
            if blank:
                view.pop("camera", None)
            elif render_src:
                source_view = render_src["id"]
                for layer in list(spec["layers"]):
                    if layer["view"] == source_view:
                        spec["layers"].append({**deepcopy(layer), "id": uuid4().hex, "view": new_id})
        spec["views"].append(view)
        for probe in spec["probes"]:
            probe.setdefault("views", {})[str(new_id)] = (
                {"visible": False}
                if blank
                else deepcopy(probe.get("views", {}).get(str(current), {"visible": True}))
            )
        direction = command.get('direction')
        if current_view is None:
            spec["layout"] = {"view": new_id}
        elif direction is not None:
            if direction not in ('horizontal', 'vertical'):
                raise ValueError('invalid_layout_split')
            spec['layout'] = split_leaf(spec['layout'], current, {'direction': direction, 'ratio': .5, 'children': [{'view': current}, {'view': new_id}]})
        else:
            spec["layout"] = balanced_layout([v["id"] for v in spec["views"]])
        if spec.get("link_groups"):
            spec["link_groups"] = [{"views": [v["id"] for v in spec["views"]]}]
    elif op == "view_close":
        view = command["view"]
        if view not in [v["id"] for v in spec["views"]]:
            raise ValueError("view_missing")
        spec["views"] = [v for v in spec["views"] if v["id"] != view]
        spec["layers"] = [l for l in spec["layers"] if l["view"] != view]
        spec["layout"] = remove_leaf(spec['layout'], view)
        if spec.get("link_groups"):
            remaining = [v["id"] for v in spec["views"]]
            spec["link_groups"] = [{"views": remaining}] if len(remaining) > 1 else []
        for probe in spec["probes"]:
            probe.get("views", {}).pop(str(view), None)
    elif op == "view_layout":
        spec["layout"] = deepcopy(command["layout"])
    elif op == "view_update":
        view = next(v for v in spec["views"] if v["id"] == command["view"])
        view.update(
            {
                k: v
                for k, v in command["settings"].items()
                if k in ("name", "axes", "shadows", "background", "type", "chart", "renderer")
            }
        )
        if command['settings'].get('renderer') == 'local' and (view.get('shadows') or scene.visible_lic(spec, view['id'])):
            raise ValueError('view_requires_remote_renderer')
        if set(command['settings']) == {'renderer'}:
            mode = view['renderer']
            if mode not in ('local', 'remote'):
                raise ValueError('invalid_renderer')
            if mode == 'local' and (view.get('shadows') or any(l.get('style', {}).get('mode') == 'surface_lic' and l.get('visible', True) for l in spec['layers'] if l['view'] == view['id'])):
                raise ValueError('view_requires_remote_renderer')
            scene.spec = normalize_physical_spec(spec)
            return scene.snapshot()
        if set(command["settings"]) == {"background"}:
            spec = normalize_physical_spec(spec)
            index = next(i for i, v in enumerate(spec["views"]) if v["id"] == command["view"])
            scene.renderers[index].SetBackground(view["background"])
            scene.spec = spec
            return scene.snapshot()
    elif op == "link_views":
        spec["link_groups"] = [{"views": command["views"]}] if command.get("views") else []
    return scene.apply(spec)
