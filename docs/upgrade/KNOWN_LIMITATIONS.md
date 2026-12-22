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
| AI-written patches with the new signals, beyond three runs | Three live AI runs with `faults-v4` (F06, F13, F01): the model's patches for F13 and F01 were promoted, F06's malformed diff was rejected at V0. By the hidden-test check of 22 December, F01's promoted patch is correct and F13's can't be judged, because F13's hidden tests don't compile. Three runs give no success rate |
| Rare false alarms of the new signals on the healthy service | One watch with `faults-v4`: 300 s, 6,004 requests, 60 checks, none fired. One 5-minute watch says little about rare false alarms |
| Finding the faulty file with the new signals | In 10 of the 12 `faults-v3` runs the file was copied from the fault's description; only F01 and F13 found it from the stack trace |

## Works, with limits

| Limit | Effect |
|---|---|
| Looking for all 12 faults needs `--experiment faults-v4` | Each of the 12 was detected in one run with the forerunner `faults-v3` and hand-built patches, and for 9 the patch labelled correct was promoted. F11 could not be repaired there; with `faults-v4` its patch labelled correct was promoted. Without the option the pipeline behaves like the published pilot: F01, F04 and F06 work, F08 ends with "no incident within 60s", and the other 8 are refused with a reason. [Fault coverage](FAULT_EXPANSION_PLAN.md) explains both |
| The new signals were designed knowing the 12 faults | Finding them doesn't show how many unknown faults would be found |
| Releases go to one local container | This isn't a deployment to a live service |
| One release or pipeline run at a time | A second one waits or is refused |
| After a restart of the computer the worker is off, and so is the deployed service | `.\platform.ps1 autostart on` starts the platform when you sign in to Windows; without a sign-in nothing runs. The [crash guide](CRASH_RECOVERY_GUIDE.md) says how to bring the deployed service back. `watch --restart-worker` restarts a worker that ended, but only while its window is open |
| Alerts come from the same computer | If it is off, nobody is told |
| Uploaded patches have no diagnosis | They always need a person's approval, even when every check passes |
| The database container starts as root and then drops its rights | This is how the official PostgreSQL image works |
| The same image must be rebuilt on each computer | There is no image registry |

## Open issues

| Issue | Severity | Next step |
|---|---|---|
| 3 advisories in the Java libraries, two rated Critical and one Moderate. The service uses none of the affected parts (event streams, XSLT pages, form errors) | Low for this service; higher if one of these parts is ever used | Move to Spring Boot 4; `config/osv-scanner.toml` has the reasons |
| Everybody who opens the console can read the correctness label of each patch | Medium, if the console is hosted publicly | Deliberate (decision of 17 December 2026). Decide again before hosting it |
| Some hidden tests can't judge the patches. F13's don't compile; one of F12's fails on the healthy service as well; F07's counts a refused request that ends with an exception as a failure. For F08 and F09 they pass some patches labelled wrong, and timing tests of F07 and F12 failed when run alone on the healthy service | High for the labels of F07, F12 and F13, which have no support in a hidden-test run; medium for F08 and F09 | A decision for the authors. Repairing the hidden tests needs a new oracle version; the published labels stay as they are. See [Labels without a record](RESEARCH_INTEGRITY_REPORT.md#labels-without-a-record) |
| Old demo images and scratch folders | Low | [CLEANUP_PLAN.md](CLEANUP_PLAN.md) |

## What the system can't promise

- **A promoted patch isn't proven correct.** In the pilot, 7 AI patches passed every gate, and 3 of them were wrong. The rules would deploy 5 of the 7 automatically, and 2 of those were wrong. In three live runs of 17 December, a wrong patch for F04 was deployed and promoted. In three live runs with `faults-v4`, two patches written by the model were deployed and promoted without a person; by the hidden tests F01's is correct and F13's can't be judged. In the `faults-v3` runs, a hand-built patch labelled overfitting passed every gate for F05 and was deployed; the health window rolled it back, and the hidden tests label it incorrect.
- **The shortest patch is chosen, not the best one.** When several patches get AUTO_APPLY, the pipeline deploys the one with the fewest changed lines, and the candidate id settles a tie. In `faults-v3` this chose the patch labelled overfitting for F05 and F07, and settled F01 by id.
- **The tests run in the same container as the patch.** A patch written to deceive could fake the test reports that gates V1 and V2 read. No patch in the experiments does this, and an uploaded patch always needs a person's approval.
- **A model's diff must apply as it is.** The pipeline doesn't repair it. F06's live patch with `faults-v4` had the right change in a malformed diff and was rejected at V0; on 17 December F06's live patch didn't apply either.
- The overfitting check finds patches that test for the exact value used in a test. It doesn't find partial fixes.
- **The newer check of `faults-v3` and `faults-v4` can be passed too.** A review tried it on real patches. These ways to write a special case pass:
  - a constant named through its class (`OrderService.PARTNER`)
  - nested or successive range checks (`id > 1`, then `id < 3`), or a range on the result of a call (`order.id() > 1 && order.id() < 3`)
  - a separate route for the tested address (`@GetMapping("/1/receipt")`)
  - `Math.abs(id - 2) < 1`, `LongStream.rangeClosed(2, 2)`, `Predicate.isEqual` or a helper method

  Closing this needs a new experiment version.
- The health check watches for 30 seconds. A slow leak outside the watched route would be missed.
- **A slowdown of the whole service is mostly not reported** by the new signals, because they compare one route with another. It counts as "not measured" only when the service is both 10 times and 50 ms slower than the healthy version. Below that, only an answer slower than 2 seconds is noticed.
- **A good patch can be rolled back because the monitor failed.** In the health window of the new version, a signal that can't be measured counts against the patch; the test for overlapping requests gets a second try first. The patch is recorded as `rolled_back`, with the reason in `rollback.json`.
