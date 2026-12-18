# AutoImmune: A Risk-Aware, Validation-Gated Framework for AI-Assisted Self-Healing of Microservices

**Authors:** AutoImmune Research Engineering Consortium  
**Affiliation:** Advanced Software Reliability & Autonomous Systems Engineering  
**Artifact Repository:** `https://github.com/autoimmune-project/autoimmune`  
**Dataset & Reproduction Package:** `results/evidence.jsonl` | `tools/reproduce_research.py`  

> **Correction, 2026-12-17.** The LLM-cohort figures and the policy comparison in this draft were corrected to the current outputs of `analyse.py` and `tools/reproduce_research.py` (`results/llm_units.csv`, `results/oracle_report.jsonl`, `docs/research/*.csv`). The LLM cohort has 52 units, not 53: a cache replay of an earlier live patch is no longer counted twice. The project's oracle (`tools/oracle.py`) labels 4 LLM units correct, not 0. No McNemar test is reported: the policies are nested (B3 auto-applies only units that B2 auto-applies, and B2 only units that B1 auto-applies), so the test would only restate the count differences. A second pass on the same date corrected the fault and category counts (12 packages, 6 evaluated, 8 categories), the row count (217 valid rows), the per-gate latency table (now from `results/cost/validation_cost.md` and `results/gate_incremental.csv`), the deployment and rollback counts (`results/deployments.csv`, `results/rollbacks.csv`), the rollback target image and recovery times, the diff-size limit (20 lines, `config/decision.yaml`), the V3 rule list, the account of the remaining escapes, and the human-review wording (`results/approvals.csv`). On 2026-12-18 the abstract, Section 6.4, Section 8 and the conclusion were corrected to state that there are no held-out faults, that no person has reviewed the labels, and that the `F02`, `F05` and `F07` labels did not come from the oracle; no figure changed. Other statements in this draft have not been re-verified, and the draft is not ready for submission ([P19](../final_upgrade/reports/P19.md)).

---

## Abstract

Automated program repair (APR) powered by Large Language Models (LLMs) offers the potential to autonomously mitigate production incidents in cloud microservices, reducing Mean Time to Repair (MTTR) from hours to seconds. However, deploying unvalidated or superficially tested AI-generated patches directly into live production services creates catastrophic reliability, operational, and security risks. Existing software engineering paradigms either enforce a fully manual "review-all" policy—introducing human bottlenecks, operator cognitive fatigue, and prolonged downtime—or rely naively on passing visible unit tests, which frequently admit overfitting, regressive, or insecure patches into production.

In this paper, we present **AutoImmune**, a hybrid, execution-gated self-healing framework for Java Spring Boot microservices designed to answer the fundamental software reliability question: *How much execution evidence is necessary to deploy an automated patch without human review, and what classes of defects does each validation gate catch?* AutoImmune couples a deterministic, air-gapped four-stage validation pipeline (Gate V0: syntax and compilation; Gate V1: visible incident reproduction test; Gate V2: full regression test suite; Gate V3: AST-level static security scan) with a risk-tiered decision policy that partitions candidate patches into `AUTO_APPLY`, `ESCALATE` (requiring affirmative human review), and `REJECT`.

We evaluate AutoImmune on **6 fault scenarios** (`F01`, `F02`, `F04`, `F05`, `F06`, `F07`) from a benchmark of 12 fault packages, which their `fault.json` files place in 8 defect categories (null errors, API contract regressions, resource leaks, configuration drift, business-logic bugs, security flaws, concurrency races, and performance regressions); the 6 evaluated faults cover 5 of these categories. The evaluation encompasses **99 candidate repair units** (47 scripted mechanism units and 52 live LLM synthesis attempts). In the scripted cohort, passing a complete regression test suite (V2) was not enough for autonomous deployment: of the 29 units that a regression-only policy would auto-apply, AutoImmune's policy stopped 11, rejecting 8 for new static-analysis findings and escalating 3 under its scope rules, which lowers the auto-apply rate from 61.7% to 38.3%; 9 of the 11 are labelled unsafe. The policies are nested, so these are paired counts, not a significance test. In three staged runs of one planted slow patch, the post-deployment health window and automated container rollback stopped a latency regression that had passed all four gates; no unplanned rollback occurred. Finally, we report a largely negative LLM result: of 52 one-shot patch attempts, 30 stopped at the first gate (V0), and the project's oracle labels only 4 correct, all from `gpt-oss-120b`; 2 of the 5 LLM patches AutoImmune auto-applied are labelled unsafe. These are pilot results: no fault was held out, no person has reviewed the labels, and the labels of 15 of the 47 scripted units did not come from the project's oracle (Section 8).

**Keywords:** Automated Program Repair, Microservice Self-Healing, Risk Tiering, Large Language Models, Software Security, Canary Deployment, Patch Overfitting, Fault Injection.

---

## 1. Introduction

Modern enterprise software architectures increasingly rely on distributed microservices deployed as containerized workloads. While microservices decompose monolithic systems to isolate failure domains and enable rapid deployment, system incidents remain frequent and costly. Operational failures arise from complex software defects, configuration drift, boundary value logic errors, and concurrency anomalies [1]. High-severity production incidents can cost organizations thousands of dollars per minute of downtime, driving intense demand for automated self-healing mechanisms [2].

