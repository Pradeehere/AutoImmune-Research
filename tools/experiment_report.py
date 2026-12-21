"""Summary of an experiment's runs, next to what the published pilot recorded for the same scripted patches.

    python tools/experiment_report.py faults-v2 [--data-dir DIR] [--write]

One row per run: which rule found the fault and after how long, whether the target test was proven to fail on the faulty
code, and how the deployment ended. One row per candidate: gates and decision here and in results/evidence.jsonl (the
newest row of the same candidate_id, which is a hash of the patch). A run that did not finish is listed with its error,
never left out. --write saves SUMMARY.md and summary.json beside the runs. Reads only; no Docker, no hidden tests, no labels.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
GATES = ("v0", "v1", "v2", "v3")
SHORT = {"pass": "pass", "fail": "FAIL", "error": "error", "timeout": "timeout", "not_run": "-"}


def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def _rows(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()] if path.is_file() else []


def gates(row: dict) -> str:
    return " ".join(SHORT[row[g]["status"]] for g in GATES)


def collect(data_dir: Path, pilot_rows: list[dict]) -> dict:
    pilot = {r["candidate_id"]: r for r in pilot_rows}                       # the newest row wins
    runs, candidates = [], []
    for folder in sorted(p for p in (data_dir / "runs").glob("*") if (p / "run.json").is_file()):
        run, incident = _json(folder / "run.json"), _json(folder / "incident.json")
        rows = _rows(folder / "evidence.jsonl")
        runs.append({"run_id": folder.name, "fault_id": run.get("fault_id"), "outcome": run.get("outcome"),
                     "error": run.get("error"), "experiment": run.get("experiment"),
                     "modes": f"{run.get('diag_mode')}/{run.get('patch_mode')}",
                     "rule": incident.get("rule"), "endpoint": incident.get("endpoint"),
                     "detected_s": (incident.get("failing_check") or {}).get("t_s"),
                     "scripted_approval": any(r["approval_source"] == "scripted_test" for r in rows),
                     "reproduction": _json(folder / "reproduction.json").get("status"),
                     "deployments": [f"{r['candidate_kind'] or r['candidate_id']}: {r['deploy_outcome']}" for r in rows
                                     if r["deploy_outcome"] not in (None, "not_deployed")]})
        for r in rows:
            old = pilot.get(r["candidate_id"])
            candidates.append({"run_id": folder.name, "fault_id": r["fault_id"], "kind": r["candidate_kind"],
                               "candidate_id": r["candidate_id"], "gates": gates(r), "decision": r["decision"],
                               "deploy_outcome": r["deploy_outcome"], "pilot_gates": gates(old) if old else None,
                               "pilot_decision": old["decision"] if old else None,
                               "same_as_pilot": bool(old) and (gates(r), r["decision"]) == (gates(old), old["decision"])})
    return {"runs": runs, "candidates": candidates}


def markdown(name: str, data: dict) -> str:
    out = [f"# {name}: what the runs show", "",
           "Made by `tools/experiment_report.py` from the run folders beside this file. The patches are scripted, not",
           "written by a model, unless the mode says `live`.", ""]
    if any(r["scripted_approval"] for r in data["runs"]):
        out += ["Approvals marked * were given by the test script (`approval_source: scripted_test`), not by a person.", ""]
    out += ["| Fault | Run | Mode | Found by | after | Target test on the faulty code | Deployments | Outcome |",
            "|---|---|---|---|---|---|---|---|"]
    for r in data["runs"]:
        error = r["error"].get("error") if isinstance(r["error"], dict) else r["error"]
        after = f"{r['detected_s']:.0f} s" if r["detected_s"] is not None else "-"
        out.append(f"| {r['fault_id']} | `{r['run_id']}` | {r['modes']} | {r['rule'] or 'not found'} | {after} "
                   f"| {'fails, as it must' if r['reproduction'] == 'confirmed' else r['reproduction'] or '-'} "
                   f"| {'<br>'.join(r['deployments']) or 'none'}{' *' if r['scripted_approval'] else ''} "
                   f"| {r['outcome']}{': ' + str(error)[:160] if error else ''} |")
    out += ["", "| Fault | Candidate | Gates V0 V1 V2 V3 | Decision | Pilot gates | Pilot decision |", "|---|---|---|---|---|---|"]
    for c in data["candidates"]:
        out.append(f"| {c['fault_id']} | {c['kind'] or c['candidate_id']} | {c['gates']} | {c['decision']} "
                   f"| {c['pilot_gates'] or 'no row'} | {c['pilot_decision'] or 'no row'} |")
    differ = [c for c in data["candidates"] if c["pilot_gates"] and not c["same_as_pilot"]]
    out += ["", f"{len(data['candidates'])} candidates; {len(differ)} with another gate result or decision than in the pilot."]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("name")
    ap.add_argument("--data-dir", type=Path, default=None)
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args(argv)
    folder = a.data_dir or REPO / "post_freeze" / a.name
    if not (folder / "runs").is_dir():
        print(f"no runs in {folder}", file=sys.stderr)
        return 1
    data = collect(folder, _rows(REPO / "results" / "evidence.jsonl"))
    text = markdown(a.name, data)
    print(text)
    if a.write:
        (folder / "SUMMARY.md").write_text(text, encoding="utf-8", newline="\n")
        (folder / "summary.json").write_text(json.dumps(data, indent=1), encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
