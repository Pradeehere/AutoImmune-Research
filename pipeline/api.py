"""Private API for operator-registered targets: validation, and approved lab releases of release-enabled targets.

Clients authenticate with a bearer credential, or with the session cookie a browser gets from POST /v1/session. A
request that changes something with a cookie also needs the session's X-CSRF-Token. Errors are always
{"detail": text, "code": word, "request_id": id}; invalid input adds "errors" with the field names, never the values.
"""

import json
import logging
import os
import time
from collections.abc import Callable
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Literal, NoReturn, Protocol
from uuid import UUID, uuid4

from fastapi import Cookie, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints
from psycopg import DataError, OperationalError
from starlette.exceptions import HTTPException as StarletteHTTPException

from pipeline import history, releases
from pipeline.artifacts import ArtifactError, ArtifactStore
from pipeline.credentials import (SESSION_MAX_S, SUBJECT, Credentials, FailureLimiter, Principal, TokenFile,
                                  csrf_token, digest)
from pipeline.deploy import load_config
from pipeline.incidents import record_failed_test
from pipeline.jobs import Queue, QueueConflict, QueueFull
from pipeline.patches import FILENAME, MAX_PATCH, PatchRefused, PatchSource, summary, upload
from pipeline.persistence import Persistence
from pipeline.projects import NotOffered, RevisionConflict, check_offered, register_project
from pipeline.streams import EventFeed
from pipeline.targets import TargetError
from pipeline.worker import RegisteredTarget, TenantRegistry, manifest_digest, read_registry

LOG = logging.getLogger(__name__)
ACCESS_LOG = logging.getLogger("autoimmune.access")
COOKIE = "autoimmune_session"
MAX_BODY = MAX_PATCH * 2 + 4096                       # a JSON-escaped patch plus its metadata
STREAM_S = 25                                         # a stream ends after this; the client continues from its cursor

__all__ = ["Principal", "SUBJECT", "create_app", "from_environment"]


def _storable(value: str) -> str:
    if "\0" in value:                                 # PostgreSQL text cannot hold NUL
        raise ValueError("NUL characters are not allowed")
    if any("\ud800" <= ch <= "\udfff" for ch in value):       # JSON can carry half a character pair, UTF-8 cannot
        raise ValueError("unpaired surrogates are not allowed")
    return value


Slug = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{2,39}$")]
Hash = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Text = Annotated[str, AfterValidator(_storable)]
Key = Annotated[str, Header(min_length=1, max_length=128, pattern=r"^[\x20-\x7e]+$")]
PageSize = Annotated[int, Query(ge=1, le=100)]


class IncidentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    attempt_id: UUID


class JobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project: Slug
    patch_sha256: Hash


class ReleaseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project: Slug
    validation_job_id: UUID


class VerdictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    binding_sha256_seen: Hash
    comment: Annotated[Text, StringConstraints(max_length=2000)] = ""


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: Annotated[Text, StringConstraints(min_length=1, max_length=512)]


class PatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project: Slug
    filename: Annotated[str, StringConstraints(pattern=FILENAME)]
    sha256: Hash
    content: Annotated[Text, StringConstraints(min_length=1, max_length=MAX_PATCH)]


_CODES = {400: "bad_request", 401: "unauthenticated", 403: "forbidden", 404: "not_found", 405: "method_not_allowed",
          409: "conflict", 413: "too_large", 422: "invalid_request", 429: "too_many_requests", 503: "unavailable"}


def _error(request: Request, status: int, detail: str, code: str | None = None, headers=None, **extra) -> JSONResponse:
    return JSONResponse(status_code=status, headers=headers, content=jsonable_encoder({
        "detail": detail, "code": code or _CODES.get(status, "error"),
        "request_id": getattr(request.state, "request_id", None), **extra}))


