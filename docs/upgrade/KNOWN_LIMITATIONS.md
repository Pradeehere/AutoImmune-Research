# Known limitations

State on 21 December 2026, after the upgrade. For everyone who runs, presents or continues the project.

## Not tested

| What | Why |
|---|---|
| The GitHub workflows | They were checked for syntax only. Nothing was pushed |
| Installation on a server or in the cloud, and the Kubernetes files | No server or cluster was available |
| A live AI repair with the new version | Live runs need your approval |
| Real phones, Safari and Firefox | Sizes were tested in Chromium only |
| Screen readers | An automatic checker and keyboard checks were used instead |
| More than 120 open event streams, or hours of load | The tests ran on one laptop |
| Second reviewer's check of the patch labels | It needs a second person |

## Works, with limits

| Limit | Effect |
|---|---|
| Only 3 of the 12 faults work from start to end: F01, F04 and F06 | F08 is accepted but isn't detected: it needs parallel requests, and the pipeline sends none. The run stops after 3 minutes with "no incident within 60s" and restores the healthy app. The other 8 are refused with a reason. [FAULT_EXPANSION_PLAN.md](FAULT_EXPANSION_PLAN.md) says what each one needs |
| Releases go to one local container | This isn't a deployment to a live service |
| One release or pipeline run at a time | A second one waits or is refused |
| The worker doesn't start by itself after a restart of the computer | `.\platform.ps1 start` starts it; `status` reports that it is missing |
| Uploaded patches have no diagnosis | They always need a person's approval, even when every check passes |
| Lab containers have a normal network | Only the checks V0 to V3 run without network. A patched app could reach the internet while it is being watched |
| The database container starts as root and then drops its rights | This is how the official PostgreSQL image works |
| The same image must be rebuilt on each computer | There is no image registry |

## Open issues

| Issue | Severity | Next step |
|---|---|---|
| 64 published advisories in the Java libraries of the demo app | Medium. Two may be reachable; the app only listens on this computer | Approve the tested update in `experiments/java-deps-v2/`; 3 advisories would remain |
| The console's data is one run behind the published tables (75 and 76 runs) | Low | Approve a new export; see [RESEARCH_INTEGRITY_REPORT.md](RESEARCH_INTEGRITY_REPORT.md) |
| Old demo images and scratch folders (59 items) | Low | `python -m pipeline cleanup` lists them |
| Console overview takes 2.6 s on the slow phone profile | Low | Optional; the target of 2.5 s was set for the landing page |

## What the system can't promise

- **A promoted patch isn't proven correct.** In the pilot, 2 of 5 AI patches that passed everything were wrong.
- The overfitting check finds patches that test for the exact value used in a test. It doesn't find partial fixes.
- The health check watches for 30 seconds. A slow leak would be missed.
