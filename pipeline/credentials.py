"""API credentials and browser sessions: hashed at rest, expiring, revocable without a restart, tenant bound.

A credential is a random token issued by the operator (`python -m pipeline admin token-create`); only its SHA-256 is
stored. Credentials can also come from the installation's token file, which is re-read when it changes. A browser
exchanges a credential once for a session: a different random secret in an HttpOnly cookie. The session dies with its
credential, on logout, after SESSION_IDLE_S without use, or SESSION_MAX_S after login.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import secrets
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

from pipeline.persistence import Persistence, append_event

LOG = logging.getLogger(__name__)
ROLES = ("admin", "operator", "reviewer", "reader")
SUBJECT = r"^[A-Za-z0-9][A-Za-z0-9._@-]{0,127}$"
SESSION_IDLE_S = 3600
SESSION_MAX_S = 8 * 3600
TOKEN_LENGTH = (32, 384)


@dataclass(frozen=True)
class Principal:
    tenant: UUID
    role: str
    subject: str | None = None


def digest(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def csrf_token(session_secret: str) -> str:
    """Derived from the session secret, so it needs no storage and only the session's own pages can learn it."""
    return digest("csrf:" + session_secret)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def read_token_file(path: Path) -> dict[str, tuple[Principal, datetime | None]]:
    """The installation's token file: a list of tenant_id, role, token_sha256, optional subject and expires_at."""
    found: dict[str, tuple[Principal, datetime | None]] = {}
    for entry in json.loads(path.read_bytes()):
        sha, subject, expires = entry["token_sha256"], entry.get("subject"), entry.get("expires_at")
        if (not re.fullmatch(r"[0-9a-f]{64}", sha) or sha in found or entry["role"] not in ROLES
                or not set(entry) <= {"tenant_id", "role", "token_sha256", "subject", "expires_at"}
                or (subject is not None and (not isinstance(subject, str) or not re.fullmatch(SUBJECT, subject)))):
            raise ValueError("invalid or duplicate API credential")
        until = None if expires is None else datetime.fromisoformat(expires)
        if until is not None and until.tzinfo is None:
            raise ValueError("expires_at needs a time zone")
        found[sha] = (Principal(UUID(entry["tenant_id"]), entry["role"], subject), until)
    return found


class TokenFile:
    """The token file, re-read when it changes, so removing an entry revokes it without a restart. A file that became
    unreadable or invalid grants nothing until it is repaired."""

    def __init__(self, path: Path):
        self.path, self._stamp, self._tokens, self._lock = path, None, read_token_file(path), threading.Lock()
        self._stamp = self._read_stamp()

    def _read_stamp(self):
        try:
            stat = self.path.stat()
            return stat.st_mtime_ns, stat.st_size
        except OSError:
            return None

    def get(self, sha: str) -> Principal | None:
        with self._lock:
            stamp = self._read_stamp()
            if stamp != self._stamp:
                try:
                    self._tokens = read_token_file(self.path)
                except (OSError, ValueError, KeyError, TypeError) as exc:
                    LOG.error("token file cannot be used, its credentials are refused: %s", type(exc).__name__)
                    self._tokens = {}
                self._stamp = stamp
            principal, until = self._tokens.get(sha, (None, None))
        return None if until is not None and until <= _now() else principal


class Credentials:
    """Resolves a presented secret to a Principal. static is a mapping of digests or a TokenFile."""

    def __init__(self, database: Persistence, static=None):
        self.database, self.static = database, static if static is not None else {}

    def _by_digest(self, conn, sha: str) -> Principal | None:
        principal = self.static.get(sha)
        if principal is not None:
            return principal
        conn.execute("SELECT set_config('autoimmune.token_sha256', %s, true)", (sha,))
        row = conn.execute("""SELECT tenant_id, role, subject FROM credential
                              WHERE token_sha256=%s AND revoked_at IS NULL AND expires_at > now()""", (sha,)).fetchone()
        return None if row is None else Principal(row["tenant_id"], row["role"], row["subject"])

    def bearer(self, token: str) -> Principal | None:
        if not TOKEN_LENGTH[0] <= len(token) <= TOKEN_LENGTH[1]:
            return None
        sha = digest(token)
        principal = self.static.get(sha)
        if principal is not None:
            return principal
        with self.database.transaction(UUID(int=0)) as conn:
            return self._by_digest(conn, sha)

    def login(self, token: str) -> tuple[Principal, str, datetime] | None:
        """(principal, session secret, expiry) for a valid credential."""
        principal = self.bearer(token)
        if principal is None:
            return None
        secret, expires = secrets.token_urlsafe(32), _now() + timedelta(seconds=SESSION_MAX_S)
        with self.database.transaction(principal.tenant) as conn:
            session = uuid4()
            conn.execute("""INSERT INTO api_session (tenant_id,id,token_sha256,credential_sha256,expires_at)
                            VALUES (%s,%s,%s,%s,%s)""",
                         (principal.tenant, session, digest(secret), digest(token), expires))
            append_event(conn, principal.tenant, "session.started", session,
                         {"subject": principal.subject, "role": principal.role})
        return principal, secret, expires

    def session(self, secret: str, background: bool = False) -> tuple[Principal, datetime] | None:
        """(principal, expiry) of a live session, with the credential checked again on every request. background: the page
        asked by itself, so the session is not used by a person and its idle time goes on."""
        if not TOKEN_LENGTH[0] <= len(secret) <= TOKEN_LENGTH[1]:
            return None
        sha = digest(secret)
        with self.database.transaction(UUID(int=0)) as conn:
            conn.execute("SELECT set_config('autoimmune.token_sha256', %s, true)", (sha,))
            row = conn.execute(
                """SELECT tenant_id, id, credential_sha256, expires_at, last_seen_at < now() - interval '1 minute' AS stale
                   FROM api_session WHERE token_sha256=%s AND revoked_at IS NULL AND expires_at > now()
                     AND last_seen_at > now() - (%s * interval '1 second')""", (sha, SESSION_IDLE_S)).fetchone()
            principal = None if row is None else self._by_digest(conn, row["credential_sha256"])
            if principal is None or principal.tenant != row["tenant_id"]:
                return None
            if row["stale"] and not background:
                conn.execute("SELECT set_config('autoimmune.tenant_id', %s, true)", (str(row["tenant_id"]),))
                conn.execute("UPDATE api_session SET last_seen_at=now() WHERE tenant_id=%s AND id=%s",
                             (row["tenant_id"], row["id"]))
        return principal, row["expires_at"]

    def logout(self, principal: Principal, secret: str) -> None:
        with self.database.transaction(principal.tenant) as conn:
            row = conn.execute("""UPDATE api_session SET revoked_at=now() WHERE tenant_id=%s AND token_sha256=%s
                                  AND revoked_at IS NULL RETURNING id""",
                               (principal.tenant, digest(secret))).fetchone()
            if row is not None:
                append_event(conn, principal.tenant, "session.ended", row["id"], {"subject": principal.subject})


