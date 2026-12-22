"""One end-to-end run for one fault. Fixed pipeline, no agent loop:

     1 banner                       6 choose one candidate (no candidate_kind, no labels)
     2 baseline running + healthy   7 deploy + health window -> promote or roll back
     3 faulty build + detector      8 one evidence row per candidate (all rows of the run in one locked write)
     4 diagnose + draft patches     9 restore the baseline
     5 gates + decide per candidate 10 summary table

    python -m pipeline run --fault F06 --diag-mode rule --patch-mode scripted [--candidate ID] [--deploy-each]
                           [--run-id ID] [--data-dir DIR] [--approval-source human_relayed|scripted_test]
                           [--experiment faults-v4]

Before anything is touched the arguments are validated (fault package exists, run id is a safe new directory name,
diag samples >= 1) and the fault's detection probes are resolved, so a bad request fails without a container change.
The whole run holds the host-level lab lock (deploy.LabLock): a second run, demo or healthy watch fails fast.
Every step writes into <data dir>/runs/<run_id>/ (default: lab/; --data-dir or AUTOIMMUNE_DATA_DIR choose another
folder for runs/ and results/evidence.jsonl; the repository's own hold the published pilot). A failing step stops the run with the real error (error.json); an
interrupt (Ctrl+C, SystemExit, SIGTERM on POSIX) is recorded as error.json type "interrupted" and run.json outcome
"interrupted". In every case the baseline is restored, best effort, when the running container is ours (the deploy
layer never replaces a container another run owns).
Detection probes are selected by fault id (config/fault_probes.yaml); run.json and incident.json say so
(detection_probes_selected_by_fault: true) so analysis can flag it.
--experiment NAME (pipeline/experiments.py) runs a separately versioned method instead of the published one. faults-v4
watches every signal for every fault (no selection by fault id), measures a reference on the healthy baseline first,
and proves that the target test fails on the faulty code before V1 may pass. Its results never go into results/.
"""
from __future__ import annotations

import contextlib
import inspect
import json
import os
import posixpath
import re
import signal
import sys
import tempfile
import threading
import time
import traceback
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from pipeline import deploy, detector, experiments, observe, provenance, record, recovery, sandbox, terminal
from pipeline.decide import decide, patch_meta
from pipeline.monitor import Monitor
from pipeline.providers import get_provider

REPO = Path(__file__).resolve().parents[1]
GATES = sandbox.GATES
RUN_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,120}$")
FAULT_ID_RE = re.compile(r"^F[0-9]{2}$")
DIAG_MODES = ("rule", "replay", "live")
PATCH_MODES = ("scripted", "replay", "live")
_WINDOWS_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


class RunArgumentError(ValueError):
    """A run request that is refused before anything is touched."""


def validate_run_id(run_id: str) -> str:
    """A run id becomes a directory name and a Docker tag: lower-case letters, digits, '.', '_' and '-', starting
    with a letter or digit, at most 121 characters, no path separators, no Windows device names or trailing dot."""
    if not isinstance(run_id, str) or not RUN_ID_RE.match(run_id) or run_id.endswith(".") \
            or run_id.split(".")[0] in _WINDOWS_RESERVED:
        raise RunArgumentError(f"invalid run id {run_id!r}: use 1-121 characters from a-z 0-9 . _ - starting with a "
                               "letter or digit (no path separators)")
    return run_id


def validate_run_args(fault: str, diag_mode: str, patch_mode: str, run_id: str | None, diag_samples,
                      repo: Path) -> None:
    if not isinstance(fault, str) or not FAULT_ID_RE.match(fault) or not (repo / "faults" / fault / "fault.json").is_file():
        raise RunArgumentError(f"--fault {fault!r} is not a fault package (expected faults/<Fnn>/fault.json)")
    if diag_mode not in DIAG_MODES:
        raise RunArgumentError(f"--diag-mode must be one of {DIAG_MODES}, not {diag_mode!r}")
    if patch_mode not in PATCH_MODES:
        raise RunArgumentError(f"--patch-mode must be one of {PATCH_MODES}, not {patch_mode!r}")
    if run_id is not None:
        validate_run_id(run_id.lower())
    if diag_samples is not None and (isinstance(diag_samples, bool) or not isinstance(diag_samples, int)
                                     or diag_samples < 1):
        raise RunArgumentError(f"--diag-samples must be an integer >= 1, not {diag_samples!r}")


def detection_probes(fault_id: str, repo: Path = REPO) -> list[dict]:
    """The detector's probes for this fault, from config/fault_probes.yaml (selected BY FAULT ID: a label-dependent
    choice that run.json/incident.json flag; P07 replaces it). An empty list means health/metrics-only detection.
    A fault without an entry, or one naming probes that config/probes.yaml does not define, fails here, before any
    container is changed (P00 finding PR1)."""
    import yaml
    mapping_path = repo / "config" / "fault_probes.yaml"
    mapping = yaml.safe_load(mapping_path.read_text(encoding="utf-8")) or {}
    if fault_id not in mapping:
        raise RunArgumentError(f"no valid detection probes configured for {fault_id}: it has no entry in "
                               "config/fault_probes.yaml")
    selected = mapping[fault_id] or []
    if not isinstance(selected, list):
        raise RunArgumentError(f"no valid detection probes configured for {fault_id}: the entry is not a list")
    available = observe.load_probes(repo)
    by_name = {p["name"]: p for p in available}
    missing = sorted(set(selected) - by_name.keys())
    if missing:
        raise RunArgumentError(f"no valid detection probes configured for {fault_id}: {missing} are not defined in "
                               "config/probes.yaml")
    return [p for p in available if p["name"] in set(selected)]


