# AutoImmune: full project audit

- **Audit dates:** 19 to 21 December 2026
- **Version audited:** branch `upgrade/phase-01`, commit `a011e6a`
- **Method:** the project itself was not changed. All testing ran in separate copies. The live release tests used renamed containers and images, so the project's own lab was not touched.

## Summary

**The core works, but AutoImmune is not production-ready. Score: 62/100.** The pipeline, sandbox, approvals and rollback all did what they claim. The main problems are in the web console, recovery after a crash, and everything needed to run this outside one laptop. No Critical issue was found in its current local-only use.

| Area | Score | Main reason |
|---|---|---|
| Functionality | 17/25 | Core flow works; only 4 of 12 faults run, and some screens break |
| UI/UX | 11/20 | Good desktop results pages and dark mode; unusable on phones |
| Code quality | 12/15 | Strong tests and comments; no linting |
| Security | 11/15 | Strong access control; missing web protections, old Java libraries |
| Performance | 8/15 | Fast API; a 5.7 MB data file blocks every research page |
| Production readiness | 3/10 | One laptop, manual setup, no monitoring |

**State of the audited laptop on 21 December:** the F01 run of 19 December was cut off when Windows shut down unexpectedly at 11:52. It left the faulty app in the `autoimmune-app` container, so the next `python -m pipeline run` should stop with `ForeignContainer`. This was confirmed with the pipeline's own ownership check, not with a full run. If the container is not needed, `docker rm -f autoimmune-app` clears it.

**Severity scale:** Critical, High, Medium, Low. Findings are confirmed by a test or measurement unless they are listed as a potential risk.

## 1. Overview

- **Purpose:** a B.Tech research prototype that detects a fault in a Java service, drafts patches, tests them in Docker, then rejects, escalates or deploys them, and rolls back if needed.
- **Stack:** Python and FastAPI, PostgreSQL, Java 17 with Spring Boot, and React with Vite.
- **Two web parts:** a public research console that reads a static file, and a signed-in `/operations` page that uses the API.

## 2. What works

| Check | Result |
|---|---|
| Python tests | 2,271 passed, 1 skipped (needs symbolic links) |
| Docker tests | 41 of 41 passed, run in parts |
| Java build and tests | 11 of 11 |
| Frontend type check | Clean |
| Frontend unit tests | 95 of 95 |
| Frontend browser regression tests | 11 of 11 |
| Production build | Passes, with a large-bundle warning |
| API roles, tenant isolation and validation | 51 of 51 |
| Full browser flow | A slow patch was approved, deployed, failed its health check and rolled back in 47 s |
| All 75 runs opened in the Explorer | No crashes |
| Secrets in the code or Git history | None found |
| Known vulnerabilities, Python and npm | None |

- **One test failed once:** the laptop slept mid-test and a 60-second job lease expired. It passed when rerun with the laptop kept awake.
- **Not tested:** new live AI calls (daily quota), the full Compose stack, the Kubernetes files, and Safari or Firefox.

## 3. Broken or incomplete

All six are **High**.

- **H1. Blank detail pane.** In the Explorer and Inspector, clicking a row far down the list shows nothing, because the detail is thousands of pixels above.
- **H2. Unusable on phones.** There are no navigation links, and the Explorer's detail pane is 0 px wide.
- **H3. Reviewers approve blind.** They see only hashes and reasons: no diff, no gate results, no comment box. The slow patch in section 2 looked like any other.
- **H4. Jobs disappear.** Refreshing signs the user out, and the validation job and its "Request release" button can't be found again.
- **H5. No recovery after a crash.** A killed run stays "running" forever and blocks the next one.
- **H6. Only 4 of 12 faults run** (F01, F04, F06, F08). The pipeline refuses the other 8 because their detection checks aren't configured. The config notes say this is deliberate for F02 and F07.

## 4. Bugs and root causes

