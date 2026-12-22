"""Authenticated release requests, content-bound approvals and the release worker.

    request_release()   operator: a SUCCEEDED target.validate job of a release-enabled project; the decision is
                        recomputed with decide.POLICY (decide-v3) from the persisted gate report and the staged patch
                        bytes. REJECT
                        never creates a release. The binding (project, revision, manifest, validation job, patch,
                        policy, decision, environment) is stored with its SHA-256.
    decide_approval()   reviewer (role reviewer only) with a provisioned subject, not the requester, echoing
                        binding_sha256.
                        Approve queues one target.release job in the same transaction; reject is terminal.
    request_abort()     operator: aborts a release that has not started; on a running release it sets the abort marker,
                        which the worker checks immediately before the cutover (nothing changes then) and after every
                        check of the health window (the previous image is restored). A rollback is never interrupted.
    release_handler()   worker: holds the lab lock for the whole release, re-verifies every precondition, rebuilds the
                        patched pinned source, and runs the existing adapter pipeline.deploy.release(). The cutover
                        intent (both image IDs) is committed before the cutover. A retried job whose release is
                        already running belongs to a worker that died: it is reconciled, never re-run blind.

There is one lab environment: the single Docker lab of pipeline.deploy (one autoimmune-app container, one host
port, one lab lock). Releases of different projects or tenants are serialised by that lock; they are not isolated
from each other. Operator-staged patches carry no diagnosis, and release_decision() passes only the "gates" section,
so the overfitting check counts as not run; decide-v3 therefore escalates them. A release skips human approval only
when the decision is AUTO_APPLY and the operator registry enabled auto_apply for the project, which cannot happen
while both of those hold: every API release needs a human approval.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import wraps
from pathlib import Path
from typing import Protocol
from uuid import UUID, uuid4

from pipeline import decide, deploy, sandbox
from pipeline.artifacts import ArtifactError
from pipeline.jobs import QueueConflict, QueueFull
from pipeline.persistence import Persistence, append_event
from pipeline.targets import materialize, source_entries

ENVIRONMENT = "order-service-lab"
APPROVAL_TTL_S = 3600
LAB_WAIT_S = 900
TERMINAL = frozenset({"promoted", "rolled_back", "aborted", "rejected", "unverified"})
_STATE_FOR_OUTCOME = {"promoted": "promoted", "rolled_back": "rolled_back"}


class ReleaseError(Exception):
    """A refused release operation: HTTP status, stable code and a message safe to show the caller."""

    def __init__(self, status: int, code: str, detail: str):
        super().__init__(detail)
        self.status, self.code, self.detail = status, code, detail


@dataclass(frozen=True)
class ReleaseConfig:
    environment: str
    auto_apply: bool = False

    @classmethod
    def from_registry(cls, entry, adapter: str) -> ReleaseConfig:
        if not isinstance(entry, dict) or not set(entry) <= {"environment", "auto_apply"} or "environment" not in entry:
            raise ValueError("release entries require environment and allow only auto_apply")
        if entry["environment"] != ENVIRONMENT or adapter != "java-maven":
            raise ValueError(f"only java-maven targets can use the {ENVIRONMENT} release environment")
        if type(entry.get("auto_apply", False)) is not bool:
            raise ValueError("release auto_apply must be a boolean")
        return cls(entry["environment"], entry.get("auto_apply", False))


def canonical_sha256(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def release_decision(report: dict, diff: str, config: dict) -> dict:
    """decide.POLICY (decide-v3) over the persisted V0-V3 gates and the staged diff. No diagnosis exists for an
    operator-staged patch, and the overfitting check (the gate report's top-level "overfit" entry) is not passed in,
    so it counts as not run."""
    return decide.decide(report.get("gates") or {}, None, decide.patch_meta(diff), config).to_dict()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _again_after_a_deadlock(operation):
    """Lock order of every transaction here: requests, queue, release row, job row, events. Kept to, no two of them
    can wait for each other. Should one still be picked as a deadlock victim, PostgreSQL undid all of it, so it is
    run once more."""
    @wraps(operation)
    def attempt(*args, **kwargs):
        from psycopg.errors import DeadlockDetected

        try:
            return operation(*args, **kwargs)
        except DeadlockDetected:
            return operation(*args, **kwargs)
    return attempt


def _event(conn, tenant: UUID, kind: str, release: UUID, body: dict) -> None:
    append_event(conn, tenant, kind, release, {"release_id": str(release), **body})


def _set_state(conn, tenant: UUID, release: UUID, old: str, new: str, **fields) -> bool:
    from psycopg.types.json import Jsonb

    columns = "".join(f", {name}=%s" for name in fields)
    values = [Jsonb(v) if isinstance(v, (dict, list)) else v for v in fields.values()]
    changed = conn.execute(
        f"UPDATE release_request SET state=%s, updated_at=now(){columns} WHERE tenant_id=%s AND id=%s AND state=%s",
        (new, *values, tenant, release, old),
    ).rowcount == 1
    if changed:
        _event(conn, tenant, "release.state_changed", release, {"from": old, "to": new,
                                                                "reason": (fields.get("outcome") or {}).get("reason")})
    return changed


def _load(conn, tenant: UUID, release: UUID, lock: bool = False) -> dict | None:
    return conn.execute(
        "SELECT * FROM release_request WHERE tenant_id=%s AND id=%s" + (" FOR UPDATE" if lock else ""),
        (tenant, release),
    ).fetchone()


def public_view(row: dict, approval: dict | None) -> dict:
    keys = ("id", "project_id", "validation_job_id", "requested_by", "environment", "binding", "binding_sha256",
            "decision", "state", "release_job_id", "abort_requested_at", "cutover_intent", "outcome", "created_at",
            "updated_at")
    view = {key: row[key] for key in keys}
    view["approval"] = None if approval is None else {
        key: approval[key] for key in ("reviewer", "verdict", "comment", "recorded_at", "expires_at", "consumed_at")}
    return view


def get_release(database: Persistence, tenant: UUID, release: UUID) -> dict | None:
    with database.transaction(tenant) as conn:
        row = _load(conn, tenant, release)
        if row is None:
            return None
        approval = conn.execute("SELECT * FROM release_approval WHERE tenant_id=%s AND release_id=%s",
                                (tenant, release)).fetchone()
    return public_view(row, approval)


def _current_view(database: Persistence, tenant: UUID, release: UUID) -> dict:
    """The release as it stands after a change committed. No code path deletes a release_request row, but if one is
    gone (removed by hand, a restore) the caller gets the same 404 as for an unknown release, not a 200 with null."""
    view = get_release(database, tenant, release)
    if view is None:
        raise ReleaseError(404, "not_found", "release does not exist")
    return view


def implications(row: dict) -> list[str]:
    """What approving this release would do, in the words the reviewer sees."""
    notes = [f"Approving queues one deployment to {row['environment']}; it replaces the running application.",
             "The new image is smoke-tested first, then watched over the health window. A breach restores the "
             "previous image automatically.",
             f"The approval expires {APPROVAL_TTL_S // 60} minutes after it is given and can be used once."]
    if (row["decision"] or {}).get("decision") == "ESCALATE":
        notes.insert(0, "The policy did not clear this patch for automatic release, so a person must decide.")
    return notes


def release_evidence(database: Persistence, tenant: UUID, release: UUID, store) -> dict | None:
    """Everything a reviewer decides on, read from the exact records the binding names."""
    from pipeline.history import event_view
    from pipeline.patches import summary

    with database.transaction(tenant) as conn:
        row = _load(conn, tenant, release)
        if row is None:
            return None
        approval = conn.execute("SELECT * FROM release_approval WHERE tenant_id=%s AND release_id=%s",
                                (tenant, release)).fetchone()
        job = conn.execute("SELECT id, state, report, requested_by, created_at, started_at, finished_at FROM job "
                           "WHERE tenant_id=%s AND id=%s", (tenant, row["validation_job_id"])).fetchone()
        timeline = conn.execute("""SELECT sequence, kind, recorded_at, body FROM event WHERE tenant_id=%s
                                   AND subject_id=%s ORDER BY sequence LIMIT 200""", (tenant, release)).fetchall()
    binding, problems, diff, changed = row["binding"], [], None, None
    try:
        diff = store.read(binding["patch_sha256"]).decode("utf-8")
        changed = summary(diff)
    except Exception:
        problems.append("The patch could not be read or does not match its digest.")
    if job is None or canonical_sha256(job["report"]) != binding.get("report_sha256"):
        problems.append("The validation evidence is not the evidence this release was requested with. Request it again.")
    if canonical_sha256(binding) != row["binding_sha256"]:
        problems.append("The stored binding does not match its digest.")
    return {"release": public_view(row, approval), "validation": job, "diff": diff, "changes": changed,
            "integrity_problems": problems, "implications": implications(row),
            "timeline": [event_view(event) for event in timeline]}


def list_releases(database: Persistence, tenant: UUID, limit: int = 50) -> list[dict]:
    with database.transaction(tenant) as conn:
        rows = conn.execute(
            """SELECT r.*, a.reviewer, a.verdict, a.comment, a.recorded_at, a.expires_at, a.consumed_at
               FROM release_request r LEFT JOIN release_approval a
                 ON a.tenant_id = r.tenant_id AND a.release_id = r.id
               WHERE r.tenant_id=%s ORDER BY r.created_at DESC, r.id LIMIT %s""", (tenant, limit),
        ).fetchall()
    return [public_view(row, row if row["verdict"] is not None else None) for row in rows]


@_again_after_a_deadlock
def request_release(database: Persistence, queue, tenant: UUID, subject: str, project: dict, registered,
                    manifest_sha256: str, validation_job: UUID, key: str, store, config: dict) -> dict:
    """Create (or return, for the same idempotency key) a release request. registered is a worker RegisteredTarget
    whose release config is set; store is the tenant's runtime ArtifactStore holding the staged patch."""
    from psycopg import errors

    spec = registered.spec
    # The patch is read first: it may be stored in the database too, and a request that waits for a second connection
    # while it holds one and the lock below can leave every other request without any.
    with database.transaction(tenant) as conn:
        named = conn.execute("SELECT payload->>'patch_sha256' AS sha256 FROM job WHERE tenant_id=%s AND id=%s",
                             (tenant, validation_job)).fetchone()
    try:
        patch = store.read(named["sha256"]) if named and named["sha256"] else None
    except (ArtifactError, OSError):
        patch = None                                                # refused below, after the checks that explain more
    with database.transaction(tenant) as conn:
        # Requests of one tenant are handled one at a time, so a concurrent repeat finds the release it repeats.
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 2))", (str(tenant),))
        prior = conn.execute("SELECT * FROM release_request WHERE tenant_id=%s AND idempotency_key=%s",
                             (tenant, key)).fetchone()
        if prior is not None:
            if prior["validation_job_id"] != validation_job or prior["project_id"] != project["id"]:
                raise ReleaseError(409, "idempotency_key_reused", "idempotency key is bound to a different release")
            return {"id": prior["id"], "state": prior["state"], "created": False}
        job = conn.execute("SELECT kind,state,payload,report FROM job WHERE tenant_id=%s AND id=%s",
                           (tenant, validation_job)).fetchone()
        if job is None or job["kind"] != "target.validate" or job["payload"].get("project") != spec.slug:
            raise ReleaseError(404, "validation_not_found", "validation job does not exist for this project")
        if job["state"] != "succeeded" or not isinstance(job["report"], dict):
            raise ReleaseError(409, "validation_incomplete", "validation job has no completed validation record")
        payload, report = job["payload"], job["report"]
        if (payload.get("revision") != spec.revision or payload.get("manifest_sha256") != manifest_sha256
                or report.get("revision") != spec.revision or report.get("deployed") is not False):
            raise ReleaseError(409, "validation_stale", "validation evidence does not match the registered revision")
        if patch is None:
            raise ReleaseError(409, "patch_mismatch", "staged patch could not be verified")
        if hashlib.sha256(patch).hexdigest() != payload.get("patch_sha256"):
            raise ReleaseError(409, "patch_mismatch", "staged patch does not match the validated patch")
        decision = release_decision(report, patch.decode("utf-8"), config)
        if decision["decision"] == "REJECT":
            raise ReleaseError(422, "decision_reject", "REJECT candidates are never released: "
                               + "; ".join(decision["reasons"]))
        binding = {"tenant_id": str(tenant), "project_id": str(project["id"]), "project": spec.slug,
                   "revision": spec.revision, "manifest_sha256": manifest_sha256,
                   "validation_job_id": str(validation_job), "patch_sha256": payload["patch_sha256"],
                   "report_sha256": canonical_sha256(report),
                   "policy_version": decision["policy_version"], "decision": decision["decision"],
                   "environment": registered.release.environment}
        auto = decision["decision"] == "AUTO_APPLY" and registered.release.auto_apply
        if auto:
            queue.lock(conn, tenant)
        release = uuid4()
        from psycopg.types.json import Jsonb
        try:
            with conn.transaction():
                conn.execute(
                    """INSERT INTO release_request (tenant_id,id,project_id,validation_job_id,idempotency_key,
                           requested_by,environment,binding,binding_sha256,decision,state)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'awaiting_approval')""",
                    (tenant, release, project["id"], validation_job, key, subject, registered.release.environment,
                     Jsonb(binding), canonical_sha256(binding), Jsonb(decision)),
                )
        except errors.UniqueViolation as exc:
            raise ReleaseError(409, "duplicate_release", "this validated candidate already has a release") from exc
        _event(conn, tenant, "release.requested", release,
               {"decision": decision["decision"], "binding_sha256": canonical_sha256(binding)})
        if auto:
            _queue_release(conn, queue, tenant, release, binding, "auto_apply", subject)
            return {"id": release, "state": "queued", "created": True}
        _event(conn, tenant, "approval.requested", release, {"reasons": decision["reasons"]})
        return {"id": release, "state": "awaiting_approval", "created": True}


