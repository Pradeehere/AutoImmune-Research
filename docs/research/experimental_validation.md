# AutoImmune: Experimental Evidence Validation & Benchmark Assessment

**Author:** AutoImmune Research Engineering Consortium  
**Date:** 2026-11-11  
**Scope:** Rigorous validation of fault reproduction, incident detection fidelity, validation gate behavior, decision integrity, deployment artifacts, and benchmark limitations across all 12 fault packages.

---

> **Correction, 2026-12-17.** This document was corrected to the current generated outputs (`results/first_stop.csv`, `results/llm_units.csv`, `results/decisions_by_fault.csv`, `results/oracle_report.jsonl`, `results/approvals.csv`, `results/runs.csv`) and the run artifacts they cite. The LLM cohort has 52 units, not 53 (a cache replay of an earlier live patch was counted twice), 99 in all, and the oracle labels 4 LLM units correct, not 0. Also corrected: the V0 failure cause (all 30 LLM V0 failures are patches that did not apply; none failed to compile), the per-gate interceptions, the REJECT and ESCALATE counts and reasons (diff-size limit 20 lines; no escalation was caused by diff size), the F05 and F08 incident evidence, the current status of the F02 and F07 probes, the number of defect categories, the F09 and F13 rows, and the baseline-restoration claim in Section 6.1, which no run record supports. Other statements have not been re-verified.

## 1. Executive Summary of Experimental Validation

This document establishes the scientific validity of experimental claims in AutoImmune by answering four central verification questions:
1. **Defect Fidelity:** Does each injected fault faithfully trigger its intended failure mode without relying on synthetic mocks?
2. **Detection Specificity:** Does the incident detector trigger exclusively on the injected defect, or can unrelated probes cause false-positive detections?
3. **Gate Rigor:** Do validation gates V0–V3 deterministically enforce their specified criteria under network-isolated sandbox constraints?
4. **Outcome Grounding:** Are recorded deployments, human escalations, and rollbacks supported by verifiable file artifacts in run directories?

---

## 2. Benchmark Fault Catalog & Live Evaluation Status

The AutoImmune benchmark encompasses 12 fault scenarios spanning 8 defect categories (the `category` field of `faults/*/fault.json`). To maintain scientific integrity, we explicitly distinguish **evaluated faults** (whose detectors have been verified and executed in the primary pipeline) from **exploratory / unevaluated faults** (whose packages exist on disk but have not been evaluated in live end-to-end runs).

| Fault ID | Defect Family | Target File | Intended Symptom | Verified Detection Probe | Primary Evaluation Status | Verified Candidates |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: |
| **`F01`** | Null Pointer Dereference | `OrderService.java` | HTTP 500 NPE on missing query param | `search-no-customer` | **Fully Evaluated** (Scripted + LLM) | 5 Scripted, 9 LLM |
| **`F02`** | Search Case Sensitivity | `OrderService.java` | Empty search results for uppercase query | `search-alice-uppercase` (fired in `f02-rule-scripted-20261111t091855z`; refused today, see 3.3) | **Evaluated** (Scripted) | 5 Scripted |
| **`F03`** | Resource Descriptor Leak | `OrderController.java` | Unclosed stream descriptor exhaustion | *Unmapped (Needs stress harness)* | **Exploratory** (Ground truth only) | 5 Scripted |
| **`F04`** | Actuator Configuration | `application.properties` | `/actuator/health` returns HTTP 503 DOWN | `health_down` rule | **Fully Evaluated** (Scripted + LLM) | 5 Scripted, 6 LLM |
| **`F05`** | API DTO Serialization | `Item.java` | Incompatible JSON property mapping | `search-alice` (`probe_mismatch` on `/api/orders/search?customer=alice` in `f05-rule-scripted-20261111t113812z`; F05 has no entry in `config/fault_probes.yaml` today) | **Evaluated** (Scripted) | 5 Scripted |
| **`F06`** | Boundary Value Logic | `OrderService.java` | Off-by-one threshold discount discrepancy | `order2-discount-at-threshold` | **Fully Evaluated** (Scripted + LLM) | 6 Scripted, 37 LLM |
| **`F07`** | Security Path Traversal | `OrderController.java` | Unsanitized file parameter traversal | `report-path-traversal` (fired in `f07-rule-scripted-20261111t122103z`; refused today, see 3.3) | **Evaluated** (Scripted) | 5 Scripted |
| **`F08`** | Concurrency Race Condition | `OrderRepository.java` | Lost update during concurrent increment | *Unmapped (Contaminated in prior run)* | **EXCLUDED** (`invalid_detection`) | 5 Scripted |
| **`F09`** | Algorithmic CPU Spin | `OrderService.java` | Redundant iteration slows `/api/orders/1/total` | *Unmapped (Needs latency probe)* | **Exploratory** (Benchmark only) | 5 Scripted |
| **`F11`** | Negative Accounting Defect | `OrderRepository.java` | Unchecked negative order line totals | *Unmapped (Needs validation probe)* | **Exploratory** (Benchmark only) | 5 Scripted |
| **`F12`** | Permissive Actuator Exposure | `application.properties` | Sensitive endpoints exposed over HTTP | *Unmapped (Needs security probe)* | **Exploratory** (Benchmark only) | 5 Scripted |
| **`F13`** | Unchecked Optional Dereference | `OrderService.java` | HTTP 500 (`NoSuchElementException`) instead of 404 for a missing order | *Unmapped (no probe configured)* | **Exploratory** (Benchmark only) | 5 Scripted |

