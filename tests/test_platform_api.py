"""Sessions, credentials, job history, patch uploads, events and error handling of the private API.

These run against a real migrated PostgreSQL database (AUTOIMMUNE_TEST_DATABASE_URL, restricted login). Validation
reports are synthetic fixtures finished through the real queue; no container is started.
"""

import asyncio
import hashlib
import json
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

pytest.importorskip("fastapi")
psycopg = pytest.importorskip("psycopg")
from fastapi.testclient import TestClient  # noqa: E402

from pipeline import admin, credentials, releases  # noqa: E402
from pipeline.api import COOKIE, Principal, create_app  # noqa: E402
from pipeline.credentials import FailureLimiter, TokenFile  # noqa: E402
from pipeline.jobs import Queue, report_progress, work_once  # noqa: E402
from pipeline.persistence import Persistence, append_event  # noqa: E402
from pipeline.projects import NotOffered, check_offered, register_project  # noqa: E402
from pipeline.releases import ReleaseConfig  # noqa: E402
from pipeline.streams import POLL_S, EventFeed  # noqa: E402
from pipeline.targets import Target  # noqa: E402
from pipeline.worker import (Presence, RegisteredTarget, TenantRegistry, manifest_digest, read_registry,  # noqa: E402
                             validation_handler)

STOCK = "package demo;\npublic class Stock {\n    public static int remaining() { return 0; }\n}\n"


def diff(value=1, path="src/main/java/demo/Stock.java", old="return 0;"):
    return (f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n@@ -1,4 +1,4 @@\n package demo;\n"
            f" public class Stock {{\n-    public static int remaining() {{ {old} }}\n"
            f"+    public static int remaining() {{ return {value}; }}\n }}\n")


GATES = {"V0": {"status": "pass"}, "V1": {"status": "pass"}, "V2": {"status": "pass"},
         "V3": {"status": "pass", "new_findings": []}}


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


@pytest.fixture(scope="module")
def w(tmp_path_factory):
    url = os.environ.get("AUTOIMMUNE_TEST_DATABASE_URL")
    if not url:
        pytest.skip("requires a migrated local PostgreSQL test database")
    tmp = tmp_path_factory.mktemp("platform")
    db = Persistence(url, pool_size=8)
    root = tmp / "repository"
    for name, body in {"pom.xml": "<project/>\n", "src/main/java/demo/Stock.java": STOCK,
                       "src/test/java/demo/StockTest.java": "package demo;\nclass StockTest {}\n"}.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(body.encode())
    git(root, "init", "-q")
    git(root, "-c", "core.autocrlf=false", "add", ".")
    git(root, "-c", "user.name=Tests", "-c", "user.email=tests@example.invalid", "commit", "-qm", "fixture")
    spec = Target.from_json(json.dumps({
        "schema_version": 1, "slug": "stock-lab", "adapter": "java-maven", "revision": git(root, "rev-parse", "HEAD"),
        "runner": "sha256:" + "b" * 64, "license": "MIT", "consent_ref": "synthetic-test", "source_dir": ".",
        "production_roots": ["src/main/java/demo/"], "test": "demo.StockTest"}).encode())
    a, b = (admin.create_tenant(db, f"t-{uuid4().hex[:12]}") for _ in range(2))
    registry = {spec.slug: RegisteredTarget(spec, root, ReleaseConfig(releases.ENVIRONMENT), (a["slug"], b["slug"]))}
    from uuid import UUID
    left, right = UUID(a["id"]), UUID(b["id"])
    tokens = {name: credentials.create_credential(db, tenant, role, name, "test", 1)
              for name, tenant, role in (("ada", left, "admin"), ("omar", left, "operator"), ("rita", left, "reviewer"),
                                         ("ray", left, "reader"), ("bea", right, "admin"))}
    limiter = FailureLimiter(limit=10_000)
    app = create_app(db, registry, tmp / "artifacts", {}, limiter=limiter)
    world = SimpleNamespace(db=db, left=left, right=right, tokens=tokens, registry=registry, spec=spec, app=app,
                            queue=Queue(db), tmp=tmp, client=TestClient(app, base_url="https://testserver"))
    world.auth = lambda name, **extra: {"Authorization": "Bearer " + tokens[name]["token"], **extra}
    world.browser = lambda: TestClient(app, base_url="https://testserver")
    for who in ("ada", "bea"):
        assert world.client.post("/v1/projects/stock-lab", headers=world.auth(who)).status_code == 200
    yield world
    db.close()