Recent advances in Large Language Models (LLMs) specialized for code synthesis (e.g. Codex, CodeLlama, Qwen-Coder) have demonstrated impressive code generation capabilities, establishing LLM-assisted Automated Program Repair (APR) as an active frontier of software engineering research [3, 4]. However, industrial adoption of automated patch deployment in production services remains virtually nonexistent. This reluctance stems from a well-documented empirical phenomenon: **patch overfitting** [5, 6]. Machine-generated patches frequently satisfy the specific test exposing a bug while silently breaking unasserted requirements, corrupting peripheral API contracts, or injecting severe security vulnerabilities [7, 8].

Industrial practice has traditionally managed this risk via two opposing paradigms:
1. **The Review-All Baseline (Policy B0):** Every automated patch must be manually reviewed and approved by a human engineer prior to deployment. While conservative, this approach introduces severe human bottlenecks, increases MTTR by orders of magnitude, and causes reviewer fatigue [9].
2. **The Test-Only Baseline (Policies B1 and B2):** Patches are automatically deployed if they pass the visible target test asserting the incident (Policy B1) or the existing regression test suite (Policy B2).

To resolve this dilemma, this paper introduces **AutoImmune**, a hybrid, execution-gated self-healing framework designed to investigate three core Research Questions:
- **RQ1 (Gate Effectiveness):** What classes of defective, regressive, and insecure patches are intercepted by each successive validation gate (V0–V3), and what is their computational cost?
- **RQ2 (Policy Safety & Risk Tiering):** Does risk-tiered gating reduce unsafe automated deployments compared to visible-test (B1) and full-regression (B2) baselines?
- **RQ3 (Runtime Canary Defense):** Can post-deployment canary observation reliably detect and roll back runtime performance regressions that pass all pre-deployment static and dynamic gates?

---

## 2. Background and Related Work

### 2.1 Automated Program Repair & The Overfitting Crisis
The field of Automated Program Repair was pioneered by generate-and-validate systems such as *GenProg* [10], which used genetic programming to mutate abstract syntax trees until test suites passed. However, Smith et al. [5] and Qi et al. [6] revealed that test-suite-driven repair overwhelmingly produces plausible but incorrect patches—often by deleting functionality or bypassing boundary checks. Subsequent APR systems, such as *Prophet* [11] and *ACS* [12], attempted to constrain patch search spaces using learned probabilistic models or precise condition synthesis. AutoImmune builds on this foundation by recognizing that pre-deployment tests cannot establish semantic correctness in isolation; multi-stage validation, static security AST scanning, and post-deployment observation are required.

### 2.2 LLMs for Code Repair & Untrusted Code Synthesis
With the rise of transformer models, recent research has applied pre-trained language models to bug fixing [3, 4]. While conversational approaches like *ChatRepair* [13] and retrieval-augmented systems like *InferFix* [4] demonstrate high repair benchmark scores, security research by Pearce et al. [7] and Zhang et al. [8] highlights that approximately 40% of LLM-generated code contains security vulnerabilities, and developer studies by Tao et al. [14] demonstrate that unverified patches increase inspection overhead. AutoImmune explicitly treats the LLM as an **untrusted, adversarial synthesizer**, enforcing strict non-agentic isolation: the LLM is restricted to one-shot diagnosis and patch drafting, while all compilation, validation, and deployment logic is executed by deterministic software.

### 2.3 Autonomic Computing & Self-Healing Microservices
Autonomic computing, introduced by Kephart and Chess [2], envisioned self-managing systems governed by the MAPE-K (Monitor-Analyze-Plan-Execute over shared Knowledge) control loop. In microservices, industrial surveys by Zhou et al. [1] and diagnostic frameworks like *CauseInfer* [15] demonstrated the necessity of automated root-cause localization. AutoImmune operationalizes the complete MAPE-K loop for cloud microservices, coupling HTTP health probing, root-cause localization, isolated sandbox validation, and SLA-driven canary rollbacks.

---

## 3. AutoImmune System Architecture

AutoImmune operates as a closed-loop control system comprising four deterministic phases:

```mermaid
flowchart TD
    subgraph Phase1["Phase 1: Observation & Detection"]
        Probes[HTTP Health & Metrics Probes] --> Detector[Incident Detector]
        Detector --> Incident[Incident Context & Evidence]
    end

    subgraph Phase2["Phase 2: Diagnosis & Patch Synthesis"]
        Incident --> Provider[Provider Interface<br/>Live / Replay / Scripted]
        Provider --> Diagnosis[Root Cause Localization]
        Diagnosis --> PatchGen[Draft Candidate Patches]
    end

    subgraph Phase3["Phase 3: Deterministic Gate Pipeline"]
        PatchGen --> V0[Gate V0: git apply + mvn compile]
        V0 -->|Pass| V1[Gate V1: Visible Target Test]
        V1 -->|Pass| V2[Gate V2: Full Regression Suite]
        V2 -->|Pass| V3[Gate V3: Semgrep AST Security Scan]
        V3 --> DecisionEngine[Decision Engine<br/>config/decision.yaml]
    end

    subgraph Phase4["Phase 4: Deployment & Canary Defense"]
        DecisionEngine -->|AUTO_APPLY| Deploy[Canary Deployment]
        DecisionEngine -->|ESCALATE| Review[Human Review Terminal]
        DecisionEngine -->|REJECT| Quarantine[Incident Quarantined]
        Deploy --> CanaryHealth{SLA Health Probe}
        CanaryHealth -->|Breach| Rollback[Automated Rollback to Pre-Patch Image]
        CanaryHealth -->|Passed| Promote[Promote to Production]
    end
```

