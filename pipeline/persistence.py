"""Tenant-scoped PostgreSQL transactions and immutable evidence archives."""

from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID

from pipeline.artifacts import ArtifactStore
from pipeline.evidence_import import EvidenceArchive


class Persistence:
    def __init__(self, dsn: str):
        self.dsn = dsn

    @classmethod
    def from_environment(cls) -> Persistence:
        database = cls(os.environ["AUTOIMMUNE_DATABASE_URL"])
        with database.transaction(UUID(int=0)) as connection:
            role = connection.execute(
                "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
            ).fetchone()
            if role is None or role["rolsuper"] or role["rolbypassrls"]:
                raise ValueError("runtime role must be unable to bypass row-level security")
        return database

    @contextmanager
    def transaction(self, tenant_id: UUID):
        import psycopg
        from psycopg.rows import dict_row

        with psycopg.connect(self.dsn.replace("postgresql+psycopg://", "postgresql://", 1),
                             connect_timeout=5, row_factory=dict_row) as connection:
            with connection.transaction():
                connection.execute("SET LOCAL statement_timeout = '10s'")
                connection.execute("SELECT set_config('autoimmune.tenant_id', %s, true)", (str(tenant_id),))
                yield connection

    def import_archive(self, tenant_id: UUID, root: Path, archive: EvidenceArchive) -> bool:
        """Return whether this transaction newly registered the exact archive."""
        store = ArtifactStore(root / str(tenant_id) / "legacy")
        digest = store.put(archive.payload)
        if digest != archive.sha256:
            raise ValueError("archive checksum mismatch")
        with self.transaction(tenant_id) as conn:
            conn.execute(
                "INSERT INTO artifact (tenant_id, sha256, size_bytes) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                (tenant_id, digest, len(archive.payload)),
            )
            inserted = conn.execute(
                """INSERT INTO evidence_archive (tenant_id, sha256, valid_rows, rejected_lines)
                   VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING RETURNING sha256""",
                (tenant_id, digest, len(archive.rows), list(archive.rejected_lines)),
            ).fetchone()
            if inserted is None:
                return False
            with conn.cursor() as cursor:
                cursor.executemany(
                    """INSERT INTO evidence_row
                       (tenant_id, archive_sha256, line_number, line_sha256, run_id, candidate_id)
                       VALUES (%s, %s, %s, %s, %s, %s)""",
                    ((tenant_id, digest, row.line, row.sha256, row.run_id, row.candidate_id) for row in archive.rows),
                )
            append_event(conn, tenant_id, "evidence.imported", None,
                         {"sha256": digest, "valid_rows": len(archive.rows), "rejected_rows": len(archive.rejected_lines)})
            return True

    def events(self, tenant_id: UUID, after: int = 0, limit: int = 100) -> list[dict]:
        if after < 0 or not 1 <= limit <= 200:
            raise ValueError("invalid event cursor or page size")
        with self.transaction(tenant_id) as conn:
            return conn.execute(
                """SELECT sequence, kind, subject_id, recorded_at, body FROM event
                   WHERE tenant_id = %s AND sequence > %s ORDER BY sequence LIMIT %s""",
                (tenant_id, after, limit),
            ).fetchall()


def append_event(conn, tenant_id: UUID, kind: str, subject_id: UUID | None, body: dict) -> None:
    from psycopg.types.json import Jsonb

    # Serialize committed sequence assignment for the same tenant. Identity values alone can
    # otherwise become visible out of order when concurrent transactions commit in reverse.
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (str(tenant_id),))
    conn.execute("INSERT INTO event (tenant_id, kind, subject_id, body) VALUES (%s, %s, %s, %s)",
                 (tenant_id, kind, subject_id, Jsonb(body)))
