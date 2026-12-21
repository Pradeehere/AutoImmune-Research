# Implementation report

For the project team and reviewers. Work done on 21 December 2026 on branch `upgrade/phase-01`, starting from commit `a011e6a`. It is committed to that branch and **not pushed**. Test counts and commands are in [TEST_RESULTS.md](TEST_RESULTS.md).

## Overview

| Phase | Result | Still open |
|---|---|---|
| 0 Baseline | Done | – |
| 1 Reliability | Done | – |
| 2 Backend workflows | Done | – |
| 3 Interface | Done | Real phones, Safari, Firefox, screen readers |
| 4 Performance | Targets met | Overview page on a slow phone: 2.6 s |
| 5 Security | Done | Java update waits for approval |
| 6 Missing features | Done, except the 8 extra faults | Enabling faults waits for approval |
| 7 Code quality | Done | – |
| 8 Deployment | Works on one computer | Server, certificate, alerts; first run of the GitHub workflows |
| 9 Research integrity | Checked; two outdated tables replaced with approval | The console's data needs a new export |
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
| Unresolved | Not tested on real phones, other browsers or with a screen reader |

## Phase 4: performance

| | |
|---|---|
| Broken | 5.7 MB of data and one 770 kB script on every research page; no compression. |
| Changed | A small core file plus one file per run, pages loaded when needed, compression and long caching, graphics effects only after the page is ready. |
| Why it is right | The published data file is unchanged. The build splits it, and a test compares the parts with the original. |
| Files | `frontend/build/split-snapshot.mjs`, `lib/data.ts`, `lib/pages.tsx`, `App.tsx`, `vite.config.ts`, `deploy/nginx/` |
| Tests | Before and after under the same conditions, [PERFORMANCE_REPORT.md](PERFORMANCE_REPORT.md) |
| Result | Landing page 9.8 s → 2.3 s on the slow phone profile; first data 444 kB → 47.5 kB compressed |
| Unresolved | Overview 2.6 s. Operations sign-in 0.08 s slower on a fast connection |

## Phase 5: security

| | |
|---|---|
| Broken | Tokens never ended and could only be revoked by a restart; unlimited sign-in attempts; no security headers; the token was kept in page memory. |
| Changed | Hashed tokens with an end date and instant revoking, server sessions in a protected cookie, protection against forged requests, attempt limit, headers, HTTPS mode. The deployed app runs without root and with read-only files. |
| Why it is right | A stolen database holds no usable token, and scripts in the page can't read the session. |
| Files | `pipeline/credentials.py`, `api.py`, `deploy.py`, `deploy/nginx/site.conf`, `deploy/web-tls.conf`, `compose.yaml` |
| Tests | API tests, HTTPS check against the running platform, dependency and secret scans |
| Result | Passed; 0 known problems in Python and npm packages. Details in [SECURITY_AUDIT.md](SECURITY_AUDIT.md) |
| Unresolved | 64 Java advisories in the demo app until `java-deps-v2` is approved |

## Phase 6: missing features

| | |
|---|---|
| Broken | Patches, workspaces, projects and tokens needed scripts or SQL. |
| Changed | Upload with preview and checks; `python -m pipeline admin` for workspaces, projects, tokens and checks; job history with restart and cancel. |
| Why it is right | Uploads use the same rules as staged patches: size, scope, no hidden test paths, digest as the name. |
| Files | `pipeline/admin.py`, `patches.py`, `projects.py`, `frontend/src/pages/Operations/Work.tsx` |
| Tests | `tests/test_platform_api.py`, `operations.e2e.mjs` |
| Result | Passed |
| Unresolved | 8 of 12 faults stay off, and F08 runs but isn't detected. [FAULT_EXPANSION_PLAN.md](FAULT_EXPANSION_PLAN.md) covers all twelve |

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
| Unresolved | The workflows never ran on GitHub. The missing infrastructure is listed in [DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md#what-is-missing-for-a-public-production-service) |

## Phase 9: research integrity

The two outdated tables were replaced after approval, and `analyse.py --check` reports OK. Why they were outdated, and what the results support, is in [RESEARCH_INTEGRITY_REPORT.md](RESEARCH_INTEGRITY_REPORT.md).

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

## Waiting for your decision

1. Export the console's data again, so that it shows 76 runs like the tables.
2. Adopt the Java update as a new experiment version.
3. Enable more faults.
4. Remove old demo images.
5. Push the branch, so that the GitHub workflows run once.
