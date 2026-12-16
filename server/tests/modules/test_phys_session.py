"""真实独立 Trame 进程的连接、命令和隔离验收。"""
from pathlib import Path
from ai4e_viz.service.session_worker import run as session_worker
import httpx
import vtk
from ai4e_viz.modules.visPhysField import Sessions, default_spec
from ai4e_viz.modules.dataAssets import source_fingerprint


def test_close_waits_for_real_inflight_command_without_eof(monkeypatch):
    """真实worker命令与关闭并发时，关闭等待当前IPC完成，迟到命令明确缺会话。"""
    from concurrent.futures import ThreadPoolExecutor,TimeoutError
    from threading import Event
    import pytest
    manager = Sessions(worker=session_worker)
    session = manager.create({'context_id':'ctx','bindings':[]},default_spec([]))['session_id']
    item = manager.get(session,'ctx'); entered = Event(); release = Event()
    original = item['channel'].call

    def blocked(body):
        """在真实IPC开始前用屏障稳定复现关闭与在途命令的重叠。"""
        entered.set(); assert release.wait(5)
        return original(body)

    monkeypatch.setattr(item['channel'],'call',blocked)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            command = pool.submit(manager.command,session,'ctx',{'operation':'snapshot'})
            assert entered.wait(5)
            closing = pool.submit(manager.close,session,'ctx')
            with pytest.raises(TimeoutError):
                closing.result(timeout=.1)
            assert item['process'].is_alive() and session not in manager.items
            release.set()
            assert command.result(timeout=5)['spec']['sources'] == []
            assert closing.result(timeout=5)['status'] == 'closed'
        assert not item['process'].is_alive()
        with pytest.raises(KeyError):
            manager.command(session,'ctx',{'operation':'snapshot'})
    finally:
        release.set(); manager.shutdown()


def test_two_sessions_and_invalid_apply(tmp_path):
    path = tmp_path/'grid.vti'
    grid = vtk.vtkImageData()
    grid.SetDimensions(4,4,4)
    field = vtk.vtkDoubleArray()
    field.SetName('pressure')
    for i in range(64):
        field.InsertNextValue(i)
    grid.GetPointData().AddArray(field)
    writer = vtk.vtkXMLImageDataWriter()
    writer.SetInputData(grid)
    writer.SetFileName(str(path))
    writer.Write()
    ref = {'asset_id':'a', 'revision':source_fingerprint(path)}
    context = {'context_id':'ctx','bindings':[{'ref':ref,'path':str(path)}]}
    spec = default_spec([{'id':'s','ref':ref}])
    manager = Sessions(worker=session_worker, maximum=2)
    try:
        one = manager.create(context, spec)
        two = manager.create(context, spec)
        first = manager.get(one['session_id'], 'ctx')
        second = manager.get(two['session_id'], 'ctx')
        assert first['process'].pid != second['process'].pid
        assert httpx.get(f"http://127.0.0.1:{first['port']}", follow_redirects=True).status_code == 200
        changed = manager.command(one['session_id'], 'ctx', {'operation':'camera','direction':'+x'})
        independent = manager.command(two['session_id'], 'ctx', {'operation':'snapshot'})
        assert changed['spec']['views'][0]['camera'] != independent['spec']['views'][0]['camera']
        # 隐藏保持会话；模拟超过回收阈值后心跳更新，再执行清理。
        assert manager.command(one['session_id'], 'ctx', {'operation':'visibility','visible':False}) == {'visible':False}
        first['last_seen'] -= manager.ttl + 1
        manager.get(one['session_id'], 'ctx')
        manager.reap()
        assert one['session_id'] in manager.items
        manager.command(one['session_id'], 'ctx', {'operation':'visibility','visible':True})
        assert manager.command(one['session_id'], 'ctx', {'operation':'snapshot'})['spec']['views'] == changed['spec']['views']
        import pytest
        with pytest.raises(ValueError, match='capacity'):
            manager.create(context, spec)
        bad = {**spec, 'views':[{'id':0}, {'id':1}, {'id':2}]}
        with pytest.raises(ValueError, match='layout_views_mismatch'):
            manager.command(one['session_id'], 'ctx', {'operation':'apply', 'spec':bad})
        assert manager.command(one['session_id'], 'ctx', {'operation':'snapshot'})['spec']['views'] == changed['spec']['views']
    finally:
        manager.shutdown()
    assert manager.items == {}