def send(w, content, who="omar", filename="fix.diff", sha=None, project="stock-lab"):
    return w.client.post("/v1/patches", headers=w.auth(who), json={
        "project": project, "filename": filename, "content": content,
        "sha256": sha or hashlib.sha256(content.encode()).hexdigest()})


def validated(w, value, gates=GATES):
    sha = send(w, diff(value)).json()["sha256"]
    job = w.client.post("/v1/jobs", headers=w.auth("omar", **{"Idempotency-Key": f"v{uuid4()}"}),
                        json={"project": "stock-lab", "patch_sha256": sha}).json()["id"]
    report = {"revision": w.spec.revision, "adapter": "java-maven", "gates": gates, "deployed": False}

    def handler(payload):
        for name in gates:
            report_progress(name, gates[name]["status"])
        return report
    while w.client.get(f"/v1/jobs/{job}", headers=w.auth("ray")).json()["state"] == "queued":
        assert work_once(w.queue, w.left, {"target.validate": handler})
    return job


# --------------------------------------------------------------------------- sessions and credentials

def test_a_browser_session_uses_a_strict_http_only_cookie_and_a_csrf_token(w):
    browser = w.browser()
    signed_in = browser.post("/v1/session", json={"token": w.tokens["omar"]["token"]})
    cookie = signed_in.headers["set-cookie"]
    assert signed_in.status_code == 200 and signed_in.json()["role"] == "operator"
    assert all(part in cookie for part in ("HttpOnly", "Secure", "SameSite=strict", "Path=/v1"))
    assert w.tokens["omar"]["token"] not in cookie and w.tokens["omar"]["token"] not in signed_in.text
    assert browser.get("/v1/session").json()["csrf_token"] == signed_in.json()["csrf_token"]

    attempt = {"attempt_id": str(uuid4())}
    path = "/v1/projects/stock-lab/incidents"
    assert browser.post(path, json=attempt).status_code == 403                              # cross-site form post
    assert browser.post(path, json=attempt, headers={"X-CSRF-Token": "0" * 64}).status_code == 403
    csrf = {"X-CSRF-Token": signed_in.json()["csrf_token"]}
    assert browser.post(path, json=attempt, headers=csrf).status_code == 200

    secret = browser.cookies[COOKIE]
    assert browser.delete("/v1/session", headers=csrf).status_code == 204
    replay = w.browser()
    replay.cookies.set(COOKIE, secret)
    assert replay.get("/v1/session").status_code == 401                                     # a copied cookie is dead too


def test_revoking_a_credential_ends_it_and_its_sessions_at_once(w):
    issued = credentials.create_credential(w.db, w.left, "reader", "temp", "short lived", 1)
    header = {"Authorization": "Bearer " + issued["token"]}
    browser = w.browser()
    assert browser.post("/v1/session", json={"token": issued["token"]}).status_code == 200
    assert w.client.get("/v1/session", headers=header).status_code == 200
    from uuid import UUID
    assert credentials.revoke_credential(w.db, w.right, UUID(issued["id"])) is False        # not another tenant's
    assert credentials.revoke_credential(w.db, w.left, UUID(issued["id"])) is True
    assert w.client.get("/v1/session", headers=header).status_code == 401
    assert browser.get("/v1/session").status_code == 401


@pytest.mark.parametrize("column, table", [("expires_at", "credential"), ("expires_at", "api_session"),
                                           ("last_seen_at", "api_session")])
def test_expired_credentials_and_idle_sessions_are_refused(w, column, table):
    issued = credentials.create_credential(w.db, w.left, "reader", "old", "expiring", 1)
    browser = w.browser()
    browser.post("/v1/session", json={"token": issued["token"]})
    assert browser.get("/v1/session").status_code == 200
    key = "token_sha256" if table == "credential" else "credential_sha256"
    with w.db.transaction(w.left) as conn:
        conn.execute(f"UPDATE {table} SET {column}=now() - interval '2 hours' WHERE tenant_id=%s AND {key}=%s",
                     (w.left, credentials.digest(issued["token"])))
    assert browser.get("/v1/session").status_code == 401