def _install_errors(app: FastAPI) -> None:
    @app.exception_handler(releases.ReleaseError)
    async def release_refused(request, exc: releases.ReleaseError):
        return _error(request, exc.status, exc.detail, exc.code)

    @app.exception_handler(OperationalError)
    async def database_unavailable(request, exc):
        LOG.warning("database unavailable on %s %s: %s", request.method, request.url.path, exc)
        return _error(request, 503, "database unavailable")

    @app.exception_handler(StarletteHTTPException)
    async def refused(request, exc):
        return _error(request, exc.status_code, str(exc.detail), headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):                     # field names and reasons only: a value may be a credential
        problems = [{"field": ".".join(str(part) for part in e["loc"]), "message": e["msg"]} for e in exc.errors()]
        return _error(request, 422, "the request is not valid: " + "; ".join(
            f"{p['field']}: {p['message']}" for p in problems[:3]), errors=problems[:20])

    @app.exception_handler(DataError)
    async def unusable_value(request, exc):
        return _error(request, 422, "a value in the request cannot be stored")

    @app.exception_handler(NotOffered)
    async def not_offered(request, exc: NotOffered):     # another tenant's target looks like one that does not exist
        return _error(request, 404, "registered local target does not exist") if exc.named else _error(
            request, 409, str(exc), "tenants_not_named")

    @app.exception_handler(history.BadCursor)
    async def bad_cursor(request, exc):
        return _error(request, 422, str(exc))

    @app.exception_handler(PatchRefused)
    async def patch_refused(request, exc):
        return _error(request, 422, str(exc), "patch_refused", problems=exc.problems)

    @app.exception_handler(Exception)
    async def failed(request, exc):
        LOG.exception("unhandled error, request %s", getattr(request.state, "request_id", None))
        return _error(request, 500, "internal error", "internal_error")


def _install_request_log(app: FastAPI) -> None:
    @app.middleware("http")
    async def request_log(request: Request, call_next):
        request.state.request_id, started = uuid4().hex, time.perf_counter()
        length = request.headers.get("content-length", "0")
        if not length.isdigit() or int(length) > MAX_BODY or (
                "transfer-encoding" in request.headers and request.method != "GET"):
            response = _error(request, 413, f"the request body must state its length and have at most {MAX_BODY} bytes")
        else:
            response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers.setdefault("Cache-Control", "no-store")
        response.headers["X-Content-Type-Options"] = "nosniff"
        principal, route = getattr(request.state, "principal", None), request.scope.get("route")
        ACCESS_LOG.info(json.dumps({                     # no query string, headers or body: those can hold secrets
            "event": "request", "request_id": request.state.request_id, "method": request.method,
            "route": getattr(route, "path", "unmatched"), "status": response.status_code,
            "ms": round((time.perf_counter() - started) * 1000, 1),
            "tenant": str(principal.tenant) if principal else None, "role": principal.role if principal else None}))
        return response


class _Refuse(Protocol):
    """refuse() below: always raises (401, or 429 once the client failed too often)."""

    def __call__(self, request: Request, token: str | None = None) -> NoReturn: ...


def _identifier(credentials: Credentials, limiter: FailureLimiter, trust_proxy: bool
                ) -> tuple[Callable[..., Principal], Callable[[Request, str], None], _Refuse]:
    def client(request: Request) -> str:
        forwarded = request.headers.get("x-real-ip") if trust_proxy else None
        return forwarded or (request.client.host if request.client else "unknown")

    # Failures are counted per address, and per address and credential. Everybody behind one gateway shares an address,
    # so the address alone never stops a credential before it was looked at: that would let one client lock out all
    # others. It only turns the answer to a further failure into 429, whichever credential is tried. A sign-in with a
    # credential that itself failed too often from this address is refused before the database is asked. Guessing gains
    # nothing from this: a valid credential always worked as a bearer token here, and issued ones have 384 random bits.
    def guess(request: Request, token: str) -> str:
        return f"{client(request)} {digest(token)[:16]}"

    def refuse(request: Request, token: str | None = None) -> NoReturn:
        """A refused credential: counted, and answered with 429 once the client has failed too often."""
        if token is not None and limiter.retry_after(client(request)) is None:       # so one address adds few entries
            limiter.failed(guess(request, token))
        limiter.failed(client(request))
        over(client(request))
        raise HTTPException(401, "valid bearer credentials required", headers={"WWW-Authenticate": "Bearer"})

    def throttle(request: Request, token: str):
        over(guess(request, token))

    def over(counted: str):
        wait = limiter.retry_after(counted)
        if wait is not None:
            raise HTTPException(429, "too many failed sign-ins; try again later", headers={"Retry-After": str(wait)})

    def identify(request: Request, authorization: Annotated[str | None, Header()] = None,
                 autoimmune_session: Annotated[str | None, Cookie()] = None,
                 x_csrf_token: Annotated[str | None, Header()] = None,
                 x_autoimmune_background: Annotated[str | None, Header()] = None) -> Principal:
        principal = None
        if authorization is not None:
            scheme, _, token = authorization.partition(" ")
            principal = credentials.bearer(token) if scheme.lower() == "bearer" else None
            if principal is None:
                refuse(request)
        elif autoimmune_session:
            # The event stream reconnects for ever and pages reload by themselves: neither shows that somebody is there.
            found = credentials.session(autoimmune_session, request.url.path == "/v1/events" or x_autoimmune_background == "1")
            if found is None:
                raise HTTPException(401, "the session has ended; sign in again")
            principal, request.state.session_expires = found
            if request.method not in ("GET", "HEAD") and x_csrf_token != csrf_token(autoimmune_session):
                raise HTTPException(403, "the request lacks this session's X-CSRF-Token")
        else:
            raise HTTPException(401, "valid bearer credentials required", headers={"WWW-Authenticate": "Bearer"})
        request.state.principal = principal
        return principal

    return identify, throttle, refuse


