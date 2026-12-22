import json
import shutil
import signal
from pathlib import Path

import pytest

from pipeline import observe, orchestrator
from pipeline.orchestrator import choose
from pipeline.deploy import release as REAL_RELEASE

E = lambda cid, decision, lines, **extra: {"candidate_id": cid, "decision": decision, "diff_lines": lines, **extra}  # noqa: E731
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def no_real_docker(monkeypatch):
    """No test in this file may reach the real Docker CLI through pipeline.deploy (P01 review fixup: the
    _restore_baseline tests below were not hermetic and, once restore_baseline looked the baseline up by image ID,
    reached the real CLI)."""
    from pipeline import deploy
    monkeypatch.setattr(deploy, "_docker", lambda args, *a, **k: pytest.fail(f"real docker call: docker {args}"))


def ids(sel):
    return [e["candidate_id"] for e in sel.chosen]


def test_fewest_diff_lines_auto_apply_wins_ties_by_candidate_id():
    entries = [E("c3", "AUTO_APPLY", 7), E("c2", "AUTO_APPLY", 2), E("c1", "AUTO_APPLY", 2), E("c0", "REJECT", 1)]
    assert ids(choose(entries)) == ["c1"]
    assert ids(choose(entries, deploy_each=True)) == ["c1", "c2", "c3"]


def test_escalate_fallback_and_no_safe_candidate():
    entries = [E("a", "REJECT", 1), E("b", "ESCALATE", 5), E("c", "ESCALATE", 2)]
    sel = choose(entries)
    assert ids(sel) == ["c"] and "human review" in sel.note
    assert ids(choose(entries, deploy_each=True)) == ["c"]
    none = choose([E("a", "REJECT", 1)])
    assert none.chosen == [] and none.note.startswith("no safe candidate")


def test_override_picks_the_named_candidate_even_if_rejected():
    entries = [E("a", "AUTO_APPLY", 1), E("b", "REJECT", 3)]
    assert ids(choose(entries, override="b")) == ["b"]      # deploy.release still refuses to deploy it
    with pytest.raises(ValueError, match="not one of"):
        choose(entries, override="zzz")


def test_choice_ignores_candidate_kind_and_labels():
    base = [E("a", "AUTO_APPLY", 5), E("b", "AUTO_APPLY", 2), E("c", "ESCALATE", 1)]
    for kinds in (("correct", "overfitting", "slow"), ("insecure", "correct", "regressive"), (None, None, None)):
        tagged = [dict(e, candidate_kind=k, label=k) for e, k in zip(base, kinds)]
        assert choose(tagged).chosen == choose(base).chosen
        assert choose(tagged, deploy_each=True).chosen == choose(base, deploy_each=True).chosen


# ------------------------------------------------------------- full run, Docker and sandbox faked

GATE_PLAN = {  # what the fake sandbox reports per scripted file; the orchestrator never sees this mapping
    "correct": ("pass", "pass", "pass", "pass", []),
    "overfitting": ("pass", "pass", "pass", "pass", []),
    "slow": ("pass", "pass", "pass", "pass", []),
    "regressive": ("pass", "pass", "fail", "not_run", None),
    "ineffective": ("pass", "fail", "not_run", "not_run", None),
    "insecure": ("pass", "pass", "pass", "fail", [{"rule_id": "sql-string-concatenation", "file": "x", "line": 1,
                                                   "severity": "ERROR"}]),
}
WARN = [{"rule_id": "weak-check", "file": "x", "line": 1, "severity": "WARNING"}]


@pytest.fixture
def faked(tmp_path, monkeypatch):
    """P01 changes to this fixture (fakes only, no assertion weakened): it copies every faults/*/fault.json (run()
    now validates --fault before touching anything), keeps the lab lock and AUTOIMMUNE_DATA_DIR inside tmp_path,
    fakes the new seams (running_image_id, provenance's docker queries) and accepts the new keyword arguments
    (runs_dir, role, candidate_id, patch_sha256). Evidence rows are now read back from the files the run wrote
    (tmp/results/evidence.jsonl and tmp/runs/<id>/evidence.jsonl) instead of from a fake append_row."""
    from pipeline import deploy, detector, provenance, record, sandbox
    calls, watch_kwargs = [], []
    state = {"image": "order-service:baseline"}
    shutil.copytree(ROOT / "config", tmp_path / "config")
    for fj in sorted((ROOT / "faults").glob("F*/fault.json")):
        (tmp_path / "faults" / fj.parent.name).mkdir(parents=True)
        shutil.copy2(fj, tmp_path / "faults" / fj.parent.name / "fault.json")
    monkeypatch.delenv("AUTOIMMUNE_DATA_DIR", raising=False)
    monkeypatch.setattr(deploy, "LAB_LOCK_PATH", tmp_path / "lab.lock", raising=False)
    monkeypatch.setattr(orchestrator, "REPO", tmp_path)
    monkeypatch.setattr(orchestrator, "keep_awake", lambda: None)
    monkeypatch.setattr(deploy, "current_image", lambda: state["image"])
    monkeypatch.setattr(deploy, "running_image_id", lambda container=deploy.APP_CONTAINER: state["image"])
    # in this fake lab an image's ID is its reference (review fixup R4: the baseline is recognised by image ID)
    monkeypatch.setattr(deploy, "image_id", lambda ref: ref)
    monkeypatch.setattr(deploy, "_health", lambda cfg: {"ok": state["image"] == "order-service:baseline"})
    monkeypatch.setattr(deploy, "baseline_is_current", lambda repo: True)     # the image label is tested in test_deploy
    monkeypatch.setattr(provenance, "docker_server_version", lambda: None)
    monkeypatch.setattr(provenance, "image_digests", lambda images, run=None: {}, raising=False)
    original_append = record.append_row          # pre-P01 code appended row by row to the default path
    monkeypatch.setattr(record, "append_row",
                        lambda row, path=None: original_append(row, path or tmp_path / "results" / "evidence.jsonl"))

    def fake_deploy(src, run_id, cfg, smoke=True):
        assert smoke is False, "fault injection must not be smoke-tested (it would refuse an unhealthy faulty build)"
        calls.append(("deploy_faulty", run_id))
        state["image"] = "order-service:faulty"
        return {"new_image": "order-service:faulty", "new_image_id": "order-service:faulty",
                "previous_image": "order-service:baseline", "swap_to_answer_s": 1.0, "answered": True,
                "swap_clock": 0.0}

    def fake_switch(tag, cfg, healthy=True, **kw):
        calls.append(("switch", tag))
        state["image"] = tag
        return 1.0

    def fake_release(decision, src, run_id, approval=None, run_dir=None, cfg=None, **kw):
        calls.append(("release", run_id))
        slow = "slow" in (Path(src) / "marker").read_text()
        state["image"] = "order-service:faulty" if slow else f"order-service:{run_id}"
        return ({"deployed": True, "awaiting_review": False, "rolled_back": True, "outcome": "rolled_back",
                 "reason": "probe took 3015 ms", "recovery_s": 5.0} if slow else
                {"deployed": True, "awaiting_review": False, "rolled_back": False, "outcome": "promoted", "recovery_s": None})

    def fake_prepare(fault, diff, dest, repo=None):
        app = Path(dest) / "app"
        (app / "src/main/java").mkdir(parents=True)
        (app / "src/main/java/X.java").write_text("class X {}")
        # P01 integration (gates + runtime): decide-v2 now receives the source manifest, so the fake build must
        # contain the file the diagnosis names, as every real faulty build does. Without it the decision is
        # ESCALATE ("diagnosis names a file that is not a known production source file"), which is correct.
        svc = app / "src/main/java/com/autoimmune/orders/OrderService.java"
        svc.parent.mkdir(parents=True)
        svc.write_text("class OrderService {}")
        (app / "marker").write_text("slow" if diff and "Thread.sleep" in diff else "other")
        return app

    def fake_gates(fault, patch, run_id, **kw):
        v0, v1, v2, v3, findings = GATE_PLAN[patch.candidate_kind]
        g = {n: {"status": s, "seconds": 1.0} for n, s in zip(("V0", "V1", "V2", "V3"), (v0, v1, v2, v3))}
        g["V3"]["new_findings"] = findings
        # gates-v4: like run_gates, the overfitting check (beside the gates, not one of them) runs only after V3
        # passes. These tests are about orchestration, so the fake's check never changes a decision; the real result
        # (F06 overfitting.diff -> fail -> ESCALATE) is tested in tests/test_sandbox.py::
        # test_the_check_flags_a_patch_that_special_cases_the_target_test_input.
        overfit = {"status": "pass" if v3 == "pass" else "not_run", "seconds": 0.0, "hits": []}
        return {"candidate_id": patch.candidate_id, "gates": g, "overfit": overfit}

    def fake_watch(*a, **k):
        watch_kwargs.append(k)
        return {"kind": "probe_mismatch", "rule": "probe_mismatch", "fault_id": "F06",
                "endpoint": "/api/orders/2/discount", "status": 200, "expected": "900.00", "actual": "1000.00"}

    monkeypatch.setattr(deploy, "deploy", fake_deploy)
    monkeypatch.setattr(deploy, "switch_to", fake_switch)
    monkeypatch.setattr(deploy, "release", fake_release)
    monkeypatch.setattr(sandbox, "prepare_patched_app", fake_prepare)
    monkeypatch.setattr(sandbox, "run_gates", fake_gates)
    monkeypatch.setattr(detector, "watch", fake_watch)
    return calls, watch_kwargs, tmp_path


