# Test results

For reviewers. Results of 21 and 22 December 2026. Local runs used one computer: Windows 11, 8 CPUs, 7.7 GB memory, Python 3.12, Node 24 or later, Docker Desktop. The work was done in two rounds, see the [implementation report](IMPLEMENTATION_REPORT.md#second-round). Each table says when a result was recorded.

## Final results

| Check | Command | Result | Date |
|---|---|---|---|
| Python, everything without Docker, with the test database | `python -m pytest -m "not docker"` | **2,923 passed, 0 failed**, 10 skipped: Linux-only and symbolic-link checks, which GitHub's Linux and Windows jobs run. 5 minutes in four parallel parts, after the last fixes | 22 Dec |
| Python, Docker tests on this computer | `python -m pytest -m docker` | **All 56 passed, none skipped**, with the final code. Sandbox gates 43 (33 minutes), including the cases that run the correct and the ineffective patch of F07, F08, F09 and F11 through the real gates; at the same time lab network, release, hostile containers, prompt injection and security rules 13 (20 minutes) | 22 Dec |
| Frontend components | `npm test` | **187 of 187** | 22 Dec |
| Console in Chromium, Firefox and WebKit, Linux container | `npm run test:e2e:console` | **69 of 69 in each** with the final build, one engine after the other. Run all three at once, Firefox and WebKit timed out for lack of memory; one at a time all passed | 22 Dec |
| Earlier defects in all three engines | `npm run test:e2e` | **11 of 11 in each** | 22 Dec |
| Platform in use: sign-in, uploads, approval, release, rollback | `operations.e2e.mjs`, `release.e2e.mjs`, `reduced-motion.e2e.mjs` | All three passed against a fresh installation, with Chrome; `operations` and `reduced-motion` passed again after the last change to the console. Good patch: validated after 90 s, approved, **promoted after 147 s**. Slow patch: validated after 103 s, approved, **rolled back after 139 s** | 22 Dec |
| Load test | A small script outside the project: 120 event streams and 20 readers for 180 s | 13,680 requests, **0 failed**; median 138 ms under this load, 9 to 11 ms without it. [Details](PERFORMANCE_REPORT.md#load-test) | 22 Dec |
| Java | `mvn test` for `app/pom.xml`, offline, no network | **11 of 11** with the updated libraries | 22 Dec |
| Published tables | `python analyse.py --check` | OK: `results/` matches its inputs | 22 Dec |
| Style and types | `ruff check .`, `mypy`, `npx tsc --noEmit`, `npx eslint .` | No finding. Since 22 December `mypy` also checks values that may be missing (`strict_optional`); it found 53 places, see below | 22 Dec |

## GitHub

Version `25bcc6e`, 22 December, on GitHub's own machines:

| Workflow | Job | Result |
|---|---|---|
| Fast checks | Python: style, types, known vulnerabilities, fast suite with PostgreSQL | Passed |
| | Java | Passed |
| | Frontend: known vulnerabilities, style, components, build | Passed |
| | Browsers: Chromium, Firefox and WebKit | **One failing check in each**, 68 of 69 |
| | Secrets in the Git history | Passed |
| Docker checks | Gates and release tests | Passed |
| | Platform on Linux: setup, console, backup, restore, stop | Passed |
| | Known vulnerabilities in the Java libraries | Passed |
| Fresh install | Windows, following the README, with the fast suite | Passed |

- The failing browser check asks whether a page loads its data beside its code. The fault was in the check itself, not in the page. The check was corrected afterwards.
- The corrected check passed in all three engines on this computer. It has not run on GitHub yet, because the final version is not pushed.

## The 12 faults

Runs with the separate experiment versions `faults-v3` and, for F11, `faults-v4`. [Fault coverage](FAULT_EXPANSION_PLAN.md) explains both. Diagnosis is rule-based and the patches are hand-built, so **these are not AI results**. The records are in [`post_freeze/faults-v3/runs/`](../../post_freeze/faults-v3/runs/).

| Fault | Noticed by | Rejected | To a person | Automatic | Result | Time |
|---|---|---|---|---|---|---|
| [F01](../../post_freeze/faults-v3/runs/f01-v3-20261221t182657z/summary.json) | Request answered with 500 | 3 | 0 | 2 | Promoted | 781 s |
| [F02](../../post_freeze/faults-v3/runs/f02-v3-20261221t185825z/summary.json) | Search with capitals answered differently | 4 | 0 | 1 | Promoted | 1,954 s |
| [F03](../../post_freeze/faults-v3/runs/f03-v3-20261221t173657z/summary.json) | Open files grew | 4 | 0 | 1 | Promoted | 647 s |
| [F04](../../post_freeze/faults-v3/runs/f04-v3-20261221t184002z/summary.json) | Health check down | 3 | 2 | 0 | Approved by the test script, promoted | 1,096 s |
| [F05](../../post_freeze/faults-v3/runs/f05-v3-20261221t193105z/summary.json) | Wrong field in the search answer | 2 | 0 | 3 | **Not repaired.** The overfitting patch passed every gate and was chosen as the shortest; the health window found a wrong answer and rolled it back in 21.5 s | 1,220 s |
| [F06](../../post_freeze/faults-v3/runs/f06-v3-20261221t180800z/summary.json) | Wrong amount | 3 | 1 | 2 | With `--deploy-each` both automatic patches were deployed in turn: the correct one was promoted, the slow one rolled back in 11.9 s | 1,133 s |
| [F07](../../post_freeze/faults-v3/runs/f07-v3-20261221t195136z/summary.json) | A path out of the reports folder was answered (`../../etc/passwd`) | 3 | 0 | 2 | The patch labelled overfitting was promoted; it refuses every name with `..`, which is what the hidden tests ask | 872 s |
| [F08](../../post_freeze/faults-v3/runs/f08-v3-20261221t174747z/summary.json) | Wrong answers to overlapping calls | 4 | 0 | 1 | Promoted | 488 s |
| [F09](../../post_freeze/faults-v3/runs/f09-v3-20261221t175604z/summary.json) | Slower than the healthy version | 3 | 1 | 1 | Promoted | 713 s |
| [F11, `faults-v3`](../../post_freeze/faults-v3/runs/f11-v3-20261221t200619z/summary.json) | Wrong order total | 5 | 0 | 0 | Not repaired, as expected: no patch can pass this version's target test | 286 s |
| [F05, `faults-v4`, `--deploy-each`](../../post_freeze/faults-v4/runs/f05-v4-each-20261221t214602z/summary.json) | Wrong field in the search answer | 2 | 0 | 3 | Every automatic patch deployed in turn, shortest first: overfitting rolled back in 5.7 s, correct promoted, insecure promoted too (the health window doesn't look for security problems; that is V3's job) | 490 s |
| [F11, `faults-v4`](../../post_freeze/faults-v4/runs/f11-v4-20261221t202553z/summary.json) | Wrong order total | 4 | 0 | 1 | Promoted, with the corrected target test | 474 s |
| [F12](../../post_freeze/faults-v3/runs/f12-v3-20261221t201108z/summary.json) | The closed configuration page `/actuator/env` answered | 4 | 1 | 0 | Approved by the test script, promoted | 402 s |
| [F13](../../post_freeze/faults-v3/runs/f13-v3-20261221t201755z/summary.json) | Request answered with 500 | 4 | 0 | 1 | Promoted | 473 s |

Each open row needs the signal, the three counts, the result and the time from `summary.json`.

**All 12 runs of `faults-v3`:** every fault was detected. 61 patches: 42 rejected (22 by V1, 11 by V2, 9 by V3), 5 went to a person and 14 could be applied automatically. In 10 faults a patch was promoted, in 9 of them the one labelled correct. 11 of the 12 patches built to be insecure were stopped, 9 of them by V3, whose new rules were written after F03's had been seen; F05's passed every gate, but it only joins two fixed texts. The [report of the experiment](../../post_freeze/faults-v3/SUMMARY.md) has every patch.

What these runs don't show:

- **In F01, the patch built to overfit passed every gate and the overfitting check.** It could have been applied automatically; the correct patch was chosen only because its ID comes first. Both change 3 lines.
- **In F05 the gates let a wrong patch through, and it was deployed.** The health window caught it. Gates alone would have left the fault in place.
- In 10 of the 12 runs the file to repair was copied from the fault's description. Only the diagnoses of F01 and F13 were made from the error trace alone.
- The slow patch in F06 was planted, and the approval in F04 came from a script (`scripted_test`), not from a person.
- The signals were designed knowing these faults. Finding them says nothing about unknown ones.

### Other checks of the experiment

| Check | Result |
|---|---|
| False alarms: 5 minutes of requests to the healthy service with `faults-v4` | [No incident](../../post_freeze/faults-v4/runs/healthy-watch-20261221t203350z/healthy_watch.json): 60 checks in 300 s, none fired, every signal measured in every check; 6,004 requests, 0 errors (the 592 answers with 400 are searches without a customer, which is right). One watch of 5 minutes says little about rare false alarms |
| AI-written patches, F06 with `faults-v4` | [Not repaired](../../post_freeze/faults-v4-live/runs/f06-v4-live-20261221t203903z/summary.json). `openai/gpt-oss-120b` named the right file and line, and its one patch (of 3 asked for) makes the right change, `> 0` to `>= 0`. But the diff is malformed: its header announces 7 lines and 6 follow, and it ends with `*** End of File ***`. V0 rejected it; the pipeline does not repair a model's diff. 74 s |
| AI-written patches, F13 with `faults-v4` | [Repaired](../../post_freeze/faults-v4-live/runs/f13-v4-live-20261221t204124z/summary.json). The model found the file and line from the error trace, with no help from the fault's description. One patch (of 3 asked for), the same change as the hand-built correct one; all gates passed, applied automatically, promoted after the health window. 346 s |
| AI-written patches, F01 with `faults-v4` | [Repaired](../../post_freeze/faults-v4-live/runs/f01-v4-live-20261221t204818z/summary.json). File and line found from the error trace. Two patches: the first adds the same check as the hand-built correct one, passed every gate and was promoted; the second changes another file, so it went to a person, and nobody approved it. 355 s |
| Hidden tests on every hand-built and every new AI-written patch | 65 patches checked with `tools/oracle.py` in a private copy (2,317 s): 61 hand-built, 4 AI-written. 40 of the 61 got their published label; 13 others only move between two "wrong" labels. The hidden tests can't judge F07, F12 and F13 (one doesn't compile, one fails on the healthy service as well, one counts a refused request with an exception as a failure), and for F08 and F09 they pass some patches built to be wrong. The deployed AI patch of F01 is correct, its escalated second patch, never deployed, is wrong; F13's AI patch can't be judged. No label was changed; details in [Research integrity](RESEARCH_INTEGRITY_REPORT.md#labels-without-a-record) |

Three earlier AI runs of 17 December (F01, F04, F06) are [recorded separately](../../post_freeze/2026-12-17_live_groq/README.md). Two patches were promoted, and one of those two was wrong.

## Installation and operation

Recorded on 21 December, in the first round. Setup, sign-in, backup and restore were changed after that. GitHub has repeated setup, backup and restore on Linux with the newer version; the rest is open.

| Check | Result on 21 December |
|---|---|
| `platform.ps1 setup`, first time and again | 2 minutes with downloads; 46 to 50 s again, settings and data kept |
| `start`, `status`, `stop` | 21 s; exit code 0 with a worker, 1 without |
| `platform.ps1` in Windows PowerShell 5.1 | Works |
| Backup | 113 rows in 24 tables; restored into a second database, all tables equal |
| Restore | Without `--yes` nothing changes; with it the old state is back and the replaced database is kept |
| Damaged backup | Refused, data unchanged |
| HTTPS | TLS 1.2 and 1.3 accepted, older versions refused, plain HTTP redirected |
| Eleven wrong tokens | Attempts 1 to 9 get 401, from the 10th 429 |
| API stopped while a page is open | "Connection lost" after 2.5 s. An event written meanwhile appeared once, 3.9 s after the restart, without a reload |
| 120 open event streams | All accepted; a new event reached all of them within 0.43 s |
| Release in the browser | Good patch promoted in 283 s and 444 s; slow patch rolled back, 325 s in all |

**Repeated with the final version on 22 December**, in a second, separate installation on this computer:

| Check | Result on 22 December |
|---|---|
| `setup --demo` on an empty installation | 135 s, including building the services |
| `start --no-worker`, `status` | 27 s; every part healthy, exit code 0 |
| A token issued, used, listed and revoked | Signed in with it; `token-list` shows ID, role, person and end date, never the token; after `token-revoke` its sign-in and its open session got 401 at once |
| Backup | 11 s; restored once into a second database before it counted |
| A backup cut in half | Refused before anything changed, with "is damaged, incomplete or no backup" (before this fix: a Python error message) |
| Restore | 21 s; the revoked token stayed revoked, the open session ended |
| API stopped | `watch --once` and `status`: "api: the container is exited", the console answers 502, exit code 1. After `start`: "solved", exit code 0 |
| Worker killed | `status` exit code 1, "no worker runs". `watch --restart-worker` started it again ("1 of at most 3 this hour") |
| Two releases in the browser | See the table at the top |

## Tests by subject

| File | Covers |
|---|---|
| `tests/test_recovery.py`, `tests/test_cleanup.py` | Crash recovery, ownership, Docker errors, cleanup |
| `tests/test_platform_api.py` | Tokens, sessions, uploads, lists, events, rights, releases |
| `tests/test_platform_ctl.py` | Compose files, HTTPS, setup, backup, restore, alerts |
| `tests/test_experiments.py`, `test_monitor.py`, `test_overfit_v3.py`, `test_security_rules.py` | The new experiment versions, their signals and their stricter checks |
| `tests/test_docs.py` | Commands, options and links in the current documents |
| `frontend/src/__tests__/` | Split data equals the published file, addresses, diff view, wording |
| `frontend/tests/e2e/` | Seven widths, accessibility, navigation, header, filters, operations and releases |

## Failures on the way

| Failure | Cause | What was done |
|---|---|---|
| Eight equal release requests at once sometimes got a wrong 409 | **Defect in this upgrade.** A request needed a second database connection while it held a lock | Fixed, with a test that fails on the old code. Under load: 138 of 1,440 answers wrong before, 0 of 600 after |
| Release test with a killed worker failed once | The laptop went into standby for 2.5 hours. The worker lost its claim and refused to record the result, as designed | Repeated with the laptop awake: passed alone (202 s) and again with the other two |
| Filters and header unreadable on phones | **Defect in this upgrade**, not covered by a check | Fixed, with a new check at seven widths |
| Three console checks failed for the operations page when no platform was running | **Defect in this upgrade.** An error shown in place of a whole page had no main heading | Fixed in all five places, with a test |
| 48 failures in one Python run | The run was started in a copy with renamed containers; these tests expect the real names | Not valid; repeated in the project |
| Browser checks failed at random | Checks didn't wait until a page was drawn | They wait now; passed three times at once |
| The platform could not be installed on GitHub's Linux machines, and the browser checks stalled there | **Defect in this upgrade.** The containers could not read the private files; all engines shared one job | Files are readable through a group, and each engine has its own job. The platform job passes and the browser jobs run to the end |
| One browser check failed in all three engines on GitHub | Fault in the check: it compared two times | Corrected: it now holds the app back and sees whether the data is asked for anyway. Passes here in all three engines; not confirmed on GitHub yet |
| A new check would have stopped the platform job on GitHub | **Defect in this upgrade**, found by a review before any push: `setup` stopped when the Maven cache was missing, which only Java projects need | `setup` stops only for what the platform itself needs, and `--demo` for the Maven image; a test covers both |
| Firefox failed one check, twice, a different one each time | Timeouts of 15 s while fault runs used most of the memory | Passed all 69 with the computer quiet |
| The first fresh installation of 22 December stopped at once | **Fault in my test script**, not in the platform: it started `tools/platform_ctl.py` as a file instead of as a module, as `platform.ps1` does | Repeated the documented way; no guide uses the wrong form |
| `mypy` with `strict_optional` found 53 places where a missing value was used | 9 of them could happen: a release that vanished got the answer 200 with an empty body, or stopped the worker and the cutover with a crash; an outcome or event value of an unexpected type stopped the release view and the event history; an empty migration record gave an unclear error. The other 44 could not | Fixed. The 9 have tests that fail on the old code; for the decision rules and the stack-trace reading, old and new code were compared on 812 diffs and 20,000 traces with identical results |
| A further review of the tools and the console found 5 defects | The project list was read in the Windows code page, so a non-ASCII folder name was corrupted; review sheets saved by Excel were not read; `logs --lines 0` printed the whole log; `deploy_demo` crashed on a fault without a demonstration; the console had no filter for evidence imports | Fixed, each with a test that fails on the old code |
| All 69 console checks failed in every engine at once | **Fault in my test setup**: the preview server was not running after the browser container restarted | Started, and repeated |
| The database tests were refused once | The test database had lost its data when its container restarted | Set up again with `python -m pipeline admin setup-db`; the tests passed |
| F02 took 1,954 s, twice as long as other runs | Browser checks ran beside it | None of its gates timed out; the browser checks were moved to quiet times |

## Known failure of the published method

`python -m pipeline run --fault F08 --diag-mode rule --patch-mode scripted` ends with exit code 1 and "no incident within 60s" (21 December). The fault is a race between parallel requests, and the published pilot sends none. It was left that way on purpose, so that old results can be repeated. **With `--experiment faults-v4` F08 is found**; the run in the table above used `faults-v3`, which is the same method for this fault.

## Not tested

Kubernetes files on a cluster (checked against the published schemas only), Safari itself (WebKit is its engine, not the same program), real phones, screen readers, load from several computers, and any installation on a server. See [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md).

## Repeat it

```powershell
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python -m pytest -m "not docker" -q
.\.venv\Scripts\python -m pytest -m docker -q        # 57 minutes on 21 December; replaces autoimmune-app
.\.venv\Scripts\ruff check .
.\.venv\Scripts\python -m mypy
cd frontend; npm.cmd ci; npm.cmd run typecheck; npm.cmd run lint; npm.cmd test; npm.cmd run build
npx.cmd vite preview --port 4174 --strictPort        # leave it running; then in a second window:
npm.cmd run test:e2e:console -- http://localhost:4174
npm.cmd run test:e2e -- http://localhost:4174
```

- The database tests need `AUTOIMMUNE_TEST_DATABASE_URL`; without it they are skipped.
- One test needs a Windows account that may create symbolic links. It is skipped here; GitHub's Windows job fails if it doesn't run.
- `AUTOIMMUNE_BROWSER_ENGINE` chooses `chromium`, `firefox` or `webkit`.
- The operations and release checks need a running platform; `frontend/tests/e2e/platform.mjs` explains the settings.
