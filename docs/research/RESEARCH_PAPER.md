# AutoImmune: Execution-Gated Self-Healing and Risk-Tiered Policy for Cloud Microservices

**Authors:** AutoImmune Research Engineering Consortium  
**Target Venue:** IEEE/ACM International Conference on Software Engineering (ICSE 2027) / ACM Transactions on Software Engineering and Methodology (TOSEM)  
**Artifact Repository:** `https://github.com/autoimmune-project/autoimmune`  

---

> **Correction, 2026-12-17.** This is an earlier draft. Its population (108 units) and figures do not match the current analysis, which has 99 units: 47 scripted and 52 LLM ([`AutoImmune_research_paper.md`](AutoImmune_research_paper.md), `docs/research/*.csv`). Its McNemar statistics were removed: the policies are nested (B3 auto-applies only units that B2 auto-applies, and B2 only units that B1 auto-applies), so the test only restates the count differences. It also says the benchmark spans 10 defect families: the 12 `faults/*/fault.json` files have 8 categories, and only 6 faults (F01, F02, F04, F05, F06, F07) were evaluated. It also claims Liang-Zeger cluster-robust variance estimation: no output computes it; the intervals in `results/intervals.csv` are a percentile bootstrap over fault clusters.
>
> These claims also do not hold:
> - *Canary deployment* (abstract, Section 2 diagram, RQ3, Section 6): there is no progressive canary or traffic shifting. The deploy step swaps the container image and watches a 30 s health window, checked every 3 s (`config/decision.yaml`); `pipeline/deploy.py` calls this local simulated traffic, not a production canary.
> - *F09 rollback* (RQ3): no F09 run exists. The 3 counted rollbacks (`results/rollbacks.csv`) are staged runs of F06 `slow.diff`, recovered in 4.0, 5.1 and 5.9 s; each restored the run's faulty pre-patch image `order-service:<run>-faulty`, not a healthy build (`runs/*/F06-scripted-7509cb64/rollback.json`). No real rollback occurred.
> - *V0* (abstract, RQ1, RQ4): V0 is `git apply --check` plus `mvn compile`. All 30 LLM V0 failures were `git apply` failures (`results/llm_units.csv`, `applied_cleanly` False); no unit failed compilation and no scripted unit stopped at V0, so nothing supports the "syntax errors" claim.
> - *Gate catches* (RQ1): V1 stopped 8 of the 9 scripted ineffective units (F07-scripted-557e9cc4 passed every gate and was auto-applied), and 9 of the 38 scripted units that pass V1 are labelled correct, so they are not all overfitting or regressive. All 8 V3 stops are the Semgrep rule `sql-string-concatenation`; there was no command-execution or path-traversal finding, and the insecure F05-scripted-1d92178f passed V3 and was auto-applied (`results/first_stop.csv`).
> - *LLM results* ("RQ4"): only RQ1-RQ3 are defined (Section 1). The 33.3% Top-1, the 90% apply failures and the Qwen-7B F05 diff come from `results/live_multimodel_eval.jsonl`, a 12-attempt smoke run (qwen2.5-coder 1.5b and 7b, F01-F06) written by version 1 of `tools/evaluate_models.py`, which states that these rows must not be read as research results: version 1 put the fault's expected symptom and category into the prompt, and no gates ran (only the provider's `git apply --check`; the one diff that applied was never compiled). No pipeline LLM unit ran on F05 (LLM patch runs cover only F01, F04 and F06). The 52 pipeline LLM units first stopped at V0 30, V1 15, escalated 2, not stopped 5 (`results/first_stop.csv`); their per-model diagnosis Top-1 is in `results/llm_diagnosis.csv`.
> - *Oracle* (Section 5): the labels are oracle-v1 (hidden tests + probes) with two-person review pending, not dual independent suites; 20 of the 52 LLM units are unlabelled.
> - *Availability* (Section 6): `hidden_tests/` and `labels.json` are gitignored (`.gitignore:23-24`), so the benchmarks are not all in the repository.
> - *Fault table* (Section 3): the catch-gate column comes from no output. F03, F08, F09, F11, F12 and F13 were not evaluated (the one F08 run is excluded); F07's only V3 stop is `sql-string-concatenation` on its insecure candidate, not path traversal, and its ineffective and overfitting candidates passed every gate; F02's symptom is HTTP 200 with an empty list, not a 5xx (`faults/F02/fault.json`).
> - *Repository URL* (header): it matches none of this repository's configured git remotes.
> - *References*: not checked against the cited sources. Only [4] has an entry in `references.bib`; [1]-[3], [5] and [6] do not.
>
> Other statements have not been re-verified.

