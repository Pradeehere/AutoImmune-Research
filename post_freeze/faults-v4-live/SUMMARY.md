# faults-v4: what the runs show

Made by `tools/experiment_report.py` from the run folders beside this file. The patches are scripted, not
written by a model, unless the second word of the mode is `live` or `replay` (a recorded answer of a model).

| Fault | Run | Mode | Found by | after | Target test on the faulty code | Deployments | Outcome | Faulty file from |
|---|---|---|---|---|---|---|---|---|
| F01 | `f01-v4-live-20261221t204818z` | live/live | probe_5xx | 5 s | fails, as it must | F01-live-1-6cb58987: promoted | completed | a model |
| F06 | `f06-v4-live-20261221t203903z` | live/live | probe_mismatch | 5 s | fails, as it must | none | completed | a model |
| F13 | `f13-v4-live-20261221t204124z` | live/live | probe_5xx | 6 s | fails, as it must | F13-live-1-df5e6ca3: promoted | completed | a model |

| Fault | Candidate | Gates V0 V1 V2 V3 | Decision | Pilot gates | Pilot decision |
|---|---|---|---|---|---|
| F01 | F01-live-1-6cb58987 | pass pass pass pass | AUTO_APPLY | no row | no row |
| F01 | F01-live-2-55d14ab3 | pass pass pass pass | ESCALATE | no row | no row |
| F06 | F06-live-1-63f14316 | FAIL - - - | REJECT | no row | no row |
| F13 | F13-live-1-df5e6ca3 | pass pass pass pass | AUTO_APPLY | no row | no row |

## Versions

- Method (experiments/faults-v4/): `8982ac8a` (3 runs)
- Code (pipeline/*.py): `b3cfa208` (3 runs)

4 candidates; 0 with another gate result or decision than in the pilot.
