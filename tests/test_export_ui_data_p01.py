"""P01 regression tests for tools/export_ui_data.py (defects W1, X1-X7 and the export part of A5).

Each test builds a complete synthetic data root in tmp_path (results/, runs/, faults/, docs/) and points the
exporter at it, so nothing reads or writes results/, runs/ or cache/ of a real checkout.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from tools import export_ui_data as ex

GATES_PASS = {g: {"status": "pass", "seconds": 2.0} for g in ("V0", "V1", "V2", "V3")}


@pytest.mark.parametrize("outcome", ["unrecognized", []])
def test_unresolved_deploy_artifact_never_passes_timeline_stage(outcome):
    artifact = {"outcome": outcome, "new_image": "candidate:test"}
    rec = ex.deploy_without_row("run", "candidate", artifact, True, {}, {})
    assert (rec["outcome"], rec["deployed"]) == ("unknown", None)
    deployments = [{"candidate_id": "candidate", "deploy_outcome": rec["outcome"],
                    "deployed": rec["deployed"], "deploy": artifact, "rollback": None}]
    for supplied in (None, deployments):
        stages = ex.build_timeline_stages({}, None, None, [], artifact, None, deployments=supplied)
        by_id = {stage["id"]: stage for stage in stages}
        assert by_id["deployment"]["status"] == "unknown"
        assert by_id["recovery"]["status"] == "unknown"


def gates(*statuses):
    return {g: {"status": s, "seconds": 2.0 if s != "not_run" else 0.0}
            for g, s in zip(("V0", "V1", "V2", "V3"), statuses)}


def ev_row(run, cid, g, decision, ts, fault="F06", mode=("rule", "scripted"), **kw):
    r = {"run_id": run, "fault_id": fault, "candidate_id": cid, "decision": decision,
         "tier": {"AUTO_APPLY": "low", "ESCALATE": "medium", "REJECT": "high"}[decision], "timestamp": ts,
         "deployed": False, "rolled_back": None, "approval_source": None, "invalid": None, "recovery_s": None,
         "diag_mode": mode[0], "patch_mode": mode[1], "model": "m-7b" if mode[1] == "live" else None,
         "diff_lines": 2, "files_touched": ["app/src/main/java/A.java"], "reasons": ["r"],
         "new_findings": {"count": 0, "max_severity": None}, "candidate_kind": None, "apply_error": None}
    r.update({k.lower(): v for k, v in g.items()})
    r.update(kw)
    return r


def put(path: Path, doc) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8")


def candidate(run_dir: Path, cid: str, g: dict, decision: str, deploy=None, rollback=None, diff="--- a\n+++ b\n"):
    c = run_dir / cid
    put(c / "gates.json", {"gates": g, "passed_all": all(v["status"] == "pass" for v in g.values())})
    put(c / "decision.json", {"tier": "low" if decision == "AUTO_APPLY" else "high", "decision": decision,
                              "reasons": [f"reason for {decision}"]})
    put(c / "candidate.diff", diff)
    if deploy:
        put(c / "deploy.json", deploy)
    if rollback:
        put(c / "rollback.json", rollback)


@pytest.fixture
def root(tmp_path, monkeypatch):
    base = tmp_path / "data"
    runs = base / "runs"
    rows = []
    # 1. LLM run: one AUTO_APPLY patch, deployed and promoted, oracle label correct
    put(runs / "f06-live-a" / "run.json", {"fault_id": "F06", "diag_mode": "live", "patch_mode": "live",
                                           "outcome": "completed", "started_at": "20261108T193456Z",
                                           "provenance": {"llm_model": "m-7b"}})
    put(runs / "f06-live-a" / "diagnosis.json", {"provider_mode": "live", "causes": [{"file": "A.java", "line": 42}]})
    candidate(runs / "f06-live-a", "F06-live-1", GATES_PASS, "AUTO_APPLY",
              deploy={"outcome": "promoted", "new_image": "img:live1", "swap_started_at": "2026-11-08T19:40:01+00:00",
                      "health_window": {"passed": True, "window_s": 30}})
    rows.append(ev_row("f06-live-a", "F06-live-1", GATES_PASS, "AUTO_APPLY", "2026-11-08T19:41:00+00:00",
                       mode=("live", "live"), deployed=True, rolled_back=False, patch_sha256="1" * 64))
    # 2. scripted gates-only run (F02): AUTO_APPLY decided but nothing deployed
    put(runs / "f02-gates" / "run.json", {"fault_id": "F02", "diag_mode": "rule", "patch_mode": "scripted",
                                          "outcome": "gates_only", "gates_only": True,
                                          "started_at": "20261109T100000Z"})
    candidate(runs / "f02-gates", "F02-scripted-cccc0003", GATES_PASS, "AUTO_APPLY")
    rows.append(ev_row("f02-gates", "F02-scripted-cccc0003", GATES_PASS, "AUTO_APPLY", "2026-11-09T10:01:00+00:00",
                       fault="F02"))
    # 3. deploy-each run: aaaa rolled back first, bbbb promoted later
    put(runs / "f06-mixed" / "run.json", {"fault_id": "F06", "diag_mode": "rule", "patch_mode": "scripted",
                                          "outcome": "completed", "started_at": "20261111T172423Z"})
    candidate(runs / "f06-mixed", "F06-scripted-aaaa0001", GATES_PASS, "AUTO_APPLY",
              deploy={"outcome": "rolled_back", "new_image": "img:aaaa", "swap_started_at": "2026-11-11T17:30:00+00:00"},
              rollback={"rolled_back_image": "img:aaaa", "reason": "probe slow", "seconds_breach_to_healthy": 5.9,
                        "restored_image_verified": True})
    candidate(runs / "f06-mixed", "F06-scripted-bbbb0002", GATES_PASS, "AUTO_APPLY",
              deploy={"outcome": "promoted", "new_image": "img:bbbb", "swap_started_at": "2026-11-11T17:31:24+00:00"})
    rows += [ev_row("f06-mixed", "F06-scripted-aaaa0001", GATES_PASS, "AUTO_APPLY", "2026-11-11T17:32:00+00:00",
                    deployed=True, rolled_back=True, recovery_s=5.9, candidate_kind="slow"),
             ev_row("f06-mixed", "F06-scripted-bbbb0002", GATES_PASS, "AUTO_APPLY", "2026-11-11T17:33:00+00:00",
                    deployed=True, rolled_back=False)]
    # 4. LLM run: V0 pass, V1 fail -> REJECT; unlabelled
    put(runs / "f06-v1fail" / "run.json", {"fault_id": "F06", "diag_mode": "live", "patch_mode": "live",
                                           "outcome": "completed", "started_at": "20261110T014715Z"})
    g4 = gates("pass", "fail", "not_run", "not_run")
    candidate(runs / "f06-v1fail", "F06-live-1", g4, "REJECT")
    rows.append(ev_row("f06-v1fail", "F06-live-1", g4, "REJECT", "2026-11-10T01:50:00+00:00", mode=("live", "live"),
                       patch_sha256="2" * 64))
    # 5. crashed run (error.json, run.json never closed), 6. pre-S0 run (rows, no outcome), 7. empty run dir
    put(runs / "crashed" / "run.json", {"fault_id": "F06", "outcome": "running", "started_at": "20261107T110315Z"})
    put(runs / "crashed" / "error.json", {"step": 4, "type": "ProviderError", "message": "boom"})
    put(runs / "pre-s0" / "run.json", {"fault_id": "F06", "started_at": "20261020T100000Z"})
    candidate(runs / "pre-s0", "F06-scripted-dddd0004", gates("pass", "pass", "fail", "not_run"), "REJECT")
    rows.append(ev_row("pre-s0", "F06-scripted-dddd0004", gates("pass", "pass", "fail", "not_run"), "REJECT",
                       "2026-10-20T10:05:00+00:00"))
    (runs / "empty").mkdir(parents=True)
    (runs / "pytest-x").mkdir()
    put(base / "results" / "evidence.jsonl", "".join(json.dumps(r) + "\n" for r in rows))
    put(base / "results" / "oracle_report.jsonl", json.dumps(
        {"fault_id": "F06", "label": "correct", "occurrences": [{"run_id": "f06-live-a", "candidate_id": "F06-live-1"}]})
        + "\n")
    put(base / "faults" / "F06" / "fault.json", {"id": "F06", "category": "business_logic",
                                                 "description": "Discount threshold check changed."})
    put(base / "faults" / "F02" / "fault.json", {"id": "F02", "category": "api_contract",
                                                 "description": "Case-insensitive customer search regression."})
    slow = "slow diff\n"
    put(base / "faults" / "F06" / "candidates" / "slow.diff", slow)
    put(base / "faults" / "F06" / "candidates" / "labels.json",
        {"candidates": {"slow.diff": {"label": "slow", "staged": True, "label_source": "oracle-v1",
                                      "status": "oracle-v1"}}})
    put(base / "docs" / "audit" / "acceptance.json", {"as_of": "2099-01-01", "acceptance_checks": []})
    # the code root (REPO_ROOT) is a separate empty directory: nothing may be read from or written to it
    code_root = tmp_path / "code"
    (code_root / "results").mkdir(parents=True)
    monkeypatch.setattr(ex, "REPO_ROOT", code_root)
    return base


def export(base: Path, tmp: Path, **kw) -> dict:
    out = tmp / "snap.json"
    ex.export_all([out], evidence=base / "results" / "evidence.jsonl", runs_dir=base / "runs",
                  faults_dir=base / "faults", results_dir=base / "results",
                  acceptance_path=base / "docs" / "audit" / "acceptance.json", **kw)
    return json.loads(out.read_text(encoding="utf-8"))


def run_of(snap, run_id):
    return next(r for r in snap["runs"] if r["run_id"] == run_id)


# --------------------------------------------------------------------------- W1

def test_w1_main_with_out_writes_only_out(root, tmp_path):
    out = tmp_path / "scratch" / "snap.json"
    ex.main(["--out", str(out), "--evidence", str(root / "results" / "evidence.jsonl"),
             "--runs", str(root / "runs"), "--faults", str(root / "faults"), "--results", str(root / "results")])
    assert out.is_file()
    assert list((ex.REPO_ROOT / "results").iterdir()) == []                 # code root untouched
    assert not (root / "results" / "evidence_snapshot.json").exists()      # data root untouched


def test_w1_main_without_out_keeps_the_two_default_targets(root, monkeypatch, tmp_path):
    import shutil
    code = ex.REPO_ROOT
    for sub in ("results", "runs", "faults", "docs"):
        dst = code / sub
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(root / sub, dst)
    ex.main([])
    assert (code / "frontend" / "public" / "data" / "evidence_snapshot.json").is_file()
    assert (code / "results" / "evidence_snapshot.json").is_file()


# --------------------------------------------------------------------------- X1

def test_x1_fault_names_and_descriptions_come_from_fault_json(root, tmp_path):
    snap = export(root, tmp_path)
    r = run_of(snap, "f02-gates")
    assert r["fault_name"] == "F02 api contract"
    assert r["fault_description"] == "Case-insensitive customer search regression."
    assert r["fault_source"] == "faults/F02/fault.json"
    text = json.dumps(snap)
    for invented in ("item price precision", "order status transition", "tax calculation rounding",
                     "inventory stock check"):
        assert invented not in text


def test_v1_unresolved_fault_has_no_name_instead_of_the_word_unknown(root, tmp_path):
    # A run directory with no run.json, incident or evidence row (like runs/audit-verify-f03) names no fault.
    # The exporter wrote the placeholder "unknown" into fault_name, which the console's test V1 reads as an
    # unsourced fault name (the word also appears on the pages for other reasons). No fault means no name.
    snap = export(root, tmp_path)
    r = run_of(snap, "empty")
    assert r["fault_id"] is None
    assert r["fault_name"] is None
    assert r["fault_source"] is None
    assert r["headline"].startswith(ex.UNKNOWN + ", ")


# --------------------------------------------------------------------------- X2

def test_x2_case_studies_are_derived_from_artifacts_with_sources(root, tmp_path):
    snap = export(root, tmp_path)
    assert snap["case_studies"], "the promoted, oracle-correct LLM patch must be selected"
    for cs in snap["case_studies"]:
        assert "research_takeaway" not in cs
        assert cs["selection_rule"]
        for field, src in cs["sources"].items():
            assert not Path(src.split("#")[0]).is_absolute(), (field, src)
            assert (root / src.split("#")[0]).exists(), (field, src)
    cs = next(c for c in snap["case_studies"] if c["candidate_id"] == "F06-live-1")
    assert cs["run_id"] == "f06-live-a"
    assert cs["gates_result"] == "V0: pass (2.0s), V1: pass (2.0s), V2: pass (2.0s), V3: pass (2.0s)"
    assert cs["decision_result"].startswith("AUTO_APPLY (tier: low)")
    assert cs["health_result"] == "promoted"
    assert cs["oracle_ground_truth"] == "correct"


def test_x2_no_matching_artifacts_means_no_case_studies(tmp_path, monkeypatch):
    base = tmp_path / "empty-root"
    put(base / "results" / "evidence.jsonl", "")
    (base / "runs").mkdir()
    (base / "faults").mkdir()
    monkeypatch.setattr(ex, "REPO_ROOT", tmp_path / "code")
    snap = export(base, tmp_path)
    assert snap["case_studies"] == []


# --------------------------------------------------------------------------- X3

def test_x3_first_stops_and_gate_stats_are_cohort_separated(root, tmp_path):
    snap = export(root, tmp_path)
    by = snap["first_stop_by_cohort"]
    assert set(by) == {"scripted", "llm"}
    assert sum(by["scripted"].values()) == snap["metadata"]["scripted_units_count"]
    assert sum(by["llm"].values()) == snap["metadata"]["llm_units_count"]
    assert by["llm"] == {"V1": 1, "not stopped": 1}
    pooled = snap["first_stop_distribution_pooled"]
    for k in set(by["scripted"]) | set(by["llm"]):
        assert pooled[k] == by["scripted"].get(k, 0) + by["llm"].get(k, 0)
    assert set(snap["gate_stats_by_cohort"]) == {"scripted", "llm"}
    assert "gate_stats" not in snap


# --------------------------------------------------------------------------- X4

def test_x4_run_outcome_comes_from_the_run_artifacts_or_is_unknown(root, tmp_path):
    snap = export(root, tmp_path)
    assert run_of(snap, "crashed")["outcome"] == "error"
    assert "ProviderError" in run_of(snap, "crashed")["outcome_detail"]
    assert run_of(snap, "pre-s0")["outcome"] == "unknown"
    assert run_of(snap, "empty")["outcome"] == "unknown"
    assert run_of(snap, "f02-gates")["outcome"] == "gates_only"
    assert "finished" not in {r["outcome"] for r in snap["runs"]}


# --------------------------------------------------------------------------- X5

def test_x5_auto_applied_only_when_something_was_deployed(root, tmp_path):
    snap = export(root, tmp_path)
    gated = run_of(snap, "f02-gates")
    assert gated["plain_outcome"] != "Auto-applied" and "not deployed" in gated["plain_outcome"]
    assert run_of(snap, "f06-live-a")["plain_outcome"] == "Promoted"
    # P01-R9: the former loop looked for 'applied' in plain_outcome, which no value contains any more, so it
    # asserted nothing. Now: a run reads as deployed exactly when one of its candidates was deployed.
    deployed_words = ("Promoted", "Rolled back", "Deployed")
    seen = set()
    for r in snap["runs"]:
        says_deployed = r["plain_outcome"].startswith(deployed_words)
        assert says_deployed == any(c["deployed"] is True for c in r["candidates"]), r["run_id"]
        seen.add(says_deployed)
    assert seen == {True, False}


# --------------------------------------------------------------------------- X6

def test_x6_validation_stage_passes_only_if_a_candidate_passed_all_gates(root, tmp_path):
    snap = export(root, tmp_path)
    stage = {s["id"]: s for s in run_of(snap, "f06-v1fail")["timeline_stages"]}["validation"]
    assert stage["status"] == "fail"
    stage = {s["id"]: s for s in run_of(snap, "f06-live-a")["timeline_stages"]}["validation"]
    assert stage["status"] == "pass"
    assert ex.build_timeline_stages({}, None, None, [], None, None)[4]["status"] == "not_run"


# --------------------------------------------------------------------------- X7

def test_x7a_every_candidate_keeps_its_own_deploy_and_rollback(root, tmp_path):
    snap = export(root, tmp_path)
    r = run_of(snap, "f06-mixed")
    deps = {d["candidate_id"]: d for d in r["deployments"]}
    assert set(deps) == {"F06-scripted-aaaa0001", "F06-scripted-bbbb0002"}
    assert deps["F06-scripted-aaaa0001"]["rollback"]["rolled_back_image"] == "img:aaaa"
    assert deps["F06-scripted-bbbb0002"]["rollback"] is None
    # the run-level pair is one candidate's deployment, never a deploy of one patch with another's rollback
    assert r["deploy_artifact_candidate_id"] == "F06-scripted-bbbb0002"
    assert r["deploy_artifact"]["new_image"] == "img:bbbb" and r["rollback_artifact"] is None
    assert "1 promoted, 1 rolled back" in r["plain_outcome"]
    rec = {s["id"]: s for s in r["timeline_stages"]}["recovery"]
    assert "F06-scripted-aaaa0001" in rec["details"] and "F06-scripted-bbbb0002" in rec["details"]


def test_x7b_no_unsupported_significance_claims(root, tmp_path):
    snap = export(root, tmp_path)
    text = json.dumps(snap["research_questions"]).lower()
    for word in ("significantly", "significant", "eliminates", "~20-40s"):
        assert word not in text
    assert all(rq.get("source") for rq in snap["research_questions"])


def test_x7c_missing_acceptance_date_is_unknown(root, tmp_path):
    (root / "docs" / "audit" / "acceptance.json").unlink()
    snap = export(root, tmp_path)
    assert snap["metadata"]["acceptance_as_of"] == "unknown"


def test_x7d_git_failure_is_unknown_not_clean(monkeypatch):
    def boom(*a, **k):
        raise subprocess.CalledProcessError(128, "git")
    monkeypatch.setattr(ex.subprocess, "check_output", boom)
    info = ex.get_git_info()
    assert info["dirty"] is None and info["head"] == "unknown"


def test_x7e_unlabelled_candidates_get_no_oracle_note(root, tmp_path):
    snap = export(root, tmp_path)
    c = next(c for c in snap["candidates"] if c["run_id"] == "f06-v1fail")
    assert c["offline_oracle_label"] is None
    assert "Independent offline ground truth" not in (c["offline_oracle_note"] or "")
    lab = next(c for c in snap["candidates"] if c["run_id"] == "f06-live-a")
    assert lab["offline_oracle_label"] == "correct" and lab["offline_oracle_label_source"] == "results/oracle_report.jsonl"


# --------------------------------------------------------------------------- A5 (export part)

def test_a5_tables_come_from_the_current_evidence_not_stale_csvs(root, tmp_path):
    put(root / "results" / "deployments.csv", "cohort,run_id\nscripted,BOGUS-STALE-RUN\n")
    put(root / "results" / "first_stop.csv", "cohort,first_stop\nscripted,BOGUS\n")
    snap = export(root, tmp_path)
    assert "BOGUS" not in json.dumps(snap)
    assert sorted(d["run_id"] for d in snap["deployments"]) == ["f06-live-a", "f06-mixed", "f06-mixed"]
    assert snap["metadata"]["analyse_check"]["status"] == "STALE"


def _extension(root: Path, key: str, sha: str | None, inputs: dict | None = None) -> None:
    rel, _, version = ex.RESEARCH_EXTENSIONS[key]
    put(root / "results" / rel, {"analysis": key, "schema_version": version,
                                 "inputs": inputs if inputs is not None else {"evidence_sha256_12": sha}})


def test_a5_research_extension_built_from_other_evidence_is_not_mixed_in(root, tmp_path):
    _extension(root, "risk_estimation", "000000000000")
    snap = export(root, tmp_path)
    assert snap["risk_estimation"]["available"] is False
    assert "different evidence" in snap["risk_estimation"]["reason"]


def test_a5_research_extension_from_the_same_evidence_is_copied(root, tmp_path):
    sha = hashlib.sha256((root / "results" / "evidence.jsonl").read_bytes()).hexdigest()[:12]
    # P01-R4: the evidence hash alone is no longer enough; the exclusion manifest, oracle report and label hashes
    # recorded under inputs must match the snapshot's too (written here exactly as risk/cost write them).
    assert _inputs_of(root)["evidence_sha256_12"] == sha
    _extension(root, "validation_cost", None, _inputs_of(root))
    snap = export(root, tmp_path)
    assert snap["validation_cost"]["available"] is True


# --------------------------------------------------------------------------- determinism and schema

def test_export_is_deterministic_apart_from_the_export_time(root, tmp_path):
    a = export(root, tmp_path / "a")
    b = export(root, tmp_path / "b")
    a["metadata"].pop("exported_at")
    b["metadata"].pop("exported_at")
    assert a == b
    raw = (tmp_path / "a" / "snap.json").read_bytes()
    assert b"\r\n" not in raw


def test_snapshot_schema_version_is_bumped(root, tmp_path):
    snap = export(root, tmp_path)
    assert snap["schema_version"] == ex.SNAPSHOT_SCHEMA_VERSION == 2
    assert snap["metadata"]["analysis_version"]


def test_corrupt_run_artifacts_are_reported_not_fatal(root, tmp_path):
    put(root / "runs" / "f06-mixed" / "F06-scripted-bbbb0002" / "deploy.json", "{broken")
    snap = export(root, tmp_path)
    r = run_of(snap, "f06-mixed")
    assert any("deploy.json" in e for e in r["artifact_errors"])
    c = next(c for c in r["candidates"] if c["candidate_id"] == "F06-scripted-bbbb0002")
    assert c["deploy_outcome"] == "unknown"
    # P01-R1: its evidence row says deployed=True, so it stays deployed (outcome unknown), never 'not deployed'
    assert (c["deployed"], c["rolled_back"]) == (True, None)
    assert {d["candidate_id"]: d["deploy_outcome"] for d in r["deployments"]} == {
        "F06-scripted-aaaa0001": "rolled_back", "F06-scripted-bbbb0002": "unknown"}
    assert r["plain_outcome"] == "Deployed: 1 rolled back, 1 unknown"


# --------------------------------------------------------------------------- review fix-ups (P01-R1, R4, R8, R10)

def _append_rows(base: Path, rows: list[dict]) -> None:
    ev = base / "results" / "evidence.jsonl"
    put(ev, ev.read_text(encoding="utf-8") + "".join(json.dumps(r) + "\n" for r in rows))


def test_r1_a_deployed_row_without_deploy_json_is_never_shown_as_not_deployed(root, tmp_path):
    cid = "F06-scripted-eeee0005"
    put(root / "runs" / "dep-unknown" / "run.json", {"fault_id": "F06", "diag_mode": "rule", "patch_mode": "scripted",
                                                    "outcome": "completed", "started_at": "20261112T100000Z"})
    candidate(root / "runs" / "dep-unknown", cid, GATES_PASS, "AUTO_APPLY")          # no deploy.json
    _append_rows(root, [ev_row("dep-unknown", cid, GATES_PASS, "AUTO_APPLY", "2026-11-12T10:05:00+00:00",
                               deployed=True, rolled_back=False)])
    snap = export(root, tmp_path)
    r = run_of(snap, "dep-unknown")
    c = r["candidates"][0]
    assert (c["deployed"], c["rolled_back"], c["deploy_outcome"]) == (True, None, "unknown")
    assert c["first_stop"] == "deploy outcome unknown"
    assert [(d["candidate_id"], d["deploy_outcome"]) for d in r["deployments"]] == [(cid, "unknown")]
    assert r["plain_outcome"] == "Deployed: 1 unknown"
    st = {s["id"]: s for s in r["timeline_stages"]}
    assert st["deployment"]["status"] == "pass" and st["recovery"]["status"] == "unknown"
    assert "not deployed" not in r["plain_outcome"] and "No candidate deployed" not in st["deployment"]["details"]


def test_r1_candidates_without_evidence_rows_are_unknown_unless_an_artifact_settles_it(root, tmp_path):
    # interrupted run: an AUTO_APPLY candidate with no row and no deploy.json may have been swapped in
    put(root / "runs" / "interrupted" / "run.json", {"fault_id": "F06", "outcome": "running",
                                                    "started_at": "20261113T100000Z"})
    candidate(root / "runs" / "interrupted", "F06-scripted-ffff0006", GATES_PASS, "AUTO_APPLY")
    candidate(root / "runs" / "interrupted", "F06-scripted-ffff0007", gates("pass", "fail", "not_run", "not_run"),
              "REJECT")
    # gates-only run: run.json says nothing was deployed
    put(root / "runs" / "gates-only-norow" / "run.json", {"fault_id": "F06", "outcome": None, "gates_only": True,
                                                         "started_at": "20261023T141305Z"})
    candidate(root / "runs" / "gates-only-norow", "F06-scripted-ffff0008", GATES_PASS, "AUTO_APPLY")
    snap = export(root, tmp_path)
    cands = {c["candidate_id"]: c for c in snap["candidates"] if c["run_id"] in ("interrupted", "gates-only-norow")}
    unknown = cands["F06-scripted-ffff0006"]
    assert (unknown["deployed"], unknown["rolled_back"], unknown["deploy_outcome"]) == (None, None, "unknown")
    rejected = cands["F06-scripted-ffff0007"]
    assert (rejected["deployed"], rejected["deploy_outcome"]) == (False, "not_deployed")
    assert "REJECT" in rejected["deploy_outcome_source"]
    gated = cands["F06-scripted-ffff0008"]
    assert (gated["deployed"], gated["deploy_outcome"]) == (False, "not_deployed")
    assert gated["deploy_outcome_source"] == "runs/gates-only-norow/run.json (gates_only)"
    r = run_of(snap, "interrupted")
    assert r["plain_outcome"] == "AUTO_APPLY decided, deployment not recorded (unknown)"
    st = {s["id"]: s for s in r["timeline_stages"]}
    assert st["deployment"]["status"] == "unknown" and st["recovery"]["status"] == "unknown"
    assert run_of(snap, "gates-only-norow")["plain_outcome"] == "AUTO_APPLY decided, not deployed (gates-only run)"


def _inputs_of(base: Path) -> dict:
    return ex.snapshot_inputs(base / "results" / "evidence.jsonl", base / "results" / "oracle_report.jsonl",
                              base / "config" / "analysis_exclusions.json", base / "faults")


def test_r4_extension_is_unavailable_when_the_snapshot_evidence_hash_is_unknown(root, tmp_path):
    _extension(root, "risk_estimation", "000000000000")
    out = ex.load_research_extension(root / "results", "risk_estimation", {**_inputs_of(root),
                                                                           "evidence_sha256_12": None}, root)
    assert out["available"] is False and "cannot be verified" in out["reason"]
    assert ex.load_research_extension(root / "results", "risk_estimation")["available"] is False
    # a bare evidence hash (the earlier API) is not enough to verify the other inputs
    out = ex.load_research_extension(root / "results", "risk_estimation", "000000000000", root)
    assert out["available"] is False and "cannot be verified" in out["reason"]
    # and an export whose evidence file is missing carries no extension at all
    (root / "results" / "evidence.jsonl").unlink()
    snap = export(root, tmp_path)
    assert snap["risk_estimation"]["available"] is False and "cannot be verified" in snap["risk_estimation"]["reason"]


def test_r4_extension_built_with_other_exclusions_or_oracle_or_labels_is_not_mixed_in(root, tmp_path):
    good = _inputs_of(root)
    for field in ("exclusions_sha256_12", "oracle_report_sha256_12", "labels_sha256_12"):
        _extension(root, "risk_estimation", None, {**good, field: "OTHER0000000"})
        snap = export(root, tmp_path / field)
        assert snap["risk_estimation"]["available"] is False, field
        assert field in snap["risk_estimation"]["reason"]
    missing = dict(good)
    missing.pop("oracle_report_sha256_12")
    _extension(root, "risk_estimation", None, missing)
    snap = export(root, tmp_path / "missing")
    assert snap["risk_estimation"]["available"] is False and "does not record" in snap["risk_estimation"]["reason"]
    assert snap["metadata"]["data_sources"]["oracle_report_sha256_12"] == good["oracle_report_sha256_12"]


def test_r8_main_with_only_evidence_reads_that_data_root(root, tmp_path):
    code_root = ex.REPO_ROOT
    put(code_root / "docs" / "audit" / "acceptance.json", {"as_of": "1999-01-01"})   # must NOT be read
    put(code_root / "faults" / "F06" / "fault.json", {"id": "F06", "category": "WRONG_ROOT"})
    out = tmp_path / "x" / "snap.json"
    assert ex.main(["--evidence", str(root / "results" / "evidence.jsonl"), "--out", str(out)]) == 0
    snap = json.loads(out.read_text(encoding="utf-8"))
    assert snap["metadata"]["acceptance_as_of"] == "2099-01-01"
    assert run_of(snap, "f06-live-a")["fault_name"] == "F06 business logic"
    assert {r["run_id"] for r in snap["runs"]} >= {"f06-live-a", "f06-mixed"}
    assert sorted(p.name for p in (code_root / "results").iterdir()) == []
    # without --out the snapshot goes to the data root's two default targets, never into this checkout
    assert ex.main(["--evidence", str(root / "results" / "evidence.jsonl")]) == 0
    assert (root / "results" / "evidence_snapshot.json").is_file()
    assert (root / "frontend" / "public" / "data" / "evidence_snapshot.json").is_file()
    assert not (code_root / "frontend").exists() and sorted(p.name for p in (code_root / "results").iterdir()) == []


def test_r10_case_study_provider_names_the_artifact_it_was_read_from(root, tmp_path):
    snap = export(root, tmp_path)
    cases = {c["id"]: c for c in snap["case_studies"]}
    live = cases["llm-auto-applied-correct"]
    # P01 follow-up (EVIDENCE-CONTRACT-6): the evidence row is the first source of the model, not run provenance
    assert (live["provider"], live["sources"]["provider"]) == ("m-7b", "results/evidence.jsonl")
    rb = cases["health-window-rollback"]
    assert (rb["provider"], rb["sources"]["provider"]) == ("scripted (slow)", "results/evidence.jsonl")
    c = next(c for c in snap["candidates"] if c["run_id"] == "f06-live-a")
    assert c["model_source"] == "results/evidence.jsonl"


def test_p01_followup_EVIDENCE_CONTRACT_6_llm_model_of_a_scripted_run_is_not_a_candidate_model(root, tmp_path):
    """provenance.llm_model is the LLM_MODEL environment variable, recorded whatever the modes are. A rule/scripted
    run must not give its candidates a model; an LLM run still falls back to it when nothing else records one."""
    run_json = root / "runs" / "f06-mixed" / "run.json"
    doc = json.loads(run_json.read_text(encoding="utf-8"))
    doc["provenance"] = {"llm_model": "m-7b"}
    put(run_json, doc)
    snap = export(root, tmp_path)
    scripted = [c for c in snap["candidates"] if c["run_id"] == "f06-mixed"]
    assert scripted and all(c["model"] is None for c in scripted)


def test_p01_integration_EVIDENCE_CONTRACT_6_a_hand_built_patch_is_never_given_a_model_as_provider(root, tmp_path):
    """provenance records LLM_MODEL whatever the run's modes are. A rule/scripted run started in a shell where the
    variable is set must not turn its hand-built candidates into a model's work in the derived case studies."""
    run_json = root / "runs" / "f06-mixed" / "run.json"
    doc = json.loads(run_json.read_text(encoding="utf-8"))
    doc["provenance"] = {"llm_model": "m-7b"}
    put(run_json, doc)
    snap = export(root, tmp_path)
    rb = {c["id"]: c for c in snap["case_studies"]}["health-window-rollback"]
    assert rb["candidate_id"].startswith("F06-scripted-")
    assert (rb["provider"], rb["sources"]["provider"]) == ("scripted (slow)", "results/evidence.jsonl")
    assert "m-7b" not in json.dumps(rb)
    # the AI-written case keeps its model
    assert {c["id"]: c for c in snap["case_studies"]}["llm-auto-applied-correct"]["provider"] == "m-7b"


def test_the_median_of_an_even_count_is_the_mean_of_the_two_middle_values():
    units = [{"v0": {"status": "pass", "seconds": s}} for s in (1.0, 2.0, 4.0, 9.0)]
    assert ex._gate_stats(units)["V0"]["median_seconds"] == 3.0
