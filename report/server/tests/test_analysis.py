"""报告工具契约、真实 HTTP 鉴权、原子写回及固定快照过滤。"""

import json
from time import sleep

import pytest

ROOT = "/report/api/projects/p1/tasks/t1/reports"


def create(client, writer, key="one"):
    """报告初始只有已加载作业。"""
    res = client.post(
        ROOT,
        headers=writer,
        json={
            "request_id": key,
            "document": {"jobs": [{"key": "a", "version_id": "v1", "run_id": "run_1", "revision": 1}]},
        },
    )
    return ROOT + "/" + res.json()["id"]


def rpc(client, headers, url, name, **args):
    """使用工具实际传输协议并保留错误码。"""
    res = client.post(
        url + "/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {"name": "report." + name, "arguments": args},
        },
    )
    assert res.status_code == 200, res.text
    obj = res.json()
    if "error" in obj:
        return obj["error"]
    return json.loads(obj["result"]["content"][0]["text"])


@pytest.fixture
def fixed(client, writer):
    """只替换作业生产器。实际执行快照事务、工具读写和授权。"""

    class Fake:
        """提供两条长度和单位一致的历史。"""

        async def collect(self, actor, credentials, payload, checkpoint):
            """保留零值以检查对数轴。"""
            return {
                "kind": "metric-curve",
                "series": [
                    {"key": key, "points": [{"step": 1, "value": 3}, {"step": 2, "value": i}]}
                    for i, key in enumerate(("loss", "test"))
                ],
            }, {"version_id": "v1", "run_id": "run_1", "sources": payload["sources"]}

    client.app.state.snapshots.producer = Fake()
    url = create(client, writer)
    r = client.post(
        url + "/snapshots",
        headers=writer,
        json={
            "kind": "metric-curve",
            "request_id": "collect",
            "job": {"key": "a", "version_id": "v1", "run_id": "run_1", "revision": 1},
            "sources": [{"kind": "metric", "key": k, "call_path": "Train"} for k in ["loss", "test"]],
        },
    )
    oid = r.json()["id"]
    for _ in range(50):
        v = rpc(client, writer, url, "query", operation_id=oid)
        if v.get("status") == "succeeded":
            return url, {"op": "chart.add", "data_ref": v["data_ref"], "preset": "line", "title": "训练"}
        sleep(0.02)
    pytest.fail(str(v))


def test_tools_auth_and_scope(client, writer, fixed):
    """无会话、只读、跨报告引用和伪造数据都不能修改。"""
    url, add = fixed
    payload = {"jsonrpc": "2.0", "method": "tools/list", "id": 1}
    assert client.post(url + "/mcp", json=payload).status_code == 401
    assert (
        client.post(url + "/mcp", headers={**writer, "x-csrf-token": "wrong"}, json=payload).status_code == 403
    )
    result = client.post(url + "/mcp", headers=writer, json=payload).json()["result"]
    assert len(result["tools"]) == 5
    reader = {**writer, "cookie": writer["cookie"].replace("writer", "reader")}
    args = {"request_id": "op", "expected_revision": 1, "operations": [add]}
    assert not rpc(client, reader, url, "discover")["editable"]
    assert "code" in rpc(client, reader, url, "apply", **args)
    assert rpc(client, writer, create(client, writer, "two"), "apply", **args)["code"] == "operation_not_found"
    assert rpc(client, writer, url, "apply", **{**args, "operations": [{**add, "data": [3]}]})["code"] == -32602
    assert client.get(url, headers=writer).json()["revision"] == 1