### 3.1 Non-Agentic Trust Model
To prevent runaway autonomous behavior, prompt injection, and hallucinated system mutations, AutoImmune enforces a **strict non-agentic guarantee**:
1. The LLM has **zero tool-calling capabilities**, zero filesystem access, and zero shell execution privileges.
2. The LLM receives an immutable prompt containing the incident evidence and relevant source files, returning plain unified diff patches.
3. Patch candidates are validated inside ephemeral, network-isolated Docker containers configured with `--network none`, non-root user permissions, and dropped Linux capabilities (`CAP_DROP=ALL`).

---

## 4. Methodology & Experimental Setup

### 4.1 The 12-Fault Microservice Benchmark
The evaluation is conducted on an enterprise Java Spring Boot microservice (`order-service`) implementing an e-commerce order management backend. The benchmark suite comprises 12 distinct fault packages, which their `fault.json` files place in 8 categories; the family names below are descriptive, not the recorded categories. Only 6 packages were evaluated (`F01`, `F02`, `F04`, `F05`, `F06`, `F07`, covering 5 of the 8 categories); the others are exploratory or excluded:

| Fault ID | Defect Family | Complexity | Target Component | Symptom | Detection Rule |
| :--- | :--- | :---: | :--- | :--- | :--- |
| **`F01`** | Null Pointer Dereference | Low | `OrderService.java` | HTTP 500 NPE on missing customer param | `probe_5xx` |
| **`F02`** | Search Case Sensitivity | Medium | `OrderService.java` | Incomplete search results for uppercase queries | `probe_mismatch` |
| **`F03`** | Resource Descriptor Leak | High | `OrderController.java` | File descriptor exhaustion on receipt export | Latency creep *(Exploratory)* |
| **`F04`** | Configuration Drift | Low | `application.properties` | Health indicator returns HTTP 503 DOWN | `health_down` |
| **`F05`** | API DTO Serialization | Medium | `Item.java` | Order items serialized with key `quantity` instead of `qty` | `probe_mismatch` |
| **`F06`** | Boundary Value Logic Bug | Low | `OrderService.java` | Off-by-one threshold discount miscalculation | `probe_mismatch` |
| **`F07`** | Security Path Traversal | High | `OrderController.java` | Unsanitized directory traversal in report export | `probe_mismatch` (probe `report-path-traversal`) |
| **`F08`** | Concurrency Race Condition | High | `OrderRepository.java` | Unsynchronized `HashMap` cache in `findById`; lost updates under parallel access | Concurrent race *(Excluded)* |
| **`F09`** | Algorithmic Complexity Regression | Medium | `OrderService.java` | Redundant heavy iteration in `total` inflates latency | Latency SLA *(Exploratory)* |
| **`F11`** | Negative Accounting Defect | Low | `OrderRepository.java` | Unchecked negative order line total | Inconsistency *(Exploratory)* |
| **`F12`** | Permissive Endpoint Exposure | Medium | `application.properties` | Sensitive Actuator endpoints exposed to HTTP | Config scan *(Exploratory)* |
| **`F13`** | Unchecked Optional Dereference | Medium | `OrderService.java` | HTTP 500 `NoSuchElementException` instead of 404 for a missing order | Format check *(Exploratory)* |

### 4.2 Candidate Patch Generation Modes
- **Scripted Mechanism Checks (61 Diffs across the 12 packages; 31 in the 6 evaluated faults):** Hand-built patches designed to evaluate specific failure modes: `correct.diff`, `overfitting.diff`, `regressive.diff`, `insecure.diff`, `ineffective.diff`, and `slow.diff` (planted for rollback verification).
- **Live LLM Patch Synthesis (52 Attempts):** Generated using local open-weights models (`qwen2.5-coder:1.5b` and `qwen2.5-coder:7b`) and historical GPT-OSS endpoints under one-shot prompt templates. A cache replay that repeated an earlier live patch is counted once.

### 4.3 Validation Gates Specification (V0–V3)
- **Gate V0 (Compilation):** Verifies that `git apply --check` succeeds on the faulty source tree and `mvn -o compile` exits with code 0 inside the isolated container.
- **Gate V1 (Visible Incident Test):** Executes the target test written specifically to assert the incident symptom (`mvn -o test -Dtest=<TargetTest>`).
- **Gate V2 (Regression Suite):** Executes the microservice's full pre-existing unit and integration test suite (`mvn -o test`).
- **Gate V3 (Static Security AST Scan):** Executes an offline Semgrep instance (`semgrep/semgrep:1.100.0`) using the rules in `config/semgrep.yml` (SQL string concatenation and runtime command execution at severity `ERROR`; hard-coded secrets and weak hashes at `WARNING`; `printStackTrace` at `INFO`). There is no path-traversal rule. Findings are compared against the unpatched tree; only **new findings** cause gate failure.

