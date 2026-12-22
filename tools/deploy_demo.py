"""Deployment demo driver (real Docker).

    python tools/deploy_demo.py [--data-dir DIR] [--take-over] baseline
    python tools/deploy_demo.py [--data-dir DIR] record-probes [--write]
    python tools/deploy_demo.py [--data-dir DIR] [--take-over] candidate F06 correct --gates-run <sandbox run_id>
                                                 [--approval-source human_relayed|scripted_test]
    python tools/deploy_demo.py [--data-dir DIR] watch 60 [--no-probes]
    python tools/deploy_demo.py [--data-dir DIR] [--take-over] fault F01 [--watch 30] [--no-probes]

`record-probes` shows what the healthy app answers and whether config/probes.yaml still says the same. That file belongs
to the published pilot (its hash is in every record), so it is replaced only with --write.

`candidate` takes a scripted candidate and its saved gates.json, diagnoses with rule mode, decides,
asks for approval on ESCALATE (stdin), deploys, runs the health window, promotes or rolls back, and
appends the evidence row. Choosing the candidate by kind is the demo picking what to show; decide()
only ever sees gates, diagnosis, the diff and the set of production source files.

Every command holds the host-level lab lock (pipeline.deploy.LabLock) while it runs: a concurrent pipeline run,
demo or healthy watch fails fast. Containers it starts are labelled with its run id; autoimmune-app is replaced
only when it is a baseline or, with --take-over, when it carries the labels of another (finished) AutoImmune run,
e.g. the faulty build a previous `fault` command left running. --data-dir (or
AUTOIMMUNE_DATA_DIR) redirects runs/ and results/evidence.jsonl; the default is lab/, because the repository's own hold the
published pilot (gates of a run made there can still be named).
An approval typed at an interactive terminal is "human_cli"; a piped answer needs --approval-source, otherwise it
is recorded as stdin_noninteractive and the candidate is not deployed.
"""
import argparse
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from pipeline import deploy, detector, record, sandbox  # noqa: E402
from pipeline.decide import patch_meta  # noqa: E402
from pipeline.orchestrator import _source_files, decide_with_sources  # noqa: E402
from pipeline.providers import get_provider  # noqa: E402

INCIDENTS = {
    "F06": {"kind": "probe_mismatch", "fault_id": "F06", "endpoint": "/api/orders/2/discount", "status": 200,
            "expected": "900.00", "actual": "1000.00"},
    "F01": {"kind": "exception", "fault_id": "F01", "endpoint": "/api/orders/search", "status": 500},
    "F04": {"kind": "health_down", "fault_id": "F04", "endpoint": "/actuator/health", "status": 503,
            "expected": "UP", "actual": "DOWN"},
}


class DemoError(RuntimeError):
    pass


def _stamp() -> str:
    return f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}"


def show_window(run_dir: Path) -> None:
    rec = json.loads((run_dir / "deploy.json").read_text(encoding="utf-8"))
    hw = rec.get("health_window")
    if hw:
        print(f"health window: {hw['window_s']}s every {hw['interval_s']}s, latency limit {hw['latency_limit_ms']} ms")
        for c in hw["checks"]:
            h = c.get("health", {})
            probes = "  ".join(f"{p['probe']}={p['http']}/{p['ms']}ms{'' if p['body_ok'] else '/WRONG'}"
                               for p in c.get("probes", []))
            print(f"  t={c.get('t_s', '?'):>5}s health={h.get('status')}/{h.get('ms')}ms  {probes}  "
                  f"{'OK' if c['ok'] else 'BREACH: ' + '; '.join(c['breaches'])}")
    print(f"outcome: {rec['outcome']}  (new image {rec.get('new_image')}, previous {rec.get('previous_image')})")
    rb = run_dir / "rollback.json"
    if rb.exists():
        r = json.loads(rb.read_text(encoding="utf-8"))
        print(f"rollback: restored {r['restored_image']} ({r.get('restored_image_id')}), verified={r.get('verified')}, "
              f"{r.get('seconds_breach_to_restored')}s from breach to restored; reason: {r['reason']}")


