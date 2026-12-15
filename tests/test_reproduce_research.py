"""tools/reproduce_research.py (RESEARCH-TOOLS-2/5/6/7). A fabricated repository in tmp_path; analyse.main and the
dashboard are stubbed where a test only needs the control flow, so nothing outside tmp_path is read or written."""
import csv
import json
from pathlib import Path

import pytest

import analyse
from tools import make_dashboard
from tools import reproduce_research as rr


def row(cid, run, gates=("pass",) * 4, decision="AUTO_APPLY", patch_mode="scripted", diag_mode="rule", **kw):
    r = {"run_id": run, "fault_id": "F06", "candidate_id": cid, "decision": decision, "tier": "low",
         "timestamp": f"2026-11-01T10:00:0{len(run) % 10}+00:00", "deployed": False, "rolled_back": None,
         "approval_source": None, "invalid": None, "recovery_s": None, "patch_mode": patch_mode,
         "diag_mode": diag_mode, "model": None, "reasons": ["r"], "candidate_kind": None, "apply_error": None,
         "top1_hit": None, "top3_hit": None}
    r.update({g: {"status": s, "seconds": 1.0} for g, s in zip(("v0", "v1", "v2", "v3"), gates)})
    r.update(kw)
    return r


ROWS = [
    row("F06-scripted-aaaa0001", "s1", candidate_kind="correct"),
    row("F06-scripted-aaaa0002", "s1", gates=("pass", "fail", "not_run", "not_run"), decision="REJECT"),
    row("F06-live-1", "l1", patch_mode="live", diag_mode="live", model="m", deployed=True, rolled_back=True),
]