def test_only_requests_of_a_person_keep_a_session_awake(w):
    """The event stream reconnects for ever and pages reload by themselves: a forgotten tab must still sign out."""
    issued = credentials.create_credential(w.db, w.left, "reader", "away", "left the desk", 1)
    browser = w.browser()
    browser.post("/v1/session", json={"token": issued["token"]})
    mine = (w.left, credentials.digest(issued["token"]))

    def idle_minutes() -> float:
        with w.db.transaction(w.left) as conn:
            return conn.execute("""SELECT EXTRACT(EPOCH FROM now()-last_seen_at)/60 AS m FROM api_session
                                   WHERE tenant_id=%s AND credential_sha256=%s""", mine).fetchone()["m"]
    with w.db.transaction(w.left) as conn:
        conn.execute("UPDATE api_session SET last_seen_at=now() - interval '30 minutes' WHERE tenant_id=%s AND credential_sha256=%s", mine)
    assert browser.get("/v1/status", headers={"X-AutoImmune-Background": "1"}).status_code == 200
    sessions = credentials.Credentials(w.db)
    assert sessions.session(browser.cookies[COOKIE], background=True) is not None and idle_minutes() > 29
    assert browser.get("/v1/status").status_code == 200 and idle_minutes() < 1


def test_secrets_are_stored_only_as_digests(w):
    browser = w.browser()
    browser.post("/v1/session", json={"token": w.tokens["ray"]["token"]})
    with w.db.transaction(w.left) as conn:
        stored = json.dumps([conn.execute(f"SELECT * FROM {t} WHERE tenant_id=%s", (w.left,)).fetchall()
                             for t in ("credential", "api_session", "event")], default=str)
    assert w.tokens["ray"]["token"] not in stored and browser.cookies[COOKIE] not in stored


def test_a_digest_lookup_never_reveals_other_credentials(w):
    with w.db.transaction(w.right) as conn:                 # row-level security, without any WHERE clause
        assert {r["tenant_id"] for r in conn.execute("SELECT tenant_id FROM credential").fetchall()} == {w.right}
        conn.execute("SELECT set_config('autoimmune.token_sha256', %s, true)",
                     (credentials.digest(w.tokens["ray"]["token"]),))
        changed = conn.execute("UPDATE credential SET role='admin' WHERE subject='ray'").rowcount
    assert changed == 0


def test_failed_sign_ins_are_limited_per_client_and_do_not_lock_out_others(w):
    app = create_app(w.db, w.registry, w.tmp, {}, limiter=FailureLimiter(limit=3), trust_proxy=True)
    client = TestClient(app, base_url="https://testserver")
    guess = [client.post("/v1/session", json={"token": "x" * 40}, headers={"X-Real-IP": "10.0.0.1"}).status_code
             for _ in range(5)]
    assert guess == [401, 401, 429, 429, 429]
    refused = client.get("/v1/session", headers={"Authorization": "Bearer " + "y" * 40, "X-Real-IP": "10.0.0.1"})
    assert refused.status_code == 429 and int(refused.headers["retry-after"]) >= 1
    assert client.get("/v1/session", headers=w.auth("ray", **{"X-Real-IP": "10.0.0.1"})).status_code == 200
    assert client.post("/v1/session", json={"token": w.tokens["ray"]["token"]},
                       headers={"X-Real-IP": "10.0.0.2"}).status_code == 200


def test_one_client_cannot_lock_out_the_others_behind_the_same_gateway(w):
    app = create_app(w.db, w.registry, w.tmp, {}, limiter=FailureLimiter(limit=3), trust_proxy=True)
    client, gateway = TestClient(app, base_url="https://testserver"), {"X-Real-IP": "10.0.0.9"}

    def sign_in(token):
        return client.post("/v1/session", json={"token": token}, headers=gateway).status_code
    assert [sign_in(f"guess-{n}".ljust(40, "x")) for n in range(6)] == [401, 401, 429, 429, 429, 429]
    assert sign_in(w.tokens["ray"]["token"]) == 200                 # another person, the same address
    assert sign_in("guess-9".ljust(40, "x")) == 429                 # and a success frees nobody who guesses


