"""固定发布、导出修订和离线数据闭包的真实SQLite与文件测试。"""
import asyncio
import io
import json
import zipfile
from dataclasses import replace

import pytest
from ai4e_report.adapters.control import Actor
from ai4e_report.contracts import Document, Element
from ai4e_report.infrastructure.blobs import BlobStore
from ai4e_report.infrastructure.errors import ReportError
from ai4e_report.infrastructure.persistence import Database
from ai4e_report.modules.exports import ExportService
from ai4e_report.modules.reports import ReportService
from ai4e_report.modules.snapshots import SnapshotService


class NoProducer:
    """导出测试不允许偷偷读取上游数据。"""

    async def collect(self, *args):
        """只有已有快照能进入导出。"""
        raise AssertionError('导出不能重新取数')


def services(settings):
    """最小测试shell只用于冻结协议，不作为实际离线浏览器证据。"""
    web = settings.data_root / 'web'
    web.mkdir()
    (web / 'offline-shell.html').write_text('<html><head><title>Report</title></head><body><script>/* 测试用shell */</script></body></html>')
    settings = settings.model_copy(update={'web_root': web})
    database = Database(settings.data_root)
    blobs = BlobStore(settings.data_root, settings.max_snapshot_bytes)
    reports = ReportService(database, settings.max_document_bytes)
    snapshots = SnapshotService(database, blobs, reports, NoProducer())
    reports.snapshots = snapshots
    return ExportService(database, blobs, reports, snapshots, settings), reports


def test_publication_keeps_fixed_content_and_readonly_export(settings):
    """草稿改名不改变历史HTML；只读成员可导出固定修订但不能发布。"""
    async def scenario():
        """操作通过应用门面和真实落盘，读取回文件内容与ZIP清单。"""
        exports, reports = services(settings)
        actor = Actor('u', 'p', 't', True, False)
        document = Document(elements=[Element(id='text', type='text', settings={'content': {'type': 'doc', 'content': [{'type': 'paragraph', 'content': [{'type': 'text', 'text': '</script><img src=x onerror=alert(1)>'}]}]}})])
        report = reports.create(actor, '固定报告', document, 'create')
        pub = exports.publish(actor, report['id'], 1, 'publish')
        assert exports.publish(actor, report['id'], 1, 'publish')['id'] == pub['id']
        before = exports.publication_html(actor, report['id'], pub['id'])
        assert b'\\u003c/script\\u003e' in before
        reports.rename(actor, report['id'], 1, '新标题', 'rename')
        assert exports.publication_html(actor, report['id'], pub['id']) == before
        reader = replace(actor, can_edit=False)
        with pytest.raises(ReportError, match='report_read_only'):
            exports.publish(reader, report['id'], 2, 'denied')
        operation = await exports.create(reader, report['id'], 1, 'zip', 'export', pub['id'])
        await asyncio.gather(*exports.tasks.values())
        assert exports.read(reader, report['id'], operation['id'])['status'] == 'succeeded'
        format, content = exports.download(reader, report['id'], operation['id'])
        assert format == 'zip'
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            assert archive.read('report.html') == before
            assert json.loads(archive.read('report.json'))['name'] == '固定报告'
            assert 'report.html' in json.loads(archive.read('manifest.json'))
        with pytest.raises(ReportError):
            exports.download(replace(reader, task_id='other'), report['id'], operation['id'])
        await exports.close()
    asyncio.run(scenario())


@pytest.mark.parametrize('element,code', [
    (Element(id='a', type='metric-curve', settings={'operation_id': 'op_1'}), 'snapshot_operation_pending'),
    (Element(id='b', type='curve-overlay', settings={'operation_ids': {'j1': 'op_1', 'j2': 'op_2'}}), 'snapshot_operation_pending'),
    (Element(id='c', type='workflow-canvas'), 'snapshot_missing'),
    (Element(id='d', type='image'), 'snapshot_missing'),
])
def test_unfinished_data_refuses_export(settings, element, code):
    """缺少数据或展示程序时拒绝，不交付带空白占位的报告。"""
    exports, reports = services(settings)
    actor = Actor('u', 'p', 't', True, False)
    report = reports.create(actor, '进行中', Document(elements=[element]), 'r1')
    with pytest.raises(ReportError, match=code):
        exports.publish(actor, report['id'], 1, 'p1')


