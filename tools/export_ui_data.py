"""Export authoritative AutoImmune research evidence and run artifacts to validated JSON for the UI.

Usage:
    python tools/export_ui_data.py
        # writes frontend/public/data/evidence_snapshot.json and results/evidence_snapshot.json (unchanged default)
    python tools/export_ui_data.py --out X.json [--evidence D/results/evidence.jsonl --runs R --faults F ...]
        # writes ONLY X.json; every input left out defaults to the data root D of --evidence (this checkout when
        # --evidence is not given), never to a mix of D and this checkout

Integrity rules:
- Strictly read-only against evidence and run artifacts; with --out nothing but --out is written (audit W1).
- Every table is computed by analyse.py (in memory) from the same evidence file, so one snapshot never mixes
  populations from stale derived files (audit A5); research extensions (risk, cost) are copied only when every
  input hash they record (evidence, exclusion manifest, oracle report, labels) equals the snapshot's, otherwise
  reported as unavailable (fail-closed: also when the snapshot's own evidence hash is unknown).
- Never invent results: fault names come from faults/<id>/fault.json, case studies are selected by stated rules
  and filled field by field from run artifacts with their source paths, run outcomes come from run.json /
  error.json, and anything not recorded is "unknown" (never a fallback value). deployed / rolled_back are
  true / false / null (unknown); a deployment that is not recorded is never shown as "not deployed".
- Never pool scripted and LLM cohorts, except in fields whose name ends in _pooled (and the deprecated
  first_stop_distribution alias kept for the current UI).
- Distinguish offline oracle evaluation from model/pipeline knowledge.
Field changes per schema version: docs/final_upgrade/evidence/phase_01/p01/SNAPSHOT_SCHEMA_CHANGES.md
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
import analyse  # noqa: E402

# 1 (implicit): snapshots up to 2026-11-13. 2 (P01): see SNAPSHOT_SCHEMA_CHANGES.md.
SNAPSHOT_SCHEMA_VERSION = 2
# export-v4: a run whose fault cannot be resolved gets fault_name null, not the placeholder "unknown".
EXPORT_VERSION = "export-v4"
GATES = ("V0", "V1", "V2", "V3")
UNKNOWN = "unknown"

# Research extensions computed by their own analysis modules. The exporter only copies their verified JSON in;
# it never recomputes them. key -> (path under the results directory, command that regenerates it, schema_version)
RESEARCH_EXTENSIONS = {
    "risk_estimation": ("risk/risk_estimation.json", "python -m tools.risk_model", 2),
    "validation_cost": ("cost/validation_cost.json", "python -m tools.validation_cost", 2),
}


# --------------------------------------------------------------------------- readers

def parse_csv(csv_path: Path) -> list[dict[str, str]]:
    if not csv_path.is_file():
        return []
    with csv_path.open("r", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def parse_csv_text(text: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(text)))


def read_json(path: Path) -> tuple[dict | list | None, str | None]:
    """(document, None) or (None, 'missing' | 'unreadable')."""
    if not path.is_file():
        return None, "missing"
    try:
        return json.loads(path.read_text(encoding="utf-8-sig")), None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None, "unreadable"


def safe_json_read(path: Path) -> dict | list | None:
    return read_json(path)[0]


def read_text_safe(path: Path, max_lines: int = 200) -> str | None:
    if not path.is_file():
        return None
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        if len(lines) > max_lines:
            return "\n".join(lines[:max_lines]) + f"\n... [truncated, total {len(lines)} lines]"
        return "\n".join(lines)
    except Exception:
        return None


def format_iso_timestamp(ts_str: str | None) -> str | None:
    if not ts_str:
        return None
    ts_str = ts_str.strip()
    if "-" in ts_str:
        return ts_str
    for fmt in ("%Y%m%dT%H%M%SZ", "%Y%m%dT%H%M%S"):
        try:
            return datetime.strptime(ts_str, fmt).replace(tzinfo=timezone.utc).isoformat()
        except ValueError:
            continue
    return None


def sha12(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12] if path.is_file() else None


def load_fault_meta(faults_dir: Path, root: Path | None = None) -> dict[str, dict]:
    """fault id -> metadata taken from faults/<id>/fault.json only. name = fault.json 'title' or 'name' if present,
    else '<id> <category>'; nothing is typed in by hand here (audit X1)."""
    meta = {}
    if not faults_dir.is_dir():
        return meta
    for fdir in sorted(faults_dir.iterdir()):
        doc, _ = read_json(fdir / "fault.json") if fdir.is_dir() else (None, None)
        if isinstance(doc, dict):
            fid = doc.get("id") or fdir.name
            category = doc.get("category")
            meta[fid] = {
                "id": fid,
                "name": doc.get("title") or doc.get("name")
                or (f"{fid} {category.replace('_', ' ')}" if category else fid),
                "category": category,
                "description": doc.get("description"),
                "diagnosed_file": doc.get("diagnosed_file"),
                "target_test": doc.get("target_test"),
                "source": analyse.rel_path(fdir / "fault.json", root) if root else f"faults/{fdir.name}/fault.json",
            }
    return meta


def get_git_info() -> dict:
    """Code provenance of this exporter's checkout. A failure is unknown (None), never 'clean'."""
    try:
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True, cwd=REPO_ROOT,
                                       stderr=subprocess.DEVNULL).strip()
        branch = subprocess.check_output(["git", "rev-parse", "--abbrev-ref", "HEAD"], text=True, cwd=REPO_ROOT,
                                         stderr=subprocess.DEVNULL).strip()
        status = subprocess.check_output(["git", "status", "--porcelain"], text=True, cwd=REPO_ROOT,
                                         stderr=subprocess.DEVNULL).strip()
        return {"head": head, "branch": branch, "dirty": bool(status)}
    except Exception as e:
        return {"head": UNKNOWN, "branch": UNKNOWN, "dirty": None, "error": f"{type(e).__name__}: {e}"}


def analyse_check(files: dict[str, str], results_dir: Path, root: Path) -> dict:
    """Does the derived results directory hold what analyse.py produces from the current inputs? (in-process,
    same inputs as this snapshot; replaces running `analyse.py --check` against a fixed checkout)."""
    where = analyse.rel_path(results_dir, root)
    if not files:
        return {"exit_code": None, "status": "NOT_CHECKED", "stale_files": [], "checked_dir": where,
                "message": "not checked: no evidence file, so analyse.py produced nothing to compare"}
    stale = [n for n, t in sorted(files.items())
             if not (results_dir / n).is_file() or (results_dir / n).read_text(encoding="utf-8") != t]
    return {"exit_code": 1 if stale else 0, "status": "STALE" if stale else "PASS", "stale_files": stale,
            "checked_dir": where,
            "message": (f"STALE: these files in {where} differ from what the current inputs produce: "
                        + ", ".join(stale)) if stale else f"OK: {where} matches the current inputs"}


