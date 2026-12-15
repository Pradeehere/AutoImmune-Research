"""P01 regression tests for tools/risk_model.py and tools/validation_cost.py (defects A4, A5, A6).

Every test builds its own evidence, labels, oracle report and config in tmp_path.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from tools import risk_model as rm
from tools import validation_cost as vc

SENSITIVE = ["application.properties", "security/"]


def _row(run, cid, ts, *, fault="F06", mode=("live", "live"), sha=None, decision="AUTO_APPLY", **kw):
    """kw: v0..v3 = gate status; any other key is copied into the row (e.g. diag_samples)."""
    st = {g: kw.pop(g, "pass") for g in ("v0", "v1", "v2", "v3")}
    r = {"run_id": run, "candidate_id": cid, "fault_id": fault, "diag_mode": mode[0], "patch_mode": mode[1],
         "timestamp": ts, "decision": decision, "tier": "low" if decision == "AUTO_APPLY" else "medium",
         "patch_sha256": sha, "diff_lines": 2, "files_touched": ["A.java"], "new_findings": {"count": 0},
         "invalid": None, "deployed": False, "rolled_back": None,
         **{g: {"status": s, "seconds": 1.0 if s != "not_run" else 0.0} for g, s in st.items()}}
    r.update(kw)
    return r


def _world(tmp_path: Path, rows: list[dict], oracle: list[dict], scripted: dict | None = None) -> Path:
    """tmp/results/evidence.jsonl + oracle_report.jsonl, tmp/faults, tmp/config/decision.yaml."""
    res = tmp_path / "results"
    res.mkdir(parents=True)
    (res / "evidence.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    (res / "oracle_report.jsonl").write_text("".join(json.dumps(o) + "\n" for o in oracle), encoding="utf-8")
    cand = tmp_path / "faults" / "F04" / "candidates"
    cand.mkdir(parents=True)
    labels = {}
    for fname, (text, label) in (scripted or {}).items():
        (cand / fname).write_text(text, encoding="utf-8")
        labels[fname] = {"label": label, "label_source": "oracle-v1", "status": "oracle-v1 (hidden tests); pending"}
    (cand / "labels.json").write_text(json.dumps({"oracle_version": "oracle-v1", "candidates": labels}),
                                      encoding="utf-8")
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "decision.yaml").write_text("sensitive_paths:\n  - application.properties\n",
                                                       encoding="utf-8")
    return tmp_path


def _sid(text: str, fault="F04") -> str:
    return f"{fault}-scripted-" + hashlib.sha256(text.encode()).hexdigest()[:8]


# --------------------------------------------------------------------------- A4

def test_a4_decision_conflicts_between_collapsed_members_are_listed(tmp_path):
    text = "diff overfitting\n"
    cid = _sid(text)
    rows = [
        _row("f04-live-diag-1", cid, "2026-10-22T10:00:00+00:00", fault="F04", mode=("live", "scripted"),
             decision="AUTO_APPLY"),
        _row("f04-rule-scripted-1", cid, "2026-11-11T11:29:16+00:00", fault="F04", mode=("rule", "scripted"),
             decision="ESCALATE"),
    ]
    base = _world(tmp_path, rows, [], {"overfitting.diff": (text, "incorrect")})
    data, info = rm.build_dataset(base / "results" / "evidence.jsonl", base / "faults", {"sensitive_paths": SENSITIVE})
    assert len(data) == 1 and data[0]["decision"] == "ESCALATE"            # rule: the latest member represents
    conflicts = info["decision_conflicts"]
    assert len(conflicts) == 1
    c = conflicts[0]
    assert (c["cohort"], c["patch_id"], c["representative_run_id"]) == ("scripted", cid, "f04-rule-scripted-1")
    assert [(m["run_id"], m["decision"]) for m in c["members"]] == [("f04-live-diag-1", "AUTO_APPLY"),
                                                                   ("f04-rule-scripted-1", "ESCALATE")]
    files = rm.run(base / "results" / "evidence.jsonl", base / "faults", base / "config" / "decision.yaml")
    doc = json.loads(files["risk_estimation.json"])
    assert doc["decision_conflicts"] == conflicts
    assert "latest" in doc["collapse_rule"]
    assert doc["auto_apply_any_member"]["scripted"] == {"unsafe": 1, "labelled": 1}
    assert cid in files["risk_report.md"]


# --------------------------------------------------------------------------- A5

def test_a5_research_units_match_analyse_and_replay_duplicates_are_counted_separately(tmp_path):
    rows = [_row("live-run", "F06-live-1", "2026-11-10T05:05:34+00:00", sha="a" * 64, v0="fail", v1="not_run",
                 v2="not_run", v3="not_run", decision="REJECT"),
            _row("replay-run", "F06-replay-1", "2026-11-10T05:07:22+00:00", mode=("replay", "replay"), sha="a" * 64,
                 v0="fail", v1="not_run", v2="not_run", v3="not_run", decision="REJECT"),
            _row("other", "F06-live-1", "2026-11-10T06:00:00+00:00", sha="b" * 64)]
    base = _world(tmp_path, rows, [{"label": "correct", "occurrences": [{"run_id": "other",
                                                                          "candidate_id": "F06-live-1"}]}])
    import csv
    import io

    import analyse
    files_a, _ = analyse.analyse(base / "results" / "evidence.jsonl", base / "faults")
    llm_units_analyse = sum(1 for u in csv.DictReader(io.StringIO(files_a["units.csv"]))
                            if u["cohort"] == "llm" and not u["replay_duplicate_of"])
    _, info = rm.build_dataset(base / "results" / "evidence.jsonl", base / "faults", {"sensitive_paths": SENSITIVE})
    f = info["funnel"]["llm"]
    assert f["research_units"] == 2 and f["replay_duplicate_units"] == 1
    assert f["eligible_rows"] == 3
    doc = json.loads(rm.run(base / "results" / "evidence.jsonl", base / "faults",
                            base / "config" / "decision.yaml")["risk_estimation.json"])
    assert "research_units" in doc["population_definitions"]
    assert "replay" in doc["population_definitions"]["research_units"]
    assert doc["inputs"]["evidence_sha256_12"] == hashlib.sha256(
        (base / "results" / "evidence.jsonl").read_bytes()).hexdigest()[:12]
    assert all(not Path(s["path"]).is_absolute() for s in doc["source_artifacts"])
    cost = json.loads(vc.run(base / "results" / "evidence.jsonl", base / "faults", base / "config" / "decision.yaml",
                             base / "results")["validation_cost.json"])
    assert cost["inputs"]["evidence_sha256_12"] == doc["inputs"]["evidence_sha256_12"]
    assert cost["population_definitions"]["judged_patches"] == doc["population_definitions"]["judged_patches"]
    assert llm_units_analyse == f["research_units"] == 2


def test_gate_and_policy_versions_use_the_reported_population(tmp_path):
    sha = "a" * 64
    first = _row("early", "F06-live-1", "2026-11-10T05:05:34+00:00", sha=sha,
                 v1="fail", v2="not_run", v3="not_run", decision="REJECT")
    later = _row("late", "F06-live-1", "2026-11-10T06:00:00+00:00", sha=sha,
                 gates_version="gates-v2", policy_version="decide-v2+example")
    base = _world(tmp_path, [first, later], [{"label": "correct", "occurrences": [
        {"run_id": row["run_id"], "candidate_id": row["candidate_id"]} for row in (first, later)
    ]}])
    evidence, config = base / "results/evidence.jsonl", base / "config/decision.yaml"
    risk = json.loads(rm.run(evidence, base / "faults", config)["risk_estimation.json"])
    cost = json.loads(vc.run(evidence, base / "faults", config, base / "results")["validation_cost.json"])

    latest = {"gates_version": "gates-v2", "policy_version": "decide-v2+example", "n": 1}
    legacy = {"gates_version": "gates-v1 (legacy)", "policy_version": "unknown", "n": 1}
    single = {"mixed_versions": False, "counts": [latest]}
    assert risk["version_provenance"]["llm"]["judged_patch_representatives"] == single
    assert cost["cohorts"]["llm"]["judged_patch_version_provenance"] == single
    by_gate = {gate["gate"]: gate["version_provenance"] for gate in cost["cohorts"]["llm"]["timing"]}
    assert by_gate["V1"] == {"mixed_versions": True, "counts": [legacy, latest]}
    assert by_gate["V2"] == single


# --------------------------------------------------------------------------- A6

def test_a6_diagnosis_agreement_reason_is_derived_from_the_data(tmp_path):
    rows = [_row("r1", "F06-live-1", "2026-11-10T01:00:00+00:00", sha="c" * 64, diag_samples=3,
                 samples_disagree=False),
            _row("r2", "F06-live-1", "2026-11-10T02:00:00+00:00", sha="d" * 64, v1="fail", v2="not_run",
                 v3="not_run", decision="REJECT", diag_samples=1, samples_disagree=None)]
    base = _world(tmp_path, rows, [{"label": "correct", "occurrences": [{"run_id": "r1", "candidate_id": "F06-live-1"}]},
                                   {"label": "incorrect", "occurrences": [{"run_id": "r2",
                                                                           "candidate_id": "F06-live-1"}]}])
    doc = json.loads(rm.run(base / "results" / "evidence.jsonl", base / "faults",
                            base / "config" / "decision.yaml")["risk_estimation.json"])
    why = next(n for n in doc["model"]["not_used"] if n["id"] == "diagnosis_agreement")["reason"]
    assert "every run used one diagnosis sample" not in why
    assert "1 of 2" in why


def test_a6_v0_failure_statement_counts_unlabelled_units(tmp_path):
    rows = [_row("r1", "F06-live-1", "2026-11-10T01:00:00+00:00", sha="e" * 64, v0="fail", v1="not_run",
                 v2="not_run", v3="not_run", decision="REJECT"),
            _row("r2", "F06-live-1", "2026-11-10T02:00:00+00:00", sha="f" * 64, v0="fail", v1="not_run",
                 v2="not_run", v3="not_run", decision="REJECT"),
            _row("r3", "F06-live-1", "2026-11-10T03:00:00+00:00", sha="9" * 64)]
    oracle = [{"label": "invalid", "occurrences": [{"run_id": "r1", "candidate_id": "F06-live-1"}]},
              {"label": "correct", "occurrences": [{"run_id": "r3", "candidate_id": "F06-live-1"}]}]
    base = _world(tmp_path, rows, oracle)
    doc = json.loads(rm.run(base / "results" / "evidence.jsonl", base / "faults",
                            base / "config" / "decision.yaml")["risk_estimation.json"])
    observed = next(i["text"] for i in doc["interpretation"] if i["topic"] == "observed")
    assert "all labelled invalid" not in observed and "were all labelled invalid" not in observed
    assert "1 labelled invalid" in observed and "1 unlabelled" in observed
    cost = json.loads(vc.run(base / "results" / "evidence.jsonl", base / "faults", base / "config" / "decision.yaml",
                             base / "results")["validation_cost.json"])
    v0 = [s for s in cost["cohorts"]["llm"]["conclusions"] if s.startswith("V0")]
    assert v0 and "1 labelled invalid" in v0[0] and "1 unlabelled" in v0[0]
    assert "Those are labelled invalid" not in " ".join(cost["cohorts"]["llm"]["conclusions"])


def test_a6_scripted_label_source_is_read_from_labels_json(tmp_path):
    text = "diff correct\n"
    base = _world(tmp_path, [_row("r1", _sid(text), "2026-11-10T01:00:00+00:00", fault="F04",
                                  mode=("rule", "scripted"))], [], {"correct.diff": (text, "correct")})
    doc = json.loads(rm.run(base / "results" / "evidence.jsonl", base / "faults",
                            base / "config" / "decision.yaml")["risk_estimation.json"])
    src = doc["label_source"]["scripted"]
    assert "hand-assigned" not in src and "when the candidates were built" not in src
    assert "oracle-v1" in src


def test_versions_are_written_into_the_artifacts(tmp_path):
    base = _world(tmp_path, [_row("r1", "F06-live-1", "2026-11-10T01:00:00+00:00", sha="1" * 64)], [])
    risk = json.loads(rm.run(base / "results" / "evidence.jsonl", base / "faults",
                             base / "config" / "decision.yaml")["risk_estimation.json"])
    cost = json.loads(vc.run(base / "results" / "evidence.jsonl", base / "faults", base / "config" / "decision.yaml",
                             base / "results")["validation_cost.json"])
    assert risk["schema_version"] == 2 and risk["analysis_version"] == rm.ANALYSIS_VERSION
    assert cost["schema_version"] == 2 and cost["analysis_version"] == vc.ANALYSIS_VERSION


def test_cost_cross_reference_never_reads_the_code_checkouts_runs(tmp_path, monkeypatch):
    base = _world(tmp_path, [_row("r1", "F06-live-1", "2026-11-10T01:00:00+00:00", sha="1" * 64)], [])
    seen = []
    import analyse
    real = analyse.analyse

    def spy(evidence, faults_dir, runs_dir=None, *a, **k):
        seen.append(runs_dir)
        return real(evidence, faults_dir, runs_dir, *a, **k)

    monkeypatch.setattr(analyse, "analyse", spy)
    vc.run(base / "results" / "evidence.jsonl", base / "faults", base / "config" / "decision.yaml", base / "results")
    assert seen and all(r is None or Path(r).resolve().is_relative_to(tmp_path.resolve()) for r in seen)


def test_outputs_are_written_with_lf(tmp_path):
    base = _world(tmp_path, [_row("r1", "F06-live-1", "2026-11-10T01:00:00+00:00", sha="1" * 64)], [])
    out = tmp_path / "out"
    rm.main(["--evidence", str(base / "results" / "evidence.jsonl"), "--faults", str(base / "faults"),
             "--config", str(base / "config" / "decision.yaml"), "--out", str(out / "risk")])
    vc.main(["--evidence", str(base / "results" / "evidence.jsonl"), "--faults", str(base / "faults"),
             "--config", str(base / "config" / "decision.yaml"), "--results", str(base / "results"),
             "--out", str(out / "cost")])
    for p in out.rglob("*"):
        if p.is_file():
            assert b"\r\n" not in p.read_bytes(), p


# --------------------------------------------------------------------------- review fix-ups (P01-R3, R7, R8)

ADJ_HEADER = ("fault_id,candidate,oracle_label,reviewer_1,reviewer_1_label,reviewer_2,reviewer_2_label,final_label,"
              "notes\n# Two team members fill this in WITHOUT looking at policy decisions.\n# Status: PENDING.\n")


def _two_llm_patches(tmp_path, adjudication: str | None, scripted_status: str = "oracle-v1; two-person review pending"):
    text = "diff correct\n"
    rows = [_row("r1", "F06-live-1", "2026-11-10T01:00:00+00:00", sha="1" * 64),
            _row("r2", "F06-live-1", "2026-11-10T02:00:00+00:00", sha="2" * 64, v1="fail", v2="not_run",
                 v3="not_run", decision="REJECT"),
            _row("r3", _sid(text), "2026-11-10T03:00:00+00:00", fault="F04", mode=("rule", "scripted"))]
    oracle = [{"label": "correct", "occurrences": [{"run_id": "r1", "candidate_id": "F06-live-1"}]},
              {"label": "incorrect", "occurrences": [{"run_id": "r2", "candidate_id": "F06-live-1"}]}]
    base = _world(tmp_path, rows, oracle, {"correct.diff": (text, "correct")})
    lab = base / "faults" / "F04" / "candidates" / "labels.json"
    doc = json.loads(lab.read_text(encoding="utf-8"))
    for entry in doc["candidates"].values():
        entry["status"] = scripted_status
    lab.write_text(json.dumps(doc), encoding="utf-8")
    if adjudication is not None:
        (base / "docs").mkdir()
        (base / "docs" / "label_adjudication.csv").write_text(adjudication, encoding="utf-8")
    return json.loads(rm.run(base / "results" / "evidence.jsonl", base / "faults",
                             base / "config" / "decision.yaml")["risk_estimation.json"]), base


def test_r3_ai_label_review_status_is_read_from_the_adjudication_file(tmp_path):
    adj = ADJ_HEADER + "F06,F06-live-1,correct,A,correct,B,correct,correct,agreed\nF06,F06-live-1,incorrect,A,,B,,,\n"
    doc, _ = _two_llm_patches(tmp_path, adj)
    by = doc["label_source"]["independent_adjudication_by_cohort"]
    assert (by["llm"]["status"], by["llm"]["completed_rows"], by["llm"]["expected_rows"]) == ("incomplete", 1, 2)
    assert by["llm"]["source"] == "docs/label_adjudication.csv"
    assert (by["scripted"]["status"], by["scripted"]["pending"], by["scripted"]["labels"]) == ("pending", 1, 1)
    text = doc["label_source"]["independent_adjudication"]
    assert "1 of 2" in text and "AI" in text and "hand-built" in text
    lim = [x for x in doc["limitations"] if "two-person review" in x]
    assert len(lim) == 1 and "AI" in lim[0] and "hand-built" in lim[0]


def test_r3_missing_or_empty_review_records_are_unknown_or_pending_never_done(tmp_path):
    doc, _ = _two_llm_patches(tmp_path / "none", None, scripted_status="oracle-v1")
    by = doc["label_source"]["independent_adjudication_by_cohort"]
    assert by["llm"]["status"] == "not recorded (unknown)" and by["scripted"]["status"] == "not recorded (unknown)"
    text = doc["label_source"]["independent_adjudication"]
    assert "no labels.json status says a review is pending" not in text
    assert "not recorded (unknown)" in text
    assert any("two-person review" in x for x in doc["limitations"])
    doc, _ = _two_llm_patches(tmp_path / "empty", ADJ_HEADER)
    by = doc["label_source"]["independent_adjudication_by_cohort"]
    assert (by["llm"]["status"], by["llm"]["completed_rows"]) == ("pending", 0)
    assert "has no completed rows" in doc["label_source"]["independent_adjudication"]


def test_r7_diagnosis_agreement_reason_counts_recorded_values_outside_multi_sample_runs(tmp_path):
    rows = [_row("r1", "F06-live-1", "2026-11-10T01:00:00+00:00", sha="c" * 64, diag_samples=3,
                 samples_disagree=False),
            _row("r2", "F06-live-1", "2026-11-10T02:00:00+00:00", sha="d" * 64, diag_samples=1,
                 samples_disagree=False)]                       # a single-sample run that DID record the field
    oracle = [{"label": "correct", "occurrences": [{"run_id": "r1", "candidate_id": "F06-live-1"}]},
              {"label": "incorrect", "occurrences": [{"run_id": "r2", "candidate_id": "F06-live-1"}]}]
    base = _world(tmp_path, rows, oracle)
    doc = json.loads(rm.run(base / "results" / "evidence.jsonl", base / "faults",
                            base / "config" / "decision.yaml")["risk_estimation.json"])
    why = next(n for n in doc["model"]["not_used"] if n["id"] == "diagnosis_agreement")["reason"]
    assert "Elsewhere it is null" not in why
    assert "outside such runs it is recorded for 1 of 1" in why


def test_r8_cli_with_only_evidence_reads_and_writes_that_data_root(tmp_path, monkeypatch):
    code = tmp_path / "code"
    code.mkdir()
    monkeypatch.setattr(rm, "REPO", code)
    monkeypatch.setattr(vc, "REPO", code)
    base = _world(tmp_path / "D", [_row("r1", "F06-live-1", "2026-11-10T01:00:00+00:00", sha="1" * 64)],
                  [{"label": "correct", "occurrences": [{"run_id": "r1", "candidate_id": "F06-live-1"}]}])
    ev = str(base / "results" / "evidence.jsonl")
    assert rm.main(["--evidence", ev]) == 0
    assert vc.main(["--evidence", ev]) == 0
    assert list(code.iterdir()) == []
    risk = json.loads((base / "results" / "risk" / "risk_estimation.json").read_text(encoding="utf-8"))
    cost = json.loads((base / "results" / "cost" / "validation_cost.json").read_text(encoding="utf-8"))
    assert risk["funnel"]["llm"]["labelled_units"] == 1                    # the oracle report of D was used
    assert any(s["path"] == "config/decision.yaml" for s in risk["source_artifacts"])
    assert cost["inputs"]["labels_sha256_12"] == risk["inputs"]["labels_sha256_12"] is not None


def test_p01_integration_EVIDENCE_CONTRACT_1_unknown_inputs_are_not_exported_as_zero(tmp_path):
    """P01 cross-package review EVIDENCE-CONTRACT-1: new_findings.count is null when V3 produced no findings list
    and diff_lines is null for a binary patch. The risk output showed both as 0 ("New Semgrep findings 0" for a
    candidate that was never scanned). The exported inputs must keep null; the model's imputation is named."""
    rows = [_row("r1", "F06-live-1", "2026-11-01T10:00:00+00:00", sha="a" * 64),
            _row("r2", "F06-live-2", "2026-11-01T10:01:00+00:00", sha="b" * 64, decision="REJECT",
                 v1="fail", v2="not_run", v3="not_run", new_findings={"count": None, "max_severity": None}),
            _row("r3", "F06-live-3", "2026-11-01T10:02:00+00:00", sha="c" * 64, decision="REJECT",
                 v0="fail", v1="not_run", v2="not_run", v3="not_run", diff_lines=None,
                 new_findings={"count": None, "max_severity": None})]
    oracle = [{"fault_id": "F06", "label": "correct", "occurrences": [{"run_id": "r1", "candidate_id": "F06-live-1"}]}]
    root = _world(tmp_path, rows, oracle)
    out = tmp_path / "out"
    assert rm.main(["--evidence", str(root / "results" / "evidence.jsonl"), "--faults", str(root / "faults"),
                    "--config", str(root / "config" / "decision.yaml"), "--out", str(out)]) == 0
    doc = json.loads((out / "risk_estimation.json").read_text(encoding="utf-8"))
    by = {c["candidate_id"]: c for c in doc["candidates"]}
    scanned, unscanned, binary = by["F06-live-1"], by["F06-live-2"], by["F06-live-3"]
    assert scanned["inputs"]["new_findings_count"] == 0 and scanned["feature_imputed"] == []
    assert unscanned["inputs"]["new_findings_count"] is None          # never 0 for an unexecuted scan
    assert unscanned["feature_imputed"] == ["new_findings_count"]
    assert binary["inputs"]["diff_lines"] is None and binary["inputs"]["new_findings_count"] is None
    assert binary["feature_imputed"] == ["new_findings_count", "diff_lines"]
