"""目录缓存不能越过实时作业鉴权；刷新和登录身份隔离通过真实HTTP边界验证。"""
import asyncio
import httpx
import pytest

from ai4e_report.adapters.control import Actor, ControlClient, Credentials
from ai4e_report.contracts import Job
from ai4e_report.infrastructure.blobs import BlobStore
from ai4e_report.infrastructure.errors import ReportError
from ai4e_report.modules.catalog import CatalogService


def test_catalog_cache_refresh_and_authentication(settings):
    """目录复用不减少鉴权，用户或登录凭据变化不能读到别人的缓存。"""
    async def scenario():
        """当前状态由外部Control HTTP响应决定，不mock业务模块。"""
        calls = {'run': 0, 'monitor': 0}

        def response(request):
            """重复目录与过期账户共享真实客户端，但保持不同权限结果。"""
            if request.url.path.endswith('/runs/run1'):
                calls['run'] += 1
                if 'expired' in request.headers['cookie']:
                    return httpx.Response(401)
                return httpx.Response(200, json={'id': 'run1', 'project_id': 'p', 'task_id': 't', 'version_id': 'v', 'status': 'running'})
            calls['monitor'] += 1
            return httpx.Response(200, json={'status': 'ready', 'jobs': [{'id': 'run1', 'version_id': 'v', 'tracking_runs': [{'id': 'm1', 'call_path': 'Train', 'metrics': [{'key': 'loss', 'value': calls['monitor']}]}]}]})

        control = ControlClient(settings, httpx.MockTransport(response))
        catalog = CatalogService(control, BlobStore(settings.data_root, settings.max_snapshot_bytes))
        actor = Actor('u', 'p', 't', True, False)
        job = Job(key='j', version_id='v', revision=1, run_id='run1')
        credentials = Credentials('user=one', 'csrf')
        first = await catalog.catalog(actor, credentials, job, 'metrics')
        assert await catalog.catalog(actor, credentials, job, 'metrics') == first
        assert calls == {'run': 2, 'monitor': 1}
        refreshed = await catalog.catalog(actor, credentials, job, 'metrics', refresh=True)
        assert refreshed['items'][0]['last_value'] == 2
        assert (await catalog.catalog(actor, Credentials('user=two', 'csrf'), job, 'metrics'))['items'][0]['last_value'] == 3
        with pytest.raises(ReportError, match='login_required'):
            await catalog.catalog(actor, Credentials('expired', 'csrf'), job, 'metrics')
        assert calls == {'run': 5, 'monitor': 3}
        await control.close()
    asyncio.run(scenario())


def test_refresh_evicts_only_matching_previews():
    """刷新监控图像不复用旧图，也不清空其他用户和作业的缓存。"""
    from ai4e_report.infrastructure.cache import CatalogCache
    cache = CatalogCache()
    scope = ('user', 'project', 'task', 'session', 'v1', 'run')
    key = (*scope, 'preview:monitor-image:loss')
    untouched = [(*scope, 'preview:metric:loss'), (*scope[:-1], 'other', key[-1]), ('other', *key[1:])]
    for item in [key, *untouched]:
        cache.write(item, {'id': 1}, 3600)
    cache.remove_previews((*scope, 'catalog:images'), 'monitor-image')
    assert cache.read(key) is None
    assert all(cache.read(item) for item in untouched)