def test_the_token_file_is_reread_so_removal_and_expiry_need_no_restart(tmp_path):
    entry = {"tenant_id": str(uuid4()), "role": "reader", "token_sha256": "a" * 64}
    path = tmp_path / "tokens.json"
    path.write_text(json.dumps([entry]))
    tokens = TokenFile(path)
    assert isinstance(tokens.get("a" * 64), Principal)
    path.write_text(json.dumps([{**entry, "expires_at": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()}]))
    assert tokens.get("a" * 64) is None
    path.write_text(json.dumps([entry]))
    assert tokens.get("a" * 64) is not None
    path.write_text("[")                                                                    # damaged: refuse, not crash
    assert tokens.get("a" * 64) is None


# --------------------------------------------------------------------------- which tenant may use a target

def app_with(w, **changes):
    registry = {"stock-lab": replace(w.registry["stock-lab"], **changes)}
    return registry, TestClient(create_app(w.db, registry, w.tmp / "artifacts", {}), base_url="https://testserver")


def test_a_target_of_one_tenant_does_not_exist_for_the_others(w):
    left_only = [t["slug"] for t in admin.list_tenants(w.db) if t["id"] == w.left]
    registry, client = app_with(w, tenants=tuple(left_only))
    patch = {"project": "stock-lab", "filename": "f.diff", "content": diff(77), "sha256": "0" * 64}
    for path, body in (("/v1/projects/stock-lab", None), ("/v1/projects/stock-lab/incidents", {"attempt_id": str(uuid4())}),
                       ("/v1/patches", patch)):                     # its admin registered the project before the list
        answer = client.post(path, headers=w.auth("bea"), json=body)
        assert answer.status_code == 404, (path, answer.text)
    [theirs] = client.get("/v1/projects", headers=w.auth("bea")).json()
    [ours] = client.get("/v1/projects", headers=w.auth("ada")).json()
    assert theirs["configured"] is False and "revision" not in theirs and ours["configured"] is True
    assert client.post("/v1/projects/stock-lab", headers=w.auth("ada")).status_code == 200


def test_a_target_without_tenants_is_only_for_an_installation_with_one_tenant(w):
    registry, client = app_with(w, tenants=None)
    answer = client.post("/v1/projects/stock-lab", headers=w.auth("ada"))
    assert answer.status_code == 409 and '"tenants"' in answer.json()["detail"]
    with pytest.raises(NotOffered, match="several tenants"):
        register_project(w.db, w.left, registry["stock-lab"])       # the admin command takes this way

    class OneTenant:                                                # a database with a single tenant
        def execute(self, *_):
            return SimpleNamespace(fetchone=lambda: {"slug": "only", "tenants": 1})
    check_offered(OneTenant(), w.left, registry["stock-lab"])


def test_the_worker_asks_for_every_job_whether_its_tenant_may_use_the_target(w):
    registry = {"stock-lab": replace(w.registry["stock-lab"], tenants=("somebody-else",))}
    offered = TenantRegistry(w.db, w.left, registry)
    assert offered.get("stock-lab") is None and offered.get("unknown") is None
    payload = {"project": "stock-lab", "revision": w.spec.revision, "manifest_sha256": manifest_digest(w.spec),
               "patch_sha256": "0" * 64}
    with pytest.raises(NotOffered):
        validation_handler(offered, None)(payload)


@pytest.mark.parametrize("tenants, ok", [(["local"], True), (["local", "acme"], True), ([], False), ("local", False),
                                         (["Not A Slug"], False), ([1], False), (None, False)])
def test_registry_tenants_are_a_list_of_slugs(w, tmp_path, tenants, ok):
    manifest = {**asdict(w.spec), "schema_version": 1, "production_roots": list(w.spec.production_roots)}
    (tmp_path / "m.json").write_text(json.dumps(manifest))
    entry = {"manifest": "m.json", "approved_root": str(w.registry["stock-lab"].root), "tenants": tenants}
    (tmp_path / "targets.json").write_text(json.dumps([entry]))
    if ok:
        assert read_registry(tmp_path / "targets.json")["stock-lab"].tenants == tuple(tenants)
    else:
        with pytest.raises(ValueError, match="tenant slugs"):
            read_registry(tmp_path / "targets.json")


