"""P01 regression tests for analyse.py (defects A1, A2, A3, D11 and the evidence schema 3 reader contract).

Every test builds its own data root in tmp_path; nothing reads results/, runs/ or cache/ of any checkout.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import shutil
from pathlib import Path

import pytest

import analyse


def row(fault, cid, gates=("pass",) * 4, decision="AUTO_APPLY", ts="2026-10-19T10:00:00+00:00", run="r1", **kw):
    r = {"run_id": run, "fault_id": fault, "candidate_id": cid, "decision": decision, "tier": "low",
         "timestamp": ts, "deployed": False, "rolled_back": None, "approval_source": None, "invalid": None,
         "recovery_s": None, "patch_mode": "scripted", "diag_mode": "rule"}
    r.update({g: {"status": s, "seconds": 1.0} for g, s in zip(("v0", "v1", "v2", "v3"), gates)})
    r.update(kw)
    return r


def write_rows(path: Path, rows: list[dict], newline: str = "\n") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes("".join(json.dumps(r) + newline for r in rows).encode("utf-8"))


def table(files, name):
    return list(csv.DictReader(io.StringIO(files[name])))


def make_root(base: Path, rows: list[dict], manifest: bool = True) -> Path:
    """<base>/results/evidence.jsonl, <base>/config/analysis_exclusions.json, <base>/faults/F99 (one labelled diff)."""
    cand = base / "faults" / "F99" / "candidates"
    cand.mkdir(parents=True)
    # bytes, not write_text: on Windows write_text would already turn "\n" into "\r\n"
    (cand / "correct.diff").write_bytes(b"diff for correct\n")
    (cand / "labels.json").write_bytes(json.dumps({"candidates": {"correct.diff": {"label": "correct"}}}).encode())
    write_rows(base / "results" / "evidence.jsonl", rows)
    if manifest:
        (base / "config").mkdir()
        (base / "config" / "analysis_exclusions.json").write_text(json.dumps({
            "schema_version": 1,
            "excluded_runs": [{"run_id": "bad-run", "classification": "invalid_detection",
                               "reason": "Triggered by an unrelated probe."}]}), encoding="utf-8")
    return base


# --------------------------------------------------------------------------- A1

def test_a1_report_is_identical_at_two_locations_and_has_no_absolute_path(tmp_path):
    rows = [row("F99", "F99-scripted-aaaa0001"), row("F99", "F99-scripted-aaaa0002", run="bad-run")]
    outs = []
    for name in ("one", "two-other-place"):
        root = make_root(tmp_path / name, rows)
        files, report = analyse.analyse(root / "results" / "evidence.jsonl", root / "faults")
        assert str(tmp_path) not in report and str(tmp_path).replace("\\", "/") not in report
        assert "`config/analysis_exclusions.json`" in report
        outs.append(files)
    assert outs[0] == outs[1]


def test_a1_explicit_exclusions_path_is_the_one_reported(tmp_path):
    root = make_root(tmp_path / "root", [row("F99", "F99-scripted-aaaa0001")], manifest=False)
    other = root / "config" / "other_exclusions.json"
    other.parent.mkdir()
    other.write_text(json.dumps({"schema_version": 1, "excluded_runs": []}), encoding="utf-8")
    _, report = analyse.analyse(root / "results" / "evidence.jsonl", root / "faults", exclusions_path=other)
    assert "`config/other_exclusions.json`" in report and "not present" not in report


# --------------------------------------------------------------------------- A2

def test_a2_first_stop_follows_the_representative_row_and_reports_ever_rolled_back(tmp_path):
    cid = "F99-scripted-aaaa0001"
    rows = [
        row("F99", cid, run="early", ts="2026-10-19T09:00:00+00:00", deployed=True, rolled_back=True,
            recovery_s=8.0),
        row("F99", cid, run="late", ts="2026-10-19T10:00:00+00:00", deployed=True, rolled_back=False),
    ]
    root = make_root(tmp_path / "root", rows, manifest=False)
    runs = root / "runs"
    for run, outcome in (("early", "rolled_back"), ("late", "promoted")):
        (runs / run / cid).mkdir(parents=True)
        (runs / run / cid / "deploy.json").write_text(json.dumps({"outcome": outcome}), encoding="utf-8")
    files, report = analyse.analyse(root / "results" / "evidence.jsonl", root / "faults", runs)
    fs = table(files, "first_stop.csv")
    assert len(fs) == 1 and fs[0]["run_id"] == "late"
    assert fs[0]["first_stop"] == "not stopped"           # the representative row was promoted
    assert fs[0]["ever_rolled_back"] == "True"            # ... but an earlier repeat rolled back: shown separately
    unit = table(files, "units.csv")[0]
    assert (unit["rolled_back"], unit["ever_rolled_back"], unit["deploy_outcome"]) == ("False", "True", "promoted")
    assert "ever rolled back" in report


def test_a2_rollback_of_the_representative_row_is_the_first_stop(tmp_path):
    cid = "F99-scripted-aaaa0001"
    rows = [row("F99", cid, run="late", deployed=True, rolled_back=True, recovery_s=5.0)]
    root = make_root(tmp_path / "root", rows, manifest=False)
    files, _ = analyse.analyse(root / "results" / "evidence.jsonl", root / "faults")
    assert table(files, "first_stop.csv")[0]["first_stop"] == "rollback"


# --------------------------------------------------------------------------- A3

def llm_row(run, cid, sha, mode, ts, **kw):
    return row("F06", cid, run=run, ts=ts, diag_mode=mode, patch_mode=mode, model="m-7b", patch_sha256=sha,
               gates=("fail", "not_run", "not_run", "not_run"), decision="REJECT", top1_hit=True, top3_hit=True,
               **kw)


def test_a3_replay_of_a_live_patch_is_a_duplicate_not_a_new_llm_unit(tmp_path):
    rows = [
        llm_row("live-run", "F06-live-1", "a" * 64, "live", "2026-11-10T05:05:34+00:00"),
        llm_row("replay-run", "F06-replay-1", "a" * 64, "replay", "2026-11-10T05:07:22+00:00"),
        llm_row("other-live", "F06-live-1", "b" * 64, "live", "2026-11-10T06:00:00+00:00"),
    ]
    root = make_root(tmp_path / "root", rows, manifest=False)
    files, report = analyse.analyse(root / "results" / "evidence.jsonl", root / "faults")
    units = {(u["run_id"], u["candidate_id"]): u for u in table(files, "units.csv")}
    assert units[("replay-run", "F06-replay-1")]["replay_duplicate_of"] == "live-run/F06-live-1"
    assert units[("live-run", "F06-live-1")]["replay_duplicate_of"] == ""
    # excluded from every LLM denominator
    b0 = next(r for r in table(files, "policies.csv")
              if (r["cohort"], r["policy"], r["metric"]) == ("llm", "B0", "hir_escalated"))
    assert (b0["k"], b0["n"]) == ("2", "2")
    assert sorted(r["run_id"] for r in table(files, "llm_units.csv")) == ["live-run", "other-live"]
    util = next(r for r in table(files, "llm_patch_utility.csv") if r["fault"] == "all")
    assert util["attempts"] == "2"
    # ... and from the diagnosis-run count (one diagnose() call per run; the replay re-used the live one)
    diag = table(files, "llm_diagnosis.csv")[0]
    assert (diag["diagnosis_runs"], diag["top1_n"]) == ("2", "2")
    # shown separately, not hidden
    assert "replay-run" in report and "duplicate of `live-run/F06-live-1`" in report


def test_a3_replay_without_a_live_original_stays_its_own_unit(tmp_path):
    rows = [llm_row("replay-run", "F06-replay-1", "c" * 64, "replay", "2026-11-10T05:07:22+00:00")]
    root = make_root(tmp_path / "root", rows, manifest=False)
    files, _ = analyse.analyse(root / "results" / "evidence.jsonl", root / "faults")
    assert [r["run_id"] for r in table(files, "llm_units.csv")] == ["replay-run"]
    assert table(files, "llm_diagnosis.csv")[0]["diagnosis_runs"] == "1"


# --------------------------------------------------------------------------- D11 (analyse part)

def test_d11_deployed_row_is_promoted_only_with_evidence_of_promotion(tmp_path):
    rows = [
        # legacy row as written by deploy_demo after an invalid health window: deployed, rolled_back None
        row("F99", "F99-scripted-aaaa0001", run="demo-1", deployed=True, rolled_back=None),
        # legacy promoted row whose deploy.json confirms the promotion
        row("F99", "F99-scripted-aaaa0002", run="ok-run", deployed=True, rolled_back=False),
        # legacy promoted-looking row with no deploy.json at all
        row("F99", "F99-scripted-aaaa0003", run="no-artifact", deployed=True, rolled_back=False),
        # legacy row with a corrupt deploy.json
        row("F99", "F99-scripted-aaaa0004", run="corrupt", deployed=True, rolled_back=False),
    ]
    root = make_root(tmp_path / "root", rows, manifest=False)
    runs = root / "runs"
    (runs / "demo-1" / "F99-scripted-aaaa0001").mkdir(parents=True)
    (runs / "demo-1" / "F99-scripted-aaaa0001" / "deploy.json").write_text(
        json.dumps({"outcome": "invalid", "invalid": "observer_suspended"}), encoding="utf-8")
    (runs / "ok-run" / "F99-scripted-aaaa0002").mkdir(parents=True)
    (runs / "ok-run" / "F99-scripted-aaaa0002" / "deploy.json").write_text(
        json.dumps({"outcome": "promoted", "promoted_image_verified": True}), encoding="utf-8")
    (runs / "no-artifact").mkdir()
    (runs / "corrupt" / "F99-scripted-aaaa0004").mkdir(parents=True)
    (runs / "corrupt" / "F99-scripted-aaaa0004" / "deploy.json").write_text("{not json", encoding="utf-8")
    files, report = analyse.analyse(root / "results" / "evidence.jsonl", root / "faults", runs)
    dep = {r["run_id"]: r for r in table(files, "deployments.csv")}
    assert dep["demo-1"]["outcome"] == "invalid_window"
    assert dep["ok-run"]["outcome"] == "promoted" and dep["ok-run"]["promotion_verified"] == "True"
    assert dep["no-artifact"]["outcome"] == "unknown"
    assert dep["corrupt"]["outcome"] == "unknown"
    assert "promoted 1," in report
    fs = {r["run_id"]: r["first_stop"] for r in table(files, "first_stop.csv")}
    assert fs["demo-1"] == "deploy: invalid_window"      # never 'not stopped' for a reverted candidate


def test_d11_without_a_runs_directory_a_legacy_promotion_is_unknown(tmp_path):
    root = make_root(tmp_path / "root", [row("F99", "F99-scripted-aaaa0002", deployed=True, rolled_back=False)],
                     manifest=False)
    files, report = analyse.analyse(root / "results" / "evidence.jsonl", root / "faults", None)
    assert table(files, "deployments.csv")[0]["outcome"] == "unknown"
    assert "promoted 0," in report


# --------------------------------------------------------------------------- schema 3 rows

V3_FIELDS = dict(schema_version=3, gates_version=None, policy_version=None, promotion_verified=None,
                 rollback_verified=None, superseded=None, approval_answer=None, gates_only=None,
                 diag_attempts=None, patch_attempts=None, patch_model=None)


def test_v3_and_legacy_rows_mix_and_deploy_outcome_is_authoritative(tmp_path):
    rows = [
        row("F99", "F99-scripted-aaaa0001", run="legacy", ts="2026-10-19T09:00:00+00:00"),        # no schema_version
        row("F99", "F99-scripted-aaaa0002", run="v2", schema_version=2, patch_sha256="d" * 64),
        row("F99", "F99-scripted-aaaa0003", run="v3", **{**V3_FIELDS, "deploy_outcome": "promotion_unverified",
                                                           "promotion_verified": False, "superseded": True},
            deployed=True, rolled_back=False),
        row("F99", "F99-scripted-aaaa0004", run="v3", **{**V3_FIELDS, "deploy_outcome": "rollback_unverified",
                                                           "rollback_verified": False},
            deployed=True, rolled_back=True, recovery_s=3.0),
        row("F99", "F99-scripted-aaaa0005", run="v3", decision="ESCALATE", approval_source="stdin_noninteractive",
            **{**V3_FIELDS, "deploy_outcome": "awaiting_review", "approval_answer": "no_answer"}),
    ]
    root = make_root(tmp_path / "root", rows, manifest=False)
    files, report = analyse.analyse(root / "results" / "evidence.jsonl", root / "faults")
    dep = {r["candidate_id"]: r for r in table(files, "deployments.csv")}
    assert dep["F99-scripted-aaaa0003"]["outcome"] == "promotion_unverified"
    assert dep["F99-scripted-aaaa0003"]["promotion_verified"] == "False"
    assert dep["F99-scripted-aaaa0003"]["superseded"] == "True"
    assert dep["F99-scripted-aaaa0004"]["outcome"] == "rollback_unverified"
    assert dep["F99-scripted-aaaa0004"]["rollback_verified"] == "False"
    fs = {r["candidate_id"]: r["first_stop"] for r in table(files, "first_stop.csv")}
    assert fs["F99-scripted-aaaa0003"] == "not stopped" and fs["F99-scripted-aaaa0004"] == "rollback"
    ap = table(files, "approvals.csv")
    assert [(a["approval_source"], a["approval_answer"]) for a in ap] == [("stdin_noninteractive", "no_answer")]
    assert "**1 stdin_noninteractive**" in report
    assert "promoted 0," in report                       # promotion_unverified is not a promotion
    assert "schema_version: legacy (none) 1, 2: 1, 3: 3" in report
    # P01-R6: the unverified rollback is one of the rolled-back rows, never listed a second time
    assert ("Deployed rows: **2** (promoted 0, rolled back 1 (of which rollback_unverified 1), "
            "promotion_unverified 1).") in report


def test_v3_rows_with_different_gate_or_policy_versions_stay_one_unit_with_versions_reported(tmp_path):
    # Review P01-R2: this test used to require that a re-run under another gates_version / policy_version became a
    # separate unit. That counted one candidate file once per code version in the same scripted denominators, so
    # the expectation itself was the defect. The versions are now attributes of the (single) unit.
    cid = "F99-scripted-aaaa0001"
    rows = [row("F99", cid, run="a", ts="2026-10-19T09:00:00+00:00"),
            row("F99", cid, run="b", ts="2026-10-19T10:00:00+00:00", decision="REJECT",
                **{**V3_FIELDS, "gates_version": "gates-v2", "policy_version": "decide-v2+abc"})]
    root = make_root(tmp_path / "root", rows, manifest=False)
    files, _ = analyse.analyse(root / "results" / "evidence.jsonl", root / "faults")
    units = table(files, "units.csv")
    assert [(u["run_id"], u["gates_version"], u["policy_version"], u["repeats"], u["mixed_versions"])
            for u in units] == [("b", "gates-v2", "decide-v2+abc", "2", "True")]


def test_missing_v3_fields_are_unknown_not_false(tmp_path):
    rows = [row("F99", "F99-scripted-aaaa0001", run="ok-run", deployed=True, rolled_back=False)]
    root = make_root(tmp_path / "root", rows, manifest=False)
    runs = root / "runs"
    (runs / "ok-run" / "F99-scripted-aaaa0001").mkdir(parents=True)
    (runs / "ok-run" / "F99-scripted-aaaa0001" / "deploy.json").write_text(json.dumps({"outcome": "promoted"}),
                                                                          encoding="utf-8")
    files, _ = analyse.analyse(root / "results" / "evidence.jsonl", root / "faults", runs)
    d = table(files, "deployments.csv")[0]
    assert (d["promotion_verified"], d["rollback_verified"], d["superseded"]) == ("unknown", "unknown", "unknown")


# --------------------------------------------------------------------------- input robustness

def test_crlf_and_bom_inputs_give_the_same_results_as_lf(tmp_path):
    text = "diff for correct\n"
    cid = "F99-scripted-" + hashlib.sha256(text.encode()).hexdigest()[:8]
    rows = [row("F99", cid), row("F99", "F99-scripted-aaaa0009", gates=("pass", "fail", "not_run", "not_run"),
                                 decision="REJECT")]
    lf = make_root(tmp_path / "lf", rows, manifest=False)
    crlf = tmp_path / "crlf"
    shutil.copytree(lf, crlf)
    write_rows(crlf / "results" / "evidence.jsonl", rows, newline="\r\n")
    lab = crlf / "faults" / "F99" / "candidates" / "labels.json"
    lab.write_bytes(b"\xef\xbb\xbf" + lab.read_bytes().replace(b"\n", b"\r\n"))
    diff = crlf / "faults" / "F99" / "candidates" / "correct.diff"
    diff.write_bytes(diff.read_bytes().replace(b"\n", b"\r\n"))
    f_lf, r_lf = analyse.analyse(lf / "results" / "evidence.jsonl", lf / "faults")
    f_crlf, r_crlf = analyse.analyse(crlf / "results" / "evidence.jsonl", crlf / "faults")
    assert {k: v for k, v in f_lf.items() if k != "pilot_report.md"} == \
           {k: v for k, v in f_crlf.items() if k != "pilot_report.md"}
    assert table(f_crlf, "units.csv")[0]["label"] == "correct"
    assert all("\r" not in v for v in f_crlf.values())


def test_corrupt_evidence_line_is_a_reported_error_with_its_line_number(tmp_path):
    root = make_root(tmp_path / "root", [row("F99", "F99-scripted-aaaa0001")], manifest=False)
    ev = root / "results" / "evidence.jsonl"
    ev.write_text(ev.read_text(encoding="utf-8") + "\n{truncated\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"evidence\.jsonl line 3"):
        analyse.analyse(ev, root / "faults")


def test_corrupt_run_artifacts_are_reported_not_fatal(tmp_path):
    root = make_root(tmp_path / "root", [row("F99", "F99-scripted-aaaa0001", run="r1")], manifest=False)
    runs = root / "runs"
    (runs / "r1").mkdir(parents=True)
    (runs / "r1" / "run.json").write_text("{oops", encoding="utf-8")
    (runs / "r2").mkdir()
    (runs / "r2" / "error.json").write_text("not json either", encoding="utf-8")
    files, _ = analyse.analyse(root / "results" / "evidence.jsonl", root / "faults", runs)
    ledger = {r["run_id"]: r["outcome"] for r in table(files, "runs.csv")}
    assert ledger == {"r1": "unknown (unreadable run.json)",
                      "r2": "error (unreadable error.json)"}


def test_zero_denominators_and_an_empty_llm_cohort_are_na_not_zero(tmp_path):
    rows = [row("F99", "F99-scripted-aaaa0001", gates=("error", "not_run", "not_run", "not_run"),
                decision="REJECT")]
    root = make_root(tmp_path / "root", rows, manifest=False)
    files, report = analyse.analyse(root / "results" / "evidence.jsonl", root / "faults")
    pol = {(r["cohort"], r["policy"], r["metric"]): r for r in table(files, "policies.csv")}
    udr = pol[("scripted", "B3", "udr_unsafe_of_auto")]
    assert (udr["k"], udr["n"], udr["rate"], udr["wilson95_low"]) == ("0", "0", "", "")
    llm = pol[("llm", "B0", "hir_escalated")]
    assert (llm["n"], llm["rate"]) == ("0", "")
    assert "0/0 (n/a)" in report
    # an early stop by a tool error is a V0 first stop, and never a quality catch
    assert table(files, "first_stop.csv")[0]["first_stop"] == "V0"


def test_output_is_byte_identical_across_two_runs_and_locations(tmp_path):
    rows = [row("F99", "F99-scripted-aaaa0001", deployed=True, rolled_back=True, recovery_s=4.0),
            llm_row("lv", "F06-live-1", "e" * 64, "live", "2026-11-10T06:00:00+00:00")]
    outs = []
    for name in ("a", "b"):
        root = make_root(tmp_path / name, rows)
        for _ in range(2):
            out = root / "out"
            assert analyse.main(root / "results" / "evidence.jsonl", root / "faults", out, runs_dir=None,
                                quiet=True) == 0
            outs.append({p.name: p.read_bytes() for p in sorted(out.iterdir()) if p.is_file()})
            shutil.rmtree(out)
    assert all(o == outs[0] for o in outs)
    assert all(b"\r\n" not in v for v in outs[0].values())


def test_report_names_the_analysis_version(tmp_path):
    root = make_root(tmp_path / "root", [row("F99", "F99-scripted-aaaa0001")], manifest=False)
    _, report = analyse.analyse(root / "results" / "evidence.jsonl", root / "faults")
    assert analyse.ANALYSIS_VERSION == "analyse-v3"
    assert f"Analysis version: `{analyse.ANALYSIS_VERSION}`" in report


def test_missing_deployment_flag_stays_unknown_until_artifact_resolves_it(tmp_path):
    candidate = row("F99", "F99-scripted-aaaa0001", deployed=None)
    directory = tmp_path / candidate["run_id"] / candidate["candidate_id"]
    directory.mkdir(parents=True)
    missing = analyse.deploy_record(candidate, tmp_path)
    assert (missing["outcome"], missing["deployed"], missing["rolled_back"]) == ("unknown", None, None)

    artifact = directory / "deploy.json"
    artifact.write_text('{"outcome": []}', encoding="utf-8")
    invalid = analyse.deploy_record(candidate, tmp_path)
    assert (invalid["outcome"], invalid["deployed"]) == ("unknown", None)

    artifact.write_text('{"outcome": "smoke_failed"}', encoding="utf-8")
    resolved = analyse.deploy_record(candidate, tmp_path)
    assert (resolved["outcome"], resolved["deployed"], resolved["rolled_back"]) == ("smoke_failed", False, False)


def test_cli_accepts_another_data_root_and_writes_only_there(tmp_path, capsys):
    root = make_root(tmp_path / "root", [row("F99", "F99-scripted-aaaa0001")])
    out = tmp_path / "derived"
    code = analyse.cli(["--evidence", str(root / "results" / "evidence.jsonl"), "--faults", str(root / "faults"),
                        "--runs", str(root / "runs"), "--out", str(out), "--quiet"])
    assert code == 0 and (out / "pilot_report.md").is_file()
    assert analyse.cli(["--evidence", str(root / "results" / "evidence.jsonl"), "--faults", str(root / "faults"),
                        "--runs", str(root / "runs"), "--out", str(out), "--check"]) == 0
    assert sorted(p.name for p in (root / "results").iterdir()) == ["evidence.jsonl"]


def test_every_report_table_row_has_as_many_cells_as_its_header(tmp_path):
    rows = [row("F99", "F99-scripted-aaaa0001", deployed=True, rolled_back=True, recovery_s=4.0),
            row("F99", "F99-scripted-aaaa0002", decision="ESCALATE", approval_source="human_cli", deployed=False),
            llm_row("lv", "F06-live-1", "e" * 64, "live", "2026-11-10T06:00:00+00:00")]
    root = make_root(tmp_path / "root", rows, manifest=False)
    (root / "runs" / "r1").mkdir(parents=True)
    _, report = analyse.analyse(root / "results" / "evidence.jsonl", root / "faults", root / "runs")
    lines = report.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("|---"):
            width = lines[i - 1].count(" | ") + 1
            j = i + 1
            while j < len(lines) and lines[j].startswith("| "):
                assert lines[j].count(" | ") + 1 == width, (lines[i - 1], lines[j])
                j += 1


# --------------------------------------------------------------------------- review fix-ups (P01-R2, R5, R6, R8)

def test_r2_a_candidate_rerun_under_new_code_versions_is_never_counted_twice_in_a_rate(tmp_path):
    cid = "F99-scripted-aaaa0001"
    v3 = {**V3_FIELDS, "gates_version": "gates-v2"}
    rows = [row("F99", cid, run="a", ts="2026-10-19T09:00:00+00:00"),
            row("F99", cid, run="b", ts="2026-10-19T10:00:00+00:00", **{**v3, "policy_version": "decide-v2+abc"}),
            row("F99", cid, run="c", ts="2026-10-19T11:00:00+00:00", **{**v3, "policy_version": "decide-v2+def"}),
            # another candidate, run only under the legacy code: the cohort's rates now pool two versions
            row("F99", "F99-scripted-aaaa0002", run="a", ts="2026-10-19T09:00:00+00:00", decision="ESCALATE")]
    root = make_root(tmp_path / "root", rows, manifest=False)
    files, report = analyse.analyse(root / "results" / "evidence.jsonl", root / "faults")
    units = {u["candidate_id"]: u for u in table(files, "units.csv")}
    assert len(units) == 2
    u = units[cid]
    assert (u["run_id"], u["repeats"], u["mixed_versions"], u["policy_version"]) == ("c", "3", "True",
                                                                                    "decide-v2+def")
    assert units["F99-scripted-aaaa0002"]["mixed_versions"] == "False"
    pol = {(r["cohort"], r["policy"], r["metric"]): r for r in table(files, "policies.csv")}
    for code in ("B0", "B1", "B2", "B3"):
        assert pol[("scripted", code, "auto_applied")]["n"] == "2", code
    assert pol[("scripted", "B3", "auto_applied")]["k"] == "1"
    dec = {(r["cohort"], r["fault"]): r for r in table(files, "decisions_by_fault.csv")}
    assert dec[("scripted", "all")]["n"] == "2" and dec[("scripted", "F99")]["n"] == "2"
    assert len(table(files, "first_stop.csv")) == 2
    assert {r["cohort"]: r for r in table(files, "gate_incremental.csv")
            if r["through_gate"] == "V0"}["scripted"]["safe_applicable_n"] in ("0", "1")
    assert "- Units: 2 scripted (one per fault x candidate file x diag_mode" in report
    assert "Units whose repeats span more than one (gates_version, policy_version): 1" in report
    assert "scripted: gates-v1 (legacy) / unknown 1, gates-v2 / decide-v2+def 1" in report
    assert "pool units whose representative rows came from 2 different code versions" in report


def test_r5_unknown_deploy_outcome_is_never_reported_as_not_stopped(tmp_path):
    rows = [row("F99", "F99-scripted-aaaa0001", run="x", deployed=True, rolled_back=False)]
    root = make_root(tmp_path / "root", rows, manifest=False)
    (root / "runs" / "x").mkdir(parents=True)                       # the run exists, its deploy.json does not
    files, _ = analyse.analyse(root / "results" / "evidence.jsonl", root / "faults", root / "runs")
    fs = table(files, "first_stop.csv")[0]
    assert (fs["deploy_outcome"], fs["first_stop"]) == ("unknown", "deploy outcome unknown")
    assert table(files, "deployments.csv")[0]["outcome"] == "unknown"
    # the same row without a runs directory: still unknown, never the rolled_back=False shortcut
    assert analyse.first_stop(rows[0]) == "deploy outcome unknown"


def test_r5_legacy_not_deployed_row_reads_deploy_json_for_a_failed_smoke_test(tmp_path):
    rows = [row("F99", "F99-scripted-aaaa0001", run="s", deployed=False, rolled_back=None),
            row("F99", "F99-scripted-aaaa0002", run="s", deployed=False, rolled_back=None),
            row("F99", "F99-scripted-aaaa0003", run="s", deployed=False, rolled_back=None)]
    root = make_root(tmp_path / "root", rows, manifest=False)
    run = root / "runs" / "s"
    for cid, doc in (("F99-scripted-aaaa0001", {"outcome": "smoke_failed"}),
                     ("F99-scripted-aaaa0002", {"outcome": "promoted"})):      # contradicts deployed=False
        (run / cid).mkdir(parents=True)
        (run / cid / "deploy.json").write_text(json.dumps(doc), encoding="utf-8")
    files, _ = analyse.analyse(root / "results" / "evidence.jsonl", root / "faults", root / "runs")
    units = {u["candidate_id"]: u for u in table(files, "units.csv")}
    assert units["F99-scripted-aaaa0001"]["deploy_outcome"] == "smoke_failed"
    assert units["F99-scripted-aaaa0002"]["deploy_outcome"] == "unknown"
    assert units["F99-scripted-aaaa0003"]["deploy_outcome"] == "not_deployed"   # no deploy.json: the row decides
    fs = {r["candidate_id"]: r["first_stop"] for r in table(files, "first_stop.csv")}
    assert fs == {"F99-scripted-aaaa0001": "deploy: smoke_failed", "F99-scripted-aaaa0002": "deploy outcome unknown",
                  "F99-scripted-aaaa0003": "not stopped"}
    rec = analyse.deploy_record(rows[1], root / "runs")
    assert "conflicts" in rec["source"] and rec["deployed"] is None
    assert analyse.deploy_record(rows[0], root / "runs")["deployed"] is False


def test_r6_rollback_unverified_is_not_counted_twice_in_the_report(tmp_path):
    rows = [row("F99", "F99-scripted-aaaa0001", run="v", deployed=True, rolled_back=True, recovery_s=3.0,
                **{**V3_FIELDS, "deploy_outcome": "rollback_unverified", "rollback_verified": False}),
            row("F99", "F99-scripted-aaaa0002", run="v", deployed=True, rolled_back=True, recovery_s=3.0,
                **{**V3_FIELDS, "deploy_outcome": "rolled_back", "rollback_verified": True})]
    root = make_root(tmp_path / "root", rows, manifest=False)
    _, report = analyse.analyse(root / "results" / "evidence.jsonl", root / "faults")
    line = next(ln for ln in report.splitlines() if ln.startswith("Deployed rows"))
    assert "Deployed rows: **2** (promoted 0, rolled back 2 (of which rollback_unverified 1))." in line
    assert line.count("rollback_unverified") == 1


def test_r8_cli_with_only_evidence_reads_and_writes_that_data_root(tmp_path, monkeypatch):
    code = tmp_path / "code"                       # stands in for this checkout: must be neither read nor written
    code.mkdir()
    monkeypatch.setattr(analyse, "REPO", code)
    text = "diff for correct\n"
    cid = "F99-scripted-" + hashlib.sha256(text.encode()).hexdigest()[:8]
    root = make_root(tmp_path / "D", [row("F99", cid, run="r1")], manifest=False)
    (root / "runs" / "r1").mkdir(parents=True)
    (root / "runs" / "r1" / "run.json").write_text(json.dumps({"fault_id": "F99", "outcome": "completed"}),
                                                   encoding="utf-8")
    assert analyse.cli(["--evidence", str(root / "results" / "evidence.jsonl"), "--quiet"]) == 0
    assert list(code.iterdir()) == []
    assert table({"u": (root / "results" / "units.csv").read_text(encoding="utf-8")}, "u")[0]["label"] == "correct"
    assert [r["run_id"] for r in table({"r": (root / "results" / "runs.csv").read_text(encoding="utf-8")}, "r")] \
        == ["r1"]
    assert analyse.cli(["--evidence", str(root / "results" / "evidence.jsonl"), "--check"]) == 0