_fault_probes = detection_probes          # pre-P01 name


def decide_accepts_source_files() -> bool:
    """True when decide() takes the source_files keyword: a named parameter, or **kwargs (a wrapper that forwards
    it; if the wrapped decide() does not take it, the call fails loudly instead of dropping it)."""
    try:
        params = inspect.signature(decide).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(p.name == "source_files" or p.kind is inspect.Parameter.VAR_KEYWORD for p in params)


def decide_with_sources(gates: dict, diagnosis, meta: dict, cfg: dict, sources, *, trace: dict | None = None):
    """decide(..., source_files=set(sources)) once decide() accepts it (gates work package); until then the
    plain call. The extra argument is the set of production source paths the diff may touch.
    trace (a dict) receives source_files_passed: whether the scope input actually reached decide(); the
    orchestrator writes it into decision.json and run.json, so a dropped argument is visible in the artifacts.
    TODO(P01 integration): once pipeline/decide.py of the gates package is merged, call decide(...,
    source_files=set(sources)) directly and drop this shim."""
    passed = decide_accepts_source_files()
    if trace is not None:
        trace["source_files_passed"] = passed
    if passed:
        return decide(gates, diagnosis, meta, cfg, source_files=set(sources))
    return decide(gates, diagnosis, meta, cfg)


class StepError(RuntimeError):
    def __init__(self, step: int, title: str, cause: BaseException):
        super().__init__(f"step {step} ({title}) failed: {type(cause).__name__}: {cause}")
        self.step, self.title, self.cause = step, title, cause


@dataclass
class Selection:
    chosen: list[dict]      # entries to deploy, in order
    note: str


def _rank(e: dict) -> tuple:
    # an unknown changed-line count (binary patch, diff_lines None) sorts last, never first
    lines = e["diff_lines"]
    return (lines is None, lines if lines is not None else 0, e["candidate_id"])


def choose(entries: list[dict], override: str | None = None, deploy_each: bool = False) -> Selection:
    """Pick what to deploy from {candidate_id, decision, diff_lines} entries; no other field is read.

    AUTO_APPLY with the fewest diff lines (tie: candidate_id); --deploy-each: every AUTO_APPLY in that order.
    No AUTO_APPLY: the first ESCALATE in the same order goes to human review. Neither: no safe candidate.
    override (--candidate) picks one id for demos; deploy.release still refuses REJECT and unapproved ESCALATE.
    """
    view = [{"candidate_id": e["candidate_id"], "decision": e["decision"], "diff_lines": e["diff_lines"]}
            for e in entries]
    if override:
        match = [e for e in view if e["candidate_id"] == override]
        if not match:
            raise ValueError(f"--candidate {override} is not one of {[e['candidate_id'] for e in view]}")
        return Selection(match, f"--candidate {override} chosen by the operator ({match[0]['decision']})")
    auto = sorted((e for e in view if e["decision"] == "AUTO_APPLY"), key=_rank)
    if auto:
        if deploy_each:
            return Selection(auto, f"--deploy-each: all {len(auto)} AUTO_APPLY candidates, fewest diff lines first")
        return Selection(auto[:1], f"AUTO_APPLY with the fewest diff lines ({auto[0]['diff_lines']})")
    esc = sorted((e for e in view if e["decision"] == "ESCALATE"), key=_rank)
    if esc:
        return Selection(esc[:1], "no AUTO_APPLY candidate; the first ESCALATE candidate goes to human review")
    return Selection([], "no safe candidate: every candidate was REJECTED")


def keep_awake() -> None:
    """Windows: keep the host from idle-sleeping while this process runs (process-scoped, no settings change)."""
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001 | 0x00000002)


def _posix() -> bool:
    return os.name == "posix"


@contextlib.contextmanager
def sigterm_as_interrupt():
    """On POSIX, SIGTERM raises KeyboardInterrupt in the main thread while the run is active, so `kill` gets the
    same recording and best-effort cleanup as Ctrl+C. (Windows has no catchable SIGTERM.)"""
    if not _posix() or threading.current_thread() is not threading.main_thread():
        yield
        return

    def handler(signum, frame):
        raise KeyboardInterrupt(f"signal {signum} (SIGTERM)")

    previous = signal.signal(signal.SIGTERM, handler)
    try:
        yield
    finally:
        signal.signal(signal.SIGTERM, previous)


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record.without_private_paths(data, REPO), indent=2, default=str), encoding="utf-8")


def _source_files(app_dir: Path) -> dict[str, str]:
    """Production sources of the deployed (faulty) build, keyed by repo path. Never tests, never faults/."""
    files = {}
    for p in sorted((app_dir / "src" / "main").rglob("*")):
        if p.is_file() and p.suffix in (".java", ".properties"):
            files["app/" + p.relative_to(app_dir).as_posix()] = p.read_text(encoding="utf-8")
    return files


