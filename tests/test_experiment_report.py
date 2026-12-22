"""tools/experiment_report.py: every run is listed (also a failed one), and differences to the pilot are not hidden."""
import json

from pipeline import experiments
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


BASE = {"fault_id": "F08", "diag_mode": "rule", "patch_mode": "scripted", "outcome": "completed", "error": None}
OK = ("pass",) * 4


def report(tmp_path):
    return experiment_report.markdown("faults-v3", experiment_report.collect(tmp_path, []))


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def test_the_report_says_where_the_faulty_file_came_from(tmp_path):
    for name, mode, diagnosis in (("a", "rule", {"provider_mode": "rule", "oracle_localisation": True}),
                                  ("b", "rule", {"provider_mode": "rule", "oracle_localisation": False}),
                                  ("c", "live", {"provider_mode": "live", "oracle_localisation": False}), ("d", "rule", None)):
        make_run(tmp_path / "runs" / name, {**BASE, "diag_mode": mode, "fault_id": f"F-{name}"})
        if diagnosis:
            write(tmp_path / "runs" / name / "diagnosis.json", diagnosis)
    text = report(tmp_path)
    ends = {line.split("`")[1]: line.split(" | ")[-1] for line in text.splitlines() if line.startswith("| F-")}
    assert ends == {"a": "copied from the fault definition |", "b": "stack trace |", "c": "a model |", "d": "- |"}
    assert "In 1 of 3 runs with a diagnosis" in text and "(F-a)" in text


def exercise(note=None):
    probe = {"name": "order-lookup", **({"note": note} if note else {"wrong_answers": 0})}
    return {"loads": [{"name": "order-total", "ms": 1.0}], "leaks": [{"name": "receipt-open-files", "growth": [0, 0]}],
            "concurrency": [probe]}


def old_watch(*notes):
    """A healthy_watch.json as written before the verdict looked at what was measured."""
    exp = experiments.load("faults-v3")
    return {"result": "no_incident", "watched_s": 300.0, "checks": len(notes), "checks_fired": 0, "experiment": exp.record(),
            "check_list": [{"t_s": i, "fired": [], "exercise": exercise(n)} for i, n in enumerate(notes)]}


def test_an_older_watch_that_never_measured_a_signal_is_judged_again(tmp_path):
    write(tmp_path / "runs" / "healthy-watch-1" / "healthy_watch.json", old_watch("exit 1", "exit 1"))
    write(tmp_path / "runs" / "healthy-watch-2" / "healthy_watch.json", old_watch("exit 1", None))
    write(tmp_path / "runs" / "healthy-watch-3" / "healthy_watch.json", old_watch(None, None))
    silent = old_watch(None)
    silent["check_list"][0]["exercise"]["concurrency"] = []                # skipped without a note
    write(tmp_path / "runs" / "healthy-watch-4" / "healthy_watch.json", silent)
    text = report(tmp_path)
    assert "| 2 | 0 | - | invalid_unmeasured (recorded as no_incident) | order-lookup: 2 of 2 checks (exit 1) |" in text
    assert "| 2 | 0 | - | no_incident | order-lookup: 1 of 2 checks (exit 1) |" in text
    assert "| 2 | 0 | - | no_incident | - |" in text
    assert "| 1 | 0 | - | invalid_unmeasured (recorded as no_incident) | order-lookup: 1 of 1 checks (it was not attempted) |" in text


def test_a_folder_without_a_finished_record_did_not_finish(tmp_path, capsys):
    (tmp_path / "runs" / "healthy-watch-1").mkdir(parents=True)            # the older watch wrote only at its end
    exp = experiments.load("faults-v3").record()
    write(tmp_path / "runs" / "healthy-watch-2" / "healthy_watch.json", {"result": "running", "experiment": exp})
    write(tmp_path / "runs" / "healthy-watch-3" / "healthy_watch.json",
          {"result": "error", "error": "MonitorError: http=500 | on the baseline", "experiment": exp, "check_list": []})
    (tmp_path / "runs" / "x").mkdir()
    make_run(tmp_path / "runs" / "y", {**BASE, "outcome": "running", "experiment": exp})
    assert experiment_report.main(["faults-v3", "--data-dir", str(tmp_path)]) == 0      # not "another method"
    text = capsys.readouterr().out
    assert "| `healthy-watch-1` | - | - | - | - | did not finish (or is still running) | not recorded |" in text
    assert "| `healthy-watch-2` | - | - | - | - | did not finish (or is still running) |" in text
    assert "| error: MonitorError: http=500 \\| on the baseline |" in text
    assert "| None | `x` |" in text and "| not yet | - | - | none | running |" in text


def test_a_rollback_is_listed_with_its_reason(tmp_path):
    rows = [{**row(cid, cid, OK, "AUTO_APPLY", "rolled_back"), "rolled_back": True} for cid in ("blind", "slow", "both")]
    make_run(tmp_path / "runs" / "a", BASE, rows)
    lost = "could not be measured, so not a pass: order-lookup: the probe did not finish: exit 1"
    slow = "probe order1-total took 3032 ms, limit 2000 ms"
    for cid, breaches in (("blind", [lost]), ("slow", [slow]), ("both", [lost, slow])):
        write(tmp_path / "runs" / "a" / cid / "rollback.json", {"reason": "; ".join(breaches), "failed_check": {"breaches": breaches}})
    text = report(tmp_path)
    assert f"| blind | rolled_back | **Nothing wrong was seen in the patch; the monitor could not measure.** {lost} |" in text
    assert f"| slow | rolled_back | {slow} |" in text and f"| both | rolled_back | {lost}; {slow} |" in text
    assert "blind: rolled_back (nothing wrong seen: could not be measured)<br>slow: rolled_back<br>both: rolled_back |" in text


def test_the_detection_time_includes_the_active_checks(tmp_path):
    make_run(tmp_path / "runs" / "a", BASE, incident={"rule": "load_slowdown", "failing_check": {"t_s": 10.5, "exercise": {"seconds": 5.6}}})
    assert "| load_slowdown | 16 s |" in report(tmp_path)


def test_a_replayed_patch_is_not_called_scripted(tmp_path):
    make_run(tmp_path / "runs" / "a", {**BASE, "patch_mode": "replay"})
    assert "`live` or `replay`" in report(tmp_path)


def test_a_choice_between_equal_candidates_is_shown_as_made_by_the_id(tmp_path):
    def rows(decision="AUTO_APPLY"):
        return [{**row(cid, kind, OK, decision), "diff_lines": n} for cid, kind, n in (("b", "overfitting", 3), ("a", "correct", 3), ("0", "slow", 7))]
    make_run(tmp_path / "runs" / "tied", {**BASE, "fault_id": "F01"}, rows())
    make_run(tmp_path / "runs" / "review", {**BASE, "fault_id": "F04"}, rows("ESCALATE"))
    make_run(tmp_path / "runs" / "operator", {**BASE, "candidate": "b"}, rows())
    make_run(tmp_path / "runs" / "every", {**BASE, "deploy_each": True}, rows())
    make_run(tmp_path / "runs" / "single", BASE, rows()[1:])
    text = report(tmp_path)
    assert "| F01 | `tied` | AUTO_APPLY | 3 | correct, overfitting |" in text
    assert "| F04 | `review` | ESCALATE | 3 | correct, overfitting |" in text
    assert "decided by the candidate id" in text and text.count("| 3 | correct, overfitting |") == 2
