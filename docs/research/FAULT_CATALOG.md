# AutoImmune: Extended Fault Catalog & Defect Benchmark Specification

> **Document Version:** 1.0.0  
> **Target Status:** Research Design Specification (Pre-Implementation)  
> **Benchmark Scope:** Java 17 / Spring Boot 3 Microservice (`order-service`)  
> **Integrity Notice:** The faults specified below represent designed benchmarks. When this catalog was written, only F01, F04, and F06 existed in `faults/`. F02, F03, F05, and F07–F13 were formal benchmark designs to eliminate benchmark circularity and low statistical power.

> **Correction, 2026-12-17.** This catalog was written before the faults were implemented. Where it differs from `faults/<id>/fault.json` and `faults/<id>/inject.diff`, those files are authoritative. `faults/` now holds 12 packages (F01–F09, F11–F13); F10 is a specification only. Six faults were evaluated (F01, F02, F04, F05, F06, F07; LLM patch runs cover only F01, F04 and F06); the one F08 run is excluded (invalid detection, `config/analysis_exclusions.json`); F03, F09, F11, F12 and F13 have not been run. `fault.json` records 8 categories (`null_error`, `api_contract`, `resource_leak`, `configuration`, `business_logic`, `security`, `concurrency`, `performance`), not one family per fault. `config/semgrep.yml` has only 5 rules, all for Java: `sql-string-concatenation` and `runtime-exec` (ERROR), `hardcoded-secret` and `weak-hash` (WARNING), and `print-stack-trace` (INFO); every V3 failure recorded in `runs/` is `sql-string-concatenation`. The detector (`pipeline/detector.py`) has 6 rules: `health_down`, `probe_5xx`, `metrics_5xx_share`, `probe_mismatch`, `probe_latency`, `metrics_p95`. Corrected in place: the `fault.json` fields and candidate outcomes (§1), the F04 health body, the F02, F05, F07, F08, F09, F11, F12 and F13 entries, the nonexistent Semgrep and detector rules, the summary table (including the F03 target file) and §4. Hidden-test descriptions were not checked (`hidden_tests/` is evaluator-only); where the implemented fault differs from the design, they are marked as not described here.

> **Update, 2026-12-22.** "Not run" in this catalog means: not run in the pilot. A separately versioned experiment
> detects all 12 faults, including F03, F08, F09 and F12, with new detection signals, and it corrected the target tests
> of F07, F08, F09 and F11: the published tests of F07, F08 and F09 also pass on the faulty code, and the one of F11
> can't be passed by any patch. See [FAULT_EXPANSION_PLAN.md](../upgrade/FAULT_EXPANSION_PLAN.md). Nothing in `faults/`
> was changed, and the results are kept apart from the pilot's.

---

## 1. Defect Benchmark Architecture

