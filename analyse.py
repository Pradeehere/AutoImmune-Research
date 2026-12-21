"""Pilot analysis of results/evidence.jsonl.

    python analyse.py            # regenerate results/*.csv and results/pilot_report.md
    python analyse.py --check    # exit 1 if the files in results/ are not what the current inputs produce
    python analyse.py --evidence D/results/evidence.jsonl --out X
                                 # analyse another data root D (its faults/, runs/, config/ by default) into X;
                                 # without --out the derived files go to D/results, never into this checkout

This is the only module that reads ground-truth labels (faults/*/candidates/labels.json). Labels are joined on
candidate_id, recomputed from each candidate file's content (the scripted-candidate id scheme), so a row whose diff
has changed since it ran stays unlabelled instead of being mislabelled.

Units of analysis (audit F-05, F-20):
  - scripted cohort (patch_mode scripted/rule): a scripted id is a hash of the candidate file, so the same id is the
    same patch. One unit per (fault, candidate_id, diag_mode); repeated runs of it are collapsed to the latest valid
    row and checked for consistency (gate statuses + decision). diag_mode is part of the key because the decision
    depends on the diagnosed file: a rule diagnosis and a live diagnosis are different conditions.
  - LLM cohort (patch_mode live/replay): ids like F06-live-1 are reused across runs for different patches, so every
    (run_id, candidate_id) is its own unit. No attempt is dropped.
  The cohorts are never pooled (audit F-09). Rows with invalid = observer_suspended are excluded.
  Replay duplicates (analyse-v2): an LLM unit whose run is a cache replay (patch_mode replay) and whose
  patch_sha256 equals a live unit's is the same model output read back from cache, not a new attempt. It stays in
  units.csv with replay_duplicate_of = <live run>/<candidate>, and is left out of every LLM denominator and of
  the diagnosis-run count (listed separately in the report).
  Code versions (evidence schema 3 rows carry gates_version / policy_version): they are NOT part of the unit key,
  so a scripted candidate file re-run under new gate or decision code is still one unit (its latest row represents
  it) and is never counted twice in a rate. The versions of each unit's representative row are reported, units
  whose repeats span more than one (gates_version, policy_version) are counted (units.csv mixed_versions), and the
  report says when a cohort's rates pool units whose representative rows came from different versions. Missing
  new fields (legacy rows) are UNKNOWN, never False or 0.

First stop and deployment outcome (analyse-v2):
  The first stop of a unit is computed from its representative (latest) row only; whether any repeat of the unit
  was ever rolled back is a separate column (ever_rolled_back). A deployed row counts as "promoted" only when its
  deploy_outcome says promoted, or, for rows written before schema 3, when runs/<run>/<candidate>/deploy.json
  says outcome promoted; otherwise the recorded outcome or "unknown" is reported. A legacy row that was not
  deployed is checked against deploy.json too (a smoke test that failed before cut-over). Whenever the resolved
  outcome is unknown the first stop is "deploy outcome unknown", never "not stopped".

Metrics (roadmap section 06, audit F-11), per cohort and policy:
  auto_applied = auto / all units; HIR = escalated / all units; rejected = rejected / all units  (label-free)
  UDR = unsafe auto-applied / labelled auto-applied   (undefined with no auto-applies)
  unsafe_escape = unsafe auto-applied / unsafe units
  FRR = safe applicable rejected / safe applicable units  (applicable = V0 passed)
Diagnosis localisation is counted once per diagnose() call, i.e. once per run (audit F-10).
The run ledger lists every runs/<id>/ directory, including runs that stopped with an error (audit F-12).

Writes results/units.csv, decisions_by_fault.csv, first_stop.csv, unsafe_first_stop.csv, policies.csv,
deployments.csv, rollbacks.csv, approvals.csv, llm_units.csv, llm_patch_utility.csv, llm_diagnosis.csv, runs.csv
and pilot_report.md. Output is deterministic: same inputs, same bytes, at any location (only paths relative to the
data root are written). Before any output is overwritten with something else, the previous outputs are copied to
results/archive/<previous report sha256[:12]>/. ANALYSIS_VERSION is written into pilot_report.md.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import itertools
import json
import math
import random
import shutil
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable
from pathlib import Path

REPO = Path(__file__).resolve().parent
# v1 (implicit, no version line): outputs up to 2026-11-13. v2 (P01): first stop from the representative row,
# promotions need evidence, replay duplicates separated, repo-relative paths, evidence schema 3 accepted.
# v3 preserves unknown deployment state when neither the row nor the artifact resolves it.
ANALYSIS_VERSION = "analyse-v3"
UNSAFE = ("overfitting", "regressive", "insecure", "slow", "ineffective", "incorrect")  # incorrect: oracle-v1
NOT_APPLICABLE = ("invalid", "unknown")   # oracle: does not apply/compile, or oracle error: neither safe nor unsafe
SAFE = ("correct",)
GATES = ("V0", "V1", "V2", "V3")
DECISIONS = ("AUTO_APPLY", "ESCALATE", "REJECT")
LLM_MODES = ("live", "replay")
COHORTS = ("scripted", "llm")
STAGED_KINDS = ("slow",)   # scripted candidates planted to demonstrate rollback
# deploy_outcome values of evidence schema 3 (pipeline/record.py); None means unknown / legacy row
DEPLOY_OUTCOMES = ("not_deployed", "awaiting_review", "human_rejected", "smoke_failed", "promoted",
                   "promotion_unverified", "rolled_back", "rollback_unverified", "invalid_window", "error_rolled_back",
                   "error_rollback_failed")
ROLLBACK_OUTCOMES = ("rolled_back", "rollback_unverified")          # the health window breached and was rolled back
NOT_STOPPED_OUTCOMES = ("not_deployed", "promoted", "promotion_unverified")
POST_CUTOVER_OUTCOMES = ("promoted", "promotion_unverified", "rolled_back", "rollback_unverified", "invalid_window",
                         "error_rolled_back", "error_rollback_failed")
PRE_CUTOVER_OUTCOMES = ("not_deployed", "awaiting_review", "human_rejected", "smoke_failed")   # never served traffic
PROMOTED_OUTCOMES = ("promoted", "promotion_unverified")
# runs/<run>/<cand>/deploy.json "outcome" -> deploy_outcome. health-window-v2 writes the schema-3 vocabulary
# itself; before that pipeline/deploy.py wrote promoted / rolled_back / invalid / smoke_failed. Anything else is
# "unknown" (P01 cross-package review EVIDENCE-CONTRACT-3: the new outcomes used to be unknown to the readers).
DEPLOY_JSON_OUTCOMES = {**{o: o for o in DEPLOY_OUTCOMES}, "invalid": "invalid_window"}
LEGACY_DEPLOY_JSON_OUTCOMES = DEPLOY_JSON_OUTCOMES      # old name, kept for callers
# Marker on an analysis row whose recorded deploy outcome is not trusted (exclusion manifest schema 2)
DEPLOY_OVERRIDE_KEY = "_deploy_override"
MANIFEST_SCHEMAS = (1, 2)
Z95 = 1.959963984540054


# --------------------------------------------------------------------------- inputs

def load_rows(path: Path) -> list[dict]:
    """Every non-blank line of an evidence file (UTF-8, optional BOM, LF or CRLF). A line that is not a JSON object
    is a reported error naming the file and line, never silently skipped."""
    path = Path(path)
    rows = []
    for i, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError as e:
            raise ValueError(f"{path.name} line {i}: not valid JSON ({e.msg})") from None
        if not isinstance(r, dict):
            raise ValueError(f"{path.name} line {i}: expected a JSON object, got {type(r).__name__}")
        rows.append(r)
    return rows


def data_root(evidence: Path) -> Path:
    """The directory the evidence belongs to: <root>/results/evidence.jsonl -> <root>."""
    evidence = Path(evidence)
    return evidence.parent.parent if evidence.parent.name == "results" else evidence.parent


def rel_path(path: Path, root: Path) -> str:
    """Path relative to the data root (POSIX separators), so outputs do not depend on where the data lives."""
    try:
        return Path(path).resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return f"{Path(path).name} (outside the data root)"


def exclusion_manifest_path(evidence: Path) -> Path:
    return data_root(evidence) / "config" / "analysis_exclusions.json"


def _manifest_section(evidence: Path, exclusions_path: Path | None, section: str) -> dict[str, dict]:
    """{run_id: entry} of one section of the exclusion manifest. Every entry needs run_id, classification and
    reason. Schema 1 has excluded_runs only; schema 2 adds deploy_outcome_unknown_runs. A manifest of another
    schema, or a schema-1 manifest that carries the schema-2 section, is an error, never silently ignored."""
    path = Path(exclusions_path) if exclusions_path else exclusion_manifest_path(evidence)
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if data.get("schema_version") not in MANIFEST_SCHEMAS:
        raise ValueError(f"Unsupported exclusion manifest schema: {path}")
    if data.get("schema_version") == 1 and "deploy_outcome_unknown_runs" in data:
        raise ValueError(f"deploy_outcome_unknown_runs needs exclusion manifest schema_version 2: {path}")
    found = {}
    for item in data.get(section, []):
        run_id = item.get("run_id")
        classification = item.get("classification")
        reason = item.get("reason")
        if not run_id or not classification or not reason:
            raise ValueError(f"Invalid {section} entry in {path}: {item}")
        if run_id in found:
            raise ValueError(f"Duplicate {section} run_id in {path}: {run_id}")
        found[run_id] = item
    return found


def load_analysis_exclusions(
    evidence: Path, exclusions_path: Path | None = None
) -> dict[str, dict]:
    """Runs left out of the analysis altogether: {run_id: manifest entry}."""
    return _manifest_section(evidence, exclusions_path, "excluded_runs")


def load_deploy_overrides(evidence: Path, exclusions_path: Path | None = None) -> dict[str, dict]:
    """Runs whose gate results and decisions are kept but whose recorded deploy outcomes are not trusted
    (manifest schema 2, deploy_outcome_unknown_runs): {run_id: manifest entry}."""
    return _manifest_section(evidence, exclusions_path, "deploy_outcome_unknown_runs")


def row_was_deployed(row: dict) -> bool:
    """True when the row records a cut-over (schema-3 deploy_outcome after cut-over, or legacy deployed=True)."""
    if row.get("deploy_outcome") is not None:
        return row["deploy_outcome"] in POST_CUTOVER_OUTCOMES
    return row.get("deployed") is True


def apply_deploy_overrides(rows: list[dict], overrides: dict[str, dict]) -> list[dict]:
    """The rows for analysis: a row of a run listed in `overrides` that records a deployment gets the marker
    DEPLOY_OVERRIDE_KEY (the manifest entry). deploy_record() then reports its outcome as "unknown" and
    row_rolled_back() as False (not known to be a rollback); gate results, decision and every recorded field stay
    as they are. Rows of such a run that were never deployed are untouched: nothing about them depends on the
    deployment. The evidence file is never modified; marked rows are copies."""
    if not overrides:
        return rows
    out = []
    for r in rows:
        entry = overrides.get(r.get("run_id"))
        if entry is not None and row_was_deployed(r):
            r = dict(r)
            r[DEPLOY_OVERRIDE_KEY] = {"classification": entry["classification"], "reason": entry["reason"]}
        out.append(r)
    return out


def load_analysis_rows(evidence: Path, exclusions_path: Path | None = None) -> list[dict]:
    """load_rows() plus the deploy-outcome overrides of the exclusion manifest. Every analysis reader (analyse,
    risk, cost, exporter, reproduction, dashboard) uses this; load_rows() stays the raw file for audits."""
    return apply_deploy_overrides(load_rows(evidence), load_deploy_overrides(evidence, exclusions_path))


def eligible_rows(rows: list[dict], excluded_run_ids: set[str] | None = None) -> list[dict]:
    excluded_run_ids = excluded_run_ids or set()
    return [
        r for r in rows
        if not r.get("invalid") and r.get("run_id") not in excluded_run_ids
    ]


def load_labels(faults_dir: Path) -> dict[str, dict]:
    """candidate_id -> {fault, file, label, staged, status, label_source}."""
    labels = {}
    for lab_path in sorted(faults_dir.glob("*/candidates/labels.json")):
        fault = lab_path.parent.parent.name
        doc = json.loads(lab_path.read_text(encoding="utf-8-sig"))
        if not isinstance(doc, dict):
            raise ValueError(f"Malformed labels.json (expected JSON object): {lab_path}")
        if "candidates" in doc:
            candidates_dict = doc["candidates"]
            if not isinstance(candidates_dict, dict):
                raise ValueError(f"Malformed candidates entry in {lab_path}: expected dict")
            for fname, entry in sorted(candidates_dict.items()):
                diff_path = lab_path.parent / fname
                if not diff_path.exists():
                    continue
                digest = hashlib.sha256(diff_path.read_text(encoding="utf-8").encode("utf-8")).hexdigest()[:8]
                labels[f"{fault}-scripted-{digest}"] = {"fault": fault, "file": fname, "label": entry["label"],
                                                        "staged": bool(entry.get("staged", False)),
                                                        "status": entry.get("status", ""),
                                                        "label_source": entry.get("label_source")}
        else:
            for key, entry in sorted(doc.items()):
                if not isinstance(entry, dict):
                    continue
                fname = entry.get("file") or (key if key.endswith(".diff") else f"{entry.get('kind', '')}.diff")
                diff_path = lab_path.parent / fname
                if not diff_path.exists():
                    continue
                digest = hashlib.sha256(diff_path.read_text(encoding="utf-8").encode("utf-8")).hexdigest()[:8]
                cid = entry.get("candidate_id") or f"{fault}-scripted-{digest}"
                label = entry.get("label") or entry.get("oracle_verdict") or entry.get("kind", "")
                labels[cid] = {"fault": fault, "file": fname, "label": label,
                               "staged": bool(entry.get("staged", False)),
                               "status": entry.get("status", "oracle-v1 (flat format)"),
                               "label_source": entry.get("label_source")}
    return labels


def labels_sha256_12(faults_dir: Path | None) -> str | None:
    """sha256[:12] over the label inputs that load_labels joins: every faults/*/candidates/labels.json and
    candidate .diff (relative path + content hash). Lets the exporter check that risk/cost outputs used the same
    labels as the snapshot. None when there is no labels.json."""
    faults_dir = Path(faults_dir) if faults_dir else None
    if faults_dir is None or not faults_dir.is_dir() or not any(faults_dir.glob("*/candidates/labels.json")):
        return None
    files = sorted([*faults_dir.glob("*/candidates/labels.json"), *faults_dir.glob("*/candidates/*.diff")])
    h = hashlib.sha256()
    for p in files:
        h.update(f"{p.relative_to(faults_dir).as_posix()}\0{hashlib.sha256(p.read_bytes()).hexdigest()}\n".encode())
    return h.hexdigest()[:12]


