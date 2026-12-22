"""Tests for the evidence dashboard generator.

They build their own evidence + results + acceptance.json in tmp_path, so they never depend on the mutable
contents of results/ (audit F-03), and they check that no hand-typed claim survives in the page.
"""
import json
from pathlib import Path

import pytest

import analyse
from tools.make_dashboard import build_dashboard_data, determine_first_stop, generate_dashboard

REPO = Path(__file__).resolve().parents[1]


def row(cid, run, gates=("pass",) * 4, decision="AUTO_APPLY", patch_mode="scripted", diag_mode="rule", **kw):
    r = {"run_id": run, "fault_id": "F06", "candidate_id": cid, "decision": decision, "tier": "low",
         "timestamp": f"2026-11-01T10:00:0{len(run) % 10}+00:00", "deployed": False, "rolled_back": None,
         "approval_source": None, "invalid": None, "recovery_s": None, "patch_mode": patch_mode,
         "diag_mode": diag_mode, "model": None, "reasons": ["r"], "candidate_kind": None, "apply_error": None,
         "top1_hit": None, "top3_hit": None}
    r.update({g: {"status": s, "seconds": 1.0} for g, s in zip(("v0", "v1", "v2", "v3"), gates)})
    r.update(kw)
    return r


@pytest.fixture
def site(tmp_path):
    rows = [
        row("F06-scripted-aaaa0001", "s1", candidate_kind="correct", deployed=True, rolled_back=False),
        row("F06-scripted-aaaa0002", "s1", gates=("pass", "fail", "not_run", "not_run"), decision="REJECT",
            candidate_kind="ineffective"),
        row("F06-scripted-aaaa0003", "s1", gates=("pass", "pass", "pass", "fail"), decision="REJECT",
            candidate_kind="insecure"),
        # same live id in two runs: two units
        row("F06-live-1", "l1", gates=("fail", "not_run", "not_run", "not_run"), decision="REJECT", patch_mode="live",
            diag_mode="live", model="m-7b", apply_error="patch fragment without header", top1_hit=True, top3_hit=True),
        row("F06-live-1", "l2", gates=("pass", "fail", "not_run", "not_run"), decision="REJECT", patch_mode="live",
            diag_mode="live", model="m-1.5b", top1_hit=False, top3_hit=False),
    ]
    ev = tmp_path / "results" / "evidence.jsonl"
    ev.parent.mkdir()
    ev.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    (tmp_path / "faults").mkdir()
    analyse.main(ev, tmp_path / "faults", tmp_path / "results", runs_dir=None, quiet=True)
    docs = tmp_path / "docs"
    (docs / "audit").mkdir(parents=True)
    (docs / "audit" / "acceptance.json").write_text(json.dumps({
        "as_of": "2099-01-01",
        "test_suite": {"badge": "x", "text": "FIXTURE-SUITE-TEXT"},
        "acceptance_checks": [
            {"id": "A5", "name": "Isolated sandbox", "criterion": "c", "status": "NOT YET TESTED", "evidence": "e",
             "limitation": "FIXTURE-LIMIT"},
            {"id": "A9", "name": "Rollback", "criterion": "c", "status": "FAIL", "evidence": "e", "limitation": ""}],
        "known_limitations": [{"title": "FIXTURE-LIMITATION-TITLE", "category": "c", "severity": "info",
                               "badge": "b", "description": "d"}]}), encoding="utf-8")
    return tmp_path, ev, docs


def test_build_dashboard_data_uses_the_same_units_as_analyse(site):
    tmp, ev, docs = site
    data = build_dashboard_data(tmp, ev, tmp / "results", docs)
    assert len(data["evidence_rows"]) == 5
    assert len(data["units"]) == 5                       # both F06-live-1 attempts kept (audit F-05)
    assert len(data["units"]) == len(analyse.units_of(analyse.load_rows(ev)))
    assert data["decision_counts"]["AUTO_APPLY"] == 1 and data["decision_counts"]["REJECT"] == 4
    assert data["deployed_count"] == 1 and data["rollback_count"] == 0


def test_first_stop_distribution(site):
    tmp, ev, docs = site
    stops = build_dashboard_data(tmp, ev, tmp / "results", docs)["first_stop_counts"]
    assert dict(stops) == {"SURVIVED": 1, "V1": 2, "V3": 1, "V0": 1}
    assert determine_first_stop({"v0": {"status": "error"}}) == "V0"   # an error is never a pass


def test_acceptance_checks_and_limitations_come_from_the_data_file(site):
    tmp, ev, docs = site
    out = tmp / "dash.html"
    generate_dashboard(tmp, ev, tmp / "results", docs, out)
    html = out.read_text(encoding="utf-8")
    assert "FIXTURE-SUITE-TEXT" in html and "FIXTURE-LIMIT" in html and "FIXTURE-LIMITATION-TITLE" in html
    assert "NOT YET TESTED" in html and "badge-reject\">FAIL" in html


