# Research integrity

For the project team and examiners. It says what this upgrade did to the research, and what the published results can and can't support. Checked on 21 December 2026.

## Summary

- **Two published tables were updated, with the owner's approval of 21 December 2026.** `pilot_report.md` and `runs.csv` now include one interrupted run. No rate or conclusion changed.
- **The evidence itself is unchanged.** One file was added: `recovery.json`, which records that run as interrupted. All other files in `runs/` and `cache/` are byte for byte what they were.
- **The experiment is the same.** Fault detection, gates V0 to V3, the overfitting check, the decision rules, their thresholds, the faults, the order-service app and `analyse.py` are unchanged.
- No live AI run was made during the upgrade.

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

## What the console says now

- It no longer shows a green "ANALYSE: PASS" from an old export. It shows "PASS at export", or "OUTDATED" when the code changed since then.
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

The Java update in `experiments/java-deps-v2/` is a separate version and isn't used. It would change the app under test, so the gates would have to be compared before it is adopted.

## What the results support

| You can say | You can't say |
|---|---|
| In this pilot, passing every gate did not guarantee a correct patch: 2 of the 5 AI patches that the policy would apply automatically were wrong | How often this happens in general |
| Each gate stopped some bad patches that the earlier gates let through | That the gates are complete |
| One AI-written fix for F06 was deployed, promoted and labelled correct by the independent check | That the system repairs faults reliably |
| Rollback works on a planted slow patch | That a real bad release has been caught: all 3 recorded rollbacks were staged |
| Hidden tests were never shown to the pipeline | That the labels are final: the second reviewer's check is still open |

The sample is small: 52 AI-written and 47 hand-built patches, on six faults.

## Private material

- Hidden tests and label files stay out of Git, out of the sandbox and out of the web files.
- The public data file contains no user paths, email addresses or keys.
- It does contain each patch's label from the independent check. The team decided that on 17 December 2026. Anyone who can open the console can read those labels, so don't reuse these faults to test a system that can see them.
