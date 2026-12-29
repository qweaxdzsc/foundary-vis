"""Local integration fixture: both ASGI services, local VTK, delegated HTTP. Control only is simulated."""

import os, json, time, math, base64, io, zipfile, sys
from pathlib import Path
import httpx
from fastapi.testclient import TestClient
import pytest

REPORT_ROOT = Path(__file__).resolve().parents[2]
VIS_ROOT = Path(os.getenv("VIS_WORKTREE", REPORT_ROOT.parent))
if not (VIS_ROOT / "server/tests/test_delegated_access.py").exists():
    pytest.skip("Requires the delegated VIS worktree", allow_module_level=True)
sys.path.insert(0, str(VIS_ROOT / "server/src"))
sys.path.insert(0, str(VIS_ROOT / "server/tests"))
import test_delegated_access as vis_test
from test_delegated_access import service
from ai4e_report.infrastructure.config import Settings
from ai4e_report.service.app import create_app


def test_full(service, tmp_path, monkeypatch):
    out = Path(os.getenv("CAE_OUTPUT", tmp_path / "evidence"))
    out.mkdir(exist_ok=True, parents=True)
    monkeypatch.setenv("VIS_TEST_OUTPUT", str(out))
    vis_test.test_agent_slice_lifecycle(service, tmp_path)
    service.result = {}
    node = (out / "cut.id").read_text()
    vis = httpx.ASGITransport(app=vis_test.app)
    original = httpx.AsyncHTTPTransport.handle_async_request
    for key, val in {
        "ENABLED": "1",
        "URL": "https://control.test/api/v1/service-access/verify",
        "SERVICE_TOKEN": "report-only-fixture",
    }.items():
        monkeypatch.setenv("REPORT_DELEGATION_" + key, val)
    report_token = "dgt_" + "r" * 24
    control_token = "dgt_" + "c" * 24
    statuses = {"fail": False, "revoked": False, "count": 64}

    async def transport(self, req):
        path = req.url.path
        assert "cookie" not in req.headers
        if req.url.host == "vis.test":
            assert req.headers["authorization"] == vis_test.AUTH["authorization"]
            return await vis.handle_async_request(req)
        if req.url.host == "auth.test":
            return await original(self, req)
        assert req.url.host == "control.test"
        if path.endswith("/verify"):
            raw = json.loads(req.content)
            assert req.headers["authorization"] == "Bearer report-only-fixture"
            assert raw["credential"] == report_token
            if raw["action"] == "download" and statuses["revoked"]:
                return httpx.Response(200, json={"allowed": False, "status": 403})
            expiry = service.expires
            return httpx.Response(
                200,
                json=dict(
                    user_id="alice",
                    workspace_id="w",
                    project_id="p",
                    task_id="t",
                    allowed=True,
                    subaction=raw["subaction"],
                    operation_id="report-cae",
                    audit_id="audit-single",
                    audience="report",
                    expires_at=expiry,
                    archived=False,
                    delegations={
                        k: dict(
                            audience=k,
                            scope="read",
                            token=control_token if k == "control" else vis_test.TOKEN,
                            expires_at=expiry,
                        )
                        for k in raw["need"]
                    },
                ),
            )
        assert req.headers["authorization"] == "Bearer " + control_token
        if path.endswith("/monitoring"):
            value = {
                "status": "ready",
                "truncated": False,
                "jobs": [
                    dict(
                        id=j,
                        version_id="v1",
                        tracking_runs=[
                            dict(
                                id="tracking-" + j,
                                name="Train",
                                call_path="Train",
                                attempt=1,
                                tags=[],
                                metrics=[dict(key="train/loss", value=0.12, step=63)],
                            )
                        ],
                    )
                    for j in ("job", "other")
                ],
            }
        elif path.endswith("/metric-history"):
            second = "other" in path
            if second and statuses["fail"]:
                return httpx.Response(403)
            value = dict(
                metrics=[
                    dict(
                        step=i,
                        value=round(
                            0.025
                            + (0.78 if second else 0.95)
                            * math.exp(-i / (13 if second else 18))
                            + 0.014 * math.sin(i * 1.53) ** 2,
                            6,
                        ),
                        timestamp=1700000000000 + i,
                    )
                    for i in range(statuses["count"])
                ]
            )
        elif path.endswith(("/runs/job", "/runs/other")):
            value = dict(
                id=path.split("/")[-1],
                project_id="p",
                task_id="t",
                version_id="v1",
                status="succeeded",
                revision=1,
            )
        else:
            raise AssertionError(path)
        return httpx.Response(200, json=value)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", transport)
    settings = Settings(
        data_root=tmp_path / "report",
        control_url="https://control.test/api/v1",
        public_origin="https://studio.test",
        vis_url="https://vis.test",
        studio_viewer_origin=None,
        web_root=REPORT_ROOT / "web/dist",
    )
    headers = {"authorization": "Bearer " + report_token}
    root = "/report/api/projects/p/tasks/t"
    jobs = [
        dict(key=k, version_id="v1", run_id=j, revision=1, display_name=name)
        for k, j, name in [("A", "job", "基线 · A"), ("B", "other", "优化 · B")]
    ]
    with TestClient(
        create_app(settings), headers=headers, base_url="https://report.test"
    ) as c:

        def post(path, **kw):
            response = c.post(path, json=kw)
            assert response.is_success, response.text[:500]
            return response.json()

        report = post(
            root + "/reports",
            name="CAE · 温度场与训练收敛对比",
            document=dict(jobs=jobs),
            request_id="create-cae",
        )
        url = root + "/reports/" + report["id"]

        def tool(name, err=False, **kw):
            raw = post(
                url + "/mcp",
                id=1,
                jsonrpc="2.0",
                method="tools/call",
                params=dict(name="report." + name, arguments=kw),
            )
            assert "result" in raw, raw
            assert raw["result"]["isError"] == err, str(raw)[:600]
            return json.loads(raw["result"]["content"][0]["text"])

        def wait(op, key="operations"):
            for _ in range(180):
                if op["status"] not in ("running", "queued"):
                    break
                time.sleep(0.18 if key == "operations" else 0.65)
                op = c.get(url + "/" + key + "/" + op["id"]).json()
            assert op["status"] == "succeeded", op
            return op

        def size(a):
            return len(json.dumps(a, ensure_ascii=False).encode())

        print(
            "discover bytes",
            size(tool("discover")),
            size(tool("discover", compact=True)),
        )
        refs = []
        for j in jobs:
            row = tool("discover", compact=True, job=j["key"])["items"][0]
            op = wait(
                tool(
                    "query",
                    job=j["key"],
                    items=[row["id"]],
                    request_id="collect-" + j["key"],
                )
            )
            refs.append("operation:" + op["id"])
        rec = tool("query", data_ref=refs[0], compare_refs=refs[1:], suggest=True)
        assert len(rec["results"]) == 2 and rec.get("suggestion")
        catalog = c.get(
            root + "/jobs/job/catalog?source=visualizations&version_id=v1"
        ).json()
        source = next(
            i["source"] for i in catalog["items"] if i["source"].get("key") == node
        )
        scene = wait(
            post(
                url + "/snapshots",
                job=jobs[0],
                kind="scene3d",
                sources=[source],
                request_id="surface",
            )
        )
        operations = [
            dict(op="element.add", type="heading", text="01   收敛表现与温度分布"),
            dict(
                op="chart.add",
                preset="line",
                title="训练损失 · 两个作业",
                data_ref=refs[0],
                compare_refs=refs[1:],
                layout=dict(w=6, h=12),
            ),
            dict(
                op="element.add",
                type="scene3d",
                title="温度场 · Z 轴切面",
                snapshots={"A": scene["snapshot_id"]},
                layout=dict(place="at", x=6, y=2, w=6, h=12),
            ),
            dict(
                op="element.add",
                type="text",
                title="数据说明",
                text="本地验证样例。曲线来自模拟监控接口，温度切面来自 VIS 实际处理的 VTK 网格。",
            ),
        ]
        cmd = dict(expected_revision=1, request_id="layout", operations=operations)
        assert tool("apply", dry_run=True, **cmd)["valid"]
        result = tool("apply", **cmd)
        assert result == tool("apply", **cmd)
        chart, cut = result["added"][1:3]
        inspect = tool(
            "inspect", expected_revision=2, render=True, image_mode="reference"
        )
        assert inspect["rendered"] and "preview_id" in inspect and not inspect["issues"]
        print("boxes", inspect["boxes"], "issues", inspect["issues"])
        raw = post(
            url + "/mcp",
            id=1,
            jsonrpc="2.0",
            method="tools/call",
            params=dict(
                name="report.inspect",
                arguments=dict(preview_id=inspect["preview_id"], expected_revision=2),
            ),
        )
        (out / "report.jpg").write_bytes(
            base64.b64decode(raw["result"]["content"][1]["data"])
        )
        old = c.get(url).json()["document"]
        statuses.update(fail=True, count=80)

        def refresh(key, rev=2, fail=False):
            return tool(
                "query",
                err=fail,
                refresh=dict(
                    request_id=key, expected_revision=rev, elements=[chart, cut]
                ),
            )

        bad = refresh("bad", fail=True)
        assert bad["code"] == "refresh_failed" and bad["details"]["job"] == "B"
        print("failure", bad)
        assert c.get(url).json()["document"] == old
        statuses["fail"] = False
        candidate = refresh("good")
        assert len(candidate["changes"]) == 3 and c.get(url).json()["revision"] == 2
        tool(
            "apply",
            expected_revision=2,
            request_id="rename",
            operations=[
                {
                    "op": "element.update",
                    "id": cut,
                    "set": {"title": "温度场 · 中央切面"},
                }
            ],
        )
        assert (
            tool(
                "apply",
                err=True,
                expected_revision=2,
                request_id="stale",
                candidate=candidate["candidate"],
            )["code"]
            == "revision_conflict"
        )
        new = refresh("fresh", 3)
        confirm = dict(
            expected_revision=3, request_id="commit", candidate=new["candidate"]
        )
        assert tool("apply", **confirm)["revision"] == 4
        assert tool("apply", **confirm)["revision"] == 4
        check = tool(
            "inspect",
            render=True,
            image_mode="none",
            expected_revision=4,
            element_id=cut,
        )
        assert not check["issues"], check
        for fmt in ("html", "zip", "pdf", "docx", "pptx"):
            job = wait(
                tool(
                    "export",
                    format=fmt,
                    request_id="export-" + fmt,
                    expected_revision=4,
                ),
                "exports",
            )
            download = url + "/exports/" + job["id"] + "/file"
            file = c.get(download)
            assert file.status_code == 200 and len(file.content) > 1000
            if fmt in ("zip", "docx", "pptx"):
                assert zipfile.ZipFile(io.BytesIO(file.content)).testzip() is None
            (out / ("CAE." + fmt)).write_bytes(file.content)
            print(fmt, len(file.content))
            statuses["revoked"] = True
            assert c.get(download).status_code == 403
            statuses["revoked"] = False