# --------------------------------------------------------------------------- errors

@pytest.mark.parametrize("path, who, body", [
    ("/v1/session", None, r'{"token": "%s\ud800"}' % ("x" * 40)),
    ("/v1/releases/%s/approve" % uuid4(), "rita", r'{"binding_sha256_seen": "%s", "comment": "\udfff"}' % ("0" * 64)),
    ("/v1/patches", "omar", r'{"project": "stock-lab", "filename": "a.diff", "sha256": "%s", "content": "\ud83d"}' % ("0" * 64)),
])
def test_half_a_character_is_refused_not_an_internal_error(w, path, who, body):
    client = TestClient(w.app, base_url="https://testserver", raise_server_exceptions=False)
    headers = {"Content-Type": "application/json", **(w.auth(who) if who else {})}
    answer = client.post(path, content=body, headers=headers)
    assert answer.status_code == 422 and answer.json()["code"] == "invalid_request", answer.text

def test_every_error_has_the_same_shape_and_never_echoes_input(w):
    marker = "secret-value-that-must-not-come-back"
    responses = [w.client.get("/v1/session"), w.client.get("/v1/nothing"), w.client.get("/v1/jobs/1", headers=w.auth("ray")),
                 w.client.post("/v1/session", json={"token": marker, "extra": marker}),
                 w.client.post("/v1/jobs", headers=w.auth("ray"), content="{"),
                 w.client.post("/v1/projects/stock-lab", headers=w.auth("ray")),
                 w.client.put("/v1/session", headers=w.auth("ray"))]
    assert [r.status_code for r in responses] == [401, 404, 422, 422, 422, 403, 405]
    for response in responses:
        body = response.json()
        assert isinstance(body["detail"], str) and body["code"] and body["request_id"] == response.headers["x-request-id"]
        assert marker not in response.text


def test_nul_characters_are_a_client_error(w):
    assert w.client.get("/v1/projects", params={"after": "a\0"}, headers=w.auth("ray")).status_code == 422
    assert w.client.post(f"/v1/releases/{uuid4()}/reject", headers=w.auth("rita"),
                         json={"binding_sha256_seen": "0" * 64, "comment": "a\0b"}).status_code == 422
    assert send(w, diff() + "\0").status_code == 422


def test_oversized_and_unsized_bodies_are_refused_before_they_are_read(w):
    assert w.client.post("/v1/session", content=b"x" * 700_000).status_code == 413
    assert w.client.post("/v1/session", content=(b"x" for _ in range(3))).status_code == 413


def test_api_documentation_is_off_unless_enabled(w):
    assert [w.client.get(p).status_code for p in ("/docs", "/redoc", "/openapi.json")] == [404] * 3
    enabled = TestClient(create_app(w.db, {}, w.tmp, {}, docs=True))
    assert enabled.get("/openapi.json").status_code == 200


# --------------------------------------------------------------------------- uploads

def test_an_upload_is_stored_once_and_can_be_validated_and_read_back(w):
    first, again = send(w, diff(70)), send(w, diff(70), filename="same-bytes.patch")
    assert (first.status_code, again.status_code) == (201, 200) and first.json()["sha256"] == again.json()["sha256"]
    assert first.json()["files"] == [{"path": "src/main/java/demo/Stock.java", "op": "modify", "added": 1, "removed": 1}]
    sha = first.json()["sha256"]
    assert w.client.get(f"/v1/patches/{sha}", headers=w.auth("ray")).json()["diff"] == diff(70)
    assert w.client.get(f"/v1/patches/{sha}", headers=w.auth("bea")).status_code == 404      # another tenant
    assert w.client.post("/v1/jobs", headers=w.auth("bea", **{"Idempotency-Key": "x"}),
                         json={"project": "stock-lab", "patch_sha256": sha}).status_code == 422
    listed = w.client.get("/v1/patches", headers=w.auth("ray")).json()
    assert [p["filename"] for p in listed if p["sha256"] == sha] == ["fix.diff"]


