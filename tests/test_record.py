import json
import os
import re
from pathlib import Path

import pytest

from pipeline import record
from pipeline.decide import Decision
from pipeline.record import InvalidEvidenceRow, append_row, build_row, max_severity, validate_row

SVC = "app/src/main/java/com/autoimmune/orders/OrderService.java"


def _gates(v3_findings):
    g = {n: {"status": "pass", "seconds": 1.5, "exit_code": 0, "log_tail": ""} for n in ("V0", "V1", "V2", "V3")}
    g["V3"]["new_findings"] = v3_findings
    return {"gates": g}


def _row(**overrides):
    row = build_row(
        run_id="r1", fault_id="F06",
        gates=_gates([{"rule_id": "x", "file": SVC, "line": 3, "severity": "WARNING"}]),
        diagnosis={"provider_mode": "rule", "oracle_localisation": True, "causes": []},
        patch={"candidate_id": "F06-scripted-abc", "candidate_kind": "correct", "provider_mode": "scripted"},
        patch_meta={"files_touched": [SVC], "diff_lines": 2},
        decision=Decision("medium", "ESCALATE", ("reason",), "decide-v1+abc"),
        timestamp="2026-10-19T12:00:00+00:00",
        # Phase 3 fields default to None for backward-compatible rows
        diag_samples=None, samples_disagree=None,
        top1_hit=None, top3_hit=None,
        model=None, llm_attempts=None, apply_error=None)
    row.update(overrides)
    return row


def test_private_folders_are_not_written_into_a_run_record(tmp_path):
    home, repo = str(Path.home()), str(record.REPO)
    value = {"data_dir": repo + os.sep + "lab", "trace": [f'File "{home}{os.sep}x.py"', repo.replace("\\", "/") + "/a"],
             "n": 1, "other": "sha256:abc /api/orders/1/total"}
    clean = record.without_private_paths(value)
    assert clean == {"data_dir": f".{os.sep}lab", "trace": [f'File "~{os.sep}x.py"', "./a"], "n": 1, "other": value["other"]}
    assert record.without_private_paths(repo + "_backups") != "._backups"              # another folder with a longer name


def test_new_results_go_to_the_lab_folder_unless_a_folder_is_named(tmp_path, monkeypatch):
    monkeypatch.delenv(record.DATA_DIR_ENV, raising=False)
    assert record.work_dir(None, tmp_path) == tmp_path / "lab"
    assert record.work_dir(".", tmp_path) == Path(".")
    monkeypatch.setenv(record.DATA_DIR_ENV, str(tmp_path / "x"))
    assert record.work_dir(None, tmp_path) == tmp_path / "x" and record.work_dir("y", tmp_path) == Path("y")


def test_valid_row_is_appended_as_one_json_line(tmp_path):
    path = tmp_path / "evidence.jsonl"
    append_row(_row(), path)
    append_row(_row(candidate_id="F06-scripted-def"), path)
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    row = json.loads(lines[0])
    assert row["v0"] == {"status": "pass", "seconds": 1.5}
    assert row["new_findings"] == {"count": 1, "max_severity": "WARNING"}
    assert (row["diag_mode"], row["patch_mode"], row["oracle_localisation"]) == ("rule", "scripted", True)
    assert row["deployed"] is None and row["recovery_s"] is None


@pytest.mark.parametrize("bad, where", [
    ({"label": "correct"}, "(row)"),                              # no labels allowed in evidence
    ({"v2": {"status": "passed", "seconds": 1}}, "v2/status"),
    ({"decision": "MAYBE"}, "decision"),
    ({"reasons": []}, "reasons"),
    ({"diag_mode": "llm"}, "diag_mode"),
    ({"fault_id": "F6"}, "fault_id"),
    ({"timestamp": "yesterday"}, "timestamp"),
    ({"recovery_s": -1}, "recovery_s"),
    ({"approval_source": "human"}, "approval_source"),
    ({"invalid": "maybe"}, "invalid"),
])
def test_invalid_row_is_refused_and_nothing_is_written(tmp_path, bad, where):
    path = tmp_path / "evidence.jsonl"
    with pytest.raises(InvalidEvidenceRow, match=re.escape(f"refused at {where}")):
        append_row(_row(**bad), path)
    assert not path.exists()


