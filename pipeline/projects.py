"""Registering an operator-configured target as a project of one tenant (API and admin command)."""

from __future__ import annotations

from dataclasses import asdict
from uuid import UUID, uuid4

from pipeline.persistence import Persistence, append_event
from pipeline.targets import check_target


class RevisionConflict(ValueError):
    """The revision is already registered with a different manifest."""


def register_project(database: Persistence, tenant: UUID, target) -> dict:
    """Check the pinned source, then record the project and its revision. Repeating it changes nothing."""
    from psycopg.types.json import Jsonb

    spec, report = target.spec, check_target(target.spec, target.root)
    manifest = {key: list(value) if isinstance(value, tuple) else value for key, value in asdict(spec).items()}
    with database.transaction(tenant) as conn:
        conn.execute("INSERT INTO project (tenant_id,id,slug) VALUES (%s,%s,%s) ON CONFLICT (tenant_id,slug) DO NOTHING",
                     (tenant, uuid4(), spec.slug))
        project = conn.execute("SELECT id FROM project WHERE tenant_id=%s AND slug=%s",
                               (tenant, spec.slug)).fetchone()["id"]
        if conn.execute("""INSERT INTO project_revision (tenant_id,project_id,revision,manifest)
                           VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                        (tenant, project, spec.revision, Jsonb(manifest))).rowcount:
            append_event(conn, tenant, "project.registered", project, {"slug": spec.slug, "revision": spec.revision})
        elif conn.execute("SELECT manifest FROM project_revision WHERE tenant_id=%s AND project_id=%s AND revision=%s",
                          (tenant, project, spec.revision)).fetchone()["manifest"] != manifest:
            raise RevisionConflict("revision is already bound to a different manifest")
    return {"id": project, **report}