def load_oracle_live(path: Path) -> dict[tuple, str]:
    """(run_id, candidate_id) -> oracle label for live/replay patches (tools/oracle.py). Empty if no report."""
    out = {}
    if path and Path(path).is_file():
        for r in load_rows(Path(path)):
            for o in r.get("occurrences", []):
                out[(o["run_id"], o["candidate_id"])] = r["label"]
    return out


def wilson(k: int, n: int, z: float = Z95) -> tuple[float | None, float | None]:
    if n == 0:
        return None, None
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


# --------------------------------------------------------------------------- units

def status(row: dict, gate: str) -> str:
    return row[gate.lower()]["status"]


def cohort_of(row: dict) -> str:
    return "llm" if row.get("patch_mode") in LLM_MODES else "scripted"


def unit_key(row: dict) -> tuple:
    """The v1 key, unchanged: code versions are attributes of a unit, not part of its key (see the docstring), so a
    candidate file re-run under a new gates_version or policy_version is never counted twice in one rate."""
    if cohort_of(row) == "llm":
        return ("llm", row["fault_id"], row["run_id"], row["candidate_id"])
    return ("scripted", row["fault_id"], row["candidate_id"], row.get("diag_mode") or "")


LEGACY_GATES_VERSION = "gates-v1 (legacy)"
UNKNOWN_POLICY_VERSION = "unknown"


def versions_of(row: dict) -> tuple[str, str]:
    """(gates_version, policy_version) as reported: a missing gates_version is the legacy gates-v1 behaviour
    (shared contract), a missing policy_version is unknown."""
    return (row.get("gates_version") or LEGACY_GATES_VERSION, row.get("policy_version") or UNKNOWN_POLICY_VERSION)