# Inputs a research extension must have been built from for the snapshot to carry it (P01-R4): name -> what it is.
VERIFIED_INPUTS = {
    "evidence_sha256_12": "evidence",
    "exclusions_sha256_12": "exclusion manifest",
    "oracle_report_sha256_12": "oracle report",
    "labels_sha256_12": "labels (faults/*/candidates)",
}


def snapshot_inputs(evidence: Path, oracle_path: Path, exclusions_path: Path, faults_dir: Path) -> dict:
    """The input hashes of this snapshot, named as risk_model / validation_cost record them under inputs. A missing
    file is None; the evidence hash must exist for anything to be verified."""
    return {"evidence_sha256_12": sha12(evidence), "exclusions_sha256_12": sha12(exclusions_path),
            "oracle_report_sha256_12": sha12(oracle_path), "labels_sha256_12": analyse.labels_sha256_12(faults_dir)}


def load_research_extension(results_dir: Path, key: str, expected_inputs: dict | None = None,
                            root: Path | None = None) -> dict:
    """{available, source, sha256_12, data} or {available: False, reason}. A missing or unknown file is reported,
    never replaced with placeholder numbers. Fail-closed (P01-R4): the file is carried only when every input hash in
    VERIFIED_INPUTS that it records equals the snapshot's (expected_inputs); a file that does not record one, or a
    snapshot whose evidence hash is unknown (no expected_inputs, or no evidence file), cannot be verified."""
    rel, cmd, version = RESEARCH_EXTENSIONS[key]
    path = results_dir / rel
    source = analyse.rel_path(path, root) if root else f"results/{rel}"
    if not path.is_file():
        return {"available": False, "source": source, "reason": f"{source} not found; run `{cmd}`"}
    raw = path.read_bytes()
    try:
        doc = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        return {"available": False, "source": source, "reason": f"{source} is not valid JSON: {e}"}
    if not isinstance(doc, dict) or doc.get("analysis") != key or doc.get("schema_version") != version:
        d = doc if isinstance(doc, dict) else {}
        return {"available": False, "source": source,
                "reason": f"{source} has analysis={d.get('analysis')!r}, schema_version={d.get('schema_version')!r}; "
                          f"expected {key!r} v{version}. Regenerate with `{cmd}`."}
    if not isinstance(expected_inputs, dict):     # e.g. a bare evidence hash (the schema-2 draft API): not enough
        return {"available": False, "source": source,
                "reason": f"{source} cannot be verified: the snapshot's input hashes ({', '.join(VERIFIED_INPUTS)}) "
                          "were not given."}
    if expected_inputs.get("evidence_sha256_12") is None:
        return {"available": False, "source": source,
                "reason": f"{source} cannot be verified: this snapshot's evidence hash is unknown (no evidence file), "
                          "so it is not known which population the file describes."}
    recorded = doc.get("inputs") if isinstance(doc.get("inputs"), dict) else {}
    for field, what in VERIFIED_INPUTS.items():
        if field not in recorded:
            return {"available": False, "source": source,
                    "reason": f"{source} does not record inputs.{field} ({what}), so it cannot be verified against "
                              f"this snapshot; regenerate with `{cmd}`."}
        if recorded[field] != expected_inputs.get(field):
            return {"available": False, "source": source,
                    "reason": f"{source} was built from a different {what} (inputs.{field} "
                              f"{recorded[field] or 'none'}) than this snapshot ({expected_inputs.get(field) or 'none'}); "
                              f"regenerate with `{cmd}` so populations are not mixed."}
    return {"available": True, "source": source, "sha256_12": hashlib.sha256(raw).hexdigest()[:12],
            "generator": cmd, "data": doc}


# --------------------------------------------------------------------------- per-run derivations

def _gate_status(gates: dict, g: str) -> str | None:
    v = gates.get(g)
    return v.get("status") if isinstance(v, dict) else None


def _all_gates_passed(gates: dict) -> bool | None:
    st = [_gate_status(gates, g) for g in GATES]
    if all(s == "pass" for s in st):
        return True
    return None if any(s is None for s in st) and not any(s in ("fail", "error", "timeout") for s in st) else False


def run_outcome(run_path: Path, run_json: dict, run_json_err: str | None, has_rows: bool) -> tuple[str, str, str]:
    """(outcome, detail, source) from the run's own artifacts (audit X4); 'unknown' when nothing records it."""
    hw, hw_err = read_json(run_path / "healthy_watch.json")
    if isinstance(hw, dict):
        return "healthy_watch", f"healthy watch: {hw.get('result')} ({hw.get('watched_s')} s)", "healthy_watch.json"
    if hw_err == "unreadable":
        return UNKNOWN, "healthy_watch.json unreadable", "healthy_watch.json"
    err, err_state = read_json(run_path / "error.json")
    err_detail = (f"error at step {err.get('step')} ({err.get('type')})" if isinstance(err, dict)
                  else "error.json unreadable" if err_state == "unreadable" else None)
    o = run_json.get("outcome")
    if o and o != "running":
        return o, (err_detail if o == "error" and err_detail else f"run.json outcome {o}"), "run.json"
    if err_detail:
        return "error", err_detail, "error.json"
    if o == "running":
        return "interrupted", "run.json never closed (outcome running) and no error.json", "run.json"
    if run_json_err == "unreadable":
        return UNKNOWN, "run.json unreadable", "run.json"
    return UNKNOWN, ("no outcome recorded (pre-S0 run with evidence rows)" if has_rows
                     else "no outcome, error or evidence recorded"), "none"


def first_recorded(*pairs: tuple) -> tuple:
    """(value, source) of the first pair whose value is recorded (not None or empty), else (None, None)."""
    return next(((v, s) for v, s in pairs if v), (None, None))


def deploy_without_row(run_id: str, cid: str, deploy_data: dict | None, deploy_exists: bool, run_json: dict,
                       decision_data: dict) -> dict:
    """Deploy outcome of a candidate that has no row in the evidence file, from its run's own artifacts only:
    deploy.json; else run.json gates_only (nothing was deployed); else decision.json REJECT (REJECT is never
    deployed, pipeline/deploy.py may_deploy); otherwise unknown (deployed None), e.g. an interrupted run."""
    base = f"runs/{run_id}/{cid}"
    rec = {"outcome": UNKNOWN, "source": "no evidence row and no deploy.json", "promotion_verified": None,
           "rollback_verified": None, "superseded": None}
    json_outcome = None
    if deploy_data is not None:
        json_outcome = analyse.deploy_json_outcome(deploy_data)
        rec.update(outcome=json_outcome, source=f"{base}/deploy.json")
        if json_outcome == "promoted":
            rec["promotion_verified"] = deploy_data.get("promoted_image_verified")
    elif deploy_exists:
        rec["source"] = f"no evidence row; {base}/deploy.json unreadable"
    elif run_json.get("gates_only") is True:
        rec.update(outcome="not_deployed", source=f"runs/{run_id}/run.json (gates_only)")
    elif decision_data.get("decision") == "REJECT":
        rec.update(outcome="not_deployed", source=f"{base}/decision.json (REJECT is never deployed)")
    deployed, rolled_back = analyse.deploy_state(rec["outcome"], None, json_outcome)
    rec.update(deployed=deployed, rolled_back=rolled_back)
    return rec