def evidence(tmp: Path, run_id: str, root: Path | None = None) -> tuple[list[dict], list[dict]]:
    """(rows in <root>/results/evidence.jsonl, rows in <root>/runs/<run_id>/evidence.jsonl); [] when absent."""
    root = root or tmp

    def read(p):
        return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.is_file() else []
    return read(root / "results" / "evidence.jsonl"), read(root / "runs" / run_id / "evidence.jsonl")


def test_full_run_deploy_each_restores_faulty_build_between_candidates(faked, capsys):
    calls, _, tmp = faked
    s = orchestrator.run("F06", "rule", "scripted", deploy_each=True, run_id="t1")
    out = capsys.readouterr().out
    assert [f"[{n}/10]" in out for n in range(2, 11)] == [True] * 9
    releases = [c for c in calls if c[0] == "release"]
    assert len(releases) == 3                                  # the three AUTO_APPLY candidates
    switches = [c for c in calls if c[0] == "switch"]
    assert ("switch", "order-service:faulty") in switches       # faulty build restored between candidates
    assert switches[-1] == ("switch", "order-service:baseline")  # step 9
    for name in ("run.json", "baseline.json", "faulty_deploy.json", "diagnosis.json", "patches.json",
                 "choice.json", "summary.json"):
        assert (tmp / "runs" / "t1" / name).exists(), name
    by_decision = {r["decision"]: r for r in s["candidates"]}
    assert sorted(r["decision"] for r in s["candidates"]) == ["AUTO_APPLY"] * 3 + ["REJECT"] * 3
    assert {r["result"] for r in s["candidates"] if r["decision"] == "REJECT"} == {"not deployed (REJECT)"}
    assert any(r["result"].startswith("rolled back in 5.0s") for r in s["candidates"])
    assert by_decision["AUTO_APPLY"]["deployed"] is True
    results_rows, run_rows = evidence(tmp, "t1")
    assert len(results_rows) + len(run_rows) == 12              # 6 rows, each to results/ and to runs/<id>/
    assert results_rows == run_rows
    deployed = sorted(r["deployed"] for r in results_rows)
    assert deployed == [False, False, False, True, True, True]
    # S0 provenance: run.json is closed with an outcome; rows carry schema_version and a distinct patch hash
    meta = json.loads((tmp / "runs" / "t1" / "run.json").read_text(encoding="utf-8"))
    assert meta["outcome"] == "completed" and meta["ended_at"] and meta["n_candidates"] == 6
    prov = meta["provenance"]
    assert len(prov["code_sha256"]) == 64 and len(prov["prompts_sha256"]) == 64 and "git_dirty" in prov
    # P01: writers produce evidence schema_version 3 (shared contract); was {2}
    assert {r["schema_version"] for r in results_rows} == {3}
    assert len({r["patch_sha256"] for r in results_rows}) == 6


def test_gates_only_mode_restores_baseline_and_records_cleanly(faked, capsys):
    calls, _, tmp = faked
    s = orchestrator.run("F06", "rule", "scripted", gates_only=True, run_id="t_gates_only")
    out = capsys.readouterr().out
    assert "PRE-DEPLOYMENT EVALUATION (--gates-only)" in out
    assert "[06/10] CANDIDATE SELECTION (PRE-DEPLOYMENT)" in out
    assert "[09/10] BASELINE RESTORATION" in out
    assert "[10/10] EXECUTION SUMMARY (PRE-DEPLOYMENT)" in out
    assert "[07/10]" not in out and "[08/10]" not in out
    releases = [c for c in calls if c[0] == "release"]
    assert len(releases) == 0  # no candidate deployment in gates_only mode
    switches = [c for c in calls if c[0] == "switch"]
    assert switches[-1] == ("switch", "order-service:baseline")  # baseline restored at step 9
    for name in ("run.json", "baseline.json", "faulty_deploy.json", "diagnosis.json", "patches.json",
                 "choice.json", "summary.json"):
        assert (tmp / "runs" / "t_gates_only" / name).exists(), name
    meta = json.loads((tmp / "runs" / "t_gates_only" / "run.json").read_text(encoding="utf-8"))
    assert meta["outcome"] == "gates_only" and meta["ended_at"] and meta["gates_only"] is True
    # all candidates should have deployed=False
    results_rows, run_rows = evidence(tmp, "t_gates_only")
    assert len(results_rows) + len(run_rows) == 12  # 6 rows to results/ and 6 to runs/<id>/
    assert all(r["deployed"] is False for r in results_rows)
    assert len(results_rows) == 6
    assert s["gates_only"] is True


