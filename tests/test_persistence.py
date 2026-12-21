import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from pipeline.artifacts import ArtifactError, ArtifactStore
from pipeline.evidence_import import inspect_evidence
from pipeline.jobs import Queue, QueueConflict, QueueFull, work_once
from pipeline.persistence import Persistence
from test_targets import checkout, manifest  # noqa: F401 - checkout is a fixture


def legacy_line():
    return {
        "run_id": "test-run", "candidate_id": "test-candidate", "fault_id": "F01",
        "diag_mode": "rule", "patch_mode": "scripted",
        **{gate: {"status": "pass"} for gate in ("v0", "v1", "v2", "v3")},
    }


def test_archive_preserves_line_bytes_and_invalid_positions(tmp_path):
    valid = json.dumps(legacy_line()).encode() + b"\r\n"
    raw = valid + b"\r\n" + b'{"run_id":"a","run_id":"b"}\n' + b'{"schema_version":99}\n'
    original = tmp_path / "evidence.jsonl"
    original.write_bytes(raw)
    archive = inspect_evidence(original)
    assert archive.sha256 == hashlib.sha256(raw).hexdigest()
    assert archive.payload == original.read_bytes()
    assert [(row.line, row.sha256) for row in archive.rows] == [(1, hashlib.sha256(valid).hexdigest())]
    assert archive.rejected_lines == (3, 4)


def test_artifact_writes_are_idempotent_and_detect_corruption(tmp_path):
    store = ArtifactStore(tmp_path)
    contents = b"immutable bytes"
    with ThreadPoolExecutor(max_workers=4) as pool:
        values = list(pool.map(store.put, [contents] * 8))
    digest = values[0]
    assert len(set(values)) == 1 and store.read(digest) == contents
    path = tmp_path / digest[:2] / digest
    path.write_bytes(b"corrupt")
    with pytest.raises(ArtifactError):
        store.put(contents)
    assert path.read_bytes() == b"corrupt"


@pytest.fixture
def database():
    url = os.environ.get("AUTOIMMUNE_TEST_DATABASE_URL")
    if not url:
        pytest.skip("requires a migrated local PostgreSQL test database")
    db = Persistence(url)
    left, right = uuid4(), uuid4()
    for tenant in (left, right):
        with db.transaction(tenant) as conn:
            conn.execute("INSERT INTO tenant (id,slug) VALUES (%s,%s)", (tenant, str(tenant)))
    return db, left, right


def test_archive_import_is_idempotent_and_transactional(database, tmp_path):
    db, left, right = database
    source = tmp_path / "evidence.jsonl"
    source.write_bytes(json.dumps(legacy_line()).encode() + b"\r\n")
    archive = inspect_evidence(source)
    assert db.import_archive(left, tmp_path / "store", archive)
    assert not db.import_archive(left, tmp_path / "store", archive)
    stored = ArtifactStore(tmp_path / "store" / str(left) / "legacy").read(archive.sha256)
    assert stored == source.read_bytes()
    assert db.events(right) == []
    with db.transaction(right) as conn:
        assert conn.execute("SELECT count(*) AS n FROM evidence_archive").fetchone()["n"] == 0
    assert [event["kind"] for event in db.events(left)] == ["evidence.imported"]
    with db.transaction(left) as conn:
        rows = conn.execute("SELECT line_sha256 FROM evidence_row WHERE tenant_id=%s", (left,)).fetchall()
        assert rows == [{"line_sha256": archive.rows[0].sha256}]
    with pytest.raises(RuntimeError):
        with db.transaction(left) as conn:
            conn.execute("INSERT INTO project (tenant_id,id,slug) VALUES (%s,%s,%s)", (left, uuid4(), "interrupted"))
            raise RuntimeError("exercise transaction rollback")
    with db.transaction(left) as conn:
        assert conn.execute("SELECT id FROM project WHERE tenant_id=%s AND slug='interrupted'",
                            (left,)).fetchone() is None