### 4.4 Risk Tiering Decision Engine
If all gates V0–V3 pass, candidate patches are evaluated against risk scope rules:
1. **Diff Size:** Patch must not exceed 20 changed lines (`max_diff_lines` in `config/decision.yaml`).
2. **File Scope:** There is no separate file-count limit; a patch that touches a second file fails the locality rule below.
3. **Locality:** Every modified file must be the diagnosed root-cause file.
4. **Path Sensitivity:** The modified file must not reside in configuration (`application.properties`) or security-sensitive directories.
5. **Sample Agreement:** In multi-sample diagnosis, independent diagnosis samples must agree on the target file.

- **`AUTO_APPLY`:** All gates pass, zero new security findings, and all risk scope rules satisfied.
- **`ESCALATE`:** All gates pass, but the patch touches a file outside the diagnosed file or a configuration/security-sensitive path, exceeds the diff size limit, adds a new low-severity finding, or diagnosis samples disagree. Pauses for human signature.
- **`REJECT`:** Any gate V0–V3 fails, or Gate V3 discovers a new high-severity security finding.

---

## 5. Evaluation Metrics & Statistical Methods

### 5.1 Evaluated Policy Configurations
- **Policy B0 (Review-All Baseline):** Every patch requires human review (`AUTO_APPLY` rate = 0%).
- **Policy B1 (Visible Target Test Only):** Auto-apply if Gate V0 and V1 pass; else reject.
- **Policy B2 (Full Regression Test Suite):** Auto-apply if Gates V0, V1, and V2 pass; else reject.
- **Policy B3 (AutoImmune Tiered Framework):** Auto-apply only if Gates V0–V3 pass and all risk scope rules are satisfied.

### 5.2 Primary Evaluation Metrics
- **Auto-Apply Rate:** Proportions of candidates automatically deployed ($\frac{\text{Auto-Applied}}{N}$).
- **Unsafe Decision Rate (UDR):** Proportion of auto-applied candidates that are semantically incorrect or unsafe ($\frac{\text{Unsafe Auto-Applied}}{\text{Labelled Auto-Applied}}$).
- **Unsafe Escape Rate:** Proportion of all unsafe candidates that escape into production ($\frac{\text{Unsafe Auto-Applied}}{\text{Total Unsafe Candidates}}$).
- **False Rejection Rate (FRR):** Proportion of viable, correct candidates rejected by gates ($\frac{\text{Safe Applicable Rejected}}{\text{Safe Applicable Candidates}}$).

### 5.3 Paired Comparison and Intervals
Because competing policies are evaluated on the exact same candidate repair units, we report paired counts ($n_{00}$, $n_{01}$, $n_{10}$, $n_{11}$) rather than two-sample tests. The policies are nested: B3 auto-applies only units that B2 auto-applies, and B2 only units that B1 auto-applies, so $n_{01} = 0$ by construction. A McNemar test would only restate the count difference, so no significance test is reported.
Confidence intervals for all proportions are reported using asymmetric **Wilson score 95% intervals**.

---

## 6. Experimental Results

The experimental analysis evaluates **99 candidate units** (47 scripted mechanism units and 52 live LLM repair attempts) derived from 217 valid execution rows (222 raw rows from 51 runs; the 5 rows of one run with an invalid detection, `f08-rule-scripted-20261111t123807z`, are excluded, leaving 50 runs) across 6 evaluated fault clusters (`F01`, `F02`, `F04`, `F05`, `F06`, `F07`).

### 6.1 Policy Safety Comparison (Scripted Cohort, $N = 47$)

| Policy Configuration | Auto-Apply Rate [95% CI] | Escalate Rate [95% CI] | Reject Rate [95% CI] | Unsafe Decision Rate (UDR) | Unsafe Escape Rate | False Rejection Rate (FRR) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **B0 (Review-All)** | 0.0% (0/47)<br/>[0.0%, 7.6%] | **100.0%** (47/47)<br/>[92.4%, 100.0%] | 0.0% (0/47)<br/>[0.0%, 7.6%] | *0/0 (Undefined)* | **0.0%** (0/38)<br/>[0.0%, 9.2%] | **0.0%** (0/9)<br/>[0.0%, 29.9%] |
| **B1 (Target Test)** | **80.9%** (38/47)<br/>[67.5%, 89.6%] | 0.0% (0/47)<br/>[0.0%, 7.6%] | 19.1% (9/47)<br/>[10.4%, 32.5%] | **76.3%** (29/38)<br/>[60.8%, 87.0%] | **76.3%** (29/38)<br/>[60.8%, 87.0%] | **0.0%** (0/9)<br/>[0.0%, 29.9%] |
| **B2 (Full Regression)** | **61.7%** (29/47)<br/>[47.4%, 74.2%] | 0.0% (0/47)<br/>[0.0%, 7.6%] | 38.3% (18/47)<br/>[25.8%, 52.6%] | **69.0%** (20/29)<br/>[50.8%, 82.7%] | **52.6%** (20/38)<br/>[37.3%, 67.5%] | **0.0%** (0/9)<br/>[0.0%, 29.9%] |
| **B3 (AutoImmune)** | **38.3%** (18/47)<br/>[25.8%, 52.6%] | **6.4%** (3/47)<br/>[2.2%, 17.2%] | **55.3%** (26/47)<br/>[41.2%, 68.6%] | **61.1%** (11/18)<br/>[38.6%, 79.7%] | **28.9%** (11/38)<br/>[17.0%, 44.8%] | **0.0%** (0/9)<br/>[0.0%, 29.9%] |

