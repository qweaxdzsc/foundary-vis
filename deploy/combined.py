"""Supervise the VIS API, Report API and the single public HTTP/WS listener."""
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time


def nginx_config(origin):
    if not re.fullmatch(r"https?://(?:[a-zA-Z0-9.-]+|\[[a-fA-F0-9:]+\])(?::[0-9]{1,5})?", origin):
        raise ValueError("VIS_FRAME_PARENT must be a single HTTP(S) origin")
    server = Path(__file__).with_name("nginx.conf").read_text().replace("${VIS_FRAME_PARENT}", origin)
    return """worker_processes 2;
pid nginx.pid;
error_log stderr warn;
events { worker_connections 1024; }
http {
    access_log off;
    include /opt/web/mime.types;
    default_type application/octet-stream;
    proxy_temp_path proxy;
    client_body_temp_path body;
    fastcgi_temp_path fastcgi;
    uwsgi_temp_path uwsgi;
    scgi_temp_path scgi;
""" + server + "\n}\n"


def main():
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    children = {}
    shared = {k: v for k, v in os.environ.items() if not k.startswith(("AI4E_VIS_", "VIS_", "REPORT_"))}
    vis = {**shared, **{k: v for k, v in os.environ.items() if k.startswith(("AI4E_VIS_", "VIS_"))}}
    vis.update(PYTHONHOME="/opt/vis", PATH="/opt/vis/bin:" + shared["PATH"],
               PYTHONSAFEPATH="1", VTK_DEFAULT_OPENGL_WINDOW="vtkEGLRenderWindow",
               EGL_PLATFORM="surfaceless", LIBGL_ALWAYS_SOFTWARE="1")
    report = {**shared, **{k: v for k, v in os.environ.items() if k.startswith("REPORT_")}}
    with tempfile.TemporaryDirectory(prefix="vis-web-") as folder:
        config = Path(folder) / "nginx.conf"
        config.write_text(nginx_config(os.environ["VIS_FRAME_PARENT"]))
        commands = (
            ("vis", ["/opt/vis/bin/python", "/bootstrap/launch.py"], vis),
            ("report", [sys.executable, "-m", "ai4e_report", "--host", "127.0.0.1", "--port", "8092"], report),
            ("web", ["/opt/web/ld-musl-x86_64.so.1", "--library-path", "/opt/web",
                     "/opt/web/nginx", "-e", "stderr", "-p", folder+"/", "-c", str(config), "-g", "daemon off;"], shared),
        )
        try:
            for name, command, env in commands:
                children[name] = subprocess.Popen(command, env=env, start_new_session=True)
            while not stop.wait(0.5):
                for name, child in children.items():
                    if child.poll() is not None:
                        print(f"{name} exited with {child.returncode}", file=sys.stderr)
                        return 1
        finally:
            for child in reversed(list(children.values())):
                if child.poll() is None:
                    child.terminate()
            deadline = time.monotonic() + 12
            for child in children.values():
                try:
                    child.wait(timeout=max(0, deadline-time.monotonic()))
                except subprocess.TimeoutExpired:
                    os.killpg(child.pid, signal.SIGKILL)
                    child.wait()
    return 0


if __name__ == "__main__":
    sys.exit(main())
