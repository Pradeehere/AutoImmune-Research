"""P01 regression tests for the lab tools (tools/deploy_demo.py, tools/healthy_watch.py). Docker, the provider's
model and the sandbox are faked; every file goes to tmp_path."""
import ast
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from pipeline import deploy, detector, provenance, record, sandbox
from pipeline.providers import get_provider
from tools import deploy_demo, healthy_watch

ROOT = Path(__file__).resolve().parents[1]
REAL_POPEN, REAL_SLEEP = subprocess.Popen, time.sleep


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.delenv("AUTOIMMUNE_DATA_DIR", raising=False)
    monkeypatch.setattr(deploy, "LAB_LOCK_PATH", tmp_path / "lab.lock", raising=False)
    monkeypatch.setattr(deploy, "_docker", lambda *a, **k: pytest.fail("real docker call in a unit test"))
    yield tmp_path
    if hasattr(deploy, "_LAB"):
        deploy._LAB.update(owner=None, path=None, fh=None)


def _gates_run(root: Path, fault="F06", kind="correct", candidate_id=None) -> str:
    patch = {p.candidate_kind: p for p in get_provider("scripted").draft_patches(None, {}, fault, n=None)}[kind]
    g = {n: {"status": "pass", "seconds": 1.0} for n in ("V0", "V1", "V2", "V3")}
    g["V3"]["new_findings"] = []
    d = root / "runs" / "g1" / (candidate_id or patch.candidate_id)
    d.mkdir(parents=True)
    (d / "gates.json").write_text(json.dumps({"candidate_id": candidate_id or patch.candidate_id, "gates": g}),
                                  encoding="utf-8")
    (root / "runs" / "g1" / "index.json").write_text(json.dumps({f"{fault}/{kind}": d.name}), encoding="utf-8")
    return "g1"


def _fake_demo_env(monkeypatch, tmp, result):
    """deploy_demo.candidate() with the sandbox, approval and release faked; rows land in tmp/results."""
    monkeypatch.setattr(deploy_demo, "REPO", tmp)
    monkeypatch.setattr(record, "EVIDENCE_PATH", tmp / "results" / "evidence.jsonl")
    original_append = record.append_row          # pre-P01 code appended to the default path
    monkeypatch.setattr(record, "append_row",
                        lambda row, path=None: original_append(row, path or tmp / "results" / "evidence.jsonl"))

    def fake_prepare(fault, diff, dest, repo=None):
        app = Path(dest) / "app"
        (app / "src" / "main" / "java").mkdir(parents=True, exist_ok=True)
        (app / "src" / "main" / "java" / "X.java").write_text("class X {}", encoding="utf-8")
        return app

    def fake_release(decision, src, run_id, approval=None, run_dir=None, cfg=None, **kw):
        Path(run_dir).mkdir(parents=True, exist_ok=True)
        (Path(run_dir) / "deploy.json").write_text(json.dumps({
            "outcome": result["outcome"], "new_image": "order-service:new", "previous_image": "order-service:faulty",
            "health_window": {"window_s": 30, "interval_s": 3, "latency_limit_ms": 2000, "checks": []}}),
            encoding="utf-8")
        return result

    monkeypatch.setattr(sandbox, "prepare_patched_app", fake_prepare)
    monkeypatch.setattr(deploy, "release", fake_release)
    monkeypatch.setattr(deploy, "approve_cli", lambda *a, **k: {"answer": "approve", "approval_source": "scripted_test",
                                                                "user": "u", "time": "t"})


INVALID_WINDOW = {"deployed": True, "awaiting_review": False, "rolled_back": None, "outcome": "invalid_window",
                  "invalid": "observer_suspended", "image": "order-service:faulty", "checks": 4, "recovery_s": None,
                  "promotion_verified": None, "rollback_verified": True}