def test_atomic_chart_edit_and_replay(client, writer, fixed):
    """批次只写一次，修订、请求重放和局部编辑保持原快照及坐标。"""
    url, add = fixed
    args = {"request_id": "op", "expected_revision": 1, "operations": [add, {**add, "preset": "area"}]}
    assert rpc(client, writer, url, "apply", dry_run=True, **args)["valid"]
    assert client.get(url, headers=writer).json()["revision"] == 1
    saved = rpc(client, writer, url, "apply", **args)
    assert saved["revision"] == 2 and len(saved["added"]) == 2
    first, second = saved["added"]
    assert rpc(client, writer, url, "apply", **{**args, "request_id": "stale"})["code"] == "revision_conflict"
    assert rpc(client, writer, url, "apply", **{**args, "operations": [add]})["code"] == "request_id_reused"
    updated = rpc(
        client,
        writer,
        url,
        "apply",
        request_id="patch",
        expected_revision=2,
        operations=[
            {"op": "chart.update", "id": first, "set": {"step_range": [2, 2], "metrics": ["test"]}},
            {"op": "element.remove", "id": second},
        ],
    )
    assert updated["revision"] == 3
    assert rpc(client, writer, url, "apply", **args) == saved
    (el,) = client.get(url, headers=writer).json()["document"]["elements"]
    assert el["layout"]["w"] == 12 and el["settings"]["step_range"] == [2, 2]
    assert el["settings"]["title"] == "训练" and el["snapshots"]["a"]
    ds = rpc(client, writer, url, "discover")["datasets"][0]
    stats = rpc(client, writer, url, "query", data_ref=ds["ref"], metrics=["loss"], step_range=[2, 2])
    assert stats["results"][0]["series"][0]["min"] == [2, 0]
    assert not rpc(client, writer, url, "inspect")["issues"]


@pytest.mark.parametrize(
    "patch,code",
    [
        ({"metrics": ["missing"]}, "unknown_metric"),
        ({"step_range": [5, 9]}, "empty_series"),
        ({"y": "log"}, "nonpositive_log"),
        ({"preset": "radar"}, "series_count"),
        ({"layout": {"place": "at", "y": 0}}, "layout_overlap"),
        ({"preset": "bad"}, -32602),
    ],
)
def test_no_partial_writes(client, writer, fixed, patch, code):
    """非法第二步不能保留第一张图。"""
    url, add = fixed
    res = rpc(
        client, writer, url, "apply", request_id="bad", expected_revision=1, operations=[add, {**add, **patch}]
    )
    assert res["code"] == code
    assert not client.get(url, headers=writer).json()["document"]["elements"]


def test_element_view_inherited_and_reset(client, writer, fixed):
    """引用筛选后的图表不能静默扩大统计范围；显式要求时可回到原快照。"""
    url, add = fixed
    saved = rpc(
        client,
        writer,
        url,
        "apply",
        request_id="filtered",
        expected_revision=1,
        operations=[{**add, "metrics": ["test"], "step_range": [2, 2]}],
    )
    ref = "element:" + saved["added"][0]
    clone = {**add, "data_ref": ref}
    rpc(
        client,
        writer,
        url,
        "apply",
        request_id="derive",
        expected_revision=2,
        operations=[clone, {**clone, "metrics": None, "step_range": None}],
    )
    original, derived, reset = client.get(url, headers=writer).json()["document"]["elements"]
    assert derived["settings"]["metrics"] == ["test"] and derived["settings"]["step_range"] == [2, 2]
    assert "metrics" not in reset["settings"] and "step_range" not in reset["settings"]
    assert original["snapshots"] == derived["snapshots"] == reset["snapshots"]
    view = rpc(client, writer, url, "query", data_ref=ref)
    assert [(s["field"], s["count"]) for s in view["results"][0]["series"]] == [("test", 1)]
    raw = rpc(client, writer, url, "query", data_ref=ref, scope="snapshot")
    assert [s["count"] for s in raw["results"][0]["series"]] == [2, 2]
    assert (
        rpc(client, writer, url, "query", data_ref=ref, step_range=None)["results"][0]["series"][0]["count"]
        == 2
    )


