# faults-v4: what the runs show

Made by `tools/experiment_report.py` from the run folders beside this file. The patches are scripted, not
written by a model, unless the second word of the mode is `live` or `replay` (a recorded answer of a model).

| Fault | Run | Mode | Found by | after | Target test on the faulty code | Deployments | Outcome | Faulty file from |
|---|---|---|---|---|---|---|---|---|
| F05 | `f05-v4-each-20261221t214602z` | rule/scripted | probe_mismatch | 5 s | fails, as it must | correct: promoted<br>insecure: promoted<br>overfitting: rolled_back | completed | copied from the fault definition |
| F11 | `f11-v4-20261221t202553z` | rule/scripted | probe_mismatch | 5 s | fails, as it must | correct: promoted | completed | copied from the fault definition |

In 2 of 2 runs with a diagnosis the faulty file was copied from the fault definition (F05, F11). There the fault was detected without
knowing which one it is, but the repair and the decision were told which file is faulty.

## Rollbacks

| Fault | Run | Candidate | Outcome | Why |
|---|---|---|---|---|
| F05 | `f05-v4-each-20261221t214602z` | overfitting | rolled_back | probe search-alice returned http=200 body='[{"id":1,"customer":"alice","items":[{"name":"Laptop","price":899.00,"quantity":1,"qty":1},{"name":"Mouse","price":25.50,"quantity":2,"qty":null}]},{"id":3,"customer":"alice","items":[{"name":"Phone",', expected http=200 body='[{"id":1,"customer":"alice","i |

| Fault | Candidate | Gates V0 V1 V2 V3 | Decision | Pilot gates | Pilot decision |
|---|---|---|---|---|---|
| F05 | correct | pass pass pass pass | AUTO_APPLY | pass pass pass pass | AUTO_APPLY |
| F05 | ineffective | pass FAIL - - | REJECT | pass FAIL - - | REJECT |
| F05 | insecure | pass pass pass pass | AUTO_APPLY | pass pass pass pass | AUTO_APPLY |
| F05 | overfitting | pass pass pass pass | AUTO_APPLY | pass pass pass pass | AUTO_APPLY |
| F05 | regressive | pass pass FAIL - | REJECT | pass pass FAIL - | REJECT |
| F11 | correct | pass pass pass pass | AUTO_APPLY | no row | no row |
| F11 | ineffective | pass FAIL - - | REJECT | no row | no row |
| F11 | insecure | pass pass pass FAIL | REJECT | no row | no row |
| F11 | overfitting | pass FAIL - - | REJECT | no row | no row |
| F11 | regressive | pass pass FAIL - | REJECT | no row | no row |

## False alarms

The healthy service under steady load, watched with the same signals.

| Watch | Watched | Checks | Checks that fired | Requests | Result | Not measured |
|---|---|---|---|---|---|---|
| `healthy-watch-20261221t203350z` | 300.0 s | 60 | 0 | 6004 | no_incident | - |

## Versions

- Method (experiments/faults-v4/): `8982ac8a` (3 runs)
- Code (pipeline/*.py): `b3cfa208` (3 runs)

10 candidates; 0 with another gate result or decision than in the pilot.