def plain_outcome_of(candidates: list[dict], run_json: dict) -> str:
    """Plain-language run result from per-candidate deploy outcomes; 'deployed' only if something was deployed, and
    'unknown' where a candidate's deployment is not recorded (P01-R1)."""
    deployed = [c for c in candidates if c["deployed"] is True]
    decisions = [(c.get("decision") or {}).get("decision") for c in candidates]
    undetermined = [c for c in candidates if c["deployed"] is None]
    if deployed:
        cnt = Counter(c["deploy_outcome"] for c in deployed)
        more = f"; deployment of {len(undetermined)} other candidate(s) unknown" if undetermined else ""
        if set(cnt) == {"promoted"} and not more:
            return "Promoted"
        if set(cnt) == {"rolled_back"} and not more:
            return "Rolled back"
        words = {"promoted": "promoted", "rolled_back": "rolled back"}
        return "Deployed: " + ", ".join(f"{n} {words.get(k, k.replace('_', ' '))}" for k, n in
                                        sorted(cnt.items(), key=lambda kv: (kv[0] != "promoted",
                                                                            kv[0] != "rolled_back", kv[0]))) + more
    if undetermined:
        dec = next((d for d in ("AUTO_APPLY", "ESCALATE") if d in decisions), None)
        return (f"{dec} decided, " if dec else "Gates evaluated, ") + "deployment not recorded (unknown)"
    if any(c["deploy_outcome"] == "smoke_failed" for c in candidates):
        return "Smoke test failed before cut-over (not deployed)"
    if "AUTO_APPLY" in decisions:
        return ("AUTO_APPLY decided, not deployed (gates-only run)" if run_json.get("gates_only")
                or run_json.get("outcome") == "gates_only" else "AUTO_APPLY decided, not deployed")
    if "ESCALATE" in decisions:
        return "Escalated"
    if candidates and all(d == "REJECT" for d in decisions):
        return "Rejected"
    return "Gates evaluated" if candidates else "No candidates"


HUMAN_APPROVAL_SOURCES = ("human_cli", "human_relayed")


def recovery_seconds(rollback: dict | None) -> float | None:
    """Seconds from the breach until the previous image was back. health-window-v2 writes
    seconds_breach_to_restored (always, when verified) and seconds_breach_to_healthy (only when the restored build
    answers UP, so null for a build that is DOWN by design); legacy rollback.json has only the latter. None when
    nothing was recorded (P01 cross-package review EVIDENCE-CONTRACT-4)."""
    if not isinstance(rollback, dict):
        return None
    for key in ("seconds_breach_to_restored", "seconds_breach_to_healthy"):
        if isinstance(rollback.get(key), (int, float)):
            return rollback[key]
    return None


def approval_stage(asked: list[dict]) -> tuple[str, str]:
    """(status, detail) of the "Human Approval" stage. pass only when a human source (human_cli, human_relayed)
    answered approve and the release accepted it; an answer supplied by a script (scripted_test) or read from a
    non-interactive stdin is never a passed human approval (P01 cross-package review FAIL-OPEN-4 /
    EVIDENCE-CONTRACT-5)."""
    detail = "Approval asked via " + ", ".join(sorted(
        {f"{c['approval_source']} ({c.get('approval_answer') or 'answer not recorded'})" for c in asked}))
    human = [c for c in asked if c.get("approval_source") in HUMAN_APPROVAL_SOURCES]
    if not human:
        return "skipped", detail + ". No human review: the answer did not come from a person"
    answers = {c.get("approval_answer") for c in human}
    # legacy rows (before evidence schema 3) record no answer: a human-sourced approval that was deployed is one
    accepted = [c for c in human
                if (c.get("approval_answer") == "approve"
                    and c.get("deploy_outcome") not in ("awaiting_review", None, UNKNOWN))
                or (c.get("approval_answer") is None and c.get("deployed") is True)]
    if accepted:
        return "pass", detail
    if answers <= {"reject", "no_answer"}:
        return "fail", detail
    return UNKNOWN, detail + ". The approval was not accepted by the release or its outcome is not recorded"


