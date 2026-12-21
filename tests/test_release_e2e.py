"""End-to-end authenticated release on the local Docker lab (docker marker, also needs PostgreSQL).

Real processes and components only: a uvicorn API process authenticating bearer tokens, a migrated PostgreSQL
database with a restricted runtime login, `python -m pipeline.worker --once` worker processes, the real Maven V0-V3
gates in Docker, and the existing lab release adapter pipeline.deploy.release (image build, smoke test, cutover,
health window with config/probes.yaml, promotion or rollback by image ID).

Target: a throwaway Git repository whose pinned revision is order-service with fault F06 injected (its visible
target test included). Candidates are F06 candidate diffs, staged by content hash; the API, decision engine and
worker never see their file names or labels. Order matters: the tests share one lab.

    1. correct fix        validated V0-V3, ESCALATE, approved by a second identity, promoted (image ID verified)
    2. slow candidate     validated V0-V3, approved, health window latency breach -> rolled back to the image of 1
    3. interrupted worker the worker process is killed during the health window; a new worker reconciles by rolling
                          back to the recorded baseline image ID

This is a single-laptop lab with synthetic probe traffic, not a production canary.
"""

import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

import pytest
import requests

from pipeline import deploy, sandbox

REPO = Path(__file__).resolve().parents[1]
PY = sys.executable
SLUG = "orders-lab"
pytestmark = pytest.mark.docker


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


