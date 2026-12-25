"""第一批增量编辑与检查的安全边界，真实报告 HTTP + 临时 SQLite。"""

import json
from types import SimpleNamespace

import pytest
from ai4e_report.contracts.document import Document, Job
from ai4e_report.modules.analysis.application import edit
from ai4e_report.modules.analysis.contracts import Apply
from ai4e_report.modules.analysis.elements import COMPARISONS, ELEMENTS


def tools(client, headers, url, method, **args):
    """解析 JSON-RPC 业务拒绝和参数拒绝。"""
    response = client.post(
        url + "/mcp",
        headers=headers,
        json={
            "id": 1,
            "jsonrpc": "2.0",
            "method": "tools/call",
            "params": {"name": "report." + method, "arguments": args},
        },
    ).json()
    return response.get("error") or json.loads(response["result"]["content"][0]["text"])


@pytest.fixture
def report(client, writer):
    """仅新建空白草稿，不引入其他测试文件的任务。"""
    path = "/report/api/projects/p1/tasks/t1/reports"
    return path + "/" + client.post(path, headers=writer, json={"request_id": "test"}).json()["id"]


def test_text_and_replay(report, client, writer):
    """标题高度、原子试算、重放、删除和冲突均走现有编辑入口。"""

    def run(rev, key, ops, dry=False):
        """用稳定请求号模拟网络重试。"""
        return tools(
            client,
            writer,
            report,
            "apply",
            expected_revision=rev,
            request_id=key,
            operations=ops,
            dry_run=dry,
        )

    create = [{"op": "element.add", "type": "heading", "text": "监控"}]
    assert run(1, "first", create, True)["valid"]
    assert not client.get(report, headers=writer).json()["document"]["elements"]
    first = run(1, "first", create)
    key = first["added"][0]
    changes = [
        {"op": "element.move", "id": key, "layout": {"place": "at", "y": 3}},
        {"op": "element.update", "id": key, "set": {"title": "章节", "text": "结果"}},
        {"op": "element.clone", "id": key},
    ]
    result = run(2, "second", changes)
    assert run(2, "second", changes) == result
    assert run(2, "obsolete", changes)["code"] == "revision_conflict"
    els = client.get(report, headers=writer).json()["document"]["elements"]
    assert [e["layout"]["h"] for e in els] == [2, 2]
    assert [e["layout"]["y"] for e in els] == [3, 5]
    assert [els[1]["id"]] == result["added"]
    assert els[1]["settings"]["content"]["content"][0]["content"][0]["text"] == "结果"
    assert run(3, "bad", [changes[2], {"op": "element.add", "type": "scene3d"}])["code"] == "missing_snapshot"
    assert (
        run(3, "bad2", [{"op": "element.update", "id": key, "set": {"html": "<script>"}}])["code"] == -32602
    )
    assert run(3, "remove", [{"op": "element.remove", "id": key}])["revision"] == 4
    assert len(client.get(report, headers=writer).json()["document"]["elements"]) == 1
    resize = {"op": "element.resize", "id": result["added"][0], "w": 8}
    assert run(4, "resize", [resize])["revision"] == 5
    layout = client.get(report, headers=writer).json()["document"]["elements"][0]["layout"]
    assert layout == {"x": 0, "y": 5, "w": 8, "h": 2}
    assert run(5, "small", [{**resize, "h": 1}])["code"] == "invalid_layout"


def test_inspect_guards(client, writer, report):
    """检查参数与修订在启动浏览器前就完成验证。"""

    def check(**args):
        """按需请求检查图。"""
        return tools(client, writer, report, "inspect", **args)

    assert check(render=True, segment=0)["code"] == -32602
    assert check(render=True, width=50000)["code"] == -32602
    assert check(element_id="x")["code"] == -32602
    assert check(render=True, element_id="x")["code"] == "element_not_found"
    assert check(render=True, expected_revision=2)["code"] == "revision_conflict"
    assert len(tools(client, writer, report, "discover")["element_types"]) == 28


@pytest.mark.parametrize("kind", sorted(set(ELEMENTS) - {"echarts"}))
def test_element_registry_bindings(kind):
    """逐一验证非图表类型的布局和来源规则。测试桩仅提供固定的来源元数据。"""
    spec = ELEMENTS[kind]
    doc = Document(jobs=[Job(key=k, version_id="v", run_id=k, revision=1) for k in ("a", "b")])

    def load(sid):
        """快照与作业和版本匹配。"""
        if sid == "media":
            return {"kind": kind[7:], "provenance": {"provider": "upload"}}
        return {"kind": COMPARISONS.get(kind, kind), "provenance": {"version_id": "v", "run_id": sid}}

    op = {"op": "element.add", "type": kind}
    if kind.startswith("upload-"):
        op["snapshots"] = {"upload": "media"}
    elif spec["jobMin"]:
        op["snapshots"] = {j.key: j.key for j in doc.jobs[: spec["jobMin"]]}
    command = Apply(request_id="first", expected_revision=1, operations=[op])
    result, _ = edit(doc, command, SimpleNamespace(doc=doc, load=load))
    item = result.elements[0]
    assert item.layout.w == spec["w"] and item.layout.h == spec["h"]
    assert item.snapshots == op.get("snapshots", {})


def test_snapshot_scope_and_user(report, client, writer):
    """无权主体、非法快照、非匹配类型都不能创建科学内容。"""
    reader = {**writer, "cookie": writer["cookie"].replace("writer", "reader")}
    op = {"op": "element.add", "type": "metric-curve", "snapshots": {"wrong": "snp_other"}}
    args = {"request_id": "no", "expected_revision": 1, "operations": [op]}
    assert tools(client, reader, report, "apply", **args)["code"] == "report_read_only"
    assert tools(client, writer, report, "apply", **args)["code"] == "snapshot_not_found"
    assert client.get(report, headers=writer).json()["revision"] == 1
