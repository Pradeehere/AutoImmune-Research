"""Authenticated release workflow: API -> PostgreSQL -> durable queue -> release worker handler.

These run against a real migrated PostgreSQL database (AUTOIMMUNE_TEST_DATABASE_URL, restricted login) and the real
API, queue, worker handler, Git source acquisition and patch application. Only the Docker lab is replaced: the
adapter entry points pipeline.deploy.release / rollback / image_id / running_image_id are faked, so these tests do NOT
show a real deployment. The real adapter is exercised end to end in tests/test_release_e2e.py (docker marker).
The validation report of the validation job is a synthetic fixture finished through the real queue.
"""

import hashlib
import json
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from pipeline import deploy, releases
from pipeline.artifacts import ArtifactStore
from pipeline.jobs import Queue, work_once
from pipeline.persistence import Persistence, append_event
from pipeline.releases import ReleaseConfig, release_handler
from pipeline.targets import Target
from pipeline.worker import RegisteredTarget, TenantRegistry, manifest_digest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

from pipeline.api import Principal, create_app  # noqa: E402

PATCH = """diff --git a/src/main/java/demo/Stock.java b/src/main/java/demo/Stock.java
--- a/src/main/java/demo/Stock.java
+++ b/src/main/java/demo/Stock.java
@@ -1,4 +1,4 @@
 package demo;
 public class Stock {
-    public static int remaining() { return 0; }
+    public static int remaining() { return 1; }
 }
"""
PASSING_GATES = {"V0": {"status": "pass"}, "V1": {"status": "pass"}, "V2": {"status": "pass"},
                 "V3": {"status": "pass", "new_findings": []}}
BASELINE = "sha256:" + "a" * 64
CANDIDATE = "sha256:" + "c" * 64


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


@pytest.fixture
def database():
    import os
    url = os.environ.get("AUTOIMMUNE_TEST_DATABASE_URL")
    if not url:
        pytest.skip("requires a migrated local PostgreSQL test database")
    db = Persistence(url)
    left, right = uuid4(), uuid4()
    for tenant in (left, right):
        with db.transaction(tenant) as conn:
            conn.execute("INSERT INTO tenant (id,slug) VALUES (%s,%s)", (tenant, str(tenant)))
    return db, left, right


@pytest.fixture
def java_checkout(tmp_path):
    root = tmp_path / "repository"
    root.mkdir()
    git(root, "init", "-q")
    for name, body in {
        "pom.xml": "<project/>\n",
        "Dockerfile": "FROM scratch\n",
        "src/main/java/demo/Stock.java": "package demo;\npublic class Stock {\n"
                                         "    public static int remaining() { return 0; }\n}\n",
        "src/test/java/demo/StockTest.java": "package demo;\nclass StockTest {}\n",
    }.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body.encode())
    git(root, "add", ".")
    git(root, "-c", "user.name=Tests", "-c", "user.email=tests@example.invalid", "commit", "-qm", "fixture")
    return root, git(root, "rev-parse", "HEAD")


class Lab:
    """A faked Docker lab: records adapter calls and plays one scripted adapter result."""

    def __init__(self, monkeypatch, tmp_path):
        self.calls, self.result, self.new_image_id, self.on_prepare = [], "promoted", CANDIDATE, None
        self.rollbacks, self.tag_now_points_to, self.on_window = [], None, None
        self.smoke, self.docker_calls = None, []                  # a leftover autoimmune-candidate, docker commands
        self.app = {"run": "lab-setup", "role": "baseline", "image_id": BASELINE}   # the running autoimmune-app
        monkeypatch.setattr(deploy, "LAB_LOCK_PATH", tmp_path / "lab.lock")
        monkeypatch.delenv("AUTOIMMUNE_RELEASE_PAUSE_FILE", raising=False)
        monkeypatch.setattr(deploy, "release", self.release)
        monkeypatch.setattr(deploy, "image_id", lambda ref: (self.tag_now_points_to or self.new_image_id)
                            if ref.startswith("order-service:") else None)
        monkeypatch.setattr(deploy, "running_image_id", lambda *a: self.running)
        monkeypatch.setattr(deploy, "container_info", self.container_info)
        monkeypatch.setattr(deploy, "rollback", self.rollback)
        monkeypatch.setattr(deploy, "_health", lambda cfg, **k: {"ok": True, "http": 200})
        monkeypatch.setattr(deploy, "_docker", self.docker)

    @property
    def running(self):
        return self.app["image_id"]

    def container_info(self, name=deploy.APP_CONTAINER):
        if name == deploy.CANDIDATE_CONTAINER:
            return None if self.smoke is None else {
                "labels": {deploy.LABEL_RUN: self.smoke["run"], deploy.LABEL_ROLE: self.smoke["role"]},
                "labels_known": True, "image": "order-service:candidate", "image_id": CANDIDATE, "running": True}
        assert name == deploy.APP_CONTAINER
        return {"labels": {deploy.LABEL_RUN: self.app["run"], deploy.LABEL_ROLE: self.app["role"]},
                "labels_known": True, "image": "order-service:x", "image_id": self.app["image_id"], "running": True}

    def release(self, decision, source, run_id, *, approval, run_dir, candidate_id, patch_sha256, before_cutover,
                stop_requested):
        allowed = deploy.may_deploy(decision, approval, candidate_id=candidate_id, patch_sha256=patch_sha256)
        self.calls.append({"source": (Path(source) / "src/main/java/demo/Stock.java").read_text(),
                           "allowed": allowed, "run_id": run_id})
        if not allowed[0]:
            return deploy._not_deployed(allowed[2], allowed[1], False)
        if self.result == "smoke_cleanup_timeout":                # prepare(): smoke_test's own rm -f timed out
            self.smoke = {"run": run_id, "role": "smoke"}
            raise subprocess.TimeoutExpired(["docker", "rm", "-f", deploy.CANDIDATE_CONTAINER], 120)
        prep = {"new_image": deploy.image_tag(run_id), "new_image_id": self.new_image_id,
                "previous_image": "order-service:baseline", "previous_image_id": BASELINE,
                "pre_cutover": {"health": {"ok": True, "http": 200}, "role": "baseline"}}
        if self.on_prepare:
            self.on_prepare()
        stop = before_cutover(prep)
        if stop is not None:
            return deploy._not_deployed("not_deployed", stop, False)
        previous = dict(self.app)
        self.app = {"run": run_id, "role": "candidate", "image_id": self.new_image_id}
        if self.on_window:                                         # the health window asks after every check
            before = stop_requested()
            self.on_window()
            if why := stop_requested():
                assert before is None
                self.app = {"run": run_id, "role": previous["role"], "image_id": previous["image_id"]}
                return {"deployed": True, "outcome": "rolled_back", "rolled_back": True, "rollback_verified": True,
                        "image_id": previous["image_id"], "recovery_s": 1.0, "reason": why}
        if self.result == "crash":
            raise KeyboardInterrupt("worker killed after the cutover")
        if self.result == "error_record_lost":                     # ... and deploy.release's own write failed too
            raise subprocess.TimeoutExpired(["docker", "rm", "-f", "autoimmune-app-previous"], 120)
        if self.result in ("error_rolled_back", "error_rollback_failed"):
            # deploy.release's except branch: cutover() raised after the swap; the adapter rolled back, wrote
            # deploy.json with an error_* outcome but no "cutover" key, and re-raised.
            restored = self.result == "error_rolled_back"
            if restored:
                self.app = {"run": run_id, "role": previous["role"], "image_id": previous["image_id"]}
            Path(run_dir).mkdir(parents=True, exist_ok=True)
            (Path(run_dir) / "deploy.json").write_text(json.dumps({
                "outcome": self.result, "previous_image_id": BASELINE, "rollback_verified": restored,
                "rollback": {"verified": restored, "seconds_breach_to_restored": 2.5 if restored else None}}))
            raise subprocess.TimeoutExpired(["docker", "rm", "-f", "autoimmune-app-previous"], 120)
        if self.result == "rolled_back":
            self.app = {"run": run_id, "role": previous["role"], "image_id": previous["image_id"]}
            return {"deployed": True, "outcome": "rolled_back", "rolled_back": True, "rollback_verified": True,
                    "image_id": previous["image_id"], "recovery_s": 4.2, "reason": "probe order1-total returned 500"}
        if self.result == "promotion_unverified":
            return {"deployed": True, "outcome": "promotion_unverified", "promotion_verified": False,
                    "image_id": self.new_image_id, "reason": "running image NOT verified"}
        return {"deployed": True, "outcome": "promoted", "promotion_verified": True, "image_id": self.new_image_id,
                "reason": "health window passed"}

    def docker(self, args, timeout=120):
        self.docker_calls.append(list(args))
        if list(args) == ["rm", "-f", deploy.CANDIDATE_CONTAINER]:
            self.smoke = None
        return subprocess.CompletedProcess(args, 0, "", "")

    def rollback(self, prep, breach, clock, cfg):
        self.rollbacks.append(prep)
        self.app = {**self.app, "image_id": prep["previous_image_id"]}
        return {"event": "rollback", "verified": True, "seconds_breach_to_restored": 1.0, "reason": "reconciled"}


