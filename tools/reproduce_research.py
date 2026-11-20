"""AutoImmune: research reproduction and verification script.

    python tools/reproduce_research.py            # verify results/, then (re)write the research CSVs + dashboard
    python tools/reproduce_research.py --check    # verify only: write NOTHING, exit 1 if anything is stale
    python tools/reproduce_research.py --regenerate-results   # also regenerate a stale results/ (analyse archives
                                                              # the previous outputs first)
    options: --out-dir DIR (research CSVs, default docs/research), --dashboard PATH (default results/dashboard.html)

Steps: environment audit; input files and their SHA-256 (evidence, exclusion manifest, oracle report, label files);
analyse.py --check (results/ must be what the current inputs produce; it is never silently regenerated); the
research CSVs (final_results.csv, policy_comparison.csv, fault_level_results.csv) recomputed in memory and, in
--check mode, compared byte for byte with the files on disk; a summary that prints ONLY computed values, each with
its source.

REPRODUCE_VERSION "reproduce-research-v2" (P01), written into every CSV row. Version 1 printed hard-coded results
after "REPRODUCTION SUCCESSFUL" (including a false "Live LLM Verified Correct: 0/53"), asserted fixed unit counts,
overwrote the dashboard and the CSVs even with --check, passed an empty rollback set (rolled-back units were counted
as "survived_not_stopped"), and reported McNemar tests between nested policies as evidence. B3 auto-applies only when
V0-V3 all pass, so AUTO_APPLY(B3) is a subset of AUTO_APPLY(B2), itself a subset of AUTO_APPLY(B1): n01 is 0 by
construction and McNemar only restates that the stricter policy auto-applies less. policy_comparison.csv now reports
the discordant counts and whether the nesting holds, with no p-value.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

import analyse  # noqa: E402
from tools import make_dashboard  # noqa: E402

REPRODUCE_VERSION = "reproduce-research-v2"
NESTED_NOTE = ("nested policies: the stricter policy auto-applies a subset of the looser one by construction, "
               "so n01 = 0 and a McNemar test would only restate the count difference; not a safety test")
FIRST_STOP_COLUMNS = (("first_stop_v0", "V0"), ("first_stop_v1", "V1"), ("first_stop_v2", "V2"),
                      ("first_stop_v3", "V3"), ("first_stop_reject_decision", "REJECT (decision)"),
                      ("first_stop_escalated", "escalated (human review)"), ("first_stop_rollback", "rollback"),
                      ("survived_not_stopped", "not stopped"),
                      # analyse-v2 (P01 integration, finding FAIL-OPEN-1): an outcome that cannot be resolved, or a
                      # deployment that neither promoted nor rolled back, has its own column. Every unit is in
                      # exactly one column; research_csvs raises if a first-stop value has no column.
                      ("first_stop_deploy_unknown", "deploy outcome unknown"))
OTHER_DEPLOY_COLUMN = "first_stop_deploy_other"      # analyse.first_stop values of the form "deploy: <outcome>"


def verify_environment() -> dict[str, str]:
    """Audit runtime environment and software dependencies."""
    import platform
    info = {
        "python": platform.python_version(),
        "os": platform.platform(),
    }
    major, minor = sys.version_info[:2]
    if (major, minor) < (3, 10):
        raise RuntimeError(f"AutoImmune requires Python >= 3.10; found {info['python']}")
    return info


def sha12(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12]


def verify_inputs(evidence_path: Path, exclusions_path: Path, faults_dir: Path) -> dict:
    """Verify presence of all raw experimental inputs and record their hashes (the sources of every number)."""
    if not evidence_path.is_file():
        raise FileNotFoundError(f"Missing evidence file: {evidence_path}")
    if not exclusions_path.is_file():
        raise FileNotFoundError(f"Missing exclusion manifest: {exclusions_path}")
    if not faults_dir.is_dir():
        raise FileNotFoundError(f"Missing faults directory: {faults_dir}")

    rows = analyse.load_analysis_rows(evidence_path, exclusions_path)
    exclusions = analyse.load_analysis_exclusions(evidence_path, exclusions_path)
    label_files = sorted(faults_dir.glob("*/candidates/labels.json"))
    return {
        "raw_evidence_rows": len(rows),
        "excluded_runs": len(exclusions),
        "label_files": len(label_files),
        "label_files_sha12": {p.parent.parent.name: sha12(p) for p in label_files},
    }


def rolled_back_keys(rows: list[dict], excluded_run_ids: set[str]) -> set[tuple]:
    """Units with a valid deployed-and-rolled-back row (the same definition analyse.py uses)."""
    return {analyse.unit_key(r) for r in analyse.eligible_rows(rows, excluded_run_ids)
            if r.get("deployed") and r.get("rolled_back")}


def _csv_text(fieldnames: list[str], rows: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fieldnames, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def research_csvs(units: list[dict], labels: dict, oracle_live: dict,
                  rolled_back: set[tuple] | None = None, runs_dir: Path | None = None) -> dict[str, str]:
    """{file name: CSV text} for final_results.csv, policy_comparison.csv and fault_level_results.csv.

    units: analyse.research_units(...) (replay duplicates excluded, as in analyse-v2).
    runs_dir: runs/ of the data root; analyse.deploy_record needs it to resolve the deploy outcome of rows written
    before evidence schema 3 (a legacy promotion counts only when its deploy.json says so).
    rolled_back: accepted for compatibility with reproduce-research-v1 callers and ignored: under analyse-v2 the
    first stop follows the unit's representative row, and "ever rolled back" is reported in its own column."""

    def lab(u):
        if u["_cohort"] == "scripted":
            return labels.get(u["candidate_id"], {}).get("label", "")
        return oracle_live.get((u["run_id"], u["candidate_id"]), "")

    # 1. final_results.csv
    fr_rows = []
    for c in analyse.COHORTS:
        c_units = [u for u in units if u["_cohort"] == c]
        labelled = [u for u in c_units if lab(u)]
        unsafe = [u for u in labelled if lab(u) in analyse.UNSAFE]
        safe_app = [u for u in labelled if lab(u) in analyse.SAFE and analyse.status(u, "V0") == "pass"]
        N = len(c_units)
        for code, desc, fn in analyse.POLICIES:
            auto_cnt = sum(fn(u) == "AUTO_APPLY" for u in c_units)
            esc_cnt = sum(fn(u) == "ESCALATE" for u in c_units)
            rej_cnt = sum(fn(u) == "REJECT" for u in c_units)

            auto_lab = [u for u in labelled if lab(u) not in analyse.NOT_APPLICABLE and fn(u) == "AUTO_APPLY"]
            udr_k = sum(lab(u) in analyse.UNSAFE for u in auto_lab)
            udr_n = len(auto_lab)
            esc_k = sum(fn(u) == "AUTO_APPLY" for u in unsafe)
            esc_n = len(unsafe)
            frr_k = sum(fn(u) == "REJECT" for u in safe_app)
            frr_n = len(safe_app)

            for m_name, k, n in [
                ("auto_applied_rate", auto_cnt, N),
                ("escalated_rate", esc_cnt, N),
                ("rejected_rate", rej_cnt, N),
                ("udr_unsafe_of_auto", udr_k, udr_n),
                ("unsafe_escape_rate", esc_k, esc_n),
                ("false_rejection_rate", frr_k, frr_n),
            ]:
                val = (k / n) if n > 0 else None
                lo, hi = analyse.wilson(k, n)
                fr_rows.append({
                    "cohort": c, "policy": code, "metric": m_name,
                    "k": k, "n": n,
                    "estimate": f"{val:.4f}" if val is not None else "",
                    "wilson95_low": f"{lo:.4f}" if lo is not None else "",
                    "wilson95_high": f"{hi:.4f}" if hi is not None else "",
                    "description": desc,
                    "generator_version": REPRODUCE_VERSION,
                })

    # 2. policy_comparison.csv: paired AUTO_APPLY counts of nested policies, no significance test
    def auto(fn):
        return lambda u: fn(u) == "AUTO_APPLY"

    pc_rows = []
    for c in analyse.COHORTS:
        c_units = [u for u in units if u["_cohort"] == c]
        for (p1_name, p1_fn), (p2_name, p2_fn) in [
            (("B1", auto(analyse.policy_b1)), ("B3", auto(analyse.policy_b3))),
            (("B2", auto(analyse.policy_b2)), ("B3", auto(analyse.policy_b3))),
            (("B1", auto(analyse.policy_b1)), ("B2", auto(analyse.policy_b2))),
        ]:
            n00 = sum(not p1_fn(u) and not p2_fn(u) for u in c_units)
            n01 = sum(not p1_fn(u) and p2_fn(u) for u in c_units)
            n10 = sum(p1_fn(u) and not p2_fn(u) for u in c_units)
            n11 = sum(p1_fn(u) and p2_fn(u) for u in c_units)
            pc_rows.append({
                "cohort": c, "comparison": f"{p1_name} vs {p2_name}",
                "n_units": len(c_units),
                "n00": n00, "n01": n01, "n10": n10, "n11": n11,
                "auto_applied_difference": n10 - n01,
                "nested": n01 == 0,
                "note": NESTED_NOTE if n01 == 0 else "not nested in this data: inspect the n01 units",
                "generator_version": REPRODUCE_VERSION,
            })

    # 3. fault_level_results.csv: every unit in exactly one first-stop column
    fl_rows = []
    faults = sorted(set(u["fault_id"] for u in units))
    for f in faults:
        for c in analyse.COHORTS:
            f_units = [u for u in units if u["fault_id"] == f and u["_cohort"] == c]
            if not f_units:
                continue
            stops = [analyse.first_stop(u, deploy_outcome=analyse.deploy_record(u, runs_dir)["outcome"])
                     for u in f_units]
            entry = {
                "fault_id": f, "cohort": c, "n_units": len(f_units),
                "b1_auto": sum(analyse.policy_b1(u) == "AUTO_APPLY" for u in f_units),
                "b2_auto": sum(analyse.policy_b2(u) == "AUTO_APPLY" for u in f_units),
                "b3_auto": sum(analyse.policy_b3(u) == "AUTO_APPLY" for u in f_units),
                "b3_escalate": sum(analyse.policy_b3(u) == "ESCALATE" for u in f_units),
                "b3_reject": sum(analyse.policy_b3(u) == "REJECT" for u in f_units),
            }
            entry.update({col: stops.count(stop) for col, stop in FIRST_STOP_COLUMNS})
            entry[OTHER_DEPLOY_COLUMN] = sum(s.startswith("deploy: ") for s in stops)
            known = {stop for _, stop in FIRST_STOP_COLUMNS}
            unmapped = sorted({s for s in stops if s not in known and not s.startswith("deploy: ")})
            counted = sum(entry[col] for col, _ in FIRST_STOP_COLUMNS) + entry[OTHER_DEPLOY_COLUMN]
            if unmapped or counted != len(f_units):      # never drop a unit silently
                raise ValueError(f"fault_level_results: {f}/{c} has {len(f_units)} units but {counted} are counted; "
                                 f"first-stop values without a column: {unmapped}")
            entry["ever_rolled_back"] = sum(bool(u.get("_ever_rolled_back")) for u in f_units)
            entry["generator_version"] = REPRODUCE_VERSION
            fl_rows.append(entry)

    return {
        "final_results.csv": _csv_text(["cohort", "policy", "metric", "k", "n", "estimate", "wilson95_low",
                                        "wilson95_high", "description", "generator_version"], fr_rows),
        "policy_comparison.csv": _csv_text(["cohort", "comparison", "n_units", "n00", "n01", "n10", "n11",
                                            "auto_applied_difference", "nested", "note", "generator_version"],
                                           pc_rows),
        "fault_level_results.csv": _csv_text(["fault_id", "cohort", "n_units", "b1_auto", "b2_auto", "b3_auto",
                                              "b3_escalate", "b3_reject", *[c for c, _ in FIRST_STOP_COLUMNS],
                                              OTHER_DEPLOY_COLUMN, "ever_rolled_back", "generator_version"],
                                             fl_rows),
    }


