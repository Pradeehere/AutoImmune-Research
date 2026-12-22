"""Worker for registered local targets: validation jobs, and lab releases for release-enabled targets."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import socket
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from uuid import UUID, uuid4

from psycopg import OperationalError

from pipeline.artifacts import ArtifactStore
from pipeline.jobs import Queue, report_progress, work_once
from pipeline.patches import PatchSource
from pipeline.persistence import Persistence
from pipeline.projects import NotOffered, check_offered
from pipeline.releases import ReleaseConfig, release_handler, sweep_orphaned
from pipeline.targets import Target, validate_target

LOG = logging.getLogger(__name__)
SWEEP_INTERVAL_S = 30          # orphaned-release sweep: at most this often (each sweep opens a database transaction)
DATABASE_RETRY_S = 5           # first pause after a database error; it doubles with each further error in a row
DATABASE_RETRY_MAX_S = 60      # longest pause while the database stays unreachable


@dataclass(frozen=True)
class RegisteredTarget:
    spec: Target
    root: Path
    release: ReleaseConfig | None = None
    tenants: tuple[str, ...] | None = None             # slugs that may use it; None: everybody, while there is one tenant


def manifest_digest(spec: Target) -> str:
    return hashlib.sha256(json.dumps(asdict(spec), sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def read_registry(path: Path) -> dict[str, RegisteredTarget]:
    data = json.loads(path.read_bytes())
    if not isinstance(data, list):
        raise ValueError("worker registry must be a list of operator-managed local targets")
    targets = {}
    for entry in data:
        if (not isinstance(entry, dict) or not {"manifest", "approved_root"} <= set(entry)
                or not set(entry) <= {"manifest", "approved_root", "release", "tenants"}):
            raise ValueError("worker registry entries require manifest and approved_root, and allow release and tenants")
        tenants = entry.get("tenants")
        if "tenants" in entry and (not isinstance(tenants, list) or not tenants or not all(
                isinstance(slug, str) and re.fullmatch(r"[a-z][a-z0-9-]{2,39}", slug) for slug in tenants)):
            raise ValueError("worker registry tenants must be a list of one or more tenant slugs")
        manifest = (path.parent / entry["manifest"]).resolve(strict=True)
        spec = Target.from_json(manifest.read_bytes())
        if spec.slug in targets:
            raise ValueError(f"worker registry has duplicate target slug {spec.slug}")
        release = ReleaseConfig.from_registry(entry["release"], spec.adapter) if "release" in entry else None
        targets[spec.slug] = RegisteredTarget(spec, (path.parent / entry["approved_root"]).resolve(strict=True),
                                              release, None if tenants is None else tuple(tenants))
    return targets


class TenantRegistry:
    """The registry as the worker's tenant may use it. Asked again for every job: a tenant added while the worker runs
    can end the use of an entry that names none."""

    def __init__(self, database: Persistence, tenant: UUID, registry: dict[str, RegisteredTarget]):
        self.database, self.tenant, self.registry = database, tenant, registry

    def __getitem__(self, slug: str) -> RegisteredTarget:
        target = self.registry[slug]
        with self.database.transaction(self.tenant) as conn:
            check_offered(conn, self.tenant, target)
        return target

    def get(self, slug: str | None) -> RegisteredTarget | None:
        if slug is None:                                 # a binding without a project names no registered target
            return None
        try:
            return self[slug]
        except (KeyError, NotOffered):
            return None


def validation_handler(registry: dict[str, RegisteredTarget] | TenantRegistry, store: ArtifactStore | PatchSource):
    def validate(payload: dict) -> dict:
        if set(payload) != {"project", "revision", "manifest_sha256", "patch_sha256"}:
            raise ValueError("invalid target validation payload")
        registered = registry[payload["project"]]
        if (payload["revision"] != registered.spec.revision
                or payload["manifest_sha256"] != manifest_digest(registered.spec)):
            raise ValueError("target configuration changed after enqueue")
        patch = store.read(payload["patch_sha256"]).decode("utf-8")
        return validate_target(registered.spec, registered.root, patch, report_progress)
    return validate


class Presence:
    """Keeps one row in the worker table fresh, so the console can tell a running worker from a missing one. It never
    stops the worker: a report that fails is tried again at the next interval."""

    def __init__(self, database: Persistence, tenant: UUID, kinds: list[str], interval: float = 15):
        self.database, self.tenant, self.kinds, self.interval = database, tenant, kinds, interval
        self.id, self._stop, self._thread = uuid4(), threading.Event(), None

    def report(self, stopped: bool = False) -> bool:
        try:
            with self.database.transaction(self.tenant) as conn:
                conn.execute(
                    """INSERT INTO worker (tenant_id,id,host,pid,kinds) VALUES (%s,%s,%s,%s,%s)
                       ON CONFLICT (tenant_id,id) DO UPDATE SET last_seen_at=now(),
                           stopped_at=CASE WHEN %s THEN now() END""",
                    (self.tenant, self.id, socket.gethostname(), os.getpid(), self.kinds, stopped))
            return True
        except Exception as exc:
            LOG.warning("worker presence not recorded: %s", type(exc).__name__)
            return False

    def __enter__(self):
        def loop():
            self.report()
            while not self._stop.wait(self.interval):
                self.report()
        self._thread = threading.Thread(target=loop, daemon=True, name="worker-presence")
        self._thread.start()
        return self

    def __exit__(self, *_):
        self._stop.set()
        self._thread.join(timeout=10)
        self.report(stopped=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenant", type=UUID, required=True)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--artifact-root", type=Path, required=True)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--stop-file", type=Path, help="end after the current job once this file exists")
    args = parser.parse_args()
    database = Persistence.from_environment()
    queue = Queue(database)
    registry = read_registry(args.registry)
    store = PatchSource(database, args.tenant, ArtifactStore(args.artifact_root / str(args.tenant) / "runtime"))
    offered = TenantRegistry(database, args.tenant, registry)
    handlers = {"target.validate": validation_handler(offered, store)}
    releasing = any(target.release is not None for target in registry.values())
    if releasing:
        handlers["target.release"] = release_handler(database, args.tenant, offered, store, args.artifact_root,
                                                     manifest_digest)
    with Presence(database, args.tenant, sorted(handlers)):
        return _loop(args, database, queue, handlers, releasing)


def _loop(args, database: Persistence, queue: Queue, handlers: dict, releasing: bool) -> int:
    next_sweep = time.monotonic()
    database_errors = 0                                    # database errors in a row; 0 once a loop pass succeeds
    try:
        while True:
            if args.stop_file is not None and args.stop_file.exists():
                LOG.info("stop file found; the worker ends")
                return 0
            if releasing and time.monotonic() >= next_sweep:
                next_sweep = time.monotonic() + SWEEP_INTERVAL_S
                try:                                       # releases whose job will never run again
                    sweep_orphaned(database, args.tenant, args.artifact_root)
                except Exception:                          # retried on the next loop; validation work continues
                    LOG.exception("release sweep failed")
            try:
                worked = work_once(queue, args.tenant, handlers)
            except OperationalError as exc:
                if args.once:
                    raise
                # PostgreSQL unreachable or slow to answer (for example a connect timeout under load). A job claimed
                # before the error keeps its lease only until it expires; then it is requeued, and fencing refuses
                # any late result. Any other exception still ends the worker. The retry is logged but not bounded,
                # like the sweep: a long-running worker waits for the database rather than exiting.
                database_errors += 1
                wait = min(DATABASE_RETRY_S * 2 ** min(database_errors - 1, 8), DATABASE_RETRY_MAX_S)
                if database_errors == 1:                   # one traceback per outage, then one line per error
                    LOG.exception("database error in the worker loop; retrying in %s s", wait)
                else:
                    LOG.warning("database error %d in a row in the worker loop: %s; retrying in %s s",
                                database_errors, exc, wait)
                time.sleep(wait)
                continue
            if database_errors:
                LOG.warning("worker loop reached the database again after %d errors in a row", database_errors)
                database_errors = 0
            if args.once:
                return 0
            if not worked:
                time.sleep(1)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