@pytest.fixture
def world(database, java_checkout, tmp_path, monkeypatch):
    db, left, right = database
    root, revision = java_checkout
    spec = Target.from_json(json.dumps({
        "schema_version": 1, "slug": "stock-lab", "adapter": "java-maven", "revision": revision,
        "runner": "sha256:" + "b" * 64, "license": "MIT", "consent_ref": "synthetic-test", "source_dir": ".",
        "production_roots": ["src/main/java/demo/"], "test": "demo.StockTest"}).encode())
    registry = {spec.slug: RegisteredTarget(spec, root, ReleaseConfig(releases.ENVIRONMENT), (str(left), str(right)))}
    artifacts = tmp_path / "artifacts"
    tokens = {"admin": (left, "admin", "alice"), "operator": (left, "operator", "olivia"),
              "reviewer": (left, "reviewer", "rita"), "anonymous-reviewer": (left, "reviewer", None),
              "reader": (left, "reader", "rhea"), "other-admin": (right, "admin", "zed"),
              "other-reviewer": (right, "reviewer", "zoe"), "alice-reviewer": (left, "reviewer", "alice")}
    secrets = {name: name.ljust(40, "x") for name in tokens}
    credentials = {hashlib.sha256(secrets[name].encode()).hexdigest(): Principal(*value)
                   for name, value in tokens.items()}
    client = TestClient(create_app(db, registry, artifacts, credentials))
    lab = Lab(monkeypatch, tmp_path)

    def headers(name, key=None):
        h = {"Authorization": "Bearer " + secrets[name]}
        return {**h, "Idempotency-Key": key} if key else h

    assert client.post(f"/v1/projects/{spec.slug}", headers=headers("admin")).status_code == 200
    assert client.post(f"/v1/projects/{spec.slug}", headers=headers("other-admin")).status_code == 200
    store = ArtifactStore(artifacts / str(left) / "runtime")
    queue = Queue(db)

    def validated(gates=PASSING_GATES, patch=PATCH, finish=True):
        digest = store.put(patch.encode())
        response = client.post("/v1/jobs", headers=headers("operator", f"validate-{uuid4()}"),
                               json={"project": spec.slug, "patch_sha256": digest})
        assert response.status_code == 202, response.text
        if finish:
            claim = queue.claim(left)
            assert queue.finish(left, claim, {"revision": revision, "adapter": "java-maven",
                                              "gates": gates, "deployed": False})
        return response.json()["id"]

    def work():
        handler = release_handler(db, left, registry, store, artifacts, manifest_digest, lab_wait_s=0)
        return work_once(queue, left, {"target.release": handler})

    def status(release_id, who="reader"):
        return client.get(f"/v1/releases/{release_id}", headers=headers(who))

    class World:
        pass

    w = World()
    w.__dict__.update(db=db, left=left, right=right, client=client, headers=headers, lab=lab, spec=spec,
                      validated=validated, work=work, status=status, queue=queue, registry=registry)
    return w


def request(w, job, key=None, who="operator"):
    return w.client.post("/v1/releases", headers=w.headers(who, key or f"release-{uuid4()}"),
                         json={"project": w.spec.slug, "validation_job_id": str(job)})


def approve(w, release, who="reviewer", seen=None, verdict="approve"):
    seen = seen or w.status(release).json()["binding_sha256"]
    return w.client.post(f"/v1/releases/{release}/{verdict}", headers=w.headers(who),
                         json={"binding_sha256_seen": seen, "comment": "checked the diff"})


def events(w, tenant_name="admin"):
    text = w.client.get("/v1/events?once=true", headers=w.headers(tenant_name)).text
    return [json.loads(line[6:])["kind"] for line in text.splitlines() if line.startswith("data: ")]


def test_approved_release_reaches_the_worker_and_is_promoted(world):
    w = world
    job = w.validated()
    created = request(w, job, key="first")
    assert created.status_code == 202 and created.json()["state"] == "awaiting_approval"
    release = created.json()["id"]
    body = w.status(release).json()
    assert body["decision"]["decision"] == "ESCALATE"            # an operator-staged patch has no diagnosis
    assert body["binding"]["validation_job_id"] == job and body["binding"]["environment"] == "order-service-lab"
    assert approve(w, release).status_code == 200
    assert w.status(release).json()["state"] == "queued"
    assert w.work()
    final = w.status(release).json()
    assert final["state"] == "promoted" and final["outcome"]["promotion_verified"] is True
    assert final["cutover_intent"]["previous_image_id"] == BASELINE
    assert final["cutover_intent"]["new_image_id"] == CANDIDATE
    assert final["approval"]["reviewer"] == "rita" and final["approval"]["consumed_at"] is not None
    assert len(w.lab.calls) == 1 and w.lab.calls[0]["allowed"][0] is True
    assert "return 1;" in w.lab.calls[0]["source"]                  # the worker rebuilt the patched pinned source
    kinds = events(w)
    for kind in ("release.requested", "approval.requested", "approval.decided", "release.queued",
                 "release.cutover_intent", "release.promoted"):
        assert kind in kinds
    assert kinds.index("release.cutover_intent") < kinds.index("release.promoted")
    job_row = w.queue.get(w.left, final["release_job_id"])
    assert job_row["state"] == "succeeded" and job_row["report"]["state"] == "promoted"
    listed = w.client.get("/v1/releases", headers=w.headers("reader")).json()
    assert [item["id"] for item in listed] == [release]
    assert w.work() is False                                         # nothing left to run


