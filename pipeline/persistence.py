"""Tenant-scoped PostgreSQL transactions and immutable evidence archives."""

from __future__ import annotations

import os
import threading
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID

from pipeline.artifacts import ArtifactStore
from pipeline.evidence_import import EvidenceArchive


def setting(name: str) -> str:
    """A required setting: the variable itself or, when <name>_FILE is set, the content of that file (a mounted secret)."""
    path = os.environ.get(f"{name}_FILE")
    return Path(path).read_text(encoding="utf-8").strip() if path else os.environ[name]


def installation_url(home: Path) -> str:
    """The runtime login, from this computer, of the installation tools/platform_ctl.py set up in that folder."""
    lines = (line.partition("=") for line in (home / "platform.env").read_text(encoding="utf-8").splitlines())
    port = {name.strip(): value.strip() for name, _, value in lines}["AUTOIMMUNE_POSTGRES_PORT"]
    password = (home / "secrets" / "runtime_password").read_text(encoding="utf-8").strip()
    return f"postgresql+psycopg://autoimmune_runtime:{password}@127.0.0.1:{port}/autoimmune"


class Persistence:
    """Every transaction is bound to one tenant. With pool_size > 0 connections are reused; the tenant is a
    transaction-local setting, so a reused connection never carries it over."""

    def __init__(self, dsn: str, pool_size: int = 0):
        self.dsn, self.pool_size = dsn.replace("postgresql+psycopg://", "postgresql://", 1), pool_size
        self._pool, self._pool_lock = None, threading.Lock()

    @classmethod
    def from_environment(cls) -> Persistence:
        database = cls(setting("AUTOIMMUNE_DATABASE_URL"), int(os.environ.get("AUTOIMMUNE_DATABASE_POOL", "10")))
        with database.transaction(UUID(int=0)) as connection:
            role = connection.execute(
                "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
            ).fetchone()
            if role is None or role["rolsuper"] or role["rolbypassrls"]:
                raise ValueError("runtime role must be unable to bypass row-level security")
        return database

    def _connection(self):
        import psycopg
        from psycopg.rows import dict_row

        options = {"connect_timeout": 5, "row_factory": dict_row}
        if not self.pool_size:
            return psycopg.connect(self.dsn, **options)
        with self._pool_lock:
            if self._pool is None:
                from psycopg_pool import ConnectionPool
                self._pool = ConnectionPool(self.dsn, kwargs=options, min_size=1, max_size=self.pool_size, timeout=5,
                                            max_idle=120, check=ConnectionPool.check_connection, open=True)
        return self._pool.connection()

    def close(self) -> None:
        if self._pool is not None:
            self._pool.close()

    @contextmanager
    def transaction(self, tenant_id: UUID):
        with self._connection() as connection:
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

    def events(self, tenant_id: UUID, after: int = 0, limit: int = 100, subject: UUID | None = None) -> list[dict]:
        """Events after a cursor, oldest first: what a live stream sends next."""
        if after < 0 or not 1 <= limit <= 200:
            raise ValueError("invalid event cursor or page size")
        with self.transaction(tenant_id) as conn:
            return conn.execute(
                """SELECT sequence, kind, subject_id, recorded_at, body FROM event
                   WHERE tenant_id = %s AND sequence > %s AND (%s::uuid IS NULL OR subject_id = %s)
                   ORDER BY sequence LIMIT %s""",
                (tenant_id, after, subject, subject, limit),
            ).fetchall()

    def last_event(self, tenant_id: UUID) -> int:
        with self.transaction(tenant_id) as conn:
            return conn.execute("SELECT COALESCE(max(sequence), 0) AS n FROM event WHERE tenant_id=%s",
                                (tenant_id,)).fetchone()["n"]


def append_event(conn, tenant_id: UUID, kind: str, subject_id: UUID | None, body: dict) -> None:
    from psycopg.types.json import Jsonb

    # Serialize committed sequence assignment for the same tenant. Identity values alone can
    # otherwise become visible out of order when concurrent transactions commit in reverse.
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (str(tenant_id),))
    conn.execute("INSERT INTO event (tenant_id, kind, subject_id, body) VALUES (%s, %s, %s, %s)",
                 (tenant_id, kind, subject_id, Jsonb(body)))
