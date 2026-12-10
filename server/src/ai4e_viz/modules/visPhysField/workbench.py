"""无界面工作台用例：事实、预览、播放和查询由会话统一拥有。"""

from collections import OrderedDict
from copy import deepcopy
import hashlib
import json
import math
import re
import time


QUERY_OPERATIONS = {'snapshot', 'object_defaults', 'field_info', 'scene_pick', 'chart_data', 'probe', 'temporal', 'entity', 'pick', 'delete_preview', 'plot_over_line'}
PRESENTATION_OPERATIONS = {'camera', 'presentation_update', 'preview_update', 'preview_clear', 'plane_drag', 'visibility', 'playback'}
_ALIAS_REF_PATTERN = re.compile(r'^\$([A-Za-z_][A-Za-z0-9_-]{0,63})\.(source_id|id|view_id|asset_key|source_ids|asset_keys)(?:\[(\d+)\])?$')


class _BatchResolveError(Exception):
    """批处理预解析阶段的授权/资源错误载体，供 execute_batch 按原语义回滚或部分提交。"""

    def __init__(self, code: str, message: str, status: int = 422):
        """记录错误码、说明与对应 HTTP 状态码。"""
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def _resolve_alias_refs(value, aliases: dict):
    """安全解析批处理步骤中的白名单别名引用（仅支持 $alias.source_id/id/view_id/asset_key 及下标）。"""
    if isinstance(value, str):
        prefix = ''
        candidate = value
        if value.startswith('view:$') or value.startswith('data:$'):
            prefix, candidate = value[:5], value[5:]
        match = _ALIAS_REF_PATTERN.match(candidate)
        if not match:
            return value
        alias, field, idx_text = match.group(1), match.group(2), match.group(3)
        entry = aliases.get(alias)
        if entry is None:
            raise ValueError(f'batch_unresolved_reference:{value}')
        target = entry.get(field)
        if idx_text is not None:
            idx = int(idx_text)
            if not isinstance(target, list) or idx >= len(target):
                raise ValueError(f'batch_unresolved_reference:{value}')
            resolved = target[idx]
        else:
            if target is None:
                raise ValueError(f'batch_unresolved_reference:{value}')
            resolved = target
        return f'{prefix}{resolved}' if prefix else resolved
    if isinstance(value, list):
        return [_resolve_alias_refs(item, aliases) for item in value]
    if isinstance(value, dict):
        return {k: _resolve_alias_refs(v, aliases) for k, v in value.items()}
    return value