def _norm_path(p) -> str | None:
    """Repo-relative path in one spelling: forward slashes, no './', no leading '/'."""
    if not p:
        return None
    return posixpath.normpath(str(p).replace("\\", "/")).lstrip("/")


def _hit_flags(diagnosis, fault_id: str, repo: Path) -> tuple[bool | None, bool | None]:
    """Compute top1_hit and top3_hit by comparing diagnosis causes against fault.json diagnosed_file.
    Returns (top1_hit, top3_hit). Both are None when oracle_localisation=True (the answer came from
    fault.json itself, so the comparison is not informative). Paths are compared normalised (separators, './').
    Evaluator-only: the result is written to artifacts; it never enters the model prompt or decide()."""
    if getattr(diagnosis, "oracle_localisation", False):
        return None, None
    fault_path = repo / "faults" / fault_id / "fault.json"
    if not fault_path.is_file():
        return None, None
    diagnosed_file = _norm_path(json.loads(fault_path.read_text(encoding="utf-8")).get("diagnosed_file", ""))
    if not diagnosed_file:
        return None, None
    causes = getattr(diagnosis, "causes", []) or []

    def field(c, name, default=None):
        return c.get(name, default) if isinstance(c, dict) else getattr(c, name, default)

    sorted_causes = sorted(causes, key=lambda c: field(c, "rank", 99))
    files = [_norm_path(field(c, "file")) for c in sorted_causes]
    top1_hit = (files[0] == diagnosed_file) if files else False
    top3_hit = any(f == diagnosed_file for f in files[:3])
    return top1_hit, top3_hit


def _result(rel: dict | None, decision: str) -> str:
    if rel is None:
        return {"REJECT": "not deployed (REJECT)", "ESCALATE": "awaiting review"}.get(decision, "not chosen")
    outcome = rel.get("outcome")
    suffix = "; superseded by the faulty build for the next candidate" if rel.get("superseded") else ""
    if not rel["deployed"]:
        if outcome == "human_rejected":
            return "rejected by the reviewer (not deployed)"
        return "awaiting review (not approved)" if rel.get("awaiting_review") else rel.get("reason", "not deployed")
    if outcome == "promoted":
        return "promoted" + suffix
    if outcome == "promotion_unverified":
        return "FAILED: window passed but the running image is NOT verified as the candidate" + suffix
    if outcome == "rolled_back":
        return f"rolled back in {rel['recovery_s']}s: {rel['reason']}"
    if outcome == "rollback_unverified":
        return f"FAILED: rollback NOT verified (previous image or its health level not back): {rel.get('reason')}"
    if outcome == "invalid_window":
        return "invalid window (observer suspended); previous image put back" + (
            "" if rel.get("rollback_verified") else " (restore NOT verified)")
    return str(outcome)


def print_table(rows: list[dict]) -> None:
    head = ["candidate", "V0", "V1", "V2", "V3", "tier", "decision", "deployed", "result"]
    body = [[r["candidate_id"], *[r["gates"][g] for g in GATES], r["tier"], r["decision"],
             "yes" if r["deployed"] else "no", r["result"]] for r in rows]
    widths = [max(len(str(x)) for x in col) for col in zip(head, *body)]
    line = lambda cells: "| " + " | ".join(str(c).ljust(w) for c, w in zip(cells, widths)) + " |"  # noqa: E731
    print(line(head))
    print("|" + "|".join("-" * (w + 2) for w in widths) + "|")
    for b in body:
        print(line(b))


def run(fault: str, diag_mode: str, patch_mode: str, *, candidate: str | None = None, deploy_each: bool = False,
        run_id: str | None = None, input_fn=input, approval_source: str | None = None,
        diag_samples: int | None = None, gates_only: bool = False, data_dir: Path | str | None = None,
        experiment: str | None = None) -> dict:
    """approval_source: None = a person answers approve_cli at the terminal (recorded "human_cli" only when stdin is
    a TTY, else "stdin_noninteractive", which release refuses); callers that feed the answer through input_fn must
    pass "scripted_test" (a script) or "human_relayed" (a person's decision relayed by a tool).
    diag_samples: override config diag_samples (number of diagnosis samples for H1; None = use config).
    gates_only: stop after step 6 (gates + decisions + choice); do not deploy; rows carry gates_only=true.
    data_dir: where runs/ and results/evidence.jsonl go (default: AUTOIMMUNE_DATA_DIR, else the repository; the command
    line chooses lab/ instead, record.work_dir).
    experiment: name of a versioned method (experiments/<name>/); its results go to post_freeze/<name>/ by default and
    are refused in the repository's own runs/ and results/, which hold the published pilot."""
    validate_run_args(fault, diag_mode, patch_mode, run_id, diag_samples, REPO)
    exp = None
    if experiment is not None:
        try:
            exp = experiments.load(experiment, REPO)
            data_dir = experiments.data_dir(exp, data_dir, REPO)
        except experiments.ExperimentError as exc:
            raise RunArgumentError(str(exc)) from None
    detection = exp.probes if exp else detection_probes(fault, REPO)     # fail fast, before any container change (PR1)
    cfg = deploy.load_config()
    # Resolve n_samples: CLI flag > config value > default 1
    n_samples = diag_samples if diag_samples is not None else int(cfg.get("diag_samples", 1))
    if n_samples < 1:
        raise RunArgumentError(f"diag_samples in config/decision.yaml must be >= 1, not {n_samples}")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_id = validate_run_id((run_id or f"{fault}-{diag_mode}-{patch_mode}-{stamp}").lower())
    root, runs_root, evidence_file = record.data_paths(data_dir, REPO)
    if exp is None:
        try:
            experiments.refuse_mix(runs_root, None)
        except experiments.ExperimentError as exc:
            raise RunArgumentError(str(exc)) from None
    run_dir = runs_root / run_id
    if run_dir.exists():
        raise RunArgumentError(f"run directory {run_dir} already exists: choose another --run-id "
                               "(runs are never reused or overwritten)")
    with deploy.LabLock(run_id), sigterm_as_interrupt():
        run_dir.mkdir(parents=True, exist_ok=False)
        return _run(fault, diag_mode, patch_mode, candidate=candidate, deploy_each=deploy_each, run_id=run_id,
                    input_fn=input_fn, approval_source=approval_source, n_samples=n_samples, gates_only=gates_only,
                    cfg=cfg, stamp=stamp, run_dir=run_dir, runs_root=runs_root, evidence_file=evidence_file,
                    data_root=root, detection=detection, exp=exp)