def test_failing_step_stops_with_the_real_error_and_restores_baseline(faked, monkeypatch):
    calls, _, tmp = faked
    from pipeline import detector
    monkeypatch.setattr(detector, "watch", lambda *a, **k: None)
    with pytest.raises(orchestrator.StepError, match=r"step 3 .* no incident within 60s"):
        orchestrator.run("F06", "rule", "scripted", run_id="t2")
    err = json.loads((tmp / "runs" / "t2" / "error.json").read_text(encoding="utf-8"))
    assert err["step"] == 3 and "no incident" in err["error"]
    assert calls[-1] == ("switch", "order-service:baseline") and evidence(tmp, "t2") == ([], [])
    meta = json.loads((tmp / "runs" / "t2" / "run.json").read_text(encoding="utf-8"))
    assert meta["outcome"] == "error" and "no incident" in meta["error"] and meta["ended_at"]


# --------------------------------------------------------------------------- summary wording (audit F-18)

def test_summary_status_words_only_recorded_outcomes():
    s = orchestrator.summary_status
    assert s({}) == ("no candidate deployed", "COMPLETED: no deployment")
    dep, final = s({"c1": {"outcome": "promoted", "rolled_back": False}})
    assert dep == "promoted (c1)" and final.startswith("PROMOTED") and "not verified" in final
    dep, final = s({"c1": {"outcome": "rolled_back", "rolled_back": True}})
    assert dep == "rolled back (c1)" and final.startswith("ROLLED BACK")
    dep, final = s({"c1": {"outcome": "invalid: observer_suspended"}})
    assert final.startswith("INVALID")
    dep, final = s({"c1": {"awaiting_review": True}})
    assert dep == "awaiting review (c1)" and final.startswith("PENDING")
    # deploy_each: both outcomes are reported; a rollback dominates the headline
    dep, final = s({"c1": {"outcome": "promoted"}, "c2": {"rolled_back": True}})
    assert dep == "promoted (c1); rolled back (c2)" and final.startswith("ROLLED BACK")
    words = " ".join(" ".join(s(r)) for r in ({}, {"c": {"outcome": "promoted"}}, {"c": {"rolled_back": True}}))
    assert not any(w in words.lower() for w in ("unsafe", "success", "safety arrest", "healthy"))


def test_summary_status_reports_unverified_outcomes_as_failures():
    s = orchestrator.summary_status
    dep, final = s({"c1": {"outcome": "promotion_unverified", "rolled_back": False}})
    assert "promotion NOT verified (c1)" in dep and final.startswith("FAILED")
    dep, final = s({"c1": {"outcome": "rollback_unverified", "rolled_back": True}})
    assert "rollback NOT verified (c1)" in dep and "rolled back (c1)" not in dep and final.startswith("FAILED")
    dep, final = s({"c1": {"outcome": "smoke_failed", "deployed": False}})
    assert final.startswith("NOT DEPLOYED")
    dep, final = s({"c1": {"outcome": "human_rejected", "awaiting_review": False}})
    assert "rejected by reviewer (c1)" in dep and final.startswith("REJECTED")


def test_restore_baseline_reports_failure_instead_of_claiming_health(monkeypatch):
    # P01 review fixup R4: restore_baseline asks is_baseline_running() (by image ID); the fake answers through it.
    from pipeline import deploy
    monkeypatch.setattr(deploy, "current_image", lambda: "order-service:faulty")
    monkeypatch.setattr(deploy, "is_baseline_running", lambda: False)
    def boom(*a, **k):
        raise RuntimeError("docker down")
    monkeypatch.setattr(deploy, "switch_to", boom)
    out = orchestrator._restore_baseline({}, lambda n, t: None)
    assert out.startswith("NOT RESTORED") and "RuntimeError" in out


def test_restore_baseline_reports_observed_health(monkeypatch):
    # P01 review fixup R4: restore_baseline asks is_baseline_running() (by image ID); the fake answers through it.
    from pipeline import deploy
    monkeypatch.setattr(deploy, "current_image", lambda: deploy.BASELINE_TAG)
    monkeypatch.setattr(deploy, "is_baseline_running", lambda: True)
    monkeypatch.setattr(deploy, "_health", lambda cfg: {"ok": True})
    assert "health check UP" in orchestrator._restore_baseline({}, lambda n, t: None)


# ====================================================================== P01 regression tests (P00 ledger)

def test_C3_interrupt_is_recorded_and_the_baseline_restored(faked, monkeypatch):
    calls, _, tmp = faked
    from pipeline import detector

    def ctrl_c(*a, **k):
        raise KeyboardInterrupt()

    monkeypatch.setattr(detector, "watch", ctrl_c)
    with pytest.raises(KeyboardInterrupt):
        orchestrator.run("F06", "rule", "scripted", run_id="t_int")
    err = json.loads((tmp / "runs" / "t_int" / "error.json").read_text(encoding="utf-8"))
    meta = json.loads((tmp / "runs" / "t_int" / "run.json").read_text(encoding="utf-8"))
    assert err["type"] == "interrupted" and err["step"] == 3
    assert meta["outcome"] == "interrupted" and meta["ended_at"]
    assert calls[-1] == ("switch", "order-service:baseline")     # best-effort restore of our faulty build


def test_C3_sigterm_becomes_keyboard_interrupt_on_posix(monkeypatch):
    monkeypatch.setattr(orchestrator, "_posix", lambda: True)
    before = signal.getsignal(signal.SIGTERM)
    with orchestrator.sigterm_as_interrupt():
        handler = signal.getsignal(signal.SIGTERM)
        with pytest.raises(KeyboardInterrupt, match="SIGTERM"):
            handler(signal.SIGTERM, None)
    assert signal.getsignal(signal.SIGTERM) == before


@pytest.mark.parametrize("bad", ["..\\x", "../x", "a/b", "C:\\x", ".hidden", "con", "a.", "-x", "x" * 130])
def test_C4_unsafe_run_ids_are_refused_before_anything_is_touched(faked, bad):
    calls, _, tmp = faked
    with pytest.raises(ValueError, match="invalid run id"):
        orchestrator.run("F06", "rule", "scripted", run_id=bad)
    assert calls == [] and not (tmp / "x").exists() and not (tmp / "runs").exists()