# --------------------------------------------------------------------------- operator commands

def create_credential(database: Persistence, tenant: UUID, role: str, subject: str | None, label: str,
                      days: int) -> dict:
    """Issue a credential. The token is returned once and never stored."""
    if role not in ROLES or not 1 <= days <= 366 or not 0 < len(label) <= 80:
        raise ValueError(f"role must be one of {', '.join(ROLES)}, the label 1-80 characters and the lifetime 1-366 days")
    if subject is not None and not re.fullmatch(SUBJECT, subject):
        raise ValueError("subject may only contain letters, digits, '.', '_', '@' and '-'")
    token, credential, expires = secrets.token_urlsafe(48), uuid4(), _now() + timedelta(days=days)
    with database.transaction(tenant) as conn:
        conn.execute("""INSERT INTO credential (tenant_id,id,label,role,subject,token_sha256,expires_at)
                        VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                     (tenant, credential, label, role, subject, digest(token), expires))
        append_event(conn, tenant, "credential.created", credential, {"role": role, "subject": subject, "label": label})
    return {"id": str(credential), "token": token, "role": role, "subject": subject, "expires_at": expires.isoformat()}


def list_credentials(database: Persistence, tenant: UUID) -> list[dict]:
    with database.transaction(tenant) as conn:
        return conn.execute(
            """SELECT id, label, role, subject, created_at, expires_at, revoked_at,
                      revoked_at IS NULL AND expires_at > now() AS active
               FROM credential WHERE tenant_id=%s ORDER BY created_at""", (tenant,)).fetchall()


def revoke_credential(database: Persistence, tenant: UUID, credential: UUID) -> bool:
    """Revoke a credential and every session made from it. True when this call revoked it."""
    with database.transaction(tenant) as conn:
        row = conn.execute("""UPDATE credential SET revoked_at=now() WHERE tenant_id=%s AND id=%s AND revoked_at IS NULL
                              RETURNING token_sha256""", (tenant, credential)).fetchone()
        if row is None:
            return False
        conn.execute("""UPDATE api_session SET revoked_at=now() WHERE tenant_id=%s AND credential_sha256=%s
                        AND revoked_at IS NULL""", (tenant, row["token_sha256"]))
        append_event(conn, tenant, "credential.revoked", credential, {})
        return True


class FailureLimiter:
    """At most `limit` failed sign-ins per client within `window` seconds. Kept in this process: with several API
    processes each one counts for itself."""

    def __init__(self, limit: int = 10, window: float = 60, clients: int = 10_000):
        self.limit, self.window, self.clients = limit, window, clients
        self._failures: dict[str, deque] = {}
        self._lock = threading.Lock()

    def retry_after(self, client: str) -> int | None:
        """Seconds to wait when the client is over the limit, else None."""
        with self._lock:
            times = self._failures.get(client)
            while times and times[0] <= time.monotonic() - self.window:
                times.popleft()
            if not times:
                self._failures.pop(client, None)
                return None
            return None if len(times) < self.limit else max(1, int(times[0] + self.window - time.monotonic()) + 1)

    def failed(self, client: str) -> None:
        with self._lock:
            if client not in self._failures and len(self._failures) >= self.clients:
                self._failures.pop(next(iter(self._failures)))              # the oldest client entry
            self._failures.setdefault(client, deque(maxlen=self.limit)).append(time.monotonic())
