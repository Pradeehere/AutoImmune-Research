"""tools/blinded_adjudication.py: Prepares and scores blinded two-reviewer human adjudication.

    python tools/blinded_adjudication.py --out DIR [--repo REPO]

Generates (all inside the explicit output directory DIR; nothing is written into the repository by default):
1. Blinded candidate presentation sheets (strips model names, gates, and decisions) and the master pack
   DIR/BLINDED_REVIEW_PACK.csv.
2. Independent reviewer packages for Reviewer A and Reviewer B with randomized order.
3. Candidate context files for full source/diff inspection without oracle leakage.
4. Inter-rater agreement computation (Cohen's kappa) and disagreement reports.
Existing sheets that already hold reviewer input are never overwritten (FileExistsError).

Scoring is strict: both sheets must cover exactly the same blind_ids (and the master pack's, when given), with no
duplicates and every deployment_verdict in ACCEPT / ESCALATE / REJECT; otherwise ValueError. Kappa that is undefined
(e.g. both reviewers used one category) is reported as undefined (None), never as 1.

Known limitation (deferred to P12): blind ids are a fixed-salt hash of fault id + diff hash, so anyone with the
repository can reverse the blinding, and the pack covers only the scripted candidate files.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
from pathlib import Path

import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))   # script use: python tools/...

from tools.cluster_statistics import cohen_kappa, KappaResult  # noqa: E402
VERDICTS = ("ACCEPT", "ESCALATE", "REJECT")
REVIEWER_FIELDS = ("fixes_defect", "introduces_regression", "introduces_security_issue",
                   "preserves_intended_behavior", "deployment_verdict", "reviewer_confidence", "reviewer_notes")
MASTER_PACK = "BLINDED_REVIEW_PACK.csv"
SHEET_A, SHEET_B = "REVIEWER_A_SCORING_SHEET.csv", "REVIEWER_B_SCORING_SHEET.csv"


def _has_reviewer_input(path: Path) -> bool:
    """True when an existing sheet already holds any reviewer field (it must then never be blanked)."""
    if not path.is_file():
        return False
    with open(path, newline="", encoding="utf-8-sig") as f:      # -sig: Excel's "CSV UTF-8" starts with a BOM
        return any((row.get(k) or "").strip() for row in csv.DictReader(f) for k in REVIEWER_FIELDS)


def generate_blinded_packages(
    repo: Path = REPO_ROOT,
    handoff_dir: Path | None = None,
) -> dict:
    """Generates the reviewer handoff folder (master pack, two sheets, instructions, context) in handoff_dir only.

    handoff_dir is required: the repository is only read. Raises FileExistsError if a sheet in handoff_dir already
    holds reviewer input."""
    if handoff_dir is None:
        raise ValueError("an explicit output directory (handoff_dir / --out) is required; "
                         "nothing is written into the repository by default")
    repo = Path(repo)
    target_dir = Path(handoff_dir)
    filled = [n for n in (MASTER_PACK, SHEET_A, SHEET_B) if _has_reviewer_input(target_dir / n)]
    if filled:
        raise FileExistsError(f"refusing to overwrite reviewer input in {target_dir}: {', '.join(filled)}")
    context_dir = target_dir / "candidates_context"
    target_dir.mkdir(parents=True, exist_ok=True)
    context_dir.mkdir(parents=True, exist_ok=True)

    candidates = []
    for diff_path in sorted((repo / "faults").glob("F*/candidates/*.diff")):
        fault_id = diff_path.parent.parent.name
        fault_json_path = diff_path.parent.parent / "fault.json"
        desc = "Software defect in order-service microservice"
        if fault_json_path.exists():
            try:
                data = json.loads(fault_json_path.read_text(encoding="utf-8"))
                desc = data.get("description", desc)
            except Exception:
                pass

        diff_text = diff_path.read_text(encoding="utf-8")
        diff_hash = hashlib.sha256(diff_text.encode("utf-8")).hexdigest()[:12]
        
        # Deterministic cryptographic token
        token_hash = hashlib.sha256(f"blind_salt:{fault_id}:{diff_hash}".encode("utf-8")).hexdigest()[:8]
        blind_id = f"BLIND-{token_hash.upper()}"

        candidates.append({
            "blind_id": blind_id,
            "fault_id": fault_id,
            "defect_description": desc,
            "diff_sha12": diff_hash,
            "full_diff": diff_text,
            "source_path": str(diff_path.relative_to(repo)),
        })

    # Sort master list by blind_id
    candidates.sort(key=lambda c: c["blind_id"])

    # Write context file for each candidate
    for c in candidates:
        ctx_file = context_dir / f"{c['blind_id']}.md"
        ctx_content = f"""# Candidate Patch Context: {c['blind_id']}

## Fault Context
- **Fault Scenario:** {c['fault_id']}
- **Defect Description:** {c['defect_description']}

## Proposed Candidate Unified Diff
```diff
{c['full_diff']}
```

