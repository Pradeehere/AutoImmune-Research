# Baseline before the upgrade

- **State measured:** branch `upgrade/phase-01`, commit `a011e6a`, clean working tree, 19 to 21 December 2026.
- **Machine:** Windows 11, 8 CPUs, 7.7 GB memory, Docker Desktop with a 3.9 GB virtual machine.
- **Source:** the full audit in [docs/audit/FULL_AUDIT_2026-12-21.md](../audit/FULL_AUDIT_2026-12-21.md). Score then: **62/100**.
- Every test ran in a copy of the project with renamed containers, so the project's own lab was not touched.

## Inventory

| Part | What was there |
|---|---|
| Command line | `python -m pipeline run`, `stage-patch`, `evidence-import`; plus `analyse.py`, `tools/export_ui_data.py`, `tools/reproduce_research.py` |
| Pipeline | observe, detect, diagnose, draft patches, gates V0 to V3, risk tier, decide, deploy, health window, promote or roll back, record |
| API | FastAPI, 14 routes under `/v1` plus `/health` and `/ready`; bearer token per request; server-sent events |
| Database | PostgreSQL, migrations `0001_platform` and `0002_release`, 19 tables, forced row-level security per tenant |
| Jobs | `queued`, `running`, `succeeded`, `dead`, `cancelled`; 60-second lease with a fence number; `target.validate` and `target.release` |
| Releases | `awaiting_approval`, `queued`, `running`, then `promoted`, `rolled_back`, `rejected`, `aborted` or `unverified`; approval bound to `binding_sha256` |
| Sandbox | Docker, no network, memory, process and time limits, no Docker socket |
| Frontend | React and Vite: landing page, five console pages, risk and cost pages, one `/operations` page |
| Faults | 12 defined (F01 to F09, F11 to F13); 4 accepted by the pipeline (F01, F04, F06, F08) |
| Evidence | 75 runs and 222 evidence rows in the published snapshot |
| CI | `platform-checks.yml` (Python, PostgreSQL, Java, frontend unit tests and build), `fresh-install.yml` (Windows README check) |
| Deployment files | `compose.yaml`, `deploy/`, Kubernetes files; none of them had been started in the audit |

## Baseline checks