def test_complete_workflow_still_requires_studio_offline_bundle(settings):
    """即使科学快照成功，缺少同提交展示包仍不能导出空工作流。"""
    class Producer:
        """上游边界提供固定编译样例，快照落盘使用真实实现。"""
        async def collect(self, *args):
            """完整返回样例编译记录，不代表Studio集成验收。"""
            return {'kind': 'workflow-canvas', 'compilation': {'awf_yaml': 'name: sample'}}, {'run_id': 'run1'}

    async def scenario():
        """公开固化与保存流程建立真实成功快照，再尝试发布。"""
        exports, reports = services(settings.model_copy(update={'studio_viewer_origin': None}))
        actor = Actor('u', 'p', 't', True, False)
        snapshots = exports.snapshots
        snapshots.producer = Producer()
        report = reports.create(actor, '工作流', Document(), 'r1')
        operation = await snapshots.create(actor, None, report['id'], 's1', {'kind': 'workflow-canvas'})
        await snapshots.tasks[operation['id']]
        identity = snapshots.operation(actor, report['id'], operation['id'])['snapshot_id']
        report = reports.save(actor, report['id'], 1, Document(elements=[Element(id='workflow', type='workflow-canvas', jobs=['j1'], snapshots={'j1': identity})]), 'r2', name='工作流')
        with pytest.raises(ReportError, match='studio_offline_bundle_missing'):
            exports.publish(actor, report['id'], report['revision'], 'p1')
        await snapshots.close()
    asyncio.run(scenario())


def test_viewer_requires_clean_matching_build_metadata(settings):
    """安装清单与实际HTML不符或含未提交代码时不生成可发布文件。"""
    import hashlib
    from ai4e_report.modules.exports.freeze import freeze

    exports, reports = services(settings)
    actor = Actor('u', 'p', 't', True, False)
    web = exports.settings.web_root
    content = b'<html><head><meta name="studio-revision" content="' + b'a' * 40 + b'"></head></html>'
    (web / 'studio-viewer.html').write_bytes(content)
    report = {'id': 'r', 'revision': 1, 'name': 'fixed', 'document': Document(elements=[Element(id='flow', type='workflow-canvas', snapshots={'j': 's'})]).model_dump()}

    class FixedSnapshots:
        """仅替换快照读边界，测试导出程序闭包的清单校验。"""
        def read(self, *args):
            """返回明确的最小固定科学夹具。"""
            return {'id': 's', 'data': {'kind': 'workflow-canvas'}, 'provenance': {}}

    metadata = {'protocol': 1, 'revision': 'a' * 40, 'dirty': True, 'sha256': hashlib.sha256(content).hexdigest()}
    for wrong in [metadata, {**metadata, 'dirty': False, 'sha256': '0' * 64}]:
        (web / 'studio-viewer.json').write_text(json.dumps(wrong))
        with pytest.raises(ReportError, match='studio_bundle_invalid'):
            freeze(actor, report, FixedSnapshots(), web, 100_000)
    (web / 'studio-viewer.json').write_text(json.dumps({**metadata, 'dirty': False}))
    package, _, _ = freeze(actor, report, FixedSnapshots(), web, 100_000)
    assert package['studioBuild']['revision'] == 'a' * 40
    assert package['studioPage'] == content.decode()


def test_studio_upgrade_preserves_publication_and_skips_unused_viewer(settings):
    """同一实例跨版本发布和导出，历史下载、纯文字及权限失败均不访问 Studio。"""
    import hashlib
    import httpx

    class Producer:
        """仅模拟工作流的科学输入，持久化和发布使用真实实现。"""
        async def collect(self, *args):
            """创建一个可被发布的已完成快照。"""
            return {'kind': 'workflow-canvas', 'compilation': {'awf_yaml': 'name: sample'}}, {'run_id': 'run1'}

    calls = []
    revision = 'a' * 40

    def studio(request):
        """替换公开静态服务器，记录每次核对版本及实际下载的次数。"""
        assert request.url.host == 'studio.example' and not request.url.query
        assert not {'authorization', 'cookie', 'x-csrf-token'} & request.headers.keys()
        calls.append(request.url.path)
        if not revision:
            raise httpx.ReadTimeout('test')
        body = f'<meta name="studio-revision" content="{revision}">'.encode()
        if request.url.path == '/studio-viewer.json':
            return httpx.Response(200, json={'protocol': 1, 'revision': revision, 'dirty': False, 'sha256': hashlib.sha256(body).hexdigest()})
        assert request.url.path == '/studio-viewer.html'
        return httpx.Response(200, content=body)

    async def scenario():
        """旧发布冻结 A，升级后并发提交只生成一次新文件，断网仍可读回 A。"""
        nonlocal revision
        exports, reports = services(settings)
        exports.viewer.transport = httpx.MockTransport(studio)
        actor = Actor('u', 'p', 't', True, False)
        report_id = reports.create(actor, '工作流', Document(), 'r1')['id']
        exports.publish(actor, report_id, 1, 'text')
        snapshots = exports.snapshots
        snapshots.producer = Producer()
        operation = await snapshots.create(actor, None, report_id, 's1', {'kind': 'workflow-canvas'})
        await snapshots.tasks[operation['id']]
        identity = snapshots.operation(actor, report_id, operation['id'])['snapshot_id']
        reports.save(actor, report_id, 1, Document(elements=[Element(id='flow', type='workflow-canvas', snapshots={'j': identity})]), 'r2')
        with pytest.raises(ReportError, match='report_read_only'):
            exports.publish(replace(actor, can_edit=False), report_id, 2, 'denied')
        assert calls == []
        pub = exports.publish(actor, report_id, 2, 'original')
        original = exports.publication_html(actor, report_id, pub['id'])
        assert revision.encode() in original
        revision = 'b' * 40
        tasks = await asyncio.gather(*(exports.create(actor, report_id, 2, 'html', 'new') for _ in range(2)))
        assert tasks[0]['id'] == tasks[1]['id']
        await asyncio.gather(*exports.tasks.values())
        updated = exports.download(actor, report_id, tasks[0]['id'])[1]
        assert revision.encode() in updated and updated != original
        new_pub = exports.publish(actor, report_id, 2, 'updated')
        assert exports.publication_html(actor, report_id, new_pub['id']) == updated
        assert calls.count('/studio-viewer.html') == 2 and calls.count('/studio-viewer.json') == 4
        revision = None
        with pytest.raises(ReportError, match='studio_bundle_unavailable'):
            exports.publish(actor, report_id, 2, 'offline')
        count = len(calls)
        assert exports.publish(actor, report_id, 2, 'original') == pub
        historical = await exports.create(actor, report_id, 2, 'html', 'history', pub['id'])
        await asyncio.gather(*exports.tasks.values())
        assert exports.download(actor, report_id, historical['id'])[1] == original
        assert len(calls) == count
        await snapshots.close()
        await exports.close()

    asyncio.run(scenario())


