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