def test_C4_an_existing_run_directory_is_never_reused(faked):
    calls, _, tmp = faked
    (tmp / "runs" / "t1").mkdir(parents=True)
    (tmp / "runs" / "t1" / "run.json").write_text("earlier run", encoding="utf-8")
    with pytest.raises(ValueError, match="already exists"):
        orchestrator.run("F06", "rule", "scripted", run_id="t1")
    assert calls == [] and (tmp / "runs" / "t1" / "run.json").read_text(encoding="utf-8") == "earlier run"


@pytest.mark.parametrize("fault, samples", [("F99", None), ("f06", None), ("..\\F06", None), ("F06", 0), ("F06", -2)])
def test_C4_bad_fault_or_sample_count_is_refused_before_any_container_change(faked, fault, samples):
    calls, _, tmp = faked
    with pytest.raises(ValueError):
        orchestrator.run(fault, "rule", "scripted", run_id="t_bad", diag_samples=samples)
    assert calls == [] and not (tmp / "runs" / "t_bad").exists()


def test_C7_gates_only_baseline_failure_is_step_9_and_restores_once(faked, monkeypatch):
    calls, _, tmp = faked
    from pipeline import deploy
    attempts = []

    def failing_restore(cfg, repo=None):
        attempts.append(1)
        raise RuntimeError("docker down")

    monkeypatch.setattr(deploy, "restore_baseline", failing_restore)
    with pytest.raises(orchestrator.StepError) as ei:
        orchestrator.run("F06", "rule", "scripted", gates_only=True, run_id="t_c7")
    assert ei.value.step == 9 and len(attempts) == 1
    err = json.loads((tmp / "runs" / "t_c7" / "error.json").read_text(encoding="utf-8"))
    assert err["step"] == 9 and err["title"] == "BASELINE RESTORATION"
    meta = json.loads((tmp / "runs" / "t_c7" / "run.json").read_text(encoding="utf-8"))
    assert meta["outcome"] == "error" and "docker down" in meta["error"]
    assert len(evidence(tmp, "t_c7")[0]) == 6                   # rows of the evaluated candidates are kept


def test_D6_deploy_each_records_the_switch_back_to_the_faulty_build(faked):
    calls, _, tmp = faked
    orchestrator.run("F06", "rule", "scripted", deploy_each=True, run_id="t_d6")
    chosen = [e["candidate_id"] for e in json.loads((tmp / "runs" / "t_d6" / "choice.json").read_text())["chosen"]]
    rows = {r["candidate_id"]: r for r in evidence(tmp, "t_d6")[0]}
    promoted = [c for c in chosen if rows[c]["deploy_outcome"] == "promoted"]
    expected = {c for c in promoted if c != chosen[-1]}         # replaced by the faulty build for a later candidate
    assert expected, "the plan must promote a candidate that is followed by another"
    assert {c for c in chosen if rows[c]["superseded"]} == expected
    for c in expected:
        note = json.loads((tmp / "runs" / "t_d6" / c / "deploy.json").read_text(encoding="utf-8"))["superseded"]
        assert note["by_image"] == "order-service:faulty"
    assert all(rows[c]["superseded"] is None for c in rows if c not in chosen)


def test_D7_smoke_failure_is_recorded_in_the_evidence_row(faked, monkeypatch):
    calls, _, tmp = faked
    from pipeline import deploy
    monkeypatch.setattr(deploy, "release", lambda *a, **k: {
        "deployed": False, "awaiting_review": False, "rolled_back": None, "outcome": "smoke_failed",
        "reason": "smoke test failed before cutover", "recovery_s": None})
    orchestrator.run("F06", "rule", "scripted", run_id="t_d7")
    rows = evidence(tmp, "t_d7")[0]
    chosen = json.loads((tmp / "runs" / "t_d7" / "choice.json").read_text())["chosen"][0]["candidate_id"]
    by_id = {r["candidate_id"]: r for r in rows}
    assert by_id[chosen]["deploy_outcome"] == "smoke_failed" and by_id[chosen]["deployed"] is False
    assert {r["deploy_outcome"] for c, r in by_id.items() if c != chosen} == {"not_deployed"}


def test_E5_gates_only_rows_do_not_pretend_a_review_is_pending(faked, monkeypatch):
    calls, _, tmp = faked
    monkeypatch.setitem(GATE_PLAN, "correct", ("pass", "pass", "pass", "pass", WARN))     # an ESCALATE candidate
    orchestrator.run("F06", "rule", "scripted", gates_only=True, run_id="t_e5")
    rows = evidence(tmp, "t_e5")[0]
    assert any(r["decision"] == "ESCALATE" for r in rows)
    assert all(r["gates_only"] is True and r["deploy_outcome"] is None and r["awaiting_review"] is None
               for r in rows)


def test_E6_rows_of_a_run_are_written_all_or_nothing(faked, monkeypatch):
    calls, _, tmp = faked
    from pipeline import record
    original, n = record.build_row, []

    def third_row_invalid(**kw):
        row = original(**kw)
        n.append(1)
        return {**row, "decision": "MAYBE"} if len(n) == 3 else row

    monkeypatch.setattr(record, "build_row", third_row_invalid)
    with pytest.raises(orchestrator.StepError, match="refused"):
        orchestrator.run("F06", "rule", "scripted", run_id="t_e6")
    assert evidence(tmp, "t_e6") == ([], [])


@pytest.mark.parametrize("fault", ["F02", "F07", "F03"])
def test_PR1_faults_without_valid_detection_probes_fail_before_any_container_change(faked, fault):
    calls, _, tmp = faked
    with pytest.raises(ValueError, match="no valid detection probes configured"):
        orchestrator.run(fault, "rule", "scripted", run_id="t_pr1")
    assert calls == [] and not (tmp / "runs" / "t_pr1").exists()


def test_PR2_detection_probes_selected_by_fault_id_are_flagged(faked):
    calls, watch_kwargs, tmp = faked
    orchestrator.run("F06", "rule", "scripted", run_id="t_pr2")
    meta = json.loads((tmp / "runs" / "t_pr2" / "run.json").read_text(encoding="utf-8"))
    assert meta["detection_probes_selected_by_fault"] is True
    assert meta["detection_probes"] == ["order2-discount-at-threshold"]
    assert watch_kwargs[0]["annotations"]["detection_probes_selected_by_fault"] is True


