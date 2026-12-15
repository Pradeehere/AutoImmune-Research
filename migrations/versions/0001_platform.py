"""Add tenant-scoped evidence, runtime and job tables."""

from alembic import op

revision = "0001_platform"
down_revision = None
branch_labels = None
depends_on = None

_TENANT_TABLES = (
    "actor", "project", "project_revision", "incident", "run", "candidate", "gate", "decision",
    "approval", "release", "artifact", "evidence_archive", "evidence_row", "job", "event", "research_snapshot",
)

_DDL = (
    """CREATE TABLE tenant (
        id uuid PRIMARY KEY, slug text NOT NULL UNIQUE, created_at timestamptz NOT NULL DEFAULT now())""",
    """CREATE TABLE actor (
        tenant_id uuid NOT NULL REFERENCES tenant, id uuid NOT NULL, subject text NOT NULL,
        role text NOT NULL CHECK (role IN ('admin', 'operator', 'reviewer', 'reader')),
        PRIMARY KEY (tenant_id, id), UNIQUE (tenant_id, subject))""",
    """CREATE TABLE project (
        tenant_id uuid NOT NULL REFERENCES tenant, id uuid NOT NULL, slug text NOT NULL,
        PRIMARY KEY (tenant_id, id), UNIQUE (tenant_id, slug))""",
    """CREATE TABLE project_revision (
        tenant_id uuid NOT NULL, project_id uuid NOT NULL, revision text NOT NULL,
        manifest jsonb NOT NULL CHECK (jsonb_typeof(manifest) = 'object'),
        PRIMARY KEY (tenant_id, project_id, revision), FOREIGN KEY (tenant_id, project_id) REFERENCES project)""",
    """CREATE TABLE incident (
        tenant_id uuid NOT NULL, project_id uuid NOT NULL, id uuid NOT NULL, fingerprint text NOT NULL,
        observed_at timestamptz NOT NULL DEFAULT now(), observation jsonb NOT NULL,
        PRIMARY KEY (tenant_id, id), UNIQUE (tenant_id, project_id, id),
        UNIQUE (tenant_id, project_id, fingerprint), FOREIGN KEY (tenant_id, project_id) REFERENCES project)""",
    """CREATE TABLE run (
        tenant_id uuid NOT NULL, project_id uuid NOT NULL, id uuid NOT NULL, incident_id uuid NOT NULL,
        revision text NOT NULL, context jsonb NOT NULL, state text NOT NULL,
        version integer NOT NULL DEFAULT 1 CHECK (version > 0), created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (tenant_id, id),
        FOREIGN KEY (tenant_id, project_id, revision) REFERENCES project_revision,
        FOREIGN KEY (tenant_id, project_id, incident_id) REFERENCES incident (tenant_id, project_id, id))""",
    """CREATE TABLE candidate (
        tenant_id uuid NOT NULL, run_id uuid NOT NULL, id uuid NOT NULL,
        provider_mode text NOT NULL CHECK (provider_mode IN ('rule', 'scripted', 'live', 'replay')),
        patch_sha256 text NOT NULL CHECK (patch_sha256 ~ '^[0-9a-f]{64}$'),
        PRIMARY KEY (tenant_id, run_id, id), FOREIGN KEY (tenant_id, run_id) REFERENCES run)""",
    """CREATE TABLE gate (
        tenant_id uuid NOT NULL, run_id uuid NOT NULL, candidate_id uuid NOT NULL,
        name text NOT NULL CHECK (name IN ('V0','V1','V2','V3','V4')),
        status text NOT NULL CHECK (status IN ('pass','fail','error','timeout','not_run')),
        elapsed_ms bigint CHECK (elapsed_ms >= 0), evidence jsonb NOT NULL,
        PRIMARY KEY (tenant_id, run_id, candidate_id, name),
        FOREIGN KEY (tenant_id, run_id, candidate_id) REFERENCES candidate)""",
    """CREATE TABLE decision (
        tenant_id uuid NOT NULL, run_id uuid NOT NULL, candidate_id uuid NOT NULL,
        result text NOT NULL CHECK (result IN ('REJECT','ESCALATE','AUTO_APPLY')),
        policy_version text NOT NULL, reasons jsonb NOT NULL CHECK (jsonb_typeof(reasons) = 'array'),
        PRIMARY KEY (tenant_id, run_id, candidate_id),
        FOREIGN KEY (tenant_id, run_id, candidate_id) REFERENCES candidate)""",
    """CREATE TABLE approval (
        tenant_id uuid NOT NULL, run_id uuid NOT NULL, candidate_id uuid NOT NULL, reviewer_id uuid NOT NULL,
        approved boolean NOT NULL, recorded_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (tenant_id, run_id, candidate_id, reviewer_id),
        FOREIGN KEY (tenant_id, run_id, candidate_id) REFERENCES decision,
        FOREIGN KEY (tenant_id, reviewer_id) REFERENCES actor)""",
    """CREATE TABLE release (
        tenant_id uuid NOT NULL, run_id uuid NOT NULL, candidate_id uuid NOT NULL, state text NOT NULL,
        baseline_digest text NOT NULL, candidate_digest text NOT NULL,
        PRIMARY KEY (tenant_id, run_id),
        FOREIGN KEY (tenant_id, run_id, candidate_id) REFERENCES decision)""",
    """CREATE TABLE artifact (
        tenant_id uuid NOT NULL REFERENCES tenant, sha256 text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
        size_bytes bigint NOT NULL CHECK (size_bytes >= 0), PRIMARY KEY (tenant_id, sha256))""",
    """ALTER TABLE candidate ADD FOREIGN KEY (tenant_id, patch_sha256) REFERENCES artifact""",
    """CREATE TABLE evidence_archive (
        tenant_id uuid NOT NULL, sha256 text NOT NULL, imported_at timestamptz NOT NULL DEFAULT now(),
        valid_rows integer NOT NULL CHECK (valid_rows >= 0), rejected_lines integer[] NOT NULL,
        PRIMARY KEY (tenant_id, sha256), FOREIGN KEY (tenant_id, sha256) REFERENCES artifact)""",
    """CREATE TABLE evidence_row (
        tenant_id uuid NOT NULL, archive_sha256 text NOT NULL, line_number integer NOT NULL CHECK (line_number > 0),
        line_sha256 text NOT NULL CHECK (line_sha256 ~ '^[0-9a-f]{64}$'), run_id text NOT NULL,
        candidate_id text NOT NULL, PRIMARY KEY (tenant_id, archive_sha256, line_number),
        FOREIGN KEY (tenant_id, archive_sha256) REFERENCES evidence_archive)""",
    """CREATE TABLE job (
        tenant_id uuid NOT NULL REFERENCES tenant, id uuid NOT NULL, kind text NOT NULL,
        idempotency_key text NOT NULL, state text NOT NULL DEFAULT 'queued'
            CHECK (state IN ('queued','running','succeeded','dead','cancelled')),
        payload jsonb NOT NULL, attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
        report jsonb, failure text,
        max_attempts integer NOT NULL CHECK (max_attempts BETWEEN 1 AND 10),
        available_at timestamptz NOT NULL DEFAULT now(), lease_until timestamptz, fence uuid,
        PRIMARY KEY (tenant_id, id), UNIQUE (tenant_id, idempotency_key),
        CHECK ((state = 'running') = (fence IS NOT NULL AND lease_until IS NOT NULL)))""",
    """CREATE TABLE event (
        tenant_id uuid NOT NULL REFERENCES tenant, sequence bigint GENERATED ALWAYS AS IDENTITY,
        kind text NOT NULL, subject_id uuid, recorded_at timestamptz NOT NULL DEFAULT now(),
        body jsonb NOT NULL CHECK (jsonb_typeof(body) = 'object'), PRIMARY KEY (tenant_id, sequence))""",
    """CREATE TABLE research_snapshot (
        tenant_id uuid NOT NULL, id uuid NOT NULL, manifest_sha256 text NOT NULL,
        protocol_version text NOT NULL, PRIMARY KEY (tenant_id, id),
        FOREIGN KEY (tenant_id, manifest_sha256) REFERENCES artifact)""",
    """CREATE INDEX job_ready ON job (tenant_id, available_at, id) WHERE state = 'queued'""",
    """CREATE INDEX job_expiring ON job (tenant_id, lease_until) WHERE state = 'running'""",
    """CREATE INDEX evidence_candidate ON evidence_row (tenant_id, run_id, candidate_id)""",
)


def upgrade():
    for statement in _DDL:
        op.execute(statement)
    for table in _TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY tenant_only ON {table}
                    USING (tenant_id = NULLIF(current_setting('autoimmune.tenant_id', true), '')::uuid)
                    WITH CHECK (tenant_id = NULLIF(current_setting('autoimmune.tenant_id', true), '')::uuid)""")


def downgrade():
    op.execute("ALTER TABLE candidate DROP CONSTRAINT candidate_tenant_id_patch_sha256_fkey")
    for table in (*reversed(_TENANT_TABLES), "tenant"):
        op.execute(f"DROP TABLE {table}")
