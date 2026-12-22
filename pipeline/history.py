"""Tenant-scoped read models for the console: jobs, incidents, patches, events and platform status.

Lists are newest first and page by an opaque cursor over (time, id), so a page never shifts when new rows arrive.
"""

from __future__ import annotations

import base64
import binascii
from datetime import datetime
from uuid import UUID

from pipeline.persistence import Persistence

JOB_STATES = ("queued", "running", "succeeded", "dead", "cancelled")
WORKER_ALIVE_S = 45                          # a worker reports every 15 s
_SEVERITY = {"job.dead": "error", "release.rolled_back": "error", "approval.binding_mismatch": "error",
             "job.cancelled": "warning", "release.abort_requested": "warning", "release.swept": "warning",
             "credential.revoked": "warning", "incident.detected": "warning", "approval.requested": "warning",
             "job.succeeded": "success", "release.promoted": "success"}
_STATE_SEVERITY = {"promoted": "success", "rolled_back": "error", "unverified": "error", "aborted": "warning",
                   "rejected": "warning"}
_PROGRESS_SEVERITY = {"fail": "warning", "error": "error", "timeout": "error"}


def _severity_of(table: dict[str, str], value: object) -> str:
    """table's severity for an event body value; a missing value (None) or one that is not a string, such as a list a
    malformed body holds, is not a known state or status and is "info" instead of an unhashable-key TypeError."""
    return table.get(value, "info") if isinstance(value, str) else "info"


class BadCursor(ValueError):
    pass


def encode_cursor(at: datetime, row_id: UUID) -> str:
    return base64.urlsafe_b64encode(f"{at.isoformat()}|{row_id}".encode()).decode()


def decode_cursor(cursor: str | None) -> tuple[datetime | None, UUID | None]:
    if not cursor:
        return None, None
    try:
        at, _, row_id = base64.urlsafe_b64decode(cursor.encode()).decode().partition("|")
        when = datetime.fromisoformat(at)
        if when.tzinfo is None:
            raise ValueError
        return when, UUID(row_id)
    except (ValueError, binascii.Error) as exc:
        raise BadCursor("invalid page cursor") from exc


def _page(rows: list[dict], limit: int, column: str) -> dict:
    more = len(rows) > limit
    rows = rows[:limit]
    return {"items": rows, "next_cursor": encode_cursor(rows[-1][column], rows[-1]["id"]) if more else None}


def _gates(report: dict | None) -> dict | None:
    gates = (report or {}).get("gates")
    return {name: gate.get("status", "not_run") for name, gate in gates.items()} if isinstance(gates, dict) else None


def job_result(job: dict) -> str | None:
    """What a finished validation means. A job that ran is 'succeeded' even when a gate failed, so say both."""
    if job["kind"] != "target.validate" or job["state"] != "succeeded":
        return None
    gates = _gates(job["report"]) or {}
    if gates and all(status == "pass" for status in gates.values()):
        return "passed"
    return "not_validated" if all(status == "not_run" for status in gates.values()) else "failed"


_JOB_COLUMNS = """id, kind, state, attempts, max_attempts, payload, report, failure, requested_by, created_at,
                  started_at, finished_at, available_at, lease_until"""


def _job_view(row: dict, project: str | None = None) -> dict:
    payload = row["payload"]
    return {**{key: row[key] for key in ("id", "kind", "state", "attempts", "max_attempts", "failure", "requested_by",
                                         "created_at", "started_at", "finished_at")},
            "project": project or payload.get("project"), "patch_sha256": payload.get("patch_sha256"),
            "revision": payload.get("revision"), "release_id": payload.get("release_id"),
            "gates": _gates(row["report"]), "result": job_result(row)}


def list_jobs(database: Persistence, tenant: UUID, *, state: str | None = None, kind: str | None = None,
              project: str | None = None, cursor: str | None = None, limit: int = 25) -> dict:
    at, last = decode_cursor(cursor)
    with database.transaction(tenant) as conn:
        rows = conn.execute(
            f"""SELECT {_JOB_COLUMNS} FROM job WHERE tenant_id=%(tenant)s
                  AND (%(state)s::text IS NULL OR state=%(state)s) AND (%(kind)s::text IS NULL OR kind=%(kind)s)
                  AND (%(project)s::text IS NULL OR payload->>'project'=%(project)s
                       OR id IN (SELECT release_job_id FROM release_request WHERE tenant_id=%(tenant)s
                                 AND binding->>'project'=%(project)s))
                  AND (%(at)s::timestamptz IS NULL OR (created_at, id) < (%(at)s, %(last)s::uuid))
                ORDER BY created_at DESC, id DESC LIMIT %(limit)s""",
            {"tenant": tenant, "state": state, "kind": kind, "project": project, "at": at, "last": last,
             "limit": limit + 1}).fetchall()
        projects = _release_projects(conn, tenant, rows)
    page = _page(rows, limit, "created_at")
    page["items"] = [_job_view(row, projects.get(str(row["id"]))) for row in page["items"]]
    return page


