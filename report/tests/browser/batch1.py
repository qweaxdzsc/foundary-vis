"""用隔离的 Report 服务与真实 Chromium 验证全篇检查、局部定位、成组刷新与导出读回。"""

import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from playwright.sync_api import expect, sync_playwright


def check(origin, output):
    """受控的 MLflow 样例通过真实作业目录、快照事务和报告接口提交。"""
    home = origin + "/report/frame.html?project=p-browser&task=t-browser"
    root = origin + "/report/api/projects/p-browser/tasks/t-browser/reports"
    headers = {"origin": origin, "x-csrf-token": "isolated-browser-csrf"}
    client = httpx.Client(headers=headers, timeout=60, trust_env=False)
    client.get(home).raise_for_status()

    def request(path, body=None):
        """所有写入都经过带 CSRF 的实际 HTTP 路由。"""
        res = client.post(path, json=body) if body is not None else client.get(path)
        res.raise_for_status()
        return res.json()

    jobs = [
        {"key": "job" + str(i), "version_id": "v-browser", "run_id": "run-browser" + suffix, "revision": 1}
        for i, suffix in enumerate(("", "-1"))
    ]
    report = request(root, {"name": "CAE · 成组刷新验证", "request_id": "init", "document": {"jobs": jobs}})
    url = root + "/" + report["id"]
    target = home + "&report=" + report["id"]

    def tool(name, args):
        """工具协议按真实报告身份验证，错误中不含会话信息。"""
        data = request(
            url + "/mcp",
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": "report." + name, "arguments": args},
            },
        )
        assert not data.get("error") and not data["result"]["isError"], str(data)[:400]
        import json

        return json.loads(data["result"]["content"][0]["text"])

    def wait(path):
        """隔离验收轮询真实任务终态，失败即时停止。"""
        for _ in range(150):
            op = request(path)
            if op["status"] == "succeeded":
                return op
            assert op["status"] in ("running", "queued"), op
            time.sleep(0.15)
        raise AssertionError("操作未按时完成")

    operations = [{"op": "element.add", "type": "heading", "text": "监控与结果"}]
    for i, job in enumerate(jobs):
        catalog = request(
            root.removesuffix("/reports")
            + "/jobs/"
            + job["run_id"]
            + "/catalog?source=metrics&version_id=v-browser"
        )
        source = catalog["items"][0]["source"]
        op = request(
            url + "/snapshots",
            {"job": job, "request_id": "collect" + str(i), "kind": "metric-curve", "sources": [source]},
        )
        snap = wait(url + "/operations/" + op["id"])["snapshot_id"]
        operations.append(
            {
                "op": "element.add",
                "type": "metric-curve",
                "title": "训练曲线 " + str(i + 1),
                "snapshots": {job["key"]: snap},
                "layout": {"w": 12, "h": 18},
            }
        )
    operations.append(
        {"op": "element.add", "type": "text", "text": "位于首屏之外的结论", "title": "页底结论"}
    )
    initial = tool("apply", {"expected_revision": 1, "request_id": "setup", "operations": operations})
    last = initial["added"][-1]
    before = request(url)["document"]
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.environ.get("REPORT_CHROMIUM_EXECUTABLE"))
        page = browser.new_page(viewport={"width": 1500, "height": 960})
        page.set_default_timeout(12000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("response", lambda r: print("HTTP", r.status, r.url, flush=True) if r.status >= 400 else None)
        page.goto(target)

        def button(label):
            """按可访问名称操作。"""
            return page.get_by_role("button", name=label, exact=True)

        def group():
            """从已有工具菜单发起候选更新。"""
            button("导出").click()
            page.get_by_text("成组刷新…", exact=True).click()
            button("检查更新").click()
            expect(button("确认整组替换")).to_be_enabled(timeout=30000)

        try:
            button("报告检查").click()
            expect(page.get_by_alt_text("报告分段预览")).to_be_visible(timeout=45000)
            preview = page.get_by_alt_text("报告分段预览")
            first = preview.get_attribute("src")
            assert preview.evaluate("img=>img.naturalHeight") == 900
            button("下一段").click()
            expect(page.get_by_alt_text("报告分段预览")).to_be_visible(timeout=45000)
            assert preview.get_attribute("src") != first
            assert 0 < preview.evaluate("img=>img.naturalHeight") < 900
            page.screenshot(path=output / "inspection.png")
            row = page.locator(".review-items > div").last
            row.locator(".review-name").click()
            expect(page.get_by_alt_text("元素局部预览")).to_be_visible(timeout=45000)
            assert page.get_by_alt_text("元素局部预览").evaluate(
                "img=>img.naturalWidth < 600 && img.naturalHeight===112"
            )
            button("放大").click()
            page.screenshot(path=output / "crop.png")
            row.get_by_text("定位到画布").click()
            expect(page.locator(f'[data-item="{last}"]')).to_be_in_viewport()
            assert request(url)["revision"] == 2

            def reject_second(route):
                """只拒绝第二个作业，验证前一份候选不会提前写入。"""
                if route.request.post_data_json["job"]["key"] == "job1":
                    route.fulfill(status=403, json={"code": "denied", "message": "样例来源拒绝访问"})
                else:
                    route.continue_()

            page.route("**/snapshots", reject_second)
            button("导出").click()
            page.get_by_text("成组刷新…", exact=True).click()
            button("检查更新").click()
            expect(page.get_by_text("整组保留原数据", exact=False)).to_be_visible()
            assert request(url)["revision"] == 2 and request(url)["document"] == before
            page.unroute("**/snapshots", reject_second)
            button("检查更新").click()
            expect(button("确认整组替换")).to_be_enabled(timeout=30000)
            expect(page.locator(".refresh-diff").get_by_text("有变化", exact=True)).to_be_visible()
            expect(page.locator(".refresh-diff tbody tr")).to_have_count(2)
            assert request(url)["document"] == before
            page.screenshot(path=output / "refresh.png")
            button("确认整组替换").click()
            expect(page.locator(".refresh-diff")).not_to_be_visible(timeout=15000)
            updated = request(url)
            assert updated["revision"] == 3
            for i in (1, 2):
                assert updated["document"]["elements"][i]["snapshots"] != before["elements"][i]["snapshots"]
            assert updated["document"]["elements"][-1] == before["elements"][-1]
            button("撤销").click()
            expect(page.get_by_text("已保存", exact=True).first).to_be_visible()
            assert request(url)["document"] == before
            other = browser.new_page()
            other.goto(target)
            expect(other.get_by_role("button", name="报告检查")).to_be_enabled()
            other.close()
            # 另一个写入方先提交，候选组必须被拒绝，保留对方的新内容。
            group()
            tool(
                "apply",
                {
                    "expected_revision": 4,
                    "request_id": "remote",
                    "operations": [
                        {"op": "element.update", "id": last, "set": {"text": "保留另一位编辑者的内容"}}
                    ],
                },
            )
            button("确认整组替换").click()
            expect(page.get_by_text("草稿版本已变化", exact=False)).to_be_visible()
            assert request(url)["revision"] == 5
            for fmt in ("html", "pdf"):
                export = request(
                    url + "/exports", {"expected_revision": 5, "request_id": "export-" + fmt, "format": fmt}
                )
                path = url + "/exports/" + export["id"]
                wait(path)
                result = client.get(path + "/file").raise_for_status().content
                assert len(result) > 1000
                if fmt == "html":
                    assert "保留另一位编辑者的内容".encode() in result
                    (output / "offline.html").write_bytes(result)
                    reader = browser.new_page()
                    reader.goto((output / "offline.html").resolve().as_uri())
                    expect(reader.get_by_text("保留另一位编辑者的内容", exact=False).first).to_be_visible()
                    reader.close()
                else:
                    assert result.startswith(b"%PDF") and b"%%EOF" in result[-50:]
                    (output / "report.pdf").write_bytes(result)
            # 同一报告的末段包含有效与损坏的 VTP，逐个判断，避免一个失败导致整篇没有反馈。
            scenes = []
            for node in ("explicit-tetra", "broken-tetra"):
                task = request(
                    url + "/snapshots",
                    {
                        "job": jobs[0],
                        "request_id": node,
                        "kind": "scene3d",
                        "sources": [{"kind": "geometry", "visualization_id": node, "revision": 1}],
                    },
                )
                sid = wait(url + "/operations/" + task["id"])["snapshot_id"]
                scenes.append(
                    {"op": "element.add", "type": "scene3d", "title": node, "snapshots": {"job0": sid}}
                )
            good, bad = tool(
                "apply", {"request_id": "add-scenes", "expected_revision": 5, "operations": scenes}
            )["added"]
            inspection = tool(
                "inspect", {"expected_revision": 6, "render": True, "element_id": good, "width": 768}
            )
            states = {box["id"]: box["status"] for box in inspection["boxes"]}
            assert states[good] == "ready" and states[bad] == "render_failed", inspection
            assert {"id": bad, "code": "render_failed"} in inspection["issues"]
            assert inspection["capture"]["element_id"] == good
            assert next(box for box in inspection["boxes"] if box["id"] == bad)["segment"] > 1
            page.reload()
            button("报告检查").click()
            expect(page.get_by_text("加载失败", exact=True).first).to_be_visible(timeout=45000)
            page.locator(".review-name").filter(has_text="explicit-tetra").click()
            expect(page.get_by_alt_text("元素局部预览")).to_be_visible(timeout=45000)
            page.screenshot(path=output / "scene.png")
            # 修复时只替换损坏网格。正常图和其他快照保持不动。
            patch = {
                "op": "element.update",
                "id": bad,
                "set": {"title": "修复后的切面", "snapshots": scenes[0]["snapshots"]},
            }
            tool("apply", {"request_id": "fix-scene", "expected_revision": 6, "operations": [patch]})
            after = tool("inspect", {"expected_revision": 7, "render": True, "element_id": bad, "width": 768})
            assert all(b["status"] == "ready" for b in after["boxes"]), after
            assert not any(i.get("id") == bad for i in after["issues"]), after
            print("3D: valid and invalid VTP independently identified, repaired and inspected", flush=True)
            assert not errors, errors
            print("PASS: inspection, crop, locate, refresh, undo, reopen, conflict, HTML and PDF download")
        except Exception:
            page.screenshot(path=output / "failure.png")
            print(page.locator("body").inner_text()[-700:], errors, flush=True)
            raise
        finally:
            browser.close()
            client.close()


if __name__ == "__main__":
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    output = Path(os.environ.get("REPORT_TEST_OUTPUT") or tempfile.mkdtemp())
    with tempfile.TemporaryDirectory() as folder:
        env = dict(
            os.environ, REPORT_BROWSER_PORT=str(port), REPORT_BROWSER_DATA=folder, REPORT_BROWSER_EVOLVE="1"
        )
        process = subprocess.Popen([sys.executable, str(Path(__file__).with_name("harness.py"))], env=env)
        try:
            for _ in range(100):
                try:
                    with socket.create_connection(("127.0.0.1", port), 0.15):
                        break
                except OSError:
                    time.sleep(0.1)
            check(origin, output)
        finally:
            process.terminate()
            process.wait(timeout=15)