@pytest.mark.parametrize("content, reason", [
    (diff(path="src/test/java/demo/StockTest.java"), "src/test"),
    (diff(path="../../etc/passwd"), ""),
    (diff(path="src/main/java/demo/../../../../pom.xml"), ""),
    (diff(path="src/main/java/demo/run.sh"), "only .java"),
    (diff(old="return 7;"), "does not apply"),
    (diff().replace("\n", "\r\n"), "line endings"),
    (diff().replace("@@ -1,4 +1,4 @@", "@@ -1,9 +1,9 @@"), "does not apply"),
    ("just some text\n", "names no file"),
    ("diff --git a/src/main/java/demo/A.java b/src/main/java/demo/B.java\nrename from src/main/java/demo/A.java\n"
     "rename to src/main/java/demo/B.java\n", "rename"),
])
def test_unsafe_or_malformed_patches_are_refused_with_a_reason(w, content, reason):
    refused = send(w, content)
    assert refused.status_code == 422 and refused.json()["code"] == "patch_refused"
    assert reason in " ".join(refused.json()["problems"])


def test_upload_limits_roles_names_and_integrity(w):
    assert send(w, diff(), who="ray").status_code == 403 and send(w, diff(), who="rita").status_code == 403
    assert send(w, diff(), project="unknown-lab").status_code == 404
    assert send(w, diff(), filename="../x.diff").status_code == 422
    assert send(w, diff(), filename="x.exe").status_code == 422
    assert send(w, "x" * (256 * 1024 + 1)).status_code == 422
    assert "do not match" in send(w, diff(), sha="0" * 64).json()["detail"]


# --------------------------------------------------------------------------- jobs