def strip_app(diff: str) -> str:
    """Candidate diffs name app/...; the target's source_dir is app, so its patches are relative to app/."""
    return diff.replace("a/app/", "a/").replace("b/app/", "b/")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def e2e(tmp_path_factory):
    url = os.environ.get("AUTOIMMUNE_TEST_DATABASE_URL")
    if not url:
        pytest.skip("requires a migrated local PostgreSQL test database")
    from test_sandbox import docker_skip_reason
    reason = docker_skip_reason()
    if reason:
        pytest.skip(reason)
    from pipeline.persistence import Persistence
    root = tmp_path_factory.mktemp("release-e2e")
    tenant = uuid4()
    with Persistence(url).transaction(tenant) as conn:
        conn.execute("INSERT INTO tenant (id,slug) VALUES (%s,%s)", (tenant, f"e2e-{tenant}"))

    # Pinned faulty revision of order-service.
    source = root / "orders"
    source.mkdir()
    git(source, "init", "-q")
    git(source, "config", "core.autocrlf", "false")
    for name in git(REPO, "ls-files", "app").splitlines():
        target = source / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / name, target)
    subprocess.run(["git", "apply", str(REPO / "faults/F06/inject.diff")], cwd=source, check=True)
    shutil.copyfile(REPO / "faults/F06/target_test/F06TargetTest.java",
                    source / "app/src/test/java/com/autoimmune/orders/F06TargetTest.java")
    git(source, "add", ".")
    git(source, "-c", "user.name=E2E", "-c", "user.email=e2e@example.invalid", "commit", "-qm", "F06 injected")
    revision = git(source, "rev-parse", "HEAD")

    runner = deploy.image_id(sandbox.MAVEN_IMAGE)
    manifest = {"schema_version": 1, "slug": SLUG, "adapter": "java-maven", "revision": revision, "runner": runner,
                "license": "repository-internal", "consent_ref": "lab-e2e", "source_dir": "app",
                "production_roots": ["src/main/java/com/autoimmune/orders/"],
                "test": "com.autoimmune.orders.F06TargetTest"}
    (root / "manifest.json").write_text(json.dumps(manifest))
    (root / "targets.json").write_text(json.dumps([{"manifest": "manifest.json", "approved_root": str(source),
                                                    "tenants": [f"e2e-{tenant}"], "release": {"environment": "order-service-lab"}}]))
    secrets = {name: hashlib.sha256(os.urandom(32)).hexdigest() for name in ("admin", "operator", "reviewer")}
    identities = [{"tenant_id": str(tenant), "role": role, "subject": f"{role}-e2e",
                   "token_sha256": hashlib.sha256(secrets[role].encode()).hexdigest()} for role in secrets]
    (root / "tokens.json").write_text(json.dumps(identities))
    artifacts = root / "artifacts"
    artifacts.mkdir()
    env = {**os.environ, "AUTOIMMUNE_DATABASE_URL": url, "AUTOIMMUNE_REGISTRY": str(root / "targets.json"),
           "AUTOIMMUNE_TOKEN_REGISTRY": str(root / "tokens.json"), "AUTOIMMUNE_ARTIFACT_ROOT": str(artifacts),
           "PYTHONPATH": str(REPO)}
    env.pop("AUTOIMMUNE_RELEASE_PAUSE_FILE", None)

    # The lab must already serve a baseline: the adapter never deploys onto an empty lab.
    with deploy.LabLock(f"e2e-setup-{tenant}"):
        deploy.start_baseline()

    port = free_port()
    log = (root / "api.log").open("wb")
    api = subprocess.Popen([PY, "-m", "uvicorn", "pipeline.api:from_environment", "--factory", "--host",
                            "127.0.0.1", "--port", str(port)], cwd=REPO, env=env, stdout=log, stderr=log)
    base = f"http://127.0.0.1:{port}"
    for _ in range(60):
        try:
            if requests.get(base + "/ready", timeout=2).status_code == 200:
                break
        except requests.RequestException:
            pass
        time.sleep(1)
    else:
        api.kill()
        pytest.fail("API did not become ready: " + (root / "api.log").read_text(errors="replace")[-2000:])

    class E2E:
        pass

    e = E2E()
    e.__dict__.update(root=root, tenant=tenant, base=base, env=env, artifacts=artifacts, secrets=secrets,
                      url=url)

    def call(method, path, who="operator", key=None, **kwargs):
        headers = {"Authorization": "Bearer " + secrets[who]}
        if key:
            headers["Idempotency-Key"] = key
        return requests.request(method, base + path, headers=headers, timeout=30, **kwargs)

    def worker(**kwargs):
        return subprocess.Popen([PY, "-m", "pipeline.worker", "--tenant", str(tenant), "--registry",
                                 str(root / "targets.json"), "--artifact-root", str(artifacts), "--once"],
                                cwd=REPO, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **kwargs)

    def validate(candidate: str) -> str:
        diff = root / f"{candidate}.diff"
        diff.write_text(strip_app((REPO / f"faults/F06/candidates/{candidate}.diff").read_text()), newline="\n")
        staged = subprocess.run([PY, "-m", "pipeline", "stage-patch", "--patch", str(diff), "--tenant", str(tenant),
                                 "--artifact-root", str(artifacts)], cwd=REPO, env=env, capture_output=True,
                                text=True, check=True).stdout.strip()
        job = call("POST", "/v1/jobs", key=f"validate-{uuid4()}", json={"project": SLUG, "patch_sha256": staged})
        assert job.status_code == 202, job.text
        out = worker().communicate(timeout=1800)[0]
        result = call("GET", f"/v1/jobs/{job.json()['id']}").json()
        assert result["state"] == "succeeded", (result, out[-3000:])
        assert result["report"]["baseline_target"]["status"] == "fail"
        assert {k: v["status"] for k, v in result["report"]["gates"].items()} == {
            "V0": "pass", "V1": "pass", "V2": "pass", "V3": "pass"}, result["report"]["gates"]
        return job.json()["id"]

    def requested_and_approved(job: str) -> str:
        created = call("POST", "/v1/releases", key=f"release-{job}", json={"project": SLUG, "validation_job_id": job})
        assert created.status_code == 202 and created.json()["state"] == "awaiting_approval", created.text
        release = created.json()["id"]
        seen = call("GET", f"/v1/releases/{release}").json()["binding_sha256"]
        approved = call("POST", f"/v1/releases/{release}/approve", who="reviewer",
                        json={"binding_sha256_seen": seen, "comment": "e2e reviewer checked the diff"})
        assert approved.status_code == 200 and approved.json()["state"] == "queued", approved.text
        return release

    e.call, e.worker, e.validate, e.requested_and_approved = call, worker, validate, requested_and_approved
    assert call("POST", f"/v1/projects/{SLUG}", who="admin").status_code == 200
    try:
        yield e
    finally:
        if os.environ.get("AUTOIMMUNE_E2E_EVIDENCE"):
            stream = call("GET", "/v1/events?once=true", who="admin").text
            Path(os.environ["AUTOIMMUNE_E2E_EVIDENCE"] + ".events.txt").write_text(stream, encoding="utf-8")
        api.terminate()
        api.wait(timeout=30)
        log.close()
        evidence = os.environ.get("AUTOIMMUNE_E2E_EVIDENCE")       # optional private copy of the adapter records
        if evidence:
            records = {f"{p.parent.name}/{p.name}": json.loads(p.read_text(encoding="utf-8"))
                       for p in sorted((artifacts / str(tenant) / "releases").glob("*/*.json"))}
            Path(evidence).write_text(json.dumps(records, indent=2, default=str), encoding="utf-8")
        with deploy.LabLock(f"e2e-teardown-{tenant}", take_over=True):
            deploy.restore_baseline(deploy.load_config())


