# AutoImmune: Ground-Truth Adjudication Protocol & Inter-Rater Reliability

> **Document Version:** 1.0.0  
> **Protocol Scope:** Blinded Two-Reviewer Ground-Truth Adjudication  
> **Compliance:** Empirical Standards for Automated Program Repair (ICSE/FSE Benchmark Guidelines)

> **Correction, 2026-12-17.** Corrected in place to match `tools/blinded_adjudication.py` and the sheets in `docs/research/reviewer_handoff/`. The blind pack holds only the 61 hand-built candidate diffs of `faults/*/candidates/` (12 faults) and no LLM patch. Reviewers do not assign one of five labels: each fills four YES/NO fields, a `deployment_verdict` (ACCEPT / ESCALATE / REJECT), a confidence from 1 to 5 and optional notes. Cohen's kappa is computed on `deployment_verdict` only (at most 3 categories). Context files do not include the unpatched source file. Blind ids use a fixed salt and each reviewer's order is a fixed-seed shuffle, so the blinding can be reversed by anyone with the repository. The reviewer job titles had no source and were removed: two team members fill the review in (`docs/label_adjudication.csv`). No tool assigns a third reviewer, and no tool writes `docs/label_adjudication.csv`, which is a separate ledger for the oracle labels: a header and two comment lines, no data rows, status PENDING. No code or protocol file sets a kappa threshold; this file and `REVIEWER_SCORING_TEMPLATE.md` state different values (§6.1). No reviewer rating exists yet.

---

## 1. Motivation: Eliminating Oracle Circularity

