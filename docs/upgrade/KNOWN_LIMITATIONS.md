# Known limitations

State on 22 December 2026, after the final round of work. For everyone who runs, presents or continues the project.

## Not tested

| What | Why |
|---|---|
| Installation on a server or in the cloud, and the Kubernetes files | No server or cluster was available |
| Real phones, and Safari on a Mac or iPhone | Phone sizes were tested in Chromium, Firefox and WebKit. WebKit is the engine of Safari, not Safari itself |
| Screen readers | An automatic checker and keyboard checks were used instead |
| Hours of load, or load from several computers | The tests ran on one laptop |
| Second reviewer's check of the patch labels | It needs a second person |

## Works, with limits

| Limit | Effect |
|---|---|
| Finding all 12 faults needs `--experiment faults-v4` | Without it the pipeline behaves like the published pilot: F01, F04 and F06 work, F08 ends with "no incident within 60s", and the other 8 are refused with a reason. [Fault coverage](FAULT_EXPANSION_PLAN.md) explains both |
| The new signals were designed knowing the 12 faults | Finding all of them doesn't show how many unknown faults would be found |
| Releases go to one local container | This isn't a deployment to a live service |
| One release or pipeline run at a time | A second one waits or is refused |
| The platform is off after a restart of the computer | `.\platform.ps1 autostart on` makes it start when you sign in to Windows; without a sign-in nothing runs. `watch --restart-worker` restarts a worker that ended, but only while its window is open |
| Alerts come from the same computer | If it is off, nobody is told |
| Uploaded patches have no diagnosis | They always need a person's approval, even when every check passes |
| The database container starts as root and then drops its rights | This is how the official PostgreSQL image works |
| The same image must be rebuilt on each computer | There is no image registry |

## Open issues

| Issue | Severity | Next step |
|---|---|---|
| 3 advisories in the Java libraries, none of which applies here | Low | Move to Spring Boot 4; `config/osv-scanner.toml` has the reasons |
| Everybody who opens the console can read the correctness label of each patch | Medium, if the console is hosted publicly | Deliberate (decision of 17 December 2026). Decide again before hosting it |
| Old demo images and scratch folders | Low | [CLEANUP_PLAN.md](CLEANUP_PLAN.md) |

## What the system can't promise

- **A promoted patch isn't proven correct.** In the pilot, 7 AI patches passed every gate. The rules would deploy 5 of them automatically, and 2 of those were wrong.
- The overfitting check finds patches that test for the exact value used in a test. It doesn't find partial fixes.
- The health check watches for 30 seconds. A slow leak outside the watched route would be missed.
