"""临时VIS转接的实际HTTP协议和失败边界；不代表193实机验收。"""
import asyncio
import hashlib
import io
import time

import httpx
import pytest
from PIL import Image

from ai4e_report.adapters.control import Actor, Credentials
from ai4e_report.adapters.control_vis_bridge import VisBridge
from ai4e_report.contracts import Job, SourceRef
from ai4e_report.infrastructure.blobs import BlobStore
from ai4e_report.infrastructure.errors import ReportError
from .test_monitoring import MemoryCheckpoint


def png():
    """使用可实际解码的像素，不能以任意字节冒充PNG。"""
    output = io.BytesIO()
    Image.new('RGB', (4, 3), '#1677ff').save(output, format='PNG')
    return output.getvalue()


def test_latest_attempt_table_pages_and_png_export(settings):
    """重复尝试按最新匹配、20001行完整分页，固定成品下载并校验摘要。"""
    async def scenario():
        """记录本次网络路径，验证专属授权和成功文件清单。"""
        calls = []
        content = png()
        def respond(request):
            """模拟现行VIS公开协议，表格和PNG仍经过真实适配器。"""
            calls.append(request.url.path)
            assert request.headers['cookie'] == 'user'
            path = request.url.path
            if path == '/api/access-contexts':
                return httpx.Response(201, json={'context_id': 'report-only', 'expires_at': time.time() + 3600})
            assert request.url.params.get('context_id') == 'report-only'
            if path == '/api/job-results':
                return httpx.Response(200, json={'items': [{'project_id': 'p', 'task_id': 't', 'version_id': 'v', 'job_id': 'run', 'relative_path': f'v/run/outputs/Evaluate/attempts/{attempt}/case/table.csv', 'name': 'table.csv'} for attempt in [1, 2]]})
            if path.endswith('/preview'):
                assert '/attempts/2/' in request.url.params['path']
                offset = int(request.url.params['offset'])
                return httpx.Response(200, json={'kind': 'table', 'columns': ['index'], 'rows': [[i] for i in range(offset, min(offset + 10000, 20001))], 'total_rows': 20001})
            assert request.method == 'GET'
            entry = {'export_id': 'fixed', 'visualization_id': 'vis1', 'format': 'png', 'revision': 3, 'status': 'succeeded', 'files': [{'name': 'output.png', 'sha256': hashlib.sha256(content).hexdigest()}]}
            if path.endswith('/visualizations'):
                assert request.url.params['include_exports'] == 'true'
                return httpx.Response(200, json={'items': [{'visualization_id': 'vis1', 'revision': 3, 'exports': [entry]}]})
            if path.endswith('/exports/fixed'):
                return httpx.Response(200, json=entry)
            if '/files/' in path:
                return httpx.Response(200, content=content, headers={'content-type': 'image/png'})
            return httpx.Response(200, json={'revision': 3, 'spec': {'sources': [{'origin': {'job_id': 'run'}}]}})
        blobs = BlobStore(settings.data_root, settings.max_snapshot_bytes)
        bridge = VisBridge(settings, blobs, httpx.MockTransport(respond))
        actor, credentials, job = Actor('u', 'p', 't', True, False), Credentials('user', 'csrf'), Job(key='j', version_id='v', revision=1, run_id='run')
        catalog = await bridge.catalog(actor, credentials, job, 'artifacts')
        assert len(catalog['items']) == 1
        assert '_vis_path' not in str(catalog)
        data, provenance = await bridge.collect(actor, credentials, job, 'table', [SourceRef.model_validate(catalog['items'][0]['source'])], MemoryCheckpoint(), {})
        assert len(data['rows']) == 20001 and data['rows'][-1] == [20000]
        assert provenance['attempt'] == '2'
        catalog = await bridge.catalog(actor, credentials, job, 'visualizations')
        selected = SourceRef.model_validate(catalog['items'][0]['source'])
        assert selected.export_id == 'fixed'
        assert (await bridge.preview(actor, credentials, job, selected))['thumbnail'].startswith('data:image/png')
        data, provenance = await bridge.collect(actor, credentials, job, 'visualization', [selected], MemoryCheckpoint(), {})
        assert Image.open(io.BytesIO(blobs.read(data['files'][0]['sha256']))).size == (4, 3)
        assert provenance['revision'] == 3
        assert calls.count('/api/access-contexts') == 1
        assert any(path.endswith('/exports/fixed/files/output.png') for path in calls)
        await bridge.close()
    asyncio.run(scenario())


def test_truncated_text_never_becomes_complete_snapshot(settings):
    """VIS前256KB文本不被当成完整科学产物。"""
    async def scenario():
        """只替换目录定位，内容仍通过真实HTTP适配器读取。"""
        bridge = VisBridge(settings, BlobStore(settings.data_root, settings.max_snapshot_bytes), httpx.MockTransport(lambda request: httpx.Response(200, json={'kind': 'text', 'text': '{}', 'truncated': True})))
        async def artifact(*args):
            """固定一个已解析的可信目录项。"""
            return 'ctx', {'type': 'table', '_vis_path': 'safe/file.json', '_attempt': '1'}
        bridge._artifact = artifact
        with pytest.raises(ReportError, match='source_text_truncated'):
            await bridge.collect(None, Credentials('', ''), None, 'table', [SourceRef(kind='artifact', step_id='s', path='file.json')], MemoryCheckpoint(), {})
        await bridge.close()
    asyncio.run(scenario())


