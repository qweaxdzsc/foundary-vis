"""短期委托核验协议 v1。两套独立镜像各带同一份无业务依赖的适配器。"""

from dataclasses import dataclass, field
import math
import os
import re
import time
from urllib.parse import urlsplit

import httpx


class Denied(Exception):
    """只向上层返回分类，不回显令牌、上游正文或异常。"""

    def __init__(self, status):
        """保留可公开的状态码。"""
        self.status = status
        super().__init__(status)


def _valid_token(value, prefix):
    marker = os.getenv(prefix + "_DELEGATION_TOKEN_PREFIX", "dgt_")
    if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9]{1,23}_", marker) or marker.lower() in (
        "fat_",
        "pat_",
    ):
        raise Denied(503)
    return (
        isinstance(value, str)
        and value.startswith(marker)
        and re.fullmatch(r"[A-Za-z0-9_-]{16,512}", value[len(marker) :]) is not None
    )


def bearer(headers, prefix, origin):
    """仅接受单个专属委托头。拒绝混合身份、原始个人令牌和网页令牌。"""
    if os.getenv(prefix + "_DELEGATION_ENABLED") != "1":
        raise Denied(401)
    values = headers.getlist("authorization")
    if len(values) != 1 or any(
        k in headers for k in ("cookie", "x-control-token", "x-csrf-token")
    ):
        raise Denied(401)
    scheme, _, token = values[0].partition(" ")
    if scheme.lower() != "bearer" or not _valid_token(token, prefix):
        raise Denied(401)
    if any(v != origin or not origin for v in headers.getlist("origin")) or any(
        v not in ("same-origin", "none") for v in headers.getlist("sec-fetch-site")
    ):
        raise Denied(403)
    return token