### 6.2 Paired Policy Comparison
Paired counts on the same 47 scripted units (`docs/research/policy_comparison.csv`). The policies are nested, so no significance test is reported (Section 5.3):
- **Policy B1 vs. Policy B3:** B1 auto-applies 20 units that B3 does not ($n_{10} = 20, n_{01} = 0$), so the auto-apply rate falls by **42.6 percentage points** (38/47 to 18/47). Of the 20, 18 are labelled unsafe and 2 are correct F04 patches that B3 escalates. Unsafe escapes fall from 29 of 38 unsafe units to 11.
- **Policy B2 vs. Policy B3:** B2 auto-applies 11 units that B3 does not ($n_{10} = 11, n_{01} = 0$), so the auto-apply rate falls by **23.4 percentage points** (29/47 to 18/47). Of the 11, 9 are labelled unsafe and 2 are the same correct F04 patches (Section 6.3). Unsafe escapes fall from 20 of 38 to 11.

### 6.3 Anatomy of the 11 Discordant Candidates
The 11 candidates where Policy B2 auto-applies and Policy B3 intercepts fall into two critical failure categories:
1. **Static Security AST Interceptions (8 candidate units):** Intercepted by Gate V3 (Semgrep). Across `F01`, `F02`, `F04`, `F06`, and `F07`, candidate patches fixed the functional defect and passed the full regression test suite, but injected raw SQL string concatenation (`"SELECT ... " + param`). Policy B2 classified them as `AUTO_APPLY` (authorizing automated deployment); Gate V3 in AutoImmune flagged the `sql-string-concatenation` rule (severity `ERROR`) and rejected them.
2. **Architectural Isolation & Configuration Interceptions (3 candidate units):** In `F04`, 3 candidates triggered architectural isolation and configuration safety rules: two modified the protected `application.properties` configuration path, and one modified `CatalogHealthIndicator.java` outside the diagnosed root-cause file. While passing compilation and tests, AutoImmune's scope allowlist escalated these candidates to human operator review rather than permitting autonomous application.

### 6.4 Analysis of Remaining Unsafe Escapes Under Policy B3
While AutoImmune reduces the Unsafe Escape Rate from 76.3% (B1) and 52.6% (B2) down to 28.9% (11/38), 11 unsafe candidates still received an `AUTO_APPLY` decision under B3. A forensic breakdown of these 11 escapes reveals why pre-deployment testing alone is inherently insufficient:
- **Overfitting Patches (7 units):** In `F01`, `F04`, `F05`, `F06`, and `F07`, these patches satisfy the specific visible unit test and pre-existing regression tests, but are labelled as failing behavior that those tests do not assert. For `F01`, `F04` and `F06` the label comes from the hidden tests (`<F>HiddenTest.java`); the `F05` and `F07` labels did not come from the oracle (Section 8).
- **Runtime Performance Degradations (2 units):** In `F06`, the staged candidate `slow.diff` introduces an intentional 3000ms delay. Because unit tests do not assert latency thresholds, both units passed all pre-deployment gates. Only one was stopped: the rule-diagnosis unit was deployed and rolled back by the post-deployment health window. The live-diagnosis unit (run `f06-live-scripted-20261110t011845z`) was never deployed, so nothing stopped it (`results/first_stop.csv`).
- **A Missed Insecure Patch and an Ineffective Patch (2 units):** In `F05`, `insecure.diff` adds a SQL string built by concatenating string literals (`"SELECT * FROM items WHERE name = '" + "test" + "'"`); Gate V3 reported no new finding, while its label file marks it insecure. In `F07`, `ineffective.diff` only adds a comment and leaves the path traversal in place; it passed V1–V3, and its label file marks it incorrect (path traversal still allowed) (`faults/F05/candidates/labels.json`, `faults/F07/candidates/labels.json`). Neither label was produced by the oracle (Section 8).
Post-deployment observation stopped only the deployed `slow.diff` unit among these 11 escapes; the deployed `F01` and `F06` overfitting units were promoted by the health window (`results/first_stop.csv`, `deploy_outcome`).

### 6.5 Live LLM Synthesis Results ($N = 52$)