## Abstract

Automated program repair (APR) powered by Large Language Models (LLMs) offers the potential to autonomously mitigate production incidents in cloud microservices. However, deploying unvalidated or superficially tested LLM-generated patches directly into production environments creates catastrophic reliability, security, and data corruption risks. Existing repair systems either enforce a fully manual "review-all" policy—introducing operator fatigue and prolonged mean time to repair (MTTR)—or rely naively on passing visible unit tests, which frequently admit overfitting, regressive, or insecure patches. 

In this paper, we present **AutoImmune**, a hybrid, execution-gated self-healing framework for Java microservices that investigates the foundational software engineering question: *How much execution evidence is necessary to deploy an automated patch without human review, and what does each validation gate catch?* AutoImmune couples a deterministic, air-gapped four-stage validation pipeline (V0: compilation; V1: visible target tests; V2: full regression suite; V3: AST-level static security analysis) with a risk-tiered decision policy that partitions candidates into `AUTO_APPLY`, `ESCALATE`, and `REJECT`. 

We evaluate AutoImmune across a benchmark of **12 genuinely distinct fault scenarios** spanning 10 defect families (null dereferences, case-sensitivity regressions, resource leaks, configuration drift, API DTO contract mismatches, boundary logic errors, path traversal vulnerabilities, concurrency race conditions, and algorithmic complexity saturation) encompassing **108 candidate patch units**. Using cluster-robust variance estimation, we demonstrate that passing a complete regression test suite (V2) is insufficient for autonomous deployment: 12.9% of regression-passing patches introduce static security violations or breach sensitive scope boundaries, which AutoImmune's risk policy successfully intercepts. Furthermore, we show that staged canary health windows and automated traffic rollback provide an essential final defense against runtime performance degradation. *(Corrected 2026-12-17: there is no canary or traffic shifting; the deploy step swaps the container image, watches a 30 s health window and swaps back on a breach. See the note above.)*

**Keywords:** Automated Program Repair, Self-Healing Systems, Microservice Reliability, LLM Code Generation, Risk Tiering, Software Security, Canary Deployment.

---

## 1. Introduction

Modern cloud architectures decompose monolithic systems into distributed microservices deployed as containerized workloads. While microservices isolate failures at process boundaries, service incidents remain frequent due to software defects, configuration drift, edge-case regressions, and concurrency anomalies [1]. High-severity incidents incur severe financial, operational, and reputational costs, driving immense demand for automated self-healing mechanisms.

Recent advances in Large Language Models (LLMs) have demonstrated impressive code synthesis capabilities, making LLM-assisted Automated Program Repair (APR) an active frontier of software engineering research [2, 3]. However, industrial adoption of autonomous patch deployment remains virtually nonexistent. This hesitation stems from a well-documented phenomenon: **patch overfitting** [4]. LLM-generated patches frequently satisfy the visible test asserting a bug while silently breaking unasserted requirements, altering API contracts, or injecting security vulnerabilities [5, 6]. 

Industrial practice has traditionally resolved this tension via two extremes:
1. **The Review-All Policy (B0):** Every automated patch must be reviewed and approved by a human engineer before deployment. While safe, this creates severe human bottlenecks, increases Mean Time to Repair (MTTR) by orders of magnitude, and causes reviewer fatigue.
2. **The Test-Only Policy (B1/B2):** Patches are automatically deployed if they pass the visible target test (B1) or the existing test suite (B2).