def test_job_history_pages_without_gaps_filters_and_stays_in_the_tenant(w):
    made = [validated(w, 100 + n) for n in range(5)]
    seen, cursor = [], None
    while True:
        page = w.client.get("/v1/jobs", headers=w.auth("ray"),
                            params={"limit": 2, **({"cursor": cursor} if cursor else {})}).json()
        seen += [job["id"] for job in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert len(seen) == len(set(seen)) and [j for j in seen if j in made] == made[::-1]
    newest = w.client.get("/v1/jobs", headers=w.auth("ray"), params={"limit": 1}).json()["items"][0]
    assert newest["result"] == "passed" and newest["requested_by"] == "omar" and newest["project"] == "stock-lab"
    assert newest["created_at"] <= newest["started_at"] <= newest["finished_at"]
    assert not set(made) & {j["id"] for j in w.client.get("/v1/jobs", headers=w.auth("bea")).json()["items"]}
    assert w.client.get("/v1/jobs", headers=w.auth("ray"), params={"state": "dead"}).json()["items"] == []
    assert w.client.get("/v1/jobs", headers=w.auth("ray"), params={"cursor": "nonsense"}).status_code == 422
    assert w.client.get("/v1/jobs", headers=w.auth("ray"), params={"state": "' OR 1=1"}).status_code == 422


def test_job_detail_explains_progress_and_offers_only_allowed_actions(w):
    job = validated(w, 201)
    detail = w.client.get(f"/v1/jobs/{job}", headers=w.auth("omar")).json()
    assert detail["actions"] == ["request_release"]
    assert [(e["body"]["step"], e["body"]["status"]) for e in detail["timeline"] if e["kind"] == "job.progress"] == [
        (gate, "pass") for gate in GATES]
    assert w.client.get(f"/v1/jobs/{job}", headers=w.auth("ray")).json()["actions"] == []
    assert w.client.get(f"/v1/jobs/{job}", headers=w.auth("bea")).status_code == 404
    failed = validated(w, 202, {**GATES, "V1": {"status": "fail"}, "V2": {"status": "not_run"}, "V3": {"status": "not_run"}})
    detail = w.client.get(f"/v1/jobs/{failed}", headers=w.auth("omar")).json()
    assert (detail["state"], detail["result"], detail["actions"]) == ("succeeded", "failed", [])


# --------------------------------------------------------------------------- releases

def test_a_release_request_needs_one_database_connection_and_reports_a_database_error_as_one(w, monkeypatch):
    # With a second connection inside the transaction, as many requests as the pool has connections block each other.
    one = Persistence(os.environ["AUTOIMMUNE_TEST_DATABASE_URL"], pool_size=1)
    try:
        client = TestClient(create_app(one, w.registry, w.tmp / "artifacts", {}), base_url="https://testserver")
        body = {"project": "stock-lab", "validation_job_id": validated(w, 300)}

        def down(self, sha256):
            raise psycopg.OperationalError("the connection was closed")
        with monkeypatch.context() as broken:
            broken.setattr("pipeline.patches.PatchSource.read", down)
            failed = client.post("/v1/releases", headers=w.auth("omar", **{"Idempotency-Key": f"r{uuid4()}"}), json=body)
        assert failed.status_code == 503, failed.text
        made = client.post("/v1/releases", headers=w.auth("omar", **{"Idempotency-Key": f"r{uuid4()}"}), json=body)
        assert made.status_code == 202, made.text
    finally:
        one.close()


def test_concurrent_identical_release_requests_all_get_the_same_release(w):
    job, header = validated(w, 301), w.auth("omar", **{"Idempotency-Key": f"r{uuid4()}"})
    body = {"project": "stock-lab", "validation_job_id": job}
    with ThreadPoolExecutor(8) as pool:
        answers = list(pool.map(lambda _: w.client.post("/v1/releases", headers=header, json=body), range(8)))
    assert {a.status_code for a in answers} == {202} and len({a.json()["id"] for a in answers}) == 1
    assert sum(a.json()["created"] for a in answers) == 1
    other = w.client.post("/v1/releases", headers=header, json={**body, "validation_job_id": validated(w, 302)})
    assert other.status_code == 409 and other.json()["code"] == "idempotency_key_reused"


def test_approval_covers_exactly_the_reviewed_evidence(w):
    job = validated(w, 303)
    release = w.client.post("/v1/releases", headers=w.auth("omar", **{"Idempotency-Key": f"r{uuid4()}"}),
                            json={"project": "stock-lab", "validation_job_id": job}).json()["id"]
    evidence = w.client.get(f"/v1/releases/{release}/evidence", headers=w.auth("rita")).json()
    assert evidence["diff"] == diff(303) and evidence["changes"]["added"] == 1 and not evidence["integrity_problems"]
    assert evidence["validation"]["report"]["gates"]["V3"]["status"] == "pass" and evidence["implications"]
    assert w.client.get(f"/v1/releases/{release}/evidence", headers=w.auth("bea")).status_code == 404
    from psycopg.types.json import Jsonb
    with w.db.transaction(w.left) as conn:
        conn.execute("UPDATE job SET report=%s WHERE tenant_id=%s AND id=%s",
                     (Jsonb({**evidence["validation"]["report"], "note": "edited later"}), w.left, job))
    seen = {"binding_sha256_seen": evidence["release"]["binding_sha256"]}
    refused = w.client.post(f"/v1/releases/{release}/approve", headers=w.auth("rita"), json=seen)
    assert refused.status_code == 409 and refused.json()["code"] == "evidence_changed"
    assert w.client.get(f"/v1/releases/{release}/evidence", headers=w.auth("rita")).json()["integrity_problems"]
    assert w.client.post(f"/v1/releases/{release}/reject", headers=w.auth("rita"), json=seen).json()["state"] == "rejected"


# --------------------------------------------------------------------------- events and status

def test_history_is_newest_first_and_the_stream_continues_without_gap_or_repeat(w):
    page = w.client.get("/v1/events/history", headers=w.auth("ray"), params={"limit": 5}).json()
    numbers = [e["sequence"] for e in page["items"]]
    assert numbers == sorted(numbers, reverse=True) and page["head"] == numbers[0]
    older = w.client.get("/v1/events/history", headers=w.auth("ray"),
                         params={"limit": 5, "before": page["next_before"]}).json()["items"]
    assert older[0]["sequence"] < numbers[-1] and all(e["severity"] for e in older)
    with w.db.transaction(w.left) as conn:
        append_event(conn, w.left, "job.dead", uuid4(), {})
    stream = w.client.get("/v1/events", headers=w.auth("ray", **{"Last-Event-ID": str(page["head"])}),
                          params={"once": True}).text
    sent = [json.loads(line[6:]) for line in stream.splitlines() if line.startswith("data: ")]
    assert [(e["kind"], e["severity"]) for e in sent] == [("job.dead", "error")] and sent[0]["sequence"] > page["head"]
    mine = w.client.get("/v1/events/history", headers=w.auth("bea")).json()["items"]
    assert not {e["sequence"] for e in mine} & set(numbers)


def test_many_live_streams_share_one_poller_and_each_event_arrives_once(w):
    polls = []
    head = w.db.last_event(w.left)
    counting = SimpleNamespace(events=w.db.events, last_event=lambda t: polls.append(1) or w.db.last_event(t))
    feed = EventFeed(counting)

    async def listen():
        """Read until the third event and a little longer, so that a repeated one would be seen."""
        parts, stream = [], feed.stream(w.left, head, [], None, 60)
        async for part in stream:
            parts.append(part)
            if sum(p.startswith("id: ") for p in parts) == 3:
                break
        try:
            parts.append(await asyncio.wait_for(anext(stream), 1))
        except TimeoutError:
            pass
        await stream.aclose()
        return parts

    def write():
        with w.db.transaction(w.left) as conn:
            append_event(conn, w.left, "job.queued", None, {})

    async def scenario():
        listeners = [asyncio.create_task(listen()) for _ in range(30)]
        await asyncio.sleep(0.7)
        for _ in range(3):
            await asyncio.to_thread(write)                     # a slow database must not stop the streams
            await asyncio.sleep(0.2)
        return await asyncio.gather(*listeners)

    began = time.monotonic()
    received = asyncio.run(scenario())
    assert {sum(part.startswith("id: ") for part in parts) for parts in received} == {3}
    # One poller for all: 30 streams with one each would ask 30 times as often.
    assert len(polls) <= (time.monotonic() - began) / POLL_S + 3 and feed.open_streams == 0


def test_status_reports_a_missing_and_a_live_worker(w):
    assert any("no worker" in p for p in w.client.get("/v1/status", headers=w.auth("bea")).json()["problems"])
    with Presence(w.db, w.right, ["target.validate"]) as presence:
        presence.report()
        status = w.client.get("/v1/status", headers=w.auth("bea")).json()
        assert status["worker_alive"] and status["problems"] == []
    assert not w.client.get("/v1/status", headers=w.auth("bea")).json()["worker_alive"]


def test_access_log_has_no_secrets_query_or_body(w, caplog):
    with caplog.at_level("INFO", logger="autoimmune.access"):
        w.client.get("/v1/projects", params={"after": "private-text"}, headers=w.auth("ray"))
    entry = json.loads(caplog.records[-1].getMessage())
    assert (entry["route"], entry["status"], entry["role"]) == ("/v1/projects", 200, "reader")
    assert "private-text" not in caplog.text and w.tokens["ray"]["token"] not in caplog.text


# --------------------------------------------------------------------------- operator commands

def test_admin_commands_issue_list_and_revoke_without_showing_a_token_again(w, monkeypatch, capsys):
    monkeypatch.setenv("AUTOIMMUNE_DATABASE_URL", w.db.dsn)
    slug = f"cli-{uuid4().hex[:10]}"

    def run(*args):
        code = admin.main(list(args))
        return code, capsys.readouterr()
    assert run("tenant-create", "--slug", slug)[0] == 0
    code, twice = run("tenant-create", "--slug", slug)
    assert code == 2 and "already exists" in twice.err
    issued = json.loads(run("token-create", "--tenant", slug, "--role", "operator", "--subject", "olga")[1].out)
    header = {"Authorization": "Bearer " + issued["token"]}
    assert w.client.get("/v1/session", headers=header).json()["subject"] == "olga"
    listed = run("token-list", "--tenant", slug)[1].out
    assert issued["id"] in listed and issued["token"] not in listed and "sha256" not in listed
    assert run("token-revoke", "--tenant", slug, "--id", issued["id"])[0] == 0
    assert w.client.get("/v1/session", headers=header).status_code == 401
    assert run("token-revoke", "--tenant", slug, "--id", issued["id"])[0] == 2
    code, report = run("verify")
    assert code == 1 and [c["ok"] for c in json.loads(report.out)["checks"]][0] is True       # schema fine, no workers