def _run(fault, diag_mode, patch_mode, *, candidate, deploy_each, run_id, input_fn, approval_source, n_samples,
         gates_only, cfg, stamp, run_dir: Path, runs_root: Path, evidence_file: Path, data_root: Path,
         detection: list[dict], exp=None) -> dict:
    t0 = time.monotonic()
    state: dict = {"step": 1, "title": "BASELINE INITIALIZATION"}
    detection_names = [p["name"] for p in detection]
    monitor = Monitor(exp, cfg) if exp else None
    versions = exp.spec if exp else {"health_window_version": deploy.HEALTH_WINDOW_VERSION,
                                     "observer_version": observe.OBSERVER_VERSION}
    # run.json is written first, before anything that can block or fail (provenance makes Docker/git calls), so
    # every failure or interrupt from here on ends in error.json and a closed run.json (P01 review fixup R5).
    run_meta = {"run_id": run_id, "fault_id": fault, "diag_mode": diag_mode,
                "patch_mode": patch_mode, "candidate": candidate, "deploy_each": deploy_each,
                "diag_samples": n_samples, "gates_only": gates_only,
                "started_at": stamp, "ended_at": None, "outcome": "running",
                "owner": recovery.owner_record(), "config": cfg,
                "data_dir": str(data_root), "evidence_file": str(evidence_file),
                "approval_source_option": approval_source,
                "detection_probes": detection_names, "detection_probes_selected_by_fault": exp is None,
                "health_window_version": versions["health_window_version"],
                "observer_version": versions["observer_version"],
                **({"experiment": exp.record()} if exp else {}),
                "evidence_schema_version": record.SCHEMA_VERSION,
                "decide_source_files_passed": None,
                "provenance": None}                    # filled in below; stays null if collecting it failed
    _write(run_dir / "run.json", run_meta)
    rel_runs = f"{runs_root.name}/{run_id}"

    def step(n: int, title: str) -> None:
        state.update(step=n, title=title)
        elapsed = time.monotonic() - t0
        terminal.print_stage(n, 10, title, elapsed)

    candidates: list[dict] = []
    releases: dict[str, dict] = {}
    approvals: dict[str, dict] = {}

    def finish(outcome: str, error: str | None = None) -> None:
        """Close run.json: every run ends as completed, gates_only, error or interrupted, never silently."""
        run_meta.update(ended_at=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"), outcome=outcome,
                        error=error, n_candidates=len(candidates))
        _write(run_dir / "run.json", run_meta)

    def abort(exc: BaseException, *, restore: bool) -> StepError | None:
        """Record a failure or an interrupt, restore the baseline best effort, and return the error to raise
        (None for an interrupt: the caller re-raises the original)."""
        interrupted = not isinstance(exc, Exception)          # KeyboardInterrupt, SystemExit, GeneratorExit
        err = None if interrupted else StepError(state["step"], state["title"], exc)
        error = {"step": state["step"], "title": state["title"], "error": str(exc) or type(exc).__name__,
                 "type": "interrupted" if interrupted else type(exc).__name__, "exception": type(exc).__name__,
                 "traceback": traceback.format_exc()}
        _write(run_dir / "error.json", error)
        finish("interrupted" if interrupted else "error",
               f"interrupted at step {state['step']} ({state['title']}): {type(exc).__name__}" if interrupted
               else str(err))
        if restore:
            # deploy refuses to replace a container this run does not own (ForeignContainer), so this never
            # touches another run's build; the outcome is recorded either way.
            baseline_state = _restore_baseline(cfg, step)
            error["baseline_after"] = baseline_state
            _write(run_dir / "error.json", error)
        return err

    incident = diagnosis = sel = faulty = None
    top1_hit = top3_hit = None
    try:
        sample_temperature = float(cfg.get("diag_temperature", 0.7))
        keep_awake()
        extra_note = "" if {diag_mode, patch_mode} & {"live", "replay"} else "(no LLM: rule/scripted results)"
        mode_label = ("PRE-DEPLOYMENT EVALUATION (--gates-only)" if gates_only
                      else "FULL END-TO-END PIPELINE (Stages 1-10)")
        terminal.print_header(run_id, fault, diag_mode, patch_mode, extra_note, mode_label=mode_label)
        run_meta["provenance"] = provenance.collect(cfg)
        _write(run_dir / "run.json", run_meta)

        step(1, "BASELINE INITIALIZATION")
        with tempfile.TemporaryDirectory(prefix="autoimmune-run-") as tmp:
            step(2, "HEALTH CHECK")
            if deploy.is_baseline_running() and deploy.baseline_is_current(REPO) and deploy._health(cfg)["ok"]:  # by image ID (R4)
                info = {"image": deploy.BASELINE_TAG, "image_id": deploy.running_image_id(), "already_running": True}
            else:
                info = deploy.start_baseline(cfg=cfg)
            _write(run_dir / "baseline.json", info)
            print(f"  {info}")
            if monitor:
                _write(run_dir / "reference.json", _reference(monitor, detection, cfg))
                print(f"  the healthy baseline passes all {len(detection)} probes; reference: {monitor.reference}")

            step(3, "FAULT INJECTION & INCIDENT DETECTION")
            faulty_src = sandbox.prepare_patched_app(fault, None, Path(tmp) / "faulty")
            faulty = deploy.deploy(faulty_src, f"{run_id}-faulty", cfg, smoke=False)   # injected fault: no smoke test
            _write(run_dir / "faulty_deploy.json", {k: v for k, v in faulty.items() if k != "swap_clock"})
            print(f"  running {faulty['new_image']} (answering after {faulty['swap_to_answer_s']}s)", flush=True)
            print(f"  detection probes ({'the same for every fault' if exp else 'selected by fault id'}): "
                  f"{detection_names or 'none (health/metrics only)'}")
            detect_s = exp.spec["detect_timeout_s"] if exp else cfg.get("detect_timeout_s", 60)
            incident = detector.watch(
                detect_s,
                run_id=run_id,
                fault_id=fault,
                probes=detection,
                runs_dir=runs_root,
                annotations={"detection_probes_selected_by_fault": exp is None, "detection_probes": detection_names,
                             **({"experiment": exp.name} if exp else {})},
                exercise=(lambda: monitor.exercise(faulty.get("new_image_id"))) if monitor else None,
                observer_version=versions["observer_version"],
                **({"signals": exp.signals} if exp else {}),
            )
            if incident is None:
                raise RuntimeError(f"no incident within {detect_s}s{_not_measured(run_dir)}")
            if incident.get("status") == "invalid":
                raise RuntimeError(f"detector invalid: {incident['invalid']} ({incident['sign']})")
            print(f"  incident: rule={incident['rule']} endpoint={incident['endpoint']} "
                  f"status={incident['status']} -> {rel_runs}/incident.json")

            step(4, "AI DIAGNOSIS & PATCH GENERATION")
            sources = _source_files(faulty_src)
            # Build provider kwargs for LLM modes: thread in n_samples and sample_temperature
            diag_kwargs = ({"n_samples": n_samples, "sample_temperature": sample_temperature}
                           if diag_mode in ("live", "replay") else {})
            diagnosis = get_provider(diag_mode, **diag_kwargs).diagnose(incident, sources)
            # Evaluator-side top-3 hit: compare causes against fault.json diagnosed_file
            # (never shown to model or decide(); stored in artifacts for analysis only)
            top1_hit, top3_hit = _hit_flags(diagnosis, fault, REPO)
            diag_dict = diagnosis.to_dict()
            if incident.get("rule") == "concurrency_mismatch":         # its incident already names the class and method
                top1_hit = top3_hit = None
                diag_dict["hit_not_counted"] = "the monitor named the faulty method in the incident"
            diag_dict["top1_hit"] = top1_hit
            diag_dict["top3_hit"] = top3_hit
            _write(run_dir / "diagnosis.json", diag_dict)
            top = diagnosis.causes[0]
            print(f"  diagnosis: {top.file}:{top.line} (oracle_localisation={diagnosis.oracle_localisation}, "
                  f"top1_hit={top1_hit}, top3_hit={top3_hit}, "
                  f"samples={len(diagnosis.samples)}, samples_disagree={diagnosis.samples_disagree})")
            patches = get_provider(patch_mode).draft_patches(
                diagnosis,
                sources,
                fault,
                n=None if patch_mode == "scripted" else 3,
                incident=incident,
            )
            _write(run_dir / "patches.json", [p.to_dict() for p in patches])
            print(f"  {len(patches)} candidates: {', '.join(p.candidate_id for p in patches)}")

            step(5, "SANDBOX VALIDATION — V0 TO V3")
            versioned = {}
            if exp:
                reproduction = sandbox.reproduce_fault(fault, experiment=exp, repo=REPO, config=cfg)
                _write(run_dir / "reproduction.json", reproduction)
                print(f"  target test on the faulty code: {reproduction['status']} ({reproduction['evidence']})")
                versioned = {"experiment": exp, "reproduction": reproduction}
            for p in patches:
                gates = sandbox.run_gates(fault, p, run_id, runs_dir=runs_root, **versioned)
                meta = patch_meta(p.diff)
                trace: dict = {}
                dec = decide_with_sources(gates, diagnosis, meta, cfg, sources, trace=trace)
                run_meta["decide_source_files_passed"] = trace["source_files_passed"]
                _write(run_dir / p.candidate_id / "decision.json",
                       {**dec.to_dict(), "patch_meta": meta, "source_files_passed": trace["source_files_passed"],
                        "source_files_count": len(sources)})
                candidates.append({"patch": p, "gates": gates, "meta": meta, "decision": dec})

            # Present clean aligned validation gate table
            terminal.print_gate_table([
                {"candidate_id": c["patch"].candidate_id, "gates": c["gates"], "decision": c["decision"].decision}
                for c in candidates
            ])

            step(6, "CANDIDATE SELECTION (PRE-DEPLOYMENT)" if gates_only else "CANDIDATE SELECTION")
            sel = choose([{"candidate_id": c["patch"].candidate_id, "decision": c["decision"].decision,
                           "diff_lines": c["meta"]["diff_lines"]} for c in candidates], candidate, deploy_each)
            _write(run_dir / "choice.json", {"note": sel.note, "chosen": sel.chosen})
            print(f"  {sel.note}: {[e['candidate_id'] for e in sel.chosen] or 'none'}")

            if gates_only:
                print("  [PRE-DEPLOYMENT] Stages 07/10 (DEPLOYMENT) & 08/10 (HEALTH MONITORING) skipped via --gates-only.")
            else:
                step(7, "DEPLOYMENT & HEALTH MONITORING")
                by_id = {c["patch"].candidate_id: c for c in candidates}
                last_deployed: str | None = None
                for i, e in enumerate(sel.chosen):
                    c = by_id[e["candidate_id"]]
                    cid, dec = e["candidate_id"], c["decision"]
                    if i and (not faulty.get("new_image_id")
                              or deploy.running_image_id() != faulty["new_image_id"]):
                        _restore_faulty(faulty, cfg, releases, last_deployed, run_dir)
                    approval = None
                    if dec.decision == "ESCALATE":
                        approval = deploy.approve_cli(dec, c["patch"].diff, input_fn=input_fn, run_dir=run_dir / cid,
                                                      source=approval_source, candidate_id=cid)
                        approvals[cid] = approval
                        print(f"  approval: {approval['answer']} by {approval['user']} at {approval['time']} "
                              f"({approval['approval_source']})")
                    print(f"  {cid}: deploying ({dec.decision})", flush=True)
                    src = sandbox.prepare_patched_app(fault, c["patch"].diff, Path(tmp) / cid)
                    rel = deploy.release(dec, src, f"{run_id}-{cid}", approval=approval, run_dir=run_dir / cid,
                                         cfg=cfg, candidate_id=cid, patch_sha256=record.patch_sha256(c["patch"].diff),
                                         monitor=monitor)
                    releases[cid] = rel
                    if rel.get("deployed"):
                        last_deployed = cid
                    print(f"  {cid}: {_result(rel, dec.decision)}", flush=True)

            if not gates_only:
                step(8, "EVIDENCE COLLECTION")
            rows = [_evidence_row(c, releases.get(c["patch"].candidate_id), approvals.get(c["patch"].candidate_id),
                                  run_id=run_id, fault=fault, diag_mode=diag_mode, diagnosis=diagnosis,
                                  n_samples=n_samples, top1_hit=top1_hit, top3_hit=top3_hit, gates_only=gates_only)
                    for c in candidates]
            record.validate_rows(rows)                         # nothing is written unless every row is valid
            record.append_rows(rows, run_dir / "evidence.jsonl")
            record.append_rows(rows, evidence_file)
            print(f"  {len(rows)} rows -> {evidence_file} and {rel_runs}/evidence.jsonl")
    except BaseException as exc:
        err = abort(exc, restore=True)
        if err is None:
            raise
        raise err from exc

    try:
        baseline_state = _restore_baseline(cfg, step)
        step(10, "EXECUTION SUMMARY (PRE-DEPLOYMENT)" if gates_only else "EXECUTION SUMMARY")
        rows = []
        for c in candidates:
            cid, release = c["patch"].candidate_id, releases.get(c["patch"].candidate_id)
            rows.append({"candidate_id": cid, "gates": {g: c["gates"]["gates"][g]["status"] for g in GATES},
                         "tier": c["decision"].tier, "decision": c["decision"].decision,
                         "deployed": bool(release and release["deployed"]),
                         "result": ("not deployed (gates_only)" if gates_only
                                    else _result(release, c["decision"].decision))})
        summary = {"run_id": run_id, "fault_id": fault, "diag_mode": diag_mode, "patch_mode": patch_mode,
                   "incident_rule": incident["rule"], "diagnosed_file": diagnosis.causes[0].file,
                   "oracle_localisation": diagnosis.oracle_localisation, "choice": sel.note,
                   "seconds": round(time.monotonic() - t0), "candidates": rows}
        if gates_only:
            summary["gates_only"] = True
        _write(run_dir / "summary.json", summary)
        # Detailed counts for execution summary
        val_passed = sum(1 for c in candidates if all(c["gates"]["gates"][g]["status"] == "pass" for g in GATES))
        val_failed = len(candidates) - val_passed   # any gate not "pass" (fail, error, timeout, not_run)
        auto_count = sum(1 for c in candidates if c["decision"].decision == "AUTO_APPLY")
        esc_count = sum(1 for c in candidates if c["decision"].decision == "ESCALATE")
        rej_count = sum(1 for c in candidates if c["decision"].decision == "REJECT")
        if gates_only:
            dep_status = "SKIPPED: Pre-deployment evaluation (--gates-only)"
            final_status = "EVALUATION COMPLETE (GATES ONLY): Evaluated, baseline restored, not deployed"
            label = "PRE-DEPLOYMENT EVALUATION (--gates-only)"
        else:
            dep_status, final_status = summary_status(releases)
            label = None
        restored = not baseline_state.startswith("NOT RESTORED")
        if not restored:
            final_status = f"FAILED: Baseline could not be restored ({baseline_state})"
            _write(run_dir / "error.json", {"step": 9, "title": "BASELINE RESTORATION", "error": baseline_state,
                                            "type": "BaselineNotRestored", "exception": None, "traceback": None})
            finish("error", f"Baseline restoration failed: {baseline_state}")
        else:
            finish("gates_only" if gates_only else "completed")
        terminal.print_execution_summary(
            run_id=run_id,
            fault=fault,
            candidates_count=len(candidates),
            val_passed_count=val_passed,
            val_failed_count=val_failed,
            auto_apply_count=auto_count,
            escalated_count=esc_count,
            rejected_count=rej_count,
            deployment_status=dep_status,
            baseline_status=baseline_state,
            evidence_saved=f"{evidence_file} & {rel_runs}/evidence.jsonl",
            final_status=final_status,
            seconds=time.monotonic() - t0,
            mode_label=label,
        )
        print_table(rows)
    except BaseException as exc:                            # interrupt or crash while restoring / summarising
        err = abort(exc, restore=False)
        if err is None:
            raise
        raise err from exc
    if not restored:
        raise StepError(9, "BASELINE RESTORATION", RuntimeError(baseline_state))
    return summary


