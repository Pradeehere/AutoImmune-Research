"""Durable job claims, lease recovery and tenant event publication."""

from __future__ import annotations

import logging
import threading
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Callable
from uuid import UUID, uuid4

from psycopg import OperationalError

from pipeline.persistence import Persistence, append_event

LOG = logging.getLogger(__name__)


class QueueConflict(ValueError):
    """An idempotency key already represents a different request."""


class QueueFull(RuntimeError):
    """The tenant's pending work limit was reached."""


@dataclass(frozen=True)
class Claim:
    id: UUID
    fence: UUID
    kind: str
    payload: dict


class Queue:
    def __init__(self, database: Persistence, *, pending_limit: int = 100, lease_seconds: int = 60):
        if not 1 <= pending_limit <= 10_000 or not 3 <= lease_seconds <= 3600:
            raise ValueError("invalid queue limits")
        self.database = database
        self.pending_limit = pending_limit
        self.lease_seconds = lease_seconds

    def enqueue(self, tenant: UUID, kind: str, key: str, payload: dict, attempts: int = 3,
                requested_by: str | None = None) -> UUID:
        with self.database.transaction(tenant) as conn:
            return self.enqueue_in(conn, tenant, kind, key, payload, attempts, requested_by)

    @staticmethod
    def lock(conn, tenant: UUID) -> None:
        """Serialise enqueueing for one tenant until the transaction ends. A transaction that writes events before it
        enqueues takes this lock first: enqueue_in() needs it before the event lock, and the other order deadlocks."""
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 1))", (str(tenant),))

    def enqueue_in(self, conn, tenant: UUID, kind: str, key: str, payload: dict, attempts: int = 3,
                   requested_by: str | None = None) -> UUID:
        """enqueue() inside the caller's transaction, so a job commits together with the change that requires it."""
        from psycopg.types.json import Jsonb

        if not (0 < len(key) <= 128 and 0 < len(kind) <= 64 and 1 <= attempts <= 10):
            raise ValueError("invalid job metadata")
        self.lock(conn, tenant)
        prior = conn.execute("SELECT id, kind, payload, max_attempts FROM job WHERE tenant_id=%s AND idempotency_key=%s",
                             (tenant, key)).fetchone()
        if prior:
            if (prior["kind"], prior["payload"], prior["max_attempts"]) != (kind, payload, attempts):
                raise QueueConflict("idempotency key is bound to a different job")
            return prior["id"]
        pending = conn.execute(
            "SELECT count(*) AS n FROM job WHERE tenant_id=%s AND state IN ('queued','running')",
            (tenant,),
        ).fetchone()["n"]
        if pending >= self.pending_limit:
            raise QueueFull("tenant queue limit reached")
        job = uuid4()
        conn.execute("""INSERT INTO job (tenant_id,id,kind,idempotency_key,payload,max_attempts,requested_by)
                        VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                     (tenant, job, kind, key, Jsonb(payload), attempts, requested_by))
        append_event(conn, tenant, "job.queued", job, {"kind": kind})
        return job

    def claim(self, tenant: UUID) -> Claim | None:
        fence = uuid4()
        with self.database.transaction(tenant) as conn:
            expired = conn.execute(
                """WITH expired AS (
                       SELECT id FROM job WHERE tenant_id=%s AND state='running' AND lease_until <= now()
                       ORDER BY lease_until, id LIMIT 50 FOR UPDATE SKIP LOCKED
                   )
                   UPDATE job SET state=CASE WHEN attempts < max_attempts THEN 'queued' ELSE 'dead' END,
                       available_at=now(), fence=NULL, lease_until=NULL, failure='lease_expired',
                       finished_at=CASE WHEN attempts < max_attempts THEN NULL ELSE now() END
                   WHERE tenant_id=%s AND id IN (SELECT id FROM expired) RETURNING id,state""", (tenant, tenant),
            ).fetchall()
            row = conn.execute(
                """WITH ready AS (
                       SELECT id FROM job WHERE tenant_id=%s AND state='queued' AND available_at <= now()
                       ORDER BY available_at, id LIMIT 1 FOR UPDATE SKIP LOCKED
                   )
                   UPDATE job SET state='running', attempts=attempts+1, started_at=COALESCE(started_at, now()),
                       fence=%s, lease_until=now() + (%s * interval '1 second')
                   WHERE tenant_id=%s AND id IN (SELECT id FROM ready)
                   RETURNING id,kind,payload,attempts""", (tenant, fence, self.lease_seconds, tenant),
            ).fetchone()
            for job in expired:
                append_event(conn, tenant, f"job.{job['state']}", job["id"], {"reason": "lease_expired"})
            if row is None:
                return None
            append_event(conn, tenant, "job.running", row["id"], {"attempt": row["attempts"]})
            return Claim(row["id"], fence, row["kind"], row["payload"])

    def heartbeat(self, tenant: UUID, claim: Claim) -> bool:
        with self.database.transaction(tenant) as conn:
            return conn.execute(
                """UPDATE job SET lease_until=now() + (%s * interval '1 second')
                   WHERE tenant_id=%s AND id=%s AND fence=%s AND state='running' AND lease_until>now()""",
                (self.lease_seconds, tenant, claim.id, claim.fence),
            ).rowcount == 1

    def finish(self, tenant: UUID, claim: Claim, report: dict | None, failure: str | None = None) -> bool:
        from psycopg.types.json import Jsonb

        with self.database.transaction(tenant) as conn:
            row = conn.execute(
                """UPDATE job SET state=CASE WHEN %s THEN 'succeeded'
                       WHEN attempts < max_attempts THEN 'queued' ELSE 'dead' END,
                       available_at=now() + (LEAST(60, attempts * attempts) * interval '1 second'),
                       fence=NULL, lease_until=NULL, report=%s, failure=%s,
                       finished_at=CASE WHEN %s OR attempts >= max_attempts THEN now() END
                   WHERE tenant_id=%s AND id=%s AND fence=%s AND state='running' AND lease_until>now()
                   RETURNING state""",
                (failure is None, Jsonb(report) if report is not None else None, failure, failure is None,
                 tenant, claim.id, claim.fence),
            ).fetchone()
            if row is None:
                return False
            append_event(conn, tenant, f"job.{row['state']}", claim.id, {"reason": failure})
            return True

    def progress(self, tenant: UUID, claim: Claim, step: str, status: str) -> bool:
        """Record what a running job is doing. Ignored once the claim lost its lease."""
        with self.database.transaction(tenant) as conn:
            held = conn.execute("SELECT 1 FROM job WHERE tenant_id=%s AND id=%s AND fence=%s AND state='running' FOR SHARE",
                                (tenant, claim.id, claim.fence)).fetchone() is not None
            if held:
                append_event(conn, tenant, "job.progress", claim.id, {"step": step, "status": status})
            return held

    def cancel(self, tenant: UUID, job: UUID) -> bool:
        """Cancel a queued validation. A release job is only ended through its release (releases.request_abort):
        without it the release would stay queued or running, and block its environment, for good."""
        with self.database.transaction(tenant) as conn:
            changed = conn.execute("UPDATE job SET state='cancelled', finished_at=now() WHERE tenant_id=%s AND id=%s "
                                   "AND state='queued' AND kind='target.validate'", (tenant, job)).rowcount == 1
            if changed:
                append_event(conn, tenant, "job.cancelled", job, {})
            return changed

    def get(self, tenant: UUID, job: UUID) -> dict | None:
        with self.database.transaction(tenant) as conn:
            return conn.execute(
                "SELECT id,kind,state,attempts,report,failure FROM job WHERE tenant_id=%s AND id=%s", (tenant, job),
            ).fetchone()


_REPORTER: ContextVar[Callable[[str, str], object] | None] = ContextVar("job_progress", default=None)


def report_progress(step: str, status: str) -> None:
    """Called by a job handler. A progress report that cannot be stored never fails the job."""
    reporter = _REPORTER.get()
    if reporter is not None:
        try:
            reporter(step, status)
        except Exception:
            LOG.warning("job progress not recorded: %s %s", step, status, exc_info=True)


def work_once(queue: Queue, tenant: UUID, handlers: dict[str, Callable[[dict], dict]]) -> bool:
    claim = queue.claim(tenant)
    if claim is None:
        return False
    finished = threading.Event()

    def renew():
        while not finished.wait(queue.lease_seconds / 3):
            try:
                if not queue.heartbeat(tenant, claim):
                    LOG.warning("job lease lost: %s", claim.id)
                    return
            except Exception:
                # A transient database error must not end the renewals: the lease still runs for up to two more
                # intervals, and heartbeat() refuses an expired lease, so a retry never revives a lost one.
                LOG.exception("job heartbeat failed, retrying: %s", claim.id)

    heartbeat = threading.Thread(target=renew, daemon=True)
    heartbeat.start()
    reporter = _REPORTER.set(lambda step, status: queue.progress(tenant, claim, step, status))
    try:
        report = handlers[claim.kind](claim.payload)
    except Exception as exc:
        recorded = queue.finish(tenant, claim, None, type(exc).__name__)
    else:
        try:
            recorded = queue.finish(tenant, claim, report)
        except OperationalError:
            raise                                          # the database is away, not the report's fault: the worker retries
        except Exception:                                  # a report from untrusted code that cannot be stored as JSON
            LOG.exception("job report cannot be stored: %s", claim.id)
            recorded = queue.finish(tenant, claim, None, "ReportNotStorable")
    finally:
        _REPORTER.reset(reporter)
        finished.set()
        heartbeat.join()
    if not recorded:                                       # fenced out: the lease expired before the result was saved
        LOG.warning("job result not recorded because the lease was lost: %s", claim.id)
    return True
