"""Durable failed-test incidents correlated to their pinned source and project."""

import hashlib
import json
from uuid import UUID, uuid4

from pipeline.persistence import Persistence, append_event


def record_failed_test(database: Persistence, tenant: UUID, project: UUID, *, revision: str,
                       selector: str, attempt: UUID) -> tuple[UUID, bool]:
    from psycopg.types.json import Jsonb

    # Two deliveries of one observation deduplicate. A new test attempt can report
    # a recurrence even when the same revision and test selector are involved.
    observation = {"kind": "failed_test", "revision": revision, "test": selector, "attempt": str(attempt)}
    fingerprint = hashlib.sha256(json.dumps(observation, sort_keys=True).encode()).hexdigest()
    with database.transaction(tenant) as conn:
        if conn.execute(
            """SELECT 1 FROM project_revision
               WHERE tenant_id=%s AND project_id=%s AND revision=%s""", (tenant, project, revision)
        ).fetchone() is None:
            raise LookupError("project revision is not registered")
        incident = uuid4()
        created = conn.execute(
            """INSERT INTO incident (tenant_id,project_id,id,fingerprint,observation)
               VALUES (%s,%s,%s,%s,%s) ON CONFLICT (tenant_id,project_id,fingerprint) DO NOTHING RETURNING id""",
            (tenant, project, incident, fingerprint, Jsonb(observation)),
        ).fetchone()
        if created is not None:
            append_event(conn, tenant, "incident.detected", incident,
                         {"project_id": str(project), "revision": revision, "trigger": "failed_test"})
            return incident, True
        existing = conn.execute(
            "SELECT id FROM incident WHERE tenant_id=%s AND project_id=%s AND fingerprint=%s",
            (tenant, project, fingerprint),
        ).fetchone()
        return existing["id"], False