def test_missing_field_is_refused():
    row = _row()
    del row["rolled_back"]
    with pytest.raises(InvalidEvidenceRow, match="rolled_back"):
        validate_row(row)


def test_v3_without_findings_list_records_null_count():
    row = build_row(run_id="r", fault_id="F01", gates=_gates(None),
                    diagnosis={"provider_mode": "live"}, patch={"candidate_id": "c", "provider_mode": "live"},
                    patch_meta={"files_touched": [], "diff_lines": 0},
                    decision={"tier": "high", "decision": "REJECT", "reasons": ["x"]})
    validate_row(row)
    assert row["new_findings"] == {"count": None, "max_severity": None} and row["candidate_kind"] is None


@pytest.mark.parametrize("approval, source", [(None, None), ({"answer": "approve", "approval_source": "human_cli"}, "human_cli"),
                                              ({"answer": "approve", "approval_source": "human_relayed"}, "human_relayed"),
                                              ({"answer": "approve", "approval_source": "scripted_test"}, "scripted_test")])
def test_approval_source_and_invalid_are_recorded(approval, source):
    row = build_row(run_id="r", fault_id="F04", gates=_gates([]), diagnosis={"provider_mode": "rule"},
                    patch={"candidate_id": "c", "provider_mode": "scripted"},
                    patch_meta={"files_touched": [], "diff_lines": 1},
                    decision={"tier": "medium", "decision": "ESCALATE", "reasons": ["x"]},
                    approval=approval, invalid="observer_suspended")
    validate_row(row)
    assert row["approval_source"] == source and row["invalid"] == "observer_suspended"


def test_max_severity():
    assert max_severity([{"severity": "INFO"}, {"severity": "ERROR"}, {"severity": "WARNING"}]) == "ERROR"
    assert max_severity([]) is None


# ---------------------------------------------------------------- Phase 3 schema additions

def test_phase3_fields_are_accepted_when_set(tmp_path):
    """New nullable fields must be accepted by the schema when set to valid non-null values."""
    path = tmp_path / "evidence.jsonl"
    row = _row(diag_samples=3, samples_disagree=True, top1_hit=True, top3_hit=True,
               model="qwen2.5-coder:7b", llm_attempts=1, apply_error=None)
    append_row(row, path)
    validate_row(_row(diag_samples=1, samples_disagree=False, top1_hit=False, top3_hit=False,
                      model="test-model", llm_attempts=2, apply_error="patch does not apply"))


def test_phase3_null_fields_pass_schema():
    """Phase 3 fields default to null and must validate for backward-compatible scripted rows."""
    row = _row()  # all Phase 3 fields are None
    assert row["diag_samples"] is None
    assert row["top1_hit"] is None
    assert row["samples_disagree"] is None
    validate_row(row)


def test_rows_carry_schema_version_and_patch_hash():
    import hashlib
    row = build_row(run_id="r", fault_id="F06", gates=_gates([]), diagnosis={"provider_mode": "rule"},
                    patch={"candidate_id": "F06-live-1", "diff": "--- a\n+++ b\n", "provider_mode": "live"},
                    patch_meta={"diff_lines": 2, "files_touched": ["a"]},
                    decision={"tier": "high", "decision": "REJECT", "reasons": ["V1 failed"]})
    validate_row(row)
    # P01: writers produce schema_version 3 (shared contract); readers still accept 2 and unversioned rows
    assert row["schema_version"] == 3
    assert row["patch_sha256"] == hashlib.sha256(b"--- a\n+++ b\n").hexdigest()


def test_extra_field_still_rejected():
    """additionalProperties is still False: no unlisted field may enter the evidence row."""
    with pytest.raises(InvalidEvidenceRow, match="refused at"):
        validate_row(_row(**{"label": "correct"}))