def test_idle_session_yields_capacity(tmp_path):
    path = tmp_path/'grid.vti'
    grid = vtk.vtkImageData()
    grid.SetDimensions(3,3,3)
    writer = vtk.vtkXMLImageDataWriter()
    writer.SetInputData(grid)
    writer.SetFileName(str(path))
    writer.Write()
    ref = {'asset_id':'a', 'revision':source_fingerprint(path)}
    context = {'context_id':'ctx','bindings':[{'ref':ref,'path':str(path)}]}
    spec = default_spec([{'id':'s','ref':ref}])
    manager = Sessions(worker=session_worker, maximum=1, idle=0)
    try:
        one = manager.create(context, spec)
        manager.items[one['session_id']]['last_seen'] -= 1
        two = manager.create(context, spec)
        assert one['session_id'] not in manager.items
        assert two['session_id'] in manager.items
        assert httpx.get(f"http://127.0.0.1:{manager.items[two['session_id']]['port']}", follow_redirects=True).status_code == 200
    finally:
        manager.shutdown()
    assert manager.items == {}


def test_real_worker_death_is_reported_and_releases_capacity():
    """真实worker被终止后命令明确报告丢失，回收旧身份并允许同容量新建。"""
    import pytest
    manager = Sessions(worker=session_worker, maximum=1)
    context = {'context_id':'death-context','bindings':[]}
    try:
        identity = manager.create(context,default_spec([]))['session_id']
        item = manager.get(identity,context['context_id'])
        item['process'].terminate(); item['process'].join(timeout=5)
        assert not item['process'].is_alive()
        with pytest.raises(ValueError,match='^phys_session_lost$'):
            manager.command(identity,context['context_id'],{'operation':'snapshot'})
        assert identity not in manager.items and item['channel'].connection.closed
        replacement = manager.create(context,default_spec([]))['session_id']
        assert replacement != identity
        assert manager.command(replacement,context['context_id'],{'operation':'snapshot'})['spec']['sources'] == []
    finally:
        manager.shutdown()


def test_worker_initialization_error_never_publishes_session():
    """真实worker初始化配置失败时不发布ready、不占容量，随后有效配置仍可新建。"""
    import multiprocessing
    import pytest
    manager = Sessions(worker=session_worker,maximum=1)
    context = {'context_id':'start-failure-context','bindings':[]}
    children_before = {process.pid for process in multiprocessing.active_children()}
    spec = default_spec([]); spec['views'] = [{'id':0},{'id':1},{'id':2}]
    try:
        with pytest.raises(ValueError,match='layout_views_mismatch'):
            manager.create(context,spec)
        assert manager.items == {}
        assert {process.pid for process in multiprocessing.active_children()} == children_before
        created = manager.create(context,default_spec([])); identity = created['session_id']
        snapshot = manager.command(identity,context['context_id'],{'operation':'snapshot'})
        assert snapshot['spec'] == created['snapshot']['spec']
        assert [view['id'] for view in snapshot['spec']['views']] == [0]
        assert snapshot['spec']['sources'] == []
    finally:
        manager.shutdown()


def test_expired_real_worker_is_reaped_without_heartbeat(monkeypatch):
    """推进管理器单调时钟跨越TTL且不续租，真实进程与IPC被回收，旧身份不可调用。"""
    import pytest
    from ai4e_viz.modules.visSession import registry as session_module
    manager = Sessions(worker=session_worker,ttl=2)
    context = {'context_id':'ttl-context','bindings':[]}
    try:
        identity = manager.create(context,default_spec([]))['session_id']
        item = manager.get(identity,context['context_id'])
        expiry = item['last_seen']+manager.ttl+.01
        with monkeypatch.context() as clock:
            clock.setattr(session_module.time,'monotonic',lambda:expiry)
            manager.reap()
        assert identity not in manager.items
        assert not item['process'].is_alive() and item['channel'].connection.closed
        with pytest.raises(KeyError):
            manager.command(identity,context['context_id'],{'operation':'snapshot'})
    finally:
        manager.shutdown()