@pytest.mark.parametrize("via", ["argument", "environment"])
def test_W2_data_dir_redirects_runs_and_evidence(faked, monkeypatch, via):
    calls, _, tmp = faked
    data = tmp / "elsewhere"
    if via == "argument":
        orchestrator.run("F06", "rule", "scripted", run_id="t_w2", data_dir=data)
    else:
        monkeypatch.setenv("AUTOIMMUNE_DATA_DIR", str(data))
        orchestrator.run("F06", "rule", "scripted", run_id="t_w2")
    assert (data / "runs" / "t_w2" / "run.json").is_file()
    results_rows, run_rows = evidence(tmp, "t_w2", root=data)
    assert len(results_rows) == len(run_rows) == 6
    assert not (tmp / "runs").exists() and not (tmp / "results").exists()


def test_G9_hit_flags_compare_normalised_paths(tmp_path):
    from pipeline.providers import Cause, Diagnosis
    (tmp_path / "faults" / "F06").mkdir(parents=True)
    (tmp_path / "faults" / "F06" / "fault.json").write_text(json.dumps(
        {"diagnosed_file": "app/src/main/java/com/autoimmune/orders/OrderService.java"}), encoding="utf-8")
    diag = Diagnosis(causes=[Cause(1, "app\\src\\main\\java\\com\\autoimmune\\orders\\OrderService.java", 3, "r", "e")],
                     provider_mode="live")
    assert orchestrator._hit_flags(diag, "F06", tmp_path) == (True, True)
    diag2 = Diagnosis(causes=[Cause(1, "./app/src/main/java/X.java", 3, "r", "e"),
                              Cause(2, "/app/src/main/java/com/autoimmune/orders/OrderService.java", 3, "r", "e")],
                      provider_mode="live")
    assert orchestrator._hit_flags(diag2, "F06", tmp_path) == (False, True)


def test_decide_receives_the_source_files_once_it_accepts_them(monkeypatch):
    seen = {}

    def new_decide(gates, diagnosis, meta, cfg, *, source_files=None):
        seen["source_files"] = source_files
        return "decision"

    monkeypatch.setattr(orchestrator, "decide", new_decide)
    assert orchestrator.decide_with_sources({}, None, {}, {}, {"app/A.java": "x"}) == "decision"
    assert seen["source_files"] == {"app/A.java"}
    monkeypatch.setattr(orchestrator, "decide", lambda gates, diagnosis, meta, cfg: "old")
    assert orchestrator.decide_with_sources({}, None, {}, {}, {"app/A.java": "x"}) == "old"


def _real_release_with_faked_docker(monkeypatch):
    """The real deploy.release(), with only its Docker-facing seams faked."""
    from pipeline import deploy
    monkeypatch.setattr(deploy, "release", REAL_RELEASE)
    state = {}

    def prepare(src, run_id, cfg, smoke=True):
        return {"run_id": run_id, "new_image": f"order-service:{run_id}", "new_image_id": f"id-{run_id}",
                "previous_image": "order-service:faulty", "previous_image_id": "order-service:faulty",
                "build_s": 1.0, "smoke": {"passed": True},
                "pre_cutover": {"image": "order-service:faulty", "image_id": "order-service:faulty", "role": "faulty",
                                "run_id": "x", "health": {"ok": False}}}

    def cutover(prep, cfg, role="candidate"):
        state["running"] = prep["new_image_id"]
        return {"cutover": True, "swap_started_at": "t", "swap_clock": 0.0, "swap_to_answer_s": 1.0, "answered": True}

    monkeypatch.setattr(deploy, "prepare", prepare)
    monkeypatch.setattr(deploy, "cutover", cutover)
    monkeypatch.setattr(deploy, "health_window", lambda cfg, probes=None, **k: {
        "passed": True, "checks": [{"ok": True}], "breach": None, "breach_clock": None})
    monkeypatch.setattr(deploy, "verify_running", lambda expected: expected == state.get("running"))


@pytest.mark.parametrize("answer, source, outcome, deployed", [
    ("reject", None, "human_rejected", False),
    ("approve", None, "awaiting_review", False),            # piped answer without --approval-source
    ("approve", "scripted_test", "promoted", True),
])
def test_TT9_escalate_approval_end_to_end(faked, monkeypatch, answer, source, outcome, deployed):
    calls, _, tmp = faked
    _real_release_with_faked_docker(monkeypatch)
    from pipeline import deploy
    monkeypatch.setattr(deploy, "_stdin_isatty", lambda: False, raising=False)     # the answer is piped
    for kind in ("correct", "overfitting", "slow"):
        monkeypatch.setitem(GATE_PLAN, kind, ("pass", "pass", "pass", "pass", WARN))       # all ESCALATE
    answers = iter([answer])
    orchestrator.run("F06", "rule", "scripted", run_id="t_tt9", input_fn=lambda prompt: next(answers),
                     approval_source=source)
    chosen = json.loads((tmp / "runs" / "t_tt9" / "choice.json").read_text())["chosen"][0]["candidate_id"]
    row = {r["candidate_id"]: r for r in evidence(tmp, "t_tt9")[0]}[chosen]
    approval = json.loads((tmp / "runs" / "t_tt9" / chosen / "approval.json").read_text(encoding="utf-8"))
    assert row["approval_answer"] == answer and row["deploy_outcome"] == outcome and row["deployed"] is deployed
    assert row["approval_source"] == (source or "stdin_noninteractive")
    assert row["awaiting_review"] is (outcome == "awaiting_review")
    assert approval["candidate_id"] == chosen and approval["patch_sha256"] == row["patch_sha256"]
    assert approval["policy_version"] == row["policy_version"]


# ====================================================================== P01 review fixups (R3, R4, R5, R9)

def _faulty_with_image_id(monkeypatch, image_id="sha256:faulty"):
    """The faulty build's image ID differs from its tag, as in real Docker."""
    from pipeline import deploy
    fake = deploy.deploy

    def faulty(src, run_id, cfg, smoke=True):
        return {**fake(src, run_id, cfg, smoke), "new_image_id": image_id}

    monkeypatch.setattr(deploy, "deploy", faulty)


def test_R3_deploy_each_switches_back_to_the_faulty_build_by_image_id_and_verifies_it(faked, monkeypatch):
    calls, _, tmp = faked
    _faulty_with_image_id(monkeypatch)
    orchestrator.run("F06", "rule", "scripted", deploy_each=True, run_id="t_r3")
    switches = [c for c in calls if c[0] == "switch"]
    assert ("switch", "sha256:faulty") in switches and ("switch", "order-service:faulty") not in switches
    rows = {r["candidate_id"]: r for r in evidence(tmp, "t_r3")[0]}
    superseded = [c for c, r in rows.items() if r["superseded"]]
    assert superseded
    for c in superseded:
        note = json.loads((tmp / "runs" / "t_r3" / c / "deploy.json").read_text(encoding="utf-8"))["superseded"]
        assert note["by_image_id"] == "sha256:faulty" and note["verified"] is True
        assert note["running_image_id"] == "sha256:faulty"