def _gates_file(gates_run: str, fault: str, kind: str, runs_root: Path, candidate_id: str | None = None) -> Path:
    """gates.json of a sandbox run: looked up in the data dir's runs/ first, then the repository's (read only).

    Two layouts are accepted: an index.json mapping "<fault>/<kind>" to a candidate directory (written by the old
    Docker test fixture; existing runs/pytest-* directories), or the layout every pipeline run has,
    <run>/<candidate_id>/gates.json. Scripted candidate ids are content hashes, so the second form cannot pick the
    gates of a different version of the diff; any `python -m pipeline run --gates-only` run id therefore works as
    --gates-run (P01 integration, gates review GATES-R4: the test fixture no longer writes into runs/)."""
    for base in dict.fromkeys([Path(runs_root), REPO / "runs"]):
        index = base / gates_run / "index.json"
        if index.is_file():
            entries = json.loads(index.read_text(encoding="utf-8"))
            if f"{fault}/{kind}" not in entries:
                raise DemoError(f"{index} has no entry for {fault}/{kind}")
            return base / gates_run / entries[f"{fault}/{kind}"] / "gates.json"
        if candidate_id:
            direct = base / gates_run / candidate_id / "gates.json"
            if direct.is_file():
                return direct
    raise DemoError(f"no gates for {fault}/{kind} in run {gates_run!r} under {runs_root} or {REPO / 'runs'}: "
                    f"neither index.json nor {candidate_id or '<candidate_id>'}/gates.json exists")


def candidate(fault: str, kind: str, gates_run: str, approval_source: str | None = None, *,
              data_dir: Path | str | None = None, run_id: str | None = None) -> dict:
    if fault not in INCIDENTS:
        raise DemoError(f"the deployment demo covers {', '.join(sorted(INCIDENTS))}, not {fault}")
    _, runs_root, evidence_file = record.data_paths(data_dir, REPO)
    patches = {p.candidate_kind: p for p in get_provider("scripted").draft_patches(None, {}, fault, n=None)}
    if kind not in patches:
        raise DemoError(f"{fault} has no scripted candidate {kind!r} (have {sorted(patches)})")
    patch = patches[kind]
    gates = json.loads(_gates_file(gates_run, fault, kind, runs_root, patch.candidate_id).read_text(encoding="utf-8"))
    if gates.get("candidate_id") != patch.candidate_id:      # explicit check: survives python -O (P00 finding C6)
        raise DemoError(f"gates.json is for {gates.get('candidate_id')!r}, a different version of this diff "
                        f"({patch.candidate_id}); re-run the gates")

    cfg = deploy.load_config()
    diagnosis = get_provider("rule").diagnose(INCIDENTS[fault], {})
    meta = patch_meta(patch.diff)
    run_id = run_id or f"demo-{fault}-{kind}-{_stamp()}".lower()
    run_dir = runs_root / run_id / patch.candidate_id
    with tempfile.TemporaryDirectory(prefix="autoimmune-deploy-") as tmp:
        sources = _source_files(sandbox.prepare_patched_app(fault, None, Path(tmp) / "faulty"))
        trace: dict = {}
        decision = decide_with_sources(gates, diagnosis, meta, cfg, sources, trace=trace)
        run_dir.mkdir(parents=True, exist_ok=True)
        (run_dir / "decision.json").write_text(json.dumps(
            {**decision.to_dict(), "patch_meta": meta, "source_files_passed": trace["source_files_passed"],
             "source_files_count": len(sources)}, indent=2, default=str), encoding="utf-8")
        print(f"run {run_id}  candidate {patch.candidate_id}")
        print("gates: " + "  ".join(f"{g}={gates['gates'][g]['status']}" for g in sandbox.GATES))
        print(f"diagnosis: {diagnosis.causes[0].file} (rule mode, oracle_localisation={diagnosis.oracle_localisation})")
        print(f"decision: {decision.decision} (tier {decision.tier}; source files passed to decide: "
              f"{trace['source_files_passed']})")
        for r in decision.reasons:
            print(f"  - {r}")

        approval = None
        if decision.decision == "ESCALATE":
            approval = deploy.approve_cli(decision, patch.diff, run_dir=run_dir, source=approval_source,
                                          candidate_id=patch.candidate_id)
            print(f"approval: {approval['answer']} by {approval['user']} at {approval['time']} "
                  f"({approval['approval_source']})")

        src = sandbox.prepare_patched_app(fault, patch.diff, Path(tmp) / "candidate")
        result = deploy.release(decision, src, run_id, approval=approval, run_dir=run_dir, cfg=cfg,
                                candidate_id=patch.candidate_id, patch_sha256=record.patch_sha256(patch.diff))
    print(f"release: {json.dumps(result)}")
    if (run_dir / "deploy.json").is_file():
        show_window(run_dir)

    deployed = bool(result["deployed"])
    row = record.build_row(run_id=run_id, fault_id=fault, gates=gates, diagnosis=diagnosis, patch=patch,
                           patch_meta=meta, decision=decision, deployed=deployed,
                           rolled_back=result.get("rolled_back"), awaiting_review=result.get("awaiting_review"),
                           recovery_s=result.get("recovery_s"), approval=approval,
                           invalid="observer_suspended" if result.get("invalid") else None,     # P00 finding D11
                           deploy_outcome=result.get("outcome"),
                           promotion_verified=result.get("promotion_verified"),
                           rollback_verified=result.get("rollback_verified"),
                           superseded=False if deployed else None, gates_only=False)
    record.validate_rows([row])
    record.append_rows([row], runs_root / run_id / "evidence.jsonl")
    record.append_rows([row], evidence_file)
    print(f"evidence row appended to {evidence_file}")
    return row