@dataclass(repr=False)
class Grant:
    """短期凭据只驻留请求和后台作业内存，复验不允许延长截止时间或改变主体。"""

    audience: str
    token: str
    action: str
    resource: dict
    subject: tuple = ()
    expires: float = 0
    children: dict = field(default_factory=dict)
    archived: bool = False
    decision_id: str = ""
    operation_id: str = ""

    def _request(self, project, task):
        """只从路由推导动作，子凭据按实际读取需要申请。"""
        action = {
            "report.read": "view",
            "report.inspect": "view",
            "report.template.read": "view",
            "vis.read": "view",
            "vis.render": "export",
            "vis.export": "export",
            "report.export": "export",
            "report.download": "download",
            "vis.download": "download",
        }.get(self.action, "edit")
        resource = self.resource
        need = []
        if self.audience == "report":
            route = resource.get("route")
            source = resource.get("source") or resource.get("catalog")
            if route in (
                "catalog",
                "preview",
                "jobs",
                "create_snapshot",
                "resume",
                "save_draft",
                "create_report",
                "apply",
                "refresh_preview",
                "refresh_confirm",
            ) or (
                route == "mcp"
                and (
                    resource.get("job")
                    or resource.get("tool") == "report.apply"
                    or resource.get("refresh")
                )
            ):
                need.append("control")
                if (
                    source in ("visualizations", "artifacts")
                    or route in ("preview", "resume", "refresh_preview")
                    or resource.get("refresh")
                    or resource.get("kind")
                    in (
                        "image",
                        "table",
                        "scene3d",
                        "visualization",
                        "video",
                        "key-metrics",
                    )
                ):
                    need.append("vis")
        return dict(
            audience=self.audience,
            project_id=project,
            task_id=task,
            credential=self.token,
            action=action,
            subaction=self.action,
            resource=resource,
            need=need,
        )

    def headers(self, audience, url):
        """只把对应受众的子凭据交给固定 HTTPS 客户端。"""
        if urlsplit(str(url)).scheme != "https":
            raise Denied(503)
        if time.time() >= self.expires:
            raise Denied(401)
        if audience not in self.children:
            raise Denied(403)
        value, expiry = self.children[audience]
        if time.time() >= expiry:
            raise Denied(401)
        return {"authorization": "Bearer " + value}

    async def verify(self, project, task):
        """不经过 Cookie 客户端或缓存，不跟随重定向，服务身份仅限内省。"""
        prefix = "REPORT" if self.audience == "report" else "AI4E_VIS"
        if os.getenv(prefix + "_DELEGATION_ENABLED") != "1" or (
            self.expires and self.expires <= time.time()
        ):
            raise Denied(401)
        url = os.getenv(prefix + "_DELEGATION_URL", "")
        service = os.getenv(prefix + "_DELEGATION_SERVICE_TOKEN", "")
        try:
            endpoint = urlsplit(url)
            if (
                endpoint.scheme != "https"
                or not endpoint.hostname
                or endpoint.username is not None
                or endpoint.query
                or endpoint.fragment
                or not service
                or service == self.token
            ):
                raise Denied(503)
            payload = self._request(project, task)
            async with httpx.AsyncClient(
                timeout=5, trust_env=False, follow_redirects=False
            ) as http:
                result = await http.post(
                    url, json=payload, headers={"Authorization": "Bearer " + service}
                )
            if result.status_code != 200:
                raise Denied(503)
            data = result.json()
            if data["allowed"] is False:
                status = data.get("status")
                raise Denied(
                    status if type(status) is int and status in (401, 403) else 503
                )
            operation = data["operation_id"]
            if (
                not isinstance(operation, str)
                or not operation.strip()
                or len(operation) > 160
            ):
                raise Denied(503)
            if self.operation_id and self.operation_id != operation:
                raise Denied(403)
            if data["allowed"] is not True or data["subaction"] != self.action:
                raise Denied(403)
            if not set(data.get("delegations", {})).issubset(payload["need"]):
                raise Denied(403)
            self._validate(
                {
                    **data,
                    "decision_id": data["audit_id"],
                    "allowed_actions": [data["subaction"]],
                },
                project,
                task,
            )
            self.operation_id = operation
        except (
            httpx.HTTPError,
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            OverflowError,
            RecursionError,
        ):
            raise Denied(503) from None

    def _validate(self, data, project, task):
        """只接受明确、限时且与真实路由一致的决定，子凭据必须独立、只读且更短。"""
        if data["allowed"] is not True:
            raise Denied(403)
        subject = tuple(
            data[k] for k in ("user_id", "workspace_id", "project_id", "task_id")
        )
        actions = data["allowed_actions"]
        if (
            not all(
                isinstance(v, str) and v.strip()
                for v in (*subject, data["decision_id"])
            )
            or type(data["archived"]) is not bool
            or not isinstance(actions, list)
        ):
            raise Denied(503)
        if (
            subject[2:] != (project, task)
            or self.audience != data["audience"]
            or self.action not in actions
            or (self.subject and self.subject != subject)
        ):
            raise Denied(403)
        now, expiry = time.time(), data["expires_at"]
        if (
            type(expiry) not in (float, int)
            or not math.isfinite(expiry)
            or expiry > now + 300
        ):
            raise Denied(503)
        if expiry <= now:
            raise Denied(401)
        expiry = min(expiry, self.expires or expiry)
        if data["archived"] and self.action not in (
            "vis.read",
            "vis.download",
            "report.read",
            "report.template.read",
            "report.inspect",
            "report.download",
            "report.export",
        ):
            raise Denied(403)
        seen, children = {self.token}, {}
        for target, child in data.get("delegations", {}).items():
            value, end = child["token"], child["expires_at"]
            if (
                self.audience != "report"
                or target not in ("control", "vis")
                or child["audience"] != target
                or child["scope"] != "read"
                or value in seen
                or not _valid_token(value, "REPORT")
                or not math.isfinite(end)
                or end > expiry
            ):
                raise Denied(403)
            if end <= now:
                raise Denied(401)
            seen.add(value)
            children[target] = value, end
        self.subject, self.expires, self.children = subject, expiry, children
        self.archived, self.decision_id = data["archived"], data["decision_id"]