def test_missing_authentication_is_refused(world):
    w = world
    release = uuid4()
    assert w.client.post("/v1/releases", json={}).status_code == 401
    assert w.client.get("/v1/releases").status_code == 401
    assert w.client.get(f"/v1/releases/{release}").status_code == 401
    for action in ("approve", "reject"):
        assert w.client.post(f"/v1/releases/{release}/{action}",
                             json={"binding_sha256_seen": "0" * 64}).status_code == 401
    assert w.client.post(f"/v1/releases/{release}/abort").status_code == 401
    bad = {"Authorization": "Bearer " + "y" * 40}
    assert w.client.get("/v1/releases", headers=bad).status_code == 401


def test_insufficient_privileges_are_refused(world):
    w = world
    job = w.validated()
    assert request(w, job, who="reader").status_code == 403
    assert request(w, job, who="reviewer").status_code == 403
    release = request(w, job).json()["id"]
    assert approve(w, release, who="operator").status_code == 403
    assert approve(w, release, who="admin").status_code == 403          # only reviewers decide (P02 approveCandidate)
    assert approve(w, release, who="admin", verdict="reject").status_code == 403
    assert approve(w, release, who="reader").status_code == 403
    assert approve(w, release, who="anonymous-reviewer").status_code == 403
    assert w.client.post(f"/v1/releases/{release}/abort", headers=w.headers("reader")).status_code == 403
    assert w.status(release).json()["state"] == "awaiting_approval"


def test_requester_cannot_approve_their_own_release(world):
    w = world
    release = request(w, w.validated(), who="admin").json()["id"]
    response = approve(w, release, who="alice-reviewer")                # alice's own reviewer credential
    assert response.status_code == 403 and response.json()["code"] == "separation_of_duties"
    assert approve(w, release, who="reviewer").status_code == 200


def test_cross_tenant_release_attempts_see_nothing(world):
    w = world
    job = w.validated()
    release = request(w, job).json()["id"]
    assert w.status(release, who="other-admin").status_code == 404
    assert w.client.get("/v1/releases", headers=w.headers("other-admin")).json() == []
    seen = w.status(release).json()["binding_sha256"]
    response = w.client.post(f"/v1/releases/{release}/approve", headers=w.headers("other-reviewer"),
                             json={"binding_sha256_seen": seen})
    assert response.status_code == 404
    assert w.client.post(f"/v1/releases/{release}/abort", headers=w.headers("other-admin")).status_code == 404
    foreign = request(w, job, who="other-admin")
    assert foreign.status_code == 404 and foreign.json()["code"] == "validation_not_found"
    assert w.status(release).json()["state"] == "awaiting_approval"


def test_missing_or_incomplete_validation_evidence_is_refused(world):
    w = world
    unknown = request(w, uuid4())
    assert unknown.status_code == 404 and unknown.json()["code"] == "validation_not_found"
    pending = request(w, w.validated(finish=False))
    assert pending.status_code == 409 and pending.json()["code"] == "validation_incomplete"


def test_reject_decision_never_creates_a_release(world):
    w = world
    failing = {**PASSING_GATES, "V2": {"status": "fail"}}
    response = request(w, w.validated(gates=failing))
    assert response.status_code == 422 and response.json()["code"] == "decision_reject"
    unscanned = {**PASSING_GATES, "V3": {"status": "timeout"}}
    assert request(w, w.validated(gates=unscanned)).status_code == 422
    # A baseline target test that did not fail by assertion leaves every gate not_run (with not_run_reason): no release.
    never_ran = {name: {"status": "not_run"} for name in PASSING_GATES}
    assert request(w, w.validated(gates=never_ran)).json()["code"] == "decision_reject"
    assert w.client.get("/v1/releases", headers=w.headers("reader")).json() == []


def test_unregistered_or_release_disabled_project_is_refused(world):
    w = world
    job = w.validated()
    w.registry[w.spec.slug] = replace(w.registry[w.spec.slug], release=None)
    assert request(w, job).status_code == 422
    missing = w.client.post("/v1/releases", headers=w.headers("operator", "k"),
                            json={"project": "not-registered", "validation_job_id": str(job)})
    assert missing.status_code == 404


def test_duplicate_requests_are_idempotent_and_cannot_double_release(world):
    w = world
    job, other = w.validated(), w.validated()
    first = request(w, job, key="same-key")
    again = request(w, job, key="same-key")
    assert again.status_code == 202 and again.json()["id"] == first.json()["id"] and again.json()["created"] is False
    duplicate = request(w, job, key="another-key")
    assert duplicate.status_code == 409 and duplicate.json()["code"] == "duplicate_release"
    rebound = request(w, other, key="same-key")
    assert rebound.status_code == 409 and rebound.json()["code"] == "idempotency_key_reused"