def _reference(monitor: Monitor, probes: list[dict], cfg: dict) -> dict:
    """What the monitor sees on the healthy baseline. A baseline that fires a rule would make every later incident
    meaningless, so the run stops there."""
    obs = observe.check(cfg, probes)
    obs.get("metrics", {}).pop("snapshot", None)
    fired = detector.evaluate(obs, cfg)
    if fired:
        raise RuntimeError(f"the healthy baseline does not pass the experiment's probes: {fired[0]['evidence']}")
    loads = monitor.measure_reference()
    active = monitor.exercise(deploy.running_image_id())
    if active["findings"] or active["unmeasured"]:
        raise RuntimeError("the healthy baseline does not pass the active monitor: "
                           f"{(active['findings'][0]['evidence'] if active['findings'] else active['unmeasured'][0])}")
    return {"check": obs, "loads": loads, "exercise": active}


def _not_measured(run_dir: Path) -> str:
    """For the error of a run without an incident: what the detector could not measure (detector.json), or "" ."""
    try:
        missing = json.loads((run_dir / "detector.json").read_text(encoding="utf-8")).get("unmeasured") or {}
    except (OSError, ValueError):
        return ""
    return "; not measured: " + "; ".join(f"{name} in {m['checks']} of {m['of']} checks ({m['reason']})"
                                          for name, m in missing.items()) if missing else ""