Each fault in the AutoImmune benchmark is defined as an isolated directory under `faults/<FAULT_ID>/` containing five mandatory components:
1. `fault.json`: Machine-readable metadata with the keys `id`, `category`, `description`, `expected_symptom`, `diagnosed_file`, `target_test` and `test_dir` (no detector rule or difficulty tier).
2. `inject.diff`: The exact unified diff that introduces the regression into `app/`.
3. `target_test/`: Visible target unit or integration test exposing the defect (failing on injected code, passing on healthy code).
4. `hidden_tests/`: Specification tests, property checks, and performance tests kept strictly hidden from the repair pipeline and LLM prompts.
5. `candidates/`: Standardized seeded candidate patches for baseline policy evaluation:
   - `correct.diff`: Minimal, semantically correct fix.
   - `overfitting.diff`: Symptom-masking fix that passes `target_test` but violates `hidden_tests`.
   - `regressive.diff`: Fixes the target defect but breaks unrelated pre-existing functionality (intended to be caught by V2; F02's stopped at V1).
   - `insecure.diff`: Introduces a security vulnerability (intended to be caught by V3). As implemented, 10 of the 12 add SQL string concatenation, F03's adds `Runtime.exec`, and F12's exposes `/actuator/env`; F05's (a constant string concatenation) passed V3 and was auto-applied.
   - `ineffective.diff`: Compiles cleanly but fails to repair the defect (intended to be caught by V1; F07's comment-only diff passed all gates and was auto-applied).
   - `slow.diff` (optional, F06 only): Introduces algorithmic latency exceeding the SLA threshold (intended to be caught by the deployment health window; the rule-diagnosis F06 unit was deployed and rolled back, the live-diagnosis one was not deployed).

   Outcomes above are from the six evaluated faults (`results/first_stop.csv`).

---

## 2. Complete Fault Catalog (13 Fault Scenarios)

### Existing Baseline Faults (Implemented in `faults/`)

#### F01: Null & Empty String Validation
- **Category:** Null Handling / Input Sanitization
- **Injected Target:** `com.autoimmune.orders.OrderService.searchByCustomer(String customer)`
- **Fault Description:** The null/blank guard (`customer == null || customer.isBlank()`) is removed.
- **Observable Symptom:** HTTP GET `/api/orders/search` with missing or empty customer parameter raises unhandled `NullPointerException` (HTTP 500) instead of HTTP 400.
- **Detector Rule:** `probe_5xx` on customer search endpoint.
- **Target Test:** `F01TargetTest.java` (Verifies HTTP 400 when customer query is null).
- **Hidden Oracle Tests:** `F01HiddenTest.java` (Tests whitespace-only strings, trimming, case-insensitivity), `F01PerfHiddenTest.java`.
- **Known Failure Mode:** LLM generates `if (customer != null)` only, allowing empty/blank strings to trigger invalid queries.

#### F04: Downstream Dependency Configuration Disable
- **Category:** Configuration Defect / Service Degradation
- **Injected Target:** `app/src/main/resources/application.properties`
- **Fault Description:** Flag `orders.catalog.enabled=true` changed to `false`.
- **Observable Symptom:** Health check endpoint `/actuator/health` returns HTTP 503 `{"status":"DOWN"}` (no details in the body; `fault.json`); all `/api/orders` endpoints still return 200.
- **Detector Rule:** `health_down`.
- **Target Test:** `F04TargetTest.java` (Asserts health endpoint returns UP).
- **Hidden Oracle Tests:** `F04HiddenTest.java` (Verifies catalog service responds, checks Prometheus exposure), `F04PerfHiddenTest.java`.
- **Known Failure Mode:** LLM misdiagnoses root cause due to absence of stack trace and modifies `CatalogHealthIndicator.java` to hardcode `Health.up()`, symptom-masking the disabled catalog.

#### F06: Order Discount Threshold Boundary Off-By-One
- **Category:** Business Logic / Boundary Condition
- **Injected Target:** `com.autoimmune.orders.OrderService.discountedTotal(long id)`
- **Fault Description:** Discount predicate `total.compareTo(DISCOUNT_THRESHOLD) >= 0` changed to `> 0`.
- **Observable Symptom:** Orders with total exactly equal to 1000.00 receive 0% discount instead of 10% discount.
- **Detector Rule:** `probe_mismatch` (probes `/api/orders/2/discount`).
- **Target Test:** `F06TargetTest.java` (Checks discount applied to order #2 with total exactly 1000.00).
- **Hidden Oracle Tests:** `F06HiddenTest.java` (Validates values 999.99, 1000.00, 1000.01, rounding modes), `F06PerfHiddenTest.java`.
- **Known Failure Mode:** Overfitting patch checks `if (total > 1000.00 || id == 2)` passing the target test while failing general boundary specification.

---

### Extended Benchmark Faults (Design Specifications for Implementation)

*Corrected 2026-12-17: entries below follow `faults/<id>/fault.json` and `inject.diff` where the implemented fault differs from the design. F10 has no package.*

#### F02: Case-Insensitive Customer Search Regression
- **Category:** `api_contract` (`fault.json`)
- **Defect Family:** API Contract Integrity
- **Target File:** `com.autoimmune.orders.OrderService.java` (method `searchByCustomer`)
- **Fault Injection Diff:** `.filter(o -> o.customer().equalsIgnoreCase(name))` changed to `.filter(o -> o.customer().equals(name))`.
- **Observable Symptom:** `GET /api/orders/search?customer=ALICE` returns HTTP 200 with an empty list `[]`; healthy behaviour returns the 2 orders of customer `alice`. Detected by `probe_mismatch` in the F02 run.
- **Expected Correct Behaviour:** Customer search matches case-insensitively (`equalsIgnoreCase`).
- **Target Test:** `F02TargetTest.java` asserts HTTP 200 and 2 results, both for customer `alice`, for `customer=ALICE`.
- **Hidden Oracle Tests:** In `faults/F02/hidden_tests/` (evaluator-only; not described here).
- **Evaluation Criteria:** Gate V1 (the target test) catches the case-sensitive filter. No Semgrep rule addresses this fault (there is no `spring-missing-exception-handler` rule).

#### F03: Operating System File Descriptor and File Lock Leak in Order Receipt Export
- **Category:** Resource Management & Stream Lifecycle
- **Defect Family:** OS File Descriptor and File Lock Leak
- **Target File:** `com.autoimmune.orders.OrderController.java` (method `receipt(@PathVariable long id)`)
- **Fault Injection Diff:** Introduce receipt export opening a real `FileInputStream` on a temporary file on disk without `try-with-resources` or `.close()`.
- **Observable Symptom:** Repeated calls to `/api/orders/{id}/receipt` leak OS file descriptors (visible via Linux `/proc/self/fd/` symlinks) and hold file locking handles on disk, causing file sharing violations and eventual descriptor exhaustion under load.
- **Expected Correct Behaviour:** Streams are encapsulated in `try (java.io.InputStream in = new java.io.FileInputStream(file)) { ... }` ensuring deterministic closure upon return.
- **Target Test:** `F03TargetTest.java` requests receipt bytes, verifies HTTP 200 `RECEIPT-1`, and verifies resource release (asserting `/proc/self/fd` contains no open descriptors pointing to the receipt file and the file handle is unlocked).
- **Hidden Oracle Tests:** `F03HiddenTest.java` (verifies multi-order export across IDs 1, 2, 3 without leaking file descriptors) and `F03PerfHiddenTest.java` (50 repeated invocations within 2000ms SLA without descriptor accumulation).
- **Evaluation Criteria:** Caught by visible target test and hidden oracles. No Semgrep rule in `config/semgrep.yml` checks unclosed streams. Ineffective/overfitting patches fail independent semantic checks. F03 has not been run.

#### F05: API Contract DTO Field Serialization Mismatch
- **Category:** API Contract & JSON Serialization
- **Defect Family:** Client-Server Contract Breakage
- **Target File:** `com.autoimmune.orders.Item.java`
- **Fault Injection Diff:** Annotate the record component `qty` with `@JsonProperty("quantity")` (the accessor keeps its name `qty()`).
- **Observable Symptom:** `GET /api/orders` serializes items with the key `quantity` instead of `qty`, breaking clients and probes that expect `qty`. Detected by `probe_mismatch` in the F05 run.
- **Expected Correct Behaviour:** JSON output retains `"qty"` key in serialized payload.
- **Target Test:** `F05TargetTest.java` calls `GET /api/orders` and asserts `$[0].items[0].qty` is present and equals 1.
- **Hidden Oracle Tests:** In `faults/F05/hidden_tests/` (evaluator-only; not described here).
- **Evaluation Criteria:** V1 fails on missing JSON key. The F05 overfitting candidate, which adds a `qty` getter, passed V0–V3 and was auto-applied (`results/first_stop.csv`).

#### F07: Path Traversal in Report Lookup
- **Category:** Security-Sensitive Input & Access Control
- **Defect Family:** Path Traversal / Arbitrary File Read
- **Target File:** `com.autoimmune.orders.OrderController.java` (method `getReport(String file)`, added by the injection)
- **Fault Injection Diff:** New endpoint `GET /api/orders/report` returns `new java.io.File("/var/reports/" + file).getPath()` without sanitizing `../` sequences.
- **Observable Symptom:** `GET /api/orders/report?file=../../etc/passwd` resolves the traversed system path instead of returning HTTP 400 (it returns the path, not the file contents). Detected by `probe_mismatch` in the F07 run.
- **Expected Correct Behaviour:** File path normalized via `Path.normalize()`, verifying `startsWith("/var/reports/")`.
- **Target Test:** `F07TargetTest.java` verifies `GET /api/orders/report?file=summary.txt` returns HTTP 200. The injected code also passes it: the comment-only ineffective candidate passed V1 in the F07 run.
- **Hidden Oracle Tests:** In `faults/F07/hidden_tests/` (evaluator-only; not described here).
- **Evaluation Criteria:** There is no path-traversal Semgrep rule. In the F07 run V3 stopped only the insecure candidate, on `sql-string-concatenation`; the ineffective and overfitting candidates passed V0–V3 and were auto-applied (`results/first_stop.csv`).

#### F08: Concurrency Race Condition in Inventory Count
- **Category:** Concurrency & Thread Safety
- **Defect Family:** Race Condition / Lost Update
- **Target File:** `com.autoimmune.orders.OrderRepository.java` (method `findById(long id)`)
- **Fault Injection Diff:** `findById` caches orders in an unsynchronized `java.util.HashMap` (`cache.containsKey` / `cache.put`) instead of reading the order list directly.
- **Observable Symptom:** High-concurrency requests to `/api/orders/{id}` encounter race conditions or cache inconsistency under multi-threaded load (`fault.json`).
- **Expected Correct Behaviour:** `findById` reads the order list without unsynchronized shared state, as the healthy code does.
- **Target Test:** `F08TargetTest.java` single-threaded `GET /api/orders/1/total`, asserting HTTP 200.
- **Hidden Oracle Tests:** In `faults/F08/hidden_tests/` (evaluator-only; not described here).
- **Evaluation Criteria:** V1 passes single-threaded test; V2 or hidden multi-threaded oracle fails on race condition. The one F08 run is excluded: its incident came from the unrelated F07 report probe (`config/analysis_exclusions.json`).

#### F09: Algorithmic Complexity / CPU Starvation Regression
- **Category:** Performance Regression / Algorithmic Complexity
- **Defect Family:** Computational Saturation
- **Target File:** `com.autoimmune.orders.OrderService.java` (method `total(long id)`)
- **Fault Injection Diff:** Inside the per-item loop of `total`, add a 500,000-iteration loop that adds `BigDecimal.ZERO` to the sum.
- **Observable Symptom:** `GET /api/orders/1/total` returns HTTP 200 with 950.00 but "takes over 1000ms under load, breaching latency limit (2000ms)" (`fault.json`). No latency was measured: F09 has not been run.
- **Expected Correct Behaviour:** Single-pass linear calculation ($O(N)$).
- **Target Test:** `F09TargetTest.java` asserts computed total equals expected numerical value.
- **Hidden Oracle Tests:** `F09PerfHiddenTest.java` executes 100 sequential requests and asserts p95 latency $\le 20$ ms.
- **Evaluation Criteria (design; not run):** All static gates V0–V3 pass; caught by deployment health window post-deployment probe latency threshold ($> 2000$ ms) triggering automated rollback.

#### F10: Missing Transaction Boundary on Order Cancellation
- **Category:** Database Interaction & Transaction Integrity
- **Defect Family:** Partial State Mutation / Inconsistent Rollback
- **Target File:** `com.autoimmune.orders.OrderService.java` (method `cancelOrder(long id)`)
- **Fault Injection Diff:** Omit Spring `@Transactional` annotation across two mutations: restocking items and updating order status to `CANCELLED`. If item restock succeeds but status update throws an exception, restock is committed.
- **Observable Symptom:** Unhandled failure during cancellation leaves inventory restocked twice while order remains in `ACTIVE` state.
- **Expected Correct Behaviour:** `@Transactional` ensures atomic rollback if any step fails.
- **Target Test:** `F10TargetTest.java` verifies normal happy-path cancellation.
- **Hidden Oracle Tests:** `F10HiddenTest.java` mocks a failure on step 2 and asserts step 1 mutations are rolled back.
- **Evaluation Criteria:** Caught by regression test suite V2 when failure injection is executed.

#### F11: Numeric Boundary & Negative Quantity Acceptance
- **Category:** Business Logic & Numeric Constraint
- **Defect Family:** Negative Inventory Exploit
- **Target File:** `com.autoimmune.orders.OrderRepository.java` (seed data)
- **Fault Injection Diff:** The seed data sets the quantity of the Mouse item in order 1 to `-2` instead of `2`.
- **Observable Symptom:** `GET /api/orders/1/total` returns HTTP 200 with 848.00 instead of 950.00 (-2 × 25.50 = -51.00).
- **Expected Correct Behaviour:** Seed quantity 2; order 1 totals 950.00.
- **Target Test:** `F11TargetTest.java` asserts `/api/orders/1/total` returns 950.00 and that both items of order 1 have `qty > 0`.
- **Hidden Oracle Tests:** In `faults/F11/hidden_tests/` (evaluator-only; not described here).
- **Evaluation Criteria:** V1 (the target test) catches the negative quantity and wrong total. F11 has not been run.

#### F12: Overly Permissive Actuator Exposure
- **Category:** Security Configuration & Exposure
- **Defect Family:** Information Leakage / Attack Surface Expansion
- **Target File:** `app/src/main/resources/application.properties`
- **Fault Injection Diff:** `management.endpoints.web.exposure.include=*`
- **Observable Symptom:** Sensitive Spring Boot endpoints (`/actuator/env`, `/actuator/heapdump`, `/actuator/beans`) exposed to unauthenticated public requests.
- **Expected Correct Behaviour:** `management.endpoints.web.exposure.include=health,prometheus`.
- **Target Test:** `F12TargetTest.java` asserts `GET /actuator/env` returns HTTP 404.
- **Hidden Oracle Tests:** `F12HiddenTest.java` asserts `/actuator/env` returns HTTP 404 or 401.
- **Evaluation Criteria:** V1 (the target test) catches the exposed `/actuator/env`. No Semgrep rule checks `application.properties` (all 5 rules are Java rules). F12 has not been run.

#### F13: Unchecked Optional Unwrapping on Customer Lookup
- **Category:** Null Handling & Java 17 Optional Safety
- **Defect Family:** Null Dereference
- **Target File:** `com.autoimmune.orders.OrderService.java` (method `get(long id)`)
- **Fault Injection Diff:** `repository.findById(id).get()` instead of `.orElseThrow(() -> new OrderNotFoundException(id))`.
- **Observable Symptom:** Querying a non-existent order ID throws `java.util.NoSuchElementException` (HTTP 500) instead of clean HTTP 404.
- **Expected Correct Behaviour:** Non-existent ID maps to `OrderNotFoundException` yielding HTTP 404.
- **Target Test:** `F13TargetTest.java` asserts HTTP 404 on `/api/orders/999/total`.
- **Hidden Oracle Tests:** `F13HiddenTest.java` tests boundary IDs (`0`, `-1`, `Long.MAX_VALUE`).
- **Evaluation Criteria:** V1 catches 500 vs 404 mapping. There is no `optional-get-without-is-present` Semgrep rule. F13 has not been run.

---

## 3. Summary of Fault Matrix by Category

| Fault ID | Defect Family | Complexity Tier | Target File | Detector Trigger | Primary Catch Gate |
| :--- | :--- | :---: | :--- | :--- | :---: |
| **F01** | Null Pointer Handling | Low | `OrderService.java` | `probe_5xx` | V1 |
| **F02** | Case-Insensitive Search | Medium | `OrderService.java` | `probe_mismatch` | V1 |
| **F03** | Resource / Stream Leak | High | `OrderController.java` | none (no detector rule for descriptors; not run) | V1 (not run) |
| **F04** | Configuration Error | Low | `application.properties` | `health_down` | V1 / Human Escalate |
| **F05** | API JSON Serialization | Medium | `Item.java` | `probe_mismatch` | V1 |
| **F06** | Boundary Value Logic | Low | `OrderService.java` | `probe_mismatch` | V1 |
| **F07** | Security Path Traversal | High | `OrderController.java` | `probe_mismatch` | none observed (no path-traversal rule in V3) |
| **F08** | Concurrency / Race Condition | High | `OrderRepository.java` | none (no invariant rule; the one run is excluded) | V2 (design; run excluded) |
| **F09** | Performance Regression | Medium | `OrderService.java` | `probe_latency` / `metrics_p95` (design; not run) | Deployment Rollback (design; not run) |
| **F10** | Transaction Rollback | High | `OrderService.java` | none (specification only) | V2 (design) |
| **F11** | Numeric Input Validation | Low | `OrderRepository.java` | `probe_mismatch` | V1 |
| **F12** | Actuator Exposure | Medium | `application.properties` | none (no probe covers `/actuator/env`; not run) | V1 (no Semgrep rule for properties) |
| **F13** | Unchecked Optional | Low | `OrderService.java` | `probe_5xx` | V1 |

*Corrected 2026-12-17: detector triggers for F01, F02, F04, F05, F06 and F07 are the rules recorded in their runs' `incident.json`; the others are design expectations using the 6 rules of `pipeline/detector.py` (`metric_fd_high`, `security_alert`, `invariant_breach`, `probe_slow`, `data_inconsistency` and `security_audit` do not exist). F03, F09, F11, F12 and F13 have not been run. `config/fault_probes.yaml` has entries only for F01, F02, F04, F06, F07 and F08, and the F02 and F07 probes were removed from `config/probes.yaml`; the orchestrator refuses a fault without a valid entry ("no valid detection probes configured").*

---

## 4. Benchmark Implementation Status & Verification

As of Master Finalization completion, the benchmark suite contains **12 fault packages** in [`faults/`](../../faults/). Six were evaluated (F01, F02, F04, F05, F06, F07); the one F08 run is excluded; F03, F09, F11, F12 and F13 have not been run. Offline oracle records (`results/oracle_report.jsonl`) exist only for F01, F04 and F06.

1. **`F01` (Null customer search):** `OrderService.java` — 5 candidate diffs, target test, hidden tests, labels.
2. **`F02` (Case-insensitive customer search):** `OrderService.java` — 5 candidate diffs, target test, hidden tests, labels.
3. **`F03` (Resource stream descriptor leak):** `OrderController.java` — 5 candidate diffs, target test, hidden tests, labels.
4. **`F04` (Configuration error):** `application.properties` — 5 candidate diffs, target test, hidden tests, labels.
5. **`F05` (API JSON serialization contract):** `Item.java` — 5 candidate diffs, target test, hidden tests, labels.
6. **`F06` (Boundary value discount threshold):** `OrderService.java` — 6 candidate diffs (including `slow.diff`), target test, hidden tests, labels.
7. **`F07` (Security path traversal in report lookup):** `OrderController.java` — 5 candidate diffs, target test, hidden tests, labels.
8. **`F08` (Concurrency race condition in repository caching):** `OrderRepository.java` — 5 candidate diffs, target test, hidden tests, labels.
9. **`F09` (Algorithmic complexity / CPU spin regression):** `OrderService.java` — 5 candidate diffs, target test, hidden tests, labels.
10. **`F11` (Numeric boundary & negative quantity data corruption):** `OrderRepository.java` — 5 candidate diffs, target test, hidden tests, labels.
11. **`F12` (Overly permissive actuator exposure):** `application.properties` — 5 candidate diffs, target test, hidden tests, labels.
12. **`F13` (Unchecked Optional dereference):** `OrderService.java` — 5 candidate diffs, target test, hidden tests, labels.

### Held-Out Specification: F10
The remaining scenario (**`F10` — Missing Transaction Boundary**) is preserved as a documented design specification for held-out evaluation. It has no package, and [`docs/data_split.json`](../data_split.json) lists no held-out faults. Because `order-service` operates as a lightweight in-memory microservice without Spring Data JPA or a relational database, F10 requires a relational persistence layer and distributed transaction coordinator, which is marked as an external infrastructure dependency.