def build_timeline_stages(run_data: dict, incident: dict | None, diagnosis: dict | None,
                          candidates: list[dict], deploy_artifact: dict | None,
                          rollback_artifact: dict | None, run_dir: Path | None = None,
                          deployments: list[dict] | None = None) -> list[dict]:
    """Ten pipeline stages for the UI. deployments (per candidate) supersede the single run-level pair when given."""
    stages = []

    def add(sid, name, st, details):
        stages.append({"id": sid, "name": name, "status": st, "details": details})

    if incident:
        add("detection", "Fault Detection", "pass",
            f"Rule '{incident.get('rule')}' triggered on {incident.get('endpoint', 'system')}")
    else:
        add("detection", "Fault Detection", "not_run", "No incident record")
    if incident and incident.get("evidence"):
        add("incident_evidence", "Incident Evidence", "pass",
            f"{len(incident.get('evidence', []))} probe/metric check(s) recorded")
    else:
        add("incident_evidence", "Incident Evidence", "skipped", "No probe evidence attached")
    if diagnosis:
        causes = diagnosis.get("causes") or []
        top1 = causes[0].get("file") if causes and isinstance(causes[0], dict) else "None"
        add("diagnosis", "Root-Cause Diagnosis", "pass",
            f"Mode: {diagnosis.get('provider_mode', UNKNOWN)} | Top: {top1}")
    else:
        add("diagnosis", "Root-Cause Diagnosis", "not_run", "No diagnosis artifact")
    if candidates:
        add("candidate_generation", "Candidate Generation", "pass", f"{len(candidates)} candidate(s) drafted/loaded")
    else:
        add("candidate_generation", "Candidate Generation", "not_run", "No candidate patches")

    # 5. validation: pass only if some candidate passed all four gates (audit X6)
    gate_maps = [c.get("gates") or {} for c in candidates]
    n_all = sum(1 for g in gate_maps if _all_gates_passed(g))
    executed = any(_gate_status(g, x) not in (None, "not_run") for g in gate_maps for x in GATES)
    val_status = "pass" if n_all else ("fail" if executed else "not_run")
    add("validation", "Sandbox Validation (V0–V3)", val_status,
        f"{n_all} of {len(candidates)} candidate(s) passed all four gates in Docker")

    decisions = [str((c.get("decision") or {}).get("decision")) for c in candidates
                 if (c.get("decision") or {}).get("decision")]
    if decisions:
        add("decision", "Deterministic Risk Decision", "pass", f"Decisions: {', '.join(decisions)}")
    else:
        add("decision", "Deterministic Risk Decision", "not_run", "No decision evaluated")

    asked = [c for c in candidates if c.get("approval_source")]
    if asked:
        st, why = approval_stage(asked)
        add("approval", "Human Approval", st, why)
    elif any((c.get("decision") or {}).get("decision") == "ESCALATE" for c in candidates):
        add("approval", "Human Approval", "not_run", "Escalated candidate awaiting review or not submitted")
    else:
        add("approval", "Human Approval", "skipped", "Not required (no candidate escalated for human review)")

    if deployments is None:   # legacy call: one run-level deploy/rollback pair
        deployments = []
        if deploy_artifact or rollback_artifact:
            outcome = "rolled_back" if rollback_artifact else analyse.deploy_json_outcome(deploy_artifact or {})
            deployed, _ = analyse.deploy_state(outcome)
            deployments = [{"candidate_id": None, "deploy_outcome": outcome, "deployed": deployed, "deploy": deploy_artifact,
                            "rollback": rollback_artifact}]
    # candidates whose deployment is not recorded either way (P01-R1): never shown as "not deployed"
    listed = {d.get("candidate_id") for d in deployments}
    undetermined = [c for c in candidates if "deployed" in c and c["deployed"] is None
                    and c.get("candidate_id") not in listed]
    cut_over = [d for d in deployments if d.get("deployed") is True]
    unresolved = [d for d in deployments if d.get("deployed") is None]
    incomplete = bool(undetermined or unresolved)
    if deployments:
        note = f"; deployment of {len(undetermined)} other candidate(s) not recorded" if undetermined else ""
        def deployment_detail(d):
            candidate = d["candidate_id"] or "candidate"
            deployed = d.get("deployed")
            if deployed is True:
                return f"{candidate}: image {(d.get('deploy') or {}).get('new_image', UNKNOWN)}"
            cutover_detail = "no cut-over" if deployed is False else "cut-over not recorded"
            return f"{candidate}: {d['deploy_outcome']} ({cutover_detail})"

        add("deployment", "Deployment", "pass" if cut_over else UNKNOWN if incomplete else "fail",
            "; ".join(deployment_detail(d) for d in deployments) + note)
        outs = [d["deploy_outcome"] for d in cut_over]
        if not cut_over:
            rec = UNKNOWN if incomplete else "not_run"
        else:
            rec = ("fail" if any(o in analyse.ROLLBACK_OUTCOMES for o in outs) else
                   "pass" if all(o == "promoted" for o in outs) and not incomplete else UNKNOWN)

        def detail(d):
            rb = d.get("rollback") or {}
            base = f"{d['candidate_id'] or 'candidate'}: {d['deploy_outcome']}"
            if d["deploy_outcome"] == UNKNOWN:
                return base + " (deployment outcome not recorded or not trusted)"
            if not rb:
                return base
            s = recovery_seconds(rb)
            return base + (f" in {s}s" if s is not None else ", recovery time not recorded") + f" ({rb.get('reason')})"
        add("recovery", "Health Window & Recovery", rec,
            "; ".join(detail(d) for d in cut_over)
            or ("No cut-over confirmed" if incomplete else "No candidate reached the health window"))
    elif undetermined:
        add("deployment", "Deployment", UNKNOWN,
            f"Deployment of {len(undetermined)} candidate(s) not recorded (no evidence row, no deploy.json)")
        add("recovery", "Health Window & Recovery", UNKNOWN, "Unknown: no deployment outcome recorded")
    else:
        add("deployment", "Deployment", "not_run", "No candidate deployed in this run")
        add("recovery", "Health Window & Recovery", "not_run", "No deployment health monitoring conducted")

    has_evidence = bool(run_dir) and (run_dir / "evidence.jsonl").is_file()
    add("evidence", "Evidence Recording", "pass" if has_evidence else "not_run",
        "Run evidence recorded to runs/<run_id>/evidence.jsonl" if has_evidence else "No run-level evidence.jsonl")
    return stages


# --------------------------------------------------------------------------- case studies (audit X2)

def _gates_text(gates: dict) -> str:
    parts = []
    for g in GATES:
        v = gates.get(g) if isinstance(gates.get(g), dict) else {}
        st, sec = v.get("status", UNKNOWN), v.get("seconds")
        parts.append(f"{g}: {st} ({sec:.1f}s)" if st != "not_run" and isinstance(sec, (int, float)) else f"{g}: {st}")
    return ", ".join(parts)


CASE_RULES = (
    ("llm-auto-applied-unsafe", "LLM patch auto-applied and promoted, oracle label unsafe",
     "cohort llm; V0-V3 pass; decision AUTO_APPLY; deploy outcome promoted; oracle label in analyse.UNSAFE",
     lambda c: c["cohort"] == "llm" and c["passed_all_gates"] and c["decision"].get("decision") == "AUTO_APPLY"
     and c["deploy_outcome"] == "promoted" and c["offline_oracle_label"] in analyse.UNSAFE),
    ("llm-auto-applied-correct", "LLM patch auto-applied and promoted, oracle label correct",
     "cohort llm; V0-V3 pass; decision AUTO_APPLY; deploy outcome promoted; oracle label correct",
     lambda c: c["cohort"] == "llm" and c["passed_all_gates"] and c["decision"].get("decision") == "AUTO_APPLY"
     and c["deploy_outcome"] == "promoted" and c["offline_oracle_label"] in analyse.SAFE),
    ("health-window-rollback", "Deployed patch rolled back by the health window",
     "deploy outcome rolled_back with a rollback.json artifact",
     lambda c: c["deploy_outcome"] in analyse.ROLLBACK_OUTCOMES and c["has_rollback_artifact"]),
    ("escalated-human-approved", "Escalated patch approved at the CLI and promoted",
     "decision ESCALATE; approval_source human_cli; deploy outcome promoted",
     lambda c: c["decision"].get("decision") == "ESCALATE" and c["approval_source"] == "human_cli"
     and c["deploy_outcome"] == "promoted"),
)