# ====================================================================== P01: schema_version 3 (P00 E2-E6, W2)

import threading  # noqa: E402

from pipeline.providers import Cause, Diagnosis, Patch  # noqa: E402


def _llm_row(n_samples=3, diag_attempts=4, patch_attempts=2, **kw):
    diag = Diagnosis(causes=[Cause(1, SVC, 3, "r", "e")], provider_mode="live", model="diag-model",
                     attempts=[{"attempt": i} for i in range(diag_attempts)])
    patch = Patch(candidate_id="F06-live-1", diff="--- a\n+++ b\n", explanation="x", provider_mode="replay",
                  model="patch-model", attempts=[{"attempt": i} for i in range(patch_attempts)])
    return build_row(run_id="r", fault_id="F06", gates=_gates([]), diagnosis=diag, patch=patch,
                     patch_meta={"diff_lines": 2, "files_touched": [SVC]},
                     decision=Decision("low", "AUTO_APPLY", ("ok",), "decide-v1+abc"),
                     diag_samples=n_samples, model=diag.model,
                     llm_attempts=len(diag.attempts) // n_samples, **kw)


def test_E2_llm_attempt_counts_and_patch_model_are_recorded_separately():
    row = _llm_row()
    validate_row(row)
    assert row["llm_attempts"] == 1                       # legacy: floored per-sample diagnosis attempts (4 // 3)
    assert row["diag_attempts"] == 4 and row["patch_attempts"] == 2      # every HTTP attempt, retries included
    assert (row["model"], row["patch_model"]) == ("diag-model", "patch-model")
    rule = build_row(run_id="r", fault_id="F06", gates=_gates([]), diagnosis={"provider_mode": "rule"},
                     patch={"candidate_id": "c", "provider_mode": "scripted", "model": None, "attempts": []},
                     patch_meta={"diff_lines": 1, "files_touched": []},
                     decision={"tier": "low", "decision": "AUTO_APPLY", "reasons": ["x"]})
    assert (rule["diag_attempts"], rule["patch_attempts"], rule["patch_model"]) == (None, None, None)


def test_versions_and_approval_answer_come_from_their_sources():
    gates = {**_gates([]), "gates_version": "gates-v2"}
    row = build_row(run_id="r", fault_id="F04", gates=gates, diagnosis={"provider_mode": "rule"},
                    patch={"candidate_id": "c", "provider_mode": "scripted"},
                    patch_meta={"files_touched": [], "diff_lines": 1},
                    decision=Decision("medium", "ESCALATE", ("x",), "decide-v2+abcd1234"),
                    approval={"answer": "reject", "approval_source": "human_cli"}, deployed=False,
                    awaiting_review=False, deploy_outcome="human_rejected", gates_only=False)
    validate_row(row)
    assert (row["gates_version"], row["policy_version"]) == ("gates-v2", "decide-v2+abcd1234")
    assert (row["approval_answer"], row["deploy_outcome"]) == ("reject", "human_rejected")
    legacy_gates = build_row(run_id="r", fault_id="F04", gates=_gates([]), diagnosis={"provider_mode": "rule"},
                             patch={"candidate_id": "c", "provider_mode": "scripted"},
                             patch_meta={"files_touched": [], "diff_lines": 1},
                             decision={"tier": "low", "decision": "AUTO_APPLY", "reasons": ["x"]})
    assert legacy_gates["gates_version"] is None          # null = legacy gates-v1 behaviour


@pytest.mark.parametrize("bad, where", [({"deploy_outcome": "promoted-ish"}, "deploy_outcome"),
                                        ({"approval_answer": "yes"}, "approval_answer"),
                                        ({"superseded": "no"}, "superseded"),
                                        ({"schema_version": 2}, "schema_version")])
def test_schema3_fields_are_checked(bad, where):
    with pytest.raises(InvalidEvidenceRow, match=re.escape(f"refused at {where}")):
        validate_row(_row(**bad))


def test_stdin_noninteractive_is_a_recordable_approval_source():
    validate_row(_row(approval_source="stdin_noninteractive", approval_answer="approve",
                      deploy_outcome="awaiting_review"))


def test_legacy_rows_read_back_with_unknown_not_false(tmp_path):
    v2 = {k: v for k, v in _row().items() if k not in record.V3_FIELDS}
    v2["schema_version"] = 2
    pre_s0 = {k: v for k, v in v2.items() if k not in ("schema_version", "patch_sha256")}
    path = tmp_path / "evidence.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in (pre_s0, v2)) + "\n", encoding="utf-8")
    rows = record.read_rows(path)
    assert [r["schema_version"] for r in rows] == [None, 2]
    for r in rows:
        assert all(r[f] is None for f in record.V3_FIELDS)        # unknown, never False / 0
    path.write_text(json.dumps({**v2, "schema_version": 99}) + "\n", encoding="utf-8")
    with pytest.raises(InvalidEvidenceRow, match="schema_version"):
        record.read_rows(path)


def test_E6_append_rows_writes_nothing_when_any_row_is_invalid(tmp_path):
    path = tmp_path / "evidence.jsonl"
    with pytest.raises(InvalidEvidenceRow, match="row 2"):
        record.append_rows([_row(candidate_id="a"), _row(candidate_id="b"), _row(decision="MAYBE")], path)
    assert not path.exists()
    record.append_rows([_row(candidate_id="a"), _row(candidate_id="b")], path)
    assert [json.loads(x)["candidate_id"] for x in path.read_text(encoding="utf-8").splitlines()] == ["a", "b"]


def test_E6_concurrent_writers_never_interleave(tmp_path):
    path = tmp_path / "evidence.jsonl"
    batches = [[_row(candidate_id=f"w{w}-{i}", reasons=["x" * 5000]) for i in range(5)] for w in range(6)]
    threads = [threading.Thread(target=record.append_rows, args=(b, path)) for b in batches]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    lines = path.read_text(encoding="utf-8").splitlines()
    ids = [json.loads(x)["candidate_id"] for x in lines]                  # every line is one whole row
    assert len(ids) == 30
    for w in range(6):                                                    # each batch landed contiguously
        pos = [ids.index(f"w{w}-{i}") for i in range(5)]
        assert pos == list(range(pos[0], pos[0] + 5))


def test_W2_default_evidence_path_is_resolved_when_writing(tmp_path, monkeypatch):
    monkeypatch.delenv("AUTOIMMUNE_DATA_DIR", raising=False)
    monkeypatch.setattr(record, "EVIDENCE_PATH", tmp_path / "moved" / "evidence.jsonl")
    record.append_row(_row())
    assert (tmp_path / "moved" / "evidence.jsonl").is_file()
    monkeypatch.setenv("AUTOIMMUNE_DATA_DIR", str(tmp_path / "data"))
    record.append_row(_row())
    assert (tmp_path / "data" / "results" / "evidence.jsonl").is_file()
    root, runs, ev = record.data_paths(tmp_path / "explicit")
    assert (root, runs, ev) == (tmp_path / "explicit", tmp_path / "explicit" / "runs",
                                tmp_path / "explicit" / "results" / "evidence.jsonl")


def test_default_repository_paths_are_unchanged(monkeypatch):
    monkeypatch.delenv("AUTOIMMUNE_DATA_DIR", raising=False)
    root, runs, ev = record.data_paths()
    assert ev == record.EVIDENCE_PATH == Path(record.REPO) / "results" / "evidence.jsonl"
    assert runs == Path(record.REPO) / "runs"


def test_a_candidate_that_was_not_deployed_is_never_recorded_as_rolled_back(tmp_path):
    path = tmp_path / "evidence.jsonl"
    with pytest.raises(InvalidEvidenceRow, match="refused at rolled_back: a candidate that was not deployed"):
        append_row(_row(deployed=False, rolled_back=True), path)
    assert not path.exists()
    for deployed, rolled_back in ((False, None), (False, False), (True, None), (True, False), (True, True), (None, None)):
        validate_row(_row(deployed=deployed, rolled_back=rolled_back))
