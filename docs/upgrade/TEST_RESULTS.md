# Test results

For reviewers. All runs are from 21 December 2026 on one computer: Windows 11, 8 CPUs, 7.7 GB memory, Python 3.12, Node 24 or later, Docker Desktop. The code is commit `a011e6a` plus the upgrade.

## Final results

| Check | Command | Result |
|---|---|---|
| Python, fast suite | `python -m pytest -m "not docker"` in four parts at once | **2,358 passed, 1 skipped, 0 failed**; 5 min 9 s |
| Python, Docker gate tests | `python -m pytest -m docker` without the release tests | **38 of 38**; 2,494 s. Run before the last changes to `deploy.py` and `releases.py`; the isolation tests were repeated afterwards, the gate code did not change |
| Python, real releases | `python -m pytest -m docker tests/test_release_e2e.py` | **3 of 3** with the final code; 951 s |
| Python style | `ruff check .` | 0 findings (206 before) |
| Java | `mvn package` for `app/pom.xml` and for `java-deps-v2` | 11 of 11 each |
| Frontend types and style | `npm run typecheck`, `npm run lint` | 0 findings |
| Frontend components | `npm test` | **126 of 126** (95 before) |
| Frontend build | `npm run build` | Passed |
| Console in the browser | `npm run test:e2e:console` | **41 of 41**, with a platform behind the page and without one |
| Earlier defects | `npm run test:e2e` | **11 of 11** |
| Operations in the browser | `node tests/e2e/operations.e2e.mjs` | Passed |
| Reduced motion | `node tests/e2e/reduced-motion.e2e.mjs` | Passed |
| Release in the browser, good patch | `node tests/e2e/release.e2e.mjs promoted` | **Promoted**, 283 s and, after the last fix, 444 s |
| Release in the browser, slow patch | `node tests/e2e/release.e2e.mjs rolled_back` | Rolled back, 325 s |
| Published tables | `python analyse.py --check` | `STALE` for 2 files during the upgrade; **OK** after the approved replacement, see [RESEARCH_INTEGRITY_REPORT.md](RESEARCH_INTEGRITY_REPORT.md) |

The skipped test needs a Windows account that may create symbolic links.

The last lines of the four Python parts:

```
364 passed, 1 warning in 304.26s (0:05:04)
427 passed, 1 skipped, 36 deselected in 189.67s (0:03:09)
392 passed, 2 deselected, 1 warning in 67.91s (0:01:07)
1175 passed in 35.11s
```

## Installation and operation

| Check | Result |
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

## New tests

| File | Covers |
|---|---|
| `tests/test_recovery.py`, `tests/test_cleanup.py` | Crash recovery, ownership, Docker errors, cleanup |
| `tests/test_platform_api.py` | Tokens, sessions, uploads, lists, events, rights, releases |
| `tests/test_platform_ctl.py` | Compose files, HTTPS, setup, backup, restore |
| `frontend/src/__tests__/console_data.test.tsx` | Split data equals the published file, addresses, diff view |
| `frontend/tests/e2e/console.e2e.mjs`, `layout.mjs`, `platform.mjs` | Seven widths, accessibility, navigation, header and filters |

`operations.e2e.mjs`, `release.e2e.mjs` and `reduced-motion.e2e.mjs` were rewritten for the new pages. Two older checks were adapted because the behaviour changed on purpose: the stream now begins with a comment line, and the lab container has three more restrictions. No check was removed to make a run pass.

## Failures on the way

| Failure | Cause | What was done |
|---|---|---|
| Eight equal release requests at once sometimes got a wrong 409 | **Defect in this upgrade.** A request needed a second database connection while it held a lock | Fixed, with a test that fails on the old code. Under load: 138 of 1,440 answers wrong before, 0 of 600 after |
| Release test with a killed worker failed once | The laptop went into standby for 2.5 hours. The worker lost its claim and refused to record the result, as designed | Repeated with the laptop awake: passed alone (202 s) and again with the other two |
| Filters and header unreadable on phones | **Defect in this upgrade**, not covered by a check | Fixed, with a new check at seven widths |
| Three console checks failed for the operations page when no platform was running | **Defect in this upgrade.** An error shown in place of a whole page had no main heading; earlier runs always had a platform. The GitHub workflow has none, so it would have failed | Fixed in all five places, with a test |
| 48 failures in one Python run | The run was started in a copy with renamed containers; these tests expect the real names | Not valid; repeated in the project |
| Browser checks failed at random | Checks didn't wait until a page was drawn | They wait now; passed three times at once |

## Doesn't work

Fault F08 was run from start to end for the first time: `python -m pipeline run --fault F08 --diag-mode rule --patch-mode scripted`. It ended with exit code 1 and "no incident within 60s". The fault is a race between parallel requests, and the pipeline sends none. The healthy app was restored after 10.6 s. This isn't new: the only earlier F08 run is excluded from the analysis because an unrelated check had raised its incident.

## Not run

The GitHub workflows, Kubernetes files, a live AI repair, Safari, Firefox, real phones, screen readers, and any test on a server.

## Repeat it

```powershell
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python -m pytest -m "not docker" -q
.\.venv\Scripts\python -m pytest -m docker -q        # about 50 minutes; replaces autoimmune-app
.\.venv\Scripts\ruff check .
cd frontend; npm.cmd ci; npm.cmd run typecheck; npm.cmd run lint; npm.cmd test; npm.cmd run build
npx.cmd vite preview --port 4174 --strictPort        # leave it running; then in a second window:
npm.cmd run test:e2e:console -- http://localhost:4174
npm.cmd run test:e2e -- http://localhost:4174
```

The database tests need `AUTOIMMUNE_TEST_DATABASE_URL`; without it they are skipped. The operations and release checks need a running platform; `frontend/tests/e2e/platform.mjs` explains the settings.