def test_automatic_workspace_and_direct_mesh(settings):
    """无显式导出时，原始网格和派生切面可分别选择，摘要失败不生成快照。"""
    async def scenario():
        """模拟 VIS 网络边界，来源匹配、传输和快照文件校验使用真实适配器。"""
        import json
        fields = b'<VTKFile type="PolyData"></VTKFile>'
        manifest = {'scene': {'schema': 1, 'objects': [
            {'id': 'cut', 'name': '切面', 'file': 'surface.vtp', 'array': 'pressure',
             'palette': [[0, 0, 1], [1, 0, 0]]}]},
            'files': [{'name': 'surface.vtp', 'size': len(fields), 'sha256': hashlib.sha256(fields).hexdigest()}]}
        packet = json.dumps(manifest).encode() + b'\n' + fields
        selections = []

        def respond(request):
            """模拟两个任务内作业，当前作业看不到另一作业的源和派生节点。"""
            if request.url.path == '/api/access-contexts':
                return httpx.Response(201, json={'context_id': 'limited', 'expires_at': time.time() + 300})
            if request.url.path == '/api/job-results':
                return httpx.Response(200, json={'items': [
                    {'project_id': 'p', 'task_id': 't', 'version_id': 'v', 'job_id': 'run', 'artifact_id': 'mesh',
                     'name': 'fields.vtk', 'view': 'mesh', 'relative_path': 'outputs/CAE/attempts/001/case-001/fields.vtk'}]})
            if request.url.path == '/api/visualizations':
                assert request.url.params['include_assets'] == 'true'
                return httpx.Response(200, json={'items': [], 'assets': [
                    {'visualization_id': 'workspace', 'name': '任务工作区', 'revision': 8, 'nodes': [
                        {'id': 'base', 'name': 'fields.vtk', 'job_id': 'run'},
                        {'id': 'cut', 'parent': 'base', 'name': '切面', 'kind': 'slice'},
                        {'id': 'other', 'name': 'elsewhere', 'job_id': 'different'},
                        {'id': 'hidden', 'name': 'private', 'parent': 'other'}],
                     'data': [{'index': 1, 'identity': 'a' * 64, 'name': 'pressure.csv', 'view': 'table', 'job_id': 'run'}]}]})
            if request.url.path == '/api/task-workspace/data':
                params = request.url.params
                assert [params[k] for k in ('job_id', 'version_id', 'kind', 'revision', 'index')] == ['run', 'v', 'table', '8', '1']
                return httpx.Response(200, json={'kind': 'table', 'columns': ['p'], 'rows': [[4]], 'total_rows': 1})
            assert request.url.path == '/api/task-workspace/surface' and request.method == 'POST'
            selections.append(json.loads(request.content))
            return httpx.Response(200, content=packet)

        bridge = VisBridge(settings, BlobStore(settings.data_root, settings.max_snapshot_bytes), httpx.MockTransport(respond))
        actor, creds = Actor('u', 'p', 't', True, False), Credentials('test', 'test')
        job = Job(key='j', version_id='v', revision=1, run_id='run')
        assets = (await bridge.catalog(actor, creds, job, 'visualizations'))['items']
        assert [a['name'] for a in assets] == ['fields.vtk', '切面', 'pressure.csv']
        table, _ = await bridge.collect(actor, creds, job, 'table', [SourceRef.model_validate(assets[2]['source'])], None, {})
        assert table['rows'] == [[4]]
        assert assets[2]['source']['key'] == 'data:1:' + 'a' * 64
        legacy = SourceRef.model_validate({**assets[2]['source'], 'key': 'data:1'})
        previous, _ = await bridge.collect(actor, creds, job, 'table', [legacy], None, {})
        assert previous['rows'] == [[4]]
        assert assets[1]['tree'] == ['任务工作区', 'fields.vtk'] and assets[1]['parent'] == 'base'
        raw = (await bridge.catalog(actor, creds, job, 'artifacts'))['items'][0]
        for item in (assets[1], raw):
            assert item['type'] == 'scene3d'
            data, prov = await bridge.collect(actor, creds, job, 'scene3d', [SourceRef.model_validate(item['source'])], None, {})
            assert data['scene']['objects'][0]['array'] == 'pressure' and prov['provider'] == 'vis_bridge'
            assert bridge.blobs.read(data['files'][0]['sha256']) == fields
        assert selections[0]['node'] == 'cut' and selections[0]['revision'] == 8
        assert selections[1]['artifact_id'] == 'mesh' and 'path' not in selections[1]
        for broken in (packet[:-1], packet + b'!', packet[:-1] + b'!'):
            with pytest.raises(ReportError, match='geometry_manifest_incomplete'):
                bridge._decode_surface(broken)
        await bridge.close()
    asyncio.run(scenario())