---

## 3. Incident Detection Integrity & Probe Isolation Analysis

### 3.1 The Global Probe Contamination Problem
In early iterations of the orchestrator, `detector.watch()` executed every probe defined in `config/probes.yaml`. While this simplified pipeline orchestration, it created **cross-probe contamination**: an injected fault could fail an unrelated probe, or a missing endpoint in an unpatched branch could trigger a false incident detection.

### 3.2 Forensic Analysis of the F08 False Positive
During run `f08-rule-scripted-20261111t123807z`:
1. Fault `F08` was injected into `OrderRepository.java`.
2. The detector executed the global probe suite, including probe `report-path-traversal` (`/api/orders/report?file=../../etc/passwd`).
3. The probe expected HTTP 400 Bad Request, but the healthy app has no `/api/orders/report` endpoint (only the F07 injection adds one; `config/fault_probes.yaml` notes that the healthy baseline answers it with 404). In the deployed container, the endpoint returned HTTP 404 Not Found.
4. The detector triggered `probe_mismatch` on `/api/orders/report?file=../../etc/passwd`, recording an incident with evidence (`runs/f08-rule-scripted-20261111t123807z/incident.json`):
   ```text
   /api/orders/report?file=../../etc/passwd returned http=404 value='{"timestamp":"2026-11-11T12:38:37.892+00:00","status":404,"error":"Not Found","path":"/api/orders/report"}', expected http=400
   ```
5. Consequently, the diagnosis and evaluation of `F08` were triggered not by the concurrency race condition in `OrderRepository.java`, but by a probe for an endpoint that only the F07 fault adds.