@pytest.fixture
def repo(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    (repo / "results").mkdir(parents=True)
    (repo / "results" / "evidence.jsonl").write_text("".join(json.dumps(r) + "\n" for r in ROWS), encoding="utf-8")
    (repo / "results" / "oracle_report.jsonl").write_text(json.dumps(
        {"fault_id": "F06", "label": "correct", "occurrences": [{"run_id": "l1", "candidate_id": "F06-live-1"}]})
        + "\n", encoding="utf-8")
    (repo / "config").mkdir()
    (repo / "config" / "analysis_exclusions.json").write_text(json.dumps({"schema_version": 1, "excluded_runs": []}),
                                                              encoding="utf-8")
    (repo / "faults").mkdir()
    (repo / "docs" / "research").mkdir(parents=True)
    monkeypatch.setattr(rr, "REPO", repo)
    return repo


@pytest.fixture
def stubs(monkeypatch):
    calls = {"analyse": [], "dashboard": []}

    def fake_main(*a, **kw):
        calls["analyse"].append(kw)
        return 0

    monkeypatch.setattr(analyse, "main", fake_main)
    monkeypatch.setattr(make_dashboard, "generate_dashboard", lambda *a, **kw: calls["dashboard"].append(a))
    return calls


def snapshot(root: Path) -> dict:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def test_summary_prints_only_computed_values(repo, stubs, capsys):
    """RESEARCH-TOOLS-2: no hard-coded unit counts, McNemar figures or 'Verified Correct' lines."""
    assert rr.run_reproduction(check_only=False) == 0
    out = capsys.readouterr().out
    for invented in ("0/53", "9.0909", "0.002569", "47 scripted, 53 live", "All artifacts verified"):
        assert invented not in out, invented
    assert "scripted: 2 units" in out and "llm: 1 units" in out
    assert "oracle label 'correct': 1 of 1 labelled" in out
    assert "results/evidence.jsonl sha256 " in out          # every summary value names its source


def test_check_mode_writes_nothing(repo, stubs):
    """RESEARCH-TOOLS-5: --check verifies and never regenerates the dashboard or the research CSVs."""
    before = snapshot(repo)
    rr.run_reproduction(check_only=True)
    assert stubs["dashboard"] == []
    assert snapshot(repo) == before
    assert all(kw.get("check") is True for kw in stubs["analyse"])


def test_check_mode_reports_stale_research_csvs(repo, stubs, capsys):
    assert rr.run_reproduction(check_only=False) == 0
    assert rr.run_reproduction(check_only=True) == 0
    (repo / "docs" / "research" / "final_results.csv").write_text("tampered\n", encoding="utf-8")
    assert rr.run_reproduction(check_only=True) == 1
    assert "final_results.csv" in capsys.readouterr().out


def test_fault_level_csv_counts_rollbacks_instead_of_not_stopped(repo):
    """RESEARCH-TOOLS-6: a deployed-then-rolled-back unit is a rollback, not 'survived_not_stopped'."""
    units = analyse.units_of(ROWS)
    rr.regenerate_research_csvs(units, {}, {})
    rows = list(csv.DictReader((repo / "docs" / "research" / "fault_level_results.csv").open(encoding="utf-8")))
    llm = next(r for r in rows if r["cohort"] == "llm")
    assert llm["survived_not_stopped"] == "0"
    assert llm["first_stop_rollback"] == "1"
    for r in rows:      # every unit is in exactly one first-stop column
        stops = sum(int(v) for k, v in r.items() if k.startswith("first_stop_") or k == "survived_not_stopped")
        assert stops == int(r["n_units"]), r


def test_policy_comparison_reports_nesting_not_a_mcnemar_p_value(repo):
    """RESEARCH-TOOLS-7: B3 auto-applies a subset of B2, B2 of B1, by construction; McNemar adds no evidence."""
    units = analyse.units_of(ROWS)
    rr.regenerate_research_csvs(units, {}, {})
    rows = list(csv.DictReader((repo / "docs" / "research" / "policy_comparison.csv").open(encoding="utf-8")))
    assert rows and not any(k in rows[0] for k in ("p_value", "mcnemar_chi2", "significant_p05"))
    for r in rows:
        assert r["n01"] == "0" and r["nested"] == "True"
        assert "not a safety test" in r["note"]


def _fault_rows(text: str) -> dict:
    return {r["cohort"]: r for r in csv.DictReader(text.splitlines())}


def test_p01_integration_FAIL_OPEN_1_promoted_units_do_not_vanish_from_the_fault_table(repo):
    """P01 integration (cross-package review FAIL-OPEN-1): analyse-v2 resolves a legacy promotion only from
    runs/<run>/<candidate>/deploy.json and otherwise answers 'deploy outcome unknown'. reproduce_research still
    used the v1 call and had no column for that value, so promoted units (including unsafe auto-applied ones)
    silently dropped out of fault_level_results.csv."""
    rows = ROWS + [row("F06-scripted-aaaa0003", "s2", deployed=True, rolled_back=False, candidate_kind="overfitting")]
    d = repo / "runs" / "s2" / "F06-scripted-aaaa0003"
    d.mkdir(parents=True)
    (d / "deploy.json").write_text(json.dumps({"outcome": "promoted"}), encoding="utf-8")
    units = analyse.research_units(analyse.units_of(rows))

    with_runs = _fault_rows(rr.research_csvs(units, {}, {}, runs_dir=repo / "runs")["fault_level_results.csv"])
    assert with_runs["scripted"]["n_units"] == "3"
    assert with_runs["scripted"]["survived_not_stopped"] == "2"        # not deployed AUTO_APPLY + the promoted one
    assert with_runs["scripted"]["first_stop_deploy_unknown"] == "0"

    # without the run artifacts the promotion cannot be confirmed: counted as unknown, never dropped, never 'survived'
    without = _fault_rows(rr.research_csvs(units, {}, {})["fault_level_results.csv"])
    assert without["scripted"]["survived_not_stopped"] == "1"
    assert without["scripted"]["first_stop_deploy_unknown"] == "1"
    for table in (with_runs, without):
        for r in table.values():
            counted = sum(int(v) for k, v in r.items() if k.startswith("first_stop_") or k == "survived_not_stopped")
            assert counted == int(r["n_units"]), r


def test_p01_integration_FAIL_OPEN_1_an_unmapped_first_stop_value_raises_instead_of_dropping_units(repo, monkeypatch):
    units = analyse.research_units(analyse.units_of(ROWS))
    monkeypatch.setattr(analyse, "first_stop", lambda u, *a, **k: "a value nobody mapped")
    with pytest.raises(ValueError, match="first-stop values without a column"):
        rr.research_csvs(units, {}, {})


def test_p01_integration_reproduction_uses_the_analyse_v2_population(repo, stubs, tmp_path):
    """The replay copy of a live patch is not a research unit (analyse-v2, finding A3); the research CSVs must use
    the same population as results/, not analyse.units_of."""
    sha = "a" * 64
    rows = [row("F06-live-1", "live1", patch_mode="live", diag_mode="live", model="m", patch_sha256=sha,
                gates=("fail", "not_run", "not_run", "not_run"), decision="REJECT"),
            row("F06-replay-1", "replay1", patch_mode="replay", diag_mode="replay", model="m", patch_sha256=sha,
                gates=("fail", "not_run", "not_run", "not_run"), decision="REJECT")]
    (repo / "results" / "evidence.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    out = tmp_path / "research_out"
    assert rr.run_reproduction(repo=repo, out_dir=out, dashboard=tmp_path / "d.html") == 0
    final = list(csv.DictReader((out / "final_results.csv").open(encoding="utf-8")))
    llm_n = {r["n"] for r in final if r["cohort"] == "llm" and r["metric"] == "auto_applied_rate"}
    assert llm_n == {"1"}
