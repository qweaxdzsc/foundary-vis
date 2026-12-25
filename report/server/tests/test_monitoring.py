"""真实HTTP协议适配与分页检查点测试，不冒充真实MLflow运行。"""
import asyncio
import copy

import httpx
import pytest

from ai4e_report.adapters.control import Actor, ControlClient, Credentials
from ai4e_report.adapters.control.monitoring import ControlMonitoring
from ai4e_report.contracts import Job, SourceRef
from ai4e_report.infrastructure.errors import ReportError


class MemoryCheckpoint:
    """单独测试监控算法，快照文件持久化在其他用例中覆盖。"""

    def __init__(self):
        """每个场景保留独立页状态。"""
        self.values = {}

    def load(self, key):
        """模拟从已提交检查点恢复副本。"""
        return copy.deepcopy(self.values.get(key))

    def save(self, key, state, *, progress):
        """保留原始页顺序，包括重复步号。"""
        self.values[key] = copy.deepcopy(state)


def test_all_20001_points_and_duplicate_steps_are_retained(settings):
    """只用任务级目录，完整取21页，重复步号不合并。"""
    async def scenario():
        """HTTP替身明确记录每个实际查询路径和游标。"""
        pages = []
        original = [{'key': 'train/loss', 'step': index // 2, 'timestamp': index, 'value': 1 / (index + 1)} for index in range(20001)]

        def respond(request):
            """103记录的最后一条包含训练，模拟作业级截断风险。"""
            if request.url.path.endswith('/monitoring'):
                assert '/runs/' not in request.url.path
                records = [{'id': f'r{i}', 'name': f'other{i}', 'attempt': 1, 'metrics': []} for i in range(102)]
                records.append({'id': 'training', 'name': 'Train', 'call_path': 'Train', 'attempt': 1, 'metrics': [original[-1]], 'tags': []})
                return httpx.Response(200, json={'status': 'ready', 'jobs': [{'id': 'run1', 'version_id': 'v1', 'tracking_runs': records}], 'truncated': False})
            start = int(request.url.params.get('page_token', '0'))
            pages.append(start)
            end = min(start + 1000, len(original))
            return httpx.Response(200, json={'metrics': original[start:end], 'next_page_token': str(end) if end < len(original) else None})

        client = ControlClient(settings, httpx.MockTransport(respond))
        monitor = ControlMonitoring(client)
        actor, job = Actor('u1', 'p1', 't1', True, False), Job(key='j1', version_id='v1', revision=1, run_id='run1')
        catalog = await monitor.catalog(actor, job, Credentials('cookie', 'csrf'))
        assert [item['name'] for item in catalog['items']] == ['train/loss']
        result = await monitor.history(actor, job, SourceRef(kind='metric', call_path='Train', key='train/loss'), Credentials('cookie', 'csrf'), MemoryCheckpoint())
        assert result['points'] == original
        assert len(pages) == 21
        assert len({point['step'] for point in result['points']}) < len(result['points'])
        await client.close()
    asyncio.run(scenario())


def test_repeating_page_token_does_not_claim_complete(settings):
    """游标循环时明确失败，不返回部分曲线当完整曲线。"""
    async def scenario():
        """只替换已验证的逻辑记录定位，分页仍经真实客户端。"""
        client = ControlClient(settings, httpx.MockTransport(lambda request: httpx.Response(200, json={'metrics': [], 'next_page_token': 'same'})))
        monitor = ControlMonitoring(client)

        async def resolve(*args):
            """此场景专注异常游标，记录身份固定。"""
            return {'id': 'training'}

        monitor.resolve = resolve
        with pytest.raises(ReportError, match='monitor_cursor_loop'):
            await monitor.history(Actor('u', 'p', 't', True, False), Job(key='j', version_id='v', revision=1, run_id='run'), SourceRef(kind='metric', key='loss'), Credentials('cookie', 'csrf'), MemoryCheckpoint())
        await client.close()
    asyncio.run(scenario())


def test_refresh_keeps_metric_and_image_case(settings):
    """两个工况同名指标和图像分别刷新，缺少工况且有歧义的旧引用不能自动改选。"""
    from ai4e_report.adapters.control.images import MonitorImages

    async def scenario():
        """同一步骤中 A 重试一次，B 始终只对应自己的记录。"""
        records = [{'id': case + str(attempt), 'case': case, 'attempt': attempt,
                    'call_path': 'Train', 'metrics': [{'key': 'loss', 'value': attempt}]}
                   for case, attempt in [('A', 1), ('B', 1), ('A', 2)]]

        def respond(request):
            """目录和图像均返回同名素材。"""
            if request.url.path.endswith('/monitoring'):
                return httpx.Response(200, json={'status': 'ready', 'jobs': [
                    {'id': 'run', 'version_id': 'v', 'tracking_runs': records}]})
            assert request.url.path.endswith('/artifacts')
            return httpx.Response(200, json={'files': [{'path': 'images/u+step+1+timestamp+1000.png'}]})

        client = ControlClient(settings, httpx.MockTransport(respond))
        monitor = ControlMonitoring(client)
        actor, job = Actor('u', 'p', 't', True, False), Job(key='j', version_id='v', revision=1, run_id='run')
        credentials = Credentials('cookie', 'csrf')
        for adapter in (monitor, MonitorImages(monitor, None)):
            items = (await adapter.catalog(actor, job, credentials))['items']
            assert len({item['id'] for item in items}) == 2
            for item in items:
                source = SourceRef.model_validate(item['source'])
                record = await monitor.resolve(actor, job, source, credentials)
                assert record['id'] == {'A': 'A2', 'B': 'B1'}[source.case]
                with pytest.raises(ReportError, match='ambiguous_monitor_source'):
                    await monitor.resolve(actor, job, source.model_copy(update={'case': None}), credentials)
        await client.close()
    asyncio.run(scenario())


def test_cae_batch_survives_later_case_records():
    """Control 同一路径的批次包含全部工况，最后启动的子工况不能覆盖它。"""
    def record(role, start, attempt=1):
        """模拟 CAE 任务级监控目录中没有独立 case 字段的记录。"""
        return {'call_path': 'Execute_CAE', 'attempt': attempt, 'start_time': start,
                'tags': [{'key': 'awf.runtime.cae_role', 'value': role}]}

    batch = record('batch', 0)
    cases = [record('case', i) for i in range(2, 102)]
    key = ('Execute_CAE', None)
    for records in ([batch, *cases], [*cases, batch]):
        assert ControlMonitoring.latest_records(records, prefer_batch=True)[key] == batch
        assert ControlMonitoring.latest_records(records)[key] == cases[-1]
    retry = record('batch', 103, 2)
    assert ControlMonitoring.latest_records([batch, retry, *cases], prefer_batch=True)[key] == retry