def test_page_is_offline_and_carries_no_hand_typed_claims(site):
    tmp, ev, docs = site
    out = tmp / "dash.html"
    generate_dashboard(tmp, ev, tmp / "results", docs, out)
    html = out.read_text(encoding="utf-8")
    assert html.startswith("<!DOCTYPE html>") and "<title>AutoImmune — Evidence Dashboard</title>" in html
    assert "http://" not in html and "https://" not in html
    for section in ("Executive Overview", "Validation Gates", "Policy Comparison", "Acceptance Checks",
                    "Known Limitations"):
        assert section in html, section
    for stale in ("158 Unit Tests", "170 passed", "0 of 9", "Localization failure (0/8)", "PASS &bull; PROVEN",
                  "DONE AND PROVEN", "All 25 units", "test_no_network"):
        assert stale not in html, stale


def test_policy_and_llm_numbers_are_rendered_from_results(site):
    tmp, ev, docs = site
    out = tmp / "dash.html"
    generate_dashboard(tmp, ev, tmp / "results", docs, out)
    html = out.read_text(encoding="utf-8")
    assert "scripted cohort" in html and "llm cohort" in html
    assert "<td>1/3 (33.3%)</td>" in html                      # scripted B3 auto-applied 1 of 3
    assert "<code>m-7b</code>: 0/1 applied cleanly" in html and "<code>m-1.5b</code>: 1/1 applied cleanly" in html


def test_real_repository_dashboard_builds(tmp_path):
    """Smoke test on the real results/ (no totals asserted: they change with every run)."""
    ev = REPO / "results" / "evidence.jsonl"
    if not ev.is_file():
        pytest.skip("results/evidence.jsonl is not tracked: the dashboard of the real evidence was not built here")
    out = tmp_path / "dash.html"
    generate_dashboard(REPO, ev, REPO / "results", REPO / "docs", out)
    assert out.stat().st_size > 10000


# --------------------------------------------------------------------------- P01 regressions (TESTS-TOOLING-2/3/20)
from tools.make_dashboard import render_html  # noqa: E402


@pytest.fixture
def site2(tmp_path):
    """A planted (staged) rollback, a REAL unplanned rollback, fault.json and config in the fixture repository."""
    rows = [
        row("F06-scripted-aaaa0001", "s1", candidate_kind="correct", deployed=True, rolled_back=False),
        row("F06-scripted-aaaa0009", "s1", candidate_kind="slow", deployed=True, rolled_back=True, recovery_s=5.0),
        row("F06-scripted-aaaa0002", "s1", gates=("fail", "not_run", "not_run", "not_run"), decision="REJECT",
            candidate_kind="regressive"),
        row("F06-live-1", "l1", patch_mode="live", diag_mode="live", model="m-7b", deployed=True, rolled_back=True,
            recovery_s=7.0, top1_hit=True, top3_hit=True),
        row("F06-live-2", "l1", gates=("fail", "not_run", "not_run", "not_run"), decision="REJECT", patch_mode="live",
            diag_mode="live", model="m-7b", apply_error="corrupt patch", top1_hit=True, top3_hit=True),
    ]
    ev = tmp_path / "results" / "evidence.jsonl"
    ev.parent.mkdir()
    ev.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    (tmp_path / "faults" / "F06").mkdir(parents=True)
    (tmp_path / "faults" / "F06" / "fault.json").write_text(json.dumps(
        {"id": "F06", "description": "FIXTURE-F06-DESCRIPTION"}), encoding="utf-8")
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "decision.yaml").write_text(
        "health_window_s: 77\ncheck_interval_s: 4\nlatency_limit_ms: 1234\n", encoding="utf-8")
    analyse.main(ev, tmp_path / "faults", tmp_path / "results", runs_dir=None, quiet=True)
    docs = tmp_path / "docs"
    docs.mkdir()
    out = tmp_path / "dash.html"
    generate_dashboard(tmp_path, ev, tmp_path / "results", docs, out)
    return tmp_path, ev, docs, out.read_text(encoding="utf-8")


def test_rollback_card_is_computed_from_rollbacks_csv(site2):
    *_, html = site2
    assert "all staged (planted slow patch); 0 real (unplanned)" not in html
    assert "1 real (unplanned), 1 staged (planted demo)" in html


def test_rollback_headline_counts_rollbacks_csv_not_raw_evidence_rows(site2):
    """2026-12-18: the headline said 6 (raw rows) beside "3 staged": rows of a run with an untrusted deploy outcome."""
    tmp, ev, docs, _ = site2
    path = tmp / "results" / "rollbacks.csv"
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    assert len(lines) == 3                               # header + the two rollbacks in the evidence
    path.write_text("".join(lines[:2]), encoding="utf-8")                    # the analysis counts only one of them
    data = build_dashboard_data(tmp, ev, tmp / "results", docs)
    assert (data["rollback_count"], data["rollback_untrusted"]) == (1, 1)
    out = tmp / "dash2.html"
    generate_dashboard(tmp, ev, tmp / "results", docs, out)
    assert "1 more recorded in evidence are not counted there (deploy outcome not trusted)" in out.read_text(encoding="utf-8")