def test_e2e_approved_correct_fix_is_promoted(e2e):
    job = e2e.validate("correct")
    release = e2e.requested_and_approved(job)
    out = e2e.worker().communicate(timeout=1800)[0]
    final = e2e.call("GET", f"/v1/releases/{release}").json()
    assert final["state"] == "promoted", (final, out[-3000:])
    assert final["outcome"]["promotion_verified"] is True
    assert deploy.running_image_id() == final["cutover_intent"]["new_image_id"] == final["outcome"]["image_id"]
    assert final["approval"]["reviewer"] == "reviewer-e2e" and final["requested_by"] == "operator-e2e"
    body = requests.get("http://127.0.0.1:18080/api/orders/2/discount", timeout=10).text
    assert body.strip() == "900.00"                                   # the F06 symptom is gone on the lab
    (e2e.root / "promoted.json").write_text(json.dumps(final, default=str))


def test_e2e_slow_candidate_breaches_the_health_window_and_rolls_back(e2e):
    promoted = json.loads((e2e.root / "promoted.json").read_text())
    job = e2e.validate("slow")
    release = e2e.requested_and_approved(job)
    out = e2e.worker().communicate(timeout=1800)[0]
    final = e2e.call("GET", f"/v1/releases/{release}").json()
    assert final["state"] == "rolled_back", (final, out[-3000:])
    assert final["outcome"]["rollback_verified"] is True and final["outcome"]["recovery_s"] is not None
    assert final["cutover_intent"]["previous_image_id"] == promoted["outcome"]["image_id"]
    assert deploy.running_image_id() == promoted["outcome"]["image_id"]
    rollback = json.loads((e2e.artifacts / str(e2e.tenant) / "releases" / release / "rollback.json").read_text())
    assert any("ms, limit" in breach for breach in rollback["failed_check"]["breaches"]), rollback["failed_check"]


def test_e2e_killed_worker_is_reconciled_by_a_new_worker(e2e):
    from pipeline.persistence import Persistence
    before = deploy.running_image_id()
    job = e2e.validate("correct")
    release = e2e.requested_and_approved(job)
    first = e2e.worker()
    deadline = time.monotonic() + 1800
    while time.monotonic() < deadline:
        status = e2e.call("GET", f"/v1/releases/{release}").json()
        if status["cutover_intent"] is not None:
            break
        assert first.poll() is None, first.communicate()[0][-3000:]
        time.sleep(1)
    time.sleep(8)                                                     # inside the 30 s health window
    first.kill()                                                      # a hard kill: no Python cleanup runs
    first.communicate(timeout=60)
    status = e2e.call("GET", f"/v1/releases/{release}").json()
    assert status["state"] == "running"
    assert deploy.running_image_id() == status["cutover_intent"]["new_image_id"]
    with Persistence(e2e.url).transaction(e2e.tenant) as conn:        # wait out the job lease instead of 60 s
        conn.execute("UPDATE job SET lease_until=now() - interval '1 second' WHERE tenant_id=%s AND id=%s",
                     (e2e.tenant, status["release_job_id"]))
    out = e2e.worker().communicate(timeout=1800)[0]
    final = e2e.call("GET", f"/v1/releases/{release}").json()
    assert final["state"] == "rolled_back", (final, out[-3000:])
    assert final["outcome"]["reconciled"] is True and final["outcome"]["rollback_verified"] is True
    assert deploy.running_image_id() == before == final["cutover_intent"]["previous_image_id"]
    stream = e2e.call("GET", "/v1/events?once=true").text
    kinds = [json.loads(line[6:]) for line in stream.splitlines() if line.startswith("data: ")]
    assert [e["kind"] for e in kinds if e["subject_id"] == release][-1] == "release.rolled_back"