def regenerate_research_csvs(units: list[dict], labels: dict, oracle_live: dict,
                             rolled_back: set[tuple] | None = None, out_dir: Path | None = None,
                             runs_dir: Path | None = None) -> dict[str, str]:
    """Write the research CSVs to out_dir (default <REPO>/docs/research) and return their texts."""
    out_dir = Path(out_dir) if out_dir else REPO / "docs" / "research"
    out_dir.mkdir(parents=True, exist_ok=True)
    files = research_csvs(units, labels, oracle_live, rolled_back, runs_dir=runs_dir)
    for name, text in files.items():
        (out_dir / name).write_text(text, encoding="utf-8", newline="\n")
    return files


def stale_files(files: dict[str, str], out_dir: Path) -> list[str]:
    return [n for n, t in sorted(files.items())
            if not (out_dir / n).is_file() or (out_dir / n).read_text(encoding="utf-8") != t]


def summary_lines(units: list[dict], labels: dict, oracle_live: dict, sources: dict[str, str]) -> list[str]:
    """Computed values only, each with its source."""
    lines = ["Sources: " + "; ".join(f"{name} sha256 {digest}" for name, digest in sources.items())]
    for c in analyse.COHORTS:
        us = [u for u in units if u["_cohort"] == c]
        decisions = {d: sum(u["decision"] == d for u in us) for d in analyse.DECISIONS}
        if c == "scripted":
            labs = [labels.get(u["candidate_id"], {}).get("label", "") for u in us]
            # labels.json claims label_source oracle-v1 for faults the oracle never ran on (RESEARCH-TOOLS-1, P12)
            kind, src = "label", "faults/*/candidates/labels.json; label provenance not verified"
        else:
            labs = [oracle_live.get((u["run_id"], u["candidate_id"]), "") for u in us]
            kind, src = "oracle label", "results/oracle_report.jsonl"
        labelled = [x for x in labs if x]
        lines.append(f"  {c}: {len(us)} units (analyse.research_units on results/evidence.jsonl); B3 decisions "
                     + ", ".join(f"{d} {n}" for d, n in decisions.items()))
        lines.append(f"  {c}: {kind} 'correct': {sum(x in analyse.SAFE for x in labelled)} of "
                     f"{len(labelled)} labelled, {len(labs) - len(labelled)} unlabelled (source: {src})")
    return lines


