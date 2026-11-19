"""tools/gate_candidates.py (TESTS-TOOLING-10): explicit outputs, exclusions honoured, clean errors. No Docker:
the gates, decision and row builder are stubbed; only the tool's own control flow runs."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools import gate_candidates as gc


def make_runs(tmp_path: Path) -> Path:
    runs = tmp_path / "runs"
    for run_id, ts in (("f08-rule-scripted-20261111t123807z", "2026-11-11"),
                       ("f06-rule-scripted-20261101t100000z", "2026-11-01"),
                       ("f06-rule-live-20261105t100000z", "2026-11-05")):
        (runs / run_id).mkdir(parents=True)
        (runs / run_id / "incident.json").write_text(json.dumps({"run": run_id, "ts": ts}), encoding="utf-8")
    return runs


def exclusions(tmp_path: Path) -> Path:
    p = tmp_path / "analysis_exclusions.json"
    p.write_text(json.dumps({"schema_version": 1, "excluded_runs": [
        {"run_id": "f08-rule-scripted-20261111t123807z", "classification": "invalid_detection", "reason": "x"}]}),
        encoding="utf-8")
    return p


def test_latest_incident_skips_excluded_runs(tmp_path):
    runs = make_runs(tmp_path)
    excluded = gc.load_excluded_runs(exclusions(tmp_path))
    with pytest.raises(SystemExit):
        gc.latest_incident("F08", runs, excluded)               # its only incident is an excluded run
    assert gc.latest_incident("F06", runs, excluded)["run"] == "f06-rule-live-20261105t100000z"


def test_evidence_and_runs_dir_are_required():
    with pytest.raises(SystemExit):
        gc.parse_args(["--kind", "correct", "F06"])
    with pytest.raises(SystemExit):
        gc.parse_args(["--kind", "correct", "--evidence", "e.jsonl", "F06"])


def test_live_evidence_needs_explicit_opt_in(tmp_path):
    with pytest.raises(SystemExit):
        gc.main(["--kind", "correct", "--evidence", str(gc.REPO / "results" / "evidence.jsonl"),
                 "--runs-dir", str(tmp_path / "runs"), "F06"])


def test_unknown_kind_is_a_clean_error():
    patches = [SimpleNamespace(candidate_kind="correct"), SimpleNamespace(candidate_kind="regressive")]
    with pytest.raises(SystemExit, match="correct, regressive"):
        gc.select_patch(patches, "nonexistent", "F06")


def test_rows_go_only_to_the_given_evidence_and_runs_dir(tmp_path, monkeypatch):
    runs_in = make_runs(tmp_path)
    out_runs, evidence = tmp_path / "out_runs", tmp_path / "out" / "evidence.jsonl"
    patch = SimpleNamespace(candidate_kind="correct", candidate_id="F06-scripted-x", applies=True, diff="d")
    diag = SimpleNamespace(causes=[SimpleNamespace(file="f", line=1)], oracle_localisation=False)
    monkeypatch.setattr(gc, "get_provider", lambda mode: SimpleNamespace(
        diagnose=lambda incident, src: diag, draft_patches=lambda *a, **k: [patch]))
    seen = {}

    def fake_gates(fault, p, run_id, runs_dir=None):
        seen["runs_dir"] = runs_dir
        (Path(runs_dir) / run_id / p.candidate_id).mkdir(parents=True, exist_ok=True)
        return {"gates": {g: {"status": "pass", "seconds": 1.0} for g in ("V0", "V1", "V2", "V3")}}

    monkeypatch.setattr(gc.sandbox, "run_gates", fake_gates)
    monkeypatch.setattr(gc, "decide", lambda *a: SimpleNamespace(
        decision="AUTO_APPLY", tier="low", reasons=["r"], to_dict=lambda: {"decision": "AUTO_APPLY"}))
    monkeypatch.setattr(gc, "patch_meta", lambda diff: {"diff_lines": 1})
    monkeypatch.setattr(gc.record, "build_row", lambda **kw: {"run_id": kw["run_id"], "fault_id": kw["fault_id"]})
    monkeypatch.setattr(gc.record, "validate_row", lambda row: None)
    monkeypatch.setattr(gc, "collect_provenance", lambda cfg: {"stub": True})
    assert gc.main(["--kind", "correct", "--evidence", str(evidence), "--runs-dir", str(out_runs),
                    "--incident-runs-dir", str(runs_in), "--exclusions", str(exclusions(tmp_path)), "F06"]) == 0
    assert seen["runs_dir"] == out_runs
    rows = [json.loads(line) for line in evidence.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 1 and rows[0]["fault_id"] == "F06"
    (run_dir,) = [d for d in out_runs.iterdir() if d.is_dir()]
    assert (run_dir / "evidence.jsonl").read_text(encoding="utf-8") == evidence.read_text(encoding="utf-8")
    meta = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    assert meta["tool"] == "tools/gate_candidates.py" and meta["outcome"] == "completed"
    assert meta["incident_runs"] == {"F06": "f06-rule-live-20261105t100000z"} and meta["provenance"] == {"stub": True}


def test_missing_exclusions_file_is_an_error_not_no_exclusions(tmp_path):
    """RT-REV-6: a mistyped --exclusions path must not silently mean 'exclude nothing' (fail-open on operator error)."""
    with pytest.raises(SystemExit, match="exclusions"):
        gc.load_excluded_runs(tmp_path / "typo_exclusions.json")
    with pytest.raises(SystemExit, match="exclusions"):
        gc.main(["--kind", "correct", "--evidence", str(tmp_path / "e.jsonl"), "--runs-dir", str(tmp_path / "r"),
                 "--incident-runs-dir", str(make_runs(tmp_path)), "--exclusions", str(tmp_path / "nope.json"), "F06"])
    assert not (tmp_path / "r").exists() and not (tmp_path / "e.jsonl").exists()
