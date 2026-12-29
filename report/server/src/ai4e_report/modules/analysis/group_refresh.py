"""刷新候选只保存不可变快照引用。提交时基于原草稿重新应用差异，不接收客户端文档。"""

import asyncio
import hashlib
import json
import time
from uuid import uuid4

from ...contracts.document import SourceRef
from ...infrastructure.errors import ReportError
from .data import binding, validate_chart
from .elements import COMPARISONS


def summary(snapshot):
    lines = snapshot["data"].get("series") or []
    if not lines:
        if snapshot["kind"] == "scene3d":
            return "三维切面 · 修订 " + str(
                snapshot["provenance"].get("revision") or "—"
            )
        return snapshot["created_at"]
    return " / ".join(
        f"{s['key']} · {len(s['points'])} 点 · 步 {s['points'][0]['step']}–{s['points'][-1]['step']} · 末值 {s['points'][-1]['value']}"
        for s in lines
        if s.get("points")
    )


def resolve(catalog, source, kind):
    if catalog.get("truncated") or catalog.get("state") in ("disabled", "unavailable"):
        raise ReportError("catalog_incomplete", "可视化目录不可用或未取全", 409)

    def same(s):
        if (
            not source.visualization_id
            or s.visualization_id != source.visualization_id
            or s.kind != source.kind
        ):
            return False
        if not s.revision or s.revision < (source.revision or 0):
            return False
        if source.kind == "visualization" and (source.key or "").startswith("data:"):
            old, new = source.key.split(":"), (s.key or "").split(":")
            return (
                len(old) >= 3
                and old[2]
                and new[:1] == ["data"]
                and old[2:] == new[2:]
                or source.key == s.key
                and source.revision == s.revision
            )
        return s.key == source.key

    rows = [
        (SourceRef.model_validate(row["source"]), row["read_state"])
        for row in catalog["items"]
        if row["type"] == kind
    ]
    rows = [(s, state) for s, state in rows if same(s)]
    latest = max((s.revision for s, _ in rows), default=None)
    rows = [(s, state) for s, state in rows if s.revision == latest]
    exact = [
        row for row in rows if source.export_id and row[0].export_id == source.export_id
    ]
    if exact or (source.export_id and latest == source.revision):
        rows = exact
    if len(rows) != 1 or rows[0][1] not in ("ready", "partial"):
        raise ReportError(
            "source_ambiguous", "找不到唯一可用的原始资产，请重新选择", 409
        )
    return rows[0][0]


def owner(access, rid):
    a = access.actor
    return json.dumps(
        [
            a.workspace_id,
            a.project_id,
            a.task_id,
            a.user_id,
            rid,
            bool(access.credentials.grant),
        ]
    )


