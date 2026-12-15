"""Scripted gate CLI tests with real policy and evidence serialization and a stubbed Docker boundary."""
import json
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from pipeline.providers import Cause, Diagnosis, Patch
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


@pytest.mark.parametrize(("kind", "fault", "error"), [
    ("nested/correct", "F06", "--kind must be"),
    (r"nested\correct", "F06", "--kind must be"),
    ("correct", "nested/F06", "fault IDs must have the form Fnn"),
])
def test_invalid_selectors_stop_before_any_output(tmp_path, capsys, kind, fault, error):
    with pytest.raises(SystemExit) as caught:
        gc.main(["--kind", kind, "--evidence", str(tmp_path / "evidence.jsonl"),
                 "--runs-dir", str(tmp_path / "runs"), fault])
    assert caught.value.code == 2
    assert error in capsys.readouterr().err
    assert not list(tmp_path.iterdir())


def test_duplicate_faults_are_rejected_before_evidence_writes(tmp_path, capsys):
    with pytest.raises(SystemExit) as caught:
        gc.main(["--kind", "correct", "--evidence", str(tmp_path / "evidence.jsonl"),
                 "--runs-dir", str(tmp_path / "runs"), "F06", "F06"])
    assert caught.value.code == 2
    assert "fault IDs must be unique" in capsys.readouterr().err
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(("evidence", "runs"), [
    ("repo/results/evidence.jsonl", "scratch/runs"),
    ("scratch/evidence.jsonl", "repo/runs"),
    ("scratch/evidence.jsonl", "repo/runs/nested"),
    ("repo/runs/nested/evidence.jsonl", "scratch/runs"),
])
def test_live_evidence_needs_explicit_opt_in(tmp_path, monkeypatch, evidence, runs):
    monkeypatch.setattr(gc, "REPO", tmp_path / "repo")
    with pytest.raises(SystemExit, match="refusing to write"):
        gc.main(["--kind", "correct", "--evidence", str(tmp_path / evidence),
                 "--runs-dir", str(tmp_path / runs), "F06"])
    assert not (tmp_path / "repo").exists()


def test_unknown_kind_is_a_clean_error():
    patches = [SimpleNamespace(candidate_kind="correct"), SimpleNamespace(candidate_kind="regressive")]
    with pytest.raises(SystemExit, match="correct, regressive"):
        gc.select_patch(patches, "nonexistent", "F06")


def test_rows_go_only_to_the_given_evidence_and_runs_dir(tmp_path, monkeypatch):
    runs_in = make_runs(tmp_path)
    out_runs, evidence = tmp_path / "out_runs", tmp_path / "out" / "evidence.jsonl"
    filepath = "app/src/main/java/Fixture.java"
    diff = (
        f"diff --git a/{filepath} b/{filepath}\n"
        f"--- a/{filepath}\n+++ b/{filepath}\n"
        "@@ -1 +1 @@\n-class Fixture {}\n+final class Fixture {}\n"
    )
    patch = Patch("F06-scripted-x", diff, "fixture change", "scripted", candidate_kind="correct", applies=True)
    diag = Diagnosis([Cause(1, filepath, 1, "fixture", "incident")], "rule", oracle_localisation=True)
    sources = {filepath: "class Fixture {}\n"}

    def prepare_app(fault, candidate, destination):
        assert (fault, candidate) == ("F06", None)
        source = destination / filepath.removeprefix("app/")
        source.parent.mkdir(parents=True)
        source.write_text(sources[filepath], encoding="utf-8")
        return destination

    def diagnose(incident, source_files):
        assert incident["run"] == "f06-rule-live-20261105t100000z"
        assert source_files == sources
        return diag

    def draft(diagnosis, source_files, fault, n):
        assert (diagnosis, source_files, fault, n) == (diag, sources, "F06", None)
        return [patch]

    monkeypatch.setattr(gc.sandbox, "prepare_patched_app", prepare_app)
    monkeypatch.setattr(gc, "get_provider", lambda mode: SimpleNamespace(
        diagnose=diagnose, draft_patches=draft))
    seen = {}

    def fake_gates(fault, p, run_id, runs_dir=None):
        seen["runs_dir"] = runs_dir
        (Path(runs_dir) / run_id / p.candidate_id).mkdir(parents=True, exist_ok=True)
        results = {gate: {"status": "pass", "seconds": 1.0} for gate in gc.sandbox.GATES}
        results["V3"]["new_findings"] = [{"severity": "WARNING", "rule_id": "fixture.warning"}]
        return {"gates": results, "gates_version": gc.sandbox.GATES_VERSION}

    monkeypatch.setattr(gc.sandbox, "run_gates", fake_gates)
    monkeypatch.setattr(gc, "collect_provenance", lambda cfg: {"stub": True})
    monkeypatch.setattr(gc, "datetime", SimpleNamespace(now=lambda tz: datetime(2026, 12, 8, tzinfo=tz)))
    args = ["--kind", "correct", "--evidence", str(evidence), "--runs-dir", str(out_runs),
            "--incident-runs-dir", str(runs_in), "--exclusions", str(exclusions(tmp_path)), "F06"]
    assert gc.main(args) == 0
    assert seen["runs_dir"] == out_runs
    rows = [json.loads(line) for line in evidence.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 1 and rows[0]["fault_id"] == "F06"
    (run_dir,) = [d for d in out_runs.iterdir() if d.is_dir()]
    row = rows[0]
    assert (row["diag_mode"], row["patch_mode"], row["decision"]) == ("rule", "scripted", "ESCALATE")
    assert any("lower-severity" in reason for reason in row["reasons"])
    assert row["gates_only"] is True and row["deployed"] is False
    assert all(row[key] is None for key in ("awaiting_review", "rolled_back", "recovery_s", "deploy_outcome"))
    decision = json.loads((run_dir / patch.candidate_id / "decision.json").read_text(encoding="utf-8"))
    assert decision["source_files_passed"] is True and decision["source_files_count"] == 1
    assert (run_dir / "evidence.jsonl").read_text(encoding="utf-8") == evidence.read_text(encoding="utf-8")
    meta = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    assert meta["tool"] == "tools/gate_candidates.py" and meta["outcome"] == "completed"
    assert meta["incident_runs"] == {"F06": "f06-rule-live-20261105t100000z"} and meta["provenance"] == {"stub": True}
    assert meta["decide_source_files_passed"] is True

    assert gc.main(args) == 0
    repeated = gc.record.read_rows(evidence)
    assert len(repeated) == 2 and repeated[0]["run_id"] != repeated[1]["run_id"]


def test_missing_exclusions_file_is_an_error_not_no_exclusions(tmp_path):
    """RT-REV-6: a mistyped --exclusions path must not silently mean 'exclude nothing' (fail-open on operator error)."""
    with pytest.raises(SystemExit, match="exclusions"):
        gc.load_excluded_runs(tmp_path / "typo_exclusions.json")
    with pytest.raises(SystemExit, match="exclusions"):
        gc.main(["--kind", "correct", "--evidence", str(tmp_path / "e.jsonl"), "--runs-dir", str(tmp_path / "r"),
                 "--incident-runs-dir", str(make_runs(tmp_path)), "--exclusions", str(tmp_path / "nope.json"), "F06"])
    assert not (tmp_path / "r").exists() and not (tmp_path / "e.jsonl").exists()