def test_concurrent_requests_for_one_candidate_create_one_release(world):
    w = world
    job = w.validated()
    results = []
    barrier = threading.Barrier(4)

    def attempt(i):
        barrier.wait()
        results.append(request(w, job, key=f"concurrent-{i}"))

    threads = [threading.Thread(target=attempt, args=(i,)) for i in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(r.status_code for r in results) == [202, 409, 409, 409]
    assert len(w.client.get("/v1/releases", headers=w.headers("reader")).json()) == 1


def test_only_one_release_may_be_queued_or_running_per_environment(world):
    w = world
    first = request(w, w.validated()).json()["id"]
    second = request(w, w.validated()).json()["id"]
    assert approve(w, first).status_code == 200
    blocked = approve(w, second)
    assert blocked.status_code == 409 and blocked.json()["code"] == "release_in_progress"
    assert w.status(second).json()["state"] == "awaiting_approval"      # the refused approval was not stored
    assert w.status(second).json()["approval"] is None
    assert w.work()
    assert w.status(first).json()["state"] == "promoted"
    assert approve(w, second).status_code == 200


def test_approval_bound_to_a_different_candidate_is_refused_and_audited(world):
    w = world
    release_a = request(w, w.validated()).json()["id"]
    release_b = request(w, w.validated()).json()["id"]
    seen_b = w.status(release_b).json()["binding_sha256"]
    response = approve(w, release_a, seen=seen_b)
    assert response.status_code == 409 and response.json()["code"] == "binding_mismatch"
    assert w.status(release_a).json()["state"] == "awaiting_approval"
    assert "approval.binding_mismatch" in events(w)


def test_worker_refuses_a_release_queued_without_approval(world):
    w = world
    release = request(w, w.validated()).json()["id"]
    with w.db.transaction(w.left) as conn:                 # bypass the API: the worker must still refuse
        job = w.queue.enqueue_in(conn, w.left, "target.release", "bypass",
                                 {"release_id": release, "binding_sha256": w.status(release).json()["binding_sha256"]})
        conn.execute("UPDATE release_request SET state='queued', release_job_id=%s WHERE tenant_id=%s AND id=%s",
                     (job, w.left, release))
    assert w.work()
    final = w.status(release).json()
    assert final["state"] == "aborted" and "required human approval is missing" in final["outcome"]["reason"]
    assert w.lab.calls == []


def test_worker_refuses_an_approval_whose_binding_was_tampered(world):
    w = world
    release = request(w, w.validated()).json()["id"]
    assert approve(w, release).status_code == 200
    with w.db.transaction(w.left) as conn:
        conn.execute("UPDATE release_approval SET binding_sha256_seen=%s WHERE tenant_id=%s AND release_id=%s",
                     ("f" * 64, w.left, release))
    assert w.work()
    final = w.status(release).json()
    assert final["state"] == "aborted" and "approval is bound to a different candidate" in final["outcome"]["reason"]
    assert w.lab.calls == []


def test_expired_approval_and_kill_switch_abort_before_any_deploy(world, tmp_path, monkeypatch):
    w = world
    expired = request(w, w.validated()).json()["id"]
    assert approve(w, expired).status_code == 200
    with w.db.transaction(w.left) as conn:
        conn.execute("UPDATE release_approval SET expires_at=now() - interval '1 second' WHERE tenant_id=%s",
                     (w.left,))
    assert w.work()
    assert "approval expired" in w.status(expired).json()["outcome"]["reason"]
    paused = request(w, w.validated()).json()["id"]
    assert approve(w, paused).status_code == 200
    marker = tmp_path / "pause"
    marker.write_text("paused")
    monkeypatch.setenv("AUTOIMMUNE_RELEASE_PAUSE_FILE", str(marker))
    assert w.work()
    final = w.status(paused).json()
    assert final["state"] == "aborted" and "kill switch" in final["outcome"]["reason"]
    assert w.lab.calls == []


def test_staged_patch_changed_after_validation_is_refused(world, tmp_path):
    w = world
    release = request(w, w.validated()).json()["id"]
    assert approve(w, release).status_code == 200
    digest = w.status(release).json()["binding"]["patch_sha256"]
    path = tmp_path / "artifacts" / str(w.left) / "runtime" / digest[:2] / digest
    path.write_bytes(b"tampered")
    assert w.work()
    final = w.status(release).json()
    assert final["state"] == "aborted" and "patch" in final["outcome"]["reason"]
    assert w.lab.calls == []


def test_candidate_image_digest_mismatch_aborts_before_cutover(world):
    w = world
    w.lab.tag_now_points_to = "sha256:" + "d" * 64         # the built tag no longer points at the recorded image ID
    release = request(w, w.validated()).json()["id"]
    assert approve(w, release).status_code == 200
    assert w.work()
    final = w.status(release).json()
    assert final["state"] == "aborted" and final["cutover_intent"] is None
    assert "image ID could not be verified" in final["outcome"]["reason"]


def test_abort_marker_is_rechecked_immediately_before_cutover(world):
    w = world
    release = request(w, w.validated()).json()["id"]
    assert approve(w, release).status_code == 200

    def abort_during_build():
        with w.db.transaction(w.left) as conn:
            conn.execute("UPDATE release_request SET abort_requested_at=now() WHERE tenant_id=%s AND id=%s",
                         (w.left, release))

    w.lab.on_prepare = abort_during_build
    assert w.work()
    final = w.status(release).json()
    assert final["state"] == "aborted" and final["cutover_intent"] is None
    assert w.lab.running == BASELINE


def test_an_abort_after_the_cutover_restores_the_previous_image(world):
    w = world
    release = request(w, w.validated()).json()["id"]
    assert approve(w, release).status_code == 200
    w.lab.on_window = lambda: w.client.post(f"/v1/releases/{release}/abort", headers=w.headers("operator")).raise_for_status()
    assert w.work()
    final = w.status(release).json()
    assert final["state"] == "rolled_back" and final["outcome"]["reason"] == "abort requested by an operator"
    assert w.lab.running == BASELINE


def test_a_database_that_is_away_during_the_health_window_does_not_stop_the_release(world, monkeypatch):
    w = world
    release = request(w, w.validated()).json()["id"]
    assert approve(w, release).status_code == 200
    load, away = releases._load, []

    def failing(*args, **kwargs):
        if away:
            away.pop()
            raise OSError("no connection")
        return load(*args, **kwargs)
    monkeypatch.setattr(releases, "_load", failing)
    w.lab.on_window = lambda: away.append(1)                               # the question after this one fails
    assert w.work() and w.status(release).json()["state"] == "promoted" and not away


def test_abort_and_reject_before_start(world):
    w = world
    queued = request(w, w.validated()).json()["id"]
    assert approve(w, queued).status_code == 200
    aborted = w.client.post(f"/v1/releases/{queued}/abort", headers=w.headers("operator"))
    assert aborted.status_code == 200 and aborted.json()["state"] == "aborted"
    assert w.queue.get(w.left, aborted.json()["release_job_id"])["state"] == "cancelled"
    assert w.work() is False
    assert w.client.post(f"/v1/releases/{queued}/abort", headers=w.headers("operator")).status_code == 409
    rejected = request(w, w.validated()).json()["id"]
    assert approve(w, rejected, verdict="reject").json()["state"] == "rejected"
    assert approve(w, rejected).status_code == 409
    assert w.lab.calls == []


def test_a_release_job_cannot_be_cancelled_behind_its_release(world):
    """That left the release queued for good, and with it the only environment blocked."""
    w = world
    release = request(w, w.validated()).json()["id"]
    assert approve(w, release).status_code == 200
    job = w.status(release).json()["release_job_id"]
    refused = w.client.post(f"/v1/jobs/{job}/cancel", headers=w.headers("operator"))
    assert refused.status_code == 409 and "validation" in refused.json()["detail"]
    assert w.work() and w.status(release).json()["state"] == "promoted"


def test_a_running_release_with_a_cancelled_job_is_swept(world, tmp_path):
    """Its worker died, the job was requeued and then cancelled by an installation from before the check above."""
    w = world
    release = request(w, w.validated()).json()["id"]
    assert approve(w, release).status_code == 200
    with w.db.transaction(w.left) as conn:
        conn.execute("UPDATE release_request SET state='running' WHERE tenant_id=%s AND id=%s", (w.left, release))
        conn.execute("UPDATE job SET state='cancelled', finished_at=now() WHERE tenant_id=%s AND id=%s",
                     (w.left, w.status(release).json()["release_job_id"]))
    swept = releases.sweep_orphaned(w.db, w.left, tmp_path / "artifacts")
    assert [r["state"] for r in swept] == ["aborted"] and w.status(release).json()["state"] == "aborted"


# --------------------------------------------------------------------------- locks

def while_another_transaction_holds(w, lock, action):
    """Run action in a thread while a transaction holds `lock`; that transaction then writes an event, as every
    transaction of the queue does. Lock orders that cross end here as a deadlock."""
    with ThreadPoolExecutor(1) as pool:
        with w.db.transaction(w.left) as conn:
            lock(conn)
            result = pool.submit(action)
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline:                # until the action waits for this transaction
                with w.db.transaction(w.left) as look:
                    if look.execute("SELECT count(*) AS n FROM pg_stat_activity WHERE wait_event_type='Lock' "
                                    "AND %s = ANY(pg_blocking_pids(pid))", (conn.info.backend_pid,)).fetchone()["n"]:
                        break
                time.sleep(0.05)
            else:
                pytest.fail("the action never waited for the lock")
            append_event(conn, w.left, "job.queued", uuid4(), {"kind": "example"})
        return result.result(timeout=15)


def test_an_approval_and_a_new_job_cannot_deadlock(world):
    w = world
    release = request(w, w.validated()).json()["id"]
    seen = w.status(release).json()["binding_sha256"]
    answer = while_another_transaction_holds(w, lambda conn: conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(%s, 1))", (str(w.left),)), lambda: approve(w, release, seen=seen))
    assert answer.status_code == 200 and answer.json()["state"] == "queued"


def test_an_abort_and_a_worker_that_claims_the_job_cannot_deadlock(world):
    w = world
    release = request(w, w.validated()).json()["id"]
    job = approve(w, release).json()["release_job_id"]
    answer = while_another_transaction_holds(
        w, lambda conn: conn.execute("SELECT id FROM job WHERE tenant_id=%s AND id=%s FOR UPDATE", (w.left, job)),
        lambda: w.client.post(f"/v1/releases/{release}/abort", headers=w.headers("operator")))
    assert answer.status_code == 200 and answer.json()["state"] == "aborted"


def test_a_deadlock_victim_is_run_once_more(world, monkeypatch):
    from psycopg.errors import DeadlockDetected

    w, load, failures = world, releases._load, [DeadlockDetected("deadlock detected")]
    release = request(w, w.validated()).json()["id"]
    monkeypatch.setattr(releases, "_load", lambda *a, **k: (_ for _ in ()).throw(failures.pop()) if failures
                        else load(*a, **k))
    aborted = w.client.post(f"/v1/releases/{release}/abort", headers=w.headers("operator"))
    assert aborted.status_code == 200 and aborted.json()["state"] == "aborted"


def test_a_job_cannot_take_the_key_of_a_release(world):
    w = world
    release = request(w, w.validated()).json()["id"]
    taken = w.client.post("/v1/jobs", headers=w.headers("operator", f"release:{release}"),
                          json={"project": w.spec.slug, "patch_sha256": "0" * 64})
    assert taken.status_code == 422 and "release:" in taken.json()["detail"]
    w.queue.enqueue(w.left, "target.validate", f"release:{release}", {"from": "before the check"})
    answer = approve(w, release)
    assert answer.status_code == 409 and answer.json()["code"] == "queue_conflict"
    assert w.status(release).json()["state"] == "awaiting_approval" and w.status(release).json()["approval"] is None


# --------------------------------------------------------------------------- registry and tenants

def test_the_worker_never_releases_a_target_that_is_not_offered_to_its_tenant(world, tmp_path):
    w = world
    release = request(w, w.validated()).json()["id"]
    assert approve(w, release).status_code == 200
    registry = {w.spec.slug: replace(w.registry[w.spec.slug], tenants=(str(w.right),))}
    handler = release_handler(w.db, w.left, TenantRegistry(w.db, w.left, registry), None, tmp_path / "artifacts",
                              manifest_digest, lab_wait_s=0)
    assert work_once(w.queue, w.left, {"target.release": handler})
    final = w.status(release).json()
    assert final["state"] == "aborted" and "not release-enabled for this tenant" in final["outcome"]["reason"]
    assert w.lab.calls == [] and w.lab.running == BASELINE


# --------------------------------------------------------------------------- cleanup

def test_cleanup_keeps_the_images_of_every_release_that_is_not_finished(world, monkeypatch):
    from psycopg.types.json import Jsonb

    from pipeline import cleanup

    w = world
    finished = request(w, w.validated()).json()["id"]
    assert approve(w, finished).status_code == 200 and w.work()
    waiting = request(w, w.validated()).json()["id"]
    running = request(w, w.validated()).json()["id"]
    intent = {"previous_image_id": f"sha256:{'1' * 64}", "new_image_id": f"sha256:{'2' * 64}"}
    with w.db.transaction(w.left) as conn:
        conn.execute("UPDATE release_request SET state='running', cutover_intent=%s WHERE tenant_id=%s AND id=%s",
                     (Jsonb(intent), w.left, running))
    monkeypatch.setenv("AUTOIMMUNE_DATABASE_URL", w.db.dsn)
    needed, source = cleanup.needed_images()
    assert {*intent.values(), deploy.image_tag(f"release-{waiting}"), deploy.image_tag(f"release-{running}")} <= set(needed)
    assert deploy.image_tag(f"release-{finished}") not in needed and "database" in source


def test_probe_failure_outcome_is_recorded_as_rollback_never_success(world):
    w = world
    w.lab.result = "rolled_back"
    release = request(w, w.validated()).json()["id"]
    assert approve(w, release).status_code == 200
    assert w.work()
    final = w.status(release).json()
    assert final["state"] == "rolled_back" and final["outcome"]["rollback_verified"] is True
    assert "release.rolled_back" in events(w)
    w.lab.result = "promotion_unverified"
    other = request(w, w.validated()).json()["id"]
    assert approve(w, other).status_code == 200
    assert w.work()
    assert w.status(other).json()["state"] == "unverified"


def test_worker_interrupted_after_cutover_is_reconciled_by_rollback(world):
    w = world
    w.lab.result = "crash"
    release = request(w, w.validated()).json()["id"]
    assert approve(w, release).status_code == 200
    with pytest.raises(KeyboardInterrupt):
        w.work()                                             # the worker process dies after the cutover
    assert w.status(release).json()["state"] == "running" and w.lab.running == CANDIDATE
    job = w.status(release).json()["release_job_id"]
    with w.db.transaction(w.left) as conn:                   # its job lease expires
        conn.execute("UPDATE job SET lease_until=now() - interval '1 second' WHERE tenant_id=%s AND id=%s",
                     (w.left, job))
    assert w.work()
    final = w.status(release).json()
    assert final["state"] == "rolled_back" and final["outcome"]["reconciled"] is True
    assert w.lab.running == BASELINE and w.lab.rollbacks[0]["previous_image_id"] == BASELINE
    assert len(w.lab.calls) == 1                             # reconciliation never re-runs the release blind
    assert events(w).count("release.rolled_back") == 1        # the same final event as an uninterrupted rollback


def test_worker_interrupted_before_cutover_is_aborted_not_rerun(world):
    w = world
    release = request(w, w.validated()).json()["id"]
    assert approve(w, release).status_code == 200
    job = w.status(release).json()["release_job_id"]
    with w.db.transaction(w.left) as conn:                   # claimed, marked running, then the worker died
        conn.execute("UPDATE release_request SET state='running' WHERE tenant_id=%s AND id=%s", (w.left, release))
    claim = w.queue.claim(w.left)
    assert str(claim.id) == job
    with w.db.transaction(w.left) as conn:
        conn.execute("UPDATE job SET lease_until=now() - interval '1 second' WHERE tenant_id=%s AND id=%s",
                     (w.left, job))
    assert w.work()
    final = w.status(release).json()
    assert final["state"] == "aborted" and final["outcome"]["reconciled"] is True
    assert final["outcome"]["deployed"] is False
    assert w.lab.calls == [] and w.lab.rollbacks == []


def test_busy_lab_leaves_the_release_queued_for_retry(world, tmp_path):
    w = world
    release = request(w, w.validated()).json()["id"]
    assert approve(w, release).status_code == 200
    holder = deploy.LabLock("someone-else").acquire()
    try:
        assert w.work()
    finally:
        holder.release()
    status = w.status(release).json()
    assert status["state"] == "queued"
    assert w.queue.get(w.left, status["release_job_id"])["failure"] == "LabBusy"


def test_an_exception_inside_the_cutover_is_a_rollback_never_not_deployed(world):
    w = world
    w.lab.result = "error_rolled_back"
    release = request(w, w.validated()).json()["id"]
    assert approve(w, release).status_code == 200
    assert w.work()
    final = w.status(release).json()
    assert final["state"] == "rolled_back" and final["outcome"]["deployed"] is True     # it did cut over
    assert final["outcome"]["rollback_verified"] is True and final["outcome"]["image_id"] == BASELINE
    assert final["outcome"]["recovery_s"] == 2.5 and "TimeoutExpired" in final["outcome"]["reason"]
    assert w.lab.running == BASELINE and w.lab.rollbacks == []     # the adapter's own rollback, no second one
    assert events(w).count("release.rolled_back") == 1
    w.lab.result = "error_rollback_failed"
    other = request(w, w.validated()).json()["id"]
    assert approve(w, other).status_code == 200
    assert w.work()
    failed = w.status(other).json()
    assert failed["state"] == "unverified" and failed["outcome"]["deployed"] is True
    assert failed["outcome"]["rollback_verified"] is False


def test_an_error_after_the_cutover_intent_with_no_deploy_record_is_unverified_never_aborted(world):
    w = world
    w.lab.result = "error_record_lost"
    release = request(w, w.validated()).json()["id"]
    assert approve(w, release).status_code == 200
    assert w.work()
    final = w.status(release).json()
    assert final["cutover_intent"] is not None
    assert final["state"] == "unverified" and final["outcome"]["deployed"] is True
    assert final["outcome"]["rollback_verified"] is False and final["outcome"]["image_id"] == BASELINE
    assert "release.rolled_back" not in events(w)


def test_the_worker_loop_sweeps_at_most_every_30_seconds(monkeypatch, tmp_path):
    from pipeline import worker
    clock, sweeps, loops = {"t": 1000.0}, [], []
    fake_time = SimpleNamespace(monotonic=lambda: clock["t"],
                                sleep=lambda seconds: clock.__setitem__("t", clock["t"] + seconds))
    monkeypatch.setattr(worker, "time", fake_time)            # the worker module's clock only
    monkeypatch.setattr(worker, "Persistence", SimpleNamespace(from_environment=lambda: object()))
    monkeypatch.setattr(worker, "Queue", lambda database: object())
    monkeypatch.setattr(worker, "ArtifactStore", lambda root: object())
    monkeypatch.setattr(worker, "read_registry",
                        lambda path: {"stock-lab": SimpleNamespace(release=ReleaseConfig(releases.ENVIRONMENT))})
    monkeypatch.setattr(worker, "validation_handler", lambda registry, store: (lambda payload: {}))
    monkeypatch.setattr(worker, "release_handler", lambda *args, **kwargs: (lambda payload: {}))
    monkeypatch.setattr(worker, "sweep_orphaned", lambda database, tenant, root: sweeps.append(clock["t"]) or [])

    def work_once(queue, tenant, handlers):
        loops.append(clock["t"])
        if len(loops) == 70:
            raise KeyboardInterrupt                          # stops the loop after 69 idle seconds
        return False                                         # idle: the loop sleeps 1 s

    monkeypatch.setattr(worker, "work_once", work_once)
    monkeypatch.setattr("sys.argv", ["worker", "--tenant", str(uuid4()), "--registry", str(tmp_path / "r.json"),
                                     "--artifact-root", str(tmp_path)])
    assert worker.main() == 130
    assert sweeps == [1000.0, 1030.0, 1060.0]


def test_a_running_release_whose_job_is_dead_is_swept_and_rolled_back(world, tmp_path):
    w = world
    artifacts = tmp_path / "artifacts"
    w.lab.result = "crash"
    release = request(w, w.validated()).json()["id"]
    assert approve(w, release).status_code == 200
    with pytest.raises(KeyboardInterrupt):
        w.work()                                             # killed after the cutover, on its last attempt
    job = w.status(release).json()["release_job_id"]
    with w.db.transaction(w.left) as conn:
        conn.execute("UPDATE job SET attempts=max_attempts, lease_until=now() - interval '1 second' "
                     "WHERE tenant_id=%s AND id=%s", (w.left, job))
    assert w.queue.claim(w.left) is None                     # the expired lease has no attempt left
    assert w.queue.get(w.left, job)["state"] == "dead"
    assert w.work() is False and w.status(release).json()["state"] == "running"     # no job will retry it
    blocked = request(w, w.validated()).json()["id"]
    assert approve(w, blocked).json()["code"] == "release_in_progress"             # the environment is held
    assert releases.sweep_orphaned(w.db, w.right, artifacts) == []                 # other tenants see nothing
    holder = deploy.LabLock("someone-else").acquire()
    try:
        assert releases.sweep_orphaned(w.db, w.left, artifacts) == []              # a live lab user: skipped
    finally:
        holder.release()
    assert w.status(release).json()["state"] == "running" and w.lab.running == CANDIDATE
    swept = releases.sweep_orphaned(w.db, w.left, artifacts)
    assert [item["release_id"] for item in swept] == [release]
    final = w.status(release).json()
    assert final["state"] == "rolled_back" and final["outcome"]["reconciled"] is True
    assert w.lab.running == BASELINE and len(w.lab.rollbacks) == 1 and len(w.lab.calls) == 1
    kinds = events(w)
    assert kinds.count("release.rolled_back") == 1 and "release.swept" in kinds
    assert releases.sweep_orphaned(w.db, w.left, artifacts) == []                  # nothing left to sweep
    assert approve(w, blocked).status_code == 200                                  # the environment is free


def test_a_running_release_whose_job_is_dead_without_cutover_intent_is_swept_as_aborted(world, tmp_path):
    w = world
    release = request(w, w.validated()).json()["id"]
    assert approve(w, release).status_code == 200
    job = w.status(release).json()["release_job_id"]
    assert w.queue.claim(w.left) is not None                 # claimed, marked running, then the worker died
    with w.db.transaction(w.left) as conn:
        conn.execute("UPDATE release_request SET state='running' WHERE tenant_id=%s AND id=%s", (w.left, release))
        conn.execute("UPDATE job SET state='dead', fence=NULL, lease_until=NULL WHERE tenant_id=%s AND id=%s",
                     (w.left, job))
    swept = releases.sweep_orphaned(w.db, w.left, tmp_path / "artifacts")
    final = w.status(release).json()
    assert [item["state"] for item in swept] == ["aborted"]
    assert final["state"] == "aborted" and final["outcome"]["deployed"] is False
    assert w.lab.calls == [] and w.lab.rollbacks == [] and w.lab.running == BASELINE
    assert "release.swept" in events(w)


def test_the_sweep_leaves_a_queued_release_with_a_dead_job_to_the_operator(world, tmp_path):
    w = world
    release = request(w, w.validated()).json()["id"]
    assert approve(w, release).status_code == 200
    job = w.status(release).json()["release_job_id"]
    with w.db.transaction(w.left) as conn:                   # the next attempt is its last
        conn.execute("UPDATE job SET max_attempts=1 WHERE tenant_id=%s AND id=%s", (w.left, job))
    holder = deploy.LabLock("someone-else").acquire()
    try:
        assert w.work()                                      # LabBusy on the last attempt: the job goes dead
    finally:
        holder.release()
    assert w.queue.get(w.left, job)["state"] == "dead"
    assert releases.sweep_orphaned(w.db, w.left, tmp_path / "artifacts") == []
    assert w.status(release).json()["state"] == "queued" and w.lab.calls == []
    aborted = w.client.post(f"/v1/releases/{release}/abort", headers=w.headers("operator"))
    assert aborted.status_code == 200 and aborted.json()["state"] == "aborted"    # the operator's way out


def test_approval_with_a_full_tenant_queue_is_429_and_not_stored(world):
    w = world
    release = request(w, w.validated()).json()["id"]
    for i in range(w.queue.pending_limit):                   # fill the tenant's pending-job limit
        w.queue.enqueue(w.left, "test.fill", f"fill-{i}", {})
    refused = approve(w, release)
    assert refused.status_code == 429 and refused.json()["code"] == "queue_full"
    body = w.status(release).json()
    assert body["state"] == "awaiting_approval" and body["approval"] is None
    assert "approval.decided" not in events(w)


def test_approval_expiring_during_the_build_aborts_at_the_cutover_check(world, monkeypatch):
    w = world
    release = request(w, w.validated()).json()["id"]
    assert approve(w, release).status_code == 200
    # before_cutover() checks the approval row read at preflight against the clock, so the build outlives it here
    later = releases._now() + timedelta(seconds=releases.APPROVAL_TTL_S + 60)
    w.lab.on_prepare = lambda: monkeypatch.setattr(releases, "_now", lambda: later)
    assert w.work()
    final = w.status(release).json()
    assert final["state"] == "aborted" and final["cutover_intent"] is None
    assert "approval expired before the cutover" in final["outcome"]["reason"]
    assert w.lab.running == BASELINE


def test_abort_of_a_running_release_through_the_api_stops_it_before_cutover(world):
    w = world
    release = request(w, w.validated()).json()["id"]
    assert approve(w, release).status_code == 200
    seen = {}

    def abort_through_the_api():                             # assertions here would be caught by the worker
        response = w.client.post(f"/v1/releases/{release}/abort", headers=w.headers("operator"))
        seen.update(status=response.status_code, body=response.json())

    w.lab.on_prepare = abort_through_the_api
    assert w.work()
    assert seen["status"] == 200 and seen["body"]["state"] == "running"
    assert seen["body"]["abort_requested_at"] is not None
    final = w.status(release).json()
    assert final["state"] == "aborted" and final["cutover_intent"] is None
    assert "abort requested before the cutover" in final["outcome"]["reason"]
    assert w.lab.running == BASELINE and "release.abort_requested" in events(w)


def test_preflight_aborts_when_the_recomputed_decision_differs_from_the_bound_one(world, monkeypatch):
    w = world
    release = request(w, w.validated()).json()["id"]
    assert approve(w, release).status_code == 200
    bound = releases.release_decision
    monkeypatch.setattr(releases, "release_decision",       # the policy changed after the request was bound
                        lambda report, diff, config: {**bound(report, diff, config),
                                                      "policy_version": "decide-v2+changed"})
    assert w.work()
    final = w.status(release).json()
    assert final["state"] == "aborted"
    assert "recomputed decision or policy version differs" in final["outcome"]["reason"]
    assert w.lab.calls == []


@pytest.mark.parametrize("ours", [True, False])
def test_reconcile_removes_a_leftover_smoke_container_only_if_it_is_this_releases(world, ours):
    w = world
    release = request(w, w.validated()).json()["id"]
    assert approve(w, release).status_code == 200
    job = w.status(release).json()["release_job_id"]
    with w.db.transaction(w.left) as conn:                   # killed during the smoke test: no cutover intent
        conn.execute("UPDATE release_request SET state='running' WHERE tenant_id=%s AND id=%s", (w.left, release))
    assert str(w.queue.claim(w.left).id) == job
    with w.db.transaction(w.left) as conn:
        conn.execute("UPDATE job SET lease_until=now() - interval '1 second' WHERE tenant_id=%s AND id=%s",
                     (w.left, job))
    w.lab.smoke = {"run": f"release-{release}" if ours else f"release-{uuid4()}", "role": "smoke"}
    assert w.work()
    final = w.status(release).json()
    assert final["state"] == "aborted" and final["outcome"]["smoke_container_removed"] is ours
    assert w.lab.docker_calls == ([["rm", "-f", deploy.CANDIDATE_CONTAINER]] if ours else [])
    assert (w.lab.smoke is None) is ours


def test_smoke_container_left_by_a_failed_cleanup_is_removed_when_nothing_was_cut_over(world):
    w = world
    w.lab.result = "smoke_cleanup_timeout"
    release = request(w, w.validated()).json()["id"]
    assert approve(w, release).status_code == 200
    assert w.work()
    final = w.status(release).json()
    assert final["state"] == "aborted" and final["outcome"]["deployed"] is False
    assert final["outcome"]["smoke_container_removed"] is True and w.lab.smoke is None
    assert final["cutover_intent"] is None and w.lab.running == BASELINE


def test_registry_release_entries_are_validated(tmp_path, java_checkout):
    from pipeline.worker import read_registry
    root, revision = java_checkout
    manifest = {"schema_version": 1, "slug": "stock-lab", "adapter": "java-maven", "revision": revision,
                "runner": "sha256:" + "b" * 64, "license": "MIT", "consent_ref": "t", "source_dir": ".",
                "production_roots": ["src/main/java/demo/"], "test": "demo.StockTest"}
    (tmp_path / "m.json").write_text(json.dumps(manifest))
    entry = {"manifest": "m.json", "approved_root": str(root)}
    for release, ok in (({"environment": releases.ENVIRONMENT}, True),
                        ({"environment": releases.ENVIRONMENT, "auto_apply": True}, True),
                        ({"environment": "production"}, False),
                        ({"environment": releases.ENVIRONMENT, "auto_apply": "yes"}, False),
                        ({"environment": releases.ENVIRONMENT, "command": "rm -rf /"}, False)):
        (tmp_path / "r.json").write_text(json.dumps([{**entry, "release": release}]))
        if ok:
            assert read_registry(tmp_path / "r.json")["stock-lab"].release.environment == releases.ENVIRONMENT
        else:
            with pytest.raises(ValueError):
                read_registry(tmp_path / "r.json")
    (tmp_path / "r.json").write_text(json.dumps([entry]))
    assert read_registry(tmp_path / "r.json")["stock-lab"].release is None


def test_consecutive_releases_hand_over_only_from_verified_releases_of_the_tenant(world):
    w = world
    first = request(w, w.validated()).json()["id"]
    assert approve(w, first).status_code == 200 and w.work()
    assert w.status(first).json()["state"] == "promoted" and w.lab.app["run"] == f"release-{first}"
    w.lab.new_image_id = "sha256:" + "e" * 64
    second = request(w, w.validated()).json()["id"]
    assert approve(w, second).status_code == 200 and w.work()
    assert w.status(second).json()["state"] == "promoted"      # replaced the verified promotion of the first
    w.lab.result, w.lab.new_image_id = "rolled_back", "sha256:" + "f" * 64
    third = request(w, w.validated()).json()["id"]
    assert approve(w, third).status_code == 200 and w.work()
    assert w.status(third).json()["state"] == "rolled_back"
    assert w.lab.app == {"run": f"release-{third}", "role": "candidate", "image_id": "sha256:" + "e" * 64}
    w.lab.result, w.lab.new_image_id = "promoted", "sha256:" + "1" * 64
    fourth = request(w, w.validated()).json()["id"]
    assert approve(w, fourth).status_code == 200 and w.work()
    assert w.status(fourth).json()["state"] == "promoted"      # a verified rollback may be replaced as well
    assert len(w.lab.calls) == 4


@pytest.mark.parametrize("app", [
    {"run": "f06-rule-scripted-20261111t165633z", "role": "candidate", "image_id": "sha256:" + "9" * 64},
    {"run": f"release-{uuid4()}", "role": "candidate", "image_id": "sha256:" + "9" * 64},
    {"run": "release-not-a-uuid", "role": "candidate", "image_id": "sha256:" + "9" * 64},
])
def test_lab_app_of_an_unknown_owner_is_never_replaced(world, app):
    w = world
    w.lab.app = dict(app)
    release = request(w, w.validated()).json()["id"]
    assert approve(w, release).status_code == 200 and w.work()
    final = w.status(release).json()
    assert final["state"] == "aborted" and "lab handover refused" in final["outcome"]["reason"]
    assert w.lab.calls == [] and w.lab.app == app


def test_a_release_of_another_tenant_is_never_replaced(world):
    w = world
    with w.db.transaction(w.right) as conn:                 # a promoted release recorded only in the other tenant
        other = conn.execute("SELECT id FROM project WHERE tenant_id=%s", (w.right,)).fetchone()["id"]
    job = w.queue.enqueue(w.right, "target.validate", "other-tenant", {"project": w.spec.slug})
    foreign = uuid4()
    with w.db.transaction(w.right) as conn:
        conn.execute("""INSERT INTO release_request (tenant_id,id,project_id,validation_job_id,idempotency_key,
                            requested_by,environment,binding,binding_sha256,decision,state,outcome)
                        VALUES (%s,%s,%s,%s,'k','zed',%s,'{}',%s,'{}','promoted',%s)""",
                     (w.right, foreign, other, job, releases.ENVIRONMENT, "0" * 64,
                      json.dumps({"image_id": "sha256:" + "8" * 64, "promotion_verified": True})))
    w.lab.app = {"run": f"release-{foreign}", "role": "candidate", "image_id": "sha256:" + "8" * 64}
    release = request(w, w.validated()).json()["id"]
    assert approve(w, release).status_code == 200 and w.work()
    assert w.status(release).json()["state"] == "aborted" and w.lab.calls == []


def test_reconcile_never_touches_a_lab_app_it_does_not_own(world):
    w = world
    w.lab.result = "crash"
    release = request(w, w.validated()).json()["id"]
    assert approve(w, release).status_code == 200
    with pytest.raises(KeyboardInterrupt):
        w.work()
    intruder = {"run": "someone-else", "role": "candidate", "image_id": "sha256:" + "7" * 64}
    w.lab.app = dict(intruder)                              # the lab changed hands while the release was orphaned
    job = w.status(release).json()["release_job_id"]
    with w.db.transaction(w.left) as conn:
        conn.execute("UPDATE job SET lease_until=now() - interval '1 second' WHERE tenant_id=%s AND id=%s",
                     (w.left, job))
    assert w.work()
    final = w.status(release).json()
    assert final["state"] == "unverified" and "manual reconcile" in final["outcome"]["reason"]
    assert w.lab.rollbacks == [] and w.lab.app == intruder


def test_malformed_and_unknown_release_ids_get_explicit_statuses(world):
    w = world
    assert w.client.get("/v1/releases/not-a-uuid", headers=w.headers("admin")).status_code == 422
    assert w.client.get(f"/v1/releases/{uuid4()}", headers=w.headers("admin")).status_code == 404
    assert approve(w, str(uuid4()), seen="0" * 64).status_code == 404
    assert w.client.post(f"/v1/releases/{uuid4()}/abort", headers=w.headers("operator")).status_code == 404
    malformed = w.client.post("/v1/releases", headers=w.headers("operator", "malformed"),
                              json={"project": w.spec.slug, "validation_job_id": "nope"})
    assert malformed.status_code == 422
    assert w.client.post(f"/v1/releases/{uuid4()}/approve", headers=w.headers("reviewer"),
                         json={"binding_sha256_seen": "short"}).status_code == 422


def test_database_outage_is_reported_as_503_not_500(tmp_path, caplog):
    token = "t" * 40
    tokens = {hashlib.sha256(token.encode()).hexdigest(): Principal(uuid4(), "admin", "alice")}
    down = Persistence("postgresql://nobody@127.0.0.1:1/unreachable")             # nothing listens on port 1
    client = TestClient(create_app(down, {}, tmp_path, tokens), raise_server_exceptions=False)
    headers = {"Authorization": "Bearer " + token}
    assert client.get("/ready").status_code == 503
    for path in ("/v1/releases", f"/v1/releases/{uuid4()}"):
        response = client.get(path, headers=headers)
        body = response.json()
        assert response.status_code == 503 and (body["detail"], body["code"]) == ("database unavailable", "unavailable")
    # The cause is logged, never only swallowed into the 503.
    assert any(r.name == "pipeline.api" and "database unavailable on GET /v1/releases" in r.getMessage()
               for r in caplog.records)


# --------------------------------------------------------------------------- a release row that is gone
# No code path deletes a release_request row; these pin what happens if one is gone anyway (removed by hand, a
# restore): a refusal, never a 200 with a null body, a TypeError, or a cutover.

def test_a_release_gone_after_a_verdict_or_abort_is_404_never_a_null_200(world, monkeypatch):
    w = world
    approved = request(w, w.validated()).json()["id"]
    seen = w.status(approved).json()["binding_sha256"]
    monkeypatch.setattr(releases, "get_release", lambda *a: None)          # the re-read after the commit finds nothing
    answer = approve(w, approved, seen=seen)
    assert answer.status_code == 404 and answer.json()["code"] == "not_found"
    aborted = w.client.post(f"/v1/releases/{approved}/abort", headers=w.headers("operator"))
    assert aborted.status_code == 404 and aborted.json()["code"] == "not_found"


def vanishing_locked_load(monkeypatch, after):
    """releases._load returning None once, for the first locked read after after() says so."""
    load, gone = releases._load, []

    def flaky(conn, tenant, release, lock=False):
        if lock and after() and not gone:
            gone.append(release)
            return None
        return load(conn, tenant, release, lock)
    monkeypatch.setattr(releases, "_load", flaky)
    return gone


def test_the_worker_refuses_a_release_row_gone_before_the_claim(world, monkeypatch):
    w = world
    release = request(w, w.validated()).json()["id"]
    assert approve(w, release).status_code == 200
    gone = vanishing_locked_load(monkeypatch, lambda: True)
    assert w.work()
    assert gone and w.lab.calls == []
    job = w.queue.get(w.left, w.status(release).json()["release_job_id"])
    assert job["failure"] == "ValueError"                                  # a stated refusal, not a TypeError
    assert w.status(release).json()["state"] == "queued"


def test_a_release_row_gone_before_the_cutover_stops_the_cutover(world, monkeypatch):
    w = world
    release = request(w, w.validated()).json()["id"]
    assert approve(w, release).status_code == 200
    prepared = []
    w.lab.on_prepare = lambda: prepared.append(1)
    gone = vanishing_locked_load(monkeypatch, lambda: bool(prepared))
    assert w.work()
    final = w.status(release).json()
    assert gone and final["state"] == "aborted" and final["cutover_intent"] is None
    assert "release record is missing before the cutover" in final["outcome"]["reason"]
    assert w.lab.running == BASELINE


def test_a_bearer_session_read_has_no_csrf_token_and_a_bad_sign_in_is_401(world):
    w = world
    body = w.client.get("/v1/session", headers=w.headers("reader")).json()
    assert body["role"] == "reader" and "csrf_token" not in body and "expires_at" not in body
    assert w.client.post("/v1/session", json={"token": "n" * 40}).status_code == 401


def test_state_for_an_outcome_without_a_known_name():
    assert releases._state_for({}) == "unverified"
    assert releases._state_for({"outcome": None, "deployed": False}) == "aborted"
    assert releases._state_for({"outcome": ["promoted"]}) == "unverified"            # unhashable: no TypeError
    assert releases._state_for({"outcome": "promoted"}) == "promoted"


def test_tenant_registry_get_without_a_slug_is_none_without_asking_the_database():
    class NoDatabase:
        def transaction(self, tenant):
            raise AssertionError("asked the database")
    assert TenantRegistry(NoDatabase(), uuid4(), {}).get(None) is None
