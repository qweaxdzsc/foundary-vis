"""验证经 Control 中转读取与固化 VIS 资产（目录、预览、全格式成品与只读校验、解耦配置）。"""
import asyncio
import hashlib
import io
import json
import httpx
import pytest
from PIL import Image

from ai4e_report.adapters.control import Actor, ControlArtifacts, ControlClient, ControlVisualizations, Credentials
from ai4e_report.adapters.control import visualizations as vis_module
from ai4e_report.contracts import Job, SourceRef
from ai4e_report.infrastructure.blobs import BlobStore
from ai4e_report.infrastructure.config import Settings
from ai4e_report.infrastructure.errors import ReportError
from ai4e_report.service.app import create_app


class MemoryCheckpoint:
    """模拟快照收集器的轻量持久化检查点。"""

    def __init__(self):
        self.store: dict[str, dict] = {}

    def load(self, name: str):
        return self.store.get(name)

    def save(self, name: str, data: dict, progress=None):
        self.store[name] = dict(data)


def _make_png(color: str = '#146b8c') -> bytes:
    buf = io.BytesIO()
    Image.new('RGB', (24, 16), color).save(buf, format='PNG')
    return buf.getvalue()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_control_visualizations_catalog_states_and_filtering(settings):
    """覆盖 disabled、旧 Control 404 降级、正常目录（含工作区+作业过滤）以及作用域篡改拒绝。"""
    async def scenario():
        mode = {'kind': 'disabled'}

        def respond(request: httpx.Request) -> httpx.Response:
            assert request.url.path.endswith('/foundry/projects/p1/tasks/t1/visualizations')
            if mode['kind'] == 'disabled':
                return httpx.Response(200, json={'status': 'disabled', 'items': []})
            if mode['kind'] == 'not_found':
                return httpx.Response(404, json={'error': {'code': 'not_found'}})
            if mode['kind'] == 'tampered':
                return httpx.Response(200, json={
                    'status': 'ready',
                    'items': [{
                        'visualization_id': 'viz-bad',
                        'project_id': 'other-project',
                        'task_id': 't1',
                        'revision': 1,
                        'kind': 'phys_field',
                        'name': 'Bad Scope',
                    }],
                })
            return httpx.Response(200, json={
                'status': 'ready',
                'items': [
                    {
                        'visualization_id': 'viz-1',
                        'project_id': 'p1',
                        'task_id': 't1',
                        'revision': 2,
                        'kind': 'phys_field',
                        'name': '速度场切片',
                        'source_job_ids': ['run_001'],
                        'exports': [
                            {'export_id': 'exp-png', 'revision': 2, 'format': 'png', 'status': 'succeeded', 'files': [{'name':'a.png'}]},
                            {'export_id': 'exp-webm', 'revision': 2, 'format': 'webm', 'status': 'succeeded', 'files': [{'name':'clip.webm'}]},
                            {'export_id': 'exp-running', 'revision': 2, 'format': 'png', 'status': 'running', 'files': [{'name':'b.png'}]},
                            {'export_id': 'exp-empty', 'revision': 2, 'format': 'csv', 'status': 'succeeded', 'files': []},
                            {'export_id': 'exp-wrong', 'revision': 1, 'format': 'png', 'status': 'succeeded', 'files': [{'name':'c.png'}]},
                            {'export_id': 'exp-broken', 'revision': 2, 'format': 'scene3d', 'status': 'succeeded', 'files': [{'name':'scene.json'}]},
                        ],
                    },
                    {
                        'visualization_id': 'viz-other-job',
                        'project_id': 'p1',
                        'task_id': 't1',
                        'revision': 1,
                        'kind': 'phys_field',
                        'name': '其他作业可视化',
                        'source_job_ids': ['run_999'],
                        'exports': [],
                    },
                    {
                        'visualization_id': 'workspace',
                        'project_id': 'p1',
                        'task_id': 't1',
                        'revision': 4,
                        'kind': 'workspace',
                        'name': '任务工作区',
                        'source_job_ids': [],
                        'exports': [],
                    },
                ],
            })

        client = ControlClient(settings, httpx.MockTransport(respond))
        adapter = ControlVisualizations(client, BlobStore(settings.data_root, settings.max_snapshot_bytes))
        actor = Actor('u1', 'p1', 't1', False, False)
        creds = Credentials('cookie', 'csrf')
        job = Job(key='j1', version_id='v1', revision=1, run_id='run_001')

        disabled = await adapter.catalog(actor, creds, job)
        assert disabled['state'] == 'disabled' and disabled['reason_code'] == 'vis_relay_disabled'

        mode['kind'] = 'not_found'
        unsupported = await adapter.catalog(actor, creds, job)
        assert unsupported['state'] == 'unavailable' and unsupported['reason_code'] == 'vis_relay_unsupported'

        mode['kind'] = 'ready'
        ready = await adapter.catalog(actor, creds, job)
        assert ready['state'] == 'ready'
        assert [item['id'] for item in ready['items']] == ['viz-1:2:exp-png', 'viz-1:2:exp-webm']
        assert [item['type'] for item in ready['items']] == ['visualization', 'video']
        assert [item['source']['export_id'] for item in ready['items']] == ['exp-png', 'exp-webm']
        assert all('available_formats' not in item for item in ready['items'])

        mode['kind'] = 'tampered'
        with pytest.raises(ReportError) as exc:
            await adapter.catalog(actor, creds, job)
        assert exc.value.status == 502 and exc.value.code == 'control_scope_mismatch'
        await client.close()

    asyncio.run(scenario())