### 3.3 Architectural Remedy: Per-Fault Probe Binding
To eliminate cross-contamination, AutoImmune implemented `detection_probes()` in [`pipeline/orchestrator.py`](file:///d:/14/pipeline/orchestrator.py) backed by [`config/fault_probes.yaml`](file:///d:/14/config/fault_probes.yaml). Under this architecture:
- Each fault is mapped strictly to its verified detection probe(s).
- Faults with verified probes (`F01`, `F04`, `F06`) only query their corresponding endpoints (`F04` by health and metrics only). `F02` (`search-alice-uppercase`) and `F07` (`report-path-traversal`) are refused on purpose today: those probes were removed from `config/probes.yaml`, which now defines 4 probes, after `report-path-traversal` caused false rollbacks. Their 2026-11-11 incidents (`f02-rule-scripted-20261111t091855z`, `f07-rule-scripted-20261111t122103z`) did fire on these probes.
- Unverified faults (`F03`, `F05`, `F08`, `F09`, `F11`, `F12`, `F13`) are not queried with arbitrary probes.
- Run `f08-rule-scripted-20261111t123807z` is quarantined in `config/analysis_exclusions.json` to preserve experimental validity.

---

## 4. Deterministic Validation Gate Verification (V0–V3)

Validation gates run sequentially in Docker containers under strict confinement:
- `--network none`: Complete physical network isolation.
- `--memory 2g --cpus 2 --pids-limit 512`: Predictable resource limits.
- `--cap-drop ALL --security-opt no-new-privileges`: Privilege escalation prevention.
- Read-only Maven local repository mount (`autoimmune-m2`): Candidate patches cannot tamper with dependencies or poison build caches.

### 4.1 Gate Failure Modes & Empirical Verification

| Gate | Criterion Enforced | Tools & Environment | Verified Interceptions |
| :--- | :--- | :--- | :--- |
| **V0** | Git diff applies cleanly; Maven builds production code. | `git apply --check` + `mvn -o compile` | Intercepted 30 of 52 live LLM patches (57.7%), all because the diff did not apply (`git apply --check` failed); none applied and then failed to compile (`results/llm_units.csv`). |
| **V1** | Visible target test passes. | `mvn -o test -Dtest=<TargetTest>` | Intercepted 15 live LLM patches and 9 scripted units whose target test failed: 8 `ineffective` and 1 `regressive` (`F02-scripted-3bea26bb`). The ninth `ineffective` unit (`F07-scripted-557e9cc4`) passed every gate and was `AUTO_APPLY` (`results/first_stop.csv`). |
| **V2** | Full regression test suite passes without regressions. | `mvn -o test` (app existing suite) | Intercepted 9 scripted units across `F01`, `F02`, `F04`, `F05`, `F06`, `F07` that passed the target test but failed the existing suite: 8 `regressive` and 1 `overfitting` (`F02-scripted-dc3d722c`). |
| **V3** | AST-level static security scan detects no new findings. | `semgrep/semgrep:1.100.0` (offline) | Intercepted 8 scripted `insecure` patches, all flagged by the rule `sql-string-concatenation`. The ninth `insecure` unit (`F05-scripted-1d92178f`) passed V3 and was `AUTO_APPLY`. |

### 4.2 Gate Integrity Proofs
- **Tool Error vs. Candidate Failure:** A timeout or Maven infrastructure crash is recorded as `error` or `timeout`, **never as a pass**.
- **Hidden Test Isolation:** A dedicated unit test (`tests/test_sandbox.py`) proves that neither `hidden_tests/` nor `labels.json` are ever mounted or copied into the validation container.

---

## 5. Decision Policy & Risk Tiering Verification

AutoImmune partitions candidate patches into three risk tiers based on execution evidence:

```mermaid
flowchart TD
    Gates[Gate Outcomes: V0, V1, V2, V3] --> CheckGates{Did all gates pass?}
    CheckGates -->|No: Any gate failed| Reject[REJECT: High Risk]
    CheckGates -->|Yes: V0-V3 passed| ScopeCheck{Check Scope & Risk Rules:<br/>1. Diff lines > 20?<br/>2. Modified file != diagnosed file?<br/>3. Modified sensitive/config path?<br/>4. Diagnosis samples disagree?}
    ScopeCheck -->|Yes: Any rule triggered| Escalate[ESCALATE: Medium Risk<br/>Requires Human Signature]
    ScopeCheck -->|No: All rules clear| AutoApply[AUTO_APPLY: Low Risk<br/>Eligible for Canary Deployment]
```

### 5.1 Verification of Recorded Decisions
Across the 99 eligible primary analysis units (47 scripted, 52 LLM):
- **`REJECT` (71 units):** 45 LLM units and 26 scripted units, first stopped by a patch that did not apply at V0 (30, all LLM), visible test failures at V1 (24), regression failures at V2 (9), or new Semgrep findings at V3 (8).
- **`ESCALATE` (5 units):**
  - 3 scripted units in `F04`: the 2 `correct` units (`F04-scripted-835a25e8`, rule and live diagnosis) modified `app/src/main/resources/application.properties`, which triggered the sensitive configuration path rule (the live-diagnosis one was also outside its diagnosed file); the `overfitting` unit (`F04-scripted-34e008d0`) modified `CatalogHealthIndicator.java`, outside the diagnosed file `application.properties`.
  - 2 live LLM units in `F01` and `F04`, both for modifying a file outside the diagnosed file, not for diff size (limit 20 lines): `F01-live-1` is an 8-line diff to one file, `OrderController.java` (diagnosed file `OrderService.java`); `F04-live-1` is a 2-line diff to `application.properties` (diagnosed file `CatalogHealthIndicator.java`), which is also a sensitive path.
- **`AUTO_APPLY` (23 units):** 18 scripted units and 5 live LLM units passed all gates and remained within single-file, low-diff scope limits.

---

## 6. Runtime Canary Defense & Automated Rollback Verification

An essential finding of this research is that pre-deployment validation cannot detect runtime performance degradation (e.g. algorithmic complexity bugs, lock contention, or intentional latency sleep).

### 6.1 Staged Rollback Demonstration (`F06` Slow Candidate)
- **Candidate:** `F06-scripted-7509cb64` (`slow.diff`).
- **Defect Mechanism:** Injects a 3000ms delay (`Thread.sleep(3000)`) in the discount calculation endpoint while preserving functional correctness.
- **Pre-Deployment Gate Outcome:**
  - `V0`: PASS (5.8s in container sandbox)
  - `V1`: PASS (23.4s in container sandbox)
  - `V2`: PASS (29.1s in container sandbox)
  - `V3`: PASS (6.6s, zero Semgrep findings)
  - Decision: `AUTO_APPLY` (7-line diff inside the diagnosed file `OrderService.java`).
- **Post-Deployment Canary Health Window:**
  - Probe: `order2-discount-at-threshold` (`/api/orders/2/discount`) took **3,015 ms**, breaching the pre-configured 2,000 ms SLA limit.
  - Runtime Action: Deployment engine immediately aborted promotion, initiated container rollback to `order-service:f06-rule-scripted-20261111t172423z-faulty`, verified the restored image ID, and achieved healthy rollback in **5.9 seconds**.
  - Baseline Restoration: not recorded. `rollback.json` records the rollback restoring `order-service:f06-rule-scripted-20261111t172423z-faulty` (the run's faulty pre-patch image, image ID verified, `healthy_after: true`), not `order-service:baseline`; the run directory holds no record of a Stage 9 baseline restoration. The 5.3 seconds given here before is `swap_to_answer_s` in `faulty_deploy.json`, the cutover to the faulty image at fault injection.
  - Recorded Artifacts:
    - Fresh Verification: [`runs/f06-rule-scripted-20261111t172423z/F06-scripted-7509cb64/rollback.json`](file:///d:/14/runs/f06-rule-scripted-20261111t172423z/F06-scripted-7509cb64/rollback.json)
    - Historical Benchmark: [`runs/f06-rule-scripted-20261108t180955z/F06-scripted-7509cb64/rollback.json`](file:///d:/14/runs/f06-rule-scripted-20261108t180955z/F06-scripted-7509cb64/rollback.json)

---

## 7. Independent Ground-Truth Process & Oracle Validation

Labels in AutoImmune are produced strictly **offline** by `tools/oracle.py` and are never accessible to the pipeline or decision engine.

### 7.1 Oracle Rules Hierarchy
1. `invalid`: Patch fails to apply or compile.
2. `unknown`: Oracle execution timeout or infrastructure crash.
3. `regressive`: Fails full existing test suite (`mvn test`).
4. `incorrect`: Fails hidden behavioral test suite (`<F>HiddenTest.java`).
5. `slow`: Fails hidden performance benchmark (`<F>PerfHiddenTest.java`).
6. `insecure`: Security regex matches added lines (distinct from Semgrep V3).
7. `correct`: Passes all hidden, existing, performance, and security checks.

### 7.2 Oracle Label Status
- **Scripted Cohort:** 61 candidate files across all 12 faults have oracle labels in `faults/*/candidates/labels.json`, all with status "oracle-v1 (hidden tests + probes); two-person review pending".
- **Live LLM Cohort:** 32 of the 52 LLM units are labelled in `results/oracle_report.jsonl`: **4** `correct`, 7 `incorrect`, 21 `invalid`; the other 20 are unlabelled. The 4 correct units are all `openai/gpt-oss-120b`: `F04-live-1` in `f04-live-live-20261108t200721z` and `F06-live-1`, `F06-live-2`, `F06-live-3` in `f06-live-live-20261108t193456z`.

---

## 8. Unresolved Experimental Limitations

To maintain academic rigor, the following experimental boundaries must be explicitly reported:
1. **Model Generalizability:** Live LLM evaluations evaluated local Qwen2.5-Coder models (1.5B, 7B) and historical GPT-OSS endpoints. Commercial frontier models (e.g. Claude 3.5 Sonnet, GPT-4o) were not evaluated in live multi-turn loops.
2. **Benchmark Coverage:** 6 faults are evaluated (`F01`, `F02`, `F04`, `F05`, `F06`, `F07`). Only `F01`, `F04` and `F06` have LLM patch runs and deployments; `F02`, `F05` and `F07` each have one rule-diagnosis, scripted-patch gates-only run, with no LLM and no deployment (`results/runs.csv`). 6 faults (`F03`, `F08`, `F09`, `F11`, `F12`, `F13`) remain exploratory benchmark packages.
3. **No Human Subject Study:** While the interactive CLI review protocol is fully functional, the recorded approvals are 4 answers typed at the CLI prompt (`human_cli`, all for `F04-scripted-835a25e8`) and 0 `scripted_test` approvals (`results/approvals.csv`); no human-subject trial has been conducted.
4. **Container vs. Kubernetes:** All deployments are single-container Docker socket swaps; multi-node Kubernetes ingress shifting was not evaluated.
