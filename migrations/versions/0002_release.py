"""Add authenticated release requests and content-bound release approvals.

A release request is tied to exactly one succeeded validation job (one live release per validated candidate), carries
the binding the approval must echo, and records the adapter outcome. At most one release per tenant and lab
environment may be queued or running at a time. Approvals are separate rows, one verdict per release in v1.
"""

from alembic import op

revision = "0002_release"
down_revision = "0001_platform"
branch_labels = None
depends_on = None

_TABLES = ("release_request", "release_approval")

_DDL = (
    """CREATE TABLE release_request (
        tenant_id uuid NOT NULL REFERENCES tenant, id uuid NOT NULL, project_id uuid NOT NULL,
        validation_job_id uuid NOT NULL, idempotency_key text NOT NULL CHECK (length(idempotency_key) <= 128),
        requested_by text NOT NULL, environment text NOT NULL,
        binding jsonb NOT NULL CHECK (jsonb_typeof(binding) = 'object'),
        binding_sha256 text NOT NULL CHECK (binding_sha256 ~ '^[0-9a-f]{64}$'),
        decision jsonb NOT NULL CHECK (jsonb_typeof(decision) = 'object'),
        state text NOT NULL CHECK (state IN ('awaiting_approval','queued','running','promoted','rolled_back',
                                             'aborted','rejected','unverified')),
        release_job_id uuid, abort_requested_at timestamptz, cutover_intent jsonb, outcome jsonb,
        created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (tenant_id, id), UNIQUE (tenant_id, idempotency_key),
        FOREIGN KEY (tenant_id, project_id) REFERENCES project,
        FOREIGN KEY (tenant_id, validation_job_id) REFERENCES job (tenant_id, id),
        FOREIGN KEY (tenant_id, release_job_id) REFERENCES job (tenant_id, id))""",
    """CREATE UNIQUE INDEX release_one_active ON release_request (tenant_id, environment)
        WHERE state IN ('queued', 'running')""",
    # One live release per validated candidate. An aborted request (nothing was cut over) may be requested again.
    """CREATE UNIQUE INDEX release_one_per_candidate ON release_request (tenant_id, validation_job_id)
        WHERE state <> 'aborted'""",
    """CREATE TABLE release_approval (
        tenant_id uuid NOT NULL, release_id uuid NOT NULL, id uuid NOT NULL, reviewer text NOT NULL,
        verdict text NOT NULL CHECK (verdict IN ('approve', 'reject')),
        binding_sha256_seen text NOT NULL CHECK (binding_sha256_seen ~ '^[0-9a-f]{64}$'),
        comment text NOT NULL DEFAULT '' CHECK (length(comment) <= 2000),
        recorded_at timestamptz NOT NULL DEFAULT now(), expires_at timestamptz NOT NULL,
        consumed_at timestamptz,
        PRIMARY KEY (tenant_id, id), UNIQUE (tenant_id, release_id),
        FOREIGN KEY (tenant_id, release_id) REFERENCES release_request)""",
)


def upgrade():
    for statement in _DDL:
        op.execute(statement)
    for table in _TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY tenant_only ON {table}
                    USING (tenant_id = NULLIF(current_setting('autoimmune.tenant_id', true), '')::uuid)
                    WITH CHECK (tenant_id = NULLIF(current_setting('autoimmune.tenant_id', true), '')::uuid)""")


def downgrade():
    for table in reversed(_TABLES):
        op.execute(f"DROP TABLE {table}")