def test_session_links_views_without_coordinate_space(tmp_path):
    """会话里两个来源开联动，不必声明共同坐标空间。"""
    from ai4e_viz.modules.visTaskManage import balanced_layout

    path = tmp_path / "grid.vti"
    grid = vtk.vtkImageData()
    grid.SetDimensions(3, 3, 3)
    writer = vtk.vtkXMLImageDataWriter()
    writer.SetInputData(grid)
    writer.SetFileName(str(path))
    writer.Write()
    ref = {"asset_id": "a", "revision": source_fingerprint(path)}
    other = {**ref, "asset_id": "b"}
    context = {
        "context_id": "ctx",
        "bindings": [{"ref": ref, "path": str(path)}, {"ref": other, "path": str(path)}],
    }
    spec = default_spec([{"id": "a", "ref": ref}, {"id": "b", "ref": other}])
    spec["views"] = [{"id": 0}, {"id": 1}]
    spec["layout"] = balanced_layout([0, 1])
    spec["layers"][1]["view"] = 1
    manager = Sessions(worker=session_worker, maximum=1)
    try:
        session = manager.create(context, spec)
        linked = manager.command(
            session["session_id"], "ctx", {"operation": "link_views", "views": [0, 1]}
        )
        assert linked["spec"]["link_groups"][0]["views"] == [0, 1]
        assert linked["camera_link_notice"] == ""
    finally:
        manager.shutdown()
    assert manager.items == {}


def test_prepared_worker_is_empty_single_use_and_cancelable():
    from ai4e_viz.service.session_worker import prepare
    from ai4e_viz.modules.visSession import SessionRegistry
    registry = SessionRegistry(worker=session_worker, prepare_worker=prepare, maximum=1)
    ctx = {"context_id": "test", "bindings": []}
    try:
        registry.prepare_next_worker()
        spare = registry._spare[0]
        registry.prepare_next_worker()
        assert registry._spare[0] is spare and not registry.items
        sid = registry.create(ctx, default_spec([]))["session_id"]
        assert registry._spare is None and registry.get(sid, "test")["process"] is spare
        registry._discard_spare(spare)
        assert registry.command(sid, "test", {"operation": "snapshot"})["spec"]["sources"] == []
        registry.prepare_next_worker()
        assert registry._spare is None
        registry.close(sid, "test")
        assert not spare.is_alive()
        registry.prepare_next_worker()
        unused = registry._spare[0]
        registry._discard_spare(unused)
        assert not unused.is_alive() and registry._spare is None
        registry.prepare_next_worker()
        last = registry._spare[0]
    finally:
        registry.shutdown()
    assert not last.is_alive()
    registry.prepare_next_worker()
    assert registry._spare is None


def test_standby_replenishes_without_reusing_session_data():
    """验证真实 worker 仅消费一次、容量封顶、初始状态一致和退出回收。"""
    from ai4e_viz.service.session_worker import prepare
    from ai4e_viz.modules.visSession import SessionRegistry
    registry = SessionRegistry(worker=session_worker, prepare_worker=prepare, maximum=2)
    try:
        registry.enable_standby()
        first = registry._spare[0]
        assert not registry.items
        result = registry.create({'context_id': 'one', 'bindings': []}, default_spec([]), client_source='studio')
        assert registry.get(result['session_id'], 'one')['process'] is first
        state = registry.command(result['session_id'], 'one', {'operation': 'session_state'})
        assert {**result['initial_state'], 'snapshot': result['snapshot']} == state
        second = registry._spare[0]
        assert first is not second
        next_session = registry.create({'context_id': 'two', 'bindings': []}, default_spec([]))
        assert registry.get(next_session['session_id'], 'two')['process'] is second
        assert registry._spare is None
        registry.close(result['session_id'], 'one')
        third = registry._spare[0]
        assert third not in (first, second)
    finally:
        registry.shutdown()
    assert not any(process.is_alive() for process in (first, second, third))
