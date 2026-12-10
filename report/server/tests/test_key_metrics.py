"""关键指标经真实Control和VIS协议合并，工况与评估数值不会互相覆盖。"""
import asyncio
import json
import time

import httpx
import pytest
from ai4e_report.adapters.control import Actor, ControlClient, Credentials
from ai4e_report.adapters.control_vis_bridge import VisBridge
from ai4e_report.contracts import Job
from ai4e_report.infrastructure.blobs import BlobStore
from ai4e_report.modules.catalog import CatalogService
from .test_monitoring import MemoryCheckpoint


@pytest.mark.parametrize('monitoring_available', [True, False])
def test_key_metrics_include_evaluation_json_and_latest_monitoring(settings, monitoring_available):
    """合并后保留独立来源、单位与完整JSON键路径，数值不从预览推断。"""
    async def scenario():
        """两个外部HTTP替身提供明确样例，业务取数和清洗路径均为真实实现。"""
        actor, credentials = Actor('u', 'p', 't', True, False), Credentials('user', 'csrf')
        job = Job(key='j', version_id='v', revision=1, run_id='run')

        def control_response(request):
            """同调用路径两个尝试只能使用最后一次，另保留不同工况。"""
            if request.url.path.endswith('/runs/run'):
                return httpx.Response(200, json={'id': 'run', 'project_id': 'p', 'task_id': 't', 'version_id': 'v', 'status': 'succeeded'})
            if not monitoring_available:
                return httpx.Response(502)
            records = [{'id': 'old', 'call_path': 'Train', 'attempt': 1, 'metrics': [{'key': 'loss', 'value': 99}]}, {'id': 'new', 'call_path': 'Train', 'attempt': 2, 'metrics': [{'key': 'loss', 'value': .125}], 'tags': [{'key': 'unit.loss', 'value': '1'}]}]
            return httpx.Response(200, json={'status': 'ready', 'jobs': [{'id': 'run', 'version_id': 'v', 'tracking_runs': records}], 'truncated': False})

        def vis_response(request):
            """metrics.json通过VIS解析内容入口完整读取。"""
            if request.url.path.endswith('/access-contexts'):
                return httpx.Response(201, json={'context_id': 'ctx', 'expires_at': time.time() + 300})
            if request.url.path.endswith('/job-results'):
                return httpx.Response(200, json={'items': [{'project_id': 'p', 'task_id': 't', 'version_id': 'v', 'job_id': 'run', 'name': 'metrics.json', 'relative_path': 'v/run/outputs/Evaluate/attempts/1/metrics.json'}]})
            return httpx.Response(200, json={'kind': 'text', 'truncated': False, 'text': json.dumps({'case-090': {'rel_l2': {'value': .025, 'unit': '1'}}, 'converged': True, 'label': 'not-a-number'})})

        control = ControlClient(settings, httpx.MockTransport(control_response))
        blobs = BlobStore(settings.data_root, settings.max_snapshot_bytes)
        bridge = VisBridge(settings, blobs, httpx.MockTransport(vis_response))
        catalog = CatalogService(control, blobs, bridge)
        data, provenance = await catalog.collect(actor, credentials, {'kind': 'key-metrics', 'job': job.model_dump(), 'sources': []}, MemoryCheckpoint())
        expected = ([('loss', .125, '1', 'monitoring')] if monitoring_available else []) + [('case-090/rel_l2', .025, '1', 'evaluation_artifact')]
        assert [(row['key'], row['value'], row['unit'], row['source']) for row in data['metrics']] == expected
        assert data['metrics'][-1]['path'] == 'metrics.json'
        assert data['source_states']['monitoring']['state'] == ('ready' if monitoring_available else 'unavailable')
        assert data['source_states']['evaluation_artifacts']['state'] == 'ready'
        await bridge.close()
        await control.close()
    asyncio.run(scenario())
