"""监控图像同名按步合并、原图读取和安全PNG固化测试。"""
import asyncio
import io
import httpx
from PIL import Image
from ai4e_report.adapters.control import Actor, ControlClient, Credentials
from ai4e_report.adapters.control.monitoring import ControlMonitoring
from ai4e_report.adapters.control.images import MonitorImages
from ai4e_report.contracts import Job, SourceRef
from ai4e_report.infrastructure.blobs import BlobStore


def test_image_catalog_groups_steps_and_selects_original(settings):
    """一项逻辑图像保留两步，预览读压缩图，固化默认读取最后一步原图。"""
    async def scenario():
        """只有Control网络使用替身，真实PNG解码与内容仓库保持。"""
        output = io.BytesIO()
        Image.new('RGB', (7, 5), '#123456').save(output, format='PNG')
        calls = []
        def respond(request):
            """模拟MLflow现有文件命名，而不是为测试创建另一个接口。"""
            if request.url.path.endswith('/monitoring'):
                return httpx.Response(200, json={'status': 'ready', 'jobs': [{'id': 'run', 'version_id': 'v', 'tracking_runs': [{'id': 'tracking', 'call_path': 'Visualize', 'attempt': 1}]}]})
            if request.url.path.endswith('/artifacts'):
                return httpx.Response(200, json={'files': [{'path': f'images/u~case-090+step+{step}+timestamp+1000{suffix}.png', 'is_dir': False} for step in [10, 20] for suffix in ['', '+compressed']]})
            calls.append(request.url.params['path'])
            return httpx.Response(200, content=output.getvalue())
        client = ControlClient(settings, httpx.MockTransport(respond))
        blobs = BlobStore(settings.data_root, settings.max_snapshot_bytes)
        images = MonitorImages(ControlMonitoring(client), blobs)
        actor, job, credentials = Actor('u', 'p', 't', True, False), Job(key='j', version_id='v', run_id='run', revision=1), Credentials('user', 'csrf')
        catalog = await images.catalog(actor, job, credentials)
        assert len(catalog['items']) == 1 and catalog['items'][0]['steps'] == [10, 20]
        source = SourceRef.model_validate(catalog['items'][0]['source'])
        assert source.key == 'u/case-090'
        assert (await images.preview(actor, job, source, credentials))['step'] == 20
        assert '+compressed.' in calls[-1]
        data, provenance = await images.collect(actor, job, source, credentials, {})
        assert data['step'] == 20 and '+compressed.' not in calls[-1]
        assert Image.open(io.BytesIO(blobs.read(data['files'][0]['sha256']))).size == (7, 5)
        assert provenance['tracking_run_id'] == 'tracking'
        await client.close()
    asyncio.run(scenario())


def test_percent_separator_and_missing_images_dir_are_tolerated(settings):
    """兼容旧版 %step% 图像命名，且某个跟踪运行无 images 目录(404)不拖垮同作业其他图像。"""
    async def scenario():
        """同一作业有两个跟踪运行：一个无图像目录返回404，另一个使用%分隔符。"""
        def respond(request):
            if request.url.path.endswith('/monitoring'):
                return httpx.Response(200, json={
                    'status': 'ready',
                    'jobs': [{
                        'id': 'run',
                        'version_id': 'v',
                        'tracking_runs': [
                            {'id': 'train_only', 'call_path': 'Train', 'attempt': 1},
                            {'id': 'vis_legacy', 'call_path': 'Visualize', 'attempt': 1},
                        ],
                    }],
                })
            if '/train_only/artifacts' in request.url.path:
                return httpx.Response(404, json={'error': {'code': 'not_found'}})
            if '/vis_legacy/artifacts' in request.url.path:
                return httpx.Response(200, json={
                    'files': [
                        {'path': 'images/err~case-01%step%50%timestamp%2000%abc.png', 'is_dir': False},
                        {'path': 'images/err~case-01%step%50%timestamp%2000%abc%compressed.png', 'is_dir': False},
                    ],
                })
            return httpx.Response(404)

        client = ControlClient(settings, httpx.MockTransport(respond))
        blobs = BlobStore(settings.data_root, settings.max_snapshot_bytes)
        images = MonitorImages(ControlMonitoring(client), blobs)
        actor = Actor('u', 'p', 't', True, False)
        job = Job(key='j', version_id='v', run_id='run', revision=1)
        catalog = await images.catalog(actor, job, Credentials('user', 'csrf'))
        assert catalog['state'] == 'ready' and len(catalog['items']) == 1
        assert catalog['items'][0]['name'] == 'err/case-01'
        assert catalog['items'][0]['steps'] == [50]
        await client.close()

    asyncio.run(scenario())
