"""Tests for tools/export_ui_data.py ensuring data integrity and safety."""
from __future__ import annotations

import json
from pathlib import Path
import pytest

from tools import export_ui_data
from test_export_ui_data_p01 import root  # noqa: F401  (synthetic data-root fixture)

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_export_ui_data_snapshot_validity(root, tmp_path):  # noqa: F811
    # P01: this test used to export the checkout's own results/ and runs/, so it failed on a clean checkout and
    # read live evidence. It now exports a synthetic data root built in tmp_path; every assertion is kept, except
    # that the pooled 'gate_stats' (audit X3) is replaced by the cohort-separated 'gate_stats_by_cohort'.
    out_file = tmp_path / "snapshot.json"
    export_ui_data.export_all([out_file], evidence=root / "results" / "evidence.jsonl", runs_dir=root / "runs",
                              faults_dir=root / "faults", results_dir=root / "results",
                              acceptance_path=root / "docs" / "audit" / "acceptance.json")

    assert out_file.is_file()
    data = json.loads(out_file.read_text(encoding="utf-8"))

    # Required top-level keys
    assert "metadata" in data
    assert "runs" in data
    assert "candidates" in data
    assert "case_studies" in data
    assert "policies" in data
    assert "gate_stats_by_cohort" in data
    assert "acceptance" in data

    # Verify metadata
    meta = data["metadata"]
    assert meta["total_runs_recorded"] > 0
    assert meta["total_units"] > 0
    assert meta["scripted_units_count"] > 0
    assert meta["llm_units_count"] > 0
    # Cohorts must be separate
    assert meta["scripted_units_count"] + meta["llm_units_count"] == meta["total_units"]

    # Verify runs structure
    runs = data["runs"]
    assert len(runs) > 0
    for r in runs[:5]:
        assert "run_id" in r
        assert "timeline_stages" in r
        assert len(r["timeline_stages"]) == 10  # 10 pipeline stages

    # Verify candidates
    candidates = data["candidates"]
    assert len(candidates) > 0
    for c in candidates[:10]:
        assert "candidate_id" in c
        assert "run_id" in c
        assert c["cohort"] in ("scripted", "llm")
        assert "gates" in c
        assert "decision" in c
        if c.get("offline_oracle_label"):
            assert "offline_oracle_note" in c


def test_research_extension_missing_file_is_reported_not_invented(tmp_path):
    out = export_ui_data.load_research_extension(tmp_path, "risk_estimation")
    assert out["available"] is False and "data" not in out
    assert "python -m tools.risk_model" in out["reason"]


def test_research_extension_rejects_wrong_schema(tmp_path):
    (tmp_path / "cost").mkdir()
    (tmp_path / "cost" / "validation_cost.json").write_text(
        json.dumps({"analysis": "validation_cost", "schema_version": 99}), encoding="utf-8")
    out = export_ui_data.load_research_extension(tmp_path, "validation_cost")
    assert out["available"] is False and "schema_version" in out["reason"]


def test_research_extension_copies_the_analysis_output_unchanged(tmp_path):
    # P01: the expected schema_version is read from the exporter instead of the literal 1: risk/cost schema 1 files
    # were built on the v1 population (replay duplicates counted) and are deliberately no longer accepted.
    # P01-R4: a file is copied only when the inputs it records match the snapshot's (evidence, exclusion manifest,
    # oracle report, labels); called without the snapshot's inputs it cannot be verified and is refused (this test
    # used to rely on that fail-open path). The copy itself must still be byte-for-byte unchanged.
    version = export_ui_data.RESEARCH_EXTENSIONS["risk_estimation"][2]
    inputs = {"evidence_sha256_12": "0123456789ab", "exclusions_sha256_12": None,
              "oracle_report_sha256_12": "ba9876543210", "labels_sha256_12": None}
    doc = {"analysis": "risk_estimation", "schema_version": version, "inputs": inputs,
           "empirical": {"estimates": [{"estimate": 0.5}]}}
    (tmp_path / "risk").mkdir()
    (tmp_path / "risk" / "risk_estimation.json").write_text(json.dumps(doc), encoding="utf-8")
    out = export_ui_data.load_research_extension(tmp_path, "risk_estimation", dict(inputs))
    assert out["available"] is True and out["data"] == doc and len(out["sha256_12"]) == 12
    assert export_ui_data.load_research_extension(tmp_path, "risk_estimation")["available"] is False


def test_snapshot_extensions_match_backend_outputs(root, tmp_path):  # noqa: F811
    # P01-R9: this test exported the checkout's real results/ and, after P01, accepted either outcome, so the
    # 'copied unchanged' path never ran on any data. It now builds the risk and cost outputs with their own
    # generators on a synthetic data root and checks that the snapshot carries them unchanged.
    from tools import risk_model, validation_cost
    (root / "config").mkdir()
    (root / "config" / "decision.yaml").write_text("sensitive_paths:\n  - application.properties\n",
                                                   encoding="utf-8")
    ev, faults, cfg = root / "results" / "evidence.jsonl", root / "faults", root / "config" / "decision.yaml"
    risk_model.write_outputs(risk_model.run(ev, faults, cfg), root / "results" / "risk")
    validation_cost.write_outputs(validation_cost.run(ev, faults, cfg, root / "results"), root / "results" / "cost")
    out_file = tmp_path / "snapshot.json"
    export_ui_data.export_all([out_file], evidence=ev, runs_dir=root / "runs", faults_dir=faults,
                              results_dir=root / "results",
                              acceptance_path=root / "docs" / "audit" / "acceptance.json")
    snap = json.loads(out_file.read_text(encoding="utf-8"))
    for key, rel in (("risk_estimation", "risk/risk_estimation.json"), ("validation_cost", "cost/validation_cost.json")):
        backend = json.loads((root / "results" / rel).read_text(encoding="utf-8"))
        assert snap[key]["available"] is True, snap[key].get("reason")
        assert snap[key]["data"] == backend
    # no model feature is an oracle-only field
    feats = snap["risk_estimation"]["data"]["model"]["features"]
    assert not {"top1_hit", "top3_hit", "oracle_localisation", "label", "oracle_label"} & set(feats)


def test_timeline_stages_accuracy():
    run_json = {"run_id": "test-run", "fault_id": "F06"}
    incident = {"rule": "probe_mismatch", "endpoint": "/api/orders/2/discount", "evidence": ["err"]}
    diagnosis = {"provider_mode": "live", "causes": [{"file": "OrderService.java"}]}
    candidates = [{
        "candidate_id": "c1",
        "gates": {"V0": {"status": "pass"}, "V1": {"status": "pass"}},
        "decision": {"decision": "AUTO_APPLY"}
    }]
    deploy = {"new_image": "order-service:test", "outcome": "promoted"}
    rollback = None

    stages = export_ui_data.build_timeline_stages(run_json, incident, diagnosis, candidates, deploy, rollback)
    assert len(stages) == 10
    stage_ids = [s["id"] for s in stages]
    assert stage_ids == [
        "detection", "incident_evidence", "diagnosis", "candidate_generation",
        "validation", "decision", "approval", "deployment", "recovery", "evidence"
    ]
    # Check detection is pass
    assert stages[0]["status"] == "pass"
    # Check deployment is pass
    assert stages[7]["status"] == "pass"
    # Check recovery is pass
    assert stages[8]["status"] == "pass"