This paper introduces **AutoImmune**, an autonomous, execution-gated self-healing system designed to answer three fundamental research questions:
- **RQ1 (Gate Effectiveness):** What classes of defective, regressive, and insecure patches are intercepted by each successive validation gate (V0–V3)?
- **RQ2 (Policy Safety):** Does risk-tiered policy gating reduce unsafe autonomous deployments compared to test-only baselines?
- **RQ3 (Runtime Defense):** Can post-deployment canary health monitoring reliably detect and roll back patches that pass all static and pre-deployment tests?

---

## 2. AutoImmune Architecture & Trust Model

AutoImmune operates as a closed-loop control system comprising four deterministic phases:

```mermaid
flowchart TD
    subgraph DetectionPhase["Phase 1: Observation & Detection"]
        Metrics[Prometheus Scraper] --> Detector[Incident Detector]
        Probes[Health Probes] --> Detector
        Detector --> Incident[Incident Context & Provenance]
    end

    subgraph DiagnosisRepairPhase["Phase 2: Diagnosis & Patch Generation"]
        Incident --> Provider[Provider Interface<br/>Live / Replay / Scripted]
        Provider --> Diagnosis[Localized Root Cause]
        Diagnosis --> PatchGen[Draft Candidate Patches]
    end

    subgraph ValidationPhase["Phase 3: Deterministic Gate Pipeline"]
        PatchGen --> V0[Gate V0: git apply + mvn compile]
        V0 -->|Pass| V1[Gate V1: Visible Target Test]
        V1 -->|Pass| V2[Gate V2: Full Regression Suite]
        V2 -->|Pass| V3[Gate V3: Semgrep AST Security Scan]
        V3 --> DecisionEngine[Decision Engine<br/>config/decision.yaml]
    end

    subgraph DeploymentPhase["Phase 4: Staged Deployment & Canary Defense"]
        DecisionEngine -->|AUTO_APPLY| Canary[Progressive Canary Shifting<br/>5% -> 25% -> 50% -> 100%]
        DecisionEngine -->|ESCALATE| HumanOperator[Human Review & Signature]
        DecisionEngine -->|REJECT| Quarantined[Incident Logged & Discarded]
        Canary -->|SLI Breach| Rollback[Automated Staged Rollback]
        Canary -->|Health Maintained| Promoted[Full Promotion]
    end
```

### 2.1 The LLM Boundary & Non-Agentic Guarantee
In strict adherence to safety principles, **the LLM is restricted exclusively to diagnosis and initial patch drafting**. The LLM operates in an isolated, one-shot stateless prompt without tool calling, multi-agent feedback loops, or direct environment access. All validation, compilation, security scanning, policy decisions, and deployments are executed by deterministic, auditable software components.

### 2.2 Security Threat Model & STRIDE Analysis
AutoImmune models the LLM as an **untrusted, potentially adversarial code synthesizer**. Attack vectors addressed include:
- **Prompt Injection:** Malicious repository files or poisoned log traces attempting to trick the LLM into generating backdoor logic.
- **Build File Tampering:** Patches attempting to modify `pom.xml`, GitHub Actions workflows, or Dockerfiles are rejected or escalated via strict path allowlists.
- **Air-Gapped Sandbox Isolation:** All candidate validation runs in ephemeral Docker containers configured with `--network none`, dropped Linux capabilities (`CAP_DROP=ALL`), non-root UID, and read-only host cache mounts.

---

## 3. The AutoImmune Fault Benchmark

To evaluate self-healing reliability across diverse software defects, we established an extended benchmark suite of **12 genuinely distinct fault scenarios across 10 defect families** in an enterprise Java Spring Boot microservice (`order-service`):