def test_D11_invalid_window_is_never_recorded_as_a_promotion(lab, monkeypatch):
    _fake_demo_env(monkeypatch, lab, INVALID_WINDOW)
    deploy_demo.candidate("F06", "correct", _gates_run(lab))
    rows = [json.loads(x) for x in (lab / "results" / "evidence.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 1
    row = rows[0]
    assert row["invalid"] == "observer_suspended"           # analysis excludes it; before P01: null -> "promoted"
    assert row["deploy_outcome"] == "invalid_window" and row["rolled_back"] is None


def test_W2_demo_rows_and_artifacts_follow_the_data_dir(lab, monkeypatch):
    _fake_demo_env(monkeypatch, lab, INVALID_WINDOW)
    data = lab / "data"
    gates_run = _gates_run(lab)                              # the gates run stays where it was made (read only)
    row = deploy_demo.candidate("F06", "correct", gates_run, data_dir=data, run_id="demo-test")
    assert (data / "results" / "evidence.jsonl").is_file() and (data / "runs" / "demo-test" / "evidence.jsonl").is_file()
    assert (data / "runs" / "demo-test" / row["candidate_id"] / "deploy.json").is_file()
    assert not (lab / "results").exists()


def test_C6_mismatched_gates_file_is_refused_without_assert(lab, monkeypatch):
    _fake_demo_env(monkeypatch, lab, INVALID_WINDOW)
    with pytest.raises(deploy_demo.DemoError, match="different version"):
        deploy_demo.candidate("F06", "correct", _gates_run(lab, candidate_id="F06-scripted-stale"))
    tree = ast.parse((ROOT / "tools" / "deploy_demo.py").read_text(encoding="utf-8"))
    assert not [n for n in ast.walk(tree) if isinstance(n, ast.Assert)]      # nothing that python -O would strip


def test_C1_deploy_demo_refuses_to_run_while_the_lab_is_busy(lab, capsys):
    with deploy.LabLock("someone-else", lab / "lab.lock"):      # (cross-process message: tests/test_lab_lock.py)
        assert deploy_demo.main(["baseline"]) == 2
    err = capsys.readouterr().err
    assert err.startswith("REFUSED:") and "lab lock" in err and "someone-else" in err


NORMAL_LOAD_OUTPUT = ("load t=30s sent=600 {200: 540, 400: 60}\n"
                      'LOAD_SUMMARY {"errors": 0, "final": false, "responses": 600, "sent": 600, '
                      '"status_counts": {"200": 540, "400": 60}, "success_2xx": 540, "elapsed_s": 30.0}\n')


class FakePopen:
    """A load generator that ran normally and is still running when it is stopped. P01 follow-up (FAIL-OPEN-7):
    it now prints the LOAD_SUMMARY line tools/load.py prints (it used to print only 'load done: 1 requests', which
    healthy_watch never read) and has poll(); `output` / `returncode` let a test model a crashed or idle generator."""
    instances = []
    output = NORMAL_LOAD_OUTPUT
    returncode = None                    # what poll() answers before the generator is stopped

    def __init__(self, *a, **k):
        self.terminated = self.killed = False
        self.args = a
        FakePopen.instances.append(self)

    def poll(self):
        return type(self).returncode

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.killed = True

    def communicate(self, timeout=None):
        return (type(self).output, None)


def _healthy_watch_env(monkeypatch, tmp, watch):
    FakePopen.instances = []
    monkeypatch.setattr(FakePopen, "output", NORMAL_LOAD_OUTPUT)
    monkeypatch.setattr(FakePopen, "returncode", None)
    monkeypatch.setenv("AUTOIMMUNE_DATA_DIR", str(tmp / "data"))
    monkeypatch.setattr(healthy_watch.subprocess, "Popen", FakePopen)
    monkeypatch.setattr(healthy_watch.time, "sleep", lambda s: None)
    monkeypatch.setattr(deploy, "current_image", lambda: deploy.BASELINE_TAG)
    # review fixup R4: the baseline is recognised by image ID (running container vs. the baseline tag's ID)
    monkeypatch.setattr(deploy, "running_image_id", lambda container=deploy.APP_CONTAINER: "sha256:base")
    monkeypatch.setattr(deploy, "image_id", lambda ref: "sha256:base" if ref == deploy.BASELINE_TAG else None)
    monkeypatch.setattr(deploy, "_health", lambda cfg, *a, **k: {"ok": True})
    monkeypatch.setattr(provenance, "collect", lambda cfg, *a, **k: {})
    monkeypatch.setattr(detector, "watch", watch)


def _measured(**changes) -> dict:
    """What Monitor.exercise returns for faults-v3 when everything was measured; changes: {kind: entries}."""
    return {"findings": [], "unmeasured": [], "loads": [{"name": "order-total", "ms": 5.0}],
            "leaks": [{"name": "receipt-open-files", "growth": [0.0, 0.0]}],
            "concurrency": [{"name": "order-lookup", "wrong_answers": 0}], **changes}


def _one_check(seconds, **k):
    """A quiet detector.watch with one check, like the real one: an experiment's signals are measured in it."""
    k["on_check"]({"exercise": k["exercise"]()} if k.get("exercise") else {}, [])


def test_an_experiment_watch_never_writes_into_the_published_runs(lab, monkeypatch, capsys):
    from pipeline import monitor
    _healthy_watch_env(monkeypatch, lab, _one_check)
    monkeypatch.setattr(monitor.Monitor, "exercise", lambda self, image: _measured())
    monkeypatch.setattr(monitor.Monitor, "measure_reference", lambda self: {})
    monkeypatch.delenv("AUTOIMMUNE_DATA_DIR")
    monkeypatch.setattr(healthy_watch, "REPO", lab)
    (lab / "experiments").mkdir()
    shutil.copytree(ROOT / "experiments" / "faults-v3", lab / "experiments" / "faults-v3")
    (lab / "config").mkdir()
    shutil.copy2(ROOT / "config" / "semgrep-v2.yml", lab / "config")
    before = sorted((lab / "runs").glob("*"))
    assert healthy_watch.main(["--seconds", "1", "--rps", "1", "--experiment", "faults-v3"]) == 0
    assert healthy_watch.main(["--seconds", "1", "--rps", "1"]) == 0
    assert sorted((lab / "runs").glob("*")) == before
    assert len(list((lab / "post_freeze" / "faults-v3" / "runs").glob("*/healthy_watch.json"))) == 1
    assert len(list((lab / "lab" / "runs").glob("*/healthy_watch.json"))) == 1
    assert healthy_watch.main(["--seconds", "1", "--experiment", "faults-v3", "--data-dir", str(lab)]) == 2
    assert healthy_watch.main(["--seconds", "1", "--data-dir", str(lab / "post_freeze" / "faults-v3")]) == 2      # two methods
    err = capsys.readouterr().err
    assert "hold the published pilot" in err and "already holds a run made with faults-v3" in err


def test_a_load_generator_that_writes_much_never_blocks_and_a_stale_report_is_no_proof(lab, monkeypatch):
    """Once the pipe was full (after about ten minutes) the generator hung in print, sent nothing more, and the watch
    still said "no_incident"."""
    _healthy_watch_env(monkeypatch, lab, None)
    child = "import sys\nfor i in range(40000): print('load t=30s sent=600')\nprint(%r)\nsys.stdout.flush()\nimport time; time.sleep(60)"
    line = NORMAL_LOAD_OUTPUT.splitlines()[1]
    started = []

    def popen(args, **k):
        started.append(REAL_POPEN([sys.executable, "-c", child % line], **k))
        return started[0]

    def watch(seconds, **k):                                             # until the child has written everything
        deadline = time.monotonic() + 30
        log = started[0]
        while time.monotonic() < deadline and log.poll() is None and not done():
            REAL_SLEEP(0.1)

    import tempfile
    made = []
    real_file = tempfile.TemporaryFile
    monkeypatch.setattr(healthy_watch.tempfile, "TemporaryFile", lambda *a, **k: made.append(real_file(*a, **k)) or made[-1])

    def done():
        return os.fstat(made[0].fileno()).st_size > 40000 * 20

    monkeypatch.setattr(detector, "watch", watch)
    assert healthy_watch.main(["--seconds", "1", "--rps", "1"], popen=popen) == 0
    assert started[0].poll() is not None                                   # stopped, and it was never stuck before that
    assert _watch_record(lab)["load_check"]["summary"]["sent"] == 600

    stale = healthy_watch.load_check(NORMAL_LOAD_OUTPUT, None, watched_s=600)       # it covers 30 of 600 seconds
    assert not stale["ok"] and "30.0 s of the 600 s" in stale["reason"]
    assert healthy_watch.verdict(None, True, stale) == "invalid_no_load"
    assert healthy_watch.load_check(NORMAL_LOAD_OUTPUT, None, watched_s=60)["ok"]


def test_C5_load_generator_is_stopped_when_the_watch_fails(lab, monkeypatch):
    def crash(*a, **k):
        raise RuntimeError("detector crashed")

    _healthy_watch_env(monkeypatch, lab, crash)
    with pytest.raises(RuntimeError, match="detector crashed"):
        healthy_watch.main(["--seconds", "1", "--rps", "1"])
    assert len(FakePopen.instances) == 1 and FakePopen.instances[0].terminated


def test_W2_healthy_watch_writes_under_the_data_dir_and_holds_the_lab_lock(lab, monkeypatch):
    seen = {}

    def quiet(seconds, **k):
        seen["owner"] = deploy.lab_owner()
        seen["runs_dir"] = k.get("runs_dir")
        return None

    _healthy_watch_env(monkeypatch, lab, quiet)
    assert healthy_watch.main(["--seconds", "1", "--rps", "1"]) == 0
    out = list((lab / "data" / "runs").glob("healthy-watch-*/healthy_watch.json"))
    assert len(out) == 1 and json.loads(out[0].read_text(encoding="utf-8"))["result"] == "no_incident"
    assert seen["owner"] and seen["owner"].startswith("healthy-watch-") and seen["runs_dir"] == lab / "data" / "runs"
    assert FakePopen.instances[0].terminated and deploy.lab_owner() is None


def test_R4_healthy_watch_recognises_a_baseline_running_by_image_id(lab, monkeypatch):
    _healthy_watch_env(monkeypatch, lab, lambda seconds, **k: None)
    monkeypatch.setattr(deploy, "current_image", lambda: "sha256:base")      # restored BY ID after a rollback
    assert healthy_watch.main(["--seconds", "1", "--rps", "1"]) == 0
    rec = json.loads(next((lab / "data" / "runs").glob("healthy-watch-*/healthy_watch.json")).read_text(
        encoding="utf-8"))
    assert rec["result"] == "no_incident" and rec["baseline_healthy_at_start"] is True


def test_R4_healthy_watch_refuses_a_container_that_is_not_the_current_baseline(lab, monkeypatch):
    _healthy_watch_env(monkeypatch, lab, lambda seconds, **k: pytest.fail("must not watch"))
    monkeypatch.setattr(deploy, "running_image_id", lambda container=deploy.APP_CONTAINER: "sha256:older-build")
    assert healthy_watch.main(["--seconds", "1", "--rps", "1"]) == 1
    rec = json.loads(next((lab / "data" / "runs").glob("healthy-watch-*/healthy_watch.json")).read_text(
        encoding="utf-8"))
    assert rec["result"] == "invalid" and FakePopen.instances == []


def test_healthy_watch_with_an_experiment_keeps_every_measurement_and_counts_single_alarms(lab, monkeypatch):
    from pipeline import monitor
    seen = {}

    def watch(seconds, **k):
        seen.update(k)
        k["on_check"]({"exercise": k["exercise"]()}, [])
        k["on_check"]({}, [{"rule": "resource_growth"}])             # one bad check alone is no incident
    _healthy_watch_env(monkeypatch, lab, watch)
    monkeypatch.setattr(monitor.Monitor, "measure_reference", lambda self: {"order-total": {"ms": 5.0}})
    monkeypatch.setattr(monitor.Monitor, "exercise", lambda self, image: _measured(image=image))
    assert healthy_watch.main(["--seconds", "1", "--rps", "1", "--experiment", "faults-v3"]) == 0
    rec = json.loads(next((lab / "data" / "runs").glob("healthy-watch-*/healthy_watch.json")).read_text(encoding="utf-8"))
    assert rec["experiment"]["name"] == "faults-v3" and rec["reference"] == {"order-total": {"ms": 5.0}}
    assert (rec["result"], rec["checks"], rec["checks_fired"]) == ("no_incident", 2, 1)
    assert rec["check_list"][0]["exercise"]["image"] == "sha256:base" and len(seen["probes"]) == 8
    assert rec["observer_version"] == seen["observer_version"] == "observer-v4"


@pytest.mark.parametrize("exercise, names", [
    (_measured(concurrency=[{"name": "order-lookup", "note": "the probe did not finish: exit 1"}]), ["order-lookup"]),
    (_measured(leaks=[]), ["receipt-open-files"]),                          # silently left out
    (None, ["order-total", "receipt-open-files", "order-lookup"]),          # no check got that far
])
def test_a_signal_that_was_never_measured_is_no_all_clear(lab, monkeypatch, capsys, exercise, names):
    from pipeline import monitor

    def watch(seconds, **k):
        for _ in range(2):
            k["on_check"]({"exercise": exercise} if exercise else {}, [])
    _healthy_watch_env(monkeypatch, lab, watch)
    monkeypatch.setattr(monitor.Monitor, "measure_reference", lambda self: {})
    assert healthy_watch.main(["--seconds", "1", "--rps", "1", "--experiment", "faults-v3"]) == 1
    rec = _watch_record(lab)
    assert rec["result"] == "invalid_unmeasured" and sorted(rec["unmeasured"]) == sorted(names)
    assert f"not measured in {2 if exercise else 0} of" in capsys.readouterr().out


def test_a_signal_that_was_missed_once_is_named_but_no_reason_to_reject_the_watch(lab, monkeypatch):
    from pipeline import monitor
    results = iter([_measured(loads=[{"name": "order-total", "note": "no times"}]), _measured()])

    def watch(seconds, **k):
        for _ in range(2):
            _one_check(seconds, **k)
    _healthy_watch_env(monkeypatch, lab, watch)
    monkeypatch.setattr(monitor.Monitor, "measure_reference", lambda self: {})
    monkeypatch.setattr(monitor.Monitor, "exercise", lambda self, image: next(results))
    assert healthy_watch.main(["--seconds", "1", "--rps", "1", "--experiment", "faults-v3"]) == 0
    assert _watch_record(lab)["unmeasured"] == {"order-total": {"checks": 1, "of": 2, "reason": "no times"}}


def test_verdict_keeps_a_false_alarm_and_names_what_was_never_measured():
    ok = healthy_watch.load_check(NORMAL_LOAD_OUTPUT, None)
    assert healthy_watch.verdict(None, True, ok, ["order-lookup"]) == "invalid_unmeasured"
    assert healthy_watch.verdict({"status": 500}, True, ok, ["order-lookup"]) == "incident"


@pytest.mark.parametrize("error, result", [(RuntimeError("detector crashed"), "error"), (KeyboardInterrupt(), "interrupted")])
def test_a_watch_that_breaks_off_leaves_a_record(lab, monkeypatch, error, result):
    seen = {}

    def crash(seconds, **k):
        seen.update(_watch_record(lab))                                     # already there while it watches
        k["on_check"]({}, [{"rule": "probe_5xx"}])
        raise error
    _healthy_watch_env(monkeypatch, lab, crash)
    with pytest.raises(type(error)):
        healthy_watch.main(["--seconds", "1", "--rps", "1"])
    assert seen["result"] == "running" and seen["ended_at"] is None
    rec = _watch_record(lab)
    assert rec["result"] == result and type(error).__name__ in rec["error"] and rec["ended_at"]
    assert (rec["checks"], rec["checks_fired"]) == (1, 1)


def test_a_healthy_baseline_that_fails_the_reference_is_recorded_with_its_method(lab, monkeypatch):
    from pipeline import monitor

    def wrong(self):
        raise monitor.MonitorError("load order-total on the healthy baseline: http=500")
    _healthy_watch_env(monkeypatch, lab, lambda seconds, **k: pytest.fail("must not watch"))
    monkeypatch.setattr(monitor.Monitor, "measure_reference", wrong)
    with pytest.raises(monitor.MonitorError):
        healthy_watch.main(["--seconds", "1", "--rps", "1", "--experiment", "faults-v3"])
    rec = _watch_record(lab)
    assert rec["result"] == "error" and "healthy baseline: http=500" in rec["error"] and rec["experiment"]["name"] == "faults-v3"


def test_R9_deploy_demo_records_whether_decide_received_the_source_files(lab, monkeypatch):
    import inspect
    from pipeline import orchestrator
    _fake_demo_env(monkeypatch, lab, INVALID_WINDOW)
    row = deploy_demo.candidate("F06", "correct", _gates_run(lab), run_id="demo-r9")
    rec = json.loads((lab / "runs" / "demo-r9" / row["candidate_id"] / "decision.json").read_text(encoding="utf-8"))
    accepts = "source_files" in inspect.signature(orchestrator.decide).parameters      # True once gates lands
    assert rec["source_files_passed"] is accepts and rec["source_files_count"] == 1
    assert rec["decision"] == row["decision"] and rec["policy_version"] == row["policy_version"]


def test_p01_integration_GATES_R4_gates_run_is_found_without_an_index_json(tmp_path):
    """P01 integration (gates review GATES-R4): the Docker test fixture no longer writes runs/pytest-*/index.json,
    so `deploy_demo candidate --gates-run <id>` must accept the layout every pipeline run has:
    <run>/<candidate_id>/gates.json. A missing run or candidate is still a clear DemoError."""
    run = _gates_run(tmp_path)
    (tmp_path / "runs" / run / "index.json").unlink()
    patch = {p.candidate_kind: p for p in get_provider("scripted").draft_patches(None, {}, "F06", n=None)}["correct"]
    found = deploy_demo._gates_file(run, "F06", "correct", tmp_path / "runs", patch.candidate_id)
    assert found == tmp_path / "runs" / run / patch.candidate_id / "gates.json"
    assert json.loads(found.read_text(encoding="utf-8"))["candidate_id"] == patch.candidate_id
    with pytest.raises(deploy_demo.DemoError, match="no gates for F06/correct"):
        deploy_demo._gates_file(run, "F06", "correct", tmp_path / "runs", "F06-scripted-00000000")
    with pytest.raises(deploy_demo.DemoError, match="no gates for F06/correct"):
        deploy_demo._gates_file("missing-run", "F06", "correct", tmp_path / "runs", patch.candidate_id)


# --------------------------------------------------------------------------- P01 follow-up: FAIL-OPEN-7 / OPERATIONS-11

def _watch_record(lab: Path) -> dict:
    (path,) = list((lab / "data" / "runs").glob("healthy-watch-*/healthy_watch.json"))
    return json.loads(path.read_text(encoding="utf-8"))


def test_FAIL_OPEN_7_normal_load_still_gives_no_incident(lab, monkeypatch):
    _healthy_watch_env(monkeypatch, lab, lambda seconds, **k: None)
    assert healthy_watch.main(["--seconds", "1", "--rps", "1"]) == 0
    rec = _watch_record(lab)
    assert rec["result"] == "no_incident"
    assert rec["load_check"]["ok"] is True and rec["load_check"]["summary"]["success_2xx"] == 540
    assert rec["load_check"]["exit_code_before_stop"] is None and FakePopen.instances[0].terminated


def test_FAIL_OPEN_7_crashed_load_generator_is_not_no_incident(lab, monkeypatch):
    _healthy_watch_env(monkeypatch, lab, lambda seconds, **k: None)
    monkeypatch.setattr(FakePopen, "returncode", 1)
    monkeypatch.setattr(FakePopen, "output", "Traceback (most recent call last):\nModuleNotFoundError: requests\n")
    assert healthy_watch.main(["--seconds", "1", "--rps", "1"]) == 1
    rec = _watch_record(lab)
    assert rec["result"] == "invalid_no_load"
    assert rec["load_check"]["ok"] is False and "exited with code 1" in rec["load_check"]["reason"]


def test_FAIL_OPEN_7_crash_after_a_summary_line_is_still_invalid(lab, monkeypatch):
    """A generator that had traffic but died during the window did not load the whole window."""
    _healthy_watch_env(monkeypatch, lab, lambda seconds, **k: None)
    monkeypatch.setattr(FakePopen, "returncode", 3)
    assert healthy_watch.main(["--seconds", "1", "--rps", "1"]) == 1
    assert _watch_record(lab)["result"] == "invalid_no_load"


def test_FAIL_OPEN_7_zero_successful_responses_is_not_no_incident(lab, monkeypatch, capsys):
    _healthy_watch_env(monkeypatch, lab, lambda seconds, **k: None)
    monkeypatch.setattr(FakePopen, "output", 'load done: 40 requests in 2s {"ConnectionError": 40}\nLOAD_SUMMARY '
                        '{"errors": 40, "final": true, "responses": 0, "sent": 40, "status_counts": '
                        '{"ConnectionError": 40}, "success_2xx": 0, "elapsed_s": 2.0}\n')
    assert healthy_watch.main(["--seconds", "1", "--rps", "1"]) == 1
    rec = _watch_record(lab)
    assert rec["result"] == "invalid_no_load"
    assert "no 2xx response" in rec["load_check"]["reason"] and "40 without a response" in rec["load_check"]["reason"]
    assert "load check: load generator got no 2xx response" in capsys.readouterr().out


def test_FAIL_OPEN_7_no_summary_line_or_no_start_is_not_no_incident(lab, monkeypatch):
    _healthy_watch_env(monkeypatch, lab, lambda seconds, **k: None)
    monkeypatch.setattr(FakePopen, "output", "load done: 1 requests\n")      # the pre-fix fake: nothing is known
    assert healthy_watch.main(["--seconds", "1", "--rps", "1"]) == 1
    assert _watch_record(lab)["result"] == "invalid_no_load"

    lab2 = lab / "second"
    _healthy_watch_env(monkeypatch, lab2, lambda seconds, **k: pytest.fail("no load, so no window is watched"))

    def cannot_start(*a, **k):
        raise FileNotFoundError("python not found")

    monkeypatch.setattr(healthy_watch.subprocess, "Popen", cannot_start)
    assert healthy_watch.main(["--seconds", "1", "--rps", "1"]) == 1
    rec = _watch_record(lab2)
    assert rec["result"] == "invalid_no_load" and "could not be started" in rec["load_check"]["reason"]


def test_FAIL_OPEN_7_verdict_needs_proof_of_load():
    ok = healthy_watch.load_check(NORMAL_LOAD_OUTPUT, None)
    assert healthy_watch.verdict(None, True, ok) == "no_incident"
    assert healthy_watch.verdict(None, True, None) == "invalid_no_load"
    assert healthy_watch.verdict(None, True, healthy_watch.load_check("", None)) == "invalid_no_load"
    assert healthy_watch.verdict({"status": 500}, True, None) == "incident"          # a false alarm stays one
    assert healthy_watch.verdict({"status": "invalid"}, True, ok) == "invalid"
    assert healthy_watch.verdict(None, False, ok) == "invalid"


@pytest.mark.parametrize("bad_summary", [
    '{"sent": true, "responses": 1, "success_2xx": 1, "errors": 0}',
    '{"sent": 1, "responses": 1, "success_2xx": 2, "errors": 0}',
    '{"sent": 1, "responses": 1, "success_2xx": 1, "errors": 1}',
    '{"sent": 1, "responses": 1, "success_2xx": true, "errors": 0}',
    '{truncated',
])
def test_healthy_watch_rejects_invalid_latest_load_summary(bad_summary):
    check = healthy_watch.load_check(f"{NORMAL_LOAD_OUTPUT}\nLOAD_SUMMARY {bad_summary}\n", None)
    assert check["ok"] is False
    assert healthy_watch.verdict(None, True, check) == "invalid_no_load"


def test_FAIL_OPEN_7_load_generator_prints_a_parseable_summary(monkeypatch, capsys):
    """tools/load.py against a fake session (no HTTP server): the summary counts 2xx, other statuses and errors
    apart, the first 2xx is reported at once, and a generator that only gets connection errors says so."""
    import requests

    from tools import load as load_tool

    monkeypatch.setattr(load_tool, "load_config", lambda: {})
    monkeypatch.setattr(load_tool, "base_url", lambda cfg: "http://127.0.0.1:1")

    class Session:
        def __init__(self, answers):
            self.answers = iter(answers)

        def get(self, url, timeout):
            a = next(self.answers, 200)
            if isinstance(a, Exception):
                raise a
            return type("R", (), {"status_code": a})()

    assert load_tool.main(["--seconds", "0.2", "--rps", "50"],
                          session=Session([requests.ConnectionError("down"), 400, 200])) == 0
    out = capsys.readouterr().out
    lines = [x for x in out.splitlines() if x.startswith(load_tool.SUMMARY_PREFIX)]
    first, last = json.loads(lines[0][len(load_tool.SUMMARY_PREFIX):]), load_tool.parse_summary(out)
    assert (first["sent"], first["success_2xx"], first["errors"], first["final"]) == (3, 1, 1, False)
    assert last["final"] is True and last["sent"] >= 3 and last["errors"] == 1
    assert last["responses"] == last["sent"] - 1 and last["status_counts"]["ConnectionError"] == 1

    assert load_tool.main(["--seconds", "0.1", "--rps", "50"],
                          session=Session([requests.ConnectionError("down")] * 1000)) == 0
    dead = load_tool.parse_summary(capsys.readouterr().out)
    assert dead["sent"] >= 1 and dead["success_2xx"] == 0 and dead["responses"] == 0
    assert healthy_watch.load_check(load_tool.summary_line(dead), None)["ok"] is False
    assert load_tool.parse_summary("no summary here\nLOAD_SUMMARY {broken") is None


def test_a_fault_without_a_demo_incident_is_refused_by_name():
    # INCIDENTS covers F01, F04 and F06; any other fault ended in a KeyError traceback instead of a DemoError.
    with pytest.raises(deploy_demo.DemoError, match="covers F01, F04, F06, not F09"):
        deploy_demo.candidate("F09", "correct", "any-run")
