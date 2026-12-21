# faults-v3: all 12 faults, found without knowing which one was planted

> **For new runs use [faults-v4](../faults-v4/README.md).** It is this version with a corrected target test for F11. The
> published F11 test, which this version uses, asks for an address that the service has never had, so no patch can pass it.

The published pilot runs 3 of the 12 faults from start to finish (F01, F04, F06). F08 is accepted but was never noticed,
and the other eight are refused because no probe shows them. One request per check cannot show a leak, a race or a slow
route. This version closes that gap **as a separate method**. The pilot's configuration, results and defaults are unchanged:
without `--experiment` the pipeline uses the pilot's method.

```powershell
.\.venv\Scripts\python -m pipeline run --fault F08 --diag-mode rule --patch-mode scripted --experiment faults-v3
```

Results go to `post_freeze/faults-v3/`. The pipeline refuses to write them into the pilot's `runs/` and `results/`, and it
refuses to put runs of two methods into one folder. Never pool them with the pilot's rows: detection, gates V1 and V3, the
overfitting check and the health window all differ.

## What differs

| | Published pilot | faults-v3 |
|---|---|---|
| Probes used for detection | chosen by fault id (`config/fault_probes.yaml`) | the same 8 for every fault; no setting names a fault |
| Signals | one request per probe, latency, metrics | also parallel load, open files, and overlapping calls of a shared object |
| Slow or not | fixed limit of 2,000 ms | also: one route 4 times slower than the healthy version, measured in the same run against another route of the service. When everything became slower, the load counts as not measured, and only the fixed limit applies |
| Gate V1 (`gates-v6`) | the target test passes on the patched code | ... and is proven to fail on the faulty code first; without that proof V1 is an error |
| Gate V3 | `config/semgrep.yml` | `config/semgrep-v2.yml`: the same problems however the call is written, and two more kinds |
| Target tests of F07, F08, F09 | pass on the faulty code too, so they prove nothing | replaced (`target_test/`); all other faults use the published ones |
| Overfitting check (`overfit-v3`) | `==`, `equals` and `case` against a test's value, on one line | also across lines, through constants, collections, differences, ranges and text matches |
| Health window (`health-window-v4`) | probes and latency | also the signals above, at the start and at the end; a signal that cannot be measured is not a pass |

Everything is in `experiment.yaml`; `run.json`, `gates.json` and `deploy.json` record its name and hash. The hash also covers
the security rules.

## How each fault is found

| Fault | Signal |
|---|---|
| F01 null customer | search without a customer must be refused with 400 |
| F02 case-sensitive search, F05 renamed JSON field | the exact answer of a search |
| F03 open files | open files must not grow during 40 receipts |
| F04 health down | health check |
| F06 discount limit, F11 wrong quantity | exact amounts |
| F07 path traversal, F12 open configuration | a closed door must stay closed; what it shows is never recorded |
| F08 race in the order lookup | 3 threads read orders from a fresh object, 20,000 rounds, in a copy of the running image without a network |
| F09 slow total | time per request on the server, relative to another request of the same service |
| F13 missing order | 404, not 500 |

F08's race exists only while the first requests after a start overlap. Four cold starts with parallel HTTP requests did
not show it once, so it is tested in the isolated copy; the running service is not touched.

## The version before: faults-v2

`faults-v2` was the first attempt, on 21 December 2026. Its three runs (F03, F08 and an interrupted F09) are kept unchanged
in `post_freeze/faults-v2/`, and commit `b634fcc` holds its exact definition. They are not results of this version. They
and a code review showed weaknesses, which this version corrects:

- F03's insecure patch passed gate V3, because the published rule doesn't match `java.lang.Runtime.getRuntime().exec(...)`.
- The overfitting check missed a special case behind a constant collection, a map, a difference or a text match.
- A missing metric counted as "no growth", a slowdown of the whole service as "not slower", and a concurrency probe that
  timed out once was never repeated.

So the security rules were written **after** F03's insecure patch had been seen. That it is caught now shows that the gap is
closed, not how many unknown problems the rules would find.

## Limits

- The signals were designed knowing the 12 faults. They are used for every fault alike, but the detection rate on these
  12 is a check of the method, not an estimate for unknown faults.
- The candidate patches are the same scripted ones as in the pilot. A model did not write them.
- A leak is seen only on the one watched route, a race only in the one watched object.
- The incident of F08 already names the class and method, because the monitor calls exactly that. A correct diagnosis of F08
  is therefore not counted as a hit.
