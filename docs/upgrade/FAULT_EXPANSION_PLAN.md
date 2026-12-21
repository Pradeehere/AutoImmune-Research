# Fault coverage: what is supported, what is not, and how to extend it

Status: **plan only. Nothing here is enabled.** Adding a probe changes the health window of every run, so each step is a
change of experimental method. It needs explicit approval and its own configuration version (see "How it would be added").

## Today

`config/fault_probes.yaml` decides which faults `python -m pipeline run --fault ...` accepts.

| Fault | Accepted | Detected by |
|---|---|---|
| F01 null error | yes | probe `search-no-customer` answers 500 instead of 400 |
| F04 configuration | yes | `/actuator/health` is DOWN |
| F06 business logic | yes | probe `order2-discount-at-threshold` answers 1000.00 instead of 900.00 |
| F08 concurrency | yes, by health and metrics only | no probe exercises the race. **Tried on 21 December 2026: "no incident within 60s"**; the run stopped and the healthy app was restored |
| F02, F03, F05, F07, F09, F11, F12, F13 | no: refused before any container changes | see below |

All 12 faults have an injected change, a visible target test, hidden tests and five scripted candidates, so V0 to V3 and
the offline oracle work for every one of them. What is missing for the eight is **detection in a running service**.

## The eight unsupported faults

Two of them need no new probe, two need one simple probe each, and four need more than a probe.

### F11 negative quantity (group 1: an existing probe already sees it)

| | |
|---|---|
| Why it is unsupported | no entry in `config/fault_probes.yaml` |
| Anomaly | order 1 is stored with quantity -2, so its total is wrong |
| Signal | probe `order1-total` (exists) |
| Healthy / faulty | `950.00` / `848.00`, both HTTP 200 |
| Target test | `F11TargetTest`: total of order 1 and its item quantity |
| Detector test needed | one bad observation fires `probe_mismatch`; the healthy value fires nothing |
| False-positive risk | very low: a fixed value from fixed data |

### F05 renamed JSON field (group 1)

| | |
|---|---|
| Why it is unsupported | no entry in `config/fault_probes.yaml` |
| Anomaly | items are serialised with `quantity` instead of `qty` |
| Signal | probe `search-alice` (exists) compares the whole JSON body, which contains `qty` |
| Healthy / faulty | the recorded body / the same body with the renamed key |
| Target test | `F05TargetTest`: `GET /api/orders` keeps `qty` |
| Detector test needed | a renamed key fires `probe_mismatch`; a different key order does not |
| False-positive risk | low: the comparison is on JSON values, not on text |

### F02 case-sensitive search (group 2: one new probe)

| | |
|---|---|
| Why it is unsupported | its probe `search-alice-uppercase` was removed from `config/probes.yaml` together with F07's |
| Anomaly | `customer=ALICE` finds nothing |
| Signal | new probe `/api/orders/search?customer=ALICE` with the body of `search-alice` |
| Healthy / faulty | two orders / `[]`, both HTTP 200 |
| Target test | `F02TargetTest` |
| Detector test needed | an empty list fires `probe_mismatch` |
| False-positive risk | low; the healthy body must be recorded from the baseline, as the present probes were |

### F13 missing order answers 500 (group 2)

| | |
|---|---|
| Why it is unsupported | no probe asks for an order that does not exist |
| Anomaly | `Optional.get()` throws, so the client gets 500 instead of 404 |
| Signal | new probe `/api/orders/999/total` expecting status 404 |
| Healthy / faulty | 404 / 500 |
| Target test | `F13TargetTest` |
| Detector test needed | 500 fires `probe_5xx`; the expected 404 fires nothing and does not count towards the 5xx share |
| False-positive risk | low; the probe adds expected 404 answers to the metrics window |

### F12 exposed actuator endpoints (group 3: the probe itself needs care)

| | |
|---|---|
| Why it is unsupported | no probe looks at an endpoint that must stay closed |
| Anomaly | `/actuator/env` is reachable |
| Signal | new probe expecting status 404, **without recording the body** |
| Healthy / faulty | 404 / 200 with configuration values |
| Work first | the detector copies the answer into the incident, and the incident goes to the model prompt. Configuration values must never travel that way, so a probe needs a "status only" mode that drops the body |
| Target test | `F12TargetTest` |
| Detector test needed | 200 fires `probe_mismatch`, and neither `incident.json` nor the prompt contains the body |
| False-positive risk | low |

### F07 path traversal (group 3)

| | |
|---|---|
| Why it is unsupported | its probe caused false rollbacks and was removed: the healthy baseline has no `/api/orders/report` route and answers 404, while a repaired service may answer 400 |
| Anomaly | the raw file name is joined to a directory |
| Signal | the answer to `file=../../etc/passwd` |
| Healthy / faulty | 404 (no route) or 400 (refused) / 200 with the joined path |
| Work first | a probe must accept a **set** of statuses, or detection and the health window must use separate expectations |
| Target test | `F07TargetTest` |
| Detector test needed | 200 fires; 400 and 404 do not |
| False-positive risk | high with a single expected status (this already happened), low with a set |

### F09 slow total (group 4: needs load and calibration)

| | |
|---|---|
| Why it is unsupported | a single request stays far below the 2000 ms limit |
| Anomaly | 500,000 needless additions per item |
| Signal | latency under load: `metrics_p95` with enough requests, or a relative limit against the recorded baseline |
| Healthy / faulty | the right total in both cases; only the time differs |
| Work first | generate a fixed load during detection and in the health window; choose the limit from repeated healthy runs on the machine used |
| Target test | `F09TargetTest` (asks for the total) |
| Detector test needed | recorded healthy runs never fire; recorded faulty runs do, on a slow and a fast machine |
| False-positive risk | high: time depends on the machine and on what else runs |

### F03 leaked file handle (group 4)

| | |
|---|---|
| Why it is unsupported | one request looks healthy; only the number of open files grows |
| Anomaly | `/api/orders/{id}/receipt` never closes its stream |
| Signal | `process_files_open_files` growing over repeated requests |
| Healthy / faulty | flat / one more per request until garbage collection |
| Work first | a new rule that compares the trend with the number of requests; the healthy baseline has no receipt route, so the probe needs F07's status set as well |
| Target test | `F03TargetTest` (Linux `/proc/self/fd`, or a delete that fails on Windows) |
| Detector test needed | growth with requests fires; growth without requests, or a drop after collection, does not |
| False-positive risk | medium: connections and class loading also open files |

## How it would be added

1. Leave `config/probes.yaml`, `config/fault_probes.yaml` and `config/decision.yaml` untouched: the published pilot used them.
2. Add `config/experiments/faults-v2/` with its own probe list, mapping and limits, chosen with a new
   `--experiment faults-v2` option. The run records the experiment name and the digest of its configuration.
3. Record every healthy value from the baseline image, as was done on 2026-10-19 for the present probes.
4. Before any fault is accepted: 20 healthy watch periods without an incident, 5 injected runs with one, and one full
   promote and one full rollback.
5. Write results to a new `post_freeze/` set. Never merge them into the pilot tables.

| Step | Faults | New code | Expected effort |
|---|---|---|---|
| 1 | F11, F05 | experiment option only | small |
| 2 | F02, F13 | two probes | small |
| 3 | F12, F07 | status-only probes, status sets | medium |
| 4 | F09, F03 | load generation, one new rule, calibration | large |

F08 belongs to step 4 too: it needs parallel requests and a check that every answer is right.

**Decision needed:** whether to start with step 1, and whether the new set should count in the paper.