def _release_projects(conn, tenant: UUID, rows: list[dict]) -> dict[str, str]:
    ids = [row["id"] for row in rows if row["kind"] == "target.release"]
    if not ids:
        return {}
    return {str(r["release_job_id"]): r["project"] for r in conn.execute(
        """SELECT release_job_id, binding->>'project' AS project FROM release_request
           WHERE tenant_id=%s AND release_job_id = ANY(%s)""", (tenant, ids))}


def job_detail(database: Persistence, tenant: UUID, job: UUID) -> dict | None:
    with database.transaction(tenant) as conn:
        row = conn.execute(f"SELECT {_JOB_COLUMNS} FROM job WHERE tenant_id=%s AND id=%s", (tenant, job)).fetchone()
        if row is None:
            return None
        timeline = conn.execute(
            """SELECT sequence, kind, recorded_at, body FROM event WHERE tenant_id=%s AND subject_id=%s
               ORDER BY sequence DESC LIMIT 200""", (tenant, job)).fetchall()
        releases = conn.execute(
            """SELECT id, state, created_at FROM release_request WHERE tenant_id=%s
               AND (validation_job_id=%s OR release_job_id=%s) ORDER BY created_at DESC LIMIT 20""",
            (tenant, job, job)).fetchall()
        projects = _release_projects(conn, tenant, [row])
    return {**_job_view(row, projects.get(str(job))), "report": row["report"], "releases": releases,
            "timeline": [event_view(event) for event in reversed(timeline)]}


# --------------------------------------------------------------------------- events

def event_view(event: dict) -> dict:
    kind, body = event["kind"], event.get("body") or {}
    severity = _SEVERITY.get(kind, "info")
    if kind == "release.state_changed":
        severity = _severity_of(_STATE_SEVERITY, body.get("to"))
    elif kind == "job.queued" and body.get("reason"):
        severity = "warning"                                       # requeued after a failure or a lost lease
    elif kind == "job.progress":
        severity = _severity_of(_PROGRESS_SEVERITY, body.get("status"))
        if body.get("step") == "baseline" and body.get("status") == "fail":
            severity = "info"                                      # the unpatched source is supposed to fail
    return {**event, "severity": severity}


def event_history(database: Persistence, tenant: UUID, *, before: int | None = None, limit: int = 50,
                  subject: UUID | None = None, area: str | None = None) -> dict:
    """Newest first. head is the newest event of the tenant in the same snapshot: a stream opened with
    Last-Event-ID: head continues exactly where this page ends, with no gap and no repeat."""
    with database.transaction(tenant) as conn:
        rows = conn.execute(
            """WITH head AS (SELECT COALESCE(max(sequence), 0) AS n FROM event WHERE tenant_id=%(tenant)s)
               SELECT e.sequence, e.kind, e.subject_id, e.recorded_at, e.body, head.n AS head
               FROM head LEFT JOIN LATERAL (
                   SELECT * FROM event WHERE tenant_id=%(tenant)s AND sequence <= head.n
                     AND (%(before)s::bigint IS NULL OR sequence < %(before)s)
                     AND (%(subject)s::uuid IS NULL OR subject_id=%(subject)s)
                     AND (%(area)s::text IS NULL OR kind LIKE %(area)s || '.%%')
                   ORDER BY sequence DESC LIMIT %(limit)s) e ON true ORDER BY e.sequence DESC""",
            {"tenant": tenant, "before": before, "subject": subject, "area": area, "limit": limit + 1}).fetchall()
    head = rows[0]["head"]
    events = [{k: v for k, v in row.items() if k != "head"} for row in rows if row["sequence"] is not None]
    more, events = len(events) > limit, events[:limit]
    return {"items": [event_view(e) for e in events], "head": head,
            "next_before": events[-1]["sequence"] if more else None}


# --------------------------------------------------------------------------- incidents and patches

