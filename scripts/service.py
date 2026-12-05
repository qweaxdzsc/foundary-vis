"""独立演示服务的启动、状态与停止；数据放在源码目录之外。"""

import argparse
import getpass
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get("DOJO_VIS_DATA", ROOT.parent / "dojo_vis_data")).resolve()
PORT = int(os.environ.get("DOJO_VIS_PORT", "8091"))
# 默认只听本机；局域网联调设 DOJO_VIS_HOST=0.0.0.0。
HOST = os.environ.get("DOJO_VIS_HOST", "127.0.0.1")
STATE = DATA / "service.json"


def alive(pid):
    """检查本启动器记录的服务进程。"""
    try:
        os.kill(pid, 0)
        command = subprocess.check_output(["ps", "-p", str(pid), "-o", "command="], text=True)
        return str(ROOT / ".venv/bin/ai4e-vis") in command
    except (ProcessLookupError, subprocess.CalledProcessError):
        return False


def main():
    """通过已安装的 ai4e-vis 入口启动独立业务API与VTK；React静态入口单独部署。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["start", "status", "stop"])
    args = parser.parse_args()
    previous = json.loads(STATE.read_text()) if STATE.exists() else {}
    running = previous and alive(previous["pid"])
    if args.action == "stop":
        if running:
            os.kill(previous["pid"], signal.SIGTERM)
            for _ in range(100):
                if not alive(previous["pid"]):
                    break
                time.sleep(0.1)
            else:
                raise SystemExit("服务仍在退出，请检查日志后再操作。")
        STATE.unlink(missing_ok=True)
        print("独立服务已停止。")
        return
    if args.action == "status" or running:
        print(json.dumps({**previous, "running": bool(running)}, ensure_ascii=False, indent=2))
        return
    # 启动前拒绝端口冲突，不接管其他服务。
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind((HOST, PORT))
    DATA.mkdir(parents=True, exist_ok=True)
    # 演示入口也是空工作区；案例只从文件菜单显式导入。
    context_path = DATA / "context.json"
    previous_context = json.loads(context_path.read_text()) if context_path.exists() else {}
    context = {
        "username": os.environ.get('AI4E_VIS_USERNAME', getpass.getuser()),
        "scope": {"scope_id": "standalone:demo", "project_id": "standalone", "task_id": "demo", "root": str(DATA / "visualizations"), "writable": True},
        "sources": [], "bindings": previous_context.get('bindings', []),
    }
    # 不固定测试目录，也不把环境默认复制到context；统一由Runtime解析当前环境。
    context_path.write_text(json.dumps(context, ensure_ascii=False, indent=2) + "\n")
    log_path = DATA / "service.log"
    command = [str(ROOT / ".venv/bin/ai4e-vis"), "--host", HOST, "--port", str(PORT), "--runtime-root", str(DATA / "runtime"), "--context", str(context_path)]
    with log_path.open("w") as log:
        process = subprocess.Popen(command, cwd=DATA, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    state = {"pid": process.pid, "port": PORT, "log": str(log_path), "data": str(DATA)}
    STATE.write_text(json.dumps(state, indent=2) + "\n")
    # 新复制的 VTK 动态库首次加载较慢，给足冷启动时间。
    for _ in range(600):
        if process.poll() is not None:
            raise SystemExit(log_path.read_text())
        matches = re.findall(r"(?:API入口|工作台)：(http[^\s]+)", log_path.read_text())
        if matches:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/health", timeout=1) as response:
                    if response.status == 200:
                        state["api_url"] = f"http://127.0.0.1:{PORT}/"
                        state["url"] = os.environ.get("DOJO_VIS_FRONTEND_URL")
                        state["frontend"] = "独立React入口，见STANDALONE.md"
                        STATE.write_text(json.dumps(state, indent=2) + "\n")
                        print(json.dumps(state, ensure_ascii=False, indent=2))
                        return
            except OSError:
                pass
        time.sleep(0.5)
    # 只终止本次创建的进程，失败状态保留日志方便诊断。
    process.terminate()
    raise SystemExit(f"启动超时，请查看 {log_path}")


if __name__ == "__main__":
    main()