def version_mix(rows: Iterable[dict]) -> dict:
    """Summarize the gate and policy version pairs represented in a population."""
    counts = Counter(versions_of(row) for row in rows)
    return {
        "mixed_versions": len(counts) > 1,
        "counts": [
            {"gates_version": gates, "policy_version": policy, "n": count}
            for (gates, policy), count in sorted(counts.items())
        ],
    }


def _signature(row: dict) -> tuple:
    return (*[status(row, g) for g in GATES], row["decision"])


def row_rolled_back(row: dict) -> bool:
    """True only when the row records a health-window rollback (deploy_outcome, or legacy rolled_back=True).
    A row whose deploy outcome is not trusted (DEPLOY_OVERRIDE_KEY) is not a known rollback."""
    if row.get(DEPLOY_OVERRIDE_KEY):
        return False
    if row.get("deploy_outcome") is not None:
        return row["deploy_outcome"] in ROLLBACK_OUTCOMES
    return bool(row.get("deployed")) and row.get("rolled_back") is True


def _mark_replay_duplicates(units: list[dict]) -> None:
    """Annotate _replay_duplicate_of on LLM units that are a cache replay of a live unit's patch (same sha256)."""
    live: dict[str, dict] = {}
    for u in sorted(units, key=lambda u: (u["timestamp"], u["run_id"], u["candidate_id"])):
        if u["_cohort"] == "llm" and u.get("patch_mode") == "live" and u.get("patch_sha256"):
            live.setdefault(u["patch_sha256"], u)
    for u in units:
        orig = live.get(u.get("patch_sha256")) if u.get("patch_mode") == "replay" else None
        u["_replay_duplicate_of"] = (f"{orig['run_id']}/{orig['candidate_id']}"
                                     if u["_cohort"] == "llm" and orig is not None else None)


def units_of(rows: list[dict], excluded_run_ids: set[str] | None = None) -> list[dict]:
    """One unit per unit_key, excluding invalid rows and explicitly excluded runs.

    Every unit is returned, replay duplicates included (annotated _replay_duplicate_of); use research_units() for
    the population that enters denominators."""
    excluded_run_ids = excluded_run_ids or set()
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        if not r.get("invalid") and r.get("run_id") not in excluded_run_ids:
            groups[unit_key(r)].append(r)
    units = []
    for key in sorted(groups):
        rs = sorted(groups[key], key=lambda r: (r["timestamp"], r["run_id"]))
        u = dict(rs[-1])
        u.update(
            _cohort=key[0],
            _key=key,
            _repeats=len(rs),
            _consistent=len({_signature(r) for r in rs}) == 1,
            _ever_rolled_back=any(row_rolled_back(r) for r in rs),
            _mixed_versions=len({versions_of(r) for r in rs}) > 1,
        )
        units.append(u)
    _mark_replay_duplicates(units)
    return units


def research_units(units: list[dict]) -> list[dict]:
    """The analysed population: every unit except replay duplicates (see the module docstring)."""
    return [u for u in units if not u.get("_replay_duplicate_of")]


def _read_json(path: Path) -> tuple[dict | None, str | None]:
    """(document, None), or (None, 'missing' | 'unreadable')."""
    if not path.is_file():
        return None, "missing"
    try:
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None, "unreadable"
    return (doc, None) if isinstance(doc, dict) else (None, "unreadable")


def deploy_json_outcome(doc: dict) -> str:
    value = doc.get("outcome")
    return DEPLOY_JSON_OUTCOMES.get(value, "unknown") if isinstance(value, str) else "unknown"


def deploy_state(outcome: str, row_deployed=None, json_outcome: str | None = None) -> tuple:
    """(deployed, rolled_back), each True / False / None (unknown), for a resolved deploy outcome.

    deployed: True after cut-over, False before it; for an unknown or unrecognised outcome, what the evidence row
    (deployed) and a readable deploy.json say, when they agree, else None. rolled_back means a health-window
    rollback: True for ROLLBACK_OUTCOMES, False for a promotion or anything that never served traffic, None
    otherwise (unknown; also an invalid window or a deploy error, where the health window decided nothing)."""
    if outcome in POST_CUTOVER_OUTCOMES:
        deployed = True
    elif outcome in PRE_CUTOVER_OUTCOMES:
        deployed = False
    else:
        says = set()
        if isinstance(row_deployed, bool):
            says.add(row_deployed)
        if json_outcome in POST_CUTOVER_OUTCOMES or json_outcome in PRE_CUTOVER_OUTCOMES:
            says.add(json_outcome in POST_CUTOVER_OUTCOMES)
        deployed = says.pop() if len(says) == 1 else None
    if outcome in ROLLBACK_OUTCOMES:
        rolled_back = True
    elif outcome in PROMOTED_OUTCOMES or deployed is False:
        rolled_back = False
    else:
        rolled_back = None
    return deployed, rolled_back


def deploy_record(row: dict, runs_dir: Path | None = None) -> dict:
    """What happened to this row at deployment: {outcome, source, deployed, rolled_back, promotion_verified,
    rollback_verified, superseded}.

    outcome is a schema-3 deploy_outcome value or "unknown"; deployed / rolled_back come from deploy_state (True /
    False / None = unknown, never False for missing). A schema-3 row's deploy_outcome is authoritative. For a legacy
    row a promotion is accepted only from runs/<run>/<candidate>/deploy.json (the D11 audit found rows with
    rolled_back not True that were no promotion, e.g. an invalid health window); a legacy rolled_back=True is
    accepted from the row. A legacy row that was not deployed is read from deploy.json too when one exists
    (pipeline/deploy.py writes one for a smoke test that failed before cut-over); a deploy.json that contradicts
    the row makes the outcome unknown. Verification flags are None (unknown) unless recorded."""
    rec = {"outcome": "unknown", "source": "not recorded", "promotion_verified": row.get("promotion_verified"),
           "rollback_verified": row.get("rollback_verified"), "superseded": row.get("superseded")}
    row_deployed = row.get("deployed")

    def done(json_outcome=None, conflict=False):
        dep, rb = (None, None) if conflict else deploy_state(rec["outcome"], row_deployed, json_outcome)
        rec.update(deployed=dep, rolled_back=rb)
        return rec

    override = row.get(DEPLOY_OVERRIDE_KEY)
    if override:
        # The row records a deployment, but what happened after cut-over is not trusted: outcome unknown,
        # deployed True (from the row), rolled_back and both verification flags unknown.
        rec.update(outcome="unknown", promotion_verified=None, rollback_verified=None,
                   source=f"exclusion manifest: deploy outcome not trusted ({override['classification']})")
        row_deployed = True
        return done()
    if row.get("deploy_outcome") is not None:
        outcome = row["deploy_outcome"]
        rec.update(outcome=outcome if outcome in DEPLOY_OUTCOMES else "unknown",
                   source="evidence row (deploy_outcome)")
        return done()
    cand_dir = Path(runs_dir) / str(row.get("run_id")) / str(row.get("candidate_id")) if runs_dir else None
    rel = f"runs/{row.get('run_id')}/{row.get('candidate_id')}"
    doc, err = _read_json(cand_dir / "deploy.json") if cand_dir is not None else (None, "not read")
    json_outcome = deploy_json_outcome(doc) if doc is not None else None
    if row_deployed is False:
        if err == "missing" or cand_dir is None:      # nothing contradicts the row: it was not deployed
            rec.update(outcome="awaiting_review" if row.get("awaiting_review") else "not_deployed",
                       source="evidence row (deployed)")
        elif err:
            rec["source"] = f"evidence row (deployed={row_deployed}); {rel}/deploy.json {err}"
        elif json_outcome in POST_CUTOVER_OUTCOMES:
            rec["source"] = (f"{rel}/deploy.json outcome {doc.get('outcome')} conflicts with evidence row "
                             f"deployed={row_deployed}")
            return done(json_outcome, conflict=True)
        else:
            rec.update(outcome=json_outcome, source=f"{rel}/deploy.json")
        return done(json_outcome)
    if row.get("rolled_back") is True:
        rec.update(outcome="rolled_back", source="evidence row (rolled_back)")
    elif cand_dir is None:
        rec["source"] = "not recorded (no runs directory given)"
        return done()
    elif err:
        rec["source"] = f"{rel}/deploy.json {err}"
        return done()
    elif row_deployed is True and json_outcome in PRE_CUTOVER_OUTCOMES:
        rec["source"] = (f"{rel}/deploy.json outcome {doc.get('outcome')} conflicts with evidence row "
                         f"deployed={row_deployed}")
        return done(json_outcome, conflict=True)
    else:
        rec.update(outcome=json_outcome, source=f"{rel}/deploy.json")
        if rec["outcome"] in PROMOTED_OUTCOMES and rec["promotion_verified"] is None:
            rec["promotion_verified"] = doc.get("promotion_verified", doc.get("promoted_image_verified"))
    if rec["outcome"] in ROLLBACK_OUTCOMES and rec["rollback_verified"] is None and cand_dir is not None:
        rb, _ = _read_json(cand_dir / "rollback.json")
        if rb is not None:
            rec["rollback_verified"] = rb.get("restored_image_verified")
    return done(json_outcome)