| Check | Command | Exit | Time | Result |
|---|---|---|---|---|
| Python, fast suite | `pytest -m "not docker"` in three parts at once | 0 | 97 s | 2,271 passed, 1 skipped (this Windows account can't create symbolic links) |
| Python, Docker tests | `pytest -m docker` in parts | 0 | release part 493 s, others not kept | 41 of 41 passed. In the first run of the release part one test failed: the laptop slept and a 60 s lease ended. It passed with the laptop kept awake. |
| Java | `mvn -f app/pom.xml package` | 0 | not kept | 11 of 11 |
| Frontend unit tests | `npm test` | 0 | 1.6 s | 95 of 95 |
| Frontend build | `npm run build` | 0 | not kept | passes; warning about a 770 kB file |
| Browser regressions | `node tests/e2e/regressions.e2e.mjs` | 0 | not kept | 11 of 11, desktop size only |
| API access rules | own script, 51 requests | 0 | not kept | 51 of 51 |
| Known vulnerabilities | `pip-audit`, `npm audit`, OSV for Java | – | – | Python 0, npm 0, Java 64 advisories |
| Published results | `python analyse.py --check` | **1** | – | **Stale**: `pilot_report.md` and `runs.csv` lack the run that was interrupted on 19 December |
| Python lint | `ruff` default rules | **1** | – | 206 findings; no linter was configured |
| TypeScript lint | none configured | – | – | not run |
| Compose, Kubernetes, live AI, Safari, Firefox | – | – | – | **not tested** |

## Findings

Severity: High blocks a main task; Medium is a risk or a clear defect; Low is cosmetic or rare. No Critical finding.

| # | Severity | Finding | Root cause | How to reproduce at `a011e6a` |
|---|---|---|---|---|
| H1 | High | Explorer and Inspector show a blank detail for rows far down the list | `flex-1` cancels the fixed height: `PatchInspector.tsx:130`, `PipelineExplorer.tsx:216`. The page is 21,598 px tall. | Open `/console/inspector`, scroll the list down, click a row |
| H2 | High | Unusable on phones | Fixed 360 px list (`PipelineExplorer.tsx:296`, `PatchInspector.tsx:199`); navigation hidden (`TopNav.tsx:99`) | Open the Explorer 390 px wide: the detail is 0 px wide |
| H3 | High | Reviewers approve without seeing the change | The API returned hashes and reasons only | Sign in as reviewer with a release waiting |
| H4 | High | A reload loses the session and the job | Token and job kept only in page memory; no job list in the API | Queue a validation and press F5 |
| H5 | High | A killed run stays "running" and blocks the next | Nothing compared the record with the real state | Kill `python -m pipeline run` after the faulty app is up, then run again: `ForeignContainer` |
| H6 | High | 8 of 12 faults can't run | No detection probes; deliberate for F02 and F07 | `python -m pipeline run --fault F05` |
| M1 | Medium | Newest events arrive last | The page replayed from the first event | Store 2,000 events: the newest shows after 44 s |
| M2 | Medium | "ANALYSE: PASS" shown while the check fails | The label came from the last export | Compare the page with `python analyse.py --check` |
| M3 | Medium | Selected run lost on reload | Selection not in the address | Select a run and press F5 |
| M4 | Medium | 64 advisories in Java libraries (9 critical, 22 high, 24 moderate, 9 low) | Spring Boot 3.5.6 | OSV query for the libraries in `order-service.jar` |
| M5 | Medium | No sign-in rate limit, tokens never expire, revoking needs a restart | Tokens read once from a JSON file | 300 wrong sign-ins are all processed |
| M6 | Medium | No security headers, compression or caching rules | `deploy/web.conf` | `curl -I` |
| M7 | Medium | Every research page loads 5.7 MB of data and 770 kB of code | One snapshot file, one script file | Network panel |
| M8 | Medium | Patched services run as root with network access, in one lab for all tenants | `pipeline/deploy.py` | `docker inspect autoimmune-app` |
| M9 | Medium | 316 list rows with invalid accessibility attributes, scroll areas out of keyboard reach | `aria-selected` on buttons, no `tabindex` | axe on the console pages |
| M10 | Medium | CI has no lint, browser or dependency checks | workflow | read `platform-checks.yml` |
| L1 | Low | HTTP 500 for a NUL character | Text not validated before PostgreSQL | `POST /v1/jobs` with `\u0000` |
| L2 | Low | Eight simultaneous requests with one key: one 202, seven 409 | Insert race in `releases.py:197` | Send eight at once |
| L3 | Low | Unknown addresses show a normal page | No route check in `App.tsx` | Open `/no/such/page` |
| L4 | Low | API documentation open without sign-in on the API port | FastAPI default | Open `/docs` on the API port |
| L5 | Low | A new database connection for every request | `persistence.py` | About 55 ms of each request |

**Found while building the upgrade, also present at the baseline:**

- The API image did not contain `config/decision.yaml`, which the API reads for every release request. A release request in Compose would have failed.
- The Compose setup had no way to create the restricted database login, a workspace or a token.

## Baseline performance

Same browser, same machine, local server. "Slow" is a simulated fast 4G connection with a CPU four times slower.

| Measurement | Result |
|---|---|
| Landing page, main content (LCP), local and slow | 672 ms and 9,088 ms; 6.48 MB downloaded |
| Pipeline Explorer, main content, local and slow | 580 ms and 8,332 ms |
| Operations sign-in, main content, local and slow | 240 ms and 1,508 ms; 0.81 MB downloaded |
| JavaScript, CSS, data | 769.6 kB, 39.8 kB, 5,671,545 bytes |
| API: `/health`, `/v1/session`, `/v1/projects`, `/v1/releases` | 8, 10, 63, 67 ms |
| With 45 open event streams: simple request, database request | 101 ms, 406 ms |
| With 120 open event streams: simple request, database request | 1.8 s, 4.7 s |
| Newest event after 2,000 older ones | 44.4 s |