def keep_awake() -> None:
    """Ask Windows not to idle-sleep while this process runs (a suspended host fakes health breaches).
    Process-scoped: no power setting is changed, and the request ends when the process exits."""
    if sys.platform == "win32":
        import ctypes
        ES_CONTINUOUS, ES_SYSTEM_REQUIRED, ES_DISPLAY_REQUIRED = 0x80000000, 0x00000001, 0x00000002
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED)


def print_check(obs: dict, fired: list[dict]) -> None:
    h = obs["health"]
    probes = "  ".join(f"{p['probe']}={p['http']}/{p['ms']}ms" for p in obs["probes"])
    w = obs.get("metrics_window")
    if w:
        share = "n/a" if w["share_5xx"] is None else f"{100 * w['share_5xx']:.1f}%"
        metrics = f"  window {w['window_s']}s: {w['requests']} req, 5xx {share}, p95 {w['p95_ms']}ms"
    elif "metrics_window" in obs:
        metrics = "  window: counters reset, skipped"
    else:
        metrics = "  window: filling" if obs.get("metrics", {}).get("http") == 200 else "  metrics: unavailable"
    verdict = "ok" if not fired else "BAD: " + ", ".join(f["rule"] for f in fired)
    print(f"  t={obs['t_s']:>5}s health={h.get('status')}/{h['ms']}ms  {probes}{metrics}  {verdict}", flush=True)


def watch(seconds: float, run_id: str, fault_id: str | None, use_probes: bool = True, *,
          runs_root: Path | None = None) -> None:
    cfg = deploy.load_config()
    m = cfg["metrics"]
    runs_root = Path(runs_root) if runs_root else record.data_paths(None, REPO)[1]
    print(f"detector: poll every {cfg['poll_interval_s']}s for up to {seconds:.0f}s, incident after "
          f"{cfg['consecutive_failures']} bad checks in a row; probes {'on' if use_probes else 'OFF'}; metrics window "
          f"{m['window_s']}s, min {m['min_requests']} req, 5xx share <= {100 * m['max_5xx_share']:.0f}%, "
          f"p95 <= {m['max_p95_ms']} ms", flush=True)
    inc = detector.watch(seconds, run_id=run_id, fault_id=fault_id, on_check=print_check,
                         probes=None if use_probes else [], runs_dir=runs_root)
    if inc is None:
        print(f"detector: quiet for {seconds:.0f}s, no incident")
        return
    if inc.get("status") == "invalid":
        print(f"detector: INVALID window ({inc.get('sign')}): the observer was suspended, nothing is proven")
        return
    print(f"INCIDENT  rule={inc['rule']}  kind={inc['kind']}  endpoint={inc['endpoint']}  status={inc['status']}")
    print(f"  expected={inc['expected']!r}  actual={str(inc['actual'])[:120]!r}")
    for e in inc["evidence"]:
        print(f"  evidence: {e[:200]}")
    if inc["stack_trace"]:
        print(f"  stack trace (from {inc['stack_trace_source']}):")
        for line in inc["stack_trace"].splitlines()[:8]:
            print(f"    {line[:180]}")
    print(f"  written to {runs_root / run_id / 'incident.json'}")