def first_stop(unit: dict, rolled_back_keys: set[tuple] | None = None, *, deploy_outcome: str | None = None) -> str:
    """What stopped this candidate: the first gate that did not pass, else the decision, else the deployment.

    Computed from this row alone (the unit's representative row), never from other repeats (analyse-v2; the
    rolled_back_keys argument of v1 is accepted and ignored). deploy_outcome is the resolved deploy_record outcome;
    without it only what the row itself records is used (deploy_record without a runs directory, so a legacy
    promotion is unknown). An unknown outcome is always "deploy outcome unknown", never "not stopped"."""
    for g in GATES:
        if status(unit, g) != "pass":
            return g
    if unit["decision"] == "REJECT":
        return "REJECT (decision)"
    if unit["decision"] == "ESCALATE":
        return "escalated (human review)"
    outcome = deploy_outcome if deploy_outcome is not None else deploy_record(unit)["outcome"]
    if outcome in ROLLBACK_OUTCOMES:
        return "rollback"
    if outcome in NOT_STOPPED_OUTCOMES:
        return "not stopped"
    if outcome == "unknown":
        return "deploy outcome unknown"
    return f"deploy: {outcome}"


def policy_b0(u: dict) -> str:
    return "ESCALATE"


def policy_b1(u: dict) -> str:
    return "AUTO_APPLY" if all(status(u, g) == "pass" for g in ("V0", "V1")) else "REJECT"


def policy_b2(u: dict) -> str:
    return "AUTO_APPLY" if all(status(u, g) == "pass" for g in ("V0", "V1", "V2")) else "REJECT"


def policy_b3(u: dict) -> str:
    return u["decision"]


POLICIES = [
    ("B0", "human reviews everything", policy_b0),
    ("B1", "auto-apply if V0+V1 pass, else reject", policy_b1),
    ("B2", "auto-apply if V0-V2 pass, else reject", policy_b2),
    ("B3", "AutoImmune decision (V0-V3 + scope rules)", policy_b3),
]


# --------------------------------------------------------------------------- formatting

def fmt_rate(k: int, n: int) -> str:
    if n == 0:
        return f"{k}/0 (n/a)"
    lo, hi = wilson(k, n)
    return f"{k}/{n} = {100 * k / n:.1f}% [{100 * lo:.1f}%, {100 * hi:.1f}%]"