def test_control_visualizations_preview_reuse_and_all_formats_collect(settings, monkeypatch):
    """覆盖 PNG 缩略图预览、只读复用已有成品 scene3d/csv/png_sequence/video 及摘要防篡改。"""
    png_a = _make_png('#116688')
    png_b = _make_png('#228866')
    png_c = _make_png('#884422')
    vtp_bytes = b'<?xml version="1.0"?><VTKFile type="PolyData"></VTKFile>'
    scene_manifest = {
        'schema': 1,
        'background': [0.95, 0.96, 0.98],
        'objects': [{'id': 'obj-0', 'name': 'velocity', 'file': 'object_0.vtp', 'visible': True, 'array': 'U', 'association': 'points', 'range': [0.0, 2.5]}],
    }
    scene_bytes = json.dumps(scene_manifest).encode('utf-8')
    csv_bytes = b'step,max_u\n0,1.25\n1,1.80\n'
    webm_bytes = b'\x1a\x45\xdf\xa3fake-webm-recording'
    poster_png = _make_png('#333333')

    monkeypatch.setattr(
        vis_module,
        'probe_video',
        lambda raw, _pending: ({'media_type': 'video/webm', 'width': 640, 'height': 360, 'duration': 2.5}, poster_png),
    )

    async def scenario():
        post_calls: list[dict] = []
        tamper_file = {'enabled': False}

        files_map = {
            ('exp-png-existing', 'render.png'): png_a,
            ('exp-webm-existing', 'clip.webm'): webm_bytes,
            ('exp-scene3d', 'scene.json'): scene_bytes,
            ('exp-scene3d', 'object_0.vtp'): vtp_bytes,
            ('exp-csv', 'stats.csv'): csv_bytes,
            ('exp-seq', 'frame_0000.png'): png_a,
            ('exp-seq', 'frame_0001.png'): png_b,
            ('exp-seq', 'frame_0002.png'): png_c,
        }

        exports_by_id = {
            'exp-png-existing': {
                'export_id': 'exp-png-existing',
                'visualization_id': 'viz-1',
                'revision': 2,
                'format': 'png',
                'status': 'succeeded',
                'files': [{'name': 'render.png', 'sha256': _sha(png_a), 'size': len(png_a)}],
            },
            'exp-webm-existing': {
                'export_id': 'exp-webm-existing',
                'visualization_id': 'viz-1',
                'revision': 2,
                'format': 'webm',
                'status': 'succeeded',
                'files': [{'name': 'clip.webm', 'sha256': _sha(webm_bytes), 'size': len(webm_bytes)}],
            },
        }

        for eid, fmt in [('exp-scene3d', 'scene3d'), ('exp-seq', 'png_sequence'), ('exp-csv', 'csv')]:
            exports_by_id[eid] = {
                'export_id': eid, 'visualization_id': 'viz-1', 'revision': 2, 'format': fmt, 'status': 'succeeded',
                'files': [{'name': name, 'sha256': _sha(content), 'size': len(content)}
                          for (owner, name), content in files_map.items() if owner == eid],
            }

        def respond(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path.endswith('/visualizations/viz-1') and request.method == 'GET':
                return httpx.Response(200, json={
                    'visualization_id': 'viz-1',
                    'project_id': 'p1',
                    'task_id': 't1',
                    'revision': 2,
                    'kind': 'phys_field',
                    'name': '速度场切片',
                    'source_job_ids': ['run_001'],
                })
            if path.endswith('/visualizations/viz-empty') and request.method == 'GET':
                return httpx.Response(200, json={
                    'visualization_id': 'viz-empty',
                    'project_id': 'p1',
                    'task_id': 't1',
                    'revision': 1,
                    'kind': 'phys_field',
                    'name': '尚无导出的视图',
                    'source_job_ids': [],
                })
            if path.endswith('/visualizations/viz-empty/exports') and request.method == 'GET':
                return httpx.Response(200, json={'items': []})
            if path.endswith('/visualizations/viz-1/exports') and request.method == 'GET':
                return httpx.Response(200, json={'items': list(exports_by_id.values())})
            if request.method != 'GET':
                post_calls.append(path)
                pytest.fail('报告不得触发 VIS 渲染')

            if '/visualizations/viz-1/exports/' in path and '/files/' in path:
                tail = path.split('/visualizations/viz-1/exports/', 1)[1]
                eid, fname = tail.split('/files/', 1)
                raw = files_map[(eid, fname)]
                if tamper_file['enabled']:
                    raw = raw + b'corrupted'
                return httpx.Response(200, content=raw)

            return httpx.Response(404)

        client = ControlClient(settings, httpx.MockTransport(respond))
        blobs = BlobStore(settings.data_root, settings.max_snapshot_bytes)
        adapter = ControlVisualizations(client, blobs)
        actor = Actor('u1', 'p1', 't1', False, False)
        creds = Credentials('cookie', 'csrf')
        job = Job(key='j1', version_id='v1', revision=1, run_id='run_001')

        # 1. 预览：已有 PNG 返回缩放缩略图；无导出时返回 409
        thumb = await adapter.preview(actor, creds, job, SourceRef(kind='visualization', visualization_id='viz-1', revision=2))
        assert thumb['thumbnail'].startswith('data:image/png;base64,')
        with pytest.raises(ReportError) as exc_empty:
            await adapter.preview(actor, creds, job, SourceRef(kind='visualization', visualization_id='viz-empty', revision=1))
        assert exc_empty.value.status == 409

        # 2. 复用已有 PNG 与 WebM 成品：不发起任何 POST /exports
        png_data, png_origin = await adapter.collect(actor, creds, job, 'visualization', [SourceRef(kind='visualization', visualization_id='viz-1', revision=2)], MemoryCheckpoint(), {'version_id': 'v1'})
        assert png_data['kind'] == 'visualization' and png_origin['export_id'] == 'exp-png-existing'
        assert len(post_calls) == 0

        video_data, video_origin = await adapter.collect(actor, creds, job, 'video', [SourceRef(kind='visualization', visualization_id='viz-1', revision=2)], MemoryCheckpoint(), {'version_id': 'v1'})
        assert video_data['kind'] == 'video' and video_origin['export_id'] == 'exp-webm-existing'
        assert any(f['name'] == 'poster.png' for f in video_data['files'])
        assert len(post_calls) == 0

        # 3. 只读取已有 scene3d
        cp_scene = MemoryCheckpoint()
        scene_data, scene_origin = await adapter.collect(actor, creds, job, 'scene3d', [SourceRef(kind='visualization', visualization_id='viz-1', revision=2)], cp_scene, {'version_id': 'v1'})
        assert scene_data['kind'] == 'scene3d' and scene_data['scene']['schema'] == 1
        assert [f['name'] for f in scene_data['files']] == ['object_0.vtp']
        assert scene_origin['provider'] == 'control_vis_relay' and scene_origin['export_format'] == 'scene3d'
        assert scene_origin['export_id'] == 'exp-scene3d' and not cp_scene.store

        # 4. 读取 csv 表格
        tbl_data, _ = await adapter.collect(actor, creds, job, 'table', [SourceRef(kind='visualization', visualization_id='viz-1', revision=2)], MemoryCheckpoint(), {})
        assert tbl_data['kind'] == 'table' and tbl_data['columns'] == ['step', 'max_u'] and tbl_data['total_rows'] == 2

        # 5. 读取 png_sequence（多帧）以及指定单帧 step 复用
        seq_data, _ = await adapter.collect(actor, creds, job, 'visualization', [SourceRef(kind='visualization', visualization_id='viz-1', revision=2, key='png_sequence')], MemoryCheckpoint(), {})
        assert seq_data['sequence'] is True and seq_data['total_frames'] == 3 and len(seq_data['files']) == 3

        calls_before_step = len(post_calls)
        step_data, _ = await adapter.collect(actor, creds, job, 'visualization', [SourceRef(kind='visualization', visualization_id='viz-1', revision=2, key='png_sequence', step=1)], MemoryCheckpoint(), {})
        assert step_data['sequence'] is False and len(step_data['files']) == 1
        assert len(post_calls) == calls_before_step  # 复用同一序列帧成品

        # 同格式成品显式绑定；删除、改类型、缺失身份均不能替换成另一份或触发渲染。
        exports_by_id['second'] = {**exports_by_id['exp-png-existing'], 'export_id': 'second', 'files': [{'name': 'render.png', 'size': len(png_b), 'sha256': _sha(png_b)}]}
        files_map[('second', 'render.png')] = png_b
        selected = SourceRef(kind='visualization', visualization_id='viz-1', revision=2, export_id='second')
        data, origin = await adapter.collect(actor, creds, job, 'visualization', [selected], MemoryCheckpoint(), {})
        assert origin['export_id'] == 'second'
        assert Image.open(io.BytesIO(blobs.read(data['files'][0]['sha256']))).getpixel((0, 0))[:3] == (34, 136, 102)
        for eid in [None, 'not-there', 'exp-webm-existing']:
            with pytest.raises(ReportError, match='visualization_export_unavailable'):
                await adapter.collect(actor, creds, job, 'visualization', [selected.model_copy(update={'export_id': eid})], MemoryCheckpoint(), {})
        del exports_by_id['second']
        with pytest.raises(ReportError, match='visualization_export_unavailable'):
            await adapter.preview(actor, creds, job, selected)
        assert not post_calls

        # 6. SHA-256 防篡改校验
        tamper_file['enabled'] = True
        with pytest.raises(ReportError) as exc_sha:
            await adapter.collect(actor, creds, job, 'visualization', [SourceRef(kind='visualization', visualization_id='viz-1', revision=2)], MemoryCheckpoint(), {})
        assert exc_sha.value.status == 409 and exc_sha.value.code == 'visualization_file_changed'

        await client.close()

    asyncio.run(scenario())


def test_decoupled_visualization_provider_wiring(tmp_path):
    """验证 artifact_provider 与 visualization_provider 可独立配置并互不干扰。"""
    s_default = Settings(
        data_root=tmp_path / 'r1',
        control_url='https://control.example/api/v1',
        public_origin='https://studio.example',
        artifact_provider='control',
    )
    assert s_default.effective_visualization_provider == 'control'
    app1 = create_app(s_default)
    assert app1.state.vis_bridge is None
    assert isinstance(app1.state.catalog.artifacts, ControlArtifacts)
    assert isinstance(app1.state.catalog.visualizations, ControlVisualizations)

    s_mixed = Settings(
        data_root=tmp_path / 'r2',
        control_url='https://control.example/api/v1',
        public_origin='https://studio.example',
        artifact_provider='control',
        visualization_provider='vis_bridge',
        vis_url='http://127.0.0.1:8091',
    )
    assert s_mixed.effective_visualization_provider == 'vis_bridge'
    app2 = create_app(s_mixed)
    assert app2.state.vis_bridge is not None
    assert isinstance(app2.state.catalog.artifacts, ControlArtifacts)
    assert app2.state.catalog.visualizations is app2.state.vis_bridge