def test_queue_fences_recovered_jobs_and_orders_events(database):
    db, left, right = database
    queue = Queue(db, lease_seconds=3, pending_limit=1)
    job = queue.enqueue(left, "example", "same", {"input": 1})
    assert queue.enqueue(left, "example", "same", {"input": 1}) == job
    with pytest.raises(QueueConflict):
        queue.enqueue(left, "example", "same", {"input": 2})
    with pytest.raises(QueueFull):
        queue.enqueue(left, "example", "another", {})
    assert queue.get(right, job) is None and queue.claim(right) is None
    original = queue.claim(left)
    assert original is not None and queue.heartbeat(left, original)
    assert not queue.cancel(left, job)
    with db.transaction(left) as conn:
        conn.execute("UPDATE job SET lease_until=now()-interval '1 second' WHERE tenant_id=%s AND id=%s",
                     (left, job))
    assert work_once(queue, left, {"example": lambda data: {"output": data["input"]}})
    assert not queue.finish(left, original, {"output": "stale claim"})
    assert queue.get(left, job)["report"] == {"output": 1}
    events = db.events(left)
    assert [event["kind"] for event in events] == [
        "job.queued", "job.running", "job.queued", "job.running", "job.succeeded",
    ]
    assert db.events(left, after=events[2]["sequence"]) == events[3:]


@pytest.mark.parametrize("report", [{"tests": 10 ** 4300}, {"log": "a\0b"}, {"log": "\ud800"}, {"log": object()}])
def test_a_report_that_cannot_be_stored_fails_its_job_and_not_the_worker(database, report):
    """Reports carry text and numbers from untrusted test runs. Python refuses to print a number that long, and jsonb
    refuses NUL and half a character pair."""
    db, left, _ = database
    queue = Queue(db)
    job = queue.enqueue(left, "example", "key", {}, attempts=1)
    assert work_once(queue, left, {"example": lambda payload: report})
    row = queue.get(left, job)
    assert (row["state"], row["failure"], row["report"]) == ("dead", "ReportNotStorable", None)


def test_only_a_validation_can_be_cancelled_through_the_queue(database):
    db, left, _ = database
    queue = Queue(db)
    release = queue.enqueue(left, "target.release", "release:1", {})
    validation = queue.enqueue(left, "target.validate", "key", {})
    assert queue.cancel(left, release) is False and queue.get(left, release)["state"] == "queued"
    assert queue.cancel(left, validation) is True


def test_private_api_tenant_checks_idempotency_and_sse(database, checkout, tmp_path):  # noqa: F811
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient
    from pipeline.api import Principal, create_app
    from pipeline.targets import Target
    from pipeline.worker import RegisteredTarget

    db, left, right = database
    root, revision = checkout
    spec = Target.from_json(json.dumps(manifest(revision)).encode())
    tokens = {"a" * 32: Principal(left, "admin"), "b" * 32: Principal(right, "reader")}
    credentials = {hashlib.sha256(token.encode()).hexdigest(): source for token, source in tokens.items()}
    app = create_app(db, {spec.slug: RegisteredTarget(spec, root, tenants=(str(left),))}, tmp_path, credentials)
    client = TestClient(app)
    admin = {"Authorization": "Bearer " + "a" * 32, "Idempotency-Key": "submission"}
    reader = {"Authorization": "Bearer " + "b" * 32}
    assert client.get("/v1/projects").status_code == 401
    assert client.post(f"/v1/projects/{spec.slug}", headers=reader).status_code == 403
    assert client.post(f"/v1/projects/{spec.slug}", headers=admin).status_code == 200
    assert client.get("/v1/projects", headers=reader).json() == []
    request = {"attempt_id": str(uuid4())}
    new = client.post(f"/v1/projects/{spec.slug}/incidents", headers=admin, json=request)
    repeated = client.post(f"/v1/projects/{spec.slug}/incidents", headers=admin, json=request)
    assert new.json()["created"] is True and repeated.json() == {"id": new.json()["id"], "created": False}
    store = ArtifactStore(tmp_path / str(left) / "runtime")
    digest = store.put(b"operator-staged input")
    payload = {"project": spec.slug, "patch_sha256": digest}
    first = client.post("/v1/jobs", headers=admin, json=payload)
    assert first.status_code == 202
    assert client.post("/v1/jobs", headers=admin, json=payload).json() == first.json()
    job_id = first.json()["id"]
    assert client.get(f"/v1/jobs/{job_id}", headers=reader).status_code == 404
    assert client.post(f"/v1/jobs/{job_id}/cancel", headers=admin).json() == {"state": "cancelled"}
    initial = client.get("/v1/events?once=true", headers=admin)
    assert initial.status_code == 200 and "job.cancelled" in initial.text
    cursor = [line[4:] for line in initial.text.splitlines() if line.startswith("id: ")][-1]
    resumed = client.get("/v1/events?once=true", headers={**admin, "Last-Event-ID": cursor})
    assert resumed.status_code == 200 and resumed.text == ": open\n\n"      # connected, and no event twice
