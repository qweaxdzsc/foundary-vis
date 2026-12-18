"""Single-process VIS settings. Persist only allowlisted changes, never credentials."""
import hmac
import json
import os
from pathlib import Path
import tempfile
from threading import RLock

from fastapi import FastAPI, HTTPException, Request

LIVE = {"AI4E_VIS_LOCK_TTL_SECONDS": (5, 3600), "AI4E_VIS_AUTH_CACHE_SECONDS": (0, 300)}
ROOTS = {"AI4E_VIS_RUNS_ROOT", "AI4E_VIS_UPLOAD_ROOT", "AI4E_VIS_WORKSPACE_ROOT"}
URLS = {"AI4E_VIS_CONTROL_URL", "AI4E_VIS_PUBLIC_ORIGIN"}


class Configuration:
    def __init__(self, root: Path, env):
        self.env = env
        self.source = env.get("VIS_CONFIG_SOURCE", "managed")
        if self.source not in {"env", "managed", "file"}:
            raise ValueError("VIS_CONFIG_SOURCE")
        self.path = root / "managed.json"
        self.lock = RLock()
        self.base = {k: env.get(k, "") for k in set(LIVE) | ROOTS | URLS}
        self.allowed = {k: set(filter(None, env.get(k + "_ALLOWLIST", "").split(","))) for k in URLS}
        saved = json.loads(self.path.read_text()) if self.path.exists() else {"revision": 0, "changes": {}}
        self.revision = saved["revision"]
        self.changes = self.validate(saved["changes"])
        initial = self.changes if self.source == "managed" else {}
        if self.source == "file":
            initial = self.validate(json.loads((root / "settings.json").read_text()))
        self.active = self.base | initial
        env.update(self.active)

    def validate(self, changes):
        if not isinstance(changes, dict):
            raise ValueError("changes")
        for key, value in changes.items():
            if key not in self.base or not isinstance(value, str):
                raise ValueError("unknown key or non-string value")
            if key in LIVE:
                low, high = LIVE[key]
                if not value.isdecimal() or not low <= int(value) <= high:
                    raise ValueError(key)
            if key in URLS and value not in self.allowed[key] | {self.base[key]}:
                raise ValueError(key)
            if key in ROOTS:
                path = Path(value)
                if not path.is_absolute() or not path.is_dir() or not path.resolve().is_relative_to(
                    Path(self.base[key]).resolve()
                ):
                    raise ValueError(key)
        return dict(changes)

    def present(self):
        with self.lock:
            saved = self.base | self.changes
            pending = sorted(k for k, v in saved.items() if self.active[k] != v)
            return dict(revision=self.revision, active_source=self.source, saved_source="managed",
                        active=dict(self.active), saved=saved,
                        restart_required=pending if self.source == "managed" else [],
                        pending_source=pending if self.source != "managed" else [])

    def modify(self, changes, revision=None, reset=False):
        with self.lock:
            if revision is not None and revision != self.revision:
                raise HTTPException(409, "revision conflict")
            if not reset and not changes:
                raise ValueError("empty changes")
            new = {} if reset else self.changes | self.validate(changes)
            with tempfile.NamedTemporaryFile("w", dir=self.path.parent, delete=False) as f:
                json.dump(dict(revision=self.revision + 1, changes=new), f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(f.name, self.path)
            self.revision += 1
            self.changes = new
            if self.source == "managed":
                for key in LIVE:
                    self.env[key] = self.active[key] = new.get(key, self.base[key])
            return self.present()


def management(config, token):
    if len(token) < 32:
        raise ValueError("VIS_ADMIN_TOKEN must have at least 32 characters")
    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False)

    @api.api_route("/api/admin/config", methods=["GET"])
    @api.post("/api/admin/config/modify")
    @api.post("/api/admin/config/reset")
    async def handle(request: Request):
        if not hmac.compare_digest(request.headers.get("authorization", "").encode(),
                                   ("Bearer " + token).encode()):
            raise HTTPException(401, "admin authorization required")
        if request.method == "GET":
            return config.present()
        try:
            body = await request.json()
            reset = request.url.path.endswith("/reset")
            if not isinstance(body, dict) or set(body) - ({"revision"} if reset else {"revision", "changes"}):
                raise ValueError()
            return config.modify(body.get("changes"), body.get("revision"), reset)
        except (ValueError, TypeError, OSError):
            raise HTTPException(422, "invalid configuration or persistence failure") from None
    return api
