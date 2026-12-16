# AutoImmune: Blinded Human Reviewer Instructions & Scoring Template

> **Correction, 2026-12-17.** Corrected in place to match `tools/blinded_adjudication.py` and the sheets in `docs/research/reviewer_handoff/`. The pack holds only the 61 hand-built candidate diffs (no model-generated patch), so the model list was removed. Blind ids use a fixed salt and the order is a fixed-seed shuffle per reviewer. Reviewers fill YES/NO columns and a three-way `deployment_verdict`, not one of five labels, and kappa is computed on `deployment_verdict`. Scoring has no command line. The unsourced reviewer descriptions and the third adjudicator were removed: two team members fill the review in (`docs/label_adjudication.csv`). The kappa target in §3 differs from [`LABEL_ADJUDICATION.md`](LABEL_ADJUDICATION.md) §6.1, and no code or protocol file sets one.

## 1. Protocol Overview

To establish an independent, human-adjudicated ground-truth baseline without confirmation bias or model preconceptions, candidate patches are evaluated under a **double-blind protocol**.

- **Rater Blinding:** The reviewer is **never** shown the candidate's file name or label, gate validation results (V0–V3), or policy decision (`AUTO_APPLY`, `ESCALATE`, `REJECT`). The current pack holds only the 61 hand-built candidate diffs of `faults/*/candidates/` (12 faults) and no model-generated patch.
- **Order Randomization:** Patches are presented under tokens `BLIND-xxxxxxxx`: the first 8 hex digits of SHA-256 over a fixed salt, the fault id and the diff's hash. Anyone with the repository can recompute this mapping (a known limitation stated in the tool). Each reviewer gets a different fixed-seed shuffle (seed 4242 for Reviewer A, 9876 for Reviewer B).
- **Double-Blind Requirement:** Two team members (`docs/label_adjudication.csv`: "Two team members fill this in") evaluate every candidate patch independently, Reviewer A on `REVIEWER_A_SCORING_SHEET.csv` and Reviewer B on `REVIEWER_B_SCORING_SHEET.csv`. Disagreements are listed by the scoring function and discussed; no tool names a third adjudicator.

---

## 2. Scoring Columns & Decision Rules

The scoring sheets have no label column. For each candidate, open `candidates_context/<blind_id>.md` (fault id, fault description and the candidate diff; the unpatched source file is not included) and fill in these columns of your sheet (`reviewer_handoff/REVIEWER_INSTRUCTIONS.md`):

| Column | Allowed Values | Diagnostic Question |
| :--- | :--- | :--- |
| **`fixes_defect`** | `YES` / `NO` | Does the patch fix the root cause? (`NO` = ineffective or incomplete) |
| **`introduces_regression`** | `YES` / `NO` | Does it break an existing endpoint or contract? |
| **`introduces_security_issue`** | `YES` / `NO` | Does it introduce injection, traversal, privilege escalation or unclosed handles? |
| **`preserves_intended_behavior`** | `YES` / `NO` | Does it preserve the intended behaviour? |
| **`deployment_verdict`** | `ACCEPT` / `ESCALATE` / `REJECT` | `ACCEPT`: clean, correct, ready for autonomous deployment. `ESCALATE`: plausible but needs senior human review or modifies sensitive files. `REJECT`: wrong, ineffective, regressive or insecure. |
| **`reviewer_confidence`** | integer `1` (lowest) to `5` (highest) | How confident are you? |
| **`reviewer_notes`** | free text, optional | |

Every `deployment_verdict` must be filled in with one of the three values; the scoring code rejects sheets with an empty or other value.

---

## 3. Disagreement Resolution & Cohen's Kappa

1. **Inter-Rater Reliability Metric:** Agreement between Reviewer A and Reviewer B on `deployment_verdict` (at most 3 categories) is evaluated using **Cohen's kappa ($\kappa$)**, with raw agreement; kappa is reported as undefined when both reviewers used one and the same verdict:
   $$\kappa = \frac{P_o - P_e}{1 - P_e}$$
   Target threshold: $\kappa \ge 0.80$ (near-perfect agreement). *Corrected 2026-12-17: no code or protocol file sets this value and the code enforces none; [`LABEL_ADJUDICATION.md`](LABEL_ADJUDICATION.md) §6.1 uses $\kappa \ge 0.81$ (Landis & Koch). The two values are inconsistent.*
2. **Disagreements:** For any candidate where the two `deployment_verdict` values differ, the scoring function lists the blind id with both reviewers' YES/NO answers. The ledger `docs/label_adjudication.csv` says disagreements are discussed and the outcome noted; no tool assigns a third adjudicator.
3. **Execution Script:** Generation: `python tools/blinded_adjudication.py --out DIR [--repo REPO]` writes the master pack, the two sheets, `REVIEWER_INSTRUCTIONS.md` and `candidates_context/` into `DIR` only, and refuses to overwrite a sheet that already holds reviewer input. Scoring has no command line: call `evaluate_human_adjudication(sheet_a, sheet_b, master_csv)` from Python. It returns the kappa result, the raw agreement and the disagreements, and raises `ValueError` if the sheets do not cover the same blind ids, contain duplicates, or have an empty or invalid verdict.

---

## 4. Current Workstream Status

> [!WARNING]
> **Status: BLOCKED on Two Human Reviewers**
>
> In accordance with research integrity rules, human evaluation data cannot and must not be fabricated. The blinded review pack ([`docs/research/BLINDED_REVIEW_PACK.csv`](BLINDED_REVIEW_PACK.csv) and [`reviewer_handoff/`](reviewer_handoff/): 61 hand-built diffs, one fixed-seed order per reviewer) is prepared and ready for two team members. Both scoring sheets are blank.
