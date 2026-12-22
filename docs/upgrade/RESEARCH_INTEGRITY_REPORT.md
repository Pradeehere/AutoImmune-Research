# Research integrity

For the project team and examiners. It says what this upgrade did to the research, and what the published results can and can't support. Checked on 21 and 22 December 2026.

## Summary

- **Two published tables were updated, with the owner's approval of 21 December 2026.** `pilot_report.md` and `runs.csv` now include one interrupted run. No rate or conclusion changed.
- **The evidence itself is unchanged.** One file was added: `recovery.json`, which records that run as interrupted. All other files in `runs/` and `cache/` are byte for byte what they were.
- **The pilot's method is the same.** Its fault detection, gates V0 to V3, overfitting check, decision rules, thresholds and faults are unchanged, and so is every calculation in `analyse.py`. What did change there is how it archives the previous tables: whenever one of them changes, and under the final name only when the copy is complete. `python -m pipeline run` still uses the pilot's method.
- **One default did change: where a run is stored.** New runs go to `lab/`, so that a demonstration can't add rows to the published evidence by accident. `--data-dir .` adds to it on purpose.
- **Everything new has its own version.** The method with signals for all 12 faults is `faults-v4`, with its own folder for results. [All 12 faults have one finished run](FAULT_EXPANSION_PLAN.md#results), made with its forerunner `faults-v3` and hand-built patches; F11 was repaired with `faults-v4`. The libraries of the service were updated; the old ones are kept as `pilot-v1`.
- New live AI runs are stored apart from the pilot as well, see [New experiment data](#new-experiment-data).
- **The hidden-test check of the hand-built and the new AI-written patches was run on 22 December 2026.** For F07, F12 and F13 the hidden tests can't support the published labels, and for F08 and F09 they can't tell some wrong patches from right ones, see [Labels without a record](#labels-without-a-record). No label was changed.

## Why `analyse.py --check` failed

| | |
|---|---|
| Result before | `STALE` for 2 of 15 files: `pilot_report.md` and `runs.csv` |
| Cause | The run `f01-rule-scripted-20261219t061721z` was interrupted on 19 December, after the tables were made |
| Kind of problem | Old tables, **not damaged evidence** |
| Difference | 76 runs instead of 75, and 23 incomplete instead of 22. No rate, count of candidates or conclusion changes |
| New tables | [`evidence/results_regenerated_2026-12-21/`](evidence/results_regenerated_2026-12-21/); 13 files are identical, 2 differ |
| Check of the new tables | `analyse.py --check --out <that folder>` reports OK |

**Done:** the two files were replaced and `python analyse.py --check` reports `OK: results/ matches the current inputs`. The previous 15 files are in `results/archive/02b636ff13b6/`.

**The console's data was exported again on 21 December, with approval.** It now shows 76 runs, like the tables; before, it showed the export of 16 December with 75. The new file was compared with the old one: it adds the interrupted run and its 2 candidates (243 instead of 241), and the export time and commit changed. The other 75 runs and every table and rate are identical. The previous file is in the git history.

## A mistake during this work, repaired

On 21 December, while recovery was being changed, two automatic tests wrote into real records instead of their own copies:

| Record | What was written | Repair |
|---|---|---|
| `recovery.json` of the interrupted run of 19 December | Two made-up events | Exactly these two were removed. The two real events are still there |
| `run.json` and `recovery.json` of the interrupted trial run in `post_freeze/faults-v2/` | Made-up container details | `run.json` was restored byte for byte from Git and the made-up `recovery.json` was removed. The real recovery ran afterwards and wrote its own record |

No table, rate or label reads these entries. The tests now work on a copy of the project, and `tests/conftest.py` stops any test that would write a recovery record into a real run folder.

## Labels without a record

Every hand-built patch has a label in `faults/<id>/candidates/labels.json`, and each says it comes from the offline check with hidden tests (`oracle-v1`). For F01, F04 and F06 the records of that check exist (`results/oracle_report.jsonl`). **For the 45 patches of the other nine faults there was no record**, and some of their reasons can't be right: they name a test class that doesn't exist (`OrderServiceTest`), or a test that never asks what the reason says.

- **In the pilot this concerns 15 patches** of F02, F05 and F07. Four of them are among the 11 wrong patches that the rules would apply automatically.
- Two of these four labels look too strict. F05's "insecure" patch only joins two fixed texts, and F07's "overfitting" patch refuses the attack. Without them it would be 9 of 18 instead of 11 of 18, so the published figure makes the system look worse, not better.
- **The same two labels matter in the `faults-v3` runs.** F05's "insecure" patch passed every gate there, including V3. F07's "overfitting" patch was chosen and promoted; it refuses every file name that contains `..`. Six of the nine promoted patches labelled correct (F02, F03, F08, F09, F12, F13) also rested on labels without a record, and so did F11's, promoted with `faults-v4`.
- The report `results/pilot_report.md` says that the check was run on every patch. That sentence is written by `analyse.py` whatever the records contain.

**The hidden-test check was run on 22 December 2026**, with `tools/oracle.py` and `oracle-v1`, in a private copy of the project (2 workers, 2,317 s). It checked 65 patches: the 61 hand-built ones of all 12 faults and the 4 AI-written ones of `faults-v4-live`. The detailed report is private and not in Git: `lab/oracle-rerun-20261222/`.

- **Hand-built patches:** 40 of 61 got the same label as published in `labels.json`. Of the other 21, 13 only move between two "wrong" labels (for example incorrect to regressive) and change no conclusion. The material differences:
  - **F13:** its hidden tests don't compile, on every patch and on the healthy service too (checked separately). No F13 patch can be judged, so F13's published labels have no basis in a hidden-test run.
  - **F12:** the patch labelled correct fails a hidden test, and that test fails on the healthy, unpatched service as well (checked separately). The test is defective, and F12's patches can't be judged by it.
  - **F07:** the patches labelled correct and insecure fail the hidden test, because it counts a refused request that ends with an exception as a failure. It passes on the healthy service, which has no such weakness. So F07's hidden test can't judge a patch that refuses the attack this way. It labels the promoted patch (labelled overfitting) incorrect for the same reason.
  - **F08:** the patches labelled ineffective and overfitting pass the hidden tests and get "correct". These hidden tests don't tell them apart from the correct one.
  - **F09:** the patch labelled overfitting passes the hidden tests. The ineffective one gets "slow" instead of "incorrect".
  - **The timing parts of the hidden tests are unreliable.** Run alone on the healthy service, F07's and F12's timing tests failed; in the full check they passed.
- **Promoted hand-built patches** (`faults-v3`, and F11 with `faults-v4`): the hidden tests confirm "correct" for F01, F02, F03, F04, F06, F08, F09 and F11. For F08 and F09 they also pass patches labelled wrong, see above. The promoted patches of F07, F12 and F13 can't be judged by their hidden tests. F05's overfitting patch, deployed and rolled back, is labelled incorrect, which agrees with the rollback.
- **AI-written patches of `faults-v4-live`:**
  - F01, first patch (promoted, applied automatically): correct.
  - F01, second patch (ESCALATE, nobody approved it, never deployed): incorrect. Here the rules kept the wrong patch away from production.
  - F13 (promoted): can't be judged, because F13's hidden tests don't compile.
  - F06 (rejected at V0): invalid, its diff doesn't apply.
  - Of the two AI-written patches deployed with `faults-v4`, one is confirmed correct and one can't be judged. That gives no success rate.
- **What follows for the labels:** for F07, F12 and F13 the hidden tests can't support the published labels. For F08 and F09 they can't tell some wrong patches from right ones. The pilot's figures use the published labels.
- Nothing was changed in the labels, the hidden tests or the published tables. Whether to repair the hidden tests is a decision for the authors; it would need a new oracle version, and the published labels stay as they are.

## What the console says now

- It no longer shows a green "ANALYSE: PASS" from an old export. It shows "PASS at export", or "OUTDATED" when there are newer runs or the evidence file changed since then. A change of the code alone doesn't show there; `analyse.py --check` finds that.
- The research pages say that they show recorded evidence and nothing live.
- Rule-based runs with hand-built patches are named that way everywhere. Counts and rates of AI-written and hand-built patches are never added together. One calculation does use both: the statistical model on the Risk page is fitted on the two groups together. The page says so and shows its scores for each group.
- A value of 0 no longer draws a small bar in the charts.

## Changes that new runs will show

These don't change a decision, but they are visible in new records. Don't mix new runs with the pilot without saying so.

| Change | Where it is recorded |
|---|---|
| The deployed app runs as a normal user with read-only files | `lab_limits` in `deploy.json` |
| The run stores which process owns it | `owner` in `run.json` |
| An interrupted run can be closed by `recover` | `recovery.json` in that run |
| The deployed app has no way out to the network | `lab_network` in `deploy.json` |
| The service uses newer libraries | `service_pom_sha256` in `run.json` |

The Java code of the service, the faults and the tests are the same with the new libraries, and all 11 service tests pass with both. To repeat the pilot with exactly the published libraries, follow [experiments/pilot-v1](../../experiments/pilot-v1/README.md). A run without `service_pom_sha256` is older and used those.

## New experiment data

| Set | What it is | Where |
|---|---|---|
| Live AI runs of 17 December | One run each for F01, F04 and F06 with `openai/gpt-oss-120b` and the pilot's detection. F01's patch was promoted and is correct. **F04's patch was promoted and is wrong.** F06's patch didn't apply and was rejected | [`post_freeze/2026-12-17_live_groq/`](../../post_freeze/2026-12-17_live_groq/README.md) |
| `faults-v3` | Hand-built patches with the new signals: one finished run for each of the 12 faults, 61 patches. All 12 faults were detected; for 9 the patch labelled correct was promoted. The hidden tests confirm 7 of these 9; F12's and F13's can't be judged. [Report](../../post_freeze/faults-v3/SUMMARY.md) | `post_freeze/faults-v3/` |
| `faults-v4` | The same method with a visible test for F11 that a patch can pass. F11 was detected, and its patch labelled correct passed every gate and was promoted; the hidden tests confirm it. A 300 s watch of the healthy service raised no incident. A run of F05 with `--deploy-each` deployed every AUTO_APPLY patch in turn: the overfitting one was rolled back, the correct and the insecure one were promoted. [Report](../../post_freeze/faults-v4/SUMMARY.md) | `post_freeze/faults-v4/` |
| `faults-v4`, live AI runs | One run each for F06, F13 and F01 with `openai/gpt-oss-120b`, the new signals and no approval by anyone. The model's patch was promoted for F13 and F01. By the hidden tests F01's is correct; F13's can't be judged, because F13's hidden tests don't compile. F01's second patch, escalated and never deployed, is incorrect. F06's patch had the right change in a malformed diff and was rejected at V0. [Report](../../post_freeze/faults-v4-live/SUMMARY.md) | `post_freeze/faults-v4-live/` |
| `faults-v2` | The first attempt at that method: three trial runs (F03, F08 and an interrupted F09), kept unchanged | `post_freeze/faults-v2/` |

- The three live runs of 17 December are in no pilot table and not in the console; nor are the three of `faults-v4`. They are too few for a rate, but the wrong patch for F04 belongs in every honest summary: it passed all gates and the overfitting check, and it was deployed without a person.
- The pipeline refuses to write a run of `faults-v2`, `v3` or `v4` into the pilot's `runs/` or `results/`, and refuses to put two methods into one folder. `analyse.py` doesn't read them.
- These runs differ from the pilot in seven ways: the detection, its time limit (240 s instead of 60 s), gate V1, the security rules of gate V3, the overfitting check, the health window and the libraries of the service. **Never add these rows to the pilot's**, not even for the same fault.
- **Why there is a second version:** in `faults-v2`, F03's insecure patch passed gate V3, and a review found weaknesses in the overfitting check and the measurements. They were corrected in `faults-v3`, which has a new name because the results aren't comparable. The security rules were therefore written after that patch had been seen: that it is stopped now shows that the gap is closed, not how many unknown problems the rules find.
- **Why there is a third version:** the published visible test of F11 asks for an address that the service has never had, so no patch can pass it, not even the right one. A review found this while `faults-v3` was already running. Its files were left alone, and `faults-v4` has a corrected test for F11. A test proves that nothing else in the two definitions differs, so the `faults-v3` runs of the other 11 faults count for both. The test doesn't cover the program code; `run.json` records the code of each run.
- **Which code made the 12 runs:** all 12 used method `0d724df1` and code `b3cfa208`, and commit `84d364d` holds both exactly. Their `run.json` names `69cdc47`, the commit before, together with a list of changed files, because the changes were not committed yet when the runs started.
- **The 12 runs don't measure the diagnosis.** In 10 of them, all but F01 and F13, the file was copied from the fault's description (`oracle_localisation`). F01's correct patch won only by its id over an equally long overfitting one, see [Fault coverage](FAULT_EXPANSION_PLAN.md#results). F11's `faults-v4` run copied the file as well. In the three live runs with `faults-v4` the file was not copied: the model named the right file and line for F06, and for F13 and F01 it found them from the error trace. Three runs give no hit rate.
- Approvals in the `faults-v3` runs (F04 and F12) were given by a test script. Their source is recorded as `scripted_test`, which is right. The same records also name the Windows user who ran the script (`user` in `approval.json`, "approved by" in `deploy.json`). That is not a person's decision either.

## What the results support

| You can say | You can't say |
|---|---|
| In this pilot, passing every gate did not guarantee a correct patch: 3 of the 7 AI patches that passed every gate were wrong, and 2 of the 5 that the policy would apply automatically | How often this happens in general |
| Each gate stopped some bad patches that the earlier gates let through | That the gates are complete |
| Three AI-written fixes were deployed and promoted. The independent check labels the one for F06 correct and the ones for F01 and F04 wrong | That the system repairs faults reliably |
| With hand-built patches, the new signals detected all 12 planted faults, and for 10 of them the patch labelled correct was promoted (`faults-v3`, and F11 with `faults-v4`). The hidden tests confirm 8 of these 10 | That the system finds unknown faults or the faulty file: the signals were designed knowing the 12 faults, and in 10 of the 12 `faults-v3` runs and in F11's `faults-v4` run the file was copied from the fault's description. That all 10 are correct: F12's and F13's can't be judged by their hidden tests, and for F08 and F09 the hidden tests also pass patches labelled wrong |
| In three live runs with `faults-v4`, a patch written by the model was promoted without a person for F13 and F01. F06's was rejected at V0 because its diff was malformed. By the hidden tests F01's promoted patch is correct, and F01's second patch, escalated and never deployed, is incorrect | That F13's patch is correct: F13's hidden tests don't compile. Or any success rate: there are three runs |
| One 300 s watch of the healthy service with `faults-v4` raised no incident | How often false alarms happen: one 5-minute watch says little about rare ones |
| Rollback works on a planted slow patch (pilot, and F06 in `faults-v3`). In `faults-v3` the health window also rolled back F05's overfitting patch, which had passed every gate; the hidden tests label it incorrect | That a real bad release has been caught: all 3 recorded rollbacks of the pilot and F06's were staged, and F05's patch was hand-built as a wrong patch, not written by a model |
| Hidden tests were never shown to the pipeline | That the labels are final: the second reviewer's check is still open, and for F07, F12 and F13 the hidden tests can't support the published labels |

The sample is small. The pilot has 52 AI-written and 47 hand-built patches, on six faults; `faults-v3` has 61 hand-built patches, one run per fault, and is never added to the pilot. `faults-v4` has 5 hand-built patches for F11 and 4 AI-written patches from three live runs. The live runs of 17 December fit the table's first line: one of their two deployed patches was wrong.

## Private material

- Hidden tests and label files stay out of Git, out of the sandbox and out of the web files.
- The public data file contains no user paths, email addresses or keys.
- It does contain each patch's label from the independent check. The team decided that on 17 December 2026. Anyone who can open the console can read those labels, so don't reuse these faults to test a system that can see them.
