"""Summary of an experiment's runs, next to what the published pilot recorded for the same scripted patches.

    python tools/experiment_report.py faults-v4 [--data-dir DIR] [--write]

One row per run: which rule found the fault and after how long, whether the target test was proven to fail on the faulty
code, and how the deployment ended. One row per candidate: gates and decision here and in results/evidence.jsonl (the
newest row of the same candidate_id, which is a hash of the patch; runs that the pilot's analysis excludes don't count). A run that did not finish is listed with its error,
never left out. Runs of the healthy watch (false alarms) are listed too, judged again from their recorded checks: silence
about a signal that was never measured is no result. The report also says where each run got the faulty file from, why a
deployment was rolled back, and when the choice between equal candidates was made by their id only. The report says which version of the method (hash of
experiments/<name>/) and which code (hash of pipeline/*.py) made each run; runs of different versions of the method are never
one result: the exit code is 1 then. --write saves SUMMARY.md and summary.json beside the runs. Reads only; no Docker, no
hidden tests, no labels.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
import analyse  # noqa: E402
from pipeline import experiments  # noqa: E402
from tools import healthy_watch  # noqa: E402

GATES = ("v0", "v1", "v2", "v3")
SHORT = {"pass": "pass", "fail": "FAIL", "error": "error", "timeout": "timeout", "not_run": "-"}
UNMEASURED = "could not be measured, so not a pass: "        # how pipeline/deploy.py starts such a breach
UNFINISHED = "did not finish (or is still running)"
COPIED = "copied from the fault definition"


def _json(path: Path) -> dict:
    """{} for a file that is missing, or that a run in progress has not finished writing."""
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _rows(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()] if path.is_file() else []


def gates(row: dict) -> str:
    return " ".join(SHORT[row[g]["status"]] for g in GATES)


def located_by(run: dict, diagnosis: dict) -> str | None:
    """Where the run got the faulty file from; None when it has no diagnosis (yet)."""
    if not diagnosis:
        return None
    if diagnosis.get("oracle_localisation"):
        return COPIED
    return "a model" if (diagnosis.get("provider_mode") or run.get("diag_mode")) in ("live", "replay") else "stack trace"


def detected_s(incident: dict) -> float | None:
    """Seconds until the incident: the last check, and the active signals that were measured after its plain requests."""
    check = incident.get("failing_check") or {}
    return None if check.get("t_s") is None else check["t_s"] + ((check.get("exercise") or {}).get("seconds") or 0)


def tie(run: dict, rows: list[dict]) -> dict | None:
    """Equal candidates at the top (orchestrator.choose: same decision, same number of changed lines): their id, which
    says nothing about the patches, decided which one was deployed or shown to a person. None when nothing was tied, when
    an operator chose, or when every AUTO_APPLY candidate was deployed anyway."""
    for decision in ("AUTO_APPLY", "ESCALATE"):
        group = [r for r in rows if r["decision"] == decision]
        if group:
            break
    else:
        return None
    sizes = [r["diff_lines"] for r in group if r.get("diff_lines") is not None]
    first = sorted((r for r in group if sizes and r.get("diff_lines") == min(sizes)), key=lambda r: r["candidate_id"])
    if len(first) < 2 or run.get("candidate") or (run.get("deploy_each") and decision == "AUTO_APPLY"):
        return None
    return {"decision": decision, "diff_lines": min(sizes), "candidates": [r["candidate_kind"] or r["candidate_id"] for r in first]}


def rollback(folder: Path, row: dict) -> dict | None:
    """Why a deployment was taken back; only_unmeasured: nothing wrong was seen, the monitor could not measure."""
    if not row.get("rolled_back") and not str(row["deploy_outcome"]).startswith("rollback"):
        return None
    record = _json(folder / row["candidate_id"] / "rollback.json")
    reasons = [str(b) for b in (record.get("failed_check") or {}).get("breaches") or [record.get("reason") or "not recorded"]]
    return {"run_id": folder.name, "fault_id": row["fault_id"], "candidate": row["candidate_kind"] or row["candidate_id"],
            "outcome": row["deploy_outcome"], "reasons": reasons,
            "only_unmeasured": all(r.startswith(UNMEASURED) for r in reasons)}


def _signals(watch: dict) -> list[str] | None:
    """The signals a watch had to measure: recorded, or (older record) from the same version of the experiment, or those
    its checks mention. None: not known."""
    if watch.get("signals") is not None:
        return watch["signals"]
    used = watch.get("experiment") or {}
    try:
        exp = experiments.load(used.get("name"), REPO)
        if exp.sha256 == used.get("sha256"):
            return exp.signals
    except experiments.ExperimentError:
        pass
    seen = {e["name"]: None for c in watch.get("check_list") or [] for kind in experiments.ACTIVE
            for e in (c.get("exercise") or {}).get(kind) or []}
    return list(seen) or None


def watch_row(folder: Path) -> dict:
    w = _json(folder / "healthy_watch.json")
    recorded, signals = w.get("result"), _signals(w) if w.get("experiment") else []
    missing = healthy_watch.unmeasured(w, signals) if signals is not None and "check_list" in w else {}
    result = recorded
    if recorded in (None, "running"):
        result = UNFINISHED
    elif recorded == "no_incident" and experiments.never_measured(missing):
        result = "invalid_unmeasured"
    return {"run_id": folder.name, "experiment": w.get("experiment"),
            "code_sha256": (w.get("provenance") or {}).get("code_sha256"),
            **{k: w.get(k) for k in ("watched_s", "checks", "checks_fired", "error")}, "result": result,
            "recorded_result": recorded, "unmeasured": missing,
            "recorded": bool(w),
            "unmeasured_known": bool(w) and (w.get("experiment") is None or (signals is not None and "check_list" in w)),
            "requests": ((w.get("load_check") or {}).get("summary") or {}).get("sent")}


def collect(data_dir: Path, pilot_rows: list[dict]) -> dict:
    pilot = {r["candidate_id"]: r for r in pilot_rows}                       # the newest row wins
    runs, candidates, watches, rollbacks = [], [], [], []
    for folder in sorted(p for p in (data_dir / "runs").glob("*") if p.is_dir()):
        if (folder / "healthy_watch.json").is_file() or (folder.name.startswith("healthy-watch-")
                                                         and not (folder / "run.json").is_file()):
            watches.append(watch_row(folder))
            continue
        run, incident = _json(folder / "run.json"), _json(folder / "incident.json")
        rows = _rows(folder / "evidence.jsonl")
        back = {r["candidate_id"]: b for r in rows if (b := rollback(folder, r))}
        rollbacks += back.values()
        runs.append({"run_id": folder.name, "recorded": bool(run), "fault_id": run.get("fault_id"),
                     "outcome": run.get("outcome") or UNFINISHED,
                     "error": run.get("error"), "experiment": run.get("experiment"),
                     "code_sha256": (run.get("provenance") or {}).get("code_sha256"),
                     "modes": f"{run.get('diag_mode')}/{run.get('patch_mode')}",
                     "rule": incident.get("rule"), "endpoint": incident.get("endpoint"),
                     "detected_s": detected_s(incident),
                     "located_by": located_by(run, _json(folder / "diagnosis.json")), "tie": tie(run, rows),
                     "scripted_approval": any(r["approval_source"] == "scripted_test" for r in rows),
                     "reproduction": _json(folder / "reproduction.json").get("status"),
                     "deployments": [f"{r['candidate_kind'] or r['candidate_id']}: {r['deploy_outcome']}"
                                     + (" (nothing wrong seen: could not be measured)"
                                        if back.get(r["candidate_id"], {}).get("only_unmeasured") else "")
                                     for r in rows if r["deploy_outcome"] not in (None, "not_deployed")]})
        for r in rows:
            old = pilot.get(r["candidate_id"])
            candidates.append({"run_id": folder.name, "fault_id": r["fault_id"], "kind": r["candidate_kind"],
                               "candidate_id": r["candidate_id"], "gates": gates(r), "decision": r["decision"],
                               "deploy_outcome": r["deploy_outcome"], "pilot_gates": gates(old) if old else None,
                               "pilot_decision": old["decision"] if old else None,
                               "same_as_pilot": bool(old) and (gates(r), r["decision"]) == (gates(old), old["decision"])})
    return {"runs": runs, "candidates": candidates, "rollbacks": rollbacks, "healthy_watches": watches}


def versions(data: dict, key: str) -> dict[str, list[str]]:
    """{hash of the method or of the code: the runs made with it}; "none" for a run that recorded no experiment. A folder
    without a readable record says nothing about its version: it is listed as unfinished, not as another method."""
    out: dict[str, list[str]] = {}
    for r in [*data["runs"], *data["healthy_watches"]]:
        if not r["recorded"]:
            continue
        value = r["code_sha256"] if key == "code" else (r["experiment"] or {}).get("sha256")
        out.setdefault(str(value or "none")[:8], []).append(r["run_id"])
    return out


def _cell(text, limit: int = 300) -> str:
    """One line for a table cell."""
    return " ".join(str(text).split())[:limit].replace("|", "\\|")


def _watch_missing(w: dict) -> str:
    if not w["unmeasured_known"]:
        return "not recorded"
    return "; ".join(f"{name}: {m['checks']} of {m['of']} checks ({_cell(m['reason'], 120)})"
                     for name, m in w["unmeasured"].items()) or "-"


def markdown(name: str, data: dict) -> str:
    out = [f"# {name}: what the runs show", "",
           "Made by `tools/experiment_report.py` from the run folders beside this file. The patches are scripted, not",
           "written by a model, unless the second word of the mode is `live` or `replay` (a recorded answer of a model).", ""]
    if any(r["scripted_approval"] for r in data["runs"]):
        out += ["Approvals marked * were given by the test script (`approval_source: scripted_test`), not by a person.", ""]
    out += ["| Fault | Run | Mode | Found by | after | Target test on the faulty code | Deployments | Outcome | Faulty file from |",
            "|---|---|---|---|---|---|---|---|---|"]
    for r in data["runs"]:
        error = r["error"].get("error") if isinstance(r["error"], dict) else r["error"]
        after = f"{r['detected_s']:.0f} s" if r["detected_s"] is not None else "-"
        found = r["rule"] or ("not yet" if r["outcome"] in ("running", UNFINISHED) else "not found")
        out.append(f"| {r['fault_id']} | `{r['run_id']}` | {r['modes']} | {found} | {after} "
                   f"| {'fails, as it must' if r['reproduction'] == 'confirmed' else r['reproduction'] or '-'} "
                   f"| {'<br>'.join(r['deployments']) or 'none'}{' *' if r['scripted_approval'] else ''} "
                   f"| {r['outcome']}{': ' + _cell(error) if error else ''} | {r['located_by'] or '-'} |")
    copied = [r for r in data["runs"] if r["located_by"] == COPIED]
    if copied:
        out += ["", f"In {len(copied)} of {sum(1 for r in data['runs'] if r['located_by'])} runs with a diagnosis the faulty "
                    f"file was {COPIED} ({', '.join(str(r['fault_id']) for r in copied)}). There the fault was detected without",
                "knowing which one it is, but the repair and the decision were told which file is faulty."]
    ties = [r for r in data["runs"] if r["tie"]]
    if ties:
        out += ["", "## Ties", "", "Candidates with the same decision and the same number of changed lines. Which one went first was",
                "decided by the candidate id, which says nothing about the patch.", "",
                "| Fault | Run | Decision | Changed lines | Tied, in the order of their ids |", "|---|---|---|---|---|"]
        out += [f"| {r['fault_id']} | `{r['run_id']}` | {r['tie']['decision']} | {r['tie']['diff_lines']} "
                f"| {', '.join(r['tie']['candidates'])} |" for r in ties]
    if data["rollbacks"]:
        out += ["", "## Rollbacks", "", "| Fault | Run | Candidate | Outcome | Why |", "|---|---|---|---|---|"]
        for b in data["rollbacks"]:
            why = _cell("; ".join(b["reasons"]))
            out.append(f"| {b['fault_id']} | `{b['run_id']}` | {b['candidate']} | {b['outcome']} "
                       f"| {'**Nothing wrong was seen in the patch; the monitor could not measure.** ' if b['only_unmeasured'] else ''}{why} |")
    out += ["", "| Fault | Candidate | Gates V0 V1 V2 V3 | Decision | Pilot gates | Pilot decision |", "|---|---|---|---|---|---|"]
    for c in data["candidates"]:
        out.append(f"| {c['fault_id']} | {c['kind'] or c['candidate_id']} | {c['gates']} | {c['decision']} "
                   f"| {c['pilot_gates'] or 'no row'} | {c['pilot_decision'] or 'no row'} |")
    if data["healthy_watches"]:
        out += ["", "## False alarms", "", "The healthy service under steady load, watched with the same signals.", "",
                "| Watch | Watched | Checks | Checks that fired | Requests | Result | Not measured |", "|---|---|---|---|---|---|---|"]
        for w in data["healthy_watches"]:
            row = [f"{w['watched_s']} s" if w["watched_s"] is not None else "-",
                   *("-" if w[k] is None else str(w[k]) for k in ("checks", "checks_fired", "requests"))]
            changed = f" (recorded as {w['recorded_result']})" if w["result"] == "invalid_unmeasured" != w["recorded_result"] else ""
            out.append(f"| `{w['run_id']}` | {' | '.join(row)} | {w['result']}{changed}"
                       f"{': ' + _cell(w['error']) if w['error'] else ''} | {_watch_missing(w)} |")
    out += ["", "## Versions", ""]
    for key, what in (("experiment", "Method (experiments/" + name + "/)"), ("code", "Code (pipeline/*.py)")):
        found = versions(data, key)
        out.append(f"- {what}: " + ("; ".join(f"`{h}` ({len(ids)} runs)" for h, ids in found.items())))
        if len(found) > 1:
            out[-1] += (". **Different versions of the method: these runs are not one result.**" if key == "experiment" else
                        ". The experiment's own files are the same, but the code of the pipeline changed between the runs.")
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
    evidence = REPO / "results" / "evidence.jsonl"
    excluded = set(analyse.load_analysis_exclusions(evidence)) if evidence.is_file() else set()
    data = collect(folder, analyse.eligible_rows(_rows(evidence), excluded))
    text = markdown(a.name, data)
    print(text)
    if a.write:
        (folder / "SUMMARY.md").write_text(text, encoding="utf-8", newline="\n")
        (folder / "summary.json").write_text(json.dumps(data, indent=1), encoding="utf-8", newline="\n")
    return 1 if len(versions(data, "experiment")) > 1 else 0


if __name__ == "__main__":
    raise SystemExit(main())
