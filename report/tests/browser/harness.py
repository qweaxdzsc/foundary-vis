"""隔离浏览器验收：Report使用真实SQLite和固化流程，外部服务为明确测试样例。"""
import io
from pathlib import Path
import copy
import json
import os
import tempfile
import time

import httpx
from PIL import Image
import uvicorn
from fastapi.responses import FileResponse

from ai4e_report.infrastructure.config import Settings
from ai4e_report.service.app import create_app

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.environ.get('REPORT_BROWSER_DATA') or tempfile.mkdtemp(prefix='foundry-report-browser-'))
PORT = int(os.environ.get('REPORT_BROWSER_PORT', '28094'))
ORIGIN = 'http://127.0.0.1:' + str(PORT)
WEB = Path(os.environ.get('REPORT_BROWSER_WEB_ROOT') or ROOT / 'web/dist')
IMAGE = io.BytesIO()
Image.new('RGB', (320, 180), '#256ad2').save(IMAGE, format='PNG')
POINTS = [{'step': index // 2, 'timestamp': 1700000000000 + index, 'value': 1 / (1 + index / 100)} for index in range(20001)]
RUN = {'id': 'run-browser', 'project_id': 'p-browser', 'task_id': 't-browser', 'version_id': 'v-browser', 'revision': 1, 'compilation_id': 'cmp-browser', 'status': 'succeeded', 'created_at': '2026-12-10T00:00:00Z', 'submitted_at': '2026-12-10T00:00:00Z', 'duration_seconds': 120, 'steps': [{'step_id': 'Train', 'status': 'succeeded'}]}
RUNS = [{**RUN, 'id': 'run-browser' + ('' if index == 0 else '-' + str(index)), 'version_id': 'v-browser' + ('' if index < 2 else '-2'), 'compilation_id': 'cmp-browser-' + str(index), 'duration_seconds': 120 + index * 10} for index in range(3)]
RECORD = {'id': 'tracking-browser', 'name': 'Train', 'call_path': 'Train', 'attempt': 1, 'metrics': [{'key': 'train/loss', **POINTS[-1]}], 'tags': []}


# 仅成组刷新场景使用。下一次读取同一作业时追加一个观测点，避免只验证相同内容。
_history_started = set()


def control(request):
    """只模拟现行Control响应，不连接真实账户、任务或训练。"""
    path = request.url.path
    run = next((item for item in RUNS if item['id'] == path.rsplit('/', 1)[-1]), None)
    version = 'v-browser-2' if '/versions/v-browser-2/' in path else 'v-browser'
    if path.endswith('/account/profile'):
        value = {'data': {'id': 'browser-writer'}}
    elif path.endswith('/projects/p-browser'):
        value = {'data': {'id': 'p-browser', 'workspace_id': 'browser-team', 'capabilities': {'view': {'allowed': True}}}}
    elif path.endswith('/tasks/t-browser'):
        value = {'data': {'project_id': 'p-browser', 'task_id': 't-browser', 'capabilities': {'view': {'allowed': True}, 'edit': {'allowed': True}}}}
    elif path.endswith('/versions'):
        value = {'data': [{'project_id': 'p-browser', 'task_id': 't-browser', 'version_id': value, 'revision': 1, 'name': '隔离测试版本 ' + value} for value in ['v-browser', 'v-browser-2']]}
    elif path.endswith('/runs'):
        value = {'data': [item for item in RUNS if item['version_id'] == version]}
    elif run:
        value = {'data': run}
    elif path.endswith('/monitoring'):
        value = {'status': 'ready', 'jobs': [{'id': item['id'], 'version_id': item['version_id'], 'tracking_runs': [{**RECORD, 'id': 'tracking-' + item['id']}]} for item in RUNS], 'truncated': False}
    elif path.endswith('/metric-history'):
        start = int(request.url.params.get('page_token', '0'))
        key = (path, request.url.params.get('key'))
        points = POINTS
        if os.environ.get('REPORT_BROWSER_EVOLVE') == '1' and 'run-browser-1' in path and key in _history_started:
            points = [*POINTS, {'step':10001, 'timestamp':1700000020001, 'value':0.0048}]
        end = min(start + 1000, len(points))
        if end == len(points):
            _history_started.add(key)
        value = {'metrics': points[start:end], 'next_page_token': str(end) if end < len(points) else None}
    elif path.endswith('/metric-samples'):
        value = {'metrics': POINTS[::100]}
    elif path.endswith('/artifacts'):
        value = {'files': [{'is_dir': False, 'path': f'images/test~field+step+{step}+timestamp+1700000000000.png'} for step in [10, 20]]}
    elif path.endswith('/artifact'):
        return httpx.Response(200, content=IMAGE.getvalue(), headers={'content-type': 'image/png'})
    elif '/compilations/' in path:
        value = {'data': {'id': path.rsplit('/', 1)[-1], 'project_id': 'p-browser', 'task_id': 't-browser', 'version_id': version, 'revision': 1, 'awf_yaml': 'name: isolated-test\n', 'document': {'schema_version': 'foundry.workflow/v1', 'nodes': [], 'edges': [], 'viewport': {'x': 0, 'y': 0, 'zoom': 1}}}}
    elif path.endswith('/details'):
        value = {'environment': {'python': '3.12'}, 'meta': {'read_state': 'ready'}}
    else:
        return httpx.Response(404)
    return httpx.Response(200, json=value)


def vis(request):
    """VIS目录样例为空，曲线和监控图像仍走Control适配器。"""
    if request.url.path.endswith('/access-contexts'):
        return httpx.Response(201, json={'context_id': 'browser-report-only', 'expires_at': time.time() + 3600})
    return httpx.Response(200, json={'items': []})


settings = Settings(studio_viewer_origin=None, data_root=DATA, control_url='https://control.test/api/v1', public_origin=ORIGIN, web_root=WEB)
app = create_app(settings, control_transport=httpx.MockTransport(control))
app.state.vis_bridge.http = httpx.AsyncClient(base_url='http://vis.test/', transport=httpx.MockTransport(vis))


class ExplicitGeometryFixture:
    """只为浏览器验证提供明确生成的四面体，不新增或模拟生产VIS几何端点。"""

    async def collect(self, actor, credentials, payload, checkpoint):
        """其他科学类型仍走真实报告目录用例，scene3d单独标明测试来源。"""
        if payload['kind'] != 'scene3d':
            return await app.state.catalog.collect(actor, credentials, payload, checkpoint)
        content = b'<VTKFile type="PolyData" version="0.1" byte_order="LittleEndian"><PolyData><Piece NumberOfPoints="4" NumberOfPolys="4"><PointData Scalars="temperature"><DataArray type="Float32" Name="temperature" format="ascii">0 1 2 3</DataArray></PointData><Points><DataArray type="Float32" NumberOfComponents="3" format="ascii">0 0 0 2 0 0 0 1 0 0 0 3</DataArray></Points><Polys><DataArray type="Int32" Name="connectivity" format="ascii">0 2 1 0 1 3 0 3 2 1 2 3</DataArray><DataArray type="Int32" Name="offsets" format="ascii">3 6 9 12</DataArray></Polys></Piece></PolyData></VTKFile>'
        # 仅检查用例显式请求时生成损坏网格，以确认离线渲染失败能定位到具体元素。
        if any(s.get('visualization_id') == 'broken-tetra' for s in payload['sources']):
            content = b'<invalid/>'
        return {'kind': 'scene3d', 'scene': {'schema': 1, 'objects': [{'id': 'generated-tetra', 'name': '生成四面体（消费者夹具）', 'file': 'tetra.vtp', 'array': 'temperature', 'range': [0, 3]}]}, 'files': [{'name': 'tetra.vtp', 'media_type': 'application/vnd.vtk.vtp', **app.state.blobs.put(content)}]}, {'provider': 'explicit-consumer-fixture', 'version_id': payload['job']['version_id'], 'sources': payload['sources'], 'run_id': payload['job']['run_id'], 'status': 'succeeded'}


app.state.snapshots.producer = ExplicitGeometryFixture()
_original_catalog = app.state.catalog._catalog


async def fixture_catalog(actor, credentials, job, source):
    """为消费者测试登记生成几何，目录及来源都明确标注夹具身份。"""
    value = await _original_catalog(actor, credentials, job, source)
    if source == 'visualizations':
        value['items'].append({'id': 'explicit-tetra', 'name': '生成四面体（消费者夹具）', 'type': 'scene3d', 'group': '明确生成的消费者夹具', 'source': {'kind': 'geometry', 'visualization_id': 'explicit-tetra', 'revision': 1}, 'read_state': 'ready'})
    return value


app.state.catalog._catalog = fixture_catalog



@app.middleware('http')
async def isolated_session(request, call_next):
    """仅测试脚本发放虚构Cookie，生产应用没有这个入口或配置。"""
    if request.url.path == '/embed/viewer.html':
        return FileResponse(WEB / 'studio-viewer.html')
    response = await call_next(request)
    response.set_cookie('foundry_control_csrf_token', 'isolated-browser-csrf', samesite='strict')
    response.set_cookie('report_test_identity', 'isolated-writer', samesite='strict')
    return response


if __name__ == '__main__':
    print('ISOLATED_TEST_DATA=' + str(DATA), flush=True)
    uvicorn.run(app, host='127.0.0.1', port=PORT, access_log=False)
