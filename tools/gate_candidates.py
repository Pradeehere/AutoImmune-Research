"""Run sandbox gates + decide for selected scripted candidates and record evidence rows (no deploy).

    python tools/gate_candidates.py --kind ineffective --evidence OUT/evidence.jsonl --runs-dir OUT/runs F06 F01 F04

Diagnosis is rule mode on the incident.json of the fault's latest orchestrator run (<incident-runs-dir>/<fault>-rule-*/,
default runs/), so it is the same evidence the pipeline itself saw. Runs listed in config/analysis_exclusions.json
(e.g. an invalid detection) and incidents marked invalid are never used, and a missing --exclusions file is an
error; "latest" is the run id's timestamp, not file mtime. Selecting candidates by file name is the tool choosing
what to run; decide() never sees it. Nothing is deployed: rows record deployed=false.

Outputs are explicit (P01, TESTS-TOOLING-10): --evidence and --runs-dir are required. The live results/evidence.jsonl
and runs/ are refused unless --allow-live-evidence is given. Each invocation writes <runs-dir>/<run_id>/run.json (tool,
kind, faults, incident runs used, provenance, outcome) and <runs-dir>/<run_id>/evidence.jsonl next to the aggregate
--evidence file, so the run is traceable like an orchestrator run.

Same inputs and rows as `python -m pipeline run --gates-only` (P01 follow-up, FAIL-OPEN-12 / EVIDENCE-CONTRACT-8):
the production source manifest of the fault's faulty build (orchestrator._source_files) is given to diagnose() and,
through orchestrator.decide_with_sources, to decide(), so the decide-v2 rule "the diagnosed file must be a known
production source file" is applied under the policy_version the row records; decision.json and run.json say whether
the sources reached decide() (source_files_passed / decide_source_files_passed). Rows are built by the orchestrator's
own gates-only row builder (orchestrator._evidence_row with gates_only=True): gates_only true, deployed false,
awaiting_review / rolled_back / recovery_s / deploy_outcome null (nothing was deployed or reviewed).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

import analyse  # noqa: E402
from pipeline import orchestrator, provenance, record, sandbox  # noqa: E402
from pipeline.decide import patch_meta  # noqa: E402
from pipeline.observe import load_config  # noqa: E402
from pipeline.providers import get_provider  # noqa: E402

RUN_TS = re.compile(r"(\d{8}t\d{6}z)$", re.IGNORECASE)
CANDIDATE_KIND = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")


def collect_provenance(cfg: dict) -> dict:
    return provenance.collect(cfg)


def load_excluded_runs(path: Path) -> set[str]:
    """Run ids listed in the analysis exclusion manifest. A path that is not a file is an error (RT-REV-6): a typo
    must never silently mean "exclude nothing" and let an excluded run (e.g. an invalid detection) be used again."""
    path = Path(path)
    if not path.is_file():
        raise SystemExit(f"exclusions manifest not found: {path} (pass --exclusions with an existing "
                         f"config/analysis_exclusions.json)")
    return set(analyse.load_analysis_exclusions(path, path))


def _run_order(incident_path: Path) -> tuple:
    m = RUN_TS.search(incident_path.parent.name)
    return (m.group(1).lower() if m else "", incident_path.stat().st_mtime)


def latest_incident(fault: str, runs_dir: Path, excluded: set[str]) -> dict:
    """incident.json of the latest non-excluded, valid <fault>-rule-* run; SystemExit when there is none."""
    found = []
    for p in Path(runs_dir).glob(f"{fault.lower()}-rule-*/incident.json"):
        if p.parent.name in excluded:
            continue
        incident = json.loads(p.read_text(encoding="utf-8"))
        if incident.get("status") == "invalid":
            continue
        found.append((_run_order(p), p.parent.name, incident))
    if not found:
        raise SystemExit(f"no usable orchestrator incident for {fault} in {runs_dir} (excluded runs are skipped); "
                         f"run python -m pipeline run --fault {fault} first")
    found.sort(key=lambda t: t[0])
    _, run_id, incident = found[-1]
    return {**incident, "_incident_run": run_id}


def select_patch(patches, kind: str, fault: str):
    for p in patches:
        if p.candidate_kind == kind:
            return p
    kinds = ", ".join(sorted({p.candidate_kind for p in patches}))
    raise SystemExit(f"no scripted candidate of kind {kind!r} for {fault}; available: {kinds}")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--kind", required=True, help="scripted candidate file name without .diff")
    ap.add_argument("--evidence", type=Path, required=True, help="evidence JSONL to append rows to")
    ap.add_argument("--runs-dir", type=Path, required=True, help="directory for this run's artifacts")
    ap.add_argument("--incident-runs-dir", type=Path, default=REPO / "runs",
                    help="where to read <fault>-rule-*/incident.json from (read-only)")
    ap.add_argument("--exclusions", type=Path, default=REPO / "config" / "analysis_exclusions.json")
    ap.add_argument("--allow-live-evidence", action="store_true",
                    help="permit writing into the live results/evidence.jsonl or runs/")
    ap.add_argument("faults", nargs="+")
    args = ap.parse_args(argv)
    if not CANDIDATE_KIND.fullmatch(args.kind):
        ap.error("--kind must be a candidate file name without a directory")
    if any(not orchestrator.FAULT_ID_RE.fullmatch(fault) for fault in args.faults):
        ap.error("fault IDs must have the form Fnn")
    if len(set(args.faults)) != len(args.faults):
        ap.error("fault IDs must be unique within a run")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    live_runs = (REPO / "runs").resolve()
    live_evidence = (REPO / "results" / "evidence.jsonl").resolve()
    if not args.allow_live_evidence and (
        args.evidence.resolve() == live_evidence
        or args.evidence.resolve().is_relative_to(live_runs)
        or args.runs_dir.resolve().is_relative_to(live_runs)
    ):
        raise SystemExit("refusing to write into the live results/evidence.jsonl or runs/ without "
                         "--allow-live-evidence")
    excluded = load_excluded_runs(args.exclusions)
    cfg = load_config()
    run_id = f"gates-{args.kind}-{uuid4().hex}-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}".lower()
    run_dir = Path(args.runs_dir) / run_id
    run_dir.mkdir(parents=True)
    meta = {"run_id": run_id, "tool": "tools/gate_candidates.py", "kind": args.kind, "faults": args.faults,
            "diag_mode": "rule", "patch_mode": "scripted", "gates_only": True,
            "evidence": str(args.evidence), "incident_runs": {}, "excluded_runs_skipped": sorted(excluded),
            "started_at": datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"), "ended_at": None,
            "outcome": "running", "decide_source_files_passed": None, "provenance": collect_provenance(cfg)}

    def write_meta():
        (run_dir / "run.json").write_text(json.dumps(meta, indent=2, default=str), encoding="utf-8", newline="\n")

    write_meta()
    try:
        for fault in args.faults:
            incident = latest_incident(fault, args.incident_runs_dir, excluded)
            meta["incident_runs"][fault] = incident.pop("_incident_run")
            with tempfile.TemporaryDirectory(prefix="autoimmune-gates-") as tmp:     # the faulty build, as deployed
                sources = orchestrator._source_files(sandbox.prepare_patched_app(fault, None, Path(tmp) / "faulty"))
            diagnosis = get_provider("rule").diagnose(incident, sources)
            top1_hit, top3_hit = orchestrator._hit_flags(diagnosis, fault, REPO)    # evaluator-only, as orchestrator
            patch = select_patch(get_provider("scripted").draft_patches(diagnosis, sources, fault, n=None),
                                 args.kind, fault)
            print(f"{fault} {patch.candidate_id} (applies={patch.applies}) diagnosis={diagnosis.causes[0].file}:"
                  f"{diagnosis.causes[0].line} oracle={diagnosis.oracle_localisation}", flush=True)
            gates = sandbox.run_gates(fault, patch, run_id, runs_dir=Path(args.runs_dir))
            pmeta = patch_meta(patch.diff)
            trace: dict = {}
            dec = orchestrator.decide_with_sources(gates, diagnosis, pmeta, cfg, sources, trace=trace)
            meta["decide_source_files_passed"] = trace["source_files_passed"]
            cand_dir = run_dir / patch.candidate_id
            cand_dir.mkdir(parents=True, exist_ok=True)
            (cand_dir / "decision.json").write_text(json.dumps(
                {**dec.to_dict(), "patch_meta": pmeta, "source_files_passed": trace["source_files_passed"],
                 "source_files_count": len(sources)}, indent=2), encoding="utf-8")
            # the orchestrator's gates-only row (P01 follow-up, EVIDENCE-CONTRACT-8): one contract, one builder
            row = orchestrator._evidence_row({"patch": patch, "gates": gates, "meta": pmeta, "decision": dec}, None,
                                             None, run_id=run_id, fault=fault, diag_mode="rule", diagnosis=diagnosis,
                                             n_samples=1, top1_hit=top1_hit, top3_hit=top3_hit, gates_only=True)
            record.validate_rows([row])
            record.append_row(row, run_dir / "evidence.jsonl")
            record.append_row(row, Path(args.evidence))
            print("   " + "  ".join(f"{g}={gates['gates'][g]['status']}:{gates['gates'][g]['seconds']}s"
                                    for g in sandbox.GATES) + f"  -> {dec.tier} {dec.decision}: {'; '.join(dec.reasons)}",
                  flush=True)
    except BaseException as exc:
        meta.update(outcome="error", error=f"{type(exc).__name__}: {exc}",
                    ended_at=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
        write_meta()
        raise
    meta.update(outcome="completed", ended_at=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
    write_meta()
    print(f"evidence rows appended to {args.evidence} and {run_dir / 'evidence.jsonl'} (run {run_id})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
