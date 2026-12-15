"""Private API for operator-registered, validation-only targets."""

import hashlib
import hmac
import json
import os
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, StringConstraints
from psycopg import OperationalError
from psycopg.types.json import Jsonb

from pipeline.artifacts import ArtifactError, ArtifactStore
from pipeline.incidents import record_failed_test
from pipeline.jobs import Queue, QueueConflict, QueueFull
from pipeline.persistence import Persistence, append_event
from pipeline.targets import TargetError, check_target
from pipeline.worker import RegisteredTarget, manifest_digest, read_registry

Slug = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{2,39}$")]
Hash = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


@dataclass(frozen=True)
class Principal:
    tenant: UUID
    role: str


class IncidentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    attempt_id: UUID


class JobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project: Slug
    patch_sha256: Hash


def create_app(database: Persistence, registry: dict[str, RegisteredTarget], artifact_root: Path,
               tokens: dict[str, Principal]) -> FastAPI:
    app = FastAPI(title="AutoImmune private validation", version="0.1.0")
    queue = Queue(database)

    def identify(authorization: Annotated[str | None, Header()] = None) -> Principal:
        scheme, _, token = (authorization or "").partition(" ")
        if scheme.lower() == "bearer" and 32 <= len(token) <= 384:
            digest = hashlib.sha256(token.encode()).hexdigest()
            for expected, principal in tokens.items():
                if hmac.compare_digest(digest, expected):
                    return principal
        raise HTTPException(401, "valid bearer credentials required", headers={"WWW-Authenticate": "Bearer"})

    def require_writer(principal: Principal) -> None:
        if principal.role not in ("admin", "operator"):
            raise HTTPException(403, "operator role required")

    def project_row(tenant: UUID, slug: str) -> dict:
        with database.transaction(tenant) as conn:
            row = conn.execute(
                "SELECT id,slug FROM project WHERE tenant_id=%s AND slug=%s", (tenant, slug),
            ).fetchone()
        if row is None or slug not in registry:
            raise HTTPException(404, "registered local target does not exist")
        return row

    @app.exception_handler(OperationalError)
    async def database_unavailable(_, __):
        return JSONResponse(status_code=503, content={"detail": "database unavailable"})

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/ready")
    def ready():
        with database.transaction(UUID(int=0)) as conn:
            conn.execute("SELECT 1 FROM project LIMIT 0")
        return {"status": "ready"}

    @app.get("/v1/session")
    def session(principal: Annotated[Principal, Depends(identify)]):
        return principal

    @app.get("/v1/projects")
    def projects(principal: Annotated[Principal, Depends(identify)],
                 limit: Annotated[int, Query(ge=1, le=100)] = 50, after: str = ""):
        with database.transaction(principal.tenant) as conn:
            return conn.execute(
                "SELECT id,slug FROM project WHERE tenant_id=%s AND slug>%s ORDER BY slug LIMIT %s",
                (principal.tenant, after, limit),
            ).fetchall()

    @app.post("/v1/projects/{slug}")
    def register(slug: Slug, principal: Annotated[Principal, Depends(identify)]):
        if principal.role != "admin":
            raise HTTPException(403, "admin role required")
        target = registry.get(slug)
        if target is None:
            raise HTTPException(404, "target is absent from the operator registry")
        try:
            report = check_target(target.spec, target.root)
        except (TargetError, OSError) as exc:
            raise HTTPException(422, "configured source failed onboarding checks") from exc
        with database.transaction(principal.tenant) as conn:
            conn.execute(
                "INSERT INTO project (tenant_id,id,slug) VALUES (%s,%s,%s) ON CONFLICT (tenant_id,slug) DO NOTHING",
                (principal.tenant, uuid4(), slug),
            )
            row = conn.execute("SELECT id FROM project WHERE tenant_id=%s AND slug=%s",
                               (principal.tenant, slug)).fetchone()
            spec = jsonable_encoder(asdict(target.spec))
            inserted = conn.execute(
                """INSERT INTO project_revision (tenant_id,project_id,revision,manifest)
                   VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                (principal.tenant, row["id"], target.spec.revision, Jsonb(spec)),
            ).rowcount
            if inserted:
                append_event(conn, principal.tenant, "project.registered", row["id"],
                             {"slug": slug, "revision": target.spec.revision})
            else:
                existing = conn.execute(
                    "SELECT manifest FROM project_revision WHERE tenant_id=%s AND project_id=%s AND revision=%s",
                    (principal.tenant, row["id"], target.spec.revision),
                ).fetchone()
                if existing["manifest"] != spec:
                    raise HTTPException(409, "revision is already bound to a different manifest")
        return {"id": row["id"], **report}

    @app.post("/v1/projects/{slug}/incidents")
    def incident(slug: Slug, body: IncidentRequest, principal: Annotated[Principal, Depends(identify)]):
        require_writer(principal)
        project = project_row(principal.tenant, slug)
        spec = registry[slug].spec
        try:
            incident_id, created = record_failed_test(database, principal.tenant, project["id"],
                                                       revision=spec.revision, selector=spec.test,
                                                       attempt=body.attempt_id)
        except LookupError as exc:
            raise HTTPException(409, "configured revision must be registered") from exc
        return {"id": incident_id, "created": created}

    @app.post("/v1/jobs", status_code=202)
    def enqueue(body: JobRequest, principal: Annotated[Principal, Depends(identify)],
                idempotency_key: Annotated[str, Header(min_length=1, max_length=128)]):
        require_writer(principal)
        project = project_row(principal.tenant, body.project)
        spec = registry[body.project].spec
        with database.transaction(principal.tenant) as conn:
            revision = conn.execute(
                "SELECT manifest FROM project_revision WHERE tenant_id=%s AND project_id=%s AND revision=%s",
                (principal.tenant, project["id"], spec.revision),
            ).fetchone()
        if revision is None or revision["manifest"] != jsonable_encoder(asdict(spec)):
            raise HTTPException(409, "worker manifest differs from the registered project revision")
        try:
            ArtifactStore(artifact_root / str(principal.tenant) / "runtime").read(body.patch_sha256)
        except (ArtifactError, OSError) as exc:
            raise HTTPException(422, "staged patch could not be verified") from exc
        payload = {"project": spec.slug, "revision": spec.revision, "manifest_sha256": manifest_digest(spec),
                   "patch_sha256": body.patch_sha256}
        try:
            return {"id": queue.enqueue(principal.tenant, "target.validate", idempotency_key, payload)}
        except QueueConflict as exc:
            raise HTTPException(409, "idempotency key already bound") from exc
        except QueueFull as exc:
            raise HTTPException(429, "tenant queue is full") from exc

    @app.get("/v1/jobs/{job_id}")
    def job(job_id: UUID, principal: Annotated[Principal, Depends(identify)]):
        found = queue.get(principal.tenant, job_id)
        if found is None:
            raise HTTPException(404, "job does not exist")
        return found

    @app.post("/v1/jobs/{job_id}/cancel")
    def cancel(job_id: UUID, principal: Annotated[Principal, Depends(identify)]):
        require_writer(principal)
        if queue.get(principal.tenant, job_id) is None:
            raise HTTPException(404, "job does not exist")
        if not queue.cancel(principal.tenant, job_id):
            raise HTTPException(409, "only queued validation jobs can be cancelled")
        return {"state": "cancelled"}

    @app.get("/v1/events")
    def events(principal: Annotated[Principal, Depends(identify)],
               last_event_id: Annotated[int, Header(ge=0)] = 0,
               once: bool = False):
        initial = database.events(principal.tenant, after=last_event_id)

        def stream():
            cursor = last_event_id
            rows = initial
            deadline = time.monotonic() + 25
            while True:
                for row in rows:
                    cursor = row["sequence"]
                    yield f"id: {cursor}\ndata: {json.dumps(jsonable_encoder(row))}\n\n"
                if once or time.monotonic() >= deadline:
                    break
                yield ": keepalive\n\n"
                time.sleep(1)
                try:
                    rows = database.events(principal.tenant, after=cursor)
                except OperationalError:
                    break
        return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})

    return app


def from_environment() -> FastAPI:
    registry = read_registry(Path(os.environ["AUTOIMMUNE_REGISTRY"]))
    tokens = {}
    for identity in json.loads(Path(os.environ["AUTOIMMUNE_TOKEN_REGISTRY"]).read_bytes()):
        digest = identity["token_sha256"]
        if (len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest) or digest in tokens
                or identity["role"] not in {"admin", "operator", "reader", "reviewer"}):
            raise ValueError("invalid or duplicate API credential")
        tokens[digest] = Principal(UUID(identity["tenant_id"]), identity["role"])
    if not tokens:
        raise ValueError("at least one operator-provisioned API credential is required")
    return create_app(Persistence.from_environment(), registry, Path(os.environ["AUTOIMMUNE_ARTIFACT_ROOT"]), tokens)