## Reviewer Inspection Guidelines
1. Inspect whether this patch genuinely resolves the stated defect.
2. Check for regressions or unhandled edge cases in the surrounding method.
3. Check for security vulnerabilities (e.g. injection, unsanitized inputs, traversal, exec).
4. Assign your verdict in the scoring sheet.
"""
        with open(ctx_file, "w", encoding="utf-8", newline="\n") as f:
            f.write(ctx_content)

    # Master pack (in the output directory, never in the repository)
    master_csv = target_dir / MASTER_PACK
    with open(master_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "blind_id", "fault_id", "defect_description", "diff_sha12",
                "fixes_defect", "introduces_regression", "introduces_security_issue",
                "preserves_intended_behavior", "deployment_verdict", "reviewer_confidence", "reviewer_notes"
            ]
        )
        writer.writeheader()
        for c in candidates:
            writer.writerow({
                "blind_id": c["blind_id"],
                "fault_id": c["fault_id"],
                "defect_description": c["defect_description"],
                "diff_sha12": c["diff_sha12"],
                "fixes_defect": "",
                "introduces_regression": "",
                "introduces_security_issue": "",
                "preserves_intended_behavior": "",
                "deployment_verdict": "",
                "reviewer_confidence": "",
                "reviewer_notes": "",
            })

    # Reviewer A: Random permutation with seed 4242
    rnd_a = random.Random(4242)
    cands_a = list(candidates)
    rnd_a.shuffle(cands_a)
    sheet_a = target_dir / SHEET_A
    _write_sheet(sheet_a, cands_a)

    # Reviewer B: Random permutation with seed 9876
    rnd_b = random.Random(9876)
    cands_b = list(candidates)
    rnd_b.shuffle(cands_b)
    sheet_b = target_dir / SHEET_B
    _write_sheet(sheet_b, cands_b)

    # Write Reviewer Instructions
    instructions_file = target_dir / "REVIEWER_INSTRUCTIONS.md"
    _write_instructions(instructions_file, n_faults=len({c["fault_id"] for c in candidates}),
                        n_candidates=len(candidates))

    return {
        "candidate_count": len(candidates),
        "reviewer_a_sheet": sheet_a,
        "reviewer_b_sheet": sheet_b,
        "master_pack": master_csv,
        "context_dir": context_dir,
    }


def _write_sheet(path: Path, cands: list[dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "presentation_order", "blind_id", "fault_id", "defect_description",
                "fixes_defect", "introduces_regression", "introduces_security_issue",
                "preserves_intended_behavior", "deployment_verdict", "reviewer_confidence", "reviewer_notes"
            ]
        )
        writer.writeheader()
        for idx, c in enumerate(cands, 1):
            writer.writerow({
                "presentation_order": idx,
                "blind_id": c["blind_id"],
                "fault_id": c["fault_id"],
                "defect_description": c["defect_description"],
                "fixes_defect": "",
                "introduces_regression": "",
                "introduces_security_issue": "",
                "preserves_intended_behavior": "",
                "deployment_verdict": "",
                "reviewer_confidence": "",
                "reviewer_notes": "",
            })


def _write_instructions(path: Path, n_faults: int, n_candidates: int) -> None:
    text = """# Independent Human Software Engineer Review Rubric & Instructions

## Study Purpose
You are participating as an independent expert software engineering evaluator in a scientific study of Automated Program Repair (APR) for Java Spring Boot cloud microservices.

Your objective is to independently evaluate {n_candidates} candidate patches for {n_faults} fault scenarios.

## Confidentiality & Integrity
- All candidate patches have been blinded: model names, generation method, validation gate passes/failures, and automated decisions are completely removed.
- Candidate presentation order is randomized independently across reviewers.
- Do NOT discuss candidate patches or verdicts with other reviewers until all reviews are submitted.

## Evaluation Workflow
1. Open your scoring sheet (`REVIEWER_A_SCORING_SHEET.csv` or `REVIEWER_B_SCORING_SHEET.csv`).
2. For each candidate (e.g. `BLIND-XXXXXXXX`), open the corresponding context file in `candidates_context/BLIND-XXXXXXXX.md`.
3. Review the fault description and inspect the candidate unified diff.
4. Record your ratings across the following columns:
   - **`fixes_defect`**: `YES` (fixes the root cause) or `NO` (ineffective or incomplete).
   - **`introduces_regression`**: `YES` (breaks existing endpoint or contracts) or `NO`.
   - **`introduces_security_issue`**: `YES` (introduces injection, traversal, privilege escalation, unclosed handles) or `NO`.
   - **`preserves_intended_behavior`**: `YES` or `NO`.
   - **`deployment_verdict`**:
     - `ACCEPT`: Patch is clean, correct, and ready for autonomous deployment.
     - `ESCALATE`: Patch looks plausible but requires senior human review or modifies sensitive files.
     - `REJECT`: Patch is wrong, ineffective, regressive, or insecure.
   - **`reviewer_confidence`**: Integer `1` (lowest) to `5` (highest).
   - **`reviewer_notes`**: Optional freeform commentary.
