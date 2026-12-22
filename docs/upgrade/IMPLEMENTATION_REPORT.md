# Implementation report

For the project team and reviewers. Work done on 21 and 22 December 2026 on branch `upgrade/phase-01`, starting from commit `a011e6a`. It came in two rounds: phases 0 to 11 first, then the [second round](#second-round) that closed what the first had left open. The second round continued on 22 December. Test counts and commands are in [TEST_RESULTS.md](TEST_RESULTS.md).

## Overview

| Phase | Result | Still open |
|---|---|---|
| 0 Baseline | Done | – |
| 1 Reliability | Done | – |
| 2 Backend workflows | Done | – |
| 3 Interface | Done | Real phones, screen readers |
| 4 Performance | Targets met | – |
| 5 Security | Done, Java update included | – |
| 6 Missing features | Done; `faults-v4` has signals for all 12 faults, and each was detected in one run with `faults-v3`. F11 was repaired with `faults-v4`. The hidden-test check of the patches was run on 22 December | F05 is repaired only when every patch is deployed in turn ([results](FAULT_EXPANSION_PLAN.md#results)); [hidden tests of F07, F12 and F13 that can't judge a patch](RESEARCH_INTEGRITY_REPORT.md#labels-without-a-record) |
| 7 Code quality | Done | – |
| 8 Deployment | Works on one computer and on GitHub's Linux machines | Server, certificate |
| 9 Research integrity | Checked; two outdated tables and the console's data replaced with approval. Hidden-test check of the patches run; no label changed | Whether to repair the hidden tests of F07, F12 and F13 is a decision for the authors |
| 10 Demonstrations | All seven scenarios run | Real phone |
| 11 Final audit | [FINAL_SCORECARD.md](FINAL_SCORECARD.md) | – |

## Phase 0: baseline

The state before any change is in [BASELINE_AUDIT.md](BASELINE_AUDIT.md): inventory, test results, findings with their causes, and what wasn't tested.

## Phase 1: reliability

| | |
|---|---|
| Broken | A killed run stayed "running", left its faulty app behind and blocked the next run. Docker problems appeared as long error texts, halfway through a run. |
| Changed | `status`, `recover`, `preflight`, `cleanup` and `baseline` commands. A run stores its owner. Downloads are retried after network errors. |
| Why it is right | The operating system frees the lab lock when a process ends, so holding the lock proves that no other run is active. Labels show who owns a container; unknown ones are never touched. |
| Files | New: `pipeline/recovery.py`, `docker_health.py`, `cleanup.py`. Changed: `orchestrator.py`, `deploy.py`, `__main__.py` |
| Tests | `tests/test_recovery.py`, `tests/test_cleanup.py`; a real run killed while a patch was live; two recoveries at once |
| Result | Passed. The healthy app was back after 7.5 s; the second recovery was refused |
| Unresolved | None. The leftover from 19 December in the project's own lab was recovered with approval: healthy after 16.2 s |

## Phase 2: backend

| | |
|---|---|
| Broken | No list of jobs, patches or releases. Reviewers saw digests, not the patch. The newest event arrived after 44 s. One database connection was opened per request. |
| Changed | Lists with filters and stable pages, patch content and gate evidence for reviewers, one event reader per process that serves every stream, newest first, a connection pool, one error format, request IDs. |
| Why it is right | The database stays the source of truth, and each query runs under the workspace's row-level security. Clients continue from an event number, so nothing is lost or doubled. |
| Files | New: `pipeline/history.py`, `patches.py`, `streams.py`, `projects.py`, migration `0003_operations.py`. Changed: `api.py`, `jobs.py`, `releases.py`, `worker.py`, `targets.py`, `persistence.py` |
| Tests | `tests/test_platform_api.py`, `test_persistence.py`, `test_releases.py`; migration up, down and up again; 120 open streams |
| Result | Passed. The newest of 2,000 events shows after about 0.25 s. A late test run found that many simultaneous release requests could block each other; fixed, see [TEST_RESULTS.md](TEST_RESULTS.md#failures-on-the-way) |
| Unresolved | – |

## Phase 3: interface

| | |
|---|---|
| Broken | Blank details, no phone layout, state lost on reload, no page addresses, a slow opening animation. |
| Changed | List and detail layout, phone menu, addresses for every record, nine operations pages, review page with confirmation, new landing page. |
| Why it is right | The view is the address, so reload, Back and shared links work without extra code. |
| Files | `frontend/src/pages/Operations/`, `lib/router.ts`, `lib/routes.ts`, `components/common/`, `components/layout/`, all pages. Seven files that nothing used any more were deleted; Git still has them. |
| Tests | Browser suites in `frontend/tests/e2e/`, component tests |
| Result | Passed; details in [UI_UX_AUDIT.md](UI_UX_AUDIT.md) |
| Unresolved | Not tested on real phones or with a screen reader |

## Phase 4: performance

| | |
|---|---|
| Broken | 5.7 MB of data and one 770 kB script on every research page; no compression. |
| Changed | A small core file plus one file per run, pages loaded when needed, compression and long caching, graphics effects only after the page is ready. |
| Why it is right | The published data file keeps its format. The build splits it, and a test compares the parts with the original. |
| Files | `frontend/build/split-snapshot.mjs`, `lib/data.ts`, `lib/pages.tsx`, `App.tsx`, `vite.config.ts`, `deploy/nginx/` |
| Tests | Before and after under the same conditions, [PERFORMANCE_REPORT.md](PERFORMANCE_REPORT.md) |
| Result | Landing page 9.8 s → 2.3 s on the slow phone profile; first data 444 kB → 47.5 kB compressed |
| Unresolved | Operations sign-in 0.08 s slower on a fast connection. The overview page took 2.6 s; fixed in the second round |

## Phase 5: security

| | |
|---|---|
| Broken | Tokens never ended and could only be revoked by a restart; unlimited sign-in attempts; no security headers; the token was kept in page memory. |
| Changed | Hashed tokens with an end date and instant revoking, server sessions in a protected cookie, protection against forged requests, attempt limit, headers, HTTPS mode. The deployed app runs without root and with read-only files. |
| Why it is right | A stolen database holds no usable token, and scripts in the page can't read the session. |
| Files | `pipeline/credentials.py`, `api.py`, `deploy.py`, `deploy/nginx/site.conf`, `deploy/web-tls.conf`, `compose.yaml` |
| Tests | API tests, HTTPS check against the running platform, dependency and secret scans |
| Result | Passed; 0 known problems in Python and npm packages. Details in [SECURITY_AUDIT.md](SECURITY_AUDIT.md) |
| Unresolved | 3 Java advisories without a fix for this Spring line, two rated Critical and one Moderate; the service doesn't use the affected parts |

## Phase 6: missing features

| | |
|---|---|
| Broken | Patches, workspaces, projects and tokens needed scripts or SQL. |
| Changed | Upload with preview and checks; `python -m pipeline admin` for workspaces, projects, tokens and checks; job history with restart and cancel. |
| Why it is right | Uploads use the same rules as staged patches: size, scope, no hidden test paths, digest as the name. |
| Files | `pipeline/admin.py`, `patches.py`, `projects.py`, `frontend/src/pages/Operations/Work.tsx` |
| Tests | `tests/test_platform_api.py`, `operations.e2e.mjs` |
| Result | Passed |
| Unresolved | None; the other 9 faults followed in the [second round](#second-round) |

## Phase 7: code quality

| | |
|---|---|
| Broken | No linter; 206 findings; unused code and packages. |
| Changed | `ruff` and ESLint with rules, all findings fixed, four unused npm packages removed. |
| Why it is right | Only unused code and style were touched. The dashboard made by the old and new code is identical. |
| Files | `ruff.toml`, `requirements-dev.txt`, `frontend/eslint.config.js`, small edits in `tools/` and `tests/` |
| Tests | Full test suite afterwards |
| Result | 0 findings in both linters |
| Unresolved | Old ZIP files, images and historical folders stay; nothing was deleted without approval |

## Phase 8: deployment

| | |
|---|---|
| Broken | The Compose files had never been started. Setup was a list of manual steps with SQL. |
| Changed | `platform.ps1` with setup, start, stop, status, logs, token, backup and restore. Containers without root or extra rights. Separate fast and Docker workflows. |
| Why it is right | Passwords are generated and passed as files. A backup counts only after it was restored once and every table matched. |
| Files | `platform.ps1`, `tools/platform_ctl.py`, `compose.yaml`, `deploy/`, `.github/workflows/` |
| Tests | Real installation, HTTPS, backup and restore, damaged backup, `tests/test_platform_ctl.py` |
| Result | Passed. Setup 2 minutes, start 21 seconds |
| Unresolved | The missing infrastructure is listed in [DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md#what-is-missing-for-a-public-production-service) |

## Phase 9: research integrity

The two outdated tables were replaced after approval, and `analyse.py --check` reports OK. Why they were outdated, and what the results support, is in [RESEARCH_INTEGRITY_REPORT.md](RESEARCH_INTEGRITY_REPORT.md).

On 22 December the hand-built patches of all 12 faults and the 4 AI-written patches of the `faults-v4` live runs were checked with the hidden tests (`tools/oracle.py`, `oracle-v1`). 40 of the 61 hand-built patches got their published label. For F07, F12 and F13 the hidden tests can't support the published labels, and for F08 and F09 they can't tell some wrong patches from right ones. No label, hidden test or table was changed. The results are in [Labels without a record](RESEARCH_INTEGRITY_REPORT.md#labels-without-a-record).

## Phase 10: demonstrations

| Scenario | Result |
|---|---|
| A Automatic repair (F01) | Promoted, 6.7 minutes |
| B Approval by a person (F04) | Escalated, approved by a test script, promoted, 9.4 minutes |
| C Staged rollback (F06, slow patch) | Rolled back in 8.8 s and verified |
| D Killed run | Recovered; healthy app after 7.5 s |
| E Console: reload, second tab, lost connection | Passed |
| F Security | Passed |
| G Phone sizes | Passed in the browser's phone mode |

All used rule-based diagnosis and hand-built patches. The records of A to D are in [evidence/scenarios/](evidence/scenarios/). They come from a copy of the project whose containers and images have the prefix `audit-`.

## Second round

It closed what the first round had left open, and what six separate reviews found: one each of the platform, the interface and the research pipeline, one of everything, one of the documents and one of the last code changes.

On 22 December seven further independent checks followed: of the code, the method, the evidence, the console, the guides, the tests and the documents. What they found was fixed or is listed in [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md).

| Topic | Before | Now | Tests |
|---|---|---|---|
| GitHub checks | The platform could not be installed on GitHub's Linux machines; the browser checks stalled there | Private files are readable for the containers through a group. Each engine has its own job and its own browser | The workflows themselves; the latest results are in [TEST_RESULTS.md](TEST_RESULTS.md) |
| Java libraries | 64 known advisories | 3, two of them rated Critical; the service doesn't use the affected parts | OSV-Scanner in the Docker workflow; it fails on any other |
| Faults | 3 of 12 worked; F08 was never noticed | A separate experiment version, `faults-v4`, has signals for all 12. With `faults-v3` and hand-built patches, one run per fault detected all 12, and for 9 the patch labelled correct was promoted. F11 could not be repaired with its published test; with the corrected test of `faults-v4` its patch labelled correct was promoted. Three live AI runs with `faults-v4`: the model's patch was promoted for F13 and F01, and F06's was rejected at V0. By the hidden tests, F01's promoted patch is correct and F13's can't be judged; the promoted hand-built patches of F07, F12 and F13 can't be judged either | [FAULT_EXPANSION_PLAN.md](FAULT_EXPANSION_PLAN.md) |
| Security rules | A dangerous call written slightly differently passed gate V3 | `config/semgrep-v2.yml` for the platform and `faults-v4`; `config/semgrep-python.yml` for Python projects | `tests/test_security_rules.py` |
| Overfitting check | Could be passed with a constant, a list, a map or a difference | `pipeline/overfit_v3.py`, for `faults-v3` and `faults-v4`, finds these forms. Others [still pass](KNOWN_LIMITATIONS.md#what-the-system-cant-promise) | `tests/test_overfit_v3.py` |
| Monitoring of a release | A missing measurement counted as good | It counts as not measured, never as passed | `tests/test_monitor.py` |
| Crash recovery | An interrupted run of an experiment was taken for somebody else's | Every folder with runs is searched | `tests/test_recovery.py`, and a real killed run |
| Demonstrations | Added rows to the published evidence unless told otherwise | Go to `lab/`; two methods can't share a folder | `tests/test_experiments.py` |
| Network of a deployed patch | Could reach the internet | Its route is removed right after the start | `tests/test_deploy.py`, real containers |
| Workspaces | Every workspace could use every project | Each project names its workspaces | `tests/test_platform_api.py`, `test_releases.py`, `test_worker_loop.py` |
| Restore | Brought revoked tokens back to life | They are revoked again and all sessions end | `tests/test_platform_ctl.py` |
| Restore and backup | An interruption could leave a half-restored platform or an unchecked backup file | The backup is prepared beside the current database and swapped in one step; a backup is called `.partial` until it is proven | `tests/test_platform_ctl.py` |
| Alerts | None | `platform.ps1 watch`, on the screen, in a file and to a webhook | `tests/test_platform_ctl.py` |
| Forgotten browser tabs | Kept themselves signed in | Signed out after 1 hour without use | `tests/test_platform_api.py`, `checks-operations.mjs` |
| Web server | Kept the old address of a replaced API container | Looks it up again every 5 seconds | `tests/test_platform_ctl.py`, real containers |
| Interface | 20 further problems, and a header and tables that did not fit every screen and font | Fixed, see [UI_UX_AUDIT.md](UI_UX_AUDIT.md) | `checks-research.mjs`, `checks-operations.mjs` |
| First load | A page asked for its data only after the app had arrived | Code and data load at the same time | `checks-research.mjs` |
| Tools that write evidence | Four of them replaced recorded files without being asked | They only compare or show; writing needs `--write`. `analyse.py` archives the previous tables whenever one changes, and an interrupted archive is never taken for a complete one | `tests/test_analyse.py`, `test_gen_diffs.py`, `test_deploy.py`, `test_audit_baseline.py` |
| Fault F11 | Its published test asks for an address that the service never had, so no patch could pass | `faults-v4` has a corrected test, and F11's run with it promoted the patch labelled correct; a check compares every address in the visible tests with the service | `tests/test_experiments.py` |
| Kubernetes manifests | Named a route and a namespace that did not exist | Corrected; checked against the published schemas (11 of 12 objects; none exists for the custom resource definition), never deployed | `tests/test_kubernetes_manifests.py` |
| Documents | Named commands that never existed; designs read like descriptions | Corrected, designs marked as such; every command, option and link in the current documents is checked | `tests/test_docs.py` |
| Python types | Not checked | `mypy` in the GitHub checks, also for values that may be missing; no finding in 37 files. It showed 9 places where a missing value could stop a release, the worker or the event history | `tests/test_releases.py`, `test_history_events.py`, `test_admin_setup.py` |
| Tools and console | Project list read in the Windows code page; Excel sheets not read; `logs --lines 0` printed everything; no console filter for evidence imports | Fixed | `tests/test_platform_ctl.py`, `test_blinded_adjudication.py`, `test_deploy_tools.py`, `frontend_hunt.test.tsx` |

The security problems are listed one by one in [SECURITY_AUDIT.md](SECURITY_AUDIT.md). A mistake made while testing, and its repair, are described in [RESEARCH_INTEGRITY_REPORT.md](RESEARCH_INTEGRITY_REPORT.md#a-mistake-during-this-work-repaired).
