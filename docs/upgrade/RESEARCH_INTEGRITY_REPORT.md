# Research integrity

For the project team and examiners. It says what this upgrade did to the research, and what the published results can and can't support. Checked on 21 December 2026.

## Summary

- **Two published tables were updated, with the owner's approval of 21 December 2026.** `pilot_report.md` and `runs.csv` now include one interrupted run. No rate or conclusion changed.
- **The evidence itself is unchanged.** One file was added: `recovery.json`, which records that run as interrupted. All other files in `runs/` and `cache/` are byte for byte what they were.
- **The pilot's method is the same.** Its fault detection, gates V0 to V3, overfitting check, decision rules, thresholds, faults and `analyse.py` are unchanged. `python -m pipeline run` still uses that method.
- **One default did change: where a run is stored.** New runs go to `lab/`, so that a demonstration can't add rows to the published evidence by accident. `--data-dir .` adds to it on purpose.
- **Everything new has its own version.** The method that finds all 12 faults is `faults-v3`, with its own folder for results. The libraries of the service were updated; the old ones are kept as `pilot-v1`.
- New live AI runs are stored apart from the pilot as well, see [New experiment data](#new-experiment-data).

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

## What the console says now

- It no longer shows a green "ANALYSE: PASS" from an old export. It shows "PASS at export", or "OUTDATED" when there are newer runs or the evidence file changed since then. A change of the code alone doesn't show there; `analyse.py --check` finds that.
- The research pages say that they show recorded evidence and nothing live.
- Rule-based runs with hand-built patches are named that way everywhere. AI-written and hand-built patches are never added together.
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
| `faults-v3` | Hand-built patches for all 12 faults, found with the new signals | `post_freeze/faults-v3/` |
| `faults-v2` | The first attempt at that method: three trial runs (F03, F08 and an interrupted F09), kept unchanged | `post_freeze/faults-v2/` |

- The pipeline refuses to write such a run into the pilot's `runs/` or `results/`, and refuses to put two methods into one folder. `analyse.py` doesn't read them.
- Five parts of the method differ from the pilot: detection, gate V1, the security rules of gate V3, the overfitting check and the health window. **Never add these rows to the pilot's**, not even for the same fault.
- **Why there are two versions:** in `faults-v2`, F03's insecure patch passed gate V3, and a review found weaknesses in the overfitting check and the measurements. They were corrected in `faults-v3`, which has a new name because the results aren't comparable. The security rules were therefore written after that patch had been seen: that it is stopped now shows that the gap is closed, not how many unknown problems the rules find.
- Approvals in these runs were given by a test script and are recorded as `scripted_test`, not as a person's decision.

## What the results support

| You can say | You can't say |
|---|---|
| In this pilot, passing every gate did not guarantee a correct patch: 2 of the 5 AI patches that the policy would apply automatically were wrong | How often this happens in general |
| Each gate stopped some bad patches that the earlier gates let through | That the gates are complete |
| Three AI-written fixes were deployed and promoted. The independent check labels the one for F06 correct and the ones for F01 and F04 wrong | That the system repairs faults reliably |
| Rollback works on a planted slow patch | That a real bad release has been caught: all 3 recorded rollbacks were staged |
| Hidden tests were never shown to the pipeline | That the labels are final: the second reviewer's check is still open |

The sample is small: 52 AI-written and 47 hand-built patches, on six faults.

## Private material

- Hidden tests and label files stay out of Git, out of the sandbox and out of the web files.
- The public data file contains no user paths, email addresses or keys.
- It does contain each patch's label from the independent check. The team decided that on 17 December 2026. Anyone who can open the console can read those labels, so don't reuse these faults to test a system that can see them.