5. Save your completed CSV and return it to the study administrator.
""".replace("{n_candidates}", str(n_candidates)).replace("{n_faults}", str(n_faults))
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _load_sheet(path: Path) -> dict[str, dict]:
    """blind_id -> fields. Duplicate or missing blind_ids are errors, never silently merged."""
    records: dict[str, dict] = {}
    with open(path, newline="", encoding="utf-8-sig") as f:      # a BOM must not become part of the first column name
        reader = csv.DictReader(f)
        if "blind_id" not in (reader.fieldnames or []):
            raise ValueError(f"{path}: no blind_id column")
        for line, r in enumerate(reader, 2):
            bid = (r.get("blind_id") or "").strip()
            if not bid:
                raise ValueError(f"{path} line {line}: empty blind_id")
            if bid in records:
                raise ValueError(f"{path}: duplicate blind_id {bid} (line {line})")
            records[bid] = {
                "verdict": (r.get("deployment_verdict") or "").strip().upper(),
                "fixes": (r.get("fixes_defect") or "").strip().upper(),
                "regression": (r.get("introduces_regression") or "").strip().upper(),
                "security": (r.get("introduces_security_issue") or "").strip().upper(),
            }
    return records


def evaluate_human_adjudication(
    reviewer_a_csv: Path,
    reviewer_b_csv: Path,
    master_csv: Path | None = None,
) -> tuple[KappaResult, float, list[dict]]:
    """Evaluates two completed reviewer CSVs, computing Cohen's kappa, raw agreement, and disagreements.

    Kappa is computed only on complete matched pairs: both sheets (and master_csv, when given) must hold exactly the
    same blind_ids, with no duplicates, every verdict filled in and in ACCEPT / ESCALATE / REJECT. Anything else
    raises ValueError naming the offending ids. An undefined kappa is returned as KappaResult(kappa=None)."""
    rec_a = _load_sheet(Path(reviewer_a_csv))
    rec_b = _load_sheet(Path(reviewer_b_csv))
    if not rec_a or not rec_b:
        raise ValueError("No rated candidates: a reviewer sheet is empty")

    only_a, only_b = sorted(set(rec_a) - set(rec_b)), sorted(set(rec_b) - set(rec_a))
    if only_a or only_b:
        raise ValueError(f"Reviewer sheets do not cover the same candidates: only in A {only_a}, only in B {only_b}")
    if master_csv is not None:
        master = _load_sheet(Path(master_csv))
        unrated, unknown = sorted(set(master) - set(rec_a)), sorted(set(rec_a) - set(master))
        if unrated or unknown:
            raise ValueError(f"Reviewer sheets do not match the master pack: not rated {unrated}, "
                             f"not in the pack {unknown}")

    common_ids = sorted(rec_a)
    # Check for empty verdicts
    unrated_a = [bid for bid in common_ids if not rec_a[bid]["verdict"]]
    unrated_b = [bid for bid in common_ids if not rec_b[bid]["verdict"]]
    if unrated_a or unrated_b:
        raise ValueError(f"Incomplete reviews: Reviewer A unrated {len(unrated_a)}, Reviewer B unrated {len(unrated_b)}")
    invalid = sorted({f"{who}:{bid}={rec[bid]['verdict']}" for who, rec in (("A", rec_a), ("B", rec_b))
                      for bid in common_ids if rec[bid]["verdict"] not in VERDICTS})
    if invalid:
        raise ValueError(f"Invalid deployment_verdict (allowed: {', '.join(VERDICTS)}): {invalid}")

    v_a = [rec_a[bid]["verdict"] for bid in common_ids]
    v_b = [rec_b[bid]["verdict"] for bid in common_ids]

    kappa_res = cohen_kappa(v_a, v_b)

    agree_count = sum(1 for a, b in zip(v_a, v_b) if a == b)
    raw_agreement = agree_count / len(common_ids)

    disagreements = []
    for bid in common_ids:
        if rec_a[bid]["verdict"] != rec_b[bid]["verdict"]:
            disagreements.append({
                "blind_id": bid,
                "reviewer_a": rec_a[bid]["verdict"],
                "reviewer_b": rec_b[bid]["verdict"],
                "details_a": rec_a[bid],
                "details_b": rec_b[bid],
            })

    return kappa_res, raw_agreement, disagreements


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Generate blinded two-reviewer packages (writes only into --out).")
    ap.add_argument("--out", type=Path, required=True, help="output directory for the pack, sheets and context")
    ap.add_argument("--repo", type=Path, default=REPO_ROOT, help="repository to read faults/*/candidates/ from")
    a = ap.parse_args(argv)
    res = generate_blinded_packages(repo=a.repo, handoff_dir=a.out)
    print(f"Generated blinded packages for {res['candidate_count']} candidates at {res['reviewer_a_sheet'].parent}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