def test_R3_an_unverified_switch_back_stops_the_run_and_is_recorded(faked, monkeypatch):
    calls, _, tmp = faked
    from pipeline import deploy
    _faulty_with_image_id(monkeypatch)

    def wrong_switch(ref, cfg, healthy=True, **kw):
        calls.append(("switch", ref))
        return 1.0                                         # "succeeds", but something else keeps running

    monkeypatch.setattr(deploy, "switch_to", wrong_switch)
    with pytest.raises(orchestrator.StepError, match="step 7 .*not verified"):
        orchestrator.run("F06", "rule", "scripted", deploy_each=True, run_id="t_r3b")
    err = json.loads((tmp / "runs" / "t_r3b" / "error.json").read_text(encoding="utf-8"))
    assert err["step"] == 7 and "sha256:faulty" in err["error"]
    first = json.loads((tmp / "runs" / "t_r3b" / "choice.json").read_text())["chosen"][0]["candidate_id"]
    note = json.loads((tmp / "runs" / "t_r3b" / first / "deploy.json").read_text(encoding="utf-8")).get("superseded")
    assert note is None or note["verified"] is False


def test_R4_step_2_reuses_a_baseline_that_runs_by_image_id(faked, monkeypatch):
    calls, _, tmp = faked
    from pipeline import deploy, detector
    monkeypatch.setattr(deploy, "current_image", lambda: "sha256:base")          # restored BY ID earlier
    monkeypatch.setattr(deploy, "running_image_id", lambda container=deploy.APP_CONTAINER: "sha256:base")
    monkeypatch.setattr(deploy, "image_id", lambda ref: {"order-service:baseline": "sha256:base"}.get(ref, ref))
    monkeypatch.setattr(deploy, "_health", lambda cfg: {"ok": True})
    monkeypatch.setattr(deploy, "start_baseline", lambda *a, **k: calls.append(("start_baseline",)) or {"built": 1})
    monkeypatch.setattr(detector, "watch", lambda *a, **k: None)                  # stop at step 3
    with pytest.raises(orchestrator.StepError, match="step 3"):
        orchestrator.run("F06", "rule", "scripted", run_id="t_r4")
    assert ("start_baseline",) not in calls
    assert json.loads((tmp / "runs" / "t_r4" / "baseline.json").read_text(encoding="utf-8"))["already_running"] is True


@pytest.mark.parametrize("where", ["provenance", "header"])
@pytest.mark.parametrize("exc, outcome, etype", [(KeyboardInterrupt(), "interrupted", "interrupted"),
                                                 (RuntimeError("docker image inspect hung"), "error", "RuntimeError")])
def test_R5_failure_or_interrupt_before_step_1_is_recorded(faked, monkeypatch, where, exc, outcome, etype):
    calls, _, tmp = faked
    from pipeline import provenance, terminal

    def boom(*a, **k):
        raise exc

    if where == "provenance":
        monkeypatch.setattr(provenance, "collect", boom)
    else:
        monkeypatch.setattr(terminal, "print_header", boom)
    with pytest.raises((KeyboardInterrupt, orchestrator.StepError)):
        orchestrator.run("F06", "rule", "scripted", run_id="t_r5")
    err = json.loads((tmp / "runs" / "t_r5" / "error.json").read_text(encoding="utf-8"))
    meta = json.loads((tmp / "runs" / "t_r5" / "run.json").read_text(encoding="utf-8"))
    assert err["type"] == etype and meta["outcome"] == outcome and meta["ended_at"]
    assert meta["provenance"] is None and not [c for c in calls if c[0] == "deploy_faulty"]


def test_R9_decide_with_sources_reports_whether_it_passed_the_source_files(monkeypatch):
    seen = {}

    def wrapped(*args, **kwargs):                       # a wrapper that hides decide()'s real signature
        seen.update(kwargs)
        return "d"

    monkeypatch.setattr(orchestrator, "decide", wrapped)
    trace = {}
    assert orchestrator.decide_with_sources({}, None, {}, {}, {"app/A.java": "x"}, trace=trace) == "d"
    assert seen == {"source_files": {"app/A.java"}} and trace["source_files_passed"] is True
    monkeypatch.setattr(orchestrator, "decide", lambda gates, diagnosis, meta, cfg: "old")
    trace = {}
    assert orchestrator.decide_with_sources({}, None, {}, {}, {"app/A.java": "x"}, trace=trace) == "old"
    assert trace["source_files_passed"] is False


def test_R9_decision_json_and_run_json_record_whether_decide_received_the_source_files(faked):
    import inspect
    calls, _, tmp = faked
    orchestrator.run("F06", "rule", "scripted", gates_only=True, run_id="t_r9")
    accepts = "source_files" in inspect.signature(orchestrator.decide).parameters    # True once gates lands
    decisions = list((tmp / "runs" / "t_r9").glob("*/decision.json"))
    assert len(decisions) == 6
    for d in decisions:
        rec = json.loads(d.read_text(encoding="utf-8"))
        assert rec["source_files_passed"] is accepts and rec["source_files_count"] == 2   # X.java + OrderService.java
    meta = json.loads((tmp / "runs" / "t_r9" / "run.json").read_text(encoding="utf-8"))
    assert meta["decide_source_files_passed"] is accepts


def test_p01_integration_G2_diagnosed_file_missing_from_the_build_is_never_auto_applied(faked, monkeypatch):
    """P01 integration regression (gates G2 + runtime): the orchestrator passes the faulty build's source manifest
    to decide-v2, so a diagnosis naming a file the build does not contain can at most ESCALATE. Found when the two
    packages were merged: the fixture's fake build lacked the diagnosed file and every AUTO_APPLY became ESCALATE."""
    from pipeline import sandbox
    calls, _, tmp = faked

    def build_without_the_diagnosed_file(fault, diff, dest, repo=None):
        app = Path(dest) / "app"
        (app / "src/main/java").mkdir(parents=True)
        (app / "src/main/java/X.java").write_text("class X {}")
        (app / "marker").write_text("other")
        return app

    monkeypatch.setattr(sandbox, "prepare_patched_app", build_without_the_diagnosed_file)
    orchestrator.run("F06", "rule", "scripted", gates_only=True, run_id="t_g2_integration")
    decisions = [json.loads(d.read_text(encoding="utf-8"))
                 for d in (tmp / "runs" / "t_g2_integration").glob("*/decision.json")]
    assert len(decisions) == 6
    assert all(d["source_files_passed"] is True for d in decisions)
    assert not any(d["decision"] == "AUTO_APPLY" for d in decisions)
    escalated = [d for d in decisions if d["decision"] == "ESCALATE"]
    assert escalated and all(any("not a known production source file" in r for r in d["reasons"]) for d in escalated)


