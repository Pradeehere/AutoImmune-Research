import argparse
import json
import sys
import traceback
from pathlib import Path


def _positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not an integer: {text!r}") from None
    if value < 1:
        raise argparse.ArgumentTypeError(f"must be >= 1, not {value}")
    return value


def _run_id(text: str) -> str:
    from pipeline.orchestrator import RunArgumentError, validate_run_id
    try:
        return validate_run_id(text.lower())
    except RunArgumentError as e:
        raise argparse.ArgumentTypeError(str(e)) from None


def _operate(args) -> int:
    """status, recover, preflight, baseline and cleanup: exit code 0 done/ready, 1 not ready, 2 refused."""
    from pipeline import cleanup, docker_health, recovery
    from pipeline.deploy import DeployError

    try:
        if args.cmd == "preflight":
            report = docker_health.preflight(pull=args.pull, gates_only=args.gates_only,
                                             log=lambda line: print(line, file=sys.stderr))
            print(json.dumps(report, indent=2) if args.json else docker_health.format_report(report))
            return 0 if report["ok"] else 1
        if args.cmd == "baseline":
            from pipeline import deploy
            with deploy.LabLock("operator-baseline"):
                result = deploy.start_baseline()
            print(json.dumps(result, indent=2, default=str) if args.json else
                  f"baseline {'already running' if result.get('already_running') else 'started'}: {result.get('image')}")
            return 0
        if args.cmd == "cleanup":
            result = cleanup.cleanup(apply=args.apply, older_than_days=args.older_than_days)
            print(cleanup.to_json(result) if args.json else cleanup.format_report(result))
            return 1 if result["failed"] else 0
        if args.cmd == "status":
            lab = recovery.status(args.data_dir)
            print(json.dumps(lab, indent=2, default=str) if args.json else recovery.format_status(lab))
            return 0 if lab["docker"]["available"] and not (lab["recovery_needed"] or lab["refused_containers"]) else 1
        result = recovery.recover(args.data_dir, apply=args.apply)
        if args.json:
            print(json.dumps(result, indent=2, default=str))
        elif args.apply:
            print("\n".join(result["actions"]) or "Nothing to recover.")
        else:
            print("\n".join(["Plan (nothing was changed):", *(f"  - {step}" for step in result["plan"]),
                             "Add --apply to carry it out."]) if result["plan"] else "Nothing to recover.")
        return 0
    except (DeployError, ValueError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2


def _data_dir(args) -> str:
    """The folder this run writes to, decided once, so that recovery looks where the run is recorded."""
    from pipeline import experiments, record
    from pipeline.orchestrator import REPO

    if args.experiment:
        return str(experiments.data_dir(experiments.load(args.experiment, REPO), args.data_dir, REPO))
    return str(record.work_dir(args.data_dir, REPO))


def _ready_to_run(args) -> bool:
    """Before a run creates anything: recover if asked to, refuse a blocked lab, and check the prerequisites."""
    from pipeline import docker_health, recovery

    if args.recover:
        for action in recovery.recover(args.data_dir, apply=True)["actions"]:
            print(f"  recovery: {action}")
    blocked = recovery.blocking(args.data_dir)
    if blocked is not None:
        print(f"REFUSED: {blocked['name']}: {blocked['reason']}.", file=sys.stderr)
        print("Start again with --recover, or see `python -m pipeline recover`." if blocked["state"] == "recoverable"
              else "It is left untouched. `python -m pipeline status` shows the details.", file=sys.stderr)
        return False
    if args.skip_preflight:
        return True
    report = docker_health.preflight(pull=True, gates_only=args.gates_only)
    if not report["ok"]:
        print(docker_health.format_report(report), file=sys.stderr)
    return report["ok"]


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["admin"]:                            # its own parser: these commands need the platform packages
        from pipeline import admin
        return admin.main(argv[1:])
    ap = argparse.ArgumentParser(prog="python -m pipeline", description="AutoImmune pipeline")
    sub = ap.add_subparsers(dest="cmd")
    evidence = sub.add_parser("evidence-import", help="inspect or archive historical JSONL")
    evidence.add_argument("--source", type=Path, required=True)
    evidence.add_argument("--tenant")
    evidence.add_argument("--artifact-root", type=Path)
    stage = sub.add_parser("stage-patch", help="stage a patch for a tenant validation job")
    stage.add_argument("--patch", type=Path, required=True)
    stage.add_argument("--tenant", required=True)
    stage.add_argument("--artifact-root", type=Path, required=True)
    for name, help_text in (("target-check", "inspect an approved pinned local target"),
                            ("target-validate", "validate a patch on an approved pinned local target")):
        target = sub.add_parser(name, help=help_text)
        target.add_argument("--manifest", type=Path, required=True)
        target.add_argument("--approved-root", type=Path, required=True)
        if name == "target-validate":
            target.add_argument("--patch", type=Path, required=True)
    r = sub.add_parser("run", help="inject a fault, detect, diagnose, patch, validate, decide, deploy, record")
    r.add_argument("--fault", required=True, help="fault package id, e.g. F06 (faults/F06/fault.json must exist)")
    r.add_argument("--diag-mode", required=True, choices=["rule", "replay", "live"])
    r.add_argument("--patch-mode", required=True, choices=["scripted", "replay", "live"])
    r.add_argument("--candidate", help="deploy this candidate_id instead of the automatic choice (demos)")
    r.add_argument("--deploy-each", action="store_true", help="deploy every AUTO_APPLY candidate in turn")
    r.add_argument("--run-id", type=_run_id,
                   help="new run directory name (a-z 0-9 . _ -); an existing run directory is never reused")
    r.add_argument("--diag-samples", type=_positive_int, default=None,
                   help="override config diag_samples (number of diagnosis samples, >= 1; 1 = no agreement check)")
    r.add_argument("--gates-only", action="store_true",
                   help="pre-deployment evaluation mode (gates V0-V3 and candidate selection only; skips deploy and monitoring; restores baseline)")
    r.add_argument("--data-dir", default=None,
                   help="write runs/ and results/evidence.jsonl under this directory (default: $AUTOIMMUNE_DATA_DIR, else "
                        "lab/). The repository's own hold the published pilot; `--data-dir .` adds to them on purpose")
    r.add_argument("--experiment", default=None, metavar="NAME",
                   help="run a separately versioned method, e.g. faults-v4 (all 12 faults); results go to "
                        "post_freeze/NAME/ unless --data-dir says otherwise, never into the published pilot")
    r.add_argument("--approval-source", choices=["human_relayed", "scripted_test"], default=None,
                   help="where a piped (non-TTY) approve/reject answer comes from; without it, an answer read from "
                        "a non-interactive stdin is recorded as stdin_noninteractive and never deploys")
    r.add_argument("--recover", action="store_true",
                   help="if an earlier run of this checkout was cut off, restore the baseline first (see `recover`)")
    r.add_argument("--skip-preflight", action="store_true",
                   help="do not check Docker, images, ports and disk space before the run starts")
    st = sub.add_parser("status", help="show the Docker lab, the lab lock and runs that never closed (changes nothing)")
    rc = sub.add_parser("recover", help="plan the recovery of an interrupted run; --apply carries it out")
    rc.add_argument("--apply", action="store_true", help="record the interruption and restore the healthy baseline")
    pf = sub.add_parser("preflight", help="check Docker, required images, the Maven cache, ports and disk space")
    pf.add_argument("--pull", action="store_true", help="fetch missing images, retrying transient network errors")
    pf.add_argument("--gates-only", action="store_true", help="leave out what only a deployment needs")
    cl = sub.add_parser("cleanup", help="list old release images and scratch folders; --apply removes them")
    cl.add_argument("--apply", action="store_true", help="remove the listed items (default: dry run)")
    cl.add_argument("--older-than-days", type=float, default=1.0)
    base = sub.add_parser("baseline", help="start the healthy baseline application, which a release rolls back to")
    sub.add_parser("admin", help="tenants, projects, API tokens and installation checks (`admin --help`)")
    for command in (st, rc):
        command.add_argument("--data-dir", default=None, help="the data directory the runs were written to; runs/, lab/ and "
                                                              "post_freeze/ of this checkout are always searched")
    for command in (st, rc, pf, cl, base):
        command.add_argument("--json", action="store_true", help="print the full result as JSON")
    args = ap.parse_args(argv)
    if args.cmd is None:
        print("AutoImmune pipeline")
        ap.print_help()
        return 0
    if args.cmd == "stage-patch":
        from uuid import UUID
        from pipeline.artifacts import ArtifactStore

        try:
            with args.patch.open("rb") as file:
                patch = file.read(1024 * 1024 + 1)
            if not 0 < len(patch) <= 1024 * 1024:
                raise ValueError("patch must contain 1 byte to 1 MiB")
            patch.decode("utf-8")
            store = ArtifactStore(args.artifact_root / str(UUID(args.tenant)) / "runtime")
            print(store.put(patch))
        except (ValueError, OSError) as exc:
            print(f"patch staging refused: {exc}", file=sys.stderr)
            return 2
        return 0
    if args.cmd == "evidence-import":
        from uuid import UUID

        from pipeline.evidence_import import inspect_evidence
        from pipeline.persistence import Persistence

        if bool(args.tenant) != bool(args.artifact_root):
            evidence.error("--tenant and --artifact-root must be supplied together")
        try:
            archive = inspect_evidence(args.source)
            report = {"sha256": archive.sha256, "valid_rows": len(archive.rows),
                      "rejected_lines": archive.rejected_lines}
            if args.tenant:
                report["inserted"] = Persistence.from_environment().import_archive(
                    UUID(args.tenant), args.artifact_root, archive)
        except (ValueError, OSError, KeyError) as exc:
            print(f"evidence import refused: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(report, indent=2))
        return int(bool(archive.rejected_lines))
    if args.cmd in ("target-check", "target-validate"):
        from pipeline.sandbox import SandboxError
        from pipeline.targets import Target, TargetError, check_target, validate_target
        try:
            spec = Target.from_json(args.manifest.read_bytes())
            result = (check_target(spec, args.approved_root) if args.cmd == "target-check" else
                      validate_target(spec, args.approved_root, args.patch.read_text(encoding="utf-8")))
        except (OSError, UnicodeError, TargetError, SandboxError) as exc:
            print(f"target refused: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2))
        return 0 if args.cmd == "target-check" or all(
            gate["status"] == "pass" for gate in result["gates"].values()) else 1

    if args.cmd in ("status", "recover", "preflight", "cleanup", "baseline"):
        return _operate(args)

    from pipeline.deploy import DeployError, LabBusy
    from pipeline.orchestrator import RunArgumentError, StepError, run
    from pipeline.terminal import style
    try:
        args.data_dir = _data_dir(args)
        ready = _ready_to_run(args)
    except (DeployError, ValueError) as e:
        print(f"{style.BOLD_RED}REFUSED:{style.RESET} {e}", file=sys.stderr)
        return 2
    if not ready:
        return 2
    try:
        run(args.fault, args.diag_mode, args.patch_mode, candidate=args.candidate, deploy_each=args.deploy_each,
            run_id=args.run_id, diag_samples=args.diag_samples, gates_only=args.gates_only,
            data_dir=args.data_dir, approval_source=args.approval_source, experiment=args.experiment)
    except StepError as e:
        traceback.print_exception(e.cause)
        print(f"\n{style.BOLD_RED}FAILED:{style.RESET} {e}", file=sys.stderr)
        return 1
    except (RunArgumentError, LabBusy) as e:
        print(f"{style.BOLD_RED}REFUSED:{style.RESET} {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print(f"\n{style.BOLD_RED}INTERRUPTED:{style.RESET} recorded in the run's error.json and run.json",
              file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