class WorkbenchSession:
    """串行执行一个科学场景，不创建 UI 或第二份 VTK 数据。"""

    def __init__(self, scene):
        """绑定已有场景及瞬态呈现，修订只在成功操作后增长。"""
        self.scene = scene
        self.scene_revision = 0
        self.presentation_revision = 0
        self.ui_revision = 0
        self.event_seq = 0
        self.presentation = {'visible': True, 'maximized_view': None, 'playing': False}
        self.workspace_ui = {}
        self.requests = OrderedDict()
        self.retired_requests = {}
        self.next_frame = 0.0
        self.play_direction = 1
        self.render_connections = None
        self.view_renderer = None
        self.render_capture = None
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
                'presentation_revision': self.presentation_revision, 'ui_revision': self.ui_revision,
                'event_seq': self.event_seq, 'status': 'ready',
                'presentation': deepcopy(self.presentation), 'workspace_ui': deepcopy(self.workspace_ui)}

    def summary(self):
        """返回不含网格画像和密钥的轻量会话摘要，供按上下文列举活跃会话使用。"""
        spec = self.scene.spec
        return {
            'scene_revision': self.scene_revision,
            'presentation_revision': self.presentation_revision,
            'ui_revision': self.ui_revision,
            'source_count': len(spec.get('sources') or []),
            'view_count': len(spec.get('views') or []),
        }

    def render_png(self, *, view_id=None, width=1280, height=720, transparent=False, camera=None, direction=None) -> dict:
        """基于当前内存 VTK 场景无头抓帧返回 PNG，不修改场景状态、不递增修订号。"""
        if self.render_capture is not None:
            png = self.render_capture(
                view_id=view_id, width=width, height=height,
                transparent=transparent, camera=camera, direction=direction,
            )
        else:
            import vtk
            from vtk.util.numpy_support import vtk_to_numpy
            from .modules.fieldVisualization.view import camera_spec, set_camera

            width, height = int(width), int(height)
            if not 64 <= width <= 8192 or not 64 <= height <= 8192:
                raise ValueError('export_size_out_of_range')
            if not isinstance(transparent, bool):
                raise ValueError('invalid_transparent_background')
            window = self.scene.window
            renderers = list(self.scene.renderers)
            decorations = list(self.scene.decorations)
            target_index = None
            if view_id is not None:
                matches = [i for i, v in enumerate(self.scene.spec['views']) if v['id'] == view_id and v.get('type', 'render') == 'render']
                if not matches:
                    raise ValueError('render_view_missing')
                target_index = matches[0]
            primary = renderers[target_index] if target_index is not None else (renderers[0] if renderers else None)
            orig_size = tuple(window.GetSize())
            orig_alpha = window.GetAlphaBitPlanes()
            orig_states = [(r, r.GetDraw(), tuple(r.GetViewport()), r.GetBackgroundAlpha()) for r in renderers]
            orig_dec = [(r, r.GetBackgroundAlpha()) for r in decorations]
            active_cam = primary.GetActiveCamera() if primary is not None else None
            orig_cam = camera_spec(active_cam) if (active_cam is not None and (camera or direction)) else None
            try:
                if active_cam is not None and (camera or direction):
                    if direction:
                        vectors = {'+x': (1, 0, 0), '-x': (-1, 0, 0), '+y': (0, 1, 0), '-y': (0, -1, 0), '+z': (0, 0, 1), '-z': (0, 0, -1), 'iso': (1, 1, 1)}
                        delta = vectors.get(direction)
                        if delta is None:
                            raise ValueError('invalid_camera_direction')
                        focal = active_cam.GetFocalPoint()
                        distance = max(active_cam.GetDistance(), 1.0)
                        active_cam.SetPosition([focal[i] + delta[i] * distance for i in range(3)])
                        active_cam.SetViewUp(0, 0, 1) if direction.endswith(('x', 'y')) else active_cam.SetViewUp(0, 1, 0)
                        primary.ResetCamera()
                    if camera:
                        set_camera(active_cam, camera)
                window.SetSize(width, height)
                window.SetAlphaBitPlanes(1 if transparent else 0)
                for i, r in enumerate(renderers):
                    if target_index is not None:
                        r.SetDraw(i == target_index)
                        if i == target_index:
                            r.SetViewport(0, 0, 1, 1)
                    r.SetBackgroundAlpha(0.0 if transparent else 1.0)
                for r in decorations:
                    r.SetBackgroundAlpha(0.0 if transparent else 1.0)
                window.Render()
                image = vtk.vtkWindowToImageFilter()
                image.SetInput(window)
                if transparent:
                    image.SetInputBufferTypeToRGBA()
                image.ReadFrontBufferOff()
                image.Update()
                writer = vtk.vtkPNGWriter()
                writer.WriteToMemoryOn()
                writer.SetInputConnection(image.GetOutputPort())
                writer.Write()
                raw = writer.GetResult()
                if raw is None or raw.GetNumberOfTuples() == 0:
                    raise ValueError('image_export_failed')
                png = bytes(vtk_to_numpy(raw).tobytes())
            finally:
                if active_cam is not None and orig_cam is not None:
                    set_camera(active_cam, orig_cam)
                for r, draw, vp, alpha in orig_states:
                    r.SetDraw(draw)
                    r.SetViewport(*vp)
                    r.SetBackgroundAlpha(alpha)
                for r, alpha in orig_dec:
                    r.SetBackgroundAlpha(alpha)
                window.SetAlphaBitPlanes(orig_alpha)
                if orig_size[0] > 0 and orig_size[1] > 0:
                    window.SetSize(*orig_size)
        return {
            'png': png,
            'scene_revision': self.scene_revision,
            'presentation_revision': self.presentation_revision,
            'ui_revision': self.ui_revision,
        }

    def _merge_workspace_ui(self, patch: dict, client_id: str | None = None):
        """合并工作台布局与非三维数据窗口状态，仅保留显式传入的非空键。"""
        merged = deepcopy(self.workspace_ui)
        for key in ('layout', 'active_target', 'data_assets', 'data_windows', 'updated_by'):
            if key in patch and patch[key] is not None:
                merged[key] = deepcopy(patch[key])
        if client_id is not None:
            merged['updated_by'] = client_id
        self.workspace_ui = merged
        return deepcopy(self.workspace_ui)

    def _register_ui_data_assets(self, data_files: list[dict]) -> list[str]:
        """将批处理打开的非三维数据文件同步登记到 workspace_ui.data_assets（按 key 去重）。"""
        existing = list(deepcopy(self.workspace_ui.get('data_assets') or []))
        index_by_key = {item.get('key'): idx for idx, item in enumerate(existing) if isinstance(item, dict)}
        keys: list[str] = []
        for item in data_files:
            key = item.get('key') or f"{item.get('root_id', '')}:{item.get('path', '')}"
            entry = {
                'key': key,
                'name': item.get('name') or item.get('file_name') or item.get('path', key),
                'file_name': item.get('file_name') or item.get('name'),
                'display_path': item.get('display_path'),
                'version_id': item.get('version_id'),
                'job_id': item.get('job_id'),
                'root_id': item.get('root_id', ''),
                'path': item.get('path', ''),
            }
            entry = {k: v for k, v in entry.items() if v is not None}
            if key in index_by_key:
                existing[index_by_key[key]] = {**existing[index_by_key[key]], **entry}
            else:
                index_by_key[key] = len(existing)
                existing.append(entry)
            keys.append(key)
        self.workspace_ui = {**self.workspace_ui, 'data_assets': existing}
        return keys

    def _prepare_create_command(self, body: dict) -> dict:
        """为 object_create / probe_create 处理 use_defaults 自动合并，未启用时保持既有必填校验。"""
        op = body.get('operation')
        if op not in ('object_create', 'probe_create'):
            return body
        use_defaults = bool(body.get('use_defaults', False))
        cleaned = {k: v for k, v in body.items() if k != 'use_defaults'}
        if op == 'object_create':
            explicit_params = cleaned.get('parameters')
            if not use_defaults:
                if explicit_params is None:
                    raise ValueError('object_create_requires_parameters')
                return cleaned
            info = self.defaults(cleaned['input'], cleaned['type'])
            if info.get('available') is False:
                raise ValueError(info.get('reason') or 'object_tool_unavailable')
            merged_params = {**deepcopy(info.get('parameters') or {}), **deepcopy(explicit_params or {})}
            cleaned['parameters'] = merged_params
            return cleaned
        # probe_create
        explicit_pos = cleaned.get('position')
        if not use_defaults:
            if explicit_pos is None:
                raise ValueError('probe_create_requires_position')
            return cleaned
        info = self.defaults(cleaned['input'], 'probe')
        if explicit_pos is None:
            cleaned['position'] = deepcopy(info.get('position') or [0.0, 0.0, 0.0])
        if cleaned.get('fields') is None and info.get('parameters', {}).get('fields'):
            cleaned['fields'] = deepcopy(info['parameters']['fields'])
        return cleaned

    def _diagnostic_hint(self, cmd: dict) -> dict:
        """在批处理失败时提取可选物理量清单或默认参数，帮助调用方单轮定位修正。"""
        hint: dict = {}
        inp = cmd.get('input')
        if isinstance(inp, str) and inp in self.scene.datasets:
            try:
                from ai4e_viz.modules.visDatasets import describe_physical
                profile = describe_physical(self.scene.datasets[inp])
                hint['available_fields'] = [
                    {'name': f['name'], 'association': f['association'], 'components': f['components'], 'range': f['range']}
                    for f in profile.get('fields', [])
                ]
            except Exception:
                pass
            if cmd.get('operation') == 'object_create' and cmd.get('type'):
                try:
                    hint['defaults'] = self.defaults(inp, cmd['type'])
                except Exception:
                    pass
        return hint

    def batch_preflight(self, body: dict) -> dict:
        """批处理预检：在执行任何磁盘授权解析前先核验 request_id 幂等与预期修订冲突。"""
        request_id = body['request_id']
        atomicity = body.get('atomicity', 'rollback')
        fingerprint_payload = body.get('fingerprint_payload') or []
        fingerprint = hashlib.sha256(
            json.dumps({'atomicity': atomicity, 'commands': fingerprint_payload}, sort_keys=True, allow_nan=False).encode()
        ).hexdigest()
        if request_id in self.retired_requests:
            if self.retired_requests[request_id] != fingerprint:
                raise ValueError('request_id_conflict')
            raise ValueError('request_result_expired_conflict')
        if request_id in self.requests:
            stored = self.requests[request_id]
            if stored['fingerprint'] != fingerprint:
                raise ValueError('request_id_conflict')
            return {'cached': True, 'response': deepcopy(stored['response'])}
        expected = body.get('expected_scene_revision')
        if expected is not None and expected != self.scene_revision:
            raise ValueError('scene_revision_conflict')
        return {
            'cached': False,
            'ui_data_asset_keys': [
                item.get('key') for item in (self.workspace_ui.get('data_assets') or [])
                if isinstance(item, dict) and item.get('key')
            ],
        }

    def execute_batch(self, body: dict) -> dict:
        """在单次事务中执行批处理命令，支持别名引用、默认值合并、幂等重放与原子回滚。"""
        from pydantic import ValidationError
        from .contracts import BATCH_EXTRA_MODELS, BATCH_LOAD_OPERATIONS, COMMAND_MODEL_BY_OP

        request_id = body['request_id']
        atomicity = body.get('atomicity', 'rollback')
        steps = body.get('steps') or []
        fingerprint_payload = body.get('fingerprint_payload', steps)
        fingerprint = hashlib.sha256(
            json.dumps({'atomicity': atomicity, 'commands': fingerprint_payload}, sort_keys=True, allow_nan=False).encode()
        ).hexdigest()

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

        # 保存执行前完整快照，用于 rollback 原子回滚。
        before_spec = deepcopy(self.scene.snapshot()['spec'])
        before_bindings = deepcopy(self.scene.bindings)
        before_presentation = deepcopy(self.presentation)
        before_ui = deepcopy(self.workspace_ui)
        before_preview_owner = deepcopy(self.preview_owner)

        aliases: dict[str, dict] = {}
        step_results: list[dict] = []
        added_bindings: list[dict] = []
        touched_scene = False
        touched_presentation = False
        touched_ui = False

        for step in steps:
            idx = step['index']
            alias = step.get('alias')
            raw_cmd = deepcopy(step['command'])
            op = raw_cmd.get('operation')
            resolved_cmd = raw_cmd
            try:
                resolved_cmd = _resolve_alias_refs(raw_cmd, aliases)
                if op in BATCH_LOAD_OPERATIONS:
                    # 权限与路径绑定已在 HTTP 应用层完成预解析，先检查预解析错误与模型结构。
                    resolve_err = step.get('_resolve_error')
                    if resolve_err:
                        raise _BatchResolveError(resolve_err['code'], resolve_err['message'], resolve_err.get('status', 422))
                    BATCH_EXTRA_MODELS[op].model_validate(resolved_cmd)
                    loaded = step.get('_resolved_load') or {}
                    load_sources = deepcopy(loaded.get('sources') or [])
                    load_bindings = deepcopy(loaded.get('bindings') or [])
                    load_data_files = deepcopy(loaded.get('data_files') or [])
                    source_ids: list[str] = []
                    asset_keys: list[str] = []
                    if load_sources:
                        self.scene.command({'operation': 'append_sources', 'sources': load_sources, 'bindings': load_bindings})
                        added_bindings.extend(load_bindings)
                        source_ids = [s['id'] for s in load_sources]
                        touched_scene = True
                    if load_data_files:
                        asset_keys = self._register_ui_data_assets(load_data_files)
                        touched_ui = True
                    outputs = {
                        'source_ids': source_ids,
                        'asset_keys': asset_keys,
                        **({'source_id': source_ids[0]} if source_ids else {}),
                        **({'asset_key': asset_keys[0]} if asset_keys else {}),
                    }
                    if alias:
                        aliases[alias] = outputs
                    step_results.append({'index': idx, 'operation': op, 'status': 'ok', **({'as': alias} if alias else {}), 'outputs': outputs})
                elif op == 'workspace_ui_update':
                    validated = BATCH_EXTRA_MODELS[op].model_validate(resolved_cmd)
                    patch = validated.workspace_ui.model_dump(exclude_none=True)
                    ui = self._merge_workspace_ui(patch, client_id=validated.client_id)
                    touched_ui = True
                    outputs = {'workspace_ui': ui}
                    if alias:
                        aliases[alias] = outputs
                    step_results.append({'index': idx, 'operation': op, 'status': 'ok', **({'as': alias} if alias else {}), 'outputs': outputs})
                else:
                    model_cls = COMMAND_MODEL_BY_OP.get(op)
                    if model_cls is None:
                        raise ValueError(f'batch_operation_not_allowed:{op}')
                    validated = model_cls.model_validate(resolved_cmd)
                    dumped = validated.model_dump(exclude_none=True, exclude_unset=True)
                    prepared = self._prepare_create_command(dumped)

                    before_views = {v['id'] for v in self.scene.spec['views']}
                    before_pipeline = {n['id'] for n in self.scene.spec['pipeline']}
                    before_probes = {p['id'] for p in (self.scene.spec.get('probes') or [])}
                    self._mutate(prepared)
                    if op in PRESENTATION_OPERATIONS:
                        touched_presentation = True
                    else:
                        touched_scene = True

                    outputs = {}
                    if op in ('object_create', 'object_copy'):
                        new_nodes = [n['id'] for n in self.scene.spec['pipeline'] if n['id'] not in before_pipeline]
                        node_id = prepared.get('id') if op == 'object_create' and prepared.get('id') else (new_nodes[-1] if new_nodes else None)
                        if node_id is not None:
                            outputs['id'] = node_id
                    elif op == 'probe_create':
                        new_probes = [p['id'] for p in (self.scene.spec.get('probes') or []) if p['id'] not in before_probes]
                        probe_id = prepared.get('id') or (new_probes[-1] if new_probes else None)
                        if probe_id is not None:
                            outputs['id'] = probe_id
                    elif op == 'view_create':
                        new_views = [v['id'] for v in self.scene.spec['views'] if v['id'] not in before_views]
                        if new_views:
                            outputs['view_id'] = new_views[-1]
                    if alias:
                        aliases[alias] = outputs
                    step_results.append({'index': idx, 'operation': op, 'status': 'ok', **({'as': alias} if alias else {}), 'outputs': outputs})
            except Exception as exc:
                if isinstance(exc, _BatchResolveError):
                    code, err_message, err_status = exc.code, exc.message, exc.status
                elif isinstance(exc, ValidationError):
                    code, err_message, err_status = 'validation_error', str(exc), 422
                else:
                    code, err_message = str(exc).strip("'"), str(exc)
                    err_status = 403 if isinstance(exc, PermissionError) else 404 if isinstance(exc, (KeyError, FileNotFoundError)) else 422
                hint = self._diagnostic_hint(resolved_cmd if isinstance(resolved_cmd, dict) else {})
                if atomicity == 'rollback':
                    self.scene.bindings = before_bindings
                    self.scene.apply(before_spec)
                    self.presentation = before_presentation
                    self.workspace_ui = before_ui
                    self.preview_owner = before_preview_owner
                    return {
                        'batch_error': True,
                        'http_status': err_status,
                        'protocol_version': 2,
                        'request_id': request_id,
                        'atomicity': atomicity,
                        'rolled_back': True,
                        'failed_index': idx,
                        'operation': op,
                        'error': {'code': code, 'message': err_message},
                        **hint,
                    }
                # best_effort：已成功的步骤一次性提交修订，并报告当前失败步骤。
                if touched_scene:
                    self.scene_revision += 1
                if touched_presentation:
                    self.presentation_revision += 1
                if touched_ui:
                    self.ui_revision += 1
                if touched_scene or touched_presentation or touched_ui:
                    self.event_seq += 1
                public_response = {
                    **self.state(),
                    'batch_error': True,
                    'http_status': err_status,
                    'protocol_version': 2,
                    'request_id': request_id,
                    'atomicity': atomicity,
                    'rolled_back': False,
                    'failed_index': idx,
                    'operation': op,
                    'error': {'code': code, 'message': err_message},
                    'aliases': aliases,
                    'step_results': step_results,
                    'applied_count': len(step_results),
                    **hint,
                }
                self.requests[request_id] = {'fingerprint': fingerprint, 'response': deepcopy(public_response)}
                return {**public_response, '_added_bindings': added_bindings}

        # 全部成功：每种修订最多递增 1 次，触发 1 次渲染同步。
        if touched_scene:
            self.scene_revision += 1
        if touched_presentation:
            self.presentation_revision += 1
        if touched_ui:
            self.ui_revision += 1
        if touched_scene or touched_presentation or touched_ui:
            self.event_seq += 1

        public_response = {
            **self.state(),
            'protocol_version': 2,
            'request_id': request_id,
            'atomicity': atomicity,
            'aliases': aliases,
            'step_results': step_results,
            'applied_count': len(step_results),
        }
        self.requests[request_id] = {'fingerprint': fingerprint, 'response': deepcopy(public_response)}
        while len(self.requests) > 128:
            expired_id, expired = self.requests.popitem(last=False)
            self.retired_requests[expired_id] = expired['fingerprint']
        return {**public_response, '_added_bindings': added_bindings}

    def execute(self, body):
        """兼容旧命令，显式 v2 才启用请求身份与预期场景修订。"""
        operation = body.get('operation')
        if operation == 'session_state':
            return self.state()
        if operation == 'session_summary':
            return self.summary()
        if operation == 'event_state':
            return {'event_seq': self.event_seq, 'scene_revision': self.scene_revision,
                    'presentation_revision': self.presentation_revision, 'ui_revision': self.ui_revision}
        if operation == 'render_image':
            return self.render_png(
                view_id=body.get('view_id'),
                width=body.get('width', 1280),
                height=body.get('height', 720),
                transparent=body.get('transparent', False),
                camera=body.get('camera'),
                direction=body.get('direction'),
            )
        if operation == 'workspace_ui_update':
            expected_ui = body.get('expected_ui_revision')
            if expected_ui is not None and expected_ui != self.ui_revision:
                raise ValueError('ui_revision_conflict')
            ui = self._merge_workspace_ui(body.get('workspace_ui') or {}, client_id=body.get('client_id'))
            self.ui_revision += 1
            self.event_seq += 1
            return {'ui_revision': self.ui_revision, 'event_seq': self.event_seq, 'workspace_ui': ui}
        if operation == 'restore_workspace_state':
            # 受控恢复完整任务工作区：同步替换 bindings、应用三维继承树 spec 并恢复非三维 workspace_ui。
            bindings = body.get('bindings')
            if isinstance(bindings, list):
                self.scene.bindings = [dict(b) for b in bindings]
            spec = body.get('spec')
            if isinstance(spec, dict):
                self.scene.apply(spec)
                self.scene_revision += 1
            if isinstance(body.get('workspace_ui'), dict):
                self.workspace_ui = deepcopy(body['workspace_ui'])
                self.ui_revision += 1
            self.event_seq += 1
            return self.state()
        if operation == 'batch_preflight':
            return self.batch_preflight(body)
        if operation == 'session_batch':
            return self.execute_batch(body)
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
        prepared = self._prepare_create_command(body)
        result = self._mutate(prepared)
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