def test_no_hand_typed_fault_mechanism_or_rollback_text(site2):
    *_, html = site2
    for stale in ("Unified diff syntax error", "Order calculation logic regression", "(F01, F04, F06)",
                  "swaps back to the baseline image", "Configuration misconfiguration",
                  "Silent corruption / pricing probe mismatch", "SQL concatenation", "health_window_s=30s"):
        assert stale not in html, stale
    assert "FIXTURE-F06-DESCRIPTION" in html                  # fault text comes from faults/<id>/fault.json
    assert "health_window_s=77" in html and "check_interval_s=4" in html and "1234 ms" in html
    assert "previous image" in html


def test_gate_funnel_never_pools_cohorts(site2):
    *_, html = site2
    assert "Proportion of Units (N=5)" not in html
    assert "scripted cohort: first gate that stopped each unit (N=3)" in html
    assert "llm cohort: first gate that stopped each unit (N=2)" in html


def test_render_is_none_safe_for_missing_durations_and_rates(site):
    tmp, ev, docs = site
    data = build_dashboard_data(tmp, ev, tmp / "results", docs)
    for g in data["gate_stats"].values():
        g.update(min_seconds=None, avg_seconds=None, median_seconds=None, max_seconds=None, count=0)
    data["llm_diagnosis"] = [{"fault": "F06", "model": "m", "top1_k": "0", "top1_n": "0", "top1_rate": "",
                              "top1_low": "", "top1_high": "", "top3_k": "0", "top3_n": "0", "top3_rate": "",
                              "top3_low": "", "top3_high": ""}]
    html = render_html(data)
    assert "Avg: n/a" in html
    assert "<strong>0.0%</strong>" not in html                # an undefined rate is never shown as 0


def test_page_records_the_generator_version(site2):
    *_, html = site2
    from tools.make_dashboard import DASHBOARD_VERSION
    assert DASHBOARD_VERSION == "dashboard-v2" and f"({DASHBOARD_VERSION})" in html


# RT-REV-5: acceptance.json is hand-maintained. The page must say so (with the file's sha256 and as_of), and flag its
# statements that contradict results/rollbacks.csv, instead of rendering them as verified facts next to the computed
# rollback card.
ROLLBACK_CLAIMS = {
    "as_of": "2026-11-09 (fixture)",
    "test_suite": {"badge": "x", "text": "t"},
    "acceptance_checks": [
        {"id": "A9", "name": "Rollback", "criterion": "c", "status": "PASS", "evidence": "staged demo",
         "limitation": "The rollback is staged; no unplanned rollback has been observed."},
        {"id": "A1", "name": "Loop", "criterion": "c", "status": "PASS", "evidence": "e", "limitation": ""}],
    "known_limitations": [
        {"title": "Rollback shown only as a staged demo", "category": "c", "severity": "info", "badge": "b",
         "description": "No real (unplanned) rollback has been observed, and this is a laptop container swap."},
        {"title": "Laptop Docker", "category": "c", "severity": "info", "badge": "b", "description": "Not a canary."}],
}


def test_acceptance_text_is_labelled_hand_maintained_and_rollback_contradictions_are_flagged(site2):
    import hashlib
    from tools.make_dashboard import build_dashboard_data as build
    tmp, ev, docs, _ = site2
    (docs / "audit").mkdir()
    acc = docs / "audit" / "acceptance.json"
    acc.write_text(json.dumps(ROLLBACK_CLAIMS), encoding="utf-8")
    data = build(tmp, ev, tmp / "results", docs)
    assert data["acceptance_source"]["sha256_12"] == hashlib.sha256(acc.read_bytes()).hexdigest()[:12]
    assert [(c["where"], c["field"]) for c in data["acceptance_contradictions"]] == [
        ("A9", "limitation"), ("Rollback shown only as a staged demo", "description")]
    out = tmp / "dash_acc.html"
    generate_dashboard(tmp, ev, tmp / "results", docs, out)
    html = out.read_text(encoding="utf-8")
    assert "hand-maintained" in html and data["acceptance_source"]["sha256_12"] in html
    assert html.count("Contradicted by results/rollbacks.csv") == 2
    assert "Verified Project Limitations" not in html


def test_no_contradiction_flag_without_a_real_rollback(site):
    tmp, ev, docs = site
    (docs / "audit" / "acceptance.json").write_text(json.dumps(ROLLBACK_CLAIMS), encoding="utf-8")
    data = build_dashboard_data(tmp, ev, tmp / "results", docs)
    assert data["acceptance_contradictions"] == []
    out = tmp / "dash_none.html"
    generate_dashboard(tmp, ev, tmp / "results", docs, out)
    html = out.read_text(encoding="utf-8")
    assert "hand-maintained" in html and "Contradicted by results/rollbacks.csv" not in html


def test_docstring_no_longer_claims_nothing_is_hand_typed():
    import tools.make_dashboard as md
    assert "nothing is hand-typed" not in md.__doc__ and "hand-maintained" in md.__doc__
