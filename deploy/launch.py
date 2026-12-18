"""Install the admin dispatcher once, outside spawned Trame workers."""
import os
from pathlib import Path
import sys

import uvicorn


def main():
    sys.path.insert(0, str(Path(__file__).parent))
    from admin_config import Configuration, management

    root = Path("/data")
    for folder in ("uploads", "workspaces", "runtime"):
        (root / folder).mkdir(exist_ok=True)
    config = Configuration(root, os.environ)
    admin = management(config, os.environ.pop("VIS_ADMIN_TOKEN"))
    os.environ["AI4E_VIS_FILE_ROOT"] = config.active["AI4E_VIS_RUNS_ROOT"]
    from ai4e_viz.service.api import app

    if not config.active["AI4E_VIS_CONTROL_URL"]:
        context = app.state.runtime.register({
            "username": "standalone", "sources": [], "bindings": [],
            "file_roots": {"runs": {"name": "runs", "path": config.active["AI4E_VIS_RUNS_ROOT"]}},
            "scope": {"scope_id": "standalone:demo", "project_id": "standalone",
                      "task_id": "demo", "root": "/data/visualizations", "writable": True},
        })
        app.state.default_context_id = context["context_id"]

    async def dispatch(scope, receive, send):
        target = admin if scope["type"] == "http" and scope["path"].startswith("/api/admin/") else app
        await target(scope, receive, send)

    uvicorn.run(dispatch, host="127.0.0.1", port=8091, access_log=False)


if __name__ == "__main__":
    main()
