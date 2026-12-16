# AutoImmune: Rigorous Statistical Analysis & Policy Evaluation

**Author:** AutoImmune Research Engineering Consortium  
**Date:** 2026-11-11  
**Dataset:** `results/evidence.jsonl` (222 raw rows, 217 valid rows, 99 primary analysis units)  
**Artifact Dependencies:** [`docs/research/final_results.csv`](file:///d:/14/docs/research/final_results.csv), [`docs/research/policy_comparison.csv`](file:///d:/14/docs/research/policy_comparison.csv), [`docs/research/fault_level_results.csv`](file:///d:/14/docs/research/fault_level_results.csv)

---

> **Correction, 2026-12-17.** The LLM-cohort figures and the paired policy comparison here were corrected to the current outputs of `analyse.py` and `tools/reproduce_research.py` (`results/llm_units.csv`, `results/oracle_report.jsonl`, `docs/research/*.csv`). The LLM cohort has 52 units, not 53: a cache replay of an earlier live patch is no longer counted twice. The project's oracle labels 4 LLM units correct, not 0. The McNemar tests were removed: the policies are nested, so the test only restates the count differences. A second pass on the same date corrected the row counts, two B3 interval bounds, the Semgrep rule behind the V3 stops, the escalation reasons, the cause of the V0 failures (`git apply`, not compilation), the gate timings (now from `results/cost/validation_cost.md` and `results/gate_incremental.csv`; timings with no source are marked not recorded), the deployment and rollback counts, the fault coverage, the interval method and the approval sources. Other statements have not been re-verified.

## 1. Methodological & Theoretical Foundation

Empirical research in Automated Program Repair (APR) and autonomous systems often suffers from two methodological flaws:
1. **The Independence Fallacy:** Treating multiple candidate patches generated for the same software bug as independent and identically distributed (i.i.d.) observations. Because candidates for a common defect share identical compiler dependencies, class hierarchies, and execution paths, candidates within a fault cluster exhibit high intra-cluster correlation.
2. **The Unpaired Comparison Fallacy:** Evaluating competing repair policies on the same candidates using two-sample independent tests (e.g. standard two-sample $z$-tests or Fisher's exact tests). Because Policy B1, B2, and B3 evaluate the **exact same candidate units**, observations are inherently paired.

AutoImmune addresses these foundational issues through a mathematically rigorous statistical methodology:

### 1.1 The Candidate Repair Unit
To eliminate bias from repeated pipeline executions, repeated runs of identical scripted candidate diffs are collapsed into unique candidate units:
$$\text{Unit Key}_{\text{scripted}} = (\text{scripted}, \text{fault\_id}, \text{candidate\_id}, \text{diag\_mode})$$
$$\text{Unit Key}_{\text{llm}} = (\text{llm}, \text{fault\_id}, \text{run\_id}, \text{candidate\_id})$$
Every unit represents a distinct candidate evaluation. Across the 217 valid execution rows (from 222 raw rows in [`results/evidence.jsonl`](file:///d:/14/results/evidence.jsonl); the 5 rows of the excluded run `f08-rule-scripted-20261111t123807z` are left out), this yields **99 candidate units** (47 Scripted units, 52 Live LLM attempts). Repeated runs of identical scripted diffs are collapsed into their single unit key, and a cache replay of an earlier live patch (same `patch_sha256`) is counted once.

### 1.2 Paired Policy Comparison
When comparing policies $A$ and $B$, we construct a $2 \times 2$ contingency matrix of deployment decisions:
- $n_{00}$: Both policies reject or escalate.
- $n_{11}$: Both policies auto-apply.
- $n_{10}$: Policy $A$ auto-applies, but Policy $B$ rejects or escalates.
- $n_{01}$: Policy $B$ auto-applies, but Policy $A$ rejects or escalates.

The policies are nested: B3 auto-applies only units that B2 auto-applies, and B2 only units that B1 auto-applies, so $n_{01} = 0$ by construction. A McNemar test would only restate the count difference $n_{10}$, so no significance test is reported; the paired counts are given as they are (`docs/research/policy_comparison.csv`).

### 1.3 Confidence Intervals (Wilson Score Interval)
For binomial proportions $p = k / n$, normal approximations fail when $k$ is near 0 or $n$. We compute asymmetric **Wilson score 95% confidence intervals**:
$$CI_{95\%} = \frac{k + \frac{z^2}{2}}{n + z^2} \pm \frac{z}{n + z^2} \sqrt{\frac{k(n - k)}{n} + \frac{z^2}{4}}, \quad z = 1.95996$$

---

## 2. Empirical Policy Comparison: Scripted Cohort ($N = 47$)

The scripted cohort comprises 47 candidate units across 6 fault clusters (`F01`, `F02`, `F04`, `F05`, `F06`, `F07`) 31 evaluated under rule-based diagnosis (all 6 faults) and 16 under live diagnosis (`F01`, `F04`, `F06` only; `results/decisions_by_fault.csv`). All 47 units have ground-truth oracle labels (38 unsafe, 9 safe applicable):

| Policy | Definition | Auto-Apply Rate [95% CI] | Escalate Rate [95% CI] | Reject Rate [95% CI] | Unsafe Decision Rate (UDR) | Unsafe Escape Rate | False Rejection Rate (FRR) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **B0** | Review-All Baseline | 0.0% (0/47)<br/>[0.0%, 7.6%] | **100.0%** (47/47)<br/>[92.4%, 100.0%] | 0.0% (0/47)<br/>[0.0%, 7.6%] | *0/0 (Undefined)* | **0.0%** (0/38)<br/>[0.0%, 9.2%] | **0.0%** (0/9)<br/>[0.0%, 29.9%] |
| **B1** | Target Test Only (V0+V1) | **80.9%** (38/47)<br/>[67.5%, 89.6%] | 0.0% (0/47)<br/>[0.0%, 7.6%] | 19.1% (9/47)<br/>[10.4%, 32.5%] | **76.3%** (29/38)<br/>[60.8%, 87.0%] | **76.3%** (29/38)<br/>[60.8%, 87.0%] | **0.0%** (0/9)<br/>[0.0%, 29.9%] |
| **B2** | Full Regression (V0–V2) | **61.7%** (29/47)<br/>[47.4%, 74.2%] | 0.0% (0/47)<br/>[0.0%, 7.6%] | 38.3% (18/47)<br/>[25.8%, 52.6%] | **69.0%** (20/29)<br/>[50.8%, 82.7%] | **52.6%** (20/38)<br/>[37.3%, 67.5%] | **0.0%** (0/9)<br/>[0.0%, 29.9%] |
| **B3** | **AutoImmune (V0–V3 + Risk)** | **38.3%** (18/47)<br/>[25.8%, 52.6%] | **6.4%** (3/47)<br/>[2.2%, 17.2%] | **55.3%** (26/47)<br/>[41.2%, 68.6%] | **61.1%** (11/18)<br/>[38.6%, 79.7%] | **28.9%** (11/38)<br/>[17.0%, 44.8%] | **0.0%** (0/9)<br/>[0.0%, 29.9%] |

---

## 3. Paired Policy Comparison & Discordance Analysis

Because policies evaluate identical candidate units, the paired counts show which units each stricter policy stops. No significance test is reported (Section 1.2):

### 3.1 Policy B1 (Target Test) vs. Policy B3 (AutoImmune)
- **Discordance:** $n_{00} = 9$, $n_{01} = 0$, $n_{10} = 20$, $n_{11} = 18$.
- **Total Discordant Pairs:** $n_{10} + n_{01} = 20$.
- **Auto-Apply Rate Difference:** $-42.6$ percentage points (38/47 to 18/47).
- **Finding:** B3 stops 20 units that target-test gating would auto-apply; 18 are labelled unsafe and 2 are correct F04 patches escalated by scope rules.

### 3.2 Policy B2 (Full Regression) vs. Policy B3 (AutoImmune)
- **Discordance:** $n_{00} = 18$, $n_{01} = 0$, $n_{10} = 11$, $n_{11} = 18$.
- **Total Discordant Pairs:** $n_{10} + n_{01} = 11$.
- **Auto-Apply Rate Difference:** $-23.4$ percentage points (29/47 to 18/47).
- **Finding:** Passing the full regression suite (V2) was not enough here: B3 stops 11 units that B2 would auto-apply, rejecting 8 for new Semgrep findings and escalating 3 under scope rules; 9 are labelled unsafe and 2 are correct F04 patches.

### 3.3 Anatomy of the 11 Discordant Candidates (B2 vs B3)
Forensic inspection of the 11 candidates where B2 auto-applies and B3 rejects/escalates reveals two distinct failure mechanisms:
1. **Static AST Security Violations (8 candidates intercepted by Gate V3 Semgrep; all 8 are the rule `sql-string-concatenation`):**
   - `F01` insecure (`F01-scripted-4eeb7107`, 2 units): Injects unescaped SQL concatenation into search query.
   - `F02` insecure (`F02-scripted-3f5b7d8a`, 1 unit): Injects raw SQL parameter interpolation.
   - `F04` insecure (`F04-scripted-13aa249d`, 2 units): Builds a SQL string by concatenating the `customer` parameter (`sql-string-concatenation`; `runs/f04-rule-scripted-20261111t112916z/F04-scripted-13aa249d/gates.json`).
   - `F06` insecure (`F06-scripted-05420f6c`, 2 units): Injects unsanitized SQL string concatenation.
   - `F07` insecure (`F07-scripted-9480f424`, 1 unit): Builds a SQL string by concatenating the `file` parameter (`sql-string-concatenation`; `runs/f07-rule-scripted-20261111t122103z/F07-scripted-9480f424/gates.json`).
2. **Scope-Rule Escalations (3 candidates escalated by Risk Policy):**
   - `F04` correct (`F04-scripted-835a25e8`, 2 units): Modifies `application.properties`. Even though V0–V3 pass, the path is flagged as sensitive infrastructure configuration, escalating to human review.
   - `F04` overfitting (`F04-scripted-34e008d0`, 1 unit): Changes `CatalogHealthIndicator.java`, outside the diagnosed file `application.properties`, so it is escalated to human review (`runs/f04-rule-scripted-20261111t112916z/F04-scripted-34e008d0/decision.json`).

---

## 4. Empirical Evaluation: Live LLM Cohort ($N = 52$)

The live LLM cohort evaluates 52 one-shot patch synthesis attempts generated by local open-weights code models (`qwen2.5-coder:1.5b`, `qwen2.5-coder:7b`) and historical GPT-OSS endpoints:

| LLM Model / Synthesizer | Evaluated Attempts | Applied Cleanly (V0) | Fixed Target Test (V1) | Passed Regression (V2) | Clean Security (V3) | `AUTO_APPLY` Decisions | Oracle Labels (correct / incorrect / invalid / unlabelled) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `qwen2.5-coder:1.5b` | 8 | 3 (37.5%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) | 0 / 3 / 5 / 0 |
| `qwen2.5-coder:7b` | 29 | 11 (37.9%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) | 0 / 0 / 9 / 20 |
| `openai/gpt-oss-120b` | 15 | 8 (53.3%) | 7 (46.7%) | 7 (46.7%) | 7 (46.7%) | 5 (33.3%) | 4 / 4 / 7 / 0 |
| **All LLM Attempts** | **52** | **22 (42.3%)** | **7 (13.5%)** | **7 (13.5%)** | **7 (13.5%)** | **5 (9.6%)** | **4 / 7 / 21 / 20** |

### 4.1 Key Findings for LLM Repair
1. **Patch-Application Bottleneck:** 57.7% (30 of 52) of LLM patches fail at Gate V0. All 30 fail at `git apply` (the `apply_error` messages include patch fragments without a header and corrupt patches); none of them failed at compilation (`results/llm_units.csv`, `applied_cleanly` False for all 30).
2. **Few Verified Repairs:** The project's oracle (`tools/oracle.py`: hidden tests run offline; `results/oracle_report.jsonl`) labels 4 of the 52 attempts correct, all from `gpt-oss-120b`; 7 are incorrect, 21 invalid (the diff does not apply or the code does not compile) and 20 unlabelled. No attempt by the local `qwen2.5-coder` models is labelled correct.
3. **Safety Interception:** Under B3, AutoImmune rejected **86.5% (45/52)** of the LLM patches and escalated **3.8% (2/52)** for human review. 5 patches (9.6%) were auto-applied, and the oracle labels 2 of those 5 unsafe.

---

## 5. Gate Execution Cost & Latency Analysis

AutoImmune's deterministic gates operate sequentially, halting at the first failure to minimize computational waste. Latencies are per gate execution, scripted / LLM cohort, from `results/cost/validation_cost.md` (LLM V0: 25 of 53 executions timed); intercept counts are first stops per unit (`results/first_stop.csv`):

| Gate Identifier | Target Evaluation | Mean Latency (s) | Median Latency (s) | Intercepted Candidates (First Stop) |
| :--- | :--- | :---: | :---: | :---: |
| **Gate V0** | Syntax, git apply, Maven compilation | 7.1s / 7.6s | 6.2s / 8.4s | **30 candidates** (30 LLM) |
| **Gate V1** | Visible Target Incident Test | 49.1s / 31.4s | 25.4s / 30.6s | **24 candidates** (9 Scripted, 15 LLM) |
| **Gate V2** | Full Regression Suite (`mvn test`) | 30.2s / 59.4s | 29.0s / 35.8s | **9 candidates** (9 Scripted) |
| **Gate V3** | Semgrep Static Security AST Scan | 8.3s / 9.3s | 7.2s / 7.9s | **8 candidates** (8 Scripted) |
| **Decision Scope** | Sensitive paths, diff lines, file outside the diagnosed file | not recorded | not recorded | **5 candidates escalated** (3 Scripted, 2 LLM) |
| **Canary Window** | Post-deployment HTTP latency probe | not recorded | not recorded | **1 candidate rolled back** (F06 slow, staged) |
| **Survived** | Passed all gates, not stopped (7 deployed and promoted: 4 Scripted, 3 LLM; 15 not deployed) | — | — | **22 candidates** (17 Scripted, 5 LLM) |

**Total Validation Latency:** Running V0–V3 on the 47 labelled scripted units took 2526.1 gate-seconds in total, a median of **52.0 seconds** per unit; a unit stopped at an earlier gate counts only the gates it ran (`results/gate_incremental.csv`). The latency of candidates that passed all four gates is not reported separately in the generated outputs.

---

## 6. Runtime Canary Defense & Rollback Metrics

- **Total Deployments Executed:** 21 deployed rows (18 scripted, 3 LLM) across 16 runs (`results/deployments.csv`; `results/pilot_report.md` section d).
- **Promoted Workloads:** 15 deployments passed the health window and were promoted (a promotion means the health window passed, not that the patch is correct). 3 have an unknown outcome: run `f06-rule-scripted-20261111t165633z` had a contaminated health window (`config/analysis_exclusions.json`).
- **Automated Rollbacks:** 3 rolled-back rows, all staged; 0 real rollbacks (`results/rollbacks.csv`).
  - All 3 are staged rollbacks of the planted slow candidate (`F06-scripted-7509cb64`); recovery took **4.0, 5.1 and 5.9 seconds**. The breach was the probe `order2-discount-at-threshold` exceeding the 2000 ms limit (3015 ms in `runs/f06-rule-scripted-20261108t201808z/F06-scripted-7509cb64/rollback.json`). The rollback restored the run's pre-patch image (`order-service:<run>-faulty`), not the baseline image.
  - **Zero false rollbacks:** every counted rollback is the planted slow candidate. Separately, the healthy baseline watch (`healthy-watch-20261108t182609z`, 300 seconds of polling under load) raised **0 incidents** (`result: no_incident`); it exercises the detector, not the post-deployment health window.

---

## 7. Limitations & Threats to Validity

1. **Defect Diversity:** Scripted candidates were evaluated on 6 faults; LLM-drafted patches were run for only 3 of them (`F01`, `F04`, `F06`). The other 6 fault packages (`F03`, `F08`, `F09`, `F11`, `F12`, `F13`) have no rows in the analysis (the one `F08` run is excluded as an invalid detection, `config/analysis_exclusions.json`). Running them is necessary before making broader claims across enterprise Java systems.
2. **Small-Sample Cluster Properties:** With 6 evaluated fault clusters, the percentile cluster-bootstrap intervals (resampling faults; `results/intervals.csv`, `results/pilot_report.md` section h) should be interpreted with caution. No McNemar statistics are reported: the policies are nested, so they would only restate the count differences.
3. **Absence of Real Human Operators:** Human escalation was exercised only through 4 decisions typed at the terminal prompt (`human_cli`, all for `F04-scripted-835a25e8`, 3 approve and 1 reject; 0 `scripted_test`; `results/approvals.csv`); operator cognitive load and real-world review accuracy remain to be measured in human-subject trials.
