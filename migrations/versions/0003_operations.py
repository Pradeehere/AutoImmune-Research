"""Add job history columns, API credentials and browser sessions, uploaded patches and worker liveness.

Existing jobs get their times from the events that already recorded them; a job without such an event gets its
available_at as created_at (the closest time the old schema kept). credential and api_session are looked up by the
SHA-256 of a secret before the tenant is known, so they carry a second, SELECT-only policy for exactly that digest.
After this migration the runtime role needs SELECT, INSERT and UPDATE on the four new tables
(`python -m pipeline admin setup-db`).
"""

from alembic import op

revision = "0003_operations"
down_revision = "0002_release"
branch_labels = None
depends_on = None

_TABLES = ("credential", "api_session", "patch", "worker")
_ROLES = "('admin', 'operator', 'reviewer', 'reader')"
_SHA = "~ '^[0-9a-f]{64}$'"

_JOB = (
    "ALTER TABLE job ADD COLUMN created_at timestamptz, ADD COLUMN started_at timestamptz, "
    "ADD COLUMN finished_at timestamptz, ADD COLUMN requested_by text",
    # The table owner is subject to FORCE ROW LEVEL SECURITY; without this a non-superuser owner would backfill nothing.
    "ALTER TABLE job NO FORCE ROW LEVEL SECURITY",
    "ALTER TABLE event NO FORCE ROW LEVEL SECURITY",
    """UPDATE job SET
         created_at = COALESCE((SELECT min(e.recorded_at) FROM event e WHERE e.tenant_id=job.tenant_id
                                AND e.subject_id=job.id AND e.kind='job.queued'), available_at),
         started_at = (SELECT min(e.recorded_at) FROM event e WHERE e.tenant_id=job.tenant_id
                       AND e.subject_id=job.id AND e.kind='job.running'),
         finished_at = CASE WHEN state IN ('succeeded','dead','cancelled') THEN
                       (SELECT max(e.recorded_at) FROM event e WHERE e.tenant_id=job.tenant_id
                        AND e.subject_id=job.id AND e.kind IN ('job.succeeded','job.dead','job.cancelled')) END""",
    "ALTER TABLE job FORCE ROW LEVEL SECURITY",
    "ALTER TABLE event FORCE ROW LEVEL SECURITY",
    "ALTER TABLE job ALTER COLUMN created_at SET DEFAULT now(), ALTER COLUMN created_at SET NOT NULL",
)

_DDL = (
    f"""CREATE TABLE credential (
        tenant_id uuid NOT NULL REFERENCES tenant, id uuid NOT NULL, label text NOT NULL CHECK (length(label) <= 80),
        role text NOT NULL CHECK (role IN {_ROLES}), subject text CHECK (length(subject) <= 128),
        token_sha256 text NOT NULL UNIQUE CHECK (token_sha256 {_SHA}),
        created_at timestamptz NOT NULL DEFAULT now(), expires_at timestamptz NOT NULL, revoked_at timestamptz,
        PRIMARY KEY (tenant_id, id))""",
    f"""CREATE TABLE api_session (
        tenant_id uuid NOT NULL REFERENCES tenant, id uuid NOT NULL,
        token_sha256 text NOT NULL UNIQUE CHECK (token_sha256 {_SHA}),
        credential_sha256 text NOT NULL CHECK (credential_sha256 {_SHA}),
        created_at timestamptz NOT NULL DEFAULT now(), last_seen_at timestamptz NOT NULL DEFAULT now(),
        expires_at timestamptz NOT NULL, revoked_at timestamptz, PRIMARY KEY (tenant_id, id))""",
    f"""CREATE TABLE patch (
        tenant_id uuid NOT NULL REFERENCES tenant, sha256 text NOT NULL CHECK (sha256 {_SHA}),
        project_id uuid NOT NULL, revision text NOT NULL, filename text NOT NULL CHECK (length(filename) <= 120),
        uploaded_by text, uploaded_at timestamptz NOT NULL DEFAULT now(),
        content bytea NOT NULL CHECK (octet_length(content) BETWEEN 1 AND 262144),
        PRIMARY KEY (tenant_id, project_id, sha256), FOREIGN KEY (tenant_id, project_id) REFERENCES project)""",
    """CREATE TABLE worker (
        tenant_id uuid NOT NULL REFERENCES tenant, id uuid NOT NULL, host text NOT NULL, pid integer NOT NULL,
        kinds text[] NOT NULL, started_at timestamptz NOT NULL DEFAULT now(),
        last_seen_at timestamptz NOT NULL DEFAULT now(), stopped_at timestamptz, PRIMARY KEY (tenant_id, id))""",
    "CREATE INDEX job_history ON job (tenant_id, created_at DESC, id DESC)",
    "CREATE INDEX event_subject ON event (tenant_id, subject_id, sequence DESC) WHERE subject_id IS NOT NULL",
    "CREATE INDEX release_history ON release_request (tenant_id, created_at DESC, id DESC)",
    "CREATE INDEX incident_history ON incident (tenant_id, observed_at DESC, id DESC)",
    "CREATE INDEX patch_history ON patch (tenant_id, uploaded_at DESC)",
)


def upgrade():
    for statement in (*_JOB, *_DDL):
        op.execute(statement)
    for table in _TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY tenant_only ON {table}
                    USING (tenant_id = NULLIF(current_setting('autoimmune.tenant_id', true), '')::uuid)
                    WITH CHECK (tenant_id = NULLIF(current_setting('autoimmune.tenant_id', true), '')::uuid)""")
    for table in ("credential", "api_session"):
        op.execute(f"""CREATE POLICY by_digest ON {table} FOR SELECT
                    USING (token_sha256 = NULLIF(current_setting('autoimmune.token_sha256', true), ''))""")


def downgrade():
    for index in ("job_history", "event_subject", "release_history", "incident_history"):
        op.execute(f"DROP INDEX {index}")
    for table in reversed(_TABLES):
        op.execute(f"DROP TABLE {table}")
    op.execute("ALTER TABLE job DROP COLUMN created_at, DROP COLUMN started_at, DROP COLUMN finished_at, "
               "DROP COLUMN requested_by")
