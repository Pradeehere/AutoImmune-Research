"""Evidence: one JSON row per candidate, appended to results/evidence.jsonl.

    rows = [build_row(...), ...]; append_rows(rows, path)     # all rows of a run in one locked write

Rows are validated against EVIDENCE_SCHEMA before writing; an invalid row raises and nothing is written
(append_rows validates every row before it writes any). additionalProperties is false, so no label or other
unexpected field can enter the file.
candidate_kind is what a scripted candidate was built as (its file name); it is null for live/replay patches.
Ground-truth labels (labels.json) and hidden-test results are never part of a row.

Deployment fields
  deployed            True when the candidate was cut over to; False when it never was (not chosen, refused,
                      smoke test failed, gates-only run).
  rolled_back / awaiting_review / recovery_s
                      null when deploy.py did not act on the candidate (gates-only rows, rows not chosen keep
                      their legacy awaiting_review meaning: an ESCALATE decision). awaiting_review means the patch
                      was set aside for human review (ESCALATE) instead of being deployed.
  deploy_outcome      (schema 3) what deploy.release() ended with, one of DEPLOY_OUTCOMES; null = unknown/legacy
                      or a gates-only row. promotion_unverified / rollback_unverified / error_* are FAILURES:
                      the pipeline could not verify by image ID what is running.
  promotion_verified / rollback_verified
                      (schema 3) True only when the expected image ID was verified running afterwards (for a
                      rollback, also the pre-cutover health level); False = checked and wrong; null = not checked.
                      For invalid_window rows rollback_verified is the check of the precautionary restore.
  superseded          (schema 3) True when --deploy-each replaced this deployed candidate with the faulty build
                      before the next candidate; False when deployed and not replaced; null when not deployed.
("staged" exists only in labels.json: a candidate planted for a demo, e.g. slow.diff.)

Approvals
  approval_source says who answered approve_cli: "human_cli" (a person typed it at an interactive terminal: stdin
  was a TTY), "stdin_noninteractive" (the answer was read from a non-TTY stdin and the caller did not state where
  it came from; release() refuses such approvals), "human_relayed" (a person decided elsewhere, e.g. in an
  assistant's question box, and a tool relayed the answer) or "scripted_test" (a script supplied the answer);
  null when no approval was asked. approval_answer (schema 3) is the answer itself: approve / reject / no_answer.
  Reports keep the sources apart and must never count scripted_test or stdin_noninteractive approvals as human ones.
invalid is "observer_suspended" when the health window could not be trusted (host was frozen); analysis
excludes such rows.

Provenance of the row
  patch_sha256        SHA-256 of the diff text that was GATED (Patch.diff). For a live/replay patch whose
                      format_status is "normalized" this is the normalizer output, not the drafted text (that one
                      is raw_diff_sha256 in patches.json).
  gates_version       gates.json "gates_version" (e.g. "gates-v2"); null = legacy gates-v1 behaviour.
  policy_version      Decision.policy_version, e.g. "decide-v1+<hash>".
  gates_only          True for rows of a --gates-only run (nothing was deployed or reviewed); null = unknown.
  llm_attempts        LEGACY, kept for comparability: floored per-sample diagnosis attempts
                      (len(diagnosis.attempts) // diag_samples); it is NOT the number of HTTP attempts.
  diag_attempts / patch_attempts
                      (schema 3) total LLM attempts (HTTP requests, or cache reads in replay) of diagnose() /
                      draft_patches(), retries included; null for rule/scripted.
  patch_model         (schema 3) the model draft_patches used; null for scripted patches.

Schema versions: writers produce schema_version 3. Readers (normalise_row / read_rows) also accept legacy rows
without schema_version (pre-S0) or with 2: every field those rows lack is UNKNOWN (null), never False or 0.

Writing: append_rows validates all rows, then takes an exclusive OS lock on a sidecar file (<path>.lock) and
appends them with ONE write + flush + fsync, so concurrent writers never interleave and a run's rows land together.
The default destination is evidence_path(), resolved at CALL time: AUTOIMMUNE_DATA_DIR/results/evidence.jsonl when
that variable is set, else EVIDENCE_PATH (so reassigning record.EVIDENCE_PATH redirects it too).
Known limitation (P01 W2): only the orchestrator, tools/deploy_demo.py and tools/healthy_watch.py redirect BOTH
runs/ and results/evidence.jsonl. tools/gate_candidates.py (another package) still writes gates.json and
decision.json under REPO/runs, while its append_row() default follows AUTOIMMUNE_DATA_DIR; with the variable set,
its artifacts and its rows land in different trees. Do not set AUTOIMMUNE_DATA_DIR for gate_candidates runs
until that tool resolves its runs/ with data_paths().
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import jsonschema

REPO = Path(__file__).resolve().parents[1]
EVIDENCE_PATH = REPO / "results" / "evidence.jsonl"
DATA_DIR_ENV = "AUTOIMMUNE_DATA_DIR"
LAB = "lab"
SEVERITY_ORDER = ["INFO", "LOW", "WARNING", "MEDIUM", "ERROR", "HIGH", "CRITICAL"]
SCHEMA_VERSION = 3
LEGACY_SCHEMA_VERSIONS = (None, 2)        # rows without schema_version (pre-S0) and S0 rows
DEPLOY_OUTCOMES = ("not_deployed", "awaiting_review", "human_rejected", "smoke_failed", "promoted",
                   "promotion_unverified", "rolled_back", "rollback_unverified", "invalid_window",
                   "error_rolled_back", "error_rollback_failed")
APPROVAL_SOURCES = ("human_cli", "stdin_noninteractive", "human_relayed", "scripted_test")
APPROVAL_ANSWERS = ("approve", "reject", "no_answer")
LLM_MODES = ("live", "replay")
LOCK_TIMEOUT_S = 60.0

_GATE = {
    "type": "object",
    "additionalProperties": False,
    "required": ["status", "seconds"],
    "properties": {
        "status": {"enum": ["pass", "fail", "error", "timeout", "not_run"]},
        "seconds": {"type": "number", "minimum": 0},
    },
}
_MODES = {"enum": ["rule", "scripted", "replay", "live"]}
_OPT_BOOL = {"type": ["boolean", "null"]}

# Fields added by schema_version 3 (all nullable). Legacy rows lack them; readers treat them as unknown.
V3_FIELDS = ("gates_version", "policy_version", "deploy_outcome", "promotion_verified", "rollback_verified",
             "superseded", "approval_answer", "gates_only", "diag_attempts", "patch_attempts", "patch_model")

EVIDENCE_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "AutoImmune evidence row (one per candidate)",
    "type": "object",
    "additionalProperties": False,
    "required": ["run_id", "fault_id", "candidate_id", "candidate_kind", "diag_mode", "patch_mode",
                 "oracle_localisation", "v0", "v1", "v2", "v3", "new_findings", "diff_lines", "files_touched",
                 "tier", "decision", "reasons", "deployed", "rolled_back", "awaiting_review", "recovery_s",
                 "approval_source", "invalid", "timestamp",
                 # Phase 3 additions (nullable for backward compatibility with scripted rows)
                 "diag_samples", "samples_disagree", "top1_hit", "top3_hit", "model", "llm_attempts", "apply_error",
                 "schema_version", "patch_sha256", *V3_FIELDS],
    "properties": {
        "run_id": {"type": "string", "minLength": 1},
        "fault_id": {"type": "string", "pattern": "^F[0-9]{2}$"},
        "candidate_id": {"type": "string", "minLength": 1},
        "candidate_kind": {"type": ["string", "null"]},
        "diag_mode": _MODES,
        "patch_mode": _MODES,
        "oracle_localisation": {"type": "boolean"},
        "v0": _GATE, "v1": _GATE, "v2": _GATE, "v3": _GATE,
        "new_findings": {
            "type": "object",
            "additionalProperties": False,
            "required": ["count", "max_severity"],
            "properties": {
                "count": {"type": ["integer", "null"], "minimum": 0},     # null: V3 did not produce findings
                "max_severity": {"type": ["string", "null"]},
            },
        },
        # null: the changed-line count is unknown (binary patch; decide.patch_meta, gates-v2). Never written as 0.
        "diff_lines": {"type": ["integer", "null"], "minimum": 0},
        "files_touched": {"type": "array", "items": {"type": "string"}},
        "tier": {"enum": ["low", "medium", "high"]},
        "decision": {"enum": ["AUTO_APPLY", "ESCALATE", "REJECT"]},
        "reasons": {"type": "array", "minItems": 1, "items": {"type": "string", "minLength": 1}},
        "deployed": _OPT_BOOL,
        "rolled_back": _OPT_BOOL,
        "awaiting_review": _OPT_BOOL,
        "recovery_s": {"type": ["number", "null"], "minimum": 0},
        "approval_source": {"enum": [*APPROVAL_SOURCES, None]},
        "invalid": {"enum": ["observer_suspended", None]},
        "timestamp": {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$"},
        # Phase 3 additions
        # diag_samples: number of diagnosis samples requested (null = rule/scripted/pre-Phase-3 rows)
        "diag_samples": {"type": ["integer", "null"], "minimum": 1},
        # samples_disagree: True if rank-1 files differed across samples; null if 1 sample or not LLM mode
        "samples_disagree": {"type": ["boolean", "null"]},
        # top1_hit/top3_hit: evaluator-side comparison vs fault.json diagnosed_file
        # null when oracle_localisation=True (answer was copied from fault.json itself)
        "top1_hit": {"type": ["boolean", "null"]},
        "top3_hit": {"type": ["boolean", "null"]},
        # model: model string of the DIAGNOSIS (null for rule); see patch_model for draft_patches
        "model": {"type": ["string", "null"]},
        # llm_attempts: LEGACY floored per-sample diagnosis attempts (null for rule/scripted); see diag_attempts
        "llm_attempts": {"type": ["integer", "null"], "minimum": 1},
        # apply_error: first non-null patch apply_error (null if patch applied cleanly or not checked)
        "apply_error": {"type": ["string", "null"]},
        # S0 additions (audit F-05/F-06). Rows written before schema_version 2 lack both fields.
        # patch_sha256: SHA-256 of the GATED diff text (UTF-8; the normalised diff when the normalizer rewrote it),
        # so the same id with different content, or the same content under different ids, is detectable.
        "schema_version": {"const": SCHEMA_VERSION},
        "patch_sha256": {"type": ["string", "null"], "pattern": "^[0-9a-f]{64}$"},
        # schema_version 3 additions (P01)
        "gates_version": {"type": ["string", "null"], "minLength": 1},
        "policy_version": {"type": ["string", "null"], "minLength": 1},
        "deploy_outcome": {"enum": [*DEPLOY_OUTCOMES, None]},
        "promotion_verified": _OPT_BOOL,
        "rollback_verified": _OPT_BOOL,
        "superseded": _OPT_BOOL,
        "approval_answer": {"enum": [*APPROVAL_ANSWERS, None]},
        "gates_only": _OPT_BOOL,
        "diag_attempts": {"type": ["integer", "null"], "minimum": 0},
        "patch_attempts": {"type": ["integer", "null"], "minimum": 0},
        "patch_model": {"type": ["string", "null"]},
    },
}


class InvalidEvidenceRow(ValueError):
    pass


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def max_severity(findings: list[dict]) -> str | None:
    sev = [str(f.get("severity", "")).upper() for f in findings]
    ranked = [s for s in SEVERITY_ORDER if s in sev]
    return ranked[-1] if ranked else (sev[0] if sev else None)


def _attempts(obj, mode: str | None) -> int | None:
    """Total LLM attempts recorded on a Diagnosis/Patch; None outside live/replay (no model was asked)."""
    if mode not in LLM_MODES:
        return None
    attempts = _get(obj, "attempts")
    return None if attempts is None else len(attempts)


def build_row(*, run_id: str, fault_id: str, gates: dict, diagnosis, patch, patch_meta: dict, decision,
              deployed: bool | None = None, rolled_back: bool | None = None, awaiting_review: bool | None = None,
              recovery_s: float | None = None, approval: dict | None = None, invalid: str | None = None,
              timestamp: str | None = None,
              # Phase 3 additions (all nullable; None is the correct default for pre-Phase-3 rows)
              diag_samples: int | None = None, samples_disagree: bool | None = None,
              top1_hit: bool | None = None, top3_hit: bool | None = None,
              model: str | None = None, llm_attempts: int | None = None,
              apply_error: str | None = None,
              # schema_version 3 additions. None = derive from the inputs where they say it (gates_version,
              # policy_version, approval_answer, diag_attempts, patch_attempts, patch_model), else unknown.
              deploy_outcome: str | None = None, promotion_verified: bool | None = None,
              rollback_verified: bool | None = None, superseded: bool | None = None,
              gates_only: bool | None = None, gates_version: str | None = None,
              policy_version: str | None = None, approval_answer: str | None = None,
              diag_attempts: int | None = None, patch_attempts: int | None = None,
              patch_model: str | None = None) -> dict:
    g = gates.get("gates", gates)
    findings = (g.get("V3") or {}).get("new_findings")
    d = decision.to_dict() if hasattr(decision, "to_dict") else dict(decision)
    diag_mode, patch_mode = _get(diagnosis, "provider_mode"), _get(patch, "provider_mode")
    return {
        "run_id": run_id,
        "fault_id": fault_id,
        "candidate_id": _get(patch, "candidate_id"),
        "candidate_kind": _get(patch, "candidate_kind"),
        "diag_mode": diag_mode,
        "patch_mode": patch_mode,
        "oracle_localisation": bool(_get(diagnosis, "oracle_localisation", False)),
        **{k.lower(): {"status": g[k]["status"], "seconds": g[k]["seconds"]} for k in ("V0", "V1", "V2", "V3")},
        "new_findings": {"count": None if findings is None else len(findings),
                         "max_severity": max_severity(findings or [])},
        "diff_lines": patch_meta["diff_lines"],
        "files_touched": list(patch_meta["files_touched"]),
        "tier": d["tier"],
        "decision": d["decision"],
        "reasons": list(d["reasons"]),
        "deployed": deployed,
        "rolled_back": rolled_back,
        "awaiting_review": awaiting_review,
        "recovery_s": recovery_s,
        "approval_source": approval.get("approval_source") if approval else None,
        "invalid": invalid,
        "timestamp": timestamp or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        # Phase 3 additions
        "diag_samples": diag_samples,
        "samples_disagree": samples_disagree,
        "top1_hit": top1_hit,
        "top3_hit": top3_hit,
        "model": model,
        "llm_attempts": llm_attempts,
        "apply_error": apply_error,
        "schema_version": SCHEMA_VERSION,
        "patch_sha256": patch_sha256(_get(patch, "diff")),
        # schema_version 3
        "gates_version": gates_version if gates_version is not None else gates.get("gates_version"),
        "policy_version": policy_version if policy_version is not None else d.get("policy_version"),
        "deploy_outcome": deploy_outcome,
        "promotion_verified": promotion_verified,
        "rollback_verified": rollback_verified,
        "superseded": superseded,
        "approval_answer": approval_answer if approval_answer is not None else (
            approval.get("answer") if approval else None),
        "gates_only": gates_only,
        "diag_attempts": diag_attempts if diag_attempts is not None else _attempts(diagnosis, diag_mode),
        "patch_attempts": patch_attempts if patch_attempts is not None else _attempts(patch, patch_mode),
        "patch_model": patch_model if patch_model is not None else (
            _get(patch, "model") if patch_mode in LLM_MODES else None),
    }


def patch_sha256(diff: str | None) -> str | None:
    """SHA-256 of the gated diff text (UTF-8). See the module docstring for normalised diffs."""
    return None if diff is None else hashlib.sha256(diff.encode("utf-8")).hexdigest()


def validate_row(row: dict) -> None:
    try:
        jsonschema.validate(row, EVIDENCE_SCHEMA)
    except jsonschema.ValidationError as e:
        where = "/".join(str(p) for p in e.absolute_path) or "(row)"
        raise InvalidEvidenceRow(f"evidence row refused at {where}: {e.message}") from None
    if row["deployed"] is False and row["rolled_back"] is True:
        raise InvalidEvidenceRow("evidence row refused at rolled_back: a candidate that was not deployed cannot have been "
                                 "rolled back (a REJECT happens before the deployment, a rollback after it)")


def validate_rows(rows: list[dict]) -> None:
    """Validate every row; the first invalid one raises (with its index) and nothing may be written."""
    for i, row in enumerate(rows):
        try:
            validate_row(row)
        except InvalidEvidenceRow as e:
            raise InvalidEvidenceRow(f"row {i} ({row.get('candidate_id')}): {e}") from None


def normalise_row(row: dict) -> dict:
    """A reader's view of any row, legacy or current: a copy in which every schema-3 field (and schema_version /
    patch_sha256 for pre-S0 rows) is present. A field the row did not record is None = UNKNOWN, never False or 0."""
    out = dict(row)
    out.setdefault("schema_version", None)
    out.setdefault("patch_sha256", None)
    for f in V3_FIELDS:
        out.setdefault(f, None)
    return out


def read_rows(path: Path | None = None) -> list[dict]:
    """Every row of an evidence file, normalised (see normalise_row). Blank lines are skipped."""
    p = Path(path) if path is not None else evidence_path()
    rows = []
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            if row.get("schema_version") not in (*LEGACY_SCHEMA_VERSIONS, SCHEMA_VERSION):
                raise InvalidEvidenceRow(f"unknown evidence schema_version {row.get('schema_version')!r} in {p}")
            rows.append(normalise_row(row))
    return rows


# --------------------------------------------------------------------------- where evidence goes

def data_paths(data_dir: Path | str | None = None, default_root: Path | None = None) -> tuple[Path, Path, Path]:
    """(root, runs dir, evidence file) for one invocation: --data-dir > AUTOIMMUNE_DATA_DIR > default_root (the
    repository). Resolved at call time, never at import time."""
    env = os.environ.get(DATA_DIR_ENV, "").strip()
    if data_dir:
        root = Path(data_dir)
    elif env:
        root = Path(env)
    else:
        root = Path(default_root or REPO)
        evidence = EVIDENCE_PATH if root.resolve() == REPO.resolve() else root / "results" / "evidence.jsonl"
        return root, root / "runs", Path(evidence)
    return root, root / "runs", root / "results" / "evidence.jsonl"


def work_dir(given: Path | str | None = None, repo: Path = REPO) -> Path:
    """Where a command that makes new results writes: --data-dir, else AUTOIMMUNE_DATA_DIR, else lab/ in the repository.
    Never the repository itself unless it is named (`--data-dir .`): its runs/ and results/ hold the published pilot, they
    are not in Git, and one more row changes the published tables."""
    return Path(given or os.environ.get(DATA_DIR_ENV, "").strip() or Path(repo) / LAB)


def run_folders(repo: Path = REPO) -> list[Path]:
    """Every folder of this checkout that a run may have been written to: the pilot, lab/ and the later experiments."""
    repo = Path(repo)
    return [repo / "runs", repo / LAB / "runs", *sorted((repo / LAB).glob("*/runs")), *sorted((repo / "post_freeze").glob("*/runs"))]


def without_private_paths(value, repo: Path = REPO):
    """The same JSON value with the checkout's folder written as "." and the home folder as "~". Run records are published;
    the folder names of the computer that made them (which hold the login name) are not part of the result."""
    if isinstance(value, dict):
        return {k: without_private_paths(v, repo) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [without_private_paths(v, repo) for v in value]
    if not isinstance(value, str):
        return value
    for folder, short in ((Path(repo), "."), (Path.home(), "~")):
        parts = [re.escape(p) for p in folder.resolve().parts[1:]]
        if parts:                                                      # C:\\a\\b, C:/a/b and /c/a/b alike
            root = r"(?:[A-Za-z]:|/[A-Za-z](?=/))?" if os.name == "nt" else ""
            value = re.sub(root + r"[\\/]+" + r"[\\/]+".join(parts) + r"(?![\w-])", lambda m: short, value,  # noqa: B023
                           flags=re.IGNORECASE if os.name == "nt" else 0)
    return value


def evidence_path() -> Path:
    """Default evidence file, resolved now (AUTOIMMUNE_DATA_DIR, else the module's EVIDENCE_PATH). Callers that also
    write run artifacts must take runs/ from data_paths() too (see the gate_candidates limitation above)."""
    return data_paths()[2]


# --------------------------------------------------------------------------- OS file locks

def lock_file(fh, *, blocking: bool = True, timeout_s: float = LOCK_TIMEOUT_S) -> None:
    """Exclusive OS-level lock on an open file (msvcrt on Windows, flock on POSIX). The OS drops it when the process
    dies. blocking=False raises OSError at once if another holder has it; blocking=True waits up to timeout_s."""
    deadline = time.monotonic() + timeout_s
    if os.name == "nt":
        import msvcrt
        while True:
            fh.seek(0)
            try:
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)            # type: ignore[attr-defined]
                return
            except OSError:
                if not blocking or time.monotonic() >= deadline:
                    raise
                time.sleep(0.05)
    import fcntl
    while True:
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except OSError:
            if not blocking or time.monotonic() >= deadline:
                raise
            time.sleep(0.05)


def unlock_file(fh) -> None:
    if os.name == "nt":
        import msvcrt
        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)                    # type: ignore[attr-defined]
    else:
        import fcntl
        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


# --------------------------------------------------------------------------- writing

def append_rows(rows: list[dict], path: Path | None = None) -> None:
    """Validate ALL rows first (any invalid row: nothing is written), then append them under an exclusive lock with
    a single write + flush + fsync. path=None: evidence_path() at call time."""
    rows = list(rows)
    validate_rows(rows)
    if not rows:
        return
    path = Path(path) if path is not None else evidence_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows).encode("utf-8")
    with open(path.with_name(path.name + ".lock"), "a+b") as lock:
        lock_file(lock)
        try:
            with open(path, "ab") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
        finally:
            unlock_file(lock)


def append_row(row: dict, path: Path | None = None) -> None:
    append_rows([row], path)
