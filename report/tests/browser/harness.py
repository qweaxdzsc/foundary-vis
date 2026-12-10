"""隔离浏览器验收：Report使用真实SQLite和固化流程，外部服务为明确测试样例。"""
import io
from pathlib import Path
import tempfile
import time

import httpx
from PIL import Image
import uvicorn

from ai4e_report.infrastructure.config import Settings
from ai4e_report.service.app import create_app

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(tempfile.mkdtemp(prefix='foundry-report-browser-'))
ORIGIN = 'http://127.0.0.1:28094'
IMAGE = io.BytesIO()
Image.new('RGB', (320, 180), '#256ad2').save(IMAGE, format='PNG')
POINTS = [{'step': index // 2, 'timestamp': 1700000000000 + index, 'value': 1 / (1 + index / 100)} for index in range(20001)]
RUN = {'id': 'run-browser', 'project_id': 'p-browser', 'task_id': 't-browser', 'version_id': 'v-browser', 'revision': 1, 'compilation_id': 'cmp-browser', 'status': 'succeeded', 'created_at': '2026-12-10T00:00:00Z', 'submitted_at': '2026-12-10T00:00:00Z', 'duration_seconds': 120, 'steps': [{'step_id': 'Train', 'status': 'succeeded'}]}
RECORD = {'id': 'tracking-browser', 'name': 'Train', 'call_path': 'Train', 'attempt': 1, 'metrics': [{'key': 'train/loss', **POINTS[-1]}], 'tags': []}


def control(request):
    """只模拟现行Control响应，不连接真实账户、任务或训练。"""
    path = request.url.path
    if path.endswith('/account/profile'):
        value = {'data': {'id': 'browser-writer'}}
    elif path.endswith('/projects/p-browser'):
        value = {'data': {'id': 'p-browser', 'workspace_id': 'browser-team', 'capabilities': {'view': {'allowed': True}}}}
    elif path.endswith('/tasks/t-browser'):
        value = {'data': {'project_id': 'p-browser', 'task_id': 't-browser', 'capabilities': {'view': {'allowed': True}, 'edit': {'allowed': True}}}}
    elif path.endswith('/versions'):
        value = {'data': [{'project_id': 'p-browser', 'task_id': 't-browser', 'version_id': 'v-browser', 'revision': 1, 'name': '隔离测试版本'}]}
    elif path.endswith('/runs'):
        value = {'data': [RUN]}
    elif path.endswith('/runs/run-browser'):
        value = {'data': RUN}
    elif path.endswith('/monitoring'):
        value = {'status': 'ready', 'jobs': [{'id': RUN['id'], 'version_id': RUN['version_id'], 'tracking_runs': [RECORD]}], 'truncated': False}
    elif path.endswith('/metric-history'):
        start = int(request.url.params.get('page_token', '0')); end = min(start + 1000, len(POINTS))
        value = {'metrics': POINTS[start:end], 'next_page_token': str(end) if end < len(POINTS) else None}
    elif path.endswith('/metric-samples'):
        value = {'metrics': POINTS[::100]}
    elif path.endswith('/artifacts'):
        value = {'files': [{'is_dir': False, 'path': f'images/test~field+step+{step}+timestamp+1700000000000.png'} for step in [10, 20]]}
    elif path.endswith('/artifact'):
        return httpx.Response(200, content=IMAGE.getvalue(), headers={'content-type': 'image/png'})
    elif '/compilations/' in path:
        value = {'data': {'id': 'cmp-browser', 'project_id': 'p-browser', 'task_id': 't-browser', 'version_id': 'v-browser', 'revision': 1, 'awf_yaml': 'name: isolated-test\n', 'workflow': {'nodes': [], 'edges': []}}}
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


settings = Settings(data_root=DATA, control_url='https://control.test/api/v1', public_origin=ORIGIN, web_root=ROOT / 'web/dist')
app = create_app(settings, control_transport=httpx.MockTransport(control))
app.state.vis_bridge.http = httpx.AsyncClient(base_url='http://vis.test/', transport=httpx.MockTransport(vis))


@app.middleware('http')
async def isolated_session(request, call_next):
    """仅测试脚本发放虚构Cookie，生产应用没有这个入口或配置。"""
    response = await call_next(request)
    response.set_cookie('foundry_control_csrf_token', 'isolated-browser-csrf', samesite='strict')
    response.set_cookie('report_test_identity', 'isolated-writer', samesite='strict')
    return response


if __name__ == '__main__':
    print('ISOLATED_TEST_DATA=' + str(DATA), flush=True)
    uvicorn.run(app, host='127.0.0.1', port=28094, access_log=False)
