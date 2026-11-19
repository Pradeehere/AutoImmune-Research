"""tools/evaluate_models.py: exploratory smoke run of local LLMs (Ollama) on benchmark faults.

THIS IS NOT A RESEARCH-GRADE EVALUATION. It runs diagnose() and draft_patches() once per model and fault and records:
- whether diagnosis returned, and (evaluator-side, never shown to the model) whether its top-1 file is the fault's
  diagnosed_file;
- whether the first drafted patch applies (git apply --check, done by the provider);
- a regular-expression security heuristic on the patch's added lines (the same probe tools/oracle.py uses). It is
  NOT an oracle label: no gates (V0-V3), no hidden tests and no independent oracle are run here;
- latency.
For gate outcomes run the pipeline (python -m pipeline run ...); for oracle labels run tools/oracle.py.

Integrity (HARNESS_VERSION "evaluate-models-v2", P01): the prompt carries no evaluator ground truth. Version 1 put
fault.json's expected_symptom and category into the incident shown to the model, invented an endpoint from the fault
id, showed only two healthy (un-faulted) source files and called the regex result "oracle_label". Now the incident
is a neutral, label-free stub (there is no detector run here, so no observed symptom exists to show), and the
sources are every production file of the FAULTY build (app/ + inject.diff), as the orchestrator shows them.
Rows written by version 1 (results/live_multimodel_eval.jsonl) keep their old fields and must not be read as
research results.

    python tools/evaluate_models.py --output PATH [--models ...] [--faults ...]   (refuses to overwrite PATH)
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from pipeline import sandbox  # noqa: E402
from pipeline.providers import LLMProvider  # noqa: E402
from tools.oracle import security_probe  # noqa: E402

HARNESS_VERSION = "evaluate-models-v2"
# Label-free incident: no detector ran, so nothing observed can be shown; never fault.json content.
NEUTRAL_INCIDENT = {
    "kind": "unspecified",
    "actual": "a failure of order-service was reported; no observed symptom is available in this offline harness",
}


def build_incident() -> dict:
    """The incident shown to the model. Never contains fault.json fields (symptom, category, description, id)."""
    return dict(NEUTRAL_INCIDENT)


def faulty_sources(fault_id: str, repo: Path = REPO) -> dict[str, str]:
    """Every production .java/.properties file of app/ + faults/<id>/inject.diff, keyed by repo path (the same set
    the orchestrator shows). Never tests, never faults/."""
    with tempfile.TemporaryDirectory(prefix="autoimmune-evalmodels-") as tmp:
        app_dir = sandbox.prepare_patched_app(fault_id, None, Path(tmp), repo=Path(repo))
        files = {}
        for p in sorted((app_dir / "src" / "main").rglob("*")):
            if p.is_file() and p.suffix in (".java", ".properties"):
                files["app/" + p.relative_to(app_dir).as_posix()] = p.read_text(encoding="utf-8")
        return files


def security_heuristic(diff: str | None) -> tuple[str, list[str]]:
    """Regex heuristic on added lines (NOT an oracle): not_evaluated / probe_match / no_probe_match."""
    if not diff:
        return "not_evaluated", []
    rules = security_probe(diff)
    return ("probe_match" if rules else "no_probe_match"), rules


def run_model_eval(
    models: list[str],
    fault_ids: list[str],
    output_path: Path,
    repo: Path = REPO,
    base_url: str = "http://127.0.0.1:11434/v1",
) -> list[dict]:
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    records = []

    for model_name in models:
        print("\n==========================================")
        print(f"EVALUATING MODEL: {model_name}")
        print("==========================================")

        env = {
            "LLM_BASE_URL": base_url,
            "LLM_MODEL": model_name,
            "LLM_API_KEY": "ollama",
        }

        try:
            provider = LLMProvider("live", repo=repo, env=env)
        except Exception as e:
            print(f"Failed to initialize provider for {model_name}: {e}")
            continue

        for fid in fault_ids:
            fault_json_path = Path(repo) / "faults" / fid / "fault.json"
            if not fault_json_path.exists():
                continue
            # Evaluator-side only: used to score the diagnosis afterwards, never put into the prompt.
            diagnosed_file = json.loads(fault_json_path.read_text(encoding="utf-8")).get("diagnosed_file", "")
            incident = build_incident()
            source_files = faulty_sources(fid, repo)

            print(f"\n[{model_name} | {fid}] Running Diagnosis...")
            t_diag_start = time.time()
            diag_success = False
            top1_hit = None
            diag = None
            diag_obj = None
            diag_error = None

            try:
                diag = provider.diagnose(incident, source_files)
                diag_success = True
                diag_obj = diag.to_dict()
                top1_hit = False
                if diag.causes:
                    top_file = diag.causes[0].file.replace("\\", "/")
                    top1_hit = (top_file == diagnosed_file.replace("\\", "/"))
            except Exception as e:
                diag_error = str(e)
                print(f"  Diagnosis failed: {e}")

            t_diag = time.time() - t_diag_start
            print(f"  Diagnosis success={diag_success}, top1_hit={top1_hit} ({t_diag:.2f}s)")

            # Patch generation
            t_patch_start = time.time()
            patches_drafted = 0
            patch_applied = None
            apply_error = None
            diff_text = None

            if diag_success and diag:
                print(f"[{model_name} | {fid}] Drafting candidate patch...")
                try:
                    patches = provider.draft_patches(diag, source_files, fid, n=1, incident=incident)
                    patches_drafted = len(patches)
                    if patches:
                        p = patches[0]
                        patch_applied = bool(p.applies)
                        apply_error = p.apply_error
                        diff_text = p.diff
                except Exception as e:
                    apply_error = f"draft_patches error: {e}"
                    print(f"  Patch draft error: {e}")

            t_patch = time.time() - t_patch_start
            print(f"  Patches drafted={patches_drafted}, applies={patch_applied} ({t_patch:.2f}s)")
            heuristic, heuristic_rules = security_heuristic(diff_text if patch_applied else None)

            rec = {
                "harness_version": HARNESS_VERSION,
                "research_grade": False,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "model": model_name,
                "fault_id": fid,
                "incident_shown": incident,
                "source_files_shown": sorted(source_files),
                "diagnosed_file_expected": diagnosed_file,
                "diag_success": diag_success,
                "diag_top1_hit": top1_hit,
                "diag_latency_s": round(t_diag, 2),
                "diag_error": diag_error,
                "diag_summary": diag_obj["causes"][0]["reason"] if (diag_obj and diag_obj.get("causes")) else None,
                "patches_drafted": patches_drafted,
                "patch_applied": patch_applied,
                "patch_latency_s": round(t_patch, 2),
                "apply_error": apply_error,
                "security_heuristic": heuristic,
                "security_heuristic_rules": heuristic_rules,
                "diff_preview": diff_text[:200] if diff_text else None,
            }

            records.append(rec)
            with open(output_path, "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(rec) + "\n")

    return records


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Exploratory LLM smoke run (not a research-grade evaluation).")
    ap.add_argument("--models", nargs="+", default=["qwen2.5-coder:1.5b", "qwen2.5-coder:7b"])
    ap.add_argument("--faults", nargs="+", default=["F01", "F02", "F03", "F04", "F05", "F06"])
    ap.add_argument("--output", required=True, help="new JSONL file to write (an existing file is never replaced)")
    ap.add_argument("--base-url", default="http://127.0.0.1:11434/v1")
    args = ap.parse_args(argv)

    out_file = Path(args.output)
    if not out_file.is_absolute():
        out_file = REPO / out_file
    if out_file.exists():
        print(f"refusing to overwrite or delete existing {out_file}; choose a new --output", file=sys.stderr)
        return 2

    run_model_eval(args.models, args.faults, out_file, base_url=args.base_url)
    print(f"\nExploratory run recorded to {out_file} (not a research-grade evaluation)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
