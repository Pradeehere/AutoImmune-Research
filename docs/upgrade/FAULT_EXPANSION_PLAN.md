# Fault coverage

For the project team and reviewers. State of 21 December 2026.

**All 12 faults are supported by a separate experiment version, `faults-v2`.** The published pilot still supports three of them from start to end. Its configuration, results and defaults are unchanged, so old results stay reproducible.

| | Published pilot | `--experiment faults-v2` |
|---|---|---|
| Works from start to end | F01, F04, F06 | all 12, see the results below |
| Accepted but never noticed | F08: "no incident within 60s" | – |
| Refused before anything changes | F02, F03, F05, F07, F09, F11, F12, F13 | – |
| Results go to | `runs/`, `results/` | `post_freeze/faults-v2/` only |

```powershell
.\.venv\Scripts\python -m pipeline run --fault F08 --diag-mode rule --patch-mode scripted --experiment faults-v2
```

## Results

The runs for all 12 faults are in progress. Finished runs are in `post_freeze/faults-v2/runs/`; F03 and F08, which the pilot could not find, were detected, repaired and promoted.

## What was missing, and what was added

One request per check can't show a leak, a race or a slow route, and the pilot chose its probes by fault number. The new version uses the same eight probes and three extra signals for every fault, so nothing tells it which fault was planted.

| Fault | Why the pilot can't find it | How faults-v2 finds it |
|---|---|---|
| F02 case-sensitive search | No probe searches in capitals | Search for `ALICE` must give the same orders |
| F03 leaked file handle | One request looks healthy | Open files must not grow during 40 requests |
| F05 renamed JSON field | Not in the list of accepted faults | The search answer is compared field by field |
| F07 path traversal | Its probe had caused false alarms: the healthy service has no such route | The path must stay closed: 400 and 404 are both right |
| F08 race between requests | Requests never overlap | Three threads use the lookup at once, 20,000 rounds, in an isolated copy |
| F09 slow total | Far below the fixed limit of 2 seconds | Time per request compared with the healthy version in the same run |
| F11 negative quantity | Not in the list of accepted faults | The exact total of order 1 |
| F12 open configuration endpoint | No probe asks for something that must be closed | `/actuator/env` must give 404. What it shows is never recorded, because the model reads the incident |
| F13 missing order gives an error | No probe asks for an order that doesn't exist | The answer must be 404, not 500 |

F01, F04 and F06 are found by the same signals as in the pilot.

## Three target tests were wrong

A target test must fail on the faulty code. Otherwise a patch that changes nothing passes gate V1. The published tests of F07, F08 and F09 pass on the faulty code. faults-v2 has its own tests for these three, and it proves for every run that the target test fails first. All 12 are confirmed.

This doesn't change the pilot's figures. It does explain one of them: F07 is the only one of the three that the pilot evaluated, and its deliberately useless patch passed every gate there.

## Limits

- The signals were designed knowing these 12 faults. Finding all of them checks the method. It says nothing about the rate for unknown faults.
- The patches are the scripted ones from the pilot, not AI-written.
- A leak is seen on one watched route only, and a race in one watched object only.
- The experiment isn't part of the paper. Adding it there is a decision for the authors.

## Adding another fault

1. Add `faults/F14/` with the injected change, target test, hidden tests and candidates, as in the other folders.
2. Record the healthy answer if a new probe is needed, and add it to `experiments/<new version>/experiment.yaml`. Never edit `config/` or `experiments/faults-v2/`: earlier results refer to their hashes.
3. Run it with `--experiment <new version>`. If the target test passes on the faulty code, gate V1 ends as an error for every patch.
4. Repeat the healthy watch: `python tools/healthy_watch.py --experiment <new version> --seconds 300 --rps 20`. It must raise no incident.