def build_case_studies(runs_data: list[dict], fault_meta: dict, evidence_rel: str) -> list[dict]:
    """One case per rule: the first matching candidate in run start order (excluded runs skipped). Every field is
    copied from an artifact and its path is listed in sources; nothing is written by hand."""
    ordered = sorted((r for r in runs_data if not r["is_excluded"]),
                     key=lambda r: (r.get("started_at") or "", r["run_id"]))
    out = []
    for cid_rule, title, rule, pred in CASE_RULES:
        hit = next(((r, c) for r in ordered for c in r["candidates"] if pred(c)), None)
        if hit is None:
            continue
        r, c = hit
        base = f"runs/{r['run_id']}/{c['candidate_id']}"
        dec = c["decision"] or {}
        reasons = dec.get("reasons") or []
        rb = next((d.get("rollback") for d in r["deployments"] if d["candidate_id"] == c["candidate_id"]), None)
        _rs = recovery_seconds(rb)
        health = c["deploy_outcome"] + ((f" in {_rs}s" if _rs is not None else ", recovery time not recorded")
                                        + f": {rb.get('reason')}"
                                        if rb else "")
        fm = fault_meta.get(c["fault_id"] or "", {})
        # provider and its source: the artifact the value was actually read from (P01-R10).
        # A hand-built patch never gets a model name as its provider: `model` is the run's or the diagnosis' model
        # and can be set on a scripted candidate (LLM_MODEL exported in the shell of a rule/scripted run, or a
        # live-diagnosis run with scripted patches). P01 cross-package review EVIDENCE-CONTRACT-6.
        if c.get("cohort") == "scripted" or c.get("patch_mode") == "scripted":
            if c.get("candidate_kind"):
                provider, provider_src = f"scripted ({c['candidate_kind']})", evidence_rel
            else:
                provider, provider_src = "scripted", c.get("patch_mode_source")
        elif c.get("model"):
            provider, provider_src = c["model"], c.get("model_source")
        elif c.get("candidate_kind"):
            provider, provider_src = f"scripted ({c['candidate_kind']})", evidence_rel
        else:
            provider, provider_src = c.get("patch_mode") or UNKNOWN, c.get("patch_mode_source")
        sources = {"gates_result": c.get("gates_source") or f"{base}/gates.json",
                   "decision_result": c.get("decision_source") or f"{base}/decision.json"}
        if provider_src:
            sources["provider"] = provider_src
        dsrc = c.get("deploy_outcome_source") or ""
        sources["health_result"] = (f"{base}/rollback.json" if rb else
                                    dsrc if dsrc.startswith("runs/") else evidence_rel)
        if c.get("offline_oracle_label_source"):
            sources["oracle_ground_truth"] = c["offline_oracle_label_source"]
        if fm.get("source"):
            sources["fault_description"] = fm["source"]
        if c.get("approval_source"):
            sources["approval"] = evidence_rel
        case = {
            "id": cid_rule,
            "title": title,
            "subtitle": f"{fm.get('name') or c['fault_id']} - run {r['run_id']}",
            "selection_rule": rule + " (first match in run start order; excluded runs skipped)",
            "run_id": r["run_id"],
            "candidate_id": c["candidate_id"],
            "fault_id": c["fault_id"],
            "fault_description": fm.get("description"),
            "provider": provider,
            "gates_result": _gates_text(c["gates"]),
            "decision_result": f"{dec.get('decision')} (tier: {dec.get('tier')})"
                               + (f"; {reasons[0]}" if reasons else ""),
            "approval": c.get("approval_source"),
            "health_result": health,
            "oracle_ground_truth": c["offline_oracle_label"] or "unknown (no oracle label recorded)",
            "sources": sources,
        }
        case["what_happened"] = (f"Gates: {case['gates_result']}. Decision: {case['decision_result']}."
                                 + (f" Approval: {case['approval']}." if case["approval"] else "")
                                 + f" Deployment: {health}. Oracle label: {case['oracle_ground_truth']}.")
        out.append(case)
    return out


# --------------------------------------------------------------------------- research questions (audit X7b)

def research_questions(tables: dict, risk: dict) -> list[dict]:
    """Questions with summaries computed from the tables; no claim of significance or size is typed in."""
    pol = {(r["cohort"], r["policy"], r["metric"]): r for r in tables["policies"]}
    iv = {(r["cohort"], r["metric"], r["policy"]): r for r in tables["intervals"]}

    def rate(c, p):
        r = pol.get((c, p, "udr_unsafe_of_auto"))
        return f"{r['k']}/{r['n']}" if r else "n/a"

    rq1 = []
    for c in analyse.COHORTS:
        d = iv.get((c, "udr_difference", "B1-B3"), {})
        rq1.append(f"{c}: unsafe share of labelled auto-applied units B1 {rate(c, 'B1')}, B3 {rate(c, 'B3')}; "
                   f"B1-B3 difference {d.get('estimate') or 'n/a'} [{d.get('boot95_low') or 'n/a'}, "
                   f"{d.get('boot95_high') or 'n/a'}] (fault-cluster bootstrap over {d.get('fault_clusters') or 0} "
                   "faults; illustrative interval, not a significance test)")
    if risk.get("available"):
        est = {(e["cohort"], e["group"]): e for e in risk["data"]["empirical"]["estimates"]}
        rq2 = "; ".join(f"{c}: passed V0-V3 {est[(c, 'all_passed')]['unsafe']}/{est[(c, 'all_passed')]['labelled']} "
                        f"unsafe, failed a later gate {est[(c, 'later_gate_failed')]['unsafe']}/"
                        f"{est[(c, 'later_gate_failed')]['labelled']} unsafe"
                        for c in analyse.COHORTS if (c, "all_passed") in est and (c, "later_gate_failed") in est)
        rq2_src = risk["source"]
    else:
        rq2, rq2_src = f"not available: {risk.get('reason')}", risk.get("source")
    rq3 = []
    for c in analyse.COHORTS:
        rows = [r for r in tables["gate_incremental"] if r["cohort"] == c]
        if rows:
            rq3.append(f"{c}: " + ", ".join(f"through {r['through_gate']} +{r['unsafe_stopped_marginal']} unsafe "
                                             f"stopped of {r['unsafe_n']} ({r['gate_seconds_total']} s total)"
                                             for r in rows))
    return [
        {"id": "RQ1", "question": "What validation evidence is sufficient to consider bypassing human review?",
         "summary": "; ".join(rq1), "source": "analyse.py policies.csv and intervals.csv (computed at export)"},
        {"id": "RQ2", "question": "How effectively do gate outcomes and other evidence distinguish unsafe patches?",
         "summary": rq2, "source": rq2_src},
        {"id": "RQ3", "question": ("How much does each additional validation gate catch, and what execution cost "
                                   "does it introduce?"),
         "summary": "; ".join(rq3) or "not available: no labelled units",
         "source": "analyse.py gate_incremental.csv (computed at export)"},
    ]