def _queue_release(conn, queue, tenant: UUID, release: UUID, binding: dict, basis: str,
                   requested_by: str | None = None) -> None:
    from psycopg import errors

    payload = {"release_id": str(release), "binding_sha256": canonical_sha256(binding)}
    try:
        with conn.transaction():
            job = queue.enqueue_in(conn, tenant, "target.release", f"release:{release}", payload, attempts=3,
                                   requested_by=requested_by)
            if not _set_state(conn, tenant, release, "awaiting_approval", "queued", release_job_id=job):
                raise ReleaseError(409, "illegal_transition", "release is no longer awaiting approval")
    except errors.UniqueViolation as exc:
        raise ReleaseError(409, "release_in_progress", "another release is queued or running in this environment") \
            from exc
    except QueueFull as exc:                     # the same limit /v1/jobs reports as 429; never an HTTP 500
        raise ReleaseError(429, "queue_full", "the tenant job queue is full; try again later") from exc
    except QueueConflict as exc:                 # a job queued before the API reserved the prefix release:
        raise ReleaseError(409, "queue_conflict", "another job already uses this release's idempotency key; abort this "
                                                  "release and request it again") from exc
    _event(conn, tenant, "release.queued", release, {"basis": basis, "job_id": str(job)})


@_again_after_a_deadlock
def decide_approval(database: Persistence, queue, tenant: UUID, subject: str | None, role: str, release: UUID,
                    verdict: str, seen: str, comment: str = "") -> dict:
    if role != "reviewer":                       # P02 approveCandidate/rejectCandidate: reviewers only
        raise ReleaseError(403, "forbidden", "reviewer role required")
    if not subject:
        raise ReleaseError(403, "forbidden", "approvals require a credential with a provisioned subject")
    if verdict not in ("approve", "reject"):
        raise ReleaseError(422, "invalid_verdict", "verdict must be approve or reject")
    mismatch = None
    with database.transaction(tenant) as conn:
        if verdict == "approve":
            queue.lock(conn, tenant)
        row = _load(conn, tenant, release, lock=True)
        if row is None:
            raise ReleaseError(404, "not_found", "release does not exist")
        if row["requested_by"] == subject:
            raise ReleaseError(403, "separation_of_duties", "the requester cannot approve their own release")
        if row["state"] != "awaiting_approval":
            raise ReleaseError(409, "illegal_transition", f"release is {row['state']}, not awaiting approval")
        if seen != row["binding_sha256"]:
            mismatch = row["binding_sha256"]
        elif verdict == "approve" and not _evidence_unchanged(conn, tenant, row):
            raise ReleaseError(409, "evidence_changed", "the validation evidence is not the evidence this release was "
                                                        "requested with; request the release again")
        else:
            conn.execute(
                """INSERT INTO release_approval (tenant_id,release_id,id,reviewer,verdict,binding_sha256_seen,comment,
                       expires_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                (tenant, release, uuid4(), subject, verdict, seen, comment, _now() + timedelta(seconds=APPROVAL_TTL_S)),
            )
            _event(conn, tenant, "approval.decided", release, {"verdict": verdict, "reviewer": subject})
            if verdict == "reject":
                _set_state(conn, tenant, release, "awaiting_approval", "rejected",
                           outcome={"outcome": "human_rejected", "reason": f"rejected by {subject}"})
            else:
                _queue_release(conn, queue, tenant, release, row["binding"], "approved", row["requested_by"])
    if mismatch is not None:
        with database.transaction(tenant) as conn:               # audit the refused verdict separately
            _event(conn, tenant, "approval.binding_mismatch", release, {"reviewer": subject, "seen": seen})
        raise ReleaseError(409, "binding_mismatch", "approval does not echo the current release binding")
    return _current_view(database, tenant, release)


def _evidence_unchanged(conn, tenant: UUID, row: dict) -> bool:
    job = conn.execute("SELECT report FROM job WHERE tenant_id=%s AND id=%s",
                       (tenant, row["validation_job_id"])).fetchone()
    return job is not None and canonical_sha256(job["report"]) == row["binding"].get("report_sha256")


@_again_after_a_deadlock
def request_abort(database: Persistence, queue, tenant: UUID, subject: str | None, release: UUID) -> dict:
    with database.transaction(tenant) as conn:
        row = _load(conn, tenant, release, lock=True)
        if row is None:
            raise ReleaseError(404, "not_found", "release does not exist")
        if row["state"] in TERMINAL:
            raise ReleaseError(409, "illegal_transition", f"release is already {row['state']}")
        conn.execute("UPDATE release_request SET abort_requested_at=now(), updated_at=now() "
                     "WHERE tenant_id=%s AND id=%s AND abort_requested_at IS NULL", (tenant, release))
        waiting = row["state"] in ("awaiting_approval", "queued")
        if waiting and row["release_job_id"] is not None:          # before any event: a worker claims in this order too
            conn.execute("UPDATE job SET state='cancelled', finished_at=now() "
                         "WHERE tenant_id=%s AND id=%s AND state='queued'", (tenant, row["release_job_id"]))
        _event(conn, tenant, "release.abort_requested", release, {"by": subject})
        if waiting:
            _set_state(conn, tenant, release, row["state"], "aborted",
                       outcome={"outcome": "aborted", "reason": f"abort requested by {subject} before the release "
                                                                 "started"})
    return _current_view(database, tenant, release)


# --------------------------------------------------------------------------- worker

def _acquire_lab(owner: str, wait_s: float):
    """The lab lock with take_over: a container labelled by an earlier release may be replaced, because this process
    holds the lock. Which earlier containers may be replaced is decided from durable state by _handover_problem()."""
    deadline = time.monotonic() + wait_s
    while True:
        try:
            return deploy.LabLock(owner, take_over=True).acquire()
        except deploy.LabBusy:
            if time.monotonic() >= deadline:
                raise
            time.sleep(2)


def _preflight(conn, tenant: UUID, row: dict, registered, manifest_sha256: str | None,
               patch: bytes | None) -> list[str]:
    """Every release precondition, recomputed by the worker from durable state and the operator registry."""
    problems = []
    binding = row["binding"]
    if canonical_sha256(binding) != row["binding_sha256"]:
        problems.append("stored binding does not match its digest")
    if registered is None or registered.release is None:
        return problems + ["project is not release-enabled for this tenant in the worker registry"]
    spec = registered.spec
    if (binding.get("revision"), binding.get("manifest_sha256"), binding.get("environment")) != (
            spec.revision, manifest_sha256, registered.release.environment):
        problems.append("registered revision, manifest or environment changed after the request")
    job = conn.execute("SELECT kind,state,payload,report FROM job WHERE tenant_id=%s AND id=%s",
                       (tenant, row["validation_job_id"])).fetchone()
    if job is None or job["kind"] != "target.validate" or job["state"] != "succeeded":
        problems.append("validation evidence is missing or not succeeded")
    elif job["payload"].get("patch_sha256") != binding.get("patch_sha256"):
        problems.append("validation job is bound to a different patch")
    elif canonical_sha256(job["report"]) != binding.get("report_sha256"):
        problems.append("validation evidence is not the evidence this release was approved for")
    if patch is None or hashlib.sha256(patch).hexdigest() != binding.get("patch_sha256"):
        problems.append("staged patch bytes do not match the bound patch digest")
    elif job is not None and isinstance(job.get("report"), dict):
        decision = release_decision(job["report"], patch.decode("utf-8"), deploy.load_config())
        if (decision["decision"], decision["policy_version"]) != (binding.get("decision"),
                                                                  binding.get("policy_version")):
            problems.append("recomputed decision or policy version differs from the bound decision")
    approval = conn.execute("SELECT * FROM release_approval WHERE tenant_id=%s AND release_id=%s",
                            (tenant, row["id"])).fetchone()
    if binding.get("decision") != "AUTO_APPLY" or not registered.release.auto_apply:
        if approval is None or approval["verdict"] != "approve":
            problems.append("required human approval is missing")
        elif approval["binding_sha256_seen"] != row["binding_sha256"]:
            problems.append("approval is bound to a different candidate")
        elif approval["expires_at"] <= _now():
            problems.append("approval expired")
    if row["abort_requested_at"] is not None:
        problems.append("abort requested")
    if deploy._release_paused():
        problems.append("release kill switch is engaged")
    return problems


def _app_owner(info: dict) -> tuple[str | None, str | None]:
    labels = deploy._autoimmune_labels(info)
    return labels.get(deploy.LABEL_RUN), labels.get(deploy.LABEL_ROLE)


def _handover_problem(database: Persistence, tenant: UUID) -> str | None:
    """None when the running lab app may be replaced: a baseline, or the verified result of an earlier release of this
    tenant (promoted, or rolled back) still serving exactly the image ID that release recorded. Anything else (another
    tenant's release, a benchmark run, a container started by hand, unreadable labels) is left untouched."""
    info = deploy.container_info(deploy.APP_CONTAINER)
    if info is None or not info.get("running"):
        return None                                       # the adapter itself refuses: nothing to roll back to
    if not info.get("labels_known", True):
        return "the running lab app has unreadable labels"
    owner, role = _app_owner(info)
    if role == "baseline" or (owner is None and deploy._unlabelled_baseline(info)):
        return None
    if owner and owner.startswith("release-"):
        try:
            earlier = UUID(owner[len("release-"):])
        except ValueError:
            earlier = None
        if earlier is not None:
            with database.transaction(tenant) as conn:
                prior = conn.execute("SELECT state, outcome FROM release_request WHERE tenant_id=%s AND id=%s",
                                     (tenant, earlier)).fetchone()
            outcome = (prior or {}).get("outcome") or {}
            verified = (prior is not None and outcome.get("image_id") == info.get("image_id")
                        and ((prior["state"] == "promoted" and outcome.get("promotion_verified") is True)
                             or (prior["state"] == "rolled_back" and outcome.get("rollback_verified") is True)))
            if verified:
                return None
    return (f"the lab app {info.get('image')} ({info.get('image_id')}) belongs to {owner!r} (role {role!r}), which is "
            "neither a baseline nor a verified release of this tenant")


def _approval_record(row: dict, approval: dict | None) -> dict | None:
    if approval is None:
        return None
    return {"answer": approval["verdict"], "approval_source": "human_api", "user": approval["reviewer"],
            "time": approval["recorded_at"].isoformat(), "prompt_complete": True, "candidate_id": str(row["id"]),
            "patch_sha256": row["binding"]["patch_sha256"], "policy_version": row["binding"]["policy_version"],
            "binding_sha256": row["binding_sha256"]}


def _state_for(outcome: dict) -> str:
    kind = outcome.get("outcome")
    state = _STATE_FOR_OUTCOME.get(kind) if isinstance(kind, str) else None
    if state is not None:
        return state
    if outcome.get("outcome") == "invalid_window":
        return "rolled_back" if outcome.get("rollback_verified") is True else "unverified"
    if outcome.get("deployed") is False:
        return "aborted"
    return "unverified"


def _read_json(path: Path) -> dict | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _remove_own_smoke_container(release: UUID) -> bool:
    """A worker killed during the smoke test, or a docker stall in its cleanup, leaves autoimmune-candidate running
    the candidate build. Remove it only when its labels say it is this release's smoke container; anything else is
    left untouched. The caller holds the lab lock. Never raises: a docker failure here must not block recording the
    release outcome, and a container left behind is cleared by the next smoke test (deploy.smoke_test)."""
    try:
        info = deploy.container_info(deploy.CANDIDATE_CONTAINER)
        if info is None or not info.get("labels_known", True) or _app_owner(info) != (f"release-{release}", "smoke"):
            return False
        return deploy._docker(["rm", "-f", deploy.CANDIDATE_CONTAINER]).returncode == 0
    except Exception:
        return False


def _reconcile(database: Persistence, tenant: UUID, row: dict, run_dir: Path) -> dict:
    """The release was running when its worker died. This process holds the lab lock, so that worker is gone."""
    release = row["id"]
    smoke_removed = _remove_own_smoke_container(release)
    intent = row["cutover_intent"]
    if intent is None:
        outcome = {"outcome": "aborted", "deployed": False, "reconciled": True,
                   "reason": "release worker was interrupted before the cutover; nothing was cut over"}
    else:
        record = _read_json(run_dir / "deploy.json") or {}
        running = deploy.running_image_id()
        cfg = deploy.load_config()
        info = deploy.container_info(deploy.APP_CONTAINER) or {}
        owner, _ = _app_owner(info) if info.get("labels_known", True) else ("unknown", None)
        if running is not None and running not in (intent["new_image_id"], intent["previous_image_id"]) \
                and owner != f"release-{release}":
            outcome = {"outcome": "rollback_unverified", "deployed": True, "reconciled": True,
                       "rollback_verified": False, "image_id": running,
                       "reason": f"after the interruption the lab serves {info.get('image')} owned by {owner!r}; it "
                                 "was left untouched and needs a manual reconcile"}
        elif (record.get("outcome") == "promoted" and running == intent["new_image_id"]
                and deploy._health(cfg).get("ok")):
            outcome = {"outcome": "promoted", "deployed": True, "reconciled": True, "promotion_verified": True,
                       "image_id": running, "reason": "worker died after a verified promotion; candidate verified "
                                                      "running and healthy"}
        else:
            prep = {key: intent.get(key) for key in ("previous_image", "previous_image_id", "new_image",
                                                       "pre_cutover")}
            breach = {"breaches": ["release worker interrupted after the cutover: the health window is incomplete"]}
            rb = deploy.rollback(prep, breach, time.monotonic(), cfg)
            deploy._write_json(run_dir / "rollback.json", rb)
            outcome = {"outcome": "rolled_back" if rb["verified"] else "rollback_unverified", "deployed": True,
                       "reconciled": True, "rollback_verified": rb["verified"], "image_id": intent["previous_image_id"],
                       "recovery_s": rb.get("seconds_breach_to_restored"), "reason": breach["breaches"][0]}
    outcome["smoke_container_removed"] = smoke_removed
    state = _state_for(outcome)
    with database.transaction(tenant) as conn:
        if _set_state(conn, tenant, release, "running", state, outcome=outcome) and state in ("promoted", "rolled_back"):
            _event(conn, tenant, f"release.{state}", release, {"image_id": outcome.get("image_id"),
                                                                "recovery_s": outcome.get("recovery_s"), "reconciled": True})
    return {"release_id": str(release), "state": state, "outcome": outcome}


class Registry(Protocol):
    """A dict of registered targets, or the worker's TenantRegistry."""

    def get(self, slug: str, /): ...


def release_handler(database: Persistence, tenant: UUID, registry: Registry, store, artifact_root: Path,
                    manifest_digest, *, lab_wait_s: float = LAB_WAIT_S):
    """target.release job handler for one worker tenant. manifest_digest(spec) is the worker's manifest hash."""

    def execute(payload: dict) -> dict:
        if set(payload) != {"release_id", "binding_sha256"}:
            raise ValueError("invalid release payload")
        release = UUID(payload["release_id"])
        run_id = f"release-{release}"
        run_dir = artifact_root / str(tenant) / "releases" / str(release)
        run_dir.mkdir(parents=True, exist_ok=True)
        lock = _acquire_lab(run_id, lab_wait_s)
        try:
            return _execute(release, run_id, run_dir, payload["binding_sha256"])
        finally:
            lock.release()

    def _execute(release: UUID, run_id: str, run_dir: Path, binding_sha256: str) -> dict:
        with database.transaction(tenant) as conn:
            row = _load(conn, tenant, release)
        if row is None or row["binding_sha256"] != binding_sha256:
            raise ValueError("release payload does not match a stored release")
        if row["state"] in TERMINAL:
            return {"release_id": str(release), "state": row["state"], "outcome": row["outcome"]}
        if row["state"] == "running":
            return _reconcile(database, tenant, row, run_dir)
        registered = registry.get(row["binding"].get("project"))
        try:
            patch = store.read(row["binding"]["patch_sha256"])
        except Exception:
            patch = None
        with database.transaction(tenant) as conn:
            row = _load(conn, tenant, release, lock=True)
            if row is None:                                # never deleted by this code; refuse like an unknown release
                raise ValueError("release payload does not match a stored release")
            if row["state"] != "queued":
                return {"release_id": str(release), "state": row["state"], "outcome": row["outcome"]}
            digest = manifest_digest(registered.spec) if registered is not None else None
            problems = _preflight(conn, tenant, row, registered, digest, patch)
            if problems:
                outcome = {"outcome": "aborted", "deployed": False, "reason": "preflight failed: " + "; ".join(problems)}
                _set_state(conn, tenant, release, "queued", "aborted", outcome=outcome)
                return {"release_id": str(release), "state": "aborted", "outcome": outcome}
            approval = conn.execute("SELECT * FROM release_approval WHERE tenant_id=%s AND release_id=%s",
                                    (tenant, release)).fetchone()
            conn.execute("UPDATE release_approval SET consumed_at=now() WHERE tenant_id=%s AND release_id=%s",
                         (tenant, release))
            _set_state(conn, tenant, release, "queued", "running")

        def before_cutover(prep: dict) -> str | None:
            new_id = prep.get("new_image_id")
            if not new_id or not str(new_id).startswith("sha256:") or deploy.image_id(prep["new_image"]) != new_id:
                return "candidate image ID could not be verified before the cutover"
            with database.transaction(tenant) as conn:
                current = _load(conn, tenant, release, lock=True)
                if current is None:
                    return "release record is missing before the cutover"
                if current["abort_requested_at"] is not None:
                    return "abort requested before the cutover"
                if approval is not None and approval["expires_at"] <= _now():
                    return "approval expired before the cutover"
                intent = {"at": _now().isoformat(), "previous_image": prep.get("previous_image"),
                          "previous_image_id": prep.get("previous_image_id"), "new_image": prep.get("new_image"),
                          "new_image_id": new_id, "pre_cutover": prep.get("pre_cutover")}
                from psycopg.types.json import Jsonb
                conn.execute("UPDATE release_request SET cutover_intent=%s, updated_at=now() "
                             "WHERE tenant_id=%s AND id=%s AND state='running'", (Jsonb(intent), tenant, release))
                _event(conn, tenant, "release.cutover_intent", release,
                       {"baseline_image_id": intent["previous_image_id"], "candidate_image_id": new_id})
            return None

        def stop_requested() -> str | None:
            try:
                with database.transaction(tenant) as conn:
                    row = _load(conn, tenant, release)
            except Exception:                              # the database is away: not a reason to stop a healthy release
                return None
            return "abort requested by an operator" if row and row["abort_requested_at"] is not None else None

        handover = _handover_problem(database, tenant)
        if handover is not None:
            outcome = {"outcome": "aborted", "deployed": False, "reason": "lab handover refused: " + handover}
            with database.transaction(tenant) as conn:
                _set_state(conn, tenant, release, "running", "aborted", outcome=outcome)
            return {"release_id": str(release), "state": "aborted", "outcome": outcome}
        try:
            with tempfile.TemporaryDirectory(prefix=f"autoimmune-{run_id}-") as tmp:
                source = Path(tmp) / "source"
                spec = registered.spec
                entries = source_entries(spec, registered.root, registered.root)
                source_sha256 = materialize(registered.root, entries, source)
                sandbox._apply_verified(source, patch.decode("utf-8"), "released candidate")
                result = deploy.release(row["decision"], source, run_id, approval=_approval_record(row, approval),
                                        run_dir=run_dir, candidate_id=str(release),
                                        patch_sha256=row["binding"]["patch_sha256"], before_cutover=before_cutover,
                                        stop_requested=stop_requested)
            outcome = {**result, "source_sha256": source_sha256}
        except Exception as exc:                          # the adapter rolled back (and recorded it) before raising
            record = _read_json(run_dir / "deploy.json") or {}
            with database.transaction(tenant) as conn:
                intent = (_load(conn, tenant, release) or {}).get("cutover_intent")
            # deploy.json gets "cutover" only after cutover() returned. An exception inside it (a docker timeout after
            # the candidate already serves) leaves only an error_* outcome, which deploy.release writes solely from
            # the block that starts at cutover(): that also means the lab was cut over. That write is best-effort, so
            # a durable cutover intent with no recorded outcome counts as cut too (nothing runs between the intent
            # commit and cutover()); with no verified rollback on record it ends unverified.
            cut = (record.get("cutover") is True
                   or record.get("outcome") in ("error_rolled_back", "error_rollback_failed")
                   or (intent is not None and record.get("outcome") is None))
            outcome = {"outcome": record.get("outcome") or "error_before_cutover", "deployed": cut,
                       "rollback_verified": record.get("rollback_verified"),
                       "reason": f"{type(exc).__name__}: {str(exc)[:500]}"}
            if cut:
                verified = record.get("rollback_verified") is True
                outcome["outcome"] = "rolled_back" if verified else "rollback_unverified"
                outcome["rollback_verified"] = verified
                outcome["image_id"] = record.get("previous_image_id") or (intent or {}).get("previous_image_id")
                outcome["recovery_s"] = (record.get("rollback") or {}).get("seconds_breach_to_restored")
            else:                                         # e.g. smoke_test's own cleanup timed out
                outcome["smoke_container_removed"] = _remove_own_smoke_container(release)
        state = _state_for(outcome)
        outcome = json.loads(json.dumps(outcome, default=str))
        with database.transaction(tenant) as conn:
            if not _set_state(conn, tenant, release, "running", state, outcome=outcome):
                raise RuntimeError("release state changed while this worker held the lab lock")
            if state in ("promoted", "rolled_back"):
                _event(conn, tenant, f"release.{state}", release,
                       {"image_id": outcome.get("image_id"), "recovery_s": outcome.get("recovery_s")})
        return {"release_id": str(release), "state": state, "outcome": outcome}

    return execute


_ORPHANED = """SELECT r.id, j.state AS job_state FROM release_request r
               LEFT JOIN job j ON j.tenant_id = r.tenant_id AND j.id = r.release_job_id
               WHERE r.tenant_id=%s AND r.state = 'running' AND (j.id IS NULL OR j.state IN ('dead','cancelled'))"""


def sweep_orphaned(database: Persistence, tenant: UUID, artifact_root: Path) -> list[dict]:
    """Reconcile running releases that no job will ever process again: their target.release job is dead (for example
    a worker killed after the cutover on its last attempt), cancelled or missing. Nothing else moves such a release (abort only
    marks a running one), and release_one_active keeps the environment blocked. A queued release whose job is dead is
    left alone: nothing ran, and an operator can abort it.

    Each orphan is reconciled under the lab lock, taken without waiting and owned by the orphan's run id
    (release-<id>) exactly as a retried job takes it: holding the lock proves no release worker is in the lab, and a
    rollback labels the restored app as this release, so a later handover accepts it. The orphan is rechecked under
    FOR UPDATE once the lock is held. A busy lab is skipped; the next sweep tries again."""
    with database.transaction(tenant) as conn:
        candidates = [row["id"] for row in conn.execute(_ORPHANED + " ORDER BY r.created_at, r.id", (tenant,))]
    done = []
    for release in candidates:
        try:
            lock = deploy.LabLock(f"release-{release}", take_over=True).acquire()
        except deploy.LabBusy:
            break                                         # a live release (or another lab user) holds the lab
        try:
            with database.transaction(tenant) as conn:
                found = conn.execute(_ORPHANED + " AND r.id=%s FOR UPDATE OF r", (tenant, release)).fetchone()
                row = _load(conn, tenant, release) if found is not None else None
            if row is None:
                continue                                  # finished or picked up since the first query
            run_dir = artifact_root / str(tenant) / "releases" / str(release)    # as release_handler names it
            run_dir.mkdir(parents=True, exist_ok=True)
            result = _reconcile(database, tenant, row, run_dir)
            with database.transaction(tenant) as conn:
                _event(conn, tenant, "release.swept", release, {"job_state": found["job_state"],
                                                                "state": result["state"]})
            done.append(result)
        finally:
            lock.release()
    return done
