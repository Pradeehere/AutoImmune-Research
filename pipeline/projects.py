"""Registering an operator-configured target as a project of one tenant (API and admin command)."""

from __future__ import annotations

from dataclasses import asdict
from uuid import UUID, uuid4

from pipeline.persistence import Persistence, append_event
from pipeline.targets import check_target


class RevisionConflict(ValueError):
    """The revision is already registered with a different manifest."""


class NotOffered(ValueError):
    """The operator registry does not give this target to this tenant. named: the entry lists other tenants."""

    def __init__(self, message: str, named: bool):
        super().__init__(message)
        self.named = named


def check_offered(conn, tenant: UUID, target) -> None:
    """Refuse a target that the operator registry does not give to this tenant. An entry names its tenants by slug
    ("tenants"). Without that list the target belongs to everybody, which is only meant while there is one tenant."""
    found = conn.execute("SELECT slug, (SELECT count(*) FROM tenant) AS tenants FROM tenant WHERE id=%s",
                         (tenant,)).fetchone()
    slug = target.spec.slug
    if target.tenants is not None:
        if found is None or found["slug"] not in target.tenants:
            raise NotOffered(f"target {slug!r} is not offered to this tenant in the operator registry", True)
    elif found is None or found["tenants"] != 1:
        raise NotOffered(f"the installation has several tenants and the operator registry does not say which of them "
                         f"may use target {slug!r}; add \"tenants\": [\"<tenant slug>\"] to its entry", False)


def register_project(database: Persistence, tenant: UUID, target) -> dict:
    """Check the pinned source, then record the project and its revision. Repeating it changes nothing."""
    from psycopg.types.json import Jsonb

    with database.transaction(tenant) as conn:
        check_offered(conn, tenant, target)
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