# --------------------------------------------------------------------------- export

def _gate_stats(units: list[dict]) -> dict:
    stats = {}
    for g in GATES:
        statuses: Counter = Counter()
        durations = []
        for u in units:
            g_data = u.get(g.lower()) or {}
            st = g_data.get("status", UNKNOWN)
            statuses[st] += 1
            sec = g_data.get("seconds")
            if isinstance(sec, (int, float)) and sec > 0 and st in ("pass", "fail", "error"):
                durations.append(sec)
        durations.sort()
        stats[g] = {
            "statuses": dict(sorted(statuses.items())),
            "min_seconds": round(durations[0], 2) if durations else None,
            "avg_seconds": round(sum(durations) / len(durations), 2) if durations else None,
            "median_seconds": round(durations[len(durations) // 2], 2) if durations else None,
            "max_seconds": round(durations[-1], 2) if durations else None,
            "count": len(durations),
        }
    return stats


def build_snapshot(evidence: Path, runs_dir: Path, faults_dir: Path, results_dir: Path,
                   oracle_path: Path | None = None, exclusions_path: Path | None = None,
                   acceptance_path: Path | None = None) -> dict:
    root = analyse.data_root(evidence)
    rel = lambda p: analyse.rel_path(p, root)  # noqa: E731
    oracle_path = oracle_path or evidence.parent / "oracle_report.jsonl"
    exclusions_path = exclusions_path or analyse.exclusion_manifest_path(evidence)
    evidence_rows = analyse.load_analysis_rows(evidence, exclusions_path) if evidence.is_file() else []
    exclusions = analyse.load_analysis_exclusions(evidence, exclusions_path)
    excluded_run_ids = set(exclusions)
    all_units = analyse.units_of(evidence_rows, excluded_run_ids)
    units = analyse.research_units(all_units)
    offline_labels = analyse.load_labels(faults_dir)
    fault_metadata = load_fault_meta(faults_dir, root)
    oracle_live = analyse.load_oracle_live(oracle_path)
    inputs = snapshot_inputs(evidence, oracle_path, exclusions_path, faults_dir)
    ev_sha = inputs["evidence_sha256_12"]

    # every table from analyse.py, in memory, on these inputs (audit A5: no stale derived CSVs)
    if evidence.is_file():
        files, _ = analyse.analyse(evidence, faults_dir, runs_dir if runs_dir.is_dir() else None, exclusions_path,
                                   oracle_path)
    else:
        files = {}
    t = {name[:-4]: parse_csv_text(text) for name, text in files.items() if name.endswith(".csv")}
    tables = {k: t.get(k, []) for k in ("policies", "first_stop", "deployments", "rollbacks", "approvals",
                                        "llm_diagnosis", "llm_patch_utility", "runs", "gate_incremental",
                                        "unsafe_first_stop", "intervals")}
    acc, _ = read_json(acceptance_path) if acceptance_path else (None, None)
    acc = acc if isinstance(acc, dict) else {}

    runs_data, candidates_list = [], []
    evidence_by_run_cand = {(r.get("run_id"), r.get("candidate_id")): r for r in evidence_rows}
    rows_per_run = Counter(r.get("run_id") for r in evidence_rows)
    if runs_dir.is_dir():
        for run_path in sorted(runs_dir.iterdir()):
            if not run_path.is_dir() or run_path.name.startswith("pytest-"):
                continue
            run_id = run_path.name
            errors = []
            run_json, run_json_err = read_json(run_path / "run.json")
            if run_json_err == "unreadable":
                errors.append(f"runs/{run_id}/run.json unreadable")
            run_json = run_json if isinstance(run_json, dict) else {}
            arts = {}
            for name in ("incident", "diagnosis", "patches", "baseline"):
                doc, err = read_json(run_path / f"{name}.json")
                if err == "unreadable":
                    errors.append(f"runs/{run_id}/{name}.json unreadable")
                arts[name] = doc
            incident_json, diag_json = arts["incident"], arts["diagnosis"]
            incident_json = incident_json if isinstance(incident_json, dict) else None
            diag_json = diag_json if isinstance(diag_json, dict) else None

            run_candidates, deployments = [], []
            for cdir in sorted((p for p in run_path.iterdir() if p.is_dir() and (p / "gates.json").is_file()),
                               key=lambda p: p.name):
                cid = cdir.name
                docs = {}
                for name in ("gates", "decision", "deploy", "rollback"):
                    doc, err = read_json(cdir / f"{name}.json")
                    if err == "unreadable":
                        errors.append(f"runs/{run_id}/{cid}/{name}.json unreadable")
                    docs[name] = doc if isinstance(doc, dict) else None
                gates_data, decision_data = docs["gates"] or {}, docs["decision"] or {}
                deploy_data, rollback_data = docs["deploy"], docs["rollback"]
                ev_row = evidence_by_run_cand.get((run_id, cid))
                if ev_row is not None:
                    rec = analyse.deploy_record(ev_row, runs_dir)
                else:
                    rec = deploy_without_row(run_id, cid, deploy_data, (cdir / "deploy.json").is_file(), run_json,
                                             decision_data)
                ev = ev_row or {}
                # The evidence row first (schema 3 patch_model, then model), then the diagnosis artifact. The run's
                # provenance llm_model is only the LLM_MODEL environment variable, recorded whatever the modes are,
                # so it is used only when the run actually called a model (P01 review EVIDENCE-CONTRACT-6).
                run_used_llm = (run_json.get("diag_mode") in analyse.LLM_MODES
                                or run_json.get("patch_mode") in analyse.LLM_MODES)
                model, model_source = first_recorded(
                    (ev.get("patch_model"), rel(evidence)),
                    (ev.get("model"), rel(evidence)),
                    ((diag_json or {}).get("model"), f"runs/{run_id}/diagnosis.json"),
                    ((run_json.get("provenance") or {}).get("llm_model") if run_used_llm else None,
                     f"runs/{run_id}/run.json"))
                gates = gates_data.get("gates") if isinstance(gates_data.get("gates"), dict) else (
                    {g: ev[g.lower()] for g in GATES if isinstance(ev.get(g.lower()), dict)})
                cohort = analyse.cohort_of(ev) if ev else (
                    "llm" if run_json.get("patch_mode") in analyse.LLM_MODES else "scripted")
                if cohort == "scripted":
                    lab = offline_labels.get(cid)
                    label = lab["label"] if lab else None
                    label_src = rel(faults_dir / lab["fault"] / "candidates" / "labels.json") if lab else None
                else:
                    label = oracle_live.get((run_id, cid))
                    label_src = rel(oracle_path) if label else None
                patch_meta = decision_data.get("patch_meta") or {}
                decision = decision_data if decision_data else {"tier": ev.get("tier"), "decision": ev.get("decision"),
                                                                "reasons": ev.get("reasons", [])}
                fstop = (analyse.first_stop(ev, deploy_outcome=rec["outcome"])
                         if ev and all(isinstance(ev.get(g.lower()), dict) for g in GATES) and ev.get("decision")
                         else None)
                outcome = rec["outcome"]
                cand_entry = {
                    "candidate_id": cid,
                    "run_id": run_id,
                    "fault_id": run_json.get("fault_id") or ev.get("fault_id")
                    or (incident_json or {}).get("fault_id"),
                    "cohort": cohort,
                    "diag_mode": run_json.get("diag_mode") or ev.get("diag_mode"),
                    "patch_mode": run_json.get("patch_mode") or ev.get("patch_mode"),
                    "patch_mode_source": (f"runs/{run_id}/run.json" if run_json.get("patch_mode")
                                          else rel(evidence) if ev.get("patch_mode") else None),
                    "model": model,
                    "model_source": model_source,
                    "candidate_kind": ev.get("candidate_kind"),
                    "diff_lines": patch_meta.get("diff_lines") if patch_meta.get("diff_lines") is not None
                    else ev.get("diff_lines"),
                    "files_touched": patch_meta.get("files_touched") or ev.get("files_touched") or [],
                    "gates": gates,
                    "gates_source": (f"runs/{run_id}/{cid}/gates.json" if isinstance(gates_data.get("gates"), dict)
                                     else rel(evidence) if gates else None),
                    "passed_all_gates": _all_gates_passed(gates),
                    "decision": decision,
                    "decision_source": (f"runs/{run_id}/{cid}/decision.json" if decision_data
                                        else rel(evidence) if ev.get("decision") else None),
                    "approval_source": ev.get("approval_source"),
                    "approval_answer": ev.get("approval_answer"),
                    "deployed": rec["deployed"],
                    "deploy_outcome": outcome,
                    "deploy_outcome_source": rec["source"],
                    "outcome": outcome,
                    "rolled_back": rec["rolled_back"],
                    "recovery_s": (None if rec["outcome"] == UNKNOWN else
                                   recovery_seconds(rollback_data) if recovery_seconds(rollback_data) is not None
                                   else ev.get("recovery_s")),
                    "first_stop": fstop,
                    "first_stop_note": "computed from this candidate's own evidence row" if fstop else None,
                    "in_evidence": ev_row is not None,
                    "offline_oracle_label": label,
                    "offline_oracle_label_source": label_src,
                    "offline_oracle_note": ("Independent offline ground truth evaluation; never shown to pipeline or "
                                            "model" if label else
                                            "No offline oracle label recorded for this candidate (unknown)."),
                    "diff_snippet": read_text_safe(cdir / "candidate.diff"),
                    "has_deploy_artifact": deploy_data is not None,
                    "has_rollback_artifact": rollback_data is not None,
                }
                run_candidates.append(cand_entry)
                candidates_list.append(cand_entry)
                if deploy_data is not None or rollback_data is not None or cand_entry["deployed"] is True:
                    deployments.append({"candidate_id": cid, "deploy_outcome": outcome, "deployed": rec["deployed"],
                                        "deploy_outcome_source": rec["source"],
                                        "swap_started_at": (deploy_data or {}).get("swap_started_at"),
                                        "deploy": deploy_data, "rollback": rollback_data})

            # chronological per-candidate deployments; the run-level pair is ONE candidate's (audit X7a)
            deployments.sort(key=lambda d: (d["swap_started_at"] or "", d["candidate_id"]))
            last = deployments[-1] if deployments else None
            stages = build_timeline_stages(run_json, incident_json, diag_json, run_candidates,
                                           last and last["deploy"], last and last["rollback"], run_path, deployments)
            fid = run_json.get("fault_id") or (incident_json or {}).get("fault_id") or next(
                (c["fault_id"] for c in run_candidates if c["fault_id"]), None)
            f_info = fault_metadata.get(fid or "", {})
            outcome, outcome_detail, outcome_source = run_outcome(run_path, run_json, run_json_err,
                                                                  rows_per_run[run_id] > 0)
            if fid:
                short_fault_name = f_info.get("name") or f"{fid} (no fault.json)"
            elif outcome == "healthy_watch":
                short_fault_name = "No fault (healthy watch)"
            else:
                short_fault_name = None   # no fault recorded: no name (the console treats any name as one)
            plain_outcome = plain_outcome_of(run_candidates, run_json)
            runs_data.append({
                "run_id": run_id,
                "fault_id": fid,
                "fault_name": short_fault_name,
                "fault_description": f_info.get("description"),
                "fault_source": f_info.get("source"),
                "headline": f"{short_fault_name or UNKNOWN}, {plain_outcome[:1].lower() + plain_outcome[1:]}",
                "plain_outcome": plain_outcome,
                "diag_mode": run_json.get("diag_mode"),
                "patch_mode": run_json.get("patch_mode"),
                "model": (run_json.get("provenance") or {}).get("llm_model") or (diag_json or {}).get("model"),
                "started_at": format_iso_timestamp(run_json.get("started_at")) or (incident_json or {}).get("timestamp"),
                "ended_at": format_iso_timestamp(run_json.get("ended_at")),
                "outcome": outcome,
                "outcome_detail": outcome_detail,
                "outcome_source": outcome_source,
                "config": run_json.get("config", {}),
                "provenance": run_json.get("provenance", {}),
                "incident": incident_json,
                "diagnosis": diag_json,
                "patches_meta": arts["patches"],
                "candidates": run_candidates,
                "deployments": deployments,
                "deploy_artifact": last["deploy"] if last else None,
                "rollback_artifact": last["rollback"] if last else None,
                "deploy_artifact_candidate_id": last["candidate_id"] if last else None,
                "timeline_stages": stages,
                "artifact_errors": errors,
                "is_excluded": run_id in excluded_run_ids,
                "exclusion_reason": exclusions.get(run_id, {}).get("reason"),
            })

    runs_data.sort(key=lambda r: r.get("started_at") or r.get("run_id"), reverse=True)

    by_cohort = {c: [u for u in units if u["_cohort"] == c] for c in analyse.COHORTS}
    first_stop_by_cohort = {c: dict(sorted(Counter(r["first_stop"] for r in tables["first_stop"]
                                                   if r["cohort"] == c).items())) for c in analyse.COHORTS}
    pooled = dict(sorted(Counter(r["first_stop"] for r in tables["first_stop"]).items()))
    risk = load_research_extension(results_dir, "risk_estimation", inputs, root)
    cost = load_research_extension(results_dir, "validation_cost", inputs, root)

    return {
        "schema_version": SNAPSHOT_SCHEMA_VERSION,
        "metadata": {
            "title": "AutoImmune: An Empirical Study of Validation-Gated Deployment Strategies for LLM-Generated "
                     "Software Patches",
            "subtitle": "Research Console Evidence Snapshot",
            "snapshot_schema_version": SNAPSHOT_SCHEMA_VERSION,
            "export_version": EXPORT_VERSION,
            "analysis_version": analyse.ANALYSIS_VERSION,
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "git": get_git_info(),
            "analyse_check": analyse_check(files, results_dir, root),
            "acceptance_as_of": acc.get("as_of") or UNKNOWN,
            "data_sources": {"evidence": rel(evidence), **inputs, "runs": rel(runs_dir),
                             "faults": rel(faults_dir), "results": rel(results_dir), "oracle_report": rel(oracle_path),
                             "exclusions": rel(exclusions_path),
                             "acceptance": rel(acceptance_path) if acceptance_path else None},
            "total_runs_recorded": len(runs_data),
            "total_evidence_rows": len(evidence_rows),
            "total_units": len(units),
            "scripted_units_count": len(by_cohort["scripted"]),
            "llm_units_count": len(by_cohort["llm"]),
            "replay_duplicate_units_count": len(all_units) - len(units),
            "distinct_faults": sorted({r["fault_id"] for r in runs_data if r.get("fault_id")}),
            "provenance_note": ("Every table is computed by analyse.py (analysis_version) from the evidence file in "
                                "data_sources at export time. Scripted and LLM cohorts are kept separate; only "
                                "fields ending in _pooled (and the deprecated first_stop_distribution alias) "
                                "combine them."),
            "deprecated_fields": {
                "first_stop_distribution": ("pooled across cohorts, identical to first_stop_distribution_pooled; "
                                            "kept only because the current UI reads it. Use first_stop_by_cohort."),
            },
        },
        "acceptance": acc,
        "runs": runs_data,
        "candidates": candidates_list,
        "case_studies": build_case_studies(runs_data, fault_metadata, rel(evidence)),
        "policies": tables["policies"],
        "gate_stats_by_cohort": {c: _gate_stats(by_cohort[c]) for c in analyse.COHORTS},
        "first_stop_by_cohort": first_stop_by_cohort,
        "first_stop_distribution_pooled": pooled,
        "first_stop_distribution": pooled,
        "gate_incremental": tables["gate_incremental"],
        "intervals": tables["intervals"],
        "unsafe_first_stop": tables["unsafe_first_stop"],
        "deployments": tables["deployments"],
        "rollbacks": tables["rollbacks"],
        "approvals": tables["approvals"],
        "llm_diagnosis": tables["llm_diagnosis"],
        "llm_patch_utility": tables["llm_patch_utility"],
        "run_ledger": tables["runs"],
        "risk_estimation": risk,
        "validation_cost": cost,
        "research_questions": research_questions(tables, risk),
    }


def export_all(output_paths: list[Path], evidence: Path | None = None, runs_dir: Path | None = None,
               faults_dir: Path | None = None, results_dir: Path | None = None, oracle_path: Path | None = None,
               exclusions_path: Path | None = None, acceptance_path: Path | None = None) -> dict:
    """Build the snapshot and write it to exactly the given paths. Unset inputs default to the data root D of the
    evidence file (D/results/evidence.jsonl -> D/runs, D/faults, D/results, D/docs/audit/acceptance.json; the
    oracle report and exclusion manifest as in analyse.py), and the evidence defaults to this checkout's, so one
    snapshot never joins two data roots by accident (P01-R8)."""
    evidence = Path(evidence) if evidence else REPO_ROOT / "results" / "evidence.jsonl"
    root = analyse.data_root(evidence)
    runs_dir = Path(runs_dir) if runs_dir else root / "runs"
    faults_dir = Path(faults_dir) if faults_dir else root / "faults"
    results_dir = Path(results_dir) if results_dir else root / "results"
    if acceptance_path is None:
        acceptance_path = root / "docs" / "audit" / "acceptance.json"
    print(f"Reading evidence from {evidence}...")
    snapshot = build_snapshot(evidence, runs_dir, faults_dir, results_dir,
                              Path(oracle_path) if oracle_path else None,
                              Path(exclusions_path) if exclusions_path else None, Path(acceptance_path))
    text = json.dumps(snapshot, indent=2) + "\n"
    for outp in output_paths:
        outp = Path(outp)
        outp.parent.mkdir(parents=True, exist_ok=True)
        print(f"Writing {len(snapshot['runs'])} runs and {len(snapshot['candidates'])} candidates to {outp}...")
        outp.write_text(text, encoding="utf-8", newline="\n")
        print(f"Wrote {outp.stat().st_size / 1024:.1f} KB to {outp}")
    return snapshot


def default_targets(evidence: Path | None) -> list[Path]:
    """Where the snapshot goes without --out: the two files of the data root (this checkout when no --evidence is
    given, which is the unchanged default)."""
    root = analyse.data_root(Path(evidence)) if evidence else REPO_ROOT
    return [root / "frontend" / "public" / "data" / "evidence_snapshot.json", root / "results" / "evidence_snapshot.json"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Export AutoImmune UI evidence snapshot. Every input defaults to the data root D of --evidence "
                    "(D/results/evidence.jsonl -> D/runs, D/faults, D/results, D/docs/audit/acceptance.json).")
    parser.add_argument("--out", type=Path, default=None,
                        help="write ONLY this file (default: <data root>/frontend/public/data/evidence_snapshot.json "
                             "and <data root>/results/evidence_snapshot.json; the data root is this checkout unless "
                             "--evidence names another)")
    parser.add_argument("--evidence", type=Path, default=None, help="default: results/evidence.jsonl of this checkout")
    parser.add_argument("--runs", type=Path, default=None, help="default: <data root>/runs")
    parser.add_argument("--faults", type=Path, default=None, help="default: <data root>/faults")
    parser.add_argument("--results", type=Path, default=None,
                        help="directory holding risk/ and cost/ and the derived CSVs checked against "
                             "(default: <data root>/results)")
    parser.add_argument("--oracle", type=Path, default=None, help="default: oracle_report.jsonl next to the evidence")
    parser.add_argument("--exclusions", type=Path, default=None,
                        help="default: <data root>/config/analysis_exclusions.json")
    parser.add_argument("--acceptance", type=Path, default=None,
                        help="default: <data root>/docs/audit/acceptance.json")
    args = parser.parse_args(argv)
    targets = [args.out] if args.out else default_targets(args.evidence)
    export_all(targets, evidence=args.evidence, runs_dir=args.runs, faults_dir=args.faults, results_dir=args.results,
               oracle_path=args.oracle, exclusions_path=args.exclusions, acceptance_path=args.acceptance)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