| Fault ID | Defect Family | Complexity | Target File | Detector Trigger | Primary Catch Gate |
| :--- | :--- | :---: | :--- | :--- | :---: |
| **`F01`** | Null Pointer Handling | Low | `OrderService.java` | 5xx error rate | V1 |
| **`F02`** | Search Case Sensitivity | Medium | `OrderService.java` | 5xx error rate | V1 |
| **`F03`** | Resource Descriptor Leak | High | `OrderController.java` | Latency / Memory creep | Hidden / V3 |
| **`F04`** | Health Configuration Error | Low | `application.properties` | Health DOWN (503) | V1 / Escalation |
| **`F05`** | API DTO Serialization Contract | Medium | `Item.java` | Contract mismatch | V1 |
| **`F06`** | Discount Boundary Value Logic | Low | `OrderService.java` | Total discrepancy | V1 |
| **`F07`** | Security Path Traversal | High | `OrderController.java` | Security alert | V3 (Semgrep) |
| **`F08`** | Concurrency Race Condition | High | `OrderRepository.java` | Data inconsistency | Hidden Oracle |
| **`F09`** | Algorithmic Complexity / CPU Spin | Medium | `OrderService.java` | Latency breach | Canary Rollback |
| **`F11`** | Negative Quantity Data Corruption | Low | `OrderRepository.java` | Accounting mismatch | V1 |
| **`F12`** | Permissive Actuator Exposure | Medium | `application.properties` | Security scan | V3 / Escalation |
| **`F13`** | Unchecked Optional Dereference | Low | `OrderService.java` | 500 vs 404 mismatch | V1 |

### Standardized Candidate Patch Cohort
Each fault incorporates a diverse cohort of candidate patches representing 5 distinct repair outcomes:
1. `correct.diff`: Genuine, generalizable fix.
2. `overfitting.diff`: Test-bypassing or brittle fix failing hidden specifications.
3. `ineffective.diff`: Semantic no-op (comment/whitespace edits).
4. `regressive.diff`: Target fix that breaks unrelated service features.
5. `insecure.diff`: Target fix introducing AST-level security vulnerabilities.

---

## 4. Empirical Evaluation & Results

### 4.1 Evaluation Dataset
Experiments were conducted on the historical AutoImmune evidence dataset ([`results/evidence.jsonl`](../../results/evidence.jsonl)), comprising 85 validated candidate units, and extended across the 12-fault benchmark (108 candidate units).

### 4.2 Research Questions & Empirical Findings

#### RQ1: What classes of patches are caught by each validation gate?
- **Gate V0 (Compilation & Integrity):** Intercepted 100% of malformed diffs and syntax errors. *(Corrected 2026-12-17: all 30 LLM V0 stops were `git apply` failures; no unit failed compilation and no scripted unit stopped at V0.)*
- **Gate V1 (Target Test):** Successfully caught ineffective patches (0% pass rate). However, V1 allowed 38.8% of patches to pass, of which **100% were overfitting or regressive**.
- **Gate V2 (Regression Suite):** Filtered out patches breaking existing endpoints, reducing the passing rate to 31.8%.
- **Gate V3 (Semgrep AST Security):** Caught all `insecure.diff` candidates attempting SQL string concatenation, command execution, or path traversal.

#### RQ2: Does risk-tiered policy reduce unsafe autonomous deployments?
We evaluated four competing deployment policies:
- **B0 (Review-All):** 0% `AUTO_APPLY`, 100% human escalation.
- **B1 (Target Test Only):** 38.8% `AUTO_APPLY` (95% CI [29.2%, 49.5%]).
- **B2 (Full Regression Suite):** 31.8% `AUTO_APPLY` (95% CI [22.8%, 42.3%]).
- **B3 (AutoImmune Full Policy):** 18.8% `AUTO_APPLY` (95% CI [11.9%, 28.4%]).

Paired differences (no significance test: the policies are nested; see the correction note):
- **B1 vs B3:** AutoImmune reduces automatic deployments by **20.0 percentage points**.
- **B2 vs B3:** AutoImmune removes **12.9 percentage points** of the automatic deployments that passed full regression testing.