| Bug | Severity | Root cause |
|---|---|---|
| Blank detail pane (H1) | High | `flex-1` overrides the fixed height in [PatchInspector.tsx:130](../../frontend/src/pages/PatchInspector/PatchInspector.tsx#L130) and [PipelineExplorer.tsx:216](../../frontend/src/pages/PipelineExplorer/PipelineExplorer.tsx#L216). A one-line fix applied in the browser solved both. |
| Phone layout (H2) | High | Fixed 360 px list ([PipelineExplorer.tsx:296](../../frontend/src/pages/PipelineExplorer/PipelineExplorer.tsx#L296), [PatchInspector.tsx:199](../../frontend/src/pages/PatchInspector/PatchInspector.tsx#L199)); menu hidden on small screens ([TopNav.tsx:99](../../frontend/src/components/layout/TopNav.tsx#L99)) |
| Old events shown first | Medium | [Operations.tsx](../../frontend/src/Operations.tsx) replays from the first event. With 2,000 events, the newest took 44 s to appear. |
| Results check fails | Medium | `analyse.py --check` reports `pilot_report.md` and `runs.csv` as stale because of the crashed run. The site still shows "ANALYSE: PASS" from its last export. |
| Selected run lost on reload | Medium | The selection isn't stored in the URL |
| Server error on a NUL character | Low | Unvalidated text in the project list and the reject comment ([api.py](../../pipeline/api.py)) |
| Simultaneous release requests | Low | Eight with the same key gave one success and seven 409s; only one release was created ([releases.py:197](../../pipeline/releases.py#L197)) |
| Unknown addresses show a normal page | Low | No 404 page in [App.tsx](../../frontend/src/App.tsx) |

## 5. Security

### Confirmed

- **Medium: outdated Java libraries.** There are 64 published advisories (9 critical, 22 high, 24 moderate, 9 low) across Spring Boot 3.5.6 and its libraries. Whether each one is reachable in this app was not checked.
- **Medium: no login rate limit.** 300 bad logins in a row were all processed. The tokens are long and random, so guessing isn't realistic.
- **Medium: no browser security headers** in [web.conf](../../deploy/web.conf).
- **Medium: tokens never expire,** and revoking one needs a restart.
- **Low: API docs are open without sign-in** on the API port, though not through the web server.

### Potential risks

- **Medium:** deployed patches run with network access, as root, in one lab shared by all tenants.
- **Medium:** the public data file includes the private correctness labels. This is fine on a laptop, not on a public site.

## 6. UI/UX recommendations

- **Phones (High):** show the list, then the detail with a back button, and add a menu.
- **Operations page (Medium):** give it the console's header and theme, link to it from the console, and show which job each event belongs to.
- **Accessibility (Medium):** fix invalid list attributes (316 rows), scroll areas that can't be reached by keyboard, and focus in the ANALYSE pop-up.
- **Landing page (Low):** the title starts at 35% opacity, and it takes about 15 wheel notches before the page scrolls ([PerspectiveTunnelHero.tsx:208](../../frontend/src/components/landing/PerspectiveTunnelHero.tsx#L208)).
- **Overview (Low):** put key numbers first instead of a full-screen "VALIDATE".
- **Tablet (Low):** "AUTO_APPLY" overlaps the next tile in the Explorer.
- **Wording (Low):** the landing page says both "9-Stage" and "10-Stage", and mentions a "canary" that doesn't exist ([LandingPage.tsx](../../frontend/src/pages/Landing/LandingPage.tsx)).

## 7. Performance

| Measurement | Result |
|---|---|
| Landing page, local | Main content after 0.7 s |
| Landing page, simulated fast 4G and slower CPU | Main content after 9.1 s, 6.5 MB downloaded |
| API responses | 8–10 ms without the database, about 65 ms with it |
| 120 open event streams | Simple requests slow to 2–5 s; 45 streams is fine |

- **Medium:** compress and split the data file. Compression alone takes it from 5.7 MB to 0.44 MB.
- **Medium:** load each page's code only when needed (currently one 770 kB file).
- **Low:** reuse database connections; each request currently opens a new one ([persistence.py](../../pipeline/persistence.py)).

## 8. Missing features worth adding

1. A diff and gate-results view for reviewers, with a comment box
2. Job history
3. Patch upload in the browser (currently command line only)
4. Commands to create tenants and tokens (currently hand-written SQL and JSON)
5. Detection checks for the other 8 faults
6. Monitoring, alerts and scheduled backups (none were found)

## 9. Technical debt

- **Medium:** CI has no linting, browser tests or dependency checks. The browser regression tests never use a phone-sized screen.
- **Low:** two unused packages (`clsx`, `tailwind-merge`), one function copied three times (`truncateMiddle`), and six leftover scripts in `frontend/`, some with another person's folder path.
- **Low:** 22 zip files are tracked in Git. About 40 old Docker images and 20 temp folders are never cleaned up.
- **Low:** older documents contradict the current status, which is "not release-ready".

## 10. Roadmap

Times are estimates of Claude's own working time, including tests. A person doing the work should expect to need longer.

| # | Priority | Problem | Proposed change | Files | Impact | Time |
|---|---|---|---|---|---|---|
| 1 | High | Detail pane is blank for rows far down the list | Fix the page height | `PatchInspector.tsx`, `PipelineExplorer.tsx` | Both pages usable on desktop | 5 min |
| 2 | High | A crashed run blocks the next one | Detect dead runs, close them and restore the baseline | `orchestrator.py`, `deploy.py` | No more blocked command | 15 min |
| 3 | High | Reviewers see only hashes | Show the diff and gate results, add a comment box | `api.py`, `Operations.tsx` | Informed approvals | 15 min |
| 4 | High | Jobs are lost on refresh | Add a job list that survives refresh | `api.py`, `jobs.py`, `Operations.tsx` | No lost work | 10 min |
| 5 | High | No menu or detail on phones | Add a phone layout and menu | `TopNav.tsx`, `LandingPage.tsx`, `PatchInspector.tsx`, `PipelineExplorer.tsx` | Works on phones | 15 min |
| 6 | Medium | Files are sent uncompressed, without caching or security headers | Turn on all three | `web.conf` | Much faster and safer | 5 min |
| 7 | Medium | Every research page waits for all data and code | Split the data file and the page code | `App.tsx`, `export_ui_data.py` | Fast first load | 20 min |
| 8 | Medium | Old events come first; two small API bugs | Load newest events first; fix NUL and duplicate-request handling | `api.py`, `releases.py`, `Operations.tsx` | Reliable operations page | 10 min |
| 9 | Medium | Keyboard barriers, no shareable links, no 404 page | Fix accessibility, put the selection in the URL, add a 404 page | `App.tsx`, console pages | Usable by keyboard | 15 min |
| 10 | Medium | CI misses lint, browser and dependency problems | Add those three checks | `.github/workflows/` | Catches regressions | 10 min |
| 11 | Medium | No rate limit or token expiry; manual setup | Add both, plus tenant and token commands | `api.py`, `__main__.py` | Safer access | 20 min |
| 12 | Medium | 64 advisories in Java libraries | Update Spring Boot and rescan | `app/pom.xml` | Clears many of the advisories | 40 min |
| 13 | High | 8 of 12 faults can't run | Design and add their detection checks | `config/`, `faults/` | Completes the study | Depends on the design |
| 14 | High for production | Runs on one laptop only | Hosting, HTTPS, single sign-on, isolated labs, monitoring, backups | `deploy/`, `compose.yaml` | Real deployment | Depends on the hosting |
| 15 | Low | Leftover files and inconsistent wording | Clean up | Various | Tidier project | 10 min |

- **Items 12 and 13 affect the research.** Both change the setup behind the recorded results, so they need a new experiment version. They are best left until after the submission.
- **Items 1–6 are the best value.** They fix five of the six High findings in section 3, plus the slow page load, in about an hour.
- **Nothing in this roadmap has been started.** It is waiting for the owner's approval.