class Refresh:
    def __init__(self, snapshots, catalog):
        self.snapshots, self.catalog = snapshots, catalog
        self.db = snapshots.database
        self.db.migrate(
            "analysis_refresh",
            1,
            [
                "CREATE TABLE refresh_candidates (id TEXT PRIMARY KEY, owner TEXT NOT NULL, revision INTEGER NOT NULL, expires REAL NOT NULL, changes TEXT NOT NULL)"
            ],
        )

    async def preview(self, access, rid, doc, request, disconnected=None):
        actor, credentials = access.actor, access.credentials
        actor.require_edit()
        jobs = {j.key: j for j in doc.jobs}
        elements = {e.id: e for e in doc.elements}
        samples, catalogs, patches, changes = {}, {}, {}, []
        deadline = time.monotonic() + 180
        for key in dict.fromkeys(request.elements):
            e = elements.get(key)
            if (
                not e
                or not e.sources
                or not e.jobs
                or any(
                    e.settings.get(k)
                    for k in ("operation_id", "operation_ids", "metricChange")
                )
                or any(j not in jobs or not e.snapshots.get(j) for j in e.jobs)
            ):
                raise ReportError(
                    "refresh_incomplete",
                    "存在未固化或来源不完整的元素",
                    409,
                    element=key,
                )
            kind = COMPARISONS.get(binding(e), binding(e))
            if kind not in (
                "metric-curve",
                "key-metrics",
                "image",
                "video",
                "visualization",
                "scene3d",
                "table",
            ):
                raise ReportError("refresh_unsupported", "此元素不支持成组刷新", 422)
            common, data, refs = None, [], dict(e.snapshots)
            for job_key in e.jobs:
                job = jobs[job_key]
                sources = e.sources
                if any(s.kind in ("geometry", "visualization") for s in sources):
                    if job_key not in catalogs:
                        catalogs[job_key] = await self.catalog.catalog(
                            actor, credentials, job, "visualizations", refresh=True
                        )
                    sources = [resolve(catalogs[job_key], s, kind) for s in sources]
                if common is not None and common != sources:
                    raise ReportError("source_mismatch", "各作业的目标来源不一致", 409)
                common = sources
                previous = self.snapshots.read(actor, rid, refs[job_key])
                payload = dict(
                    job=job.model_dump(),
                    kind=kind,
                    sources=[s.model_dump() for s in sources],
                )
                digest = hashlib.sha256(
                    json.dumps(
                        [
                            owner(access, rid),
                            request.request_id,
                            request.expected_revision,
                            payload,
                        ],
                        sort_keys=True,
                    ).encode()
                ).hexdigest()
                if digest not in samples:
                    if time.monotonic() >= deadline or (
                        disconnected and await disconnected()
                    ):
                        raise ReportError(
                            "refresh_stopped", "已停止后续采集，原稿未修改", 409
                        )
                    op = await self.snapshots.create(
                        actor, credentials, rid, "group_" + digest, payload
                    )
                    while (
                        op["status"] in ("queued", "running")
                        and time.monotonic() < deadline
                    ):
                        if disconnected and await disconnected():
                            raise ReportError(
                                "refresh_stopped", "已停止后续采集，原稿未修改", 409
                            )
                        await asyncio.sleep(0.12)
                        op = self.snapshots.operation(actor, rid, op["id"])
                    if (
                        op["status"] != "succeeded"
                        or not op.get("snapshot_id")
                        or op["progress"].get("missing_input")
                    ):
                        raise ReportError(
                            "refresh_failed",
                            "未完成整组采集，保留原数据",
                            409,
                            job=job_key,
                            operation_id=op["id"],
                            state=op["status"],
                            reason=op.get("error_code"),
                        )
                    samples[digest] = op["snapshot_id"]
                snap = self.snapshots.read(actor, rid, samples[digest])
                meta, current = snap["provenance"], snap["data"]
                lines = current.get("series") or []
                if (
                    meta.get("missing_input")
                    or meta.get("truncated")
                    or current.get("truncated")
                    or meta.get("run_id") != job.run_id
                    or meta.get("version_id") != job.version_id
                    or snap["kind"] != kind
                    or [SourceRef.model_validate(s) for s in meta.get("sources", [])]
                    != sources
                    or kind == "metric-curve"
                    and (
                        len(lines) != len(sources)
                        or any(
                            s.get("complete") is False or not s.get("points")
                            for s in lines
                        )
                    )
                ):
                    raise ReportError(
                        "refresh_incomplete",
                        "采集不完整或来源不匹配",
                        409,
                        element=key,
                        job=job_key,
                    )
                refs[job_key] = snap["id"]
                data.append(current)
                changes.append(
                    dict(
                        element=e.id,
                        job=job.display_name or job.run_id or job_key,
                        source="、".join(
                            "VIS 工作区"
                            if s.kind == "geometry"
                            else s.key or s.path or s.kind
                            for s in sources
                        ),
                        before=summary(previous),
                        after=summary(snap),
                        changed=previous["data"] != current or e.sources != sources,
                        before_revisions=[s.revision for s in e.sources],
                        after_revisions=[s.revision for s in sources],
                    )
                )
            if e.type == "echarts":
                validate_chart(e, data)
            patches[key] = dict(snapshots=refs, sources=payload["sources"])
        await credentials.recheck()
        if (
            self.snapshots.reports.read(actor, rid)["revision"]
            != request.expected_revision
        ):
            raise ReportError(
                "revision_conflict", "采集期间草稿已更新，请重新预览", 409
            )
        cid, now = "refresh_" + uuid4().hex, time.time()
        with self.db.connect(write=True) as db:
            db.execute("DELETE FROM refresh_candidates WHERE expires<=?", (now,))
            db.execute(
                "INSERT INTO refresh_candidates VALUES(?,?,?,?,?)",
                (
                    cid,
                    owner(access, rid),
                    request.expected_revision,
                    now + 900,
                    json.dumps(patches),
                ),
            )
        return dict(
            candidate=cid,
            revision=request.expected_revision,
            expires_at=now + 900,
            changes=changes,
        )

    def restore(self, access, rid, doc, body):
        with self.db.connect() as db:
            row = db.execute(
                "SELECT changes FROM refresh_candidates WHERE id=? AND owner=? AND revision=? AND expires>?",
                (
                    body.candidate,
                    owner(access, rid),
                    body.expected_revision,
                    time.time(),
                ),
            ).fetchone()
        if not row:
            raise ReportError(
                "candidate_expired", "候选不存在、已过期或版本不同，请重新预览", 409
            )
        patches = json.loads(row["changes"])
        for el in doc.elements:
            if el.id in patches:
                change = patches[el.id]
                for sid in change["snapshots"].values():
                    self.snapshots.read(access.actor, rid, sid)
                el.sources = [SourceRef.model_validate(s) for s in change["sources"]]
                el.snapshots = change["snapshots"]