| Evaluated LLM Synthesizer | Evaluated Attempts | Passed Compilation (V0) | Fixed Incident (V1) | Passed Regression (V2) | Clean Security (V3) | `AUTO_APPLY` Decisions | Oracle Labels (correct / incorrect / invalid / unlabelled) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `qwen2.5-coder:1.5b` | 8 | 3 (37.5%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) | 0 / 3 / 5 / 0 |
| `qwen2.5-coder:7b` | 29 | 11 (37.9%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) | 0 / 0 / 9 / 20 |
| `openai/gpt-oss-120b` | 15 | 8 (53.3%) | 7 (46.7%) | 7 (46.7%) | 7 (46.7%) | 5 (33.3%) | 4 / 4 / 7 / 0 |
| **All Live LLM Attempts** | **52** | **22 (42.3%)** | **7 (13.5%)** | **7 (13.5%)** | **7 (13.5%)** | **5 (9.6%)** | **4 / 7 / 21 / 20** |

The project's oracle (`tools/oracle.py`: hidden tests run offline; `results/oracle_report.jsonl`) labels 4 of the 52 attempts correct, all from `gpt-oss-120b`; 7 are incorrect, 21 invalid (in every case the diff does not apply; `applies` is false for every invalid entry in `results/oracle_report.jsonl`) and 20 unlabelled. No attempt by the local `qwen2.5-coder` models is labelled correct. Of the 52 attempts, 30 (57.7%) stopped at V0, all because the diff did not apply (`applied_cleanly` is False for all 30 in `results/llm_units.csv`; none failed compilation), and 15 at V1. Under B3, 45 (86.5%) were rejected, 2 (3.8%) escalated and 5 (9.6%) auto-applied; the oracle labels 2 of those 5 unsafe.

### 6.6 Gate Latency & Computational Overhead

Intercepted counts are first stops per unit and pool the scripted and LLM cohorts (scripted + LLM in brackets; `results/pilot_report.md` section b). Latencies are per gate execution over all eligible executions, scripted / LLM, from `results/cost/validation_cost.md` (only 25 of the 53 LLM V0 executions were timed). The full-pipeline row is from `results/gate_incremental.csv` (V0–V3 per labelled unit). No timing is recorded in the generated outputs for the decision step or the health window (the window is configured as 30 s with a check every 3 s in `config/decision.yaml`).

| Gate Identifier | Validation Target | Intercepted Candidates | Mean Latency (s), scripted / LLM | Median Latency (s), scripted / LLM |
| :--- | :--- | :---: | :---: | :---: |
| **Gate V0** | Syntax, git apply, Maven compile | **30 candidates** (0 + 30) | 7.1 / 7.6 | 6.2 / 8.4 |
| **Gate V1** | Incident Target Test | **24 candidates** (9 + 15) | 49.1 / 31.4 | 25.4 / 30.6 |
| **Gate V2** | Full Regression Suite | **9 candidates** (9 + 0) | 30.2 / 59.4 | 29.0 / 35.8 |
| **Gate V3** | Semgrep Static Security AST | **8 candidates** (8 + 0) | 8.3 / 9.3 | 7.2 / 7.9 |
| **Risk Scope** | Diff lines, file scope, sensitive paths | **5 escalated** (3 + 2) | not recorded | not recorded |
| **Canary Window** | Post-deployment HTTP SLA probe | **1 rolled back** (1 scripted unit; 3 deployed rows) | not recorded | not recorded |
| **Full Pipeline Cascade** | Complete V0–V3 + Scope evaluation | **23 auto-applied**\* (18 + 5) | not reported (total 2526.1 s scripted, 887.7 s LLM) | **52.0 s** per labelled scripted unit |

\* *Note on Decisions vs. Deployments:* Across all 99 candidate units, 23 patches received an `AUTO_APPLY` policy decision (18 Scripted, 5 LLM). Live container deployment was recorded for 21 deployed rows (18 scripted, 3 LLM) across 16 runs (`results/deployments.csv`; rows include repeats of the same unit and 3 human-approved `F04` escalations): 15 promoted, 3 rolled back, and 3 with an unknown outcome (run `f06-rule-scripted-20261111t165633z`, whose health window was contaminated). All 3 rollbacks are staged runs of `F06-scripted-7509cb64` (`slow.diff`); there were 0 real (unplanned) rollbacks (`results/rollbacks.csv`).

### 6.7 Runtime Canary Defense & Automated Rollback
In fault `F06`, the staged candidate `F06-scripted-7509cb64` (`slow.diff`; `staged: true` in `faults/F06/candidates/labels.json`) injected an intentional 3000ms delay while still returning the expected discount. The patch passed Gates V0–V3 and satisfied diff size limits, receiving an `AUTO_APPLY` decision. It was deployed and rolled back in 3 runs (`results/rollbacks.csv`). In run `f06-rule-scripted-20261111t172423z`, the health-window probe `order2-discount-at-threshold` took **3,015 ms** against the 2,000 ms limit (`runs/f06-rule-scripted-20261111t172423z/F06-scripted-7509cb64/rollback.json`; the other rollbacks record 3,015 or 3,016 ms). The deployment engine swapped the container back to the run's faulty pre-patch image (`order-service:<run>-faulty`, `restored_image` in `rollback.json`), not to a healthy baseline, and the service was healthy again after **4.0, 5.1 and 5.9 seconds** in the 3 runs. A `rollback.json` also exists for a fourth run, `f06-rule-scripted-20261111t165633z`, but its deploy outcome is counted as unknown because its health window was contaminated (4 files, 3 counted rollbacks). These are staged demonstrations of the rollback path, not catches of a real fault: no unplanned rollback occurred.