def create_app(database: Persistence, registry: dict[str, RegisteredTarget], artifact_root: Path,
               tokens: dict[str, Principal] | TokenFile, *, docs: bool = False, secure_cookie: bool = True,
               trust_proxy: bool = False, limiter: FailureLimiter | None = None) -> FastAPI:
    feed = EventFeed(database)

    @asynccontextmanager
    async def lifespan(_):
        yield
        await feed.close()

    app = FastAPI(title="AutoImmune private validation and lab release", version="0.3.0", lifespan=lifespan,
                  docs_url="/docs" if docs else None, redoc_url=None, openapi_url="/openapi.json" if docs else None)
    queue = Queue(database)
    credentials = Credentials(database, tokens)
    identify, throttle, refuse = _identifier(credentials, limiter or FailureLimiter(), trust_proxy)
    _install_errors(app)
    _install_request_log(app)
    Caller = Annotated[Principal, Depends(identify)]

    def patches(tenant: UUID) -> PatchSource:
        return PatchSource(database, tenant, ArtifactStore(artifact_root / str(tenant) / "runtime"))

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
            check_offered(conn, tenant, registry[slug])
        return row

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/ready")
    def ready():
        with database.transaction(UUID(int=0)) as conn:
            conn.execute("SELECT 1 FROM project LIMIT 0")
        return {"status": "ready"}

    @app.post("/v1/session")
    def sign_in(request: Request, body: LoginRequest, response: Response):
        throttle(request, body.token)
        found = credentials.login(body.token)
        if found is None:
            refuse(request, body.token)
        principal, secret, expires = found
        response.set_cookie(COOKIE, secret, max_age=SESSION_MAX_S, httponly=True, secure=secure_cookie,
                            samesite="strict", path="/v1")
        return {**asdict(principal), "expires_at": expires, "csrf_token": csrf_token(secret)}

    @app.get("/v1/session")
    def session(request: Request, principal: Caller, autoimmune_session: Annotated[str | None, Cookie()] = None):
        expires = getattr(request.state, "session_expires", None)
        if expires is None or not autoimmune_session:    # signed in with a bearer token: no session, no CSRF token
            return asdict(principal)
        return {**asdict(principal), "expires_at": expires, "csrf_token": csrf_token(autoimmune_session)}

    @app.delete("/v1/session", status_code=204)
    def sign_out(principal: Caller, response: Response,
                 autoimmune_session: Annotated[str | None, Cookie()] = None):
        if autoimmune_session:
            credentials.logout(principal, autoimmune_session)
        response.delete_cookie(COOKIE, path="/v1", secure=secure_cookie, httponly=True, samesite="strict")

    @app.get("/v1/status")
    def status(principal: Caller):
        return {**history.platform_status(database, principal.tenant), "streams": feed.open_streams}

    @app.get("/v1/projects")
    def projects(principal: Caller,
                 limit: PageSize = 50, after: Annotated[Text, Query(max_length=40)] = ""):
        with database.transaction(principal.tenant) as conn:
            rows = conn.execute(
                "SELECT id,slug FROM project WHERE tenant_id=%s AND slug>%s ORDER BY slug LIMIT %s",
                (principal.tenant, after, limit),
            ).fetchall()
        offered = TenantRegistry(database, principal.tenant, registry)
        found = [(row, offered.get(row["slug"])) for row in rows]
        return [{**row, "configured": target is not None,
                 **({"adapter": target.spec.adapter, "revision": target.spec.revision,
                     "releasable": target.release is not None} if target is not None else {})}
                for row, target in found]

    @app.post("/v1/projects/{slug}")
    def register(slug: Slug, principal: Caller):
        if principal.role != "admin":
            raise HTTPException(403, "admin role required")
        target = registry.get(slug)
        if target is None:
            raise HTTPException(404, "target is absent from the operator registry")
        try:
            return register_project(database, principal.tenant, target)
        except (TargetError, OSError) as exc:
            raise HTTPException(422, "configured source failed onboarding checks") from exc
        except RevisionConflict as exc:
            raise HTTPException(409, "revision is already bound to a different manifest") from exc

    @app.post("/v1/projects/{slug}/incidents")
    def incident(slug: Slug, body: IncidentRequest, principal: Caller):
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

    @app.get("/v1/incidents")
    def incidents(principal: Caller, project: Slug | None = None, limit: PageSize = 25,
                  cursor: Annotated[str | None, Query(max_length=200)] = None):
        return history.list_incidents(database, principal.tenant, project=project, cursor=cursor, limit=limit)

    @app.post("/v1/patches", status_code=201)
    def upload_patch(body: PatchRequest, principal: Caller, response: Response):
        require_writer(principal)
        project, target = project_row(principal.tenant, body.project), registry[body.project]
        stored = upload(database, principal.tenant, principal.subject, project, target.spec, target.root,
                        body.filename, body.content.encode("utf-8"), body.sha256)
        if not stored["created"]:
            response.status_code = 200
        return stored

    @app.get("/v1/patches")
    def list_patches(principal: Caller, project: Slug | None = None, limit: PageSize = 50):
        return history.list_patches(database, principal.tenant, project=project, limit=limit)

    @app.get("/v1/patches/{sha256}")
    def patch(sha256: Hash, principal: Caller):
        try:
            diff = patches(principal.tenant).read(sha256).decode("utf-8")
        except (ArtifactError, OSError, UnicodeDecodeError) as exc:
            raise HTTPException(404, "patch does not exist") from exc
        return {"sha256": sha256, "diff": diff, **summary(diff)}

    @app.get("/v1/jobs")
    def jobs(principal: Caller, state: Literal["queued", "running", "succeeded", "dead", "cancelled"] | None = None,
             kind: Literal["target.validate", "target.release"] | None = None, project: Slug | None = None,
             cursor: Annotated[str | None, Query(max_length=200)] = None, limit: PageSize = 25):
        return history.list_jobs(database, principal.tenant, state=state, kind=kind, project=project, cursor=cursor,
                                 limit=limit)

    @app.post("/v1/jobs", status_code=202)
    def enqueue(body: JobRequest, principal: Caller,
                idempotency_key: Key):
        require_writer(principal)
        if idempotency_key.startswith("release:"):           # releases queue their own jobs under these keys
            raise HTTPException(422, "an Idempotency-Key must not start with release:")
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
            patches(principal.tenant).read(body.patch_sha256)
        except (ArtifactError, OSError) as exc:
            raise HTTPException(422, "staged patch could not be verified") from exc
        payload = {"project": spec.slug, "revision": spec.revision, "manifest_sha256": manifest_digest(spec),
                   "patch_sha256": body.patch_sha256}
        try:
            return {"id": queue.enqueue(principal.tenant, "target.validate", idempotency_key, payload,
                                        requested_by=principal.subject)}
        except QueueConflict as exc:
            raise HTTPException(409, "idempotency key already bound") from exc
        except QueueFull as exc:
            raise HTTPException(429, "tenant queue is full") from exc

    @app.get("/v1/jobs/{job_id}")
    def job(job_id: UUID, principal: Caller):
        found = history.job_detail(database, principal.tenant, job_id)
        if found is None:
            raise HTTPException(404, "job does not exist")
        writer = principal.role in ("admin", "operator")
        target = TenantRegistry(database, principal.tenant, registry).get(found["project"]) \
            if writer and found["result"] == "passed" else None
        found["actions"] = [name for name, allowed in (
            ("cancel", writer and found["state"] == "queued" and found["kind"] == "target.validate"),
            ("request_release", writer and principal.subject and found["result"] == "passed" and target is not None
             and target.release is not None and found["revision"] == target.spec.revision
             and all(r["state"] == "aborted" for r in found["releases"]))) if allowed]
        return found

    @app.post("/v1/jobs/{job_id}/cancel")
    def cancel(job_id: UUID, principal: Caller):
        require_writer(principal)
        if queue.get(principal.tenant, job_id) is None:
            raise HTTPException(404, "job does not exist")
        if not queue.cancel(principal.tenant, job_id):
            raise HTTPException(409, "only queued validation jobs can be cancelled")
        return {"state": "cancelled"}

    @app.post("/v1/releases", status_code=202)
    def request_release(body: ReleaseRequest, principal: Caller,
                        idempotency_key: Key):
        require_writer(principal)
        if not principal.subject:
            raise HTTPException(403, "releases require a credential with a provisioned subject")
        project = project_row(principal.tenant, body.project)
        registered = registry[body.project]
        if registered.release is None:
            raise HTTPException(422, "project has no release environment in the operator registry")
        return releases.request_release(
            database, queue, principal.tenant, principal.subject, project, registered,
            manifest_digest(registered.spec), body.validation_job_id, idempotency_key,
            patches(principal.tenant), load_config())

    @app.get("/v1/releases")
    def list_releases(principal: Caller,
                      limit: PageSize = 50):
        return releases.list_releases(database, principal.tenant, limit)

    @app.get("/v1/releases/{release_id}")
    def release_status(release_id: UUID, principal: Caller):
        found = releases.get_release(database, principal.tenant, release_id)
        if found is None:
            raise HTTPException(404, "release does not exist")
        return found

    @app.get("/v1/releases/{release_id}/evidence")
    def release_evidence(release_id: UUID, principal: Caller):
        found = releases.release_evidence(database, principal.tenant, release_id, patches(principal.tenant))
        if found is None:
            raise HTTPException(404, "release does not exist")
        return found

    @app.post("/v1/releases/{release_id}/approve")
    def approve_release(release_id: UUID, body: VerdictRequest, principal: Caller):
        return releases.decide_approval(database, queue, principal.tenant, principal.subject, principal.role,
                                        release_id, "approve", body.binding_sha256_seen, body.comment)

    @app.post("/v1/releases/{release_id}/reject")
    def reject_release(release_id: UUID, body: VerdictRequest, principal: Caller):
        return releases.decide_approval(database, queue, principal.tenant, principal.subject, principal.role,
                                        release_id, "reject", body.binding_sha256_seen, body.comment)

    @app.post("/v1/releases/{release_id}/abort")
    def abort_release(release_id: UUID, principal: Caller):
        require_writer(principal)
        return releases.request_abort(database, queue, principal.tenant, principal.subject, release_id)

    @app.get("/v1/events/history")
    def event_history(principal: Caller, before: Annotated[int | None, Query(ge=1)] = None, limit: PageSize = 50,
                      subject: UUID | None = None,
                      area: Literal["job", "release", "approval", "incident", "project", "patch", "session",
                                    "credential", "evidence"] | None = None):
        return history.event_history(database, principal.tenant, before=before, limit=limit, subject=subject,
                                     area=area)

    @app.get("/v1/events")
    def events(principal: Caller, last_event_id: Annotated[int, Header(ge=0)] = 0, once: bool = False,
               subject: UUID | None = None):
        first = database.events(principal.tenant, after=last_event_id, subject=subject)      # before the 200 is sent
        return StreamingResponse(feed.stream(principal.tenant, last_event_id, first, subject, 0 if once else STREAM_S),
                                 media_type="text/event-stream", headers={"Cache-Control": "no-store"})

    return app


def from_environment() -> FastAPI:
    def flag(name: str, default: str) -> bool:
        return os.environ.get(name, default).lower() in ("1", "true", "yes")

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    registry = read_registry(Path(os.environ["AUTOIMMUNE_REGISTRY"]))
    token_file = os.environ.get("AUTOIMMUNE_TOKEN_REGISTRY")         # optional: credentials can live in the database
    return create_app(Persistence.from_environment(), registry, Path(os.environ["AUTOIMMUNE_ARTIFACT_ROOT"]),
                      TokenFile(Path(token_file)) if token_file else {}, docs=flag("AUTOIMMUNE_API_DOCS", "0"),
                      secure_cookie=flag("AUTOIMMUNE_COOKIE_SECURE", "1"),
                      trust_proxy=flag("AUTOIMMUNE_TRUST_PROXY", "0"))