def inject_fault(fault: str, seconds: float, use_probes: bool = True, *, run_id: str | None = None,
                 runs_root: Path | None = None) -> None:
    run_id = run_id or f"detect-{fault}-{_stamp()}".lower()
    with tempfile.TemporaryDirectory(prefix="autoimmune-fault-") as tmp:
        src = sandbox.prepare_patched_app(fault, None, Path(tmp))
        dep = deploy.deploy(src, run_id, smoke=False)   # injected fault: no smoke test
    print(f"deployed faulty build {dep['new_image']} (previous {dep['previous_image']}), "
          f"answering after {dep['swap_to_answer_s']}s", flush=True)
    watch(seconds, run_id, fault, use_probes, runs_root=runs_root)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=None,
                    help="write runs/ and results/evidence.jsonl here (default: $AUTOIMMUNE_DATA_DIR, else lab/)")
    ap.add_argument("--take-over", action="store_true",
                    help="may replace an autoimmune-app left behind by another (finished) AutoImmune run, e.g. the "
                         "faulty build of an earlier `fault` command; an unlabelled container is never replaced")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("baseline")
    p = sub.add_parser("record-probes")
    p.add_argument("--write", action="store_true", help="replace config/probes.yaml, which the published pilot used")
    c = sub.add_parser("candidate")
    c.add_argument("fault")
    c.add_argument("kind")
    c.add_argument("--gates-run", required=True)
    c.add_argument("--approval-source", default=None, choices=["human_relayed", "scripted_test"],
                   help="where a piped answer comes from; omit when you type the answer at an interactive terminal")
    w = sub.add_parser("watch")
    w.add_argument("seconds", type=float)
    w.add_argument("--no-probes", action="store_true", help="health + metrics rules only")
    f = sub.add_parser("fault")
    f.add_argument("fault")
    f.add_argument("--watch", type=float, default=30)
    f.add_argument("--no-probes", action="store_true", help="health + metrics rules only")
    args = ap.parse_args(argv)
    args.data_dir = record.work_dir(args.data_dir, REPO)
    runs_root = args.data_dir / "runs"
    stamp = _stamp()
    owner = {"candidate": lambda: f"demo-{args.fault}-{args.kind}-{stamp}",
             "fault": lambda: f"detect-{args.fault}-{stamp}",
             "watch": lambda: f"detect-baseline-{stamp}"}.get(args.cmd, lambda: f"deploy-demo-{args.cmd}-{stamp}")()
    owner = owner.lower()
    keep_awake()
    try:
        with deploy.LabLock(owner, take_over=args.take_over):
            if args.cmd == "watch":
                watch(args.seconds, owner, None, not args.no_probes, runs_root=runs_root)
            elif args.cmd == "fault":
                inject_fault(args.fault, args.watch, not args.no_probes, run_id=owner, runs_root=runs_root)
            elif args.cmd == "baseline":
                print(json.dumps(deploy.start_baseline(), indent=2))
                print(json.dumps(deploy.check_once(deploy.load_config(), deploy.load_probes()), indent=2))
            elif args.cmd == "record-probes":
                before = deploy.load_probes()
                probes = deploy.record_probes(write=args.write)
                print(json.dumps(probes, indent=2))
                print("the same as config/probes.yaml" if probes == before else "DIFFERENT from config/probes.yaml"
                      + (", which was replaced" if args.write else "; nothing was written (--write replaces it)"))
            else:
                candidate(args.fault, args.kind, args.gates_run, args.approval_source, data_dir=args.data_dir,
                          run_id=owner)
    except (deploy.LabBusy, deploy.ForeignContainer, DemoError) as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
