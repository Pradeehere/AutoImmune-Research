# Table 5: Validation Gate Execution Latency & Overhead

> **Correction, 2026-12-17.** The gate timings were replaced with the generated per-execution figures in `results/cost/validation_cost.md` (executions, median, p95, mean) for each cohort; the earlier min/median/mean/max and total columns, and the Scope and Canary timings, had no generated source. The deployment and rollback counts were corrected to `results/deployments.csv` and `results/rollbacks.csv`.

Gate timing per execution in the Docker sandbox, from `results/cost/validation_cost.md` (all eligible executions; LLM V0 is timed for 25 of its 53 executions). First stops are per candidate unit (99 units):

| Gate | Validation Target | Tools & Runtime | Candidates Intercepted (First Stop) | Scripted Executions | Scripted Median / p95 / Mean (s) | LLM Executions | LLM Median / p95 / Mean (s) |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **V0** | Git Apply & Maven Compile | `git apply --check` + `mvn -o compile` | **30 candidates** (30 LLM) | 164 | **6.2** / 12.6 / 7.1 | 53 (25 timed) | **8.4** / 10.9 / 7.6 |
| **V1** | Incident Target Test | `mvn -o test -Dtest=<TargetTest>` | **24 candidates** (9 Scripted, 15 LLM) | 164 | **25.4** / 41.3 / 49.1 | 22 | **30.6** / 44.4 / 31.4 |
| **V2** | Full Regression Suite | `mvn -o test` (pre-existing suite) | **9 candidates** (9 Scripted) | 134 | **29.0** / 47.3 / 30.2 | 7 | **35.8** / 190.7 / 59.4 |
| **V3** | Semgrep AST Security Scan | `semgrep:1.100.0` (offline) | **8 candidates** (8 Scripted) | 103 | **7.2** / 15.6 / 8.3 | 7 | **7.9** / 14.7 / 9.3 |
| **Scope** | Scope & Path Rules | In-memory path allowlist & diff line check | **5 escalated** (3 Scripted, 2 LLM) | not recorded | not recorded | not recorded | not recorded |
| **Canary** | Post-Deploy SLA Probe | HTTP health probe over the health window | **1 unit rolled back** (F06 slow; 3 staged rollbacks) | not recorded | not recorded | not recorded | not recorded |
| **Full Pipeline Cascade** | Complete V0–V3 + Scope evaluation | Sequential V0–V3 + Risk Scope | **23 auto-applied**\* (18 Scripted, 5 LLM) | V0–V3 per labelled unit (`results/gate_incremental.csv`) | total 2526.1 s; median 52.0 s per unit | V0–V3 per labelled unit (`results/gate_incremental.csv`) | total 887.7 s |

\* *Decisions vs. Deployments:* Across all 99 candidate units, 23 patches received an `AUTO_APPLY` policy decision (18 Scripted, 5 LLM). Deployment was executed for 21 candidate rows (18 Scripted, 3 LLM) across 16 runs, including 3 escalated rows a human approved at the CLI: 15 promoted, 3 rolled back and 3 unknown (contaminated health window in run `f06-rule-scripted-20261111t165633z`) (`results/deployments.csv`). All 3 rollbacks are staged, all on `F06-scripted-7509cb64` (`slow.diff`), with recovery in 4.0, 5.1 and 5.9 s; there were 0 real rollbacks (`results/rollbacks.csv`).

**Key Finding:** The early gates (V0 apply and compile, median 6.2 s scripted and 8.4 s LLM per execution; V1 incident test, 25.4 s and 30.6 s) intercept 55% (54/99) of candidates before the full regression suite runs (V2, 29.0 s and 35.8 s), so that suite is not run for them.