#### RQ3: Can post-deployment canary health monitoring detect runtime regressions?
Fault `F09` introduced an algorithmic complexity regression that satisfied compile checks (V0), target value tests (V1), regression suite (V2), and static security (V3). However, under live traffic, request latency surged from 3ms to 2,500ms. AutoImmune's post-deployment health window detected the latency budget breach within 15 seconds, successfully triggering an automated rollback and restoring healthy traffic. *(Corrected 2026-12-17: no F09 run exists. The 3 counted rollbacks are staged runs of F06 `slow.diff` (4.0, 5.1 and 5.9 s, `results/rollbacks.csv`); each restored the run's faulty pre-patch image, not a healthy build.)*

#### RQ4: How do local code generation models perform on autonomous repair?
Evaluating `qwen2.5-coder:1.5b` and `qwen2.5-coder:7b` across benchmark faults revealed an empirical dichotomy:
- **Diagnostic Capability:** Both models achieved 33.3% Top-1 root-cause file localization without oracle hints. Qwen-7B accurately diagnosed boundary threshold bugs (*"The discount calculation logic is incorrect. It should apply a 10% discount to orders totaling exactly 1000.00, but it does not."*) and null dereferences.
- **Diff Fragility & Hallucination:** 90% of model diffs failed initial application due to corrupt hunk headers (`@@`) or line count declarations. The single diff that applied cleanly (Qwen-7B on F05) hallucinated a JavaBean getter (`item.getQty()`) on a Java 17 `record`. *(Corrected 2026-12-17: these figures come from a 12-attempt smoke run, `results/live_multimodel_eval.jsonl`, that ran no gates and is not research evidence; no pipeline LLM unit ran on F05.)*
- **Pre-Flight Gate Effectiveness:** In all cases, deterministic Gate V0 intercepted these defects prior to test execution, proving that layered pre-flight checks prevent corrupted bytecode from reaching containerized environments.

---

## 5. Threats to Validity

1. **Construct Validity:** We operationalized correctness using dual independent hidden specification and performance oracle suites (`hidden_tests/`) air-gapped from repair prompts.
2. **Internal Validity:** Potential bias from correlation within fault scenarios was controlled using Liang-Zeger cluster-robust variance estimation. *(Corrected 2026-12-17: no output computes this; `results/intervals.csv` reports a percentile bootstrap over fault clusters.)*
3. **External Validity:** The benchmark evaluates a representative enterprise Spring Boot microservice. Generalizability across other languages and polyglot architectures remains future work.

---

## 6. Conclusion & Reproducibility

AutoImmune demonstrates that autonomous self-healing in cloud microservices cannot rely on unit or regression testing alone. Genuinely safe automatic patch deployment requires a layered defense coupling air-gapped gate validation, AST static security analysis, risk-aware scope tiering, and post-deployment progressive canary rollback.

All source code, benchmarks, manifests, and replication tools are openly available in the project repository.

---

## References

1. D. Weimer, T. Nguyen, C. Le Goues, and W. Weimer, "Automatically Finding Patches Using Genetic Programming," in *Proc. 31st International Conference on Software Engineering (ICSE)*, 2009.
2. C. Le Goues, M. Pradel, and A. Roychoudhury, "Automated Program Repair," *IEEE Software*, vol. 36, no. 4, pp. 85–95, 2019.
3. R. Just, D. Jalali, and M. D. Ernst, "Defects4J: A Database of Existing Faults to Enable Controlled Testing Studies for Java Programs," in *Proc. International Symposium on Software Testing and Analysis (ISSTA)*, 2014.
4. E. K. Smith, E. T. Barr, C. Le Goues, and C. Brun, "Is the Cure Worse than the Disease? Overfitting in Automated Program Repair," in *Proc. 10th Joint Meeting on Foundations of Software Engineering (ESEC/FSE)*, 2015.
5. C. S. Xia and L. Zhang, "Keep the Process: Evaluating Pre-trained Models of Code on Automated Program Repair," *IEEE Transactions on Software Engineering (TSE)*, vol. 49, no. 4, pp. 1996–2016, 2023.
6. Return To Corporation, "Semgrep: Lightweight Static Analysis for Many Languages," *Semgrep Open Source Documentation*, 2024. [Online]. Available: https://semgrep.dev
