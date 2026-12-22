# Fault coverage

For the project team and reviewers. State of 22 December 2026.

**A separate experiment version, `faults-v4`, has signals for all 12 faults.** Each of the 12 has one finished run with its forerunner `faults-v3`, and F11 one with `faults-v4`, see [Results](#results). The published pilot supports three of them from start to end. Its configuration, results and defaults are unchanged, so old results stay reproducible.

| | Published pilot | `--experiment faults-v4` |
|---|---|---|
| Works from start to end | F01, F04, F06 | All 12 detected. A patch was promoted for 11 of the 12 (with `faults-v3`, which differs only in F11's test, and F11 with `faults-v4`): the one labelled correct for 10, the one labelled overfitting for F07. F05 was not repaired; see [Results](#results) |
| Found and judged, but never deployed | F02, F05, F07: runs of 11 November that stopped after the gates, with 15 hand-built patches | – |
| Accepted but never noticed | F08: "no incident within 60s" | – |
| Refused today, before anything changes | F02, F03, F05, F07, F09, F11, F12, F13 | – |
| Results go to | `runs/`, `results/` for the published ones; `lab/` for new runs | `post_freeze/faults-v4/`, never the pilot's folders |

```powershell
.\.venv\Scripts\python -m pipeline run --fault F08 --diag-mode rule --patch-mode scripted --experiment faults-v4
```

## Results

**All 12 faults have one finished run each**, made on 21 and 22 December 2026 and stored in `post_freeze/faults-v3/runs/`. The report [`post_freeze/faults-v3/SUMMARY.md`](../../post_freeze/faults-v3/SUMMARY.md), written by `tools/experiment_report.py` from the run folders, lists every run and patch. All 12 runs ended with exit code 0. They used `faults-v3` (method `0d724df1`, code `b3cfa208`, both in commit `84d364d`), rule-based diagnosis and hand-built (scripted) patches: 5 per fault and 6 for F06, which has an extra slow patch. That is 61 patches.

**Every fault was detected by the new signals:**

| Signal | Faults |
|---|---|
| An answer with status 500 (`probe_5xx`) | F01, F13 |
| A wrong answer (`probe_mismatch`) | F02, F05, F06, F07, F11, F12 |
| Open files that keep growing (`resource_growth`) | F03 |
| Health check down (`health_down`) | F04 |
| Wrong answers to overlapping calls (`concurrency_mismatch`) | F08 |
| Slower than the healthy version (`load_slowdown`) | F09 |

**Decisions on the 61 patches:** 42 REJECT (22 at gate V1, 11 at V2, 9 at V3), 5 ESCALATE and 14 AUTO_APPLY.

| Outcome of the run | Faults |
|---|---|
| The patch labelled correct was promoted | F01, F02, F03, F04, F06, F08, F09, F12, F13 |
| The patch labelled overfitting was promoted | F07 |
| The deployed patch was rolled back, and the faulty version was restored | F05 |
| No patch passed the gates | F11 |

What to know when reading them:

- All patches are hand-built, and the diagnosis is rule-based. No AI-written patch is in these 12 runs.
- **The runs don't test the diagnosis.** In 10 of the 12 runs the faulty file was copied from the fault's description (`oracle_localisation`). Only F01 and F13 found it from the stack trace. The runs show detection, gates, decision, deployment and rollback.
- **F01 was decided by the candidate id.** The correct patch and the overfitting one both got AUTO_APPLY with 3 changed lines. The pipeline then takes the first id, and that was the correct one.
- **F04 and F12 needed an approval.** Their correct patch was ESCALATE because it changes `application.properties`, a configuration file. A test script gave the approval (`approval_source: scripted_test`), not a person.
- **F05: the wrong patch was deployed and rolled back.** Three patches passed every gate: those labelled correct, insecure and overfitting. The pipeline chose the overfitting one because it has the fewest changed lines (2). The health window found a wrong search answer (probe `search-alice`) and rolled it back after 21.5 s; the previous version, which has the fault, was restored. The correct patch was not deployed in this run. In [a second run](../../post_freeze/faults-v4/runs/f05-v4-each-20261221t214602z/summary.json) with `faults-v4` and `--deploy-each`, every AUTO_APPLY patch was deployed in turn, shortest first: the overfitting one was rolled back after 5.7 s, and the correct one was promoted. The insecure one was promoted too; the health window doesn't look for security problems.
- **F05's insecure patch passed gate V3.** It only joins two fixed texts into a constant that nothing uses. This label already looked too strict, see [Labels without a record](RESEARCH_INTEGRITY_REPORT.md#labels-without-a-record).
- **F06 was run with `--deploy-each` on purpose**, so both of its AUTO_APPLY patches were deployed in turn. The correct one was promoted, and then the faulty build was put back before the next one. The patch that is slow on purpose took 3,032 ms against a limit of 2,000 ms and was rolled back after 11.9 s.
- **F07: the patch labelled overfitting was promoted.** It has the fewest changed lines (3), so it was chosen over the correct one. It refuses every file name that contains `..`. The hidden-test check labels it incorrect, but F07's hidden test counts a refused request that ends with an exception as a failure and fails the patch labelled correct for the same reason, so it can't judge this patch. This label already looked too strict; no label was changed.
- **F11 was detected, but all 5 patches failed gate V1.** No patch can pass the published visible test of F11, so this was expected, see [Four target tests were wrong](#four-target-tests-were-wrong). With `faults-v4` and the corrected test, F11 was repaired, see below.
- **Insecure patches:** gate V3 stopped 9 of the 12. Those of F11 and F12 were stopped earlier, at V1. F05's passed every gate.
- The pilot judged the same patches for F01, F02 and F04 to F07. Two of those decisions differ now: F07's ineffective patch now fails the new target test at V1, and the new overfitting check sends F06's overfitting patch to a person.
- **The hidden-test check of all 61 hand-built patches was run on 22 December 2026.** It confirms "correct" for the promoted patches of F01, F02, F03, F04, F06, F08 and F09, and labels F05's rolled-back overfitting patch incorrect, which agrees with the rollback. The promoted patches of F07, F12 and F13 can't be judged by their hidden tests. For F08 and F09 the hidden tests also pass patches labelled wrong. Details in [Labels without a record](RESEARCH_INTEGRITY_REPORT.md#labels-without-a-record).
- The runs with `faults-v4` follow below.

**Runs with `faults-v4`.** Made on 22 December 2026 between about 01:55 and 02:25 Indian time (21 December, 20:25 to 20:55 UTC; the run ids carry UTC), with method `8982ac8a` and code `b3cfa208`. Reports: [`post_freeze/faults-v4/SUMMARY.md`](../../post_freeze/faults-v4/SUMMARY.md) and [`post_freeze/faults-v4-live/SUMMARY.md`](../../post_freeze/faults-v4-live/SUMMARY.md).

- **F11 was repaired.** Run `f11-v4-20261221t202553z`, 474 s, rule-based diagnosis and the 5 hand-built patches. The wrong order total was detected (`probe_mismatch`). The patch labelled correct passed every gate, got AUTO_APPLY, was deployed and promoted; the hidden tests confirm it correct. The ineffective and overfitting patches failed V1, the regressive one V2 and the insecure one V3. The faulty file was copied from the fault's description (`oracle_localisation`).
- **One watch of the healthy service raised no incident.** Run `healthy-watch-20261221t203350z`: `order-service:baseline` was watched for 300 s under steady load, 20 requests per second, 6,004 requests and 0 errors. 592 answers with status 400 are searches without a customer; that is the healthy answer. Of 60 checks none fired, the result is `no_incident`, and every signal was measured in every check. One 5-minute watch says little about rare false alarms.
- **Three live AI runs**, in `post_freeze/faults-v4-live/`. The model `openai/gpt-oss-120b`, used through Groq, wrote the diagnosis and the patches (`diag_mode` and `patch_mode` are `live`). Nobody gave an approval: the runs got no answer on stdin.

| Fault | Run, duration | Diagnosis | Patches (3 asked for) | Result |
|---|---|---|---|---|
| F06 | `f06-v4-live-20261221t203903z`, 74 s | Right file and line (top-1) | 1. Its change is the right one (`> 0` to `>= 0`), but the diff is malformed: the hunk header announces 7 lines and 6 follow, and it ends with `*** End of File ***` | Rejected at V0 (`git apply`: corrupt patch). Not repaired |
| F13 | `f13-v4-live-20261221t204124z`, 346 s | Right file and line, found from the error trace (top-1), not copied | 1. The same change as the hand-built correct patch (`orElseThrow` with `OrderNotFoundException`); it also rewrites two unchanged lines around it | All gates and the overfitting check passed, AUTO_APPLY, deployed, promoted after the health window |
| F01 | `f01-v4-live-20261221t204818z`, 355 s | File and line found from the error trace | 2. The first adds the same null and blank check as the hand-built correct patch. The second changes another file, the controller | First: all gates passed, AUTO_APPLY, deployed, promoted. Second: ESCALATE; nobody approved it, so it was not deployed |

- The pipeline doesn't repair a model's diff. Accepting F06's would change the method and need a new version. On 17 December the live patch for F06 didn't apply either.
- **The hidden-test check of 22 December:** F01's promoted patch is correct. F01's second patch, escalated and never deployed, is incorrect, so here the rules kept the wrong patch away from production. F13's promoted patch can't be judged, because F13's hidden tests don't compile, on the healthy service too. F06's patch is invalid: its diff doesn't apply. Of the two deployed AI-written patches, one is confirmed correct and one can't be judged. Three runs give no success rate.
- Unlike the live runs of 17 December, these used the new signals. That the promoted F04 patch of 17 December was wrong still stands.

**All runs together:** all 12 faults were detected. A patch was promoted for 11 of the 12 when F11 is counted with `faults-v4`: the patch labelled correct for 10 (F01, F02, F03, F04, F06, F08, F09, F11 with `faults-v4`, F12, F13), and the patch labelled overfitting for F07, which refuses the attack. F05 was not repaired: a wrong patch passed the gates, was deployed and rolled back. These 12 runs used hand-built patches. The hidden tests confirm 8 of the 10 promoted patches labelled correct; those of F12 and F13, and F07's, can't be judged by them.

## What was missing, and what was added

One request per check can't show a leak, a race or a slow route, and the pilot chose its probes by fault number. The new version uses the same eight probes and three extra signals for every fault, so the detection isn't told which fault was planted.

**The rule-based diagnosis is told.** When an incident has no error trace, it copies the file from the fault's description. That was so in 10 of the 12 runs, all but F01 and F13. They are marked `oracle_localisation` and don't show that the system can find the right file.

| Fault | Why the pilot's method doesn't find it today | How the new version finds it |
|---|---|---|
| F02 case-sensitive search | Its probe, a search in capitals, was removed after the runs of 11 November | Search for `ALICE` must give the same orders |
| F03 leaked file handle | One request looks healthy | Open files must not grow during 40 requests |
| F05 renamed JSON field | Found on 11 November; no longer in the list of accepted faults | The search answer is compared field by field |
| F07 path traversal | Its probe was removed too: it had caused false rollbacks, because the healthy service has no such route | The path must stay closed: 400, 403, 404 and 500 all count as closed |
| F08 race between requests | Requests never overlap | Three threads use the lookup at once, 20,000 rounds, in an isolated copy |
| F09 slow total | Far below the fixed limit of 2 seconds | Time per request compared with the healthy version in the same run |
| F11 negative quantity | Not in the list of accepted faults | The exact total of order 1 |
| F12 open configuration endpoint | No probe asks for something that must be closed | `/actuator/env` must give 404. What it shows is never recorded, because the model reads the incident |
| F13 missing order gives an error | No probe asks for an order that doesn't exist | The answer must be 404, not 500 |

F01, F04 and F06 are found by the same signals as in the pilot.

## Four target tests were wrong

A target test must fail on the faulty code and pass on a correct repair.

- **F07, F08 and F09:** the published tests pass on the faulty code, so a patch that changes nothing passes gate V1. The new version has its own tests for these three, and it proves in every run that the target test fails first.
- **F11:** the published test asks for `GET /api/orders/1`, an address the service has never had. It fails on every patch, the correct one too. `faults-v3` still used it; `faults-v4` has a corrected one.

This doesn't change the pilot's figures. It does explain one of them: F07 is the only one of the four that the pilot evaluated, and its deliberately useless patch passed every gate there.

## Three versions

| Version | Used for | Differs from the one before |
|---|---|---|
| `faults-v2` | Three trial runs on 21 December: F03, F08 and an interrupted F09 | First version with the new signals |
| `faults-v3` | One finished run for each of the 12 faults. F11 could not be repaired with it | Security rules, overfitting check and missing measurements corrected after the trial |
| `faults-v4` | F11's run, the watch of the healthy service, three live AI runs (F06, F13, F01), F05's run with `--deploy-each`, and every later run | Only F11's target test; a test compares the two |

## Limits

- The signals were designed knowing these 12 faults. Finding them checks the method. It says nothing about the rate for unknown faults.
- The patches of the `faults-v3` runs and of F11's `faults-v4` run are the scripted ones from the pilot, not AI-written. Only three runs, with `faults-v4`, used AI-written patches.
- A leak is seen on one watched route only, and a race in one watched object only.
- The overfitting check can still be passed by a special case written another way, for example with nested range checks, a helper method or a route of its own. [Known limitations](KNOWN_LIMITATIONS.md#what-the-system-cant-promise) lists the forms; closing them needs a new experiment version.
- Some target tests are weaker than their fault's description. F08's test only checks that an order is found, not that it is the right one; the health window compares the whole answer. F09's test measures time, so an overloaded computer can fail a correct patch. F07's test tries one path and takes any error as refused.
- Some hidden tests can't judge the patches. F13's don't compile; one of F12's fails on the healthy service as well; F07's counts a refused request that ends with an exception as a failure. For F08 and F09 they pass some patches labelled wrong. Their timing parts are unreliable: run alone on the healthy service, F07's and F12's timing tests failed. So the published labels of F07, F12 and F13 have no support in a hidden-test run. Repairing the hidden tests is a decision for the authors and would need a new oracle version; the published labels stay as they are.
- The experiment isn't part of the paper. Adding it there is a decision for the authors.

## Adding another fault

1. Add `faults/F14/` with the injected change, target test, hidden tests and candidates, as in the other folders.
2. Record the healthy answer if a new probe is needed, and add it to `experiments/<new version>/experiment.yaml`. Never edit `config/`, `experiments/faults-v3/` or `experiments/faults-v4/`: earlier results refer to their hashes.
3. Run it with `--experiment <new version>`. If the target test passes on the faulty code, gate V1 ends as an error for every patch.
4. Repeat the healthy watch: `python tools/healthy_watch.py --experiment <new version> --seconds 300 --rps 20`. It must raise no incident.
