"""无界面工作台用例：事实、预览、播放和查询由会话统一拥有。"""

from collections import OrderedDict
from copy import deepcopy
import hashlib
import json
import math
import time


QUERY_OPERATIONS = {'snapshot', 'object_defaults', 'field_info', 'scene_pick', 'chart_data', 'probe', 'temporal', 'entity', 'pick', 'delete_preview', 'plot_over_line'}
PRESENTATION_OPERATIONS = {'camera', 'presentation_update', 'preview_update', 'preview_clear', 'plane_drag', 'visibility', 'playback'}


class WorkbenchSession:
    """串行执行一个科学场景，不创建 UI 或第二份 VTK 数据。"""

    def __init__(self, scene):
        """绑定已有场景及瞬态呈现，修订只在成功操作后增长。"""
        self.scene = scene
        self.scene_revision = 0
        self.presentation_revision = 0
        self.event_seq = 0
        self.presentation = {'visible': True, 'maximized_view': None, 'playing': False}
        self.requests = OrderedDict()
        self.retired_requests = {}
        self.next_frame = 0.0
        self.play_direction = 1
        self.render_connections = None
        self.view_renderer = None
        self.preview_owner = None

    def live_camera(self, identity, declaration):
        """更新同一VTK相机的临时姿态，不重建几何、不增加科学修订；结束仍走正式camera命令。"""
        from .modules.fieldVisualization.view import set_camera, camera_spec
        allowed = {'position': 3, 'focal_point': 3, 'view_up': 3, 'clipping_range': 2}
        keys = {*allowed, 'parallel_scale', 'parallel_projection', 'view_angle'}
        if not isinstance(declaration, dict) or set(declaration) - keys:
            raise ValueError('invalid_camera_pose')
        for name, count in allowed.items():
            values = declaration.get(name)
            if not isinstance(values, list) or len(values) != count or not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in values):
                raise ValueError('invalid_camera_pose')
        for name in ('parallel_scale', 'view_angle'):
            value = declaration.get(name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
                raise ValueError('invalid_camera_pose')
        if (not isinstance(declaration.get('parallel_projection'), bool)
                or declaration['clipping_range'][0] <= 0
                or declaration['clipping_range'][0] >= declaration['clipping_range'][1]):
            raise ValueError('invalid_camera_pose')
        index = next((i for i, view in enumerate(self.scene.spec['views']) if view['id'] == identity and view.get('type', 'render') == 'render'), None)
        if index is None:
            raise ValueError('render_view_missing')
        camera = self.scene.renderers[index].GetActiveCamera()
        set_camera(camera, declaration)
        return camera_spec(camera)

    def state(self):
        """返回权威快照及独立修订，临时消息缺口可据此恢复。"""
        return {'snapshot': self.scene.snapshot(), 'scene_revision': self.scene_revision,
                'presentation_revision': self.presentation_revision, 'event_seq': self.event_seq,
                'status': 'ready', 'presentation': deepcopy(self.presentation)}

    def execute(self, body):
        """兼容旧命令，显式 v2 才启用请求身份与预期场景修订。"""
        operation = body.get('operation')
        if operation == 'session_state':
            return self.state()
        if operation == 'event_state':
            return {'event_seq': self.event_seq, 'scene_revision': self.scene_revision, 'presentation_revision': self.presentation_revision}
        if operation == 'render_connection':
            if self.render_connections is None:
                raise ValueError('render_protocol_not_ready')
            return self.render_connections(body)
        if operation == 'session_command':
            request_id = body['request_id']
            command = body['command']
            fingerprint = hashlib.sha256(json.dumps(command, sort_keys=True, allow_nan=False).encode()).hexdigest()
            if request_id in self.retired_requests:
                if self.retired_requests[request_id] != fingerprint:
                    raise ValueError('request_id_conflict')
                raise ValueError('request_result_expired_conflict')
            if request_id in self.requests:
                stored = self.requests[request_id]
                if stored['fingerprint'] != fingerprint:
                    raise ValueError('request_id_conflict')
                return deepcopy(stored['response'])
            expected = body.get('expected_scene_revision')
            if expected is not None and expected != self.scene_revision:
                raise ValueError('scene_revision_conflict')
            result = self.execute(command)
            response = {**self.state(), 'protocol_version': 2, 'request_id': request_id, 'result': result}
            self.requests[request_id] = {'fingerprint': fingerprint, 'response': deepcopy(response)}
            # 限制会话内请求缓存；过期身份明确未知，不声称持久防重。
            while len(self.requests) > 128:
                expired_id, expired = self.requests.popitem(last=False)
                self.retired_requests[expired_id] = expired['fingerprint']
            return response
        if operation == 'request_status':
            item = self.requests.get(body['request_id'])
            return {**deepcopy(item['response']), 'status': 'completed'} if item else {'status': 'expired' if body['request_id'] in self.retired_requests else 'unknown'}
        if operation in QUERY_OPERATIONS:
            return self.query(body)
        result = self._mutate(body)
        if operation in PRESENTATION_OPERATIONS:
            self.presentation_revision += 1
        else:
            self.scene_revision += 1
        self.event_seq += 1
        return result

    def query(self, body):
        """所有消费者共享真实数据查询，不借助界面表单状态。"""
        op = body['operation']
        if op == 'snapshot':
            return self.scene.snapshot()
        if op == 'object_defaults':
            return self.defaults(body['input'], body['type'])
        if op == 'field_info':
            from ai4e_viz.modules.visDatasets import describe_physical
            profile = describe_physical(self.scene.datasets[body['input']])
            field = body.get('field')
            if field:
                from .modules.fieldVisualization.scalarCloud import prepare_scalar
                mesh = prepare_scalar(self.scene.datasets[body['input']], field)
                arrays = mesh.GetPointData() if field.get('association', 'point') == 'point' else mesh.GetCellData()
                array = arrays.GetArray('__vis_scalar')
                limits = list(array.GetRange()) if array else None
                default = None
                if limits and all(math.isfinite(value) for value in limits) and limits[0] <= limits[1]:
                    # 科学默认值只由后端产生；拆半求和避免同号大数相加溢出。
                    default = limits[0] if limits[0] == limits[1] else limits[0] / 2 + limits[1] / 2
                return {**profile, 'range': limits, 'default_value': default}
            return profile
        if op == 'scene_pick':
            return self.scene_pick(body)
        if op == 'chart_data':
            return self.chart_data(body)
        if op == 'temporal':
            result = self.scene.command(body)
            rows = result['rows']
            first = next((row for row in rows if row.get('valid') and row.get('values')), None)
            name = next(iter(first['values'])) if first else 'value'
            values = []
            for row in rows:
                value = (row.get('values') or {}).get(name) if row.get('valid') else None
                number = value[0] if isinstance(value,list) and value else value
                values.append([row.get('time'),number])
            return {**result,'chart':{'headers':['time',name],'body':values}}
        return self.scene.command(body)

    def defaults(self, identity, kind):
        """从真实输入生成原工作台默认值，前端无需复制科学规则。"""
        mesh = self.scene.datasets.get(identity)
        if mesh is None:
            raise ValueError('object_input_missing')
        from ai4e_viz.modules.visDatasets import describe_physical
        from ai4e_viz.modules.visEngine import seed_defaults
        profile = describe_physical(mesh)
        bounds = list(mesh.GetBounds())
        center = [(bounds[2*i] + bounds[2*i+1])/2 for i in range(3)]
        fields = profile['fields']
        scalar = next((f for f in fields if f['components'] == 1), fields[0] if fields else None)
        vector = next((f for f in fields if f['components'] == 3), None)
        params = {}
        if kind in ('slice', 'clip'):
            params = {'origin': center, 'normal': [1, 0, 0], 'crinkle': kind == 'slice', 'triangulate': False}
        elif kind == 'probe':
            params = {'fields': [f"{scalar['association']}:{scalar['name']}"] if scalar else []}
        elif kind == 'plot_over_line':
            params = {'point1': [bounds[0], center[1], center[2]], 'point2': [bounds[1], center[1], center[2]], 'resolution': 1000, 'fields': []}
        elif kind == 'streamline':
            params = {**seed_defaults(bounds), 'seed_type': 'line', 'direction': 'both'}
            if vector:
                params['field'] = {'name': vector['name'], 'association': vector['association']}
        elif kind == 'glyph':
            if vector:
                params['field'] = {'name': vector['name'], 'association': vector['association']}
            params.update(scale=1.0, stride=1, shape={'type': 'arrow'}, scale_mode='vector')
        elif kind in ('isosurface', 'contour') and scalar:
            params = {'field': {'name': scalar['name'], 'association': scalar['association']}, 'levels': {'mode': 'automatic', 'count': 10}}
            if kind == 'isosurface':
                params = {'field': params['field'], 'values': [sum(scalar['range']) / 2]}
        elif kind not in ('probe', 'surface', 'isosurface', 'contour'):
            raise ValueError('unknown_object_type')
        # 可显示的纯几何不一定包含科学字段；先拒绝缺字段工具，避免发布无法Apply的空参数草稿。
        reason = None
        if kind in ('glyph', 'streamline') and vector is None:
            reason = '当前数据没有三分量向量字段'
        elif kind in ('isosurface', 'contour') and scalar is None:
            reason = '当前数据没有可用于等值计算的字段'
        return {'input': identity, 'type': kind, 'parameters': params, 'position': center,
                'fields': fields, 'bounds': bounds, 'available': reason is None,
                **({'reason': reason} if reason else {})}

    def chart_data(self, body):
        """图表与 CSV 共用真实线采样，不接受客户端编造表格。"""
        from .modules.dataOverview.lineChart import axis_choices, default_y_arrays, line_chart_table
        identity = body.get('id') or body.get('source')
        node = next((n for n in self.scene.spec['pipeline'] if n['id'] == identity), None)
        if not node or node['type'] != 'plot_over_line':
            raise ValueError('chart_source_must_be_plot_over_line')
        mesh = self.scene.datasets.get(identity)
        rows = list(getattr(mesh, '_vis_line_rows', []) or [])
        chart = {**node.get('chart', {}), **body.get('chart', {})}
        x = chart.get('x_array', 'arc_length')
        y = chart.get('y_arrays') or default_y_arrays(rows)
        x_choices, y_choices = axis_choices(rows)
        if x not in {v['value'] for v in x_choices} or any(v not in {a['value'] for a in y_choices} for v in y):
            raise ValueError('invalid_chart_axis')
        headers, values = line_chart_table(rows, x, y)
        return {'source': identity, 'rows': rows, 'headers': headers, 'body': values,
                'x_array': x, 'y_arrays': y, 'x_choices': x_choices, 'y_choices': y_choices, 'x_items': x_choices, 'y_items': y_choices, 'export_options': {'format': 'csv', 'operation': 'plot_over_line', 'source': identity, 'x_array': x, 'y_arrays': y}}

    def scene_pick(self, body):
        """按视图坐标拾取可见对象或真实点，像素与归一化输入显式区分。"""
        import vtk
        if not self.scene.spec['views']:
            raise ValueError('no_view')
        view = body.get('view', self.scene.spec['views'][0]['id'])
        index = next(i for i, v in enumerate(self.scene.spec['views']) if v['id'] == view)
        renderer = self.view_renderer(view) if self.view_renderer else self.scene.renderers[index]
        x, y = float(body['x']), float(body['y'])
        if body.get('normalized', True):
            width, height = renderer.GetRenderWindow().GetSize()
            x, y = x * width, y * height
        picker = vtk.vtkCellPicker()
        picker.SetTolerance(0.005)
        picker.Pick(x, y, 0, renderer)
        actor = picker.GetActor()
        actor = getattr(actor, '_vis_source_actor', actor)
        layer = next((l for l in self.scene.spec['layers'] if self.scene.actors.get(l['id']) is actor), None)
        return {'hit': actor is not None, 'id': layer['input'] if layer else None,
                'position': list(picker.GetPickPosition()), 'cell_id': picker.GetCellId(), 'view': view}

    def _mutate(self, body):
        """用例协调原命令及从旧 UI 迁回的瞬态业务。"""
        op = body['operation']
        if op == 'visibility':
            if not isinstance(body.get('visible'), bool):
                raise ValueError('visibility_requires_boolean')
            self.presentation['visible'] = body['visible']
            if not body['visible']:
                self.presentation['playing'] = False
            return {'visible': body['visible']}
        if op == 'presentation_update':
            allowed = {'maximized_view', 'active_view', 'interaction_mode', 'visible'}
            if set(body.get('settings', {})) - allowed:
                raise ValueError('unknown_presentation_setting')
            self.presentation.update(body.get('settings', {}))
            return deepcopy(self.presentation)
        if op == 'preview_clear':
            self.scene.clear_preview()
            self.scene.clear_plane_widget()
            self.preview_owner = None
            return {'cleared': True}
        if op == 'preview_update':
            return self.preview(body)
        if op == 'plane_drag':
            # 几何内核仍可独立使用；公开工作台只能拖当前切面草稿的真实六手柄。
            # 来源或窗口不匹配的迟到消息不能重新生成已撤下的旧附件。
            owner = self.preview_owner
            handles = {'axis_x', 'axis_y', 'axis_z', 'rotate_x', 'rotate_y', 'rotate_z'}
            actual = {actor._plane_handle for actor in self.scene.plane_widget_actors
                      if actor.GetVisibility() and actor._plane_handle in handles}
            if (not owner or owner['kind'] not in ('slice', 'clip') or actual != handles
                    or body.get('input', owner['input']) != owner['input']
                    or body.get('view', owner['view']) != owner['view']
                    or self.scene.plane_view_id != owner['view']
                    or body['handle'] not in actual):
                raise ValueError('plane_drag_requires_active_slice_or_clip_preview')
            return self.scene.command({**body, 'input': owner['input'], 'view': owner['view']})
        if op == 'playback':
            action = body['action']
            if action not in ('play', 'pause', 'stop', 'step'):
                raise ValueError('invalid_playback_action')
            self.presentation['playing'] = action == 'play' and bool(self.scene.times)
            self.play_direction = -1 if body.get('direction', 1) < 0 else 1
            self.next_frame = time.monotonic()
            active_source = self.scene.spec.get('time', {}).get('active_source')
            if action == 'stop' and self.scene.times:
                self.execute({
                    'operation': 'time',
                    'value': self.scene.times[0],
                    **({'source': active_source} if active_source else {}),
                })
            if action == 'step' and self.scene.times:
                self._advance_frame()
            return {**self.scene.snapshot(), 'presentation': deepcopy(self.presentation)}
        if op == 'chart_update':
            self.chart_data(body)
            spec = self.scene.snapshot()['spec']
            node = next(n for n in spec['pipeline'] if n['id'] == body['id'])
            node['chart'] = deepcopy(body['chart'])
            if 'view' in body and not any(view['id'] == body['view'] for view in spec['views']):
                raise ValueError('chart_view_missing')
            # 此命令是源级轴设置：所有引用该采样源的图窗一起更新。
            # 单窗独立设置用既有view_update(settings.chart)，保持到下次显式源级更新。
            for view in spec['views']:
                if view.get('type') == 'line_chart' and (view.get('chart') or {}).get('source') == body['id']:
                    view['chart'] = {**view['chart'], **deepcopy(body['chart']), 'source': body['id']}
            # 轴选择不重跑采样过滤，保存事实仍经过同一规范化器。
            from ai4e_viz.modules.visTaskManage import normalize_physical_spec
            self.scene.spec = normalize_physical_spec(spec)
            return self.scene.snapshot()
        result = self.scene.command(body)
        if op == 'display' and (body.get('helpers') or {}).get('plane_visible') is False:
            # 「显示辅助平面」关闭后立即撤下当前视图的平面手柄并同步归属，避免残留无法隐藏。
            if (
                self.preview_owner
                and self.preview_owner.get('kind') in ('slice', 'clip', 'plane')
                and self.preview_owner.get('view') == body.get('view')
            ) or self.scene.plane_view_id == body.get('view'):
                self.scene.clear_plane_widget()
                self.preview_owner = None
                result = self.scene.snapshot()
        if not self.scene.plane_widget_actors and not getattr(self.scene, 'preview_actors', []):
            # link_views / apply / view_close 等重建清掉预览附件后必须清空归属，防止陈旧交互复活辅助平面。
            self.preview_owner = None
        if op in ('object_create', 'object_update'):
            node = next((n for n in self.scene.spec['pipeline'] if n['id'] == body.get('id')), None)
            if node and node['type'] == 'plot_over_line':
                charts = [v for v in self.scene.spec['views'] if v.get('type') == 'line_chart']
                if charts:
                    chart = charts[0]
                    self.scene.command({'operation': 'view_update', 'view': chart['id'], 'settings': {'chart': {'source': node['id'], **node.get('chart', {})}}})
                elif len(self.scene.spec['views']) < 4:
                    self.scene.command({'operation': 'view_create', 'view': self.scene.spec['views'][0]['id'] if self.scene.spec['views'] else None, 'view_type': 'line_chart', 'source': node['id']})
                result = self.scene.snapshot()
        return result

    def preview(self, body):
        """只更新临时平面、种子、线段或 Probe 几何，不运行正式过滤。"""
        import vtk
        kind = body['kind']
        params = body.get('parameters', {})
        if not self.scene.spec['views']:
            raise ValueError('no_view')
        view = body.get('view', self.scene.spec['views'][0]['id'])
        mesh = self.scene.datasets.get(body.get('input'))
        if mesh is None:
            raise ValueError('preview_input_missing')
        if not any(item['id'] == view and item.get('type', 'render') == 'render'
                   for item in self.scene.spec['views']):
            raise ValueError('preview_render_view_missing')
        if kind in ('slice', 'clip', 'plane'):
            self.scene.show_plane_widget(params['origin'], params['normal'], list(mesh.GetBounds()), view)
            self.scene.clear_preview()
            hovered = params.get('handle_hover')
            for actor in self.scene.plane_widget_actors:
                if actor._plane_handle == hovered:
                    actor.GetProperty().SetColor(1,1,.15)
        elif kind == 'streamline':
            from ai4e_viz.modules.visEngine import seed_preview_mesh, build_seed_source
            node = {'type': 'streamline', 'input': body['input'], 'parameters': params}
            seed_mesh = self.scene.resolve_seed_mesh(node, self.scene.datasets, self.scene.spec)
            owner = next((item['id'] for item in self.scene.spec['pipeline']
                          if item['id'] == body.get('id') and item['type'] == 'streamline'
                          and item['input'] == body['input']), None)
            self.scene.show_preview(seed_preview_mesh(params, seed_mesh), view,
                                    samples=None if params.get('seed_type') == 'surface' else build_seed_source(params, seed_mesh),
                                    outline=seed_mesh if params.get('seed_type') == 'surface' else None,
                                    owner_id=owner)
            self.scene.clear_plane_widget()
        elif kind == 'plot_over_line':
            line = vtk.vtkLineSource()
            line.SetPoint1(params['point1'])
            line.SetPoint2(params['point2'])
            line.SetResolution(1)
            line.Update()
            self.scene.show_preview(line.GetOutput(), view, samples=line.GetOutput())
            self.scene.clear_plane_widget()
        elif kind == 'probe':
            sphere = vtk.vtkSphereSource()
            sphere.SetCenter(params['position'])
            sphere.SetRadius(max(mesh.GetLength() * .01, .001))
            sphere.Update()
            self.scene.show_preview(sphere.GetOutput(), view, point=True)
            self.scene.clear_plane_widget()
        else:
            raise ValueError('unknown_preview_kind')
        self.preview_owner = {'kind': kind, 'input': body['input'], 'view': view}
        return {'preview': kind, 'view': view, 'plane_widget': {'visible': bool(self.scene.plane_widget_actors), 'hit_geometry': getattr(self.scene, 'plane_hit_geometry', {}), 'origin': params.get('origin'), 'normal': params.get('normal')}}

    def _advance_frame(self):
        """按真实时间数组有界逐帧，不插值缺失数据。"""
        values = self.scene.times
        if not values:
            return
        value = self.scene.spec.get('time', {}).get('value', values[0])
        index = min(range(len(values)), key=lambda i: abs(values[i] - value))
        target = index + self.play_direction
        if not 0 <= target < len(values):
            self.presentation['playing'] = False
            return
        active_source = self.scene.spec.get('time', {}).get('active_source')
        self.execute({
            'operation': 'time',
            'value': values[target],
            **({'source': active_source} if active_source else {}),
        })

    def tick(self):
        """由 worker 主事件循环驱动播放，所有 VTK 仍在同一线程。"""
        if self.presentation['playing'] and time.monotonic() >= self.next_frame:
            self._advance_frame()
            self.next_frame = time.monotonic() + .1
            self.presentation_revision += 1
            self.event_seq += 1
            return True
        return False