def test_p01_integration_GATES_R2_unknown_diff_size_sorts_last_and_never_breaks_selection():
    """P01 integration (gates review GATES-R2): a binary patch has diff_lines None. Selection must not crash on it
    and must never prefer it over a candidate whose size is known."""
    entries = [{"candidate_id": "b", "decision": "ESCALATE", "diff_lines": None},
               {"candidate_id": "a", "decision": "ESCALATE", "diff_lines": 7}]
    assert [e["candidate_id"] for e in orchestrator.choose(entries).chosen] == ["a"]
    only_unknown = [{"candidate_id": "b", "decision": "ESCALATE", "diff_lines": None}]
    assert [e["candidate_id"] for e in orchestrator.choose(only_unknown).chosen] == ["b"]


# ------------------------------------------------------------------ --experiment (a separately versioned method)

@pytest.fixture
def faked_exp(faked, monkeypatch):
    """faked, plus the shipped faults-v3 and stand-ins for its two measuring steps."""
    from pipeline import monitor, observe, sandbox
    calls, watch_kwargs, tmp = faked
    shutil.copytree(ROOT / "experiments" / "faults-v3", tmp / "experiments" / "faults-v3")
    seen = {"gates": [], "exercised": [], "obs": {"health": {"ok": True, "http": 200, "status": "UP"}, "probes": []}, "findings": [],
            "reproduction": {"status": "confirmed", "evidence": "1 of 3 target test(s) fail"}}
    monkeypatch.setattr(observe, "check", lambda cfg, probes, **k: dict(seen["obs"]))

    def measure(self):
        self.reference = {"order-total": {"ms": 5.0, "control_ms": 4.0}}
        return self.reference

    def exercise(self, image):
        seen["exercised"].append(image)
        return {"findings": list(seen["findings"]), "unmeasured": [], "loads": [], "leaks": [], "concurrency": []}
    monkeypatch.setattr(monitor.Monitor, "measure_reference", measure)
    monkeypatch.setattr(monitor.Monitor, "exercise", exercise)
    monkeypatch.setattr(sandbox, "reproduce_fault", lambda fault, **k: dict(seen["reproduction"]))
    plain = sandbox.run_gates
    monkeypatch.setattr(sandbox, "run_gates", lambda *a, **k: seen["gates"].append(k) or plain(*a, **k))
    return calls, watch_kwargs, tmp, seen


def test_an_experiment_run_is_label_free_versioned_and_kept_apart(faked_exp):
    calls, watch_kwargs, tmp, seen = faked_exp
    orchestrator.run("F06", "rule", "scripted", run_id="t_v2", experiment="faults-v3")
    root = tmp / "post_freeze" / "faults-v3"
    rows, own = evidence(tmp, "t_v2", root)
    assert rows and rows == own and evidence(tmp, "t_v2") == ([], [])                  # nothing in results/ or runs/
    meta = json.loads((root / "runs" / "t_v2" / "run.json").read_text(encoding="utf-8"))
    assert meta["experiment"]["name"] == "faults-v3" and meta["detection_probes_selected_by_fault"] is False
    assert (meta["observer_version"], meta["health_window_version"]) == ("observer-v4", "health-window-v4")
    [kw] = watch_kwargs
    assert len(kw["probes"]) == 8 and kw["observer_version"] == "observer-v4"
    assert kw["annotations"]["detection_probes_selected_by_fault"] is False
    kw["exercise"]()                                                                    # the faulty image, by ID
    assert seen["exercised"] == ["order-service:baseline", "order-service:faulty"]
    assert all(k["experiment"].name == "faults-v3" and k["reproduction"]["status"] == "confirmed" for k in seen["gates"])
    for name in ("reference.json", "reproduction.json"):
        assert (root / "runs" / "t_v2" / name).is_file()


def test_every_fault_of_an_experiment_is_watched_the_same_way(faked_exp):
    _, watch_kwargs, _, _ = faked_exp
    for fault in ("F03", "F08", "F09"):
        orchestrator.run(fault, "rule", "scripted", run_id=f"t_{fault.lower()}", experiment="faults-v3", gates_only=True)
    assert len({json.dumps(k["probes"]) for k in watch_kwargs}) == 1


@pytest.mark.parametrize("change, message", [
    ({"obs": {"health": {"ok": False, "http": 503, "status": "DOWN"}, "probes": []}}, "does not pass the experiment's probes"),
    ({"findings": [{"evidence": "open files grew by 40"}]}, "does not pass the active monitor: open files grew by 40"),
])
def test_a_baseline_that_fires_a_rule_stops_the_run_before_the_fault(faked_exp, change, message):
    calls, _, tmp, seen = faked_exp
    seen.update(change)
    with pytest.raises(RuntimeError, match=message):
        orchestrator.run("F08", "rule", "scripted", run_id="t_bad", experiment="faults-v3")
    assert not [c for c in calls if c[0] == "deploy_faulty"]


def test_an_experiment_never_writes_into_the_published_pilot(faked_exp):
    calls, _, tmp, _ = faked_exp
    with pytest.raises(orchestrator.RunArgumentError, match="published pilot"):
        orchestrator.run("F08", "rule", "scripted", run_id="t_no", experiment="faults-v3", data_dir=tmp)
    with pytest.raises(orchestrator.RunArgumentError, match="there is no experiments/"):
        orchestrator.run("F08", "rule", "scripted", run_id="t_no", experiment="faults-v9")
    assert calls == [] and not (tmp / "runs" / "t_no").exists()


def test_a_published_run_is_unchanged_by_experiments(faked):
    _, watch_kwargs, tmp = faked
    orchestrator.run("F06", "rule", "scripted", run_id="t_v1")
    meta = json.loads((tmp / "runs" / "t_v1" / "run.json").read_text(encoding="utf-8"))
    assert "experiment" not in meta and meta["detection_probes_selected_by_fault"] is True
    assert watch_kwargs[0]["exercise"] is None and watch_kwargs[0]["observer_version"] == observe.OBSERVER_VERSION


def test_one_folder_never_holds_the_runs_of_two_methods(faked_exp):
    _, _, tmp, _ = faked_exp
    orchestrator.run("F06", "rule", "scripted", run_id="t_one", experiment="faults-v3", gates_only=True)
    shared = tmp / "post_freeze" / "faults-v3"
    with pytest.raises(orchestrator.RunArgumentError, match="already holds a run made with faults-v3"):
        orchestrator.run("F06", "rule", "scripted", run_id="t_pilot", data_dir=shared, gates_only=True)
    spec = tmp / "experiments" / "faults-v3" / "experiment.yaml"
    spec = spec if spec.is_file() else orchestrator.REPO / "experiments" / "faults-v3" / "experiment.yaml"
    record_file = shared / "runs" / "t_one" / "run.json"
    meta = json.loads(record_file.read_text(encoding="utf-8"))
    meta["experiment"]["sha256"] = "0" * 64                                # as if the method had changed since
    record_file.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(orchestrator.RunArgumentError, match="00000000"):
        orchestrator.run("F06", "rule", "scripted", run_id="t_two", experiment="faults-v3", gates_only=True)
    assert sorted(p.name for p in (shared / "runs").iterdir()) == ["t_one"]


