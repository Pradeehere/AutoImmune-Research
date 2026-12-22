"""Operator commands for an installation: python -m pipeline admin <command>.

    setup-db          migrate the database, create or update the restricted runtime login, grant it the tables
    tenant-create     add a tenant                    tenant-list    list tenants
    project-register  register a target of the operator registry for a tenant
    token-create      issue an API token (shown once) token-list     list tokens, never their value
    token-revoke      revoke a token and its browser sessions, effective immediately
    verify            check the whole installation without changing it

setup-db uses AUTOIMMUNE_MIGRATION_URL (an administrative URL) and AUTOIMMUNE_RUNTIME_PASSWORD. The other commands use
AUTOIMMUNE_DATABASE_URL (the restricted login) like the API and the worker. Each of these can instead be read from a
file, named by the variable with _FILE added. Passwords and tokens are never logged.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from uuid import UUID, uuid4

from pipeline.credentials import ROLES, create_credential, list_credentials, revoke_credential
from pipeline.persistence import Persistence, setting

REPO = Path(__file__).resolve().parent.parent


def setup_database(url: str, login: str, password: str, name: str | None = None) -> dict:
    """name: another database on the same server, instead of the one in the URL (a restored one before it is put in place)."""
    import psycopg
    from psycopg import sql

    plain_name = r"[a-z_][a-z0-9_]{0,62}"
    if not re.fullmatch(plain_name, login) or len(password) < 12:
        raise ValueError("the runtime login must be a plain name and its password at least 12 characters")
    if name is not None:
        if not re.fullmatch(plain_name, name):
            raise ValueError("--database must be a plain name")
        parts = urlsplit(url)
        url = urlunsplit(parts._replace(path=f"/{name}"))
    plain = re.sub(r"^postgres(ql)?(\+psycopg)?://", "postgresql://", url)
    done = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=REPO, capture_output=True, text=True,
                          env={**os.environ, "AUTOIMMUNE_DATABASE_URL": plain.replace("postgresql", "postgresql+psycopg", 1)})
    if done.returncode:
        raise RuntimeError("the migration failed: " + (done.stderr.strip().splitlines() or ["no output"])[-1][:300])
    role = sql.Identifier(login)
    with psycopg.connect(plain, connect_timeout=5) as conn:
        exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (login,)).fetchone()
        conn.execute(sql.SQL("{} ROLE {} WITH LOGIN PASSWORD {} NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE").format(
            sql.SQL("ALTER" if exists else "CREATE"), role, sql.Literal(password)))
        for statement in ("GRANT USAGE ON SCHEMA public TO {}",
                          "GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO {}",
                          "GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO {}",
                          # history is append-only for the application, and it never touches the migration record
                          "REVOKE UPDATE ON event, evidence_archive, evidence_row, artifact, patch FROM {}",
                          "REVOKE ALL ON alembic_version FROM {}", "GRANT SELECT ON alembic_version TO {}"):
            conn.execute(sql.SQL(statement).format(role))
        stamped = conn.execute("SELECT version_num FROM alembic_version").fetchone()
        if stamped is None:
            raise RuntimeError("the migration reported success but alembic_version holds no revision")
        version = stamped[0]
    return {"migration": version, "runtime_login": login, "login": "updated" if exists else "created"}


def create_tenant(database: Persistence, slug: str) -> dict:
    if not re.fullmatch(r"[a-z][a-z0-9-]{2,39}", slug):
        raise ValueError("a tenant slug has 3-40 lowercase letters, digits or hyphens and starts with a letter")
    tenant = uuid4()
    with database.transaction(tenant) as conn:
        if conn.execute("INSERT INTO tenant (id,slug) VALUES (%s,%s) ON CONFLICT (slug) DO NOTHING",
                        (tenant, slug)).rowcount == 0:
            raise ValueError(f"tenant {slug!r} already exists")
    return {"id": str(tenant), "slug": slug}


def list_tenants(database: Persistence) -> list[dict]:
    with database.transaction(UUID(int=0)) as conn:
        return conn.execute("SELECT id, slug, created_at FROM tenant ORDER BY slug").fetchall()


def find_tenant(database: Persistence, name: str) -> UUID:
    for tenant in list_tenants(database):
        if name in (tenant["slug"], str(tenant["id"])):
            return tenant["id"]
    raise ValueError(f"no tenant {name!r}; `python -m pipeline admin tenant-list` lists them")


def verify(database: Persistence, registry: Path | None, artifact_root: Path | None) -> dict:
    """Every check reports what it found; nothing is changed."""
    from pipeline import deploy, history
    from pipeline.targets import check_target
    from pipeline.worker import read_registry

    checks = []

    def check(name: str, action) -> None:
        try:
            ok, detail = action()
        except Exception as exc:
            ok, detail = False, f"{type(exc).__name__}: {str(exc)[:200]}"
        checks.append({"name": name, "ok": ok, "detail": detail})

    def schema():
        head = sorted(p.stem for p in (REPO / "migrations" / "versions").glob("[0-9]*.py"))[-1]
        with database.transaction(UUID(int=0)) as conn:
            role = conn.execute("SELECT rolsuper OR rolbypassrls AS wide FROM pg_roles "
                                "WHERE rolname=current_user").fetchone()
            found = conn.execute("SELECT version_num FROM alembic_version").fetchone()["version_num"]
        if role["wide"]:
            return False, "the login can bypass row-level security"
        return found == head, f"migration {found}" + ("" if found == head else f", expected {head}")

    def targets():
        found = read_registry(registry)
        for target in found.values():
            check_target(target.spec, target.root)
            if deploy.image_id(target.spec.runner) is None:
                return False, f"{target.spec.slug}: runner image {target.spec.runner[:19]}... is not on this Docker host"
        return bool(found), f"{len(found)} target(s) readable, sources and runner images present"

    def artifacts():
        return artifact_root.is_dir(), str(artifact_root)

    def workers():
        states = [history.platform_status(database, t["id"])["worker_alive"] for t in list_tenants(database)]
        return bool(states) and all(states), f"{sum(states)} of {len(states)} tenant(s) have a live worker"

    check("database", schema)
    if registry is not None:
        check("operator registry", targets)
    if artifact_root is not None:
        check("artifact directory", artifacts)
    check("worker", workers)
    return {"ok": all(c["ok"] for c in checks), "checks": checks}


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m pipeline admin", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    setup = commands.add_parser("setup-db")
    setup.add_argument("--runtime-login", default="autoimmune_runtime")
    setup.add_argument("--database", help="another database on the same server than the one in the URL")
    commands.add_parser("tenant-list")
    commands.add_parser("tenant-create").add_argument("--slug", required=True)
    parsers = {name: commands.add_parser(name) for name in ("project-register", "token-create", "token-list",
                                                            "token-revoke")}
    for sub in parsers.values():
        sub.add_argument("--tenant", required=True, help="tenant slug or id")
    parsers["project-register"].add_argument("--project", required=True)
    parsers["project-register"].add_argument("--registry", type=Path, default=os.environ.get("AUTOIMMUNE_REGISTRY"))
    parsers["token-create"].add_argument("--role", required=True, choices=ROLES)
    parsers["token-create"].add_argument("--subject", help="the person or service; needed to request or approve")
    parsers["token-create"].add_argument("--label", default="issued by the operator")
    parsers["token-create"].add_argument("--days", type=int, default=90, help="lifetime, 1-366 days (default 90)")
    parsers["token-revoke"].add_argument("--id", type=UUID, required=True)
    check = commands.add_parser("verify")
    check.add_argument("--registry", type=Path, default=os.environ.get("AUTOIMMUNE_REGISTRY"))
    check.add_argument("--artifact-root", type=Path, default=os.environ.get("AUTOIMMUNE_ARTIFACT_ROOT"))
    args = parser.parse_args(argv)
    try:
        result = _run(args)
    except KeyError as exc:
        print(f"REFUSED: the environment variable {exc} is not set", file=sys.stderr)
        return 2
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:                             # psycopg errors can quote the connection string: name them only
        print(f"FAILED: {type(exc).__name__} (is the database reachable and migrated?)", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, default=str))
    return 0 if not (args.command == "verify" and not result["ok"]) else 1


def _run(args):
    if args.command == "setup-db":
        return setup_database(setting("AUTOIMMUNE_MIGRATION_URL"), args.runtime_login,
                              setting("AUTOIMMUNE_RUNTIME_PASSWORD"), args.database)
    database = Persistence.from_environment()
    try:
        if args.command == "tenant-list":
            return list_tenants(database)
        if args.command == "tenant-create":
            return create_tenant(database, args.slug)
        if args.command == "verify":
            return verify(database, args.registry and Path(args.registry),
                          args.artifact_root and Path(args.artifact_root))
        tenant = find_tenant(database, args.tenant)
        if args.command == "token-create":
            return create_credential(database, tenant, args.role, args.subject, args.label, args.days)
        if args.command == "token-list":
            return list_credentials(database, tenant)
        if args.command == "token-revoke":
            if not revoke_credential(database, tenant, args.id):
                raise ValueError("no active token with this id")
            return {"revoked": str(args.id)}
        from pipeline.projects import register_project
        from pipeline.worker import read_registry
        if args.registry is None:
            raise ValueError("--registry or AUTOIMMUNE_REGISTRY is needed")
        target = read_registry(Path(args.registry)).get(args.project)
        if target is None:
            raise ValueError(f"the operator registry has no target {args.project!r}")
        return register_project(database, tenant, target)
    finally:
        database.close()