def test_staged_viewer_follows_studio_after_upgrade(settings):
    """在线与固化共用干净构建，旧版本匹配、上游升级、损坏与断网各自验证。"""
    import hashlib
    import httpx
    from fastapi.testclient import TestClient
    from ai4e_report.service.app import create_app

    def bundle(rev):
        html = f'<meta name="studio-revision" content="{rev}">'
        return {'protocol': 1, 'revision': rev, 'dirty': False, 'sha256': hashlib.sha256(html.encode()).hexdigest()}, html

    old, local, new = ('a' * 40, 'b' * 40, 'c' * 40)
    web = settings.data_root / 'web'
    web.mkdir()
    build, page = bundle(local)
    (web / 'studio-viewer.json').write_text(json.dumps(build))
    (web / 'studio-viewer.html').write_text(page)
    revision = old

    def studio(request):
        assert 'cookie' not in request.headers
        if not revision:
            raise httpx.ConnectError('offline')
        manifest, html = bundle(revision)
        if request.url.path == '/studio-viewer.json':
            return httpx.Response(200, json=manifest)
        assert revision == new
        return httpx.Response(200, text=html)

    app = create_app(settings.model_copy(update={'web_root': web, 'studio_viewer_replaces_revision': old}))
    viewer = app.state.exports.viewer
    viewer.transport = httpx.MockTransport(studio)
    path = '/report/api/studio-viewer.html'
    with TestClient(app) as client:
        assert client.get(path + '?online=1').text == client.get(path).text == page == viewer.load()[1]
        (web / 'studio-viewer.html').write_text('broken')
        assert client.get(path).status_code == 503
        revision = new
        redirected = client.get(path + '?online=1', follow_redirects=False)
        assert redirected.status_code == 307 and redirected.headers['location'] == '/embed/viewer.html'
        assert client.get(path).text == bundle(new)[1] == viewer.load()[1]
        revision = None
        assert client.get(path).status_code == 503


def test_default_online_viewer_uses_studio(client):
    """常规部署保留在线入口。"""
    response = client.get('/report/api/studio-viewer.html', follow_redirects=False)
    assert response.status_code == 307 and response.headers['location'] == '/embed/viewer.html'


def test_retry_uses_original_frozen_content(settings,monkeypatch):
    async def scenario():
        service,reports=services(settings)
        actor=Actor('u','p','t',True,False)
        rid=reports.create(actor,'冻结版本',Document(),'create')['id']
        async def fail(*args):
            raise ReportError('renderer_unavailable','暂不可用',503)
        monkeypatch.setattr('ai4e_report.modules.exports.render.render',fail)
        old=await service.create(actor,rid,1,'pdf','first')
        await asyncio.gather(*service.tasks.values())
        assert service.read(actor,rid,old['id'])['status']=='failed'
        reports.rename(actor,rid,1,'新稿','rename')
        async def succeed(fmt,package,markup):
            assert package['name']=='冻结版本'
            return b'%PDF-test'
        monkeypatch.setattr('ai4e_report.modules.exports.render.render',succeed)
        attempt=await service.create(actor,rid,1,'pdf','again',retry_of=old['id'])
        await asyncio.gather(*service.tasks.values())
        assert service.download(actor,rid,attempt['id'])==('pdf',b'%PDF-test')
        assert (await service.create(actor,rid,1,'pdf','again',retry_of=old['id']))['id']==attempt['id']
        with pytest.raises(ReportError,match='export_already_retried'):
            await service.create(actor,rid,1,'pdf','other',retry_of=old['id'])
        with pytest.raises(ReportError,match='invalid_retry'):
            await service.create(actor,rid,1,'pdf','new',retry_of=attempt['id'])
    asyncio.run(scenario())
