# faults-v2: all 12 faults, found without knowing which one was planted

The published pilot runs 3 of the 12 faults from start to finish (F01, F04, F06). F08 is accepted but was never noticed,
and the other eight are refused because no probe shows them. One request per check cannot show a leak, a race or a slow
route. This version closes that gap **as a separate method**. The pilot's configuration, results and defaults are unchanged: without `--experiment`
the pipeline does exactly what it did before.

```powershell
.\.venv\Scripts\python.exe -m pipeline run --fault F08 --diag-mode rule --patch-mode scripted --experiment faults-v2
```

Results go to `post_freeze/faults-v2/`. The pipeline refuses to write them into the pilot's `runs/` and `results/`.
Never pool them with the pilot's rows: detection, gate V1, the overfitting check and the health window all differ.

## What differs

| | Published pilot | faults-v2 |
|---|---|---|
| Probes used for detection | chosen by fault id (`config/fault_probes.yaml`) | the same 8 for every fault; no setting names a fault |
| Signals | one request per probe, latency, metrics | also parallel load, open files, and overlapping calls of a shared object |
| Slow or not | fixed limit of 2,000 ms | also: 4 times slower than the healthy version, measured in the same run |
| Gate V1 (`gates-v5`) | the target test passes on the patched code | ... and is proven to fail on the faulty code first; without that proof V1 is an error |
| Target tests of F07, F08, F09 | pass on the faulty code too, so they prove nothing | replaced (`target_test/`); all other faults use the published ones |
| Overfitting check (`overfit-v2`) | `==` against a test's value | also `equals`, `compareTo`, `switch`, sets and lookups of such a value |
| Health window (`health-window-v3`) | probes and latency | also the signals above, at the start and at the end; a signal that cannot be measured is not a pass |

Everything is in `experiment.yaml`; `run.json`, `gates.json` and `deploy.json` record its name and hash.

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

## Limits

- The signals were designed knowing the 12 faults. They are used for every fault alike, but the detection rate on these
  12 is a check of the method, not an estimate for unknown faults.
- The candidate patches are the same scripted ones as in the pilot. A model did not write them.
- A leak is seen only on the one watched route, a race only in the one watched object.
