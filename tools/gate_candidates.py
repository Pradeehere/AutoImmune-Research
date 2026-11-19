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
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

import analyse  # noqa: E402
from pipeline import provenance, record, sandbox  # noqa: E402
from pipeline.decide import decide, patch_meta  # noqa: E402
from pipeline.observe import load_config  # noqa: E402
from pipeline.providers import get_provider  # noqa: E402

RUN_TS = re.compile(r"(\d{8}t\d{6}z)$", re.IGNORECASE)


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
    return ap.parse_args(argv)


def _is_live(path: Path, live: Path) -> bool:
    return Path(path).resolve() == live.resolve()


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if not args.allow_live_evidence and (_is_live(args.evidence, REPO / "results" / "evidence.jsonl")
                                         or _is_live(args.runs_dir, REPO / "runs")):
        raise SystemExit("refusing to write into the live results/evidence.jsonl or runs/ without "
                         "--allow-live-evidence")
    excluded = load_excluded_runs(args.exclusions)
    cfg = load_config()
    run_id = f"gates-{args.kind}-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}".lower()
    run_dir = Path(args.runs_dir) / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    meta = {"run_id": run_id, "tool": "tools/gate_candidates.py", "kind": args.kind, "faults": args.faults,
            "diag_mode": "rule", "patch_mode": "scripted", "gates_only": True,
            "evidence": str(args.evidence), "incident_runs": {}, "excluded_runs_skipped": sorted(excluded),
            "started_at": datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"), "ended_at": None,
            "outcome": "running", "provenance": collect_provenance(cfg)}

    def write_meta():
        (run_dir / "run.json").write_text(json.dumps(meta, indent=2, default=str), encoding="utf-8", newline="\n")

    write_meta()
    try:
        for fault in args.faults:
            incident = latest_incident(fault, args.incident_runs_dir, excluded)
            meta["incident_runs"][fault] = incident.pop("_incident_run")
            diagnosis = get_provider("rule").diagnose(incident, {})
            patch = select_patch(get_provider("scripted").draft_patches(diagnosis, {}, fault, n=None),
                                 args.kind, fault)
            print(f"{fault} {patch.candidate_id} (applies={patch.applies}) diagnosis={diagnosis.causes[0].file}:"
                  f"{diagnosis.causes[0].line} oracle={diagnosis.oracle_localisation}", flush=True)
            gates = sandbox.run_gates(fault, patch, run_id, runs_dir=Path(args.runs_dir))
            pmeta = patch_meta(patch.diff)
            dec = decide(gates, diagnosis, pmeta, cfg)
            cand_dir = run_dir / patch.candidate_id
            cand_dir.mkdir(parents=True, exist_ok=True)
            (cand_dir / "decision.json").write_text(json.dumps({**dec.to_dict(), "patch_meta": pmeta}, indent=2),
                                                    encoding="utf-8")
            row = record.build_row(run_id=run_id, fault_id=fault, gates=gates, diagnosis=diagnosis, patch=patch,
                                   patch_meta=pmeta, decision=dec, deployed=False, rolled_back=None,
                                   awaiting_review=dec.decision == "ESCALATE", recovery_s=None)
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
