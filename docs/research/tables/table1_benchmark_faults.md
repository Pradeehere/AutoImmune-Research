# Table 1: The AutoImmune Fault Benchmark Suite

> **Correction, 2026-12-17.** The last column now counts evaluated units (`docs/research/fault_level_results.csv`), not candidate files: F06 has 37 LLM units, not 38 (a cache replay of an earlier live patch is counted once), and the packages that were never run or were excluded have 0. The F05, F08, F09 and F13 entries now follow `faults/*/fault.json`, and the F07 and F08 detection entries name the rule that fired (`runs/<run_id>/incident.json`).

| Fault ID | Defect Family | Complexity | Target Component | Symptom | Detection Rule | Evaluation Status | Evaluated Units |
| :--- | :--- | :---: | :--- | :--- | :--- | :---: | :---: |
| **`F01`** | Null Pointer Dereference | Low | `OrderService.java` | HTTP 500 NPE on missing customer parameter | `probe_5xx` | **Fully Evaluated** | 10 Scripted, 9 LLM |
| **`F02`** | Search Case Sensitivity | Medium | `OrderService.java` | Incomplete search results for uppercase queries | `probe_mismatch` | **Evaluated** | 5 Scripted |
| **`F03`** | Resource Descriptor Leak | High | `OrderController.java` | File descriptor exhaustion on receipt export | Latency creep *(Exploratory)* | **Exploratory** | 0 (not run) |
| **`F04`** | Configuration Drift | Low | `application.properties` | Health indicator returns HTTP 503 DOWN | `health_down` | **Fully Evaluated** | 10 Scripted, 6 LLM |
| **`F05`** | API DTO Serialization | Medium | `Item.java` | Serialization regression: items are emitted with key `quantity` instead of `qty` | `probe_mismatch` | **Evaluated** | 5 Scripted |
| **`F06`** | Boundary Value Logic Bug | Low | `OrderService.java` | Off-by-one threshold discount miscalculation | `probe_mismatch` | **Fully Evaluated** | 12 Scripted, 37 LLM |
| **`F07`** | Security Path Traversal | High | `OrderController.java` | Unsanitized directory traversal in report export | `probe_mismatch` (probe `report-path-traversal`) | **Evaluated** | 5 Scripted |
| **`F08`** | Concurrency Race Condition | High | `OrderRepository.java` | Unsynchronized HashMap cache in `OrderRepository.findById`; races under parallel access | `probe_mismatch` *(invalid detection; run excluded)* | **EXCLUDED** | 0 (5 rows excluded) |
| **`F09`** | Algorithmic Complexity Regression | Medium | `OrderService.java` | Redundant heavy iteration in `OrderService.total`; `/api/orders/1/total` takes over 1000 ms | Latency SLA *(Exploratory)* | **Exploratory** | 0 (not run) |
| **`F11`** | Negative Accounting Defect | Low | `OrderRepository.java` | Unchecked negative order line total | Inconsistency *(Exploratory)* | **Exploratory** | 0 (not run) |
| **`F12`** | Permissive Endpoint Exposure | Medium | `application.properties` | Sensitive Actuator endpoints exposed to HTTP | Config scan *(Exploratory)* | **Exploratory** | 0 (not run) |
| **`F13`** | Unchecked Optional Dereference | Medium | `OrderService.java` | `findById(id).get()` throws NoSuchElementException: HTTP 500 instead of 404 for a missing order | 5xx response *(Exploratory)* | **Exploratory** | 0 (not run) |

Evaluated units: `n_units` in `docs/research/fault_level_results.csv`. A scripted unit is one candidate file under one diagnosis mode (`results/units.csv`): F01 and F04 (5 files each) and F06 (6 files) ran under rule and live diagnosis, so they have 10, 10 and 12 units; F02, F05 and F07 ran under rule diagnosis only. F03, F09, F11, F12 and F13 each have 5 candidate files in `faults/<id>/candidates/` that were never run, and `config/fault_probes.yaml` configures no detection probes for them, so their detection entries are the intended signal only. F08's one run (`f08-rule-scripted-20261111t123807z`, 5 rows) is excluded for invalid detection: its incident was triggered by the unrelated F07 `report-path-traversal` probe (`config/analysis_exclusions.json`).