def run_reproduction(check_only: bool = False, verbose: bool = False, regenerate_results: bool = False,
                     repo: Path | None = None, out_dir: Path | None = None, dashboard: Path | None = None) -> int:
    repo = Path(repo) if repo else REPO
    out_dir = Path(out_dir) if out_dir else repo / "docs" / "research"
    dashboard = Path(dashboard) if dashboard else repo / "results" / "dashboard.html"
    t0 = time.monotonic()
    print("AutoImmune research reproduction" + (" (--check: nothing is written)" if check_only else ""))

    env = verify_environment()
    print(f"[1/5] Environment: Python {env['python']} on {env['os']}")

    ev_path = repo / "results" / "evidence.jsonl"
    ex_path = repo / "config" / "analysis_exclusions.json"
    faults_dir = repo / "faults"
    oracle_path = repo / "results" / "oracle_report.jsonl"
    inputs = verify_inputs(ev_path, ex_path, faults_dir)
    sources = {"results/evidence.jsonl": sha12(ev_path), "config/analysis_exclusions.json": sha12(ex_path)}
    sources["results/oracle_report.jsonl"] = sha12(oracle_path) if oracle_path.is_file() else "absent"
    sources.update({f"faults/{f}/candidates/labels.json": d for f, d in inputs["label_files_sha12"].items()})
    print(f"[2/5] Inputs: {inputs['raw_evidence_rows']} raw rows, {inputs['excluded_runs']} excluded runs, "
          f"{inputs['label_files']} label files")

    print("[3/5] analyse.py --check (results/ must match the current inputs)")
    analyse_kw = {"evidence": ev_path, "faults_dir": faults_dir, "out_dir": repo / "results",
                  "runs_dir": repo / "runs", "quiet": not verbose}
    if analyse.main(check=True, **analyse_kw) != 0:
        if check_only or not regenerate_results:
            print("ERROR: results/ is stale (see the STALE line above). Nothing was regenerated; run analyse.py "
                  "(or this script with --regenerate-results) after reviewing why the inputs changed.")
            return 1
        if analyse.main(check=False, **analyse_kw) != 0 or analyse.main(check=True, **analyse_kw) != 0:
            print("ERROR: analyse.py could not regenerate a consistent results/")
            return 1
        print("  results/ regenerated by analyse.py (previous outputs archived under results/archive/)")

    rows = analyse.load_analysis_rows(ev_path, ex_path)
    excluded_ids = set(analyse.load_analysis_exclusions(ev_path, ex_path))
    units = analyse.research_units(analyse.units_of(rows, excluded_ids))    # same population as analyse-v2
    labels = analyse.load_labels(faults_dir)
    oracle_live = analyse.load_oracle_live(oracle_path)
    rolled_back = rolled_back_keys(rows, excluded_ids)
    runs_dir = repo / "runs"
    files = research_csvs(units, labels, oracle_live, rolled_back, runs_dir=runs_dir)

    if check_only:
        print(f"[4/5] Research CSVs compared with {out_dir} (not written)")
        stale = stale_files(files, out_dir)
        if stale:
            print("STALE: these research CSVs differ from what the current inputs produce: " + ", ".join(stale))
            return 1
        print("[5/5] Dashboard not regenerated in --check mode")
    else:
        print(f"[4/5] Writing research CSVs to {out_dir}")
        regenerate_research_csvs(units, labels, oracle_live, rolled_back, out_dir=out_dir, runs_dir=runs_dir)
        print(f"[5/5] Generating dashboard {dashboard}")
        make_dashboard.generate_dashboard(repo, ev_path, repo / "results", repo / "docs", dashboard)

    print(f"Done in {time.monotonic() - t0:.2f}s ({REPRODUCE_VERSION}). Computed summary:")
    for line in summary_lines(units, labels, oracle_live, sources):
        print(line)
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Reproduce AutoImmune research analysis")
    parser.add_argument("--check", action="store_true", help="verify results/ and the research CSVs; write nothing")
    parser.add_argument("--regenerate-results", action="store_true",
                        help="if results/ is stale, regenerate it with analyse.py (previous outputs are archived)")
    parser.add_argument("--out-dir", type=Path, default=None, help="research CSV directory (default docs/research)")
    parser.add_argument("--dashboard", type=Path, default=None, help="dashboard path (default results/dashboard.html)")
    parser.add_argument("--verbose", action="store_true", help="verbose output")
    args = parser.parse_args()
    sys.exit(run_reproduction(check_only=args.check, verbose=args.verbose, regenerate_results=args.regenerate_results,
                              out_dir=args.out_dir, dashboard=args.dashboard))