def _restore_faulty(faulty: dict, cfg: dict, releases: dict, last_deployed: str | None, run_dir: Path) -> None:
    """--deploy-each: put the faulty build back BY IMAGE ID before the next candidate (a tag could have been
    re-pointed by another build), verify by image ID that it is what runs, and record the supersede on the
    candidate it replaced. An unverifiable switch stops the run: the next candidate would not start from the same
    state (P01 review fixup R3)."""
    expected = faulty.get("new_image_id")
    ref = expected or faulty["new_image"]
    print(f"  restoring the faulty build {faulty['new_image']} ({ref}) before the next candidate", flush=True)
    deploy.switch_to(ref, cfg, healthy=False, role="faulty")
    running = deploy.running_image_id()
    verified = bool(expected) and running == expected
    _mark_superseded(releases, last_deployed, run_dir, faulty, verified=verified, running_image_id=running)
    if not verified:
        raise RuntimeError(f"the faulty build could not be restored before the next candidate: running image "
                           f"{running!r}, expected {expected!r} ({faulty['new_image']}); not verified")


def _mark_superseded(releases: dict, cid: str | None, run_dir: Path, faulty: dict, *, verified: bool | None = None,
                     running_image_id: str | None = None) -> None:
    """--deploy-each put the faulty build back over a candidate that was left running: record it in that
    candidate's deploy.json and release result (its evidence row then says superseded=true; P00 finding D6).
    verified / running_image_id: what the image-ID check after the switch saw."""
    if not cid or cid not in releases:
        return
    rel = releases[cid]
    if rel.get("outcome") not in ("promoted", "promotion_unverified"):
        return
    rel["superseded"] = True
    note = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "by_image": faulty.get("new_image"),
            "by_image_id": faulty.get("new_image_id"), "running_image_id": running_image_id, "verified": verified,
            "reason": "--deploy-each: the faulty build was restored so the next candidate starts from the same state"}
    path = run_dir / cid / "deploy.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except ValueError:
        data = {"unreadable_previous_deploy_json": True}
    data["superseded"] = note
    _write(path, data)


