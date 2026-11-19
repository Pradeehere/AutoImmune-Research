import argparse
import sys
import traceback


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
