"""tools/experiment_report.py: every run is listed (also a failed one), and differences to the pilot are not hidden."""
import json

from tools import experiment_report


def row(cid, kind, statuses, decision, outcome=None, approval=None):
    return {"candidate_id": cid, "candidate_kind": kind, "fault_id": "F08", "decision": decision,
            "deploy_outcome": outcome, "approval_source": approval,
            **{g: {"status": s, "seconds": 1.0} for g, s in zip(experiment_report.GATES, statuses)}}


def make_run(folder, run, rows=(), incident=None, reproduction=None):
    folder.mkdir(parents=True)
    (folder / "run.json").write_text(json.dumps(run), encoding="utf-8")
    for name, value in (("incident", incident), ("reproduction", reproduction)):
        if value:
            (folder / f"{name}.json").write_text(json.dumps(value), encoding="utf-8")
    (folder / "evidence.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def test_the_report_lists_failed_runs_and_differences(tmp_path):
    ok, bad = ("pass",) * 4, ("pass", "fail", "not_run", "not_run")
    base = {"fault_id": "F08", "diag_mode": "rule", "patch_mode": "scripted"}
    make_run(tmp_path / "runs" / "a", {**base, "outcome": "completed", "error": None},
             [row("c1", "correct", ok, "ESCALATE", "promoted", "scripted_test"), row("c2", "ineffective", bad, "REJECT")],
             {"rule": "concurrency_mismatch", "endpoint": "OrderRepository.findById", "failing_check": {"t_s": 31.2}},
             {"status": "confirmed"})
    make_run(tmp_path / "runs" / "b", {**base, "outcome": "failed", "error": {"error": "no incident within 240s"}})
    data = experiment_report.collect(tmp_path, [row("c1", "correct", ok, "ESCALATE"), row("c2", "ineffective", ok, "AUTO_APPLY")])
    text = experiment_report.markdown("faults-v3", data)
    assert "| concurrency_mismatch | 31 s | fails, as it must | correct: promoted * | completed |" in text
    assert "| not found | - | - | none | failed: no incident within 240s |" in text
    assert "| F08 | ineffective | pass FAIL - - | REJECT | pass pass pass pass | AUTO_APPLY |" in text
    assert "2 candidates; 1 with another gate result or decision than in the pilot." in text and "scripted_test" in text


def test_runs_of_two_versions_of_the_method_are_never_one_result(tmp_path, capsys):
    base = {"fault_id": "F08", "diag_mode": "rule", "patch_mode": "scripted", "outcome": "completed", "error": None}
    one = {**base, "experiment": {"name": "faults-v3", "sha256": "a" * 64}, "provenance": {"code_sha256": "1" * 64}}
    make_run(tmp_path / "runs" / "a", one)
    make_run(tmp_path / "runs" / "b", {**one, "provenance": {"code_sha256": "2" * 64}})
    (tmp_path / "runs" / "w").mkdir()
    (tmp_path / "runs" / "w" / "healthy_watch.json").write_text(json.dumps(
        {"result": "no_incident", "watched_s": 300.1, "checks": 21, "checks_fired": 0, "experiment": one["experiment"],
         "load_check": {"summary": {"sent": 6000}}, "provenance": one["provenance"]}), encoding="utf-8")
    assert experiment_report.main(["faults-v3", "--data-dir", str(tmp_path)]) == 0
    text = capsys.readouterr().out
    assert "| `w` | 300.1 s | 21 | 0 | 6000 | no_incident |" in text
    assert "`aaaaaaaa` (3 runs)" in text and "the code of the pipeline changed between the runs" in text
    make_run(tmp_path / "runs" / "c", {**one, "experiment": {"name": "faults-v3", "sha256": "b" * 64}})
    assert experiment_report.main(["faults-v3", "--data-dir", str(tmp_path)]) == 1
    assert "these runs are not one result" in capsys.readouterr().out
    make_run(tmp_path / "runs" / "d", base)                                # a run of the pilot's method
    assert "`none` (1 runs)" in experiment_report.markdown("faults-v3", experiment_report.collect(tmp_path, []))


def test_a_run_that_the_pilots_analysis_excludes_is_no_comparison(tmp_path, monkeypatch, capsys):
    (tmp_path / "results").mkdir()
    (tmp_path / "config").mkdir()
    rows = [{**row(cid, "correct", ("pass",) * 4, "AUTO_APPLY"), "run_id": run} for cid, run in (("c1", "bad"), ("c2", "good"))]
    (tmp_path / "results" / "evidence.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    (tmp_path / "config" / "analysis_exclusions.json").write_text(json.dumps({"schema_version": 1, "excluded_runs": [
        {"run_id": "bad", "classification": "invalid_detection", "reason": "another check raised the incident"}]}), encoding="utf-8")
    make_run(tmp_path / "new" / "runs" / "a", {"fault_id": "F08", "outcome": "completed", "error": None},
             [row("c1", "one", ("pass",) * 4, "ESCALATE"), row("c2", "two", ("pass",) * 4, "ESCALATE")])
    monkeypatch.setattr(experiment_report, "REPO", tmp_path)
    assert experiment_report.main(["faults-v3", "--data-dir", str(tmp_path / "new")]) == 0
    text = capsys.readouterr().out
    assert "| F08 | one | pass pass pass pass | ESCALATE | no row | no row |" in text
    assert "| F08 | two | pass pass pass pass | ESCALATE | pass pass pass pass | AUTO_APPLY |" in text
    assert "2 candidates; 1 with another" in text


def test_missing_runs_are_an_error(tmp_path, capsys):
    assert experiment_report.main(["faults-v3", "--data-dir", str(tmp_path)]) == 1
    assert "no runs in" in capsys.readouterr().err