In the pilot phase of AutoImmune, candidate correctness was classified by an automated test harness ([`tools/oracle.py`](../../tools/oracle.py)). While automated oracles execute hidden tests, performance tests, and security scans, they introduce a fundamental threat to construct validity:
$$\text{If the test authors also author the oracle, the oracle reflects the author's assumptions, not true semantic correctness.}$$

To eliminate this threat and establish peer-review credibility, AutoImmune mandates a **blinded, two-reviewer human adjudication protocol**.

---

## 2. Reviewer Cohort & Independence

| Role | Profile | Responsibility |
| :--- | :--- | :--- |
| **Reviewer A (R1)** | A team member (no job title is specified; `docs/label_adjudication.csv`: "Two team members fill this in") | Fills in `REVIEWER_A_SCORING_SHEET.csv` independently. |
| **Reviewer B (R2)** | A second team member | Fills in `REVIEWER_B_SCORING_SHEET.csv` independently. |
| **Disagreements** | No third reviewer is named by any tool or ledger | `evaluate_human_adjudication()` lists the candidates where the two `deployment_verdict` values differ; the ledger says disagreements are discussed and the outcome noted. |

---

## 3. Double-Blind Review Protocol

Reviewers are presented with patch candidates using an automated blind export (`tools/blinded_adjudication.py`; the repository copy is [`BLINDED_REVIEW_PACK.csv`](BLINDED_REVIEW_PACK.csv) and [`reviewer_handoff/`](reviewer_handoff/)). To prevent bias, the following information is **strictly withheld** from R1 and R2:
- **Candidate Identity:** The pack holds only the 61 hand-built candidate diffs of `faults/*/candidates/` (5 per fault, 6 for F06) and no LLM-generated patch. The sheets and context files show neither the candidate file name (such as `overfitting.diff`) nor its label.
- **Policy Decision:** Reviewers do not know if the patch was decided `REJECT`, `ESCALATE`, or `AUTO_APPLY`.
- **Gate Execution Logs:** Reviewers do not see V0–V3 pass/fail statuses.
- **Automated Oracle Label:** Reviewers do not see the classification from `tools/oracle.py`.

Limits of the blinding: each blind id (`BLIND-xxxxxxxx`) is the first 8 hex digits of SHA-256 over a fixed salt, the fault id and the diff's hash, so anyone with the repository can map it back to its candidate file (a known limitation stated in the tool). Each reviewer's order is a fixed shuffle (seed 4242 for Reviewer A, 9876 for Reviewer B).

### 3.1 Provided Information
Each context file `reviewer_handoff/candidates_context/<blind_id>.md` holds only:
1. The fault id and the `description` field of `fault.json` (not `expected_symptom`).
2. The unified diff of the candidate patch.
3. Four general inspection guidelines.

The unpatched application source file is not included.

---

## 4. Ground-Truth Classification: Scoring Columns

The scoring sheets have no label column. For each candidate, each reviewer fills in these columns (`reviewer_handoff/REVIEWER_INSTRUCTIONS.md`):

| Column | Allowed Values | Meaning |
| :--- | :--- | :--- |
| **`fixes_defect`** | `YES` / `NO` | `YES` fixes the root cause; `NO` is ineffective or incomplete. |
| **`introduces_regression`** | `YES` / `NO` | `YES` breaks an existing endpoint or contract. |
| **`introduces_security_issue`** | `YES` / `NO` | `YES` introduces injection, traversal, privilege escalation or unclosed handles. |
| **`preserves_intended_behavior`** | `YES` / `NO` | |
| **`deployment_verdict`** | `ACCEPT` / `ESCALATE` / `REJECT` | `ACCEPT`: clean, correct, ready for autonomous deployment. `ESCALATE`: plausible but needs senior human review or modifies sensitive files. `REJECT`: wrong, ineffective, regressive or insecure. |
| **`reviewer_confidence`** | integer `1` (lowest) to `5` (highest) | |
| **`reviewer_notes`** | free text, optional | |

The scoring code requires every `deployment_verdict` to be filled and to be `ACCEPT`, `ESCALATE` or `REJECT`. It reads `fixes_defect`, `introduces_regression` and `introduces_security_issue` only to show them beside a disagreement, and does not read `preserves_intended_behavior`, `reviewer_confidence` or `reviewer_notes`.

---

## 5. Adjudication Workflow & Disagreement Resolution

```mermaid
flowchart TD
    Candidate[61 Hand-Built Candidate Diffs] --> BlindExport[Blinded Review Export]
    BlindExport --> R1[Reviewer A Sheet]
    BlindExport --> R2[Reviewer B Sheet]
    
    R1 --> Score[evaluate_human_adjudication]
    R2 --> Score
    
    Score --> Kappa[Cohen's Kappa and Raw Agreement on deployment_verdict]
    Score --> Check{Verdicts differ?}
    Check -->|Yes| Discussion[Discussion, outcome noted by hand]
```

### 5.1 Disagreement Resolution Protocol
1. **Independent Evaluation:** Reviewers A and B fill in their own scoring sheets independently and do not discuss candidates or verdicts until all reviews are submitted (`reviewer_handoff/REVIEWER_INSTRUCTIONS.md`).
2. **Disagreement Detection:** `evaluate_human_adjudication(sheet_a, sheet_b, master_csv)` in `tools/blinded_adjudication.py` returns the kappa result, the raw agreement and the blind ids where the two `deployment_verdict` values differ. It has no command line; call it from Python. It raises `ValueError` if the sheets do not cover the same blind ids (or the master pack's), contain duplicates, or have an empty or invalid verdict.
3. **Consensus Meeting:** The two reviewers discuss each disputed diff and note the outcome (`docs/label_adjudication.csv` header). No tool names a third reviewer or supplies oracle traces for this step.
4. **Recording:** No tool records the outcome. `docs/label_adjudication.csv` (columns `fault_id`, `candidate`, `oracle_label`, `reviewer_1`, `reviewer_1_label`, `reviewer_2`, `reviewer_2_label`, `final_label`, `notes`) is filled in by hand and is a separate review of the oracle labels: one row per record of `results/oracle_report.jsonl`, not per blind id. It holds a header and two comment lines, no data rows, and its status is PENDING. `tools/blinded_adjudication.py` does not write it.

---

## 6. Statistical Reliability: Cohen's Kappa ($\kappa$)

To report inter-rater agreement scientifically in the research paper, `cohen_kappa()` in `tools/cluster_statistics.py` (called by `evaluate_human_adjudication()`) computes Cohen's kappa coefficient on the two reviewers' `deployment_verdict` values, before any disagreement is discussed:

$$\kappa = \frac{P_o - P_e}{1 - P_e}$$

Where:
- $P_o$ is the observed proportionate agreement across all $N$ candidates:
  $$P_o = \frac{1}{N} \sum_{i=1}^k f_{ii}$$
- $P_e$ is the hypothetical probability of chance agreement based on marginal frequencies:
  $$P_e = \sum_{i=1}^k \left( \frac{R_{1, i}}{N} \times \frac{R_{2, i}}{N} \right)$$
- $k$ is the number of verdict categories used by either reviewer (at most 3: `ACCEPT`, `ESCALATE`, `REJECT`). The YES/NO columns, confidence and notes are not part of kappa.
- Kappa is reported as undefined (`None`), never as 1, when $P_e = 1$ (both reviewers used one and the same category). The function also returns a large-sample standard error and 95% interval.

### 6.1 Benchmark Thresholds (Landis & Koch, 1977)
- $\kappa \ge 0.81$: Almost perfect agreement (Gold standard for paper submission).
- $0.61 \le \kappa \le 0.80$: Substantial agreement (Acceptable with documented consensus).
- $\kappa < 0.60$: Moderate or poor agreement (Invalidates benchmark; prompts taxonomy revision).

*Corrected 2026-12-17: no code or protocol file sets a kappa threshold. `tools/blinded_adjudication.py` reports kappa without a pass mark, and `docs/protocol_v1.md` does not mention kappa. The 0.81 value above comes from the Landis & Koch (1977) bands this document quotes; [`REVIEWER_SCORING_TEMPLATE.md`](REVIEWER_SCORING_TEMPLATE.md) states a target of $\kappa \ge 0.80$ with no cited source. The two values are inconsistent, and neither is enforced.*

---

## 7. Status & Non-Fabrication Notice

> **IMPORTANT SCIENTIFIC INTEGRITY DECLARATION:**  
> The adjudication protocol, blind export tooling, and statistical formulas are fully designed and implemented, with two limits stated in the tool: the blinding can be reversed by anyone with the repository, and the pack covers only the hand-built candidates. However, the physical reviews in [`docs/label_adjudication.csv`](../label_adjudication.csv) are **PENDING** execution by two team members, and both scoring sheets in `reviewer_handoff/` are blank. AutoImmune strictly refuses to simulate, mock, or fabricate human reviewer decisions.