def test_inspect_existing_invalid_chart(client, writer, fixed):
    """旧版编辑器写入的无效图形也应被检查发现。"""
    url, add = fixed
    rpc(client, writer, url, "apply", request_id="init", expected_revision=1, operations=[add])
    document = client.get(url, headers=writer).json()["document"]
    chart = document["elements"][0]
    chart["settings"]["preset"] = "radar"
    response = client.put(
        url + "/draft",
        headers=writer,
        json={"document": document, "expected_revision": 2, "request_id": "legacy", "name": "历史图表"},
    )
    assert response.status_code == 200, response.text
    assert rpc(client, writer, url, "inspect")["issues"] == [{"code": "series_count", "id": chart["id"]}]


def test_metric_case_and_tabular_selection():
    """历史同名工况不混用，非表格从绘图目录排除。"""
    from ai4e_report.modules.analysis.data import chart_item, number, series

    history = {
        "kind": "metric-curve",
        "series": [
            {"key": "loss", "call_path": "Train", "case": case, "points": [{"step": 1, "value": i}]}
            for i, case in enumerate(("A", "B"))
        ],
    }
    assert list(series(history, {"metrics": ["loss · Train · B"]})) == [("loss · Train · B", None, [(1, 1)])]
    assert len(list(series(history, {"metrics": ["loss"]}))) == 2
    assert not chart_item({"type": "table", "source": {"path": "metrics.JSON"}})
    assert number("1_000") is None and number("1e-5") == 1e-5


def test_analysis_suggestion_is_dry_and_respects_scope(client, writer, fixed):
    """建议默认试算，显式全快照查询不能再隐式套用元素的区间。"""
    url, add = fixed
    res = rpc(
        client,
        writer,
        url,
        "apply",
        expected_revision=1,
        request_id="view",
        operations=[{**add, "step_range": [2, 2], "metrics": ["test"]}],
    )
    ref = "element:" + res["added"][0]
    query = rpc(client, writer, url, "query", data_ref=ref, scope="snapshot", suggest=True)
    proposal = query["suggestion"]["apply"]
    assert proposal["dry_run"] and proposal["operations"][0]["step_range"] is None
    assert rpc(client, writer, url, "apply", **proposal)["valid"]
    assert client.get(url, headers=writer).json()["revision"] == 2
    assert rpc(client, writer, url, "query", data_ref=ref, compare_refs=[ref])["code"] == "invalid_jobs"
    saved = rpc(client, writer, url, "apply", **{**proposal, "dry_run": False})
    assert saved["revision"] == 3
    latest = rpc(client, writer, url, "query", data_ref="element:" + saved["added"][0])
    assert [s["count"] for s in latest["results"][0]["series"]] == [2, 2]


def test_plan_matches_experiment_step_bounds_and_dense_layout():
    """实际步号有间隔且重复，推荐与界面均保留最后四分之一的不同步号。"""
    from ai4e_report.contracts.document import Document
    from ai4e_report.modules.analysis.recommendations import suggest

    rows = [(i * 2, (i + 1) / 1000) for i in range(200)] + [(398, 0.15)]
    part = ("loss", None, rows)
    plan = suggest(Document(), 4, "element:a", {}, [part] * 4, ["element:b"])
    ops = plan["apply"]["operations"]
    assert plan["axis"] == "log" and plan["step_count"] == 200
    assert ops[1]["step_range"] == [300, 398]
    assert [op["layout"]["y"] for op in ops] == [0, 11, 21]
    assert all(op["layout"]["w"] == 12 and op["compare_refs"] == ["element:b"] for op in ops)
    view = suggest(Document(), 4, "element:a", {}, [part, ("loss", None, [(1, 0)])], [])
    assert view["axis"] == "linear" and len(view["apply"]["operations"]) == 1
    mixed = suggest(Document(), 4, "element:a", {}, [("a", "s", rows), ("b", "m", rows)], [])
    assert "apply" not in mixed