def list_incidents(database: Persistence, tenant: UUID, *, project: str | None = None, cursor: str | None = None,
                   limit: int = 25) -> dict:
    at, last = decode_cursor(cursor)
    with database.transaction(tenant) as conn:
        rows = conn.execute(
            """SELECT i.id, p.slug AS project, i.observed_at, i.observation FROM incident i
               JOIN project p ON p.tenant_id=i.tenant_id AND p.id=i.project_id
               WHERE i.tenant_id=%s AND (%s::text IS NULL OR p.slug=%s)
                 AND (%s::timestamptz IS NULL OR (i.observed_at, i.id) < (%s, %s::uuid))
               ORDER BY i.observed_at DESC, i.id DESC LIMIT %s""",
            (tenant, project, project, at, at, last, limit + 1)).fetchall()
    return _page(rows, limit, "observed_at")


def list_patches(database: Persistence, tenant: UUID, *, project: str | None = None, limit: int = 50) -> list[dict]:
    with database.transaction(tenant) as conn:
        return conn.execute(
            """SELECT u.sha256, u.filename, p.slug AS project, u.revision, u.uploaded_by, u.uploaded_at,
                      octet_length(u.content) AS size_bytes, j.id AS job_id, j.state AS job_state
               FROM patch u JOIN project p ON p.tenant_id=u.tenant_id AND p.id=u.project_id
               LEFT JOIN LATERAL (SELECT id, state FROM job WHERE tenant_id=u.tenant_id AND kind='target.validate'
                   AND payload->>'patch_sha256'=u.sha256 AND payload->>'project'=p.slug
                   ORDER BY created_at DESC LIMIT 1) j ON true
               WHERE u.tenant_id=%s AND (%s::text IS NULL OR p.slug=%s) ORDER BY u.uploaded_at DESC LIMIT %s""",
            (tenant, project, project, limit)).fetchall()


# --------------------------------------------------------------------------- status

def platform_status(database: Persistence, tenant: UUID) -> dict:
    """What an operator needs to see at a glance, counted from durable state."""
    with database.transaction(tenant) as conn:
        jobs = {row["state"]: row["n"] for row in conn.execute(
            "SELECT state, count(*) AS n FROM job WHERE tenant_id=%s GROUP BY state", (tenant,))}
        releases = {row["state"]: row["n"] for row in conn.execute(
            "SELECT state, count(*) AS n FROM release_request WHERE tenant_id=%s GROUP BY state", (tenant,))}
        queue = conn.execute(
            """SELECT extract(epoch FROM now() - min(available_at)) AS oldest_queued_s FROM job
               WHERE tenant_id=%s AND state='queued' AND available_at <= now()""", (tenant,)).fetchone()
        verdicts = {row["result"]: row["n"] for row in conn.execute(
            """SELECT CASE WHEN report->'gates'->'V3'->>'status'='pass' THEN 'passed'
                           WHEN COALESCE(report->'gates'->'V0'->>'status','not_run')='not_run' THEN 'not_validated'
                           ELSE 'failed' END AS result, count(*) AS n
               FROM job WHERE tenant_id=%s AND kind='target.validate' AND state='succeeded' GROUP BY 1""", (tenant,))}
        workers = conn.execute(
            """SELECT id, host, kinds, started_at, last_seen_at,
                      stopped_at IS NULL AND last_seen_at > now() - (%s * interval '1 second') AS alive
               FROM worker WHERE tenant_id=%s ORDER BY last_seen_at DESC LIMIT 10""", (WORKER_ALIVE_S, tenant)).fetchall()
        incidents = conn.execute("SELECT count(*) AS n FROM incident WHERE tenant_id=%s", (tenant,)).fetchone()["n"]
    oldest = queue["oldest_queued_s"]
    alive = any(worker["alive"] for worker in workers)
    waiting = jobs.get("queued", 0) + jobs.get("running", 0)
    problems = []
    if not alive:
        problems.append("no worker is running" + (", queued work will wait" if waiting else ""))
    elif oldest is not None and oldest > 120 and not jobs.get("running"):
        problems.append(f"work has waited {int(oldest)} s although a worker is running")
    if releases.get("unverified"):
        problems.append(f"{releases['unverified']} release(s) ended unverified and need a manual check")
    return {"jobs": jobs, "releases": releases, "validations": verdicts, "incidents": incidents, "workers": workers,
            "worker_alive": alive, "oldest_queued_s": None if oldest is None else round(float(oldest), 1),
            "problems": problems}