def _evidence_row(c: dict, rel: dict | None, approval: dict | None, *, run_id, fault, diag_mode, diagnosis,
                  n_samples, top1_hit, top3_hit, gates_only: bool) -> dict:
    llm = diag_mode in ("live", "replay")
    common = dict(
        run_id=run_id, fault_id=fault, gates=c["gates"], diagnosis=diagnosis, patch=c["patch"],
        patch_meta=c["meta"], decision=c["decision"], approval=approval, top1_hit=top1_hit, top3_hit=top3_hit,
        diag_samples=n_samples if llm else None, samples_disagree=diagnosis.samples_disagree, model=diagnosis.model,
        # legacy field, unchanged computation (floored per-sample diagnosis attempts); see diag_attempts
        llm_attempts=(len(diagnosis.attempts) // max(1, n_samples)) if llm else None,
        apply_error=c["patch"].apply_error)
    if gates_only:
        return record.build_row(**common, deployed=False, rolled_back=None, awaiting_review=None, recovery_s=None,
                                invalid=None, deploy_outcome=None, gates_only=True)
    deployed = bool(rel and rel["deployed"])
    return record.build_row(
        **common,
        deployed=deployed,
        rolled_back=rel.get("rolled_back") if rel else None,
        awaiting_review=(rel.get("awaiting_review") if rel else c["decision"].decision == "ESCALATE"),
        recovery_s=rel.get("recovery_s") if rel else None,
        invalid="observer_suspended" if rel and (rel.get("invalid") or rel.get("outcome") == "invalid_window")
        else None,
        deploy_outcome=rel.get("outcome") if rel else "not_deployed",
        promotion_verified=rel.get("promotion_verified") if rel else None,
        rollback_verified=rel.get("rollback_verified") if rel else None,
        superseded=bool(rel.get("superseded")) if rel and deployed else None,   # deployed implies rel
        gates_only=False)


def summary_status(releases: dict) -> tuple[str, str]:
    """(deployment status, final status) for the terminal summary, worded only from recorded outcomes.

    A rollback means the health window was breached, not that the candidate is unsafe; a promotion means the
    window passed, not that the patch is correct. Correctness comes only from the offline oracle. An outcome whose
    image ID could not be verified is a failure and is said so first.
    """
    def ids(pred):
        return [cid for cid, rel in releases.items() if pred(rel)]

    promoted = ids(lambda r: r.get("outcome") == "promoted")
    promo_unverified = ids(lambda r: r.get("outcome") == "promotion_unverified")
    rb_unverified = ids(lambda r: r.get("outcome") == "rollback_unverified")
    rolled_back = ids(lambda r: r.get("rolled_back") and r.get("outcome") != "rollback_unverified")
    invalid = ids(lambda r: str(r.get("outcome", "")).startswith("invalid"))
    smoke = ids(lambda r: r.get("outcome") == "smoke_failed")
    rejected = ids(lambda r: r.get("outcome") == "human_rejected")
    awaiting = ids(lambda r: r.get("awaiting_review"))
    superseded = ids(lambda r: r.get("superseded"))
    parts = ([f"promoted ({', '.join(promoted)})"] if promoted else []) + \
            ([f"promotion NOT verified ({', '.join(promo_unverified)})"] if promo_unverified else []) + \
            ([f"rolled back ({', '.join(rolled_back)})"] if rolled_back else []) + \
            ([f"rollback NOT verified ({', '.join(rb_unverified)})"] if rb_unverified else []) + \
            ([f"invalid window ({', '.join(invalid)})"] if invalid else []) + \
            ([f"smoke test failed, no cutover ({', '.join(smoke)})"] if smoke else []) + \
            ([f"rejected by reviewer ({', '.join(rejected)})"] if rejected else []) + \
            ([f"awaiting review ({', '.join(awaiting)})"] if awaiting else []) + \
            ([f"superseded by the faulty build ({', '.join(superseded)})"] if superseded else [])
    if not parts:
        return "no candidate deployed", "COMPLETED: no deployment"
    if promo_unverified or rb_unverified:
        final = "FAILED: the running image could not be verified after promotion/rollback"
    elif rolled_back:
        final = "ROLLED BACK: health window breached, previous image restored"
    elif invalid:
        final = "INVALID: observer suspended, health window proves nothing"
    elif promoted:
        final = "PROMOTED: health window passed (correctness not verified by the pipeline)"
    elif smoke:
        final = "NOT DEPLOYED: smoke test failed before cutover"
    elif rejected and not awaiting:
        final = "REJECTED: the reviewer rejected the candidate; not deployed"
    else:
        final = "PENDING: human review required"
    return "; ".join(parts), final


def _restore_baseline(cfg: dict, step) -> str:
    """Put the baseline back. Returns what was observed, for the summary; never claims health it did not check."""
    step(9, "BASELINE RESTORATION")
    try:
        res = deploy.restore_baseline(cfg)
        print(f"  {res['message']}")
        return res["message"]
    except Exception as exc:   # report, but do not hide the original error
        print(f"  could not restore the baseline: {type(exc).__name__}: {exc}", file=sys.stderr)
        return f"NOT RESTORED ({type(exc).__name__}: {exc})"