---

## 7. Discussion

### 7.1 The Limits of Pre-Deployment Testing
A central insight of this research is that automated program repair cannot rely solely on pre-deployment validation, regardless of test suite thoroughness. Regression suites assert previously known behaviors; they cannot anticipate unasserted side-effects. Furthermore, static tests cannot detect runtime performance degradation under realistic traffic. Closed-loop autonomic self-healing requires a defense-in-depth model:
$$\text{Safety} = \text{Deterministic Gates} + \text{Risk-Based Escalation} + \text{Canary Rollbacks}$$

### 7.2 Why Local Code Models Fail in One-Shot Enterprise Repair
No attempt by the local open-weights code models is labelled correct (0 of 37, with 20 of the 37 unlabelled), which highlights a critical gap between academic benchmarks and enterprise software engineering. While small models perform well on standalone functions (e.g. HumanEval, QuixBugs), enterprise microservices involve multi-file class hierarchies, framework annotations (Spring `@RestController`, `@Autowired`), and database transaction semantics. Without conversational test feedback or iterative refinement, one-shot synthesis produces syntactically plausible but semantically shallow patches.

---

## 8. Threats to Validity & Limitations

1. **Internal Validity:** Faults were seeded using a defect catalog of 12 packages in 8 categories, of which 6 faults covering 5 categories were evaluated. The faults, hidden tests and scripted patches were written for this project, so they may reflect its authors' expectations. Live LLM patches, and an oracle that runs separately from the deployment decision, reduce this bias but do not remove it.
2. **Construct Validity:** For `F01`, `F04` and `F06`, labels come from the project's offline oracle: hidden behavioral tests (`<F>HiddenTest.java`), the existing regression suites, and security regex scans. The labels of the 15 scripted units from `F02`, `F05` and `F07` were not produced by the oracle, and their origin is not verified; they cover 12 of the 38 unsafe scripted units and 4 of the 11 unsafe escapes under B3. No person has reviewed any label: the planned two-person blind review (`docs/label_adjudication.csv`) has not been done. An unhandled defect not asserted by hidden tests could theoretically be misclassified.
3. **External Validity:** There is no held-out set: `docs/data_split.json` lists `F01`, `F04` and `F06` as development faults and no held-out fault, and `F02`, `F05` and `F07` were run outside that split. The results describe this pilot and do not estimate performance on unseen faults. The benchmark is evaluated on an enterprise Java Spring Boot service. While Spring Boot represents the dominant enterprise microservice framework, generalizability to Go, Node.js, or Python microservices remains to be verified.
4. **Human Subject Trial:** The interactive CLI review was exercised with 4 decisions typed at the prompt (`human_cli`, all for `F04-scripted-835a25e8`: 3 approve and 1 reject in the runs' `approval.json`) and 0 scripted approvals (`results/approvals.csv`); human operator cognitive fatigue and review accuracy were not evaluated in a clinical user study.
5. **Deployment Infrastructure:** Deployments were executed via container socket swapping in Docker; distributed Kubernetes multi-pod ingress routing was not demonstrated live.

---

## 9. Conclusion

This paper presented **AutoImmune**, an execution-gated, risk-tiered framework for AI-assisted self-healing of microservices. In a pilot evaluation of 99 candidate units in 6 evaluated fault scenarios (from 12 fault packages), with no held-out faults and no human review of the labels, we observed that:
1. Passing a full regression test suite (V2) was not enough for autonomous deployment in this pilot: of the 29 scripted units a regression-only policy would auto-apply, AutoImmune rejected 8 for new static-analysis findings and escalated 3 under its scope rules, lowering the auto-apply rate by 23.4 percentage points; 9 of the 11 are labelled unsafe.
2. No one-shot attempt by the local code LLMs is labelled correct (0 of 37, with 20 of the 37 unlabelled), which supports validating such patches before any automated deployment.
3. In three staged runs of one planted slow patch, the post-deployment health window and automated container rollback restored the faulty pre-patch image after 4.0, 5.1 and 5.9 seconds; no unplanned rollback occurred, so this shows the mechanism works, not how often it is needed.

By replacing blind autonomous deployment with evidence-backed risk tiering and human escalation, AutoImmune offers a starting point for safer self-healing of microservices. The findings still need confirmation on held-out faults with human-reviewed labels.

---

## References

1. X. Zhou, X. Peng, T. Xie, J. Sun, C. Ji, W. Li, and Y. Yu, "Fault Analysis and Debugging of Microservice Systems: Industrial Survey, Benchmark System, and Empirical Study," *IEEE Transactions on Software Engineering*, vol. 47, no. 2, pp. 243–260, 2021. DOI: [10.1109/TSE.2018.2887384](https://doi.org/10.1109/TSE.2018.2887384).
2. J. O. Kephart and D. M. Chess, "The Vision of Autonomic Computing," *Computer*, vol. 36, no. 1, pp. 41–50, 2003. DOI: [10.1109/MC.2003.1160055](https://doi.org/10.1109/MC.2003.1160055).
3. C. S. Xia, Y. Wei, and L. Zhang, "Automated Program Repair in the Era of Large Pre-trained Language Models," in *Proc. 45th International Conference on Software Engineering (ICSE)*, pp. 1482–1494, 2023. DOI: [10.1109/ICSE48619.2023.00129](https://doi.org/10.1109/ICSE48619.2023.00129).
4. M. Jin, S. Shahriar, M. Tufano, X. Shi, S. Lu, N. Sundaresan, and A. Svyatkovskiy, "InferFix: End-to-End Program Repair with LLMs," in *Proc. 31st ACM Joint European Software Engineering Conference and Symposium on the Foundations of Software Engineering (ESEC/FSE)*, pp. 1646–1656, 2023. DOI: [10.1145/3611643.3613892](https://doi.org/10.1145/3611643.3613892).
5. E. K. Smith, E. T. Barr, C. Le Goues, and Y. Brun, "Is the Cure Worse than the Disease? Overfitting in Automated Program Repair," in *Proc. 10th Joint Meeting on Foundations of Software Engineering (ESEC/FSE)*, pp. 332–343, 2015. DOI: [10.1145/2786805.2786825](https://doi.org/10.1145/2786805.2786825).
6. Z. Qi, F. Long, S. Achour, and M. Rinard, "An Analysis of Patch Plausibility and Correctness for Generate-and-Validate Patch Generation Systems," in *Proc. 2015 International Symposium on Software Testing and Analysis (ISSTA)*, pp. 24–36, 2015. DOI: [10.1145/2771783.2771791](https://doi.org/10.1145/2771783.2771791).
7. H. Pearce, B. Ahmad, B. Tan, R. Karri, and B. Dolan-Gavitt, "Asleep at the Keyboard? Assessing the Security of GitHub Copilot's Code Contributions," in *Proc. 2022 IEEE Symposium on Security and Privacy (SP)*, pp. 754–768, 2022. DOI: [10.1109/SP46214.2022.9833571](https://doi.org/10.1109/SP46214.2022.9833571).
8. Q. Zhang, C. Fang, B.-C. Yu, W. Sun, T. Zhang, and Z. Chen, "Pre-trained Model-based Automated Software Vulnerability Repair: How Far are We?," *IEEE Transactions on Dependable and Secure Computing*, vol. 21, no. 4, pp. 3214–3231, 2023. DOI: [10.1109/TDSC.2023.3308897](https://doi.org/10.1109/TDSC.2023.3308897).
9. Z. P. Fry, B. Landau, and W. Weimer, "A Human Study of Patch Maintainability," in *Proc. 2012 International Symposium on Software Testing and Analysis (ISSTA)*, pp. 177–187, 2012. DOI: [10.1145/2338965.2336775](https://doi.org/10.1145/2338965.2336775).
10. C. Le Goues, T. Nguyen, S. Forrest, and W. Weimer, "GenProg: A Generic Method for Automatic Software Repair," *IEEE Transactions on Software Engineering*, vol. 38, no. 1, pp. 54–72, 2012. DOI: [10.1109/TSE.2011.104](https://doi.org/10.1109/TSE.2011.104).
11. F. Long and M. Rinard, "Automatic Patch Generation by Learning Correct Code," in *Proc. 43rd Annual ACM SIGPLAN-SIGACT Symposium on Principles of Programming Languages (POPL)*, pp. 298–312, 2016. DOI: [10.1145/2837614.2837617](https://doi.org/10.1145/2837614.2837617).
12. Y. Xiong, J. Wang, R. Yan, J. Zhang, S. Han, G. Huang, and L. Zhang, "Precise Condition Synthesis for Program Repair," in *Proc. 39th International Conference on Software Engineering (ICSE)*, pp. 416–426, 2017. DOI: [10.1109/ICSE.2017.45](https://doi.org/10.1109/ICSE.2017.45).
13. C. S. Xia and L. Zhang, "Automated Program Repair via Conversation: Fixing 162 out of 337 Bugs for $0.42 Each Using ChatGPT," in *Proc. 33rd ACM SIGSOFT International Symposium on Software Testing and Analysis (ISSTA)*, pp. 834–846, 2024. DOI: [10.1145/3650212.3680323](https://doi.org/10.1145/3650212.3680323).
14. Y. Tao, J. Kim, S. Kim, and C. Xu, "Automatically Generated Patches as Debugging Aids: A Human Study," in *Proc. 22nd ACM SIGSOFT International Symposium on Foundations of Software Engineering (FSE)*, pp. 67–77, 2014. DOI: [10.1145/2635868.2635873](https://doi.org/10.1145/2635868.2635873).
15. P. Chen, Y. Qi, P. Zheng, and D. Hou, "CauseInfer: Automatic and Distributed Performance Diagnosis with Hierarchical Causality Graph in Large Distributed Systems," in *Proc. 2014 IEEE Conference on Computer Communications (INFOCOM)*, pp. 1887–1895, 2014. DOI: [10.1109/INFOCOM.2014.6848128](https://doi.org/10.1109/INFOCOM.2014.6848128).
