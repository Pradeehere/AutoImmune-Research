"""P01 follow-up (owner decision 2026-11-20, audit finding W3): a run whose deploy outcomes are not trusted.

Exclusion manifest schema 2 adds `deploy_outcome_unknown_runs`: the run's gate results and decisions stay in the
analysis, its deployed rows are reported with deploy outcome "unknown" (never as a rollback or promotion), and the
evidence file is never modified. Every analysis reader must apply the same rule.

Every test builds its own data root in tmp_path; nothing reads results/, runs/ or cache/ of any checkout.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
from pathlib import Path

import pytest

import analyse

RUN_BAD = "f06-contaminated"
RUN_OK = "f06-clean"


def row(cid, run, decision="AUTO_APPLY", deployed=False, rolled_back=None, kind="correct",
        ts="2026-10-19T10:00:00+00:00", **kw):
    r = {"run_id": run, "fault_id": "F99", "candidate_id": cid, "decision": decision, "tier": "low",
         "timestamp": ts, "deployed": deployed, "rolled_back": rolled_back, "approval_source": None,
         "invalid": None, "recovery_s": 5.5 if rolled_back else None, "patch_mode": "scripted", "diag_mode": "rule",
         "candidate_kind": kind}
    r.update({g: {"status": "pass", "seconds": 1.0} for g in ("v0", "v1", "v2", "v3")})
    r.update(kw)
    return r


ROWS = [
    # contaminated run: two deployed rows recorded as rolled back, one REJECT never deployed
    row("F99-scripted-aaaa0001", RUN_BAD, deployed=True, rolled_back=True, kind="correct"),
    row("F99-scripted-aaaa0002", RUN_BAD, deployed=True, rolled_back=True, kind="overfitting"),
    row("F99-scripted-aaaa0003", RUN_BAD, decision="REJECT", kind="regressive",
        v2={"status": "fail", "seconds": 1.0}),
    # clean run of another fault: one recorded rollback that must stay a rollback
    row("F98-scripted-bbbb0001", RUN_OK, deployed=True, rolled_back=True, kind="slow", fault_id="F98",
        ts="2026-10-20T10:00:00+00:00"),
]


def manifest(schema=2, overrides=True, **extra):
    m = {"schema_version": schema, "excluded_runs": []}
    if overrides:
        m["deploy_outcome_unknown_runs"] = [{"run_id": RUN_BAD, "classification": "contaminated_health_window",
                                             "reason": "A concurrent run replaced the container."}]
    m.update(extra)
    return m


def make_root(base: Path, man: dict | None) -> Path:
    for f in ("F99", "F98"):
        cand = base / "faults" / f / "candidates"
        cand.mkdir(parents=True)
        (cand / "labels.json").write_bytes(json.dumps({"candidates": {}}).encode())
    (base / "results").mkdir(parents=True)
    (base / "results" / "evidence.jsonl").write_bytes("".join(json.dumps(r) + "\n" for r in ROWS).encode())
    (base / "runs").mkdir()
    for r in ROWS:      # minimal run artifacts: the exporter lists candidates from runs/<run>/<candidate>/
        rd = base / "runs" / r["run_id"]
        (rd / r["candidate_id"]).mkdir(parents=True, exist_ok=True)
        (rd / "run.json").write_text(json.dumps({"fault_id": r["fault_id"], "diag_mode": "rule",
                                                 "patch_mode": "scripted", "outcome": "completed"}), encoding="utf-8")
        (rd / r["candidate_id"] / "decision.json").write_text(json.dumps({"decision": r["decision"], "tier": "low",
                                                                          "reasons": []}), encoding="utf-8")
        (rd / r["candidate_id"] / "gates.json").write_text(json.dumps({"gates": {
            g: r[g.lower()] for g in ("V0", "V1", "V2", "V3")}}), encoding="utf-8")
    (base / "config").mkdir()
    if man is not None:
        (base / "config" / "analysis_exclusions.json").write_text(json.dumps(man), encoding="utf-8")
    return base


def table(files, name):
    return list(csv.DictReader(io.StringIO(files[name])))


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


# --------------------------------------------------------------------------- loader

def test_schema_2_section_is_loaded_and_schema_1_with_it_is_refused(tmp_path):
    root = make_root(tmp_path / "a", manifest())
    ev = root / "results" / "evidence.jsonl"
    assert set(analyse.load_deploy_overrides(ev)) == {RUN_BAD}
    assert analyse.load_analysis_exclusions(ev) == {}
    bad = make_root(tmp_path / "b", manifest(schema=1))
    with pytest.raises(ValueError, match="schema_version 2"):
        analyse.load_deploy_overrides(bad / "results" / "evidence.jsonl")
    worse = make_root(tmp_path / "c", manifest(schema=3))
    with pytest.raises(ValueError, match="Unsupported"):
        analyse.load_analysis_exclusions(worse / "results" / "evidence.jsonl")


def test_an_entry_without_reason_is_refused(tmp_path):
    m = manifest()
    del m["deploy_outcome_unknown_runs"][0]["reason"]
    root = make_root(tmp_path, m)
    with pytest.raises(ValueError, match="deploy_outcome_unknown_runs"):
        analyse.load_deploy_overrides(root / "results" / "evidence.jsonl")


def test_only_deployed_rows_of_the_run_are_marked_and_the_file_is_untouched(tmp_path):
    root = make_root(tmp_path, manifest())
    ev = root / "results" / "evidence.jsonl"
    before = sha(ev)
    rows = analyse.load_analysis_rows(ev)
    marked = {r["candidate_id"] for r in rows if r.get(analyse.DEPLOY_OVERRIDE_KEY)}
    assert marked == {"F99-scripted-aaaa0001", "F99-scripted-aaaa0002"}
    assert sha(ev) == before
    raw = analyse.load_rows(ev)
    assert not any(analyse.DEPLOY_OVERRIDE_KEY in r for r in raw), "load_rows stays the raw file"


def test_a_marked_row_is_deployed_with_outcome_unknown_and_never_a_rollback(tmp_path):
    root = make_root(tmp_path, manifest())
    r = next(r for r in analyse.load_analysis_rows(root / "results" / "evidence.jsonl")
             if r["candidate_id"] == "F99-scripted-aaaa0001")
    rec = analyse.deploy_record(r, root / "runs")
    assert (rec["outcome"], rec["deployed"], rec["rolled_back"]) == ("unknown", True, None)
    assert rec["rollback_verified"] is None and "not trusted" in rec["source"]
    assert analyse.row_rolled_back(r) is False
    assert analyse.first_stop(r, deploy_outcome=rec["outcome"]) == "deploy outcome unknown"


# --------------------------------------------------------------------------- analyse.py

def test_analyse_keeps_gates_and_decisions_but_not_the_rollbacks(tmp_path):
    with_m = make_root(tmp_path / "with", manifest())
    without = make_root(tmp_path / "without", manifest(overrides=False))
    fa, report = analyse.analyse(with_m / "results" / "evidence.jsonl", with_m / "faults", with_m / "runs")
    fb, _ = analyse.analyse(without / "results" / "evidence.jsonl", without / "faults", without / "runs")
    # gate and decision tables are identical
    for name in ("decisions_by_fault.csv", "gate_incremental.csv"):
        assert fa[name] == fb[name], name
    # rollbacks: only the clean run's staged rollback remains
    assert [(r["run_id"], r["kind"]) for r in table(fa, "rollbacks.csv")] == [(RUN_OK, "staged")]
    assert len(table(fb, "rollbacks.csv")) == 3
    dep = {r["candidate_id"]: r for r in table(fa, "deployments.csv")}
    assert dep["F99-scripted-aaaa0001"]["outcome"] == "unknown" and dep["F99-scripted-aaaa0001"]["recovery_s"] == ""
    stops = {r["candidate_id"]: r["first_stop"] for r in table(fa, "first_stop.csv")}
    assert stops["F99-scripted-aaaa0001"] == "deploy outcome unknown"
    assert stops["F99-scripted-aaaa0003"] == "V2"
    assert f"`{RUN_BAD}` (contaminated_health_window; 2 deployed rows)" in report


# --------------------------------------------------------------------------- every other reader

def test_risk_cost_reproduction_and_export_apply_the_same_rule(tmp_path):
    root = make_root(tmp_path, manifest())
    ev = root / "results" / "evidence.jsonl"
    before = sha(ev)

    from tools import reproduce_research as rr
    rows = analyse.load_analysis_rows(ev)
    units = analyse.research_units(analyse.units_of(rows, set()))
    files = rr.research_csvs(units, {}, {}, runs_dir=root / "runs")
    fl = {(r["fault_id"], r["cohort"]): r for r in csv.DictReader(io.StringIO(files["fault_level_results.csv"]))}
    assert fl[("F99", "scripted")]["first_stop_rollback"] == "0"
    assert fl[("F99", "scripted")]["first_stop_deploy_unknown"] == "2"
    assert fl[("F98", "scripted")]["first_stop_rollback"] == "1"

    from tools import make_dashboard
    data = make_dashboard.build_dashboard_data(root, ev, root / "results", root / "docs")
    assert json.dumps(data).count(RUN_BAD) >= 1   # the run is still present (gates, decisions)

    from tools import export_ui_data as ex
    out = tmp_path / "snap.json"
    ex.export_all([out], evidence=ev, runs_dir=root / "runs", faults_dir=root / "faults",
                  results_dir=root / "results", acceptance_path=root / "missing.json")
    snap = json.loads(out.read_text(encoding="utf-8"))
    cands = {c["candidate_id"]: c for c in snap["candidates"]}
    assert cands["F99-scripted-aaaa0001"]["deploy_outcome"] == "unknown"
    assert cands["F98-scripted-bbbb0001"]["deploy_outcome"] == "rolled_back"
    assert sha(ev) == before
