"""The two rules of conftest.py: no test writes into the records of real runs, and a required test does not skip."""
import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from pipeline import deploy, orchestrator, record, recovery

REPO = Path(__file__).resolve().parents[1]
NAME = "written-by-a-test.json"


WRITERS = {
    "record.append_rows": lambda p: record.append_rows([json.loads(ROW)], p),
    "orchestrator._write": lambda p: orchestrator._write(p, {}),
    "deploy._write_json": lambda p: deploy._write_json(p, {}),
    "recovery._write_atomic": lambda p: recovery._write_atomic(p, {}),
    "Path.write_text": lambda p: p.write_text("{}"),
    "open for appending": lambda p: open(p, "a").close(),
    "os.open": lambda p: os.close(os.open(p, os.O_WRONLY | os.O_CREAT)),
    "shutil.copy": lambda p: shutil.copy(__file__, p),
    "mkdir": lambda p: p.mkdir(),
}
ROW = json.dumps(record.build_row(
    run_id="r", fault_id="F06", gates={g: {"status": "pass", "seconds": 1.0, "new_findings": []} for g in ("V0", "V1", "V2", "V3")},
    diagnosis={"provider_mode": "rule"}, patch={"candidate_id": "c", "provider_mode": "scripted", "diff": ""},
    patch_meta={"diff_lines": 0, "files_touched": []}, decision={"tier": "low", "decision": "AUTO_APPLY", "reasons": ["x"]}))


@pytest.mark.parametrize("folder", ["results", "runs", "lab", "post_freeze"])
@pytest.mark.parametrize("writer", WRITERS)
def test_no_way_of_writing_reaches_the_records_of_real_runs(real_run_records_are_read_only, tmp_path, writer, folder):
    WRITERS[writer](tmp_path / NAME)                                          # the same call is fine anywhere else
    assert (tmp_path / NAME).exists() and real_run_records_are_read_only == []
    target = REPO / folder / NAME
    try:
        with pytest.raises(pytest.fail.Exception, match="the record of a real run"):
            WRITERS[writer](target)
        assert not target.exists()
    finally:
        real_run_records_are_read_only.clear()                                # this test did it on purpose


def test_a_write_that_a_thread_or_a_broad_except_hides_is_still_remembered(real_run_records_are_read_only, monkeypatch):
    monkeypatch.setattr(threading, "excepthook", lambda args: None)
    thread = threading.Thread(target=lambda: (REPO / "runs" / NAME).write_text("{}"))
    thread.start()
    thread.join()
    assert [Path(p).name for p in real_run_records_are_read_only] == [NAME]
    real_run_records_are_read_only.clear()


def test_reading_the_records_of_real_runs_stays_possible(real_run_records_are_read_only):
    (REPO / "results" / ".gitkeep").read_bytes()
    (REPO / "results").mkdir(exist_ok=True)
    assert real_run_records_are_read_only == []


SKIPS = '''
import pytest

@pytest.fixture
def docker():
    pytest.skip("docker daemon not reachable")

@pytest.mark.docker
def test_missing_docker(docker): pass

@pytest.mark.docker
def test_missing_database(): pytest.skip("requires a migrated local PostgreSQL test database")

@pytest.mark.docker
@pytest.mark.skipif(True, reason="only on another system")
def test_platform(): pass

@pytest.mark.docker
def test_offline_host(): pytest.skip("host has no internet access; control not possible")

@pytest.mark.docker
def test_works(): pass

def test_without_docker(): pytest.skip("requires a migrated local PostgreSQL test database")
'''


@pytest.mark.parametrize("required, failed", [("1", {"test_missing_docker", "test_missing_database"}), ("", set())])
def test_a_required_docker_test_that_cannot_run_fails_and_a_deliberate_skip_does_not(tmp_path, required, failed):
    (tmp_path / "test_skips.py").write_text(SKIPS, encoding="utf-8")
    (tmp_path / "pytest.ini").write_text("[pytest]\nmarkers = docker: x\n", encoding="utf-8")
    env = {**os.environ, "AUTOIMMUNE_REQUIRE_ALL": required, "PYTHONPATH": os.pathsep.join([str(REPO), str(REPO / "tests")])}
    done = subprocess.run([sys.executable, "-B", "-m", "pytest", "-p", "conftest", "-p", "no:cacheprovider", "-q", "-rA", "--tb=short",
                           f"--basetemp={tmp_path / 'temp'}", "test_skips.py"],
                          cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120)
    out = done.stdout
    assert {line.split("::")[1].split()[0] for line in out.splitlines() if line.startswith(("FAILED", "ERROR"))} == failed, out + done.stderr
    assert "1 passed" in out and f"{5 - len(failed)} skipped" in out, out
    assert done.returncode == (1 if failed else 0)
