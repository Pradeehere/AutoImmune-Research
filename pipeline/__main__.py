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


def main(argv=None) -> int:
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
                   help="write runs/ and results/evidence.jsonl under this directory instead of the repository "
                        "(default: $AUTOIMMUNE_DATA_DIR, else the repository)")
    r.add_argument("--approval-source", choices=["human_relayed", "scripted_test"], default=None,
                   help="where a piped (non-TTY) approve/reject answer comes from; without it, an answer read from "
                        "a non-interactive stdin is recorded as stdin_noninteractive and never deploys")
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

    from pipeline.deploy import LabBusy
    from pipeline.orchestrator import RunArgumentError, StepError, run
    from pipeline.terminal import style
    try:
        run(args.fault, args.diag_mode, args.patch_mode, candidate=args.candidate, deploy_each=args.deploy_each,
            run_id=args.run_id, diag_samples=args.diag_samples, gates_only=args.gates_only,
            data_dir=args.data_dir, approval_source=args.approval_source)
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