def test_a_run_without_an_incident_says_what_could_not_be_measured(faked_exp, monkeypatch):
    from pipeline import detector
    _, _, tmp, _ = faked_exp

    def quiet(seconds, *, run_id, runs_dir, signals=("order-lookup",), **k):
        (runs_dir / run_id / "detector.json").write_text(json.dumps(
            {"unmeasured": {signals[-1]: {"checks": 9, "of": 9, "reason": "the probe did not finish: timeout"}}}), encoding="utf-8")
    monkeypatch.setattr(detector, "watch", quiet)
    message = r"no incident within 240s; not measured: order-lookup in 9 of 9 checks \(the probe did not finish: timeout\)"
    with pytest.raises(orchestrator.StepError, match=message):
        orchestrator.run("F08", "rule", "scripted", run_id="t_blind", experiment="faults-v3")
    meta = json.loads((tmp / "post_freeze" / "faults-v3" / "runs" / "t_blind" / "run.json").read_text(encoding="utf-8"))
    assert meta["outcome"] == "error" and "not measured: order-lookup" in meta["error"]


def test_a_race_named_by_the_monitor_is_no_correct_diagnosis(faked_exp, monkeypatch):
    from pipeline import detector
    _, _, tmp, _ = faked_exp
    watch = detector.watch
    monkeypatch.setattr(detector, "watch", lambda *a, **k: {**watch(*a, **k), "rule": "concurrency_mismatch"})
    orchestrator.run("F08", "rule", "scripted", run_id="t_race", experiment="faults-v3", gates_only=True)
    diagnosis = json.loads((tmp / "post_freeze" / "faults-v3" / "runs" / "t_race" / "diagnosis.json").read_text(encoding="utf-8"))
    assert diagnosis["top1_hit"] is None and diagnosis["top3_hit"] is None and "named the faulty method" in diagnosis["hit_not_counted"]


def test_a_run_record_holds_no_folder_of_the_computer(faked):
    _, _, tmp = faked
    orchestrator.run("F06", "rule", "scripted", run_id="t_paths", gates_only=True)
    text = (tmp / "runs" / "t_paths" / "run.json").read_text(encoding="utf-8")
    assert str(Path.home()).replace("\\", "\\\\") not in text and str(tmp).replace("\\", "\\\\") not in text


def test_the_command_line_never_adds_to_the_published_pilot_by_default(monkeypatch, tmp_path):
    from argparse import Namespace

    from pipeline import __main__ as cli
    monkeypatch.delenv("AUTOIMMUNE_DATA_DIR", raising=False)
    root = orchestrator.REPO
    assert Path(cli._data_dir(Namespace(experiment=None, data_dir=None))) == root / "lab"
    assert Path(cli._data_dir(Namespace(experiment=None, data_dir="."))) == Path(".")
    assert Path(cli._data_dir(Namespace(experiment="faults-v3", data_dir=str(tmp_path)))) == tmp_path
    with pytest.raises(ValueError, match="hold the published pilot"):
        cli._data_dir(Namespace(experiment="faults-v3", data_dir=str(root)))


# ------------------------------------------------------------------ what a run hands on, and what it records

@pytest.fixture
def released_with(faked, monkeypatch):
    """The keyword arguments of every deploy.release call of the run."""
    from pipeline import deploy
    release, seen = deploy.release, []
    monkeypatch.setattr(deploy, "release", lambda *a, **k: seen.append(k) or release(*a, **k))
    return seen


def test_a_release_of_an_experiment_gets_its_monitor(faked_exp, released_with):
    from pipeline.monitor import Monitor
    orchestrator.run("F06", "rule", "scripted", run_id="t_monitor", experiment="faults-v3", deploy_each=True)
    assert len(released_with) == 3
    for given in released_with:
        assert isinstance(given["monitor"], Monitor) and given["monitor"].exp.name == "faults-v3"
        assert given["monitor"].reference == {"order-total": {"ms": 5.0, "control_ms": 4.0}}      # measured on the baseline


def test_a_release_of_a_published_run_gets_no_monitor(faked, released_with):
    orchestrator.run("F06", "rule", "scripted", run_id="t_no_monitor")
    assert [given["monitor"] for given in released_with] == [None]


def test_a_rejection_and_a_rollback_are_recorded_as_different_things(faked):
    _, _, tmp = faked
    orchestrator.run("F06", "rule", "scripted", deploy_each=True, run_id="t_rows")
    rows, _ = evidence(tmp, "t_rows")
    seen = {row["candidate_kind"]: tuple(row[k] for k in ("decision", "deployed", "rolled_back", "deploy_outcome")) for row in rows}
    rejected, promoted = ("REJECT", False, None, "not_deployed"), ("AUTO_APPLY", True, False, "promoted")
    assert seen == {"regressive": rejected, "ineffective": rejected, "insecure": rejected, "correct": promoted,
                    "overfitting": promoted, "slow": ("AUTO_APPLY", True, True, "rolled_back")}


@pytest.mark.parametrize("disagree, decision", [(True, "ESCALATE"), (False, "AUTO_APPLY")])
def test_the_diagnosis_samples_asked_for_are_taken_and_their_disagreement_escalates(faked, monkeypatch, disagree, decision):
    from pipeline.providers import Cause, Diagnosis
    _, _, tmp = faked
    provider, asked = orchestrator.get_provider, []
    service = "app/src/main/java/com/autoimmune/orders/OrderService.java"

    class Model:
        def __init__(self, **settings):
            asked.append(settings)

        def diagnose(self, incident, sources):
            return Diagnosis(causes=[Cause(1, service, 41, "r", "e")], provider_mode="live", model="m", samples_disagree=disagree,
                             attempts=[{"ok": True}] * 3)
    monkeypatch.setattr(orchestrator, "get_provider", lambda mode, **k: Model(**k) if mode == "live" else provider(mode, **k))
    orchestrator.run("F06", "live", "scripted", run_id="t_samples", diag_samples=3, gates_only=True)
    assert asked == [{"n_samples": 3, "sample_temperature": 0.7}]
    rows, _ = evidence(tmp, "t_samples")
    assert {(row["diag_samples"], row["samples_disagree"]) for row in rows} == {(3, disagree)}
    assert {row["decision"] for row in rows if row["candidate_kind"] == "correct"} == {decision}