def test_group_preview_replay_and_conflict(client,writer,fixed):
    url, add = fixed
    def apply(rev,key,**params):
        return rpc(client,writer,url,'apply',expected_revision=rev,request_id=key,**params)
    ids = apply(1,'create-charts',operations=[add,add])['added']
    initial = client.get(url,headers=writer).json()
    candidate = rpc(client,writer,url,'query',refresh=dict(expected_revision=2,request_id='group',elements=ids))
    assert len(candidate['changes'])==2
    assert client.get(url,headers=writer).json()==initial
    assert apply(2,'check',candidate=candidate['candidate'],dry_run=True)['valid']
    assert apply(2,'wrong',candidate='nonexistent')['code']=='candidate_expired'
    result = apply(2,'commit',candidate=candidate['candidate'])
    assert result['revision']==3 and result==apply(2,'commit',candidate=candidate['candidate'])
    assert apply(2,'stale',candidate=candidate['candidate'])['code']=='revision_conflict'
    doc = client.get(url,headers=writer).json()['document']
    assert doc['elements'][0]['snapshots']==doc['elements'][1]['snapshots']
    assert doc['elements'][0]['snapshots']!=initial['document']['elements'][0]['snapshots']


def test_compact_and_bind(client,writer):
    url=create(client,writer)
    assert len(rpc(client,writer,url,'discover',compact=True)['charts'])==20
    chart=rpc(client,writer,url,'discover',compact=True,preset='line')['charts']
    assert list(chart)==['line'] and chart['line']['label']=='折线图'
    args=dict(bind_jobs=[dict(key='b',version_id='v1',run_id='run_1',revision=1)],request_id='bind',expected_revision=1)
    assert rpc(client,writer,url,'apply',**args)['revision']==2
    assert len(client.get(url,headers=writer).json()['document']['jobs'])==2


def test_reference_preview_scoped_to_revision(client,writer,monkeypatch):
    url=create(client,writer)
    async def inspect(*args,**kw):
        return dict(preview='aW1hZ2U=',boxes=[])
    monkeypatch.setattr(client.app.state.exports,'inspect',inspect)
    info=rpc(client,writer,url,'inspect',render=True,image_mode='reference')
    assert 'preview' not in info and info['preview_ttl_seconds']==120
    other=create(client,writer,key='other')
    result=rpc(client,writer,other,'inspect',preview_id=info['preview_id'],expected_revision=1)
    assert result['code']=='preview_unavailable'


def test_ambiguous_vis_source_refused():
    from ai4e_report.contracts import SourceRef
    from ai4e_report.modules.analysis.group_refresh import resolve
    from ai4e_report.infrastructure.errors import ReportError
    ref=SourceRef(kind='geometry',key='cut',revision=1,visualization_id='workspace')
    row=dict(type='scene3d',source=dict(ref.model_dump(),revision=2),read_state='ready')
    assert resolve(dict(items=[row]),ref,'scene3d').revision==2
    with pytest.raises(ReportError,match='source_ambiguous'):
        resolve(dict(items=[row,row]),ref,'scene3d')


def test_delegated_compilation_refusal_only_disables_related_assets(client,monkeypatch):
    from ai4e_report.infrastructure.errors import ReportError
    from ai4e_report.adapters.control import Actor
    from ai4e_report.contracts import Job
    from types import SimpleNamespace
    import asyncio
    catalog=client.app.state.catalog
    async def get(path,*args,**kwargs):
        if '/compilations/' in path:
            raise ReportError('task_access_denied','拒绝',403)
        assert path.endswith('/runs/run_1')
        return dict(id='run_1',version_id='v1',project_id='p1',task_id='t1',compilation_id='c1',revision=1)
    async def recheck():
        return None
    monkeypatch.setattr(catalog.resources.client,'get',get)
    actor=Actor('alice','p1','t1',True,False)
    job=Job(key='a',version_id='v1',revision=1,run_id='run_1')
    credentials=SimpleNamespace(grant=True,recheck=recheck,cache_key=lambda:'delegated')
    result=asyncio.run(catalog.catalog(actor,credentials,job,'overview'))
    states={i['type']:i['read_state'] for i in result['items']}
    assert states['yaml']==states['parameters']==states['workflow-canvas']=='unavailable'
    assert states['steps']=='partial' and states['key-metrics']=='ready'