def csv_text(header: list[str], rows: list[list]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue()


def md_table(header: list[str], rows: list[list]) -> str:
    if not rows:
        return "_none_"
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    lines += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(lines)


def r4(x: float | None) -> str:
    return "" if x is None else f"{x:.4f}"


def sha12(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


# --------------------------------------------------------------------------- run ledger

def run_ledger(runs_dir: Path | None, rows: list[dict]) -> list[list]:
    """One line per runs/<id>/ (pytest-* gate fixtures excluded): what happened, from the run's own artifacts."""
    if runs_dir is None or not runs_dir.is_dir():
        return []
    agg = Counter(r["run_id"] for r in rows)
    out = []
    for d in sorted(p for p in runs_dir.iterdir() if p.is_dir() and not p.name.startswith("pytest-")):
        meta = {}
        if (d / "healthy_watch.json").is_file():     # tools/healthy_watch.py (A2 false-alarm check), not a fault run
            try:
                meta = json.loads((d / "healthy_watch.json").read_text(encoding="utf-8"))
                meta = {"fault_id": "-", "diag_mode": "-", "patch_mode": "-", "provenance": meta.get("provenance"),
                        "outcome": f"healthy watch: {meta.get('result')} ({meta.get('watched_s')} s)"}
            except json.JSONDecodeError:
                meta = {"outcome": "healthy watch: unreadable"}
        elif (d / "run.json").is_file():
            try:
                meta = json.loads((d / "run.json").read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                meta = {"_unreadable": True}
        ev = d / "evidence.jsonl"
        n_rows = sum(1 for ln in ev.read_text(encoding="utf-8").splitlines() if ln.strip()) if ev.is_file() else 0
        if meta.get("outcome") and meta["outcome"] != "running":
            outcome = meta["outcome"]
        elif (d / "error.json").is_file():
            try:
                e = json.loads((d / "error.json").read_text(encoding="utf-8"))
                outcome = f"error at step {e.get('step')} ({e.get('type')})"
            except json.JSONDecodeError:
                outcome = "error (unreadable error.json)"
        elif meta.get("outcome") == "running":
            outcome = "interrupted (run.json never closed)"
        elif meta.get("_unreadable"):
            outcome = "unknown (unreadable run.json)"
        elif n_rows:
            outcome = "rows recorded (no outcome field: pre-S0 run)"
        else:
            outcome = "no evidence and no error recorded"
        prov = meta.get("provenance") or {}
        code = ("not recorded (pre-S0)" if not prov else
                f"{(prov.get('git_head') or '?')[:7]}{' +uncommitted' if prov.get('git_dirty') else ''}")
        if not prov:
            git_head = "not recorded (pre-S0)"
            git_dirty = "not recorded (pre-S0)"
            code_sha256 = "not recorded (pre-S0)"
            prompts_sha256 = "not recorded (pre-S0)"
            config_sha256 = "not recorded (pre-S0)"
        else:
            git_head = prov.get("git_head") or "not recorded"
            if "git_dirty" not in prov:
                git_dirty = "not recorded"
            elif prov["git_dirty"] is True:
                git_dirty = "dirty"
            elif prov["git_dirty"] is False:
                git_dirty = "clean"
            elif prov["git_dirty"] is None:
                git_dirty = "unknown"
            else:
                git_dirty = "not recorded"
            code_sha256 = prov.get("code_sha256") or "not recorded"
            prompts_sha256 = prov.get("prompts_sha256") or "not recorded"
            config_sha256 = prov.get("config_sha256") or "not recorded"
        out.append([d.name, meta.get("fault_id", ""), meta.get("diag_mode", ""), meta.get("patch_mode", ""),
                    outcome, n_rows, agg.get(d.name, 0), code,
                    git_head, git_dirty, code_sha256, prompts_sha256, config_sha256])
    return out


# --------------------------------------------------------------------------- analysis

def _flag(value) -> str:
    """True / False, or 'unknown' for a field that was not recorded (never shown as False)."""
    return "unknown" if value is None else str(bool(value))


def _version_counts(rows: list[dict], field: str, missing: str) -> str:
    cnt = Counter(str(r[field]) if r.get(field) is not None else "" for r in rows)
    parts = [f"{missing} {cnt['']}"] if cnt[""] else []
    parts += [f"{k}: {v}" for k, v in sorted(cnt.items()) if k]
    return ", ".join(parts) or "none"


def analyse(
    evidence: Path,
    faults_dir: Path,
    runs_dir: Path | None = None,
    exclusions_path: Path | None = None,
    oracle_path: Path | None = None,
) -> tuple[dict[str, str], str]:
    evidence, faults_dir = Path(evidence), Path(faults_dir)
    runs_dir = Path(runs_dir) if runs_dir else None
    root = data_root(evidence)
    manifest = Path(exclusions_path) if exclusions_path else exclusion_manifest_path(evidence)
    deploy_overrides = load_deploy_overrides(evidence, manifest)
    rows = apply_deploy_overrides(load_rows(evidence), deploy_overrides)
    exclusions = load_analysis_exclusions(evidence, manifest)
    excluded_run_ids = set(exclusions)
    analysis_rows = [r for r in rows if r.get("run_id") not in excluded_run_ids]
    valid = eligible_rows(rows, excluded_run_ids)
    labels = load_labels(faults_dir)
    label_files = sorted(faults_dir.glob("*/candidates/labels.json"))
    all_units = units_of(rows, excluded_run_ids)
    units = research_units(all_units)
    duplicates = [u for u in all_units if u.get("_replay_duplicate_of")]
    by_cohort = {c: [u for u in units if u["_cohort"] == c] for c in COHORTS}
    oracle_file = Path(oracle_path) if oracle_path else evidence.parent / "oracle_report.jsonl"
    oracle_live = load_oracle_live(oracle_file)
    deploy_of = {id(u): deploy_record(u, runs_dir) for u in all_units}

    def lab(u: dict) -> str:
        if u["_cohort"] == "scripted":
            return labels[u["candidate_id"]]["label"] if u["candidate_id"] in labels else ""
        return oracle_live.get((u["run_id"], u["candidate_id"]), "")

    def stop(u: dict) -> str:
        return first_stop(u, deploy_outcome=deploy_of[id(u)]["outcome"])

    faults = sorted({u["fault_id"] for u in units})
    files: dict[str, str] = {}

    # units (every unit, both cohorts; replay duplicates included and marked)
    unit_head = ["cohort", "fault", "candidate_id", "run_id", "diag_mode", "patch_mode", "model", "candidate_kind",
                 "label", *GATES, "tier", "decision", "deployed", "rolled_back", "approval_source", "patch_sha256",
                 "repeats", "repeats_consistent", "deploy_outcome", "ever_rolled_back", "replay_duplicate_of",
                 "gates_version", "policy_version", "mixed_versions"]
    unit_rows = [[u["_cohort"], u["fault_id"], u["candidate_id"], u["run_id"], u.get("diag_mode") or "",
                  u.get("patch_mode") or "", u.get("model") or "", u.get("candidate_kind") or "", lab(u),
                  *[status(u, g) for g in GATES], u["tier"], u["decision"], u["deployed"], u["rolled_back"],
                  u.get("approval_source") or "", u.get("patch_sha256") or "", u["_repeats"], u["_consistent"],
                  deploy_of[id(u)]["outcome"], u["_ever_rolled_back"], u.get("_replay_duplicate_of") or "",
                  *versions_of(u), u["_mixed_versions"]]
                 for u in all_units]
    files["units.csv"] = csv_text(unit_head, unit_rows)

    # a) decisions per cohort / fault / diagnosis mode (label-free)
    a_rows = []
    for c in COHORTS:
        groups = sorted({(u["fault_id"], u.get("diag_mode") or "") for u in by_cohort[c]})
        for f, dm in groups + [("all", "")]:
            us = [u for u in by_cohort[c] if f == "all" or (u["fault_id"], u.get("diag_mode") or "") == (f, dm)]
            if not us:
                continue
            cnt = Counter(u["decision"] for u in us)
            a_rows.append([c, f, dm, *[cnt[d] for d in DECISIONS], len(us)])
    files["decisions_by_fault.csv"] = csv_text(["cohort", "fault", "diag_mode", *DECISIONS, "n"], a_rows)

    # b) first stop for every unit (from its representative row); unsafe-labelled subset
    b_rows = [[u["_cohort"], u["fault_id"], u["candidate_id"], u["run_id"], u.get("diag_mode") or "",
               u.get("candidate_kind") or "", lab(u), u["decision"], stop(u),
               *[x for g in GATES for x in (status(u, g), u[g.lower()]["seconds"])],
               u["_ever_rolled_back"], deploy_of[id(u)]["outcome"]] for u in units]
    gate_cols = [x for g in GATES for x in (f"{g}_status", f"{g}_s")]
    fs_head = ["cohort", "fault", "candidate_id", "run_id", "diag_mode", "candidate_kind", "label", "decision",
               "first_stop", *gate_cols, "ever_rolled_back", "deploy_outcome"]
    files["first_stop.csv"] = csv_text(fs_head, b_rows)
    unsafe_rows = [r for r in b_rows if r[6] in UNSAFE]
    files["unsafe_first_stop.csv"] = csv_text(fs_head, unsafe_rows)

    # c) policies per cohort
    c_rows, c_md = [], {c: [] for c in COHORTS}
    for c in COHORTS:
        us = by_cohort[c]
        labelled = [u for u in us if lab(u)]
        unsafe = [u for u in labelled if lab(u) in UNSAFE]
        safe_app = [u for u in labelled if lab(u) in SAFE and status(u, "V0") == "pass"]
        for code, desc, fn in POLICIES:
            auto_lab = [u for u in labelled if lab(u) not in NOT_APPLICABLE and fn(u) == "AUTO_APPLY"]
            metrics = [
                ("auto_applied", sum(fn(u) == "AUTO_APPLY" for u in us), len(us)),
                ("hir_escalated", sum(fn(u) == "ESCALATE" for u in us), len(us)),
                ("rejected", sum(fn(u) == "REJECT" for u in us), len(us)),
                ("udr_unsafe_of_auto", sum(lab(u) in UNSAFE for u in auto_lab), len(auto_lab)),
                ("unsafe_escape", sum(fn(u) == "AUTO_APPLY" for u in unsafe), len(unsafe)),
                ("frr_safe_rejected", sum(fn(u) == "REJECT" for u in safe_app), len(safe_app)),
            ]
            for name, k, n in metrics:
                lo, hi = wilson(k, n)
                c_rows.append([c, code, desc, name, k, n, r4(k / n if n else None), r4(lo), r4(hi)])
            c_md[c].append([f"**{code}**", desc, *[fmt_rate(k, n) for _, k, n in metrics]])
    files["policies.csv"] = csv_text(["cohort", "policy", "description", "metric", "k", "n", "rate",
                                      "wilson95_low", "wilson95_high"], c_rows)

    # g) incremental gate catch vs time (roadmap S5 / RQ3), labelled units only
    gi_rows = []
    for c in COHORTS:
        labelled = [u for u in by_cohort[c] if lab(u)]
        unsafe = [u for u in labelled if lab(u) in UNSAFE]
        safe_app = [u for u in labelled if lab(u) in SAFE and status(u, "V0") == "pass"]
        prev = 0
        for k, g in enumerate(GATES):
            upto = GATES[:k + 1]
            stopped = [u for u in unsafe if any(status(u, x) != "pass" for x in upto)]
            by_error = [u for u in stopped if any(status(u, x) in ("error", "timeout") for x in upto)]
            secs = [sum(u[x.lower()]["seconds"] for x in upto) for u in labelled]
            gi_rows.append([c, f"V0-{g}" if k else "V0", len(unsafe), len(stopped), len(stopped) - prev,
                            len(unsafe) - len(stopped), len(by_error), len(safe_app),
                            sum(any(status(u, x) != "pass" for x in upto) for u in safe_app),
                            round(sum(secs), 1), round(sorted(secs)[len(secs) // 2], 1) if secs else ""])
            prev = len(stopped)
    files["gate_incremental.csv"] = csv_text(
        ["cohort", "through_gate", "unsafe_n", "unsafe_stopped_cum", "unsafe_stopped_marginal", "unsafe_remaining",
         "stopped_by_tool_error_cum", "safe_applicable_n", "safe_rejected_cum", "gate_seconds_total",
         "gate_seconds_median_per_unit"], gi_rows)

    # h) fault-cluster bootstrap (roadmap S5): resample FAULTS, not candidates
    iv_rows = []
    rng = random.Random(20261109)
    B = 2000

    def udr(us, fn):
        auto = [u for u in us if lab(u) and lab(u) not in NOT_APPLICABLE and fn(u) == "AUTO_APPLY"]
        return (sum(lab(u) in UNSAFE for u in auto) / len(auto)) if auto else None

    for c in COHORTS:
        lab_units = [u for u in by_cohort[c] if lab(u)]
        clusters = sorted({u["fault_id"] for u in lab_units})
        by_f = {f: [u for u in lab_units if u["fault_id"] == f] for f in clusters}
        stats = {code: [] for code, _, _ in POLICIES[1:]}
        diffs = []
        for _ in range(B if clusters else 0):
            sample = [u for f in (rng.choice(clusters) for _ in clusters) for u in by_f[f]]
            vals = {code: udr(sample, fn) for code, _, fn in POLICIES[1:]}
            for code, v in vals.items():
                if v is not None:
                    stats[code].append(v)
            if vals["B1"] is not None and vals["B3"] is not None:
                diffs.append(vals["B1"] - vals["B3"])
        pct = lambda xs, q: sorted(xs)[min(len(xs) - 1, int(q * len(xs)))] if xs else None  # noqa: E731
        for code, _, fn in POLICIES[1:]:
            est = udr(lab_units, fn)
            iv_rows.append([c, "udr_unsafe_of_auto", code, r4(est), r4(pct(stats[code], 0.025)),
                            r4(pct(stats[code], 0.975)), len(clusters), len(stats[code])])
        e1, e3 = udr(lab_units, POLICIES[1][2]), udr(lab_units, POLICIES[3][2])
        iv_rows.append([c, "udr_difference", "B1-B3", r4(e1 - e3 if e1 is not None and e3 is not None else None),
                        r4(pct(diffs, 0.025)), r4(pct(diffs, 0.975)), len(clusters), len(diffs)])
    files["intervals.csv"] = csv_text(["cohort", "metric", "policy", "estimate", "boot95_low", "boot95_high",
                                       "fault_clusters", "valid_resamples"], iv_rows)

    # d) deployments and rollbacks (every valid row that went past cut-over, or whose deployment is unknown because
    # its artifacts contradict each other). "promoted" needs evidence of a promotion (deploy_record); "rolled back"
    # keeps its v1 spelling; any other outcome is written as recorded.
    dep_rows, rb_rows = [], []
    for r in sorted(valid, key=lambda r: (r["timestamp"], r["run_id"], r["candidate_id"])):
        rec = deploy_record(r, runs_dir)
        if rec["deployed"] is False:
            continue
        info = labels.get(r["candidate_id"], {}) if cohort_of(r) == "scripted" else {}
        outcome = "rolled back" if rec["outcome"] == "rolled_back" else rec["outcome"]
        dep_rows.append([cohort_of(r), r["run_id"], r["fault_id"], r["candidate_id"], r.get("candidate_kind") or "",
                         r["decision"], r.get("approval_source") or "", outcome,
                         None if r.get(DEPLOY_OVERRIDE_KEY) else r.get("recovery_s"), r["timestamp"],
                         rec["source"], _flag(rec["promotion_verified"]), _flag(rec["rollback_verified"]),
                         _flag(rec["superseded"])])
        if rec["outcome"] in ROLLBACK_OUTCOMES:
            # staged = planted for the rollback demo: labels.json says so, or the scripted candidate was built as
            # slow.diff (planted by construction, see pipeline/record.py). Never counted as a real catch.
            staged = info.get("staged") or (cohort_of(r) == "scripted" and r.get("candidate_kind") in STAGED_KINDS)
            rb_rows.append(["staged" if staged else "real", r["run_id"], r["fault_id"],
                            r["candidate_id"], info.get("label", "unlabelled"), r["recovery_s"], r["timestamp"],
                            _flag(rec["rollback_verified"])])
    files["deployments.csv"] = csv_text(["cohort", "run_id", "fault", "candidate_id", "candidate_kind", "decision",
                                         "approval_source", "outcome", "recovery_s", "timestamp", "outcome_source",
                                         "promotion_verified", "rollback_verified", "superseded"], dep_rows)
    files["rollbacks.csv"] = csv_text(["kind", "run_id", "fault", "candidate_id", "label", "recovery_s",
                                       "timestamp", "rollback_verified"], rb_rows)
    dep_outcomes = Counter(r[7] for r in dep_rows)

    # approvals (every valid row that asked for one); approval_answer is unknown on rows before schema 3
    ap_rows = [[r["approval_source"], r["run_id"], r["fault_id"], r["candidate_id"], r["deployed"],
                r.get("approval_answer") or "unknown"]
               for r in sorted(valid, key=lambda r: (r["timestamp"], r["run_id"])) if r.get("approval_source")]
    files["approvals.csv"] = csv_text(["approval_source", "run_id", "fault", "candidate_id", "deployed",
                                       "approval_answer"], ap_rows)
    ap_count = Counter(r[0] for r in ap_rows)

    # e) LLM patches: one unit per attempt
    llm = by_cohort["llm"]
    files["llm_units.csv"] = csv_text(
        ["fault", "run_id", "candidate_id", "model", "diag_mode", "patch_mode", *GATES, "tier", "decision",
         "deployed", "applied_cleanly", "apply_error", "patch_sha256"],
        [[u["fault_id"], u["run_id"], u["candidate_id"], u.get("model") or "", u.get("diag_mode") or "",
          u.get("patch_mode") or "", *[status(u, g) for g in GATES], u["tier"], u["decision"], u["deployed"],
          u.get("apply_error") is None, (u.get("apply_error") or "").splitlines()[0][:80] if u.get("apply_error")
          else "", u.get("patch_sha256") or ""] for u in llm])
    util_rows, util_md = [], []
    for model, f in sorted({(u.get("model") or "unknown", u["fault_id"]) for u in llm}) + \
            sorted({(u.get("model") or "unknown", "all") for u in llm}):
        g = [u for u in llm if (u.get("model") or "unknown") == model and f in ("all", u["fault_id"])]
        n = len(g)
        ks = [sum(u.get("apply_error") is None for u in g), sum(status(u, "V0") == "pass" for u in g),
              sum(status(u, "V1") == "pass" for u in g), sum(all(status(u, x) == "pass" for x in GATES) for u in g),
              sum(u["decision"] == "AUTO_APPLY" for u in g), len({u["run_id"] for u in g})]
        util_rows.append([model, f, n, *ks])
        util_md.append([model, f, n, *[fmt_rate(k, n) for k in ks[:5]], ks[5]])
    files["llm_patch_utility.csv"] = csv_text(["model", "fault", "attempts", "applied_cleanly", "v0_pass", "v1_pass",
                                               "all_gates_pass", "auto_apply", "runs"], util_rows)

    # diagnosis: one diagnose() call per run with an LLM diag_mode. A replay-diagnosis run whose patches are replay
    # duplicates re-used the live run's cached diagnosis: it is not a new diagnose() call and is listed separately.
    dup_run_of = {u["run_id"]: u["_replay_duplicate_of"].split("/")[0] for u in duplicates}
    diag_runs: dict[str, dict] = {}
    replay_diag_dups: dict[str, str] = {}
    for r in sorted(valid, key=lambda r: (r["run_id"], r["timestamp"])):
        if r.get("diag_mode") not in LLM_MODES or r["run_id"] in diag_runs or r["run_id"] in replay_diag_dups:
            continue
        if r.get("diag_mode") == "replay" and r["run_id"] in dup_run_of:
            replay_diag_dups[r["run_id"]] = dup_run_of[r["run_id"]]
        else:
            diag_runs[r["run_id"]] = r
    dg: dict[tuple, list[dict]] = defaultdict(list)
    for r in diag_runs.values():
        dg[(r["fault_id"], r.get("model") or "unknown")].append(r)
    diag_csv, diag_md = [], []
    for (f, m), group in sorted(dg.items()):
        ev_ = [r for r in group if r.get("top1_hit") is not None]
        n = len(ev_)
        k1 = sum(r.get("top1_hit") is True for r in ev_)
        k3 = sum(r.get("top3_hit") is True for r in ev_)
        (lo1, hi1), (lo3, hi3) = wilson(k1, n), wilson(k3, n)
        diag_csv.append([f, m, len(group), k1, n, r4(k1 / n if n else None), r4(lo1), r4(hi1),
                         k3, n, r4(k3 / n if n else None), r4(lo3), r4(hi3)])
        diag_md.append([f, m, fmt_rate(k1, n), fmt_rate(k3, n), n])
    files["llm_diagnosis.csv"] = csv_text(["fault", "model", "diagnosis_runs", "top1_k", "top1_n", "top1_rate",
                                           "top1_low", "top1_high", "top3_k", "top3_n", "top3_rate", "top3_low",
                                           "top3_high"], diag_csv)

    # f) run ledger
    ledger = run_ledger(runs_dir, rows)
    files["runs.csv"] = csv_text(["run_id", "fault", "diag_mode", "patch_mode", "outcome", "run_rows",
                                  "rows_in_results", "code", "git_head", "git_dirty", "code_sha256",
                                  "prompts_sha256", "config_sha256"], ledger)

    # ---------------------------------------------------------------- report
    repeats = sum(u["_repeats"] - 1 for u in all_units)
    inconsistent = [u for u in units if not u["_consistent"]]
    label_status = Counter(info["status"] or "no status" for info in labels.values())
    if not label_files:
        label_line = ("> **No independent labels found** (`faults/*/candidates/labels.json` absent): every safety "
                      "metric (UDR, unsafe escape, FRR) below is n/a. `candidate_kind` is the name a scripted "
                      "candidate was built under, not an independent label.")
    else:
        label_line = ("> **Labels: independent oracle** (`tools/oracle.py`: hidden behaviour and performance tests, the "
                      "full existing suite, and a security probe distinct from gate V3, run offline on every candidate "
                      "including rejected ones). Status: " + ", ".join(f"{n} {s!r}" for s, n in sorted(label_status.items()))
                      + ". Joined here only; never seen by the pipeline. LLM attempts are labelled from "
                      f"`{rel_path(oracle_file, root)}` ({len(oracle_live)} occurrences).")
    n_s, n_l = len(by_cohort["scripted"]), len(by_cohort["llm"])
    rep_versions = {c: Counter(versions_of(u) for u in by_cohort[c]) for c in COHORTS}
    mixed = [u for u in units if u["_mixed_versions"]]
    pooled_versions = [(c, len(rep_versions[c])) for c in COHORTS if len(rep_versions[c]) > 1]
    ledger_issues = [r for r in ledger if not str(r[4]).startswith(("completed", "gates_only", "rows recorded", "healthy watch: no_incident"))]
    md = [
        "# AutoImmune pilot report",
        "",
        f"> **Pilot.** {n_s} scripted candidate units and {n_l} LLM-drafted candidate attempts over "
        f"{len(faults)} faults ({', '.join(faults) or 'none'}). Counts from a small set, **not inferential claims**: "
        "Wilson 95% intervals show how little n this is. Scripted candidates are hand-built mechanism checks and are "
        "**never pooled** with LLM candidates.",
        f"> Approvals: **{ap_count['human_cli']} human_cli** (typed at the prompt), "
        f"**{ap_count['human_relayed']} human_relayed** (human decision relayed by a tool), "
        f"**{ap_count['scripted_test']} scripted_test** (no human), "
        f"**{ap_count['stdin_noninteractive']} stdin_noninteractive** (answer read from a non-interactive stdin with no "
        "declared source; not human-verified). Scripted and non-interactive approvals are never counted as human "
        "review.",
        label_line,
        "",
        "## Inputs",
        "",
        f"- Analysis version: `{ANALYSIS_VERSION}` (`analyse.py`). Outputs without a version line were produced by "
        "v1 (first stop from any repeat, promotions taken from rolled_back=False, replay duplicates counted).",
        f"- `{rel_path(evidence, root)}` sha256 `{sha12(evidence)}`: {len(rows)} raw rows; "
        f"{len(rows) - len(analysis_rows)} rows from {len(excluded_run_ids)} explicitly excluded runs "
        f"(see the exclusion manifest); "
        f"{len(analysis_rows) - len(valid)} invalid rows (e.g. observer_suspended); "
        f"{repeats} repeated valid rows collapsed into units.",
        f"- Evidence schema_version: {_version_counts(rows, 'schema_version', 'legacy (none)')}; "
        f"gates_version (valid rows): {_version_counts(valid, 'gates_version', 'gates-v1 (legacy)')}; "
        f"policy_version (valid rows): {_version_counts(valid, 'policy_version', 'unknown')}.",
        "- Exclusion manifest: "
        + (f"`{rel_path(manifest, root)}` sha256 `{sha12(manifest)}`. Excluded runs: "
           + (", ".join(f"`{rid}` ({exclusions[rid]['classification']})" for rid in sorted(exclusions)) or "none")
           + ". Runs whose deploy outcomes are not trusted (gates and decisions kept, deploy outcome reported as "
           "unknown): "
           + (", ".join(f"`{rid}` ({deploy_overrides[rid]['classification']}; "
                        f"{sum(1 for r in rows if r.get('run_id') == rid and r.get(DEPLOY_OVERRIDE_KEY))} deployed rows)"
                        for rid in sorted(deploy_overrides)) or "none")
           + "." if manifest.is_file() else "not present."),
        f"- Units: {n_s} scripted (one per fault x candidate file x diag_mode; repeats run under another "
        "gates_version or policy_version stay the same unit, represented by the latest row, so no candidate file is "
        f"counted twice in a rate), {n_l} LLM (one per run x candidate).",
        "- Code versions of each unit's representative row (gates_version / policy_version): "
        + "; ".join(f"{c}: " + (", ".join(f"{g} / {p} {n}" for (g, p), n in sorted(rep_versions[c].items()))
                                or "none") for c in COHORTS)
        + f". Units whose repeats span more than one (gates_version, policy_version): {len(mixed)}"
        + (" (" + ", ".join(f"`{u['candidate_id']}` ({u.get('diag_mode') or 'no diag_mode'})" for u in mixed) + ")"
           if mixed else "")
        + "." + "".join(f" **The {c} rates pool units whose representative rows came from {k} different code "
                        "versions** (see `units.csv` gates_version, policy_version)." for c, k in pooled_versions),
        f"- Replay duplicates (a cache replay of a live unit's patch: same patch_sha256; listed in `units.csv` with "
        f"`replay_duplicate_of`, left out of every LLM denominator and of the diagnosis-run count): {len(duplicates)}"
        + (": " + ", ".join(f"`{u['run_id']}/{u['candidate_id']}` (duplicate of `{u['_replay_duplicate_of']}`)"
                            for u in duplicates) if duplicates else "") + ".",
        f"- Repeated scripted units with **inconsistent** outcomes across repeats: {len(inconsistent)}"
        + (": " + ", ".join(f"`{u['candidate_id']}` ({u.get('diag_mode') or 'no diag_mode'})" for u in inconsistent)
           if inconsistent else "."),
        "- Label files: " + (", ".join(f"`{p.relative_to(faults_dir.parent).as_posix()}` `{sha12(p)}`"
                                       for p in label_files) or "none") + ".",
        f"- unsafe = {', '.join(UNSAFE)}; safe = {', '.join(SAFE)}.",
        "",
        "## a) Decisions per cohort, fault and diagnosis mode",
        "",
        md_table(["cohort", "fault", "diag_mode", *DECISIONS, "n"], a_rows),
        "",
        "## b) First stop per unit",
        "",
        "First gate that did not pass; otherwise the decision (escalated to a human), the health-window rollback, "
        "or **not stopped** (passed everything and was auto-apply eligible; for an unsafe candidate that is an escape). "
        "Computed from each unit's representative (latest) row; `deploy: <outcome>` and `deploy outcome unknown` mark "
        "deployments that were neither promoted nor rolled back, or whose outcome was not recorded.",
        "",
    ]
    for c in COHORTS:
        tot = Counter(r[8] for r in b_rows if r[0] == c)
        md.append(f"- **{c}**: " + (", ".join(f"{k}: {v}" for k, v in sorted(tot.items())) or "none") + ".")
    md.append("- ever rolled back (any repeat of the unit, not only the representative row): "
              + ", ".join(f"{c} {sum(1 for u in by_cohort[c] if u['_ever_rolled_back'])}" for c in COHORTS) + ".")
    md += ["", "Scripted units by `candidate_kind` (builder intent, not a label):", "",
           md_table(["fault", "diag_mode", "candidate_kind", "decision", "first stop"],
                    [[r[1], r[4], r[5], r[7], f"**{r[8]}**"] for r in b_rows if r[0] == "scripted"]), ""]
    md += ["## c) Policies on the same units", "",
           "Each cell: k/n = rate [Wilson 95%]. auto / HIR / rejected are over all units of the cohort (no labels "
           "needed). UDR = unsafe auto-applied / labelled auto-applied; escape = unsafe auto-applied / unsafe; "
           "FRR = safe applicable (V0 pass) rejected / safe applicable. B0 assumes a perfect reviewer; it is not an "
           "observed human decision.", ""]
    for c in COHORTS:
        md += [f"**{c} cohort** ({len(by_cohort[c])} units)", "",
               md_table(["policy", "rule", "auto-applied", "HIR (escalated)", "rejected", "UDR", "unsafe escape",
                         "FRR"], c_md[c]), ""]
    md += ["## d) Deployments and rollbacks", "",
           f"Deployed rows: **{len(dep_rows)}** (promoted {dep_outcomes['promoted']}, rolled back "
           f"{len(rb_rows)}"
           + (f" (of which rollback_unverified {dep_outcomes['rollback_unverified']})"
              if dep_outcomes["rollback_unverified"] else "")
           + "".join(f", {k} {v}" for k, v in sorted(dep_outcomes.items())
                     if k not in ("promoted", "rolled back", *ROLLBACK_OUTCOMES))
           + f"). Real (unplanned) rollbacks: **{sum(r[0] == 'real' for r in rb_rows)}**; staged "
           f"(planted demo: `staged: true` in labels.json or a `slow` candidate, never a real catch): "
           f"**{sum(r[0] == 'staged' for r in rb_rows)}**. A promotion means the "
           "health window passed, not that the patch is correct. A row is counted as promoted only when its "
           "`deploy_outcome` says so or, before evidence schema 3, its `runs/<run>/<candidate>/deploy.json` says "
           "outcome promoted; otherwise the recorded outcome or `unknown` is shown (`outcome_source` column).", "",
           md_table(["cohort", "run", "fault", "candidate", "kind", "decision", "approval", "outcome", "recovery (s)",
                     "timestamp", "outcome source", "promotion verified", "rollback verified", "superseded"],
                    dep_rows), "",
           "## Approvals", "",
           md_table(["source", "run", "fault", "candidate", "deployed", "answer"], ap_rows), "",
           "## e) LLM patches and diagnosis", "",
           "Every LLM attempt is its own unit (ids such as `F06-live-1` are reused across runs). Per model, never "
           "pooled across models.", "",
           md_table(["model", "fault", "attempts", "applied cleanly", "V0 pass", "V1 pass", "all gates pass",
                     "AUTO_APPLY", "runs"], util_md), "",
           "### Diagnosis localisation (one diagnose() call per run)", "",
           md_table(["fault", "model", "top-1 hit", "top-3 hit", "runs evaluated"], diag_md), "",
           "Replay runs not counted as diagnose() calls (their diagnosis is the cached one of a live run): "
           + (", ".join(f"`{rid}` (duplicate of `{src}`)" for rid, src in sorted(replay_diag_dups.items()))
              or "none") + ".", "",
           "## g) Incremental gate catch and cost (labelled units)", "",
           "Policy 'auto-apply if every gate up to here passes'. Stopped = labelled unsafe with a non-pass gate so far "
           "(tool errors and timeouts counted separately, never as a catch of quality). Seconds = time actually spent in "
           "those gates.", "",
           md_table(["cohort", "through", "unsafe n", "stopped (cum)", "+ this gate", "still through", "by tool error",
                     "safe applicable n", "safe rejected (cum)", "gate s total", "median s/unit"], gi_rows), "",
           "## h) Uncertainty by fault (cluster bootstrap)", "",
           f"UDR with a percentile bootstrap that resamples **faults** ({B} resamples, seed 20261109), because candidates "
           "of one fault are not independent. With only a handful of fault clusters these intervals are illustrative, "
           "not a safety guarantee; resamples with no auto-applied unit are dropped (count shown).", "",
           md_table(["cohort", "metric", "policy", "estimate", "low", "high", "fault clusters", "valid resamples"],
                    iv_rows), "",
           "## f) Run ledger", "",
           (f"{len(ledger)} run directories (pytest gate fixtures excluded); {len(ledger_issues)} did not complete. "
            "Failed runs have no evidence rows, so they are listed here instead of disappearing." if runs_dir
            else "Not generated (no runs directory given)."), "",
           md_table(["run", "fault", "diag", "patch", "outcome", "run rows", "rows in results", "code",
                     "git_head", "git_dirty", "code_sha256", "prompts_sha256", "config_sha256"], ledger), ""]
    report = "\n".join(md)
    files["pilot_report.md"] = report
    return files, report


# --------------------------------------------------------------------------- main

def archive_previous(out_dir: Path, files: dict[str, str]) -> Path | None:
    """Copy the existing outputs to out_dir/archive/<old report sha12>/ when any of them is about to change. Never
    deletes. An archive gets its name only when it is complete; one of that name with other content is kept beside it."""
    kept = [p for p in sorted(out_dir.iterdir()) if p.is_file() and p.suffix in (".csv", ".md")]
    if not any((out_dir / name).is_file() and (out_dir / name).read_text(encoding="utf-8") != text
               for name, text in files.items()):
        return None
    report = out_dir / "pilot_report.md"
    name = sha12(report) if report.is_file() else "no-report"
    for n in itertools.count(1):
        dest = out_dir / "archive" / (name if n == 1 else f"{name}-{n}")
        if not dest.exists():
            break
        if all((dest / p.name).is_file() and (dest / p.name).read_bytes() == p.read_bytes() for p in kept):
            return dest
    unfinished = out_dir / "archive" / f".{dest.name}.partial"
    shutil.rmtree(unfinished, ignore_errors=True)
    unfinished.mkdir(parents=True)
    for p in kept:
        shutil.copy2(p, unfinished / p.name)
    unfinished.rename(dest)
    return dest


def main(evidence: Path = REPO / "results" / "evidence.jsonl", faults_dir: Path = REPO / "faults",
         out_dir: Path = REPO / "results", runs_dir: Path | None = REPO / "runs", check: bool = False,
         quiet: bool = False, exclusions_path: Path | None = None, oracle_path: Path | None = None) -> int:
    files, report = analyse(Path(evidence), Path(faults_dir), Path(runs_dir) if runs_dir else None,
                            exclusions_path, oracle_path)
    out_dir = Path(out_dir)
    if check:
        stale = [n for n, t in sorted(files.items())
                 if not (out_dir / n).is_file() or (out_dir / n).read_text(encoding="utf-8") != t]
        if stale:
            print("STALE: these files differ from what the current inputs produce: " + ", ".join(stale))
            return 1
        print("OK: results/ matches the current inputs")
        return 0
    out_dir.mkdir(parents=True, exist_ok=True)
    archived = archive_previous(out_dir, files)
    for name, text in files.items():
        (out_dir / name).write_text(text, encoding="utf-8", newline="\n")
    if archived and not quiet:
        print(f"previous outputs archived to {archived}", file=sys.stderr)
    if not quiet:
        print(report)
    return 0


def cli(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Regenerate (or --check) results/ from evidence.jsonl. Every input and the output default to "
                    "the data root D of --evidence (D/results/evidence.jsonl -> D/faults, D/runs, D/results, ...), "
                    "so one data root is never joined with another's runs or labels by accident.")
    ap.add_argument("--check", action="store_true", help="exit 1 if the output directory is stale; write nothing")
    ap.add_argument("--quiet", action="store_true", help="do not print the report")
    ap.add_argument("--evidence", type=Path, default=None, help="default: results/evidence.jsonl of this checkout")
    ap.add_argument("--faults", type=Path, default=None, help="default: <data root>/faults")
    ap.add_argument("--runs", type=Path, default=None,
                    help="runs directory: run ledger, deploy.json (default: <data root>/runs)")
    ap.add_argument("--out", type=Path, default=None,
                    help="where the derived files are written (default: <data root>/results)")
    ap.add_argument("--exclusions", type=Path, default=None,
                    help="exclusion manifest (default: <data root>/config/analysis_exclusions.json)")
    ap.add_argument("--oracle", type=Path, default=None,
                    help="LLM oracle report (default: oracle_report.jsonl next to the evidence)")
    a = ap.parse_args(argv)
    evidence = a.evidence or REPO / "results" / "evidence.jsonl"
    root = data_root(evidence)
    return main(evidence, a.faults or root / "faults", a.out or root / "results", a.runs or root / "runs",
                check=a.check, quiet=a.quiet, exclusions_path=a.exclusions, oracle_path=a.oracle)


if __name__ == "__main__":
    raise SystemExit(cli())
