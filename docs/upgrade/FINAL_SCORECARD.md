# Final scorecard

For the project team and examiners. State of 22 December 2026. The same reviewer built the upgrade and gives these points, so an independent review could judge differently.

**88 of 100.** It was 62 before the upgrade, 84 after its first round on 21 December and 87 earlier on 22 December, before `mypy` checked missing values. The target of 95 was not reached: one fault is repaired only when every patch is deployed in turn, the hidden tests can't judge three faults, and nothing ran on a real server, phone or screen reader. Points are given only for what was tested here.

| Verdict | |
|---|---|
| Demonstration | **Ready.** Every platform check passed with the final code on 22 December; rehearse once with the steps [below](#before-the-demonstration) |
| Production | **Not ready**: no server, no public certificate, releases go to one local container |

| Area | Before | 21 December | Now |
|---|---|---|---|
| A Functionality | 17/25 | 22/25 | 23/25 |
| B Interface | 11/20 | 17/20 | 17/20 |
| C Code quality | 12/15 | 14/15 | 15/15 |
| D Security | 11/15 | 13/15 | 13/15 |
| E Performance | 8/15 | 13/15 | 14/15 |
| F Production readiness | 3/10 | 5/10 | 6/10 |
| **Total** | **62** | **84** | **88** |

In the tables below, "21 Dec" is the number of points given then.

## A Functionality, 25 points

| Part | 21 Dec | Now | Evidence | Still missing |
|---|---|---|---|---|
| Pipeline and faults | 6/7 | 6/7 | All 12 faults detected. A patch was promoted for 11: the one labelled correct for 10 (F11 with `faults-v4`), and for F07 one that refuses the attack. Two of three runs with AI-written patches repaired their fault. [Runs](TEST_RESULTS.md#the-12-faults) | F05: the shortest patch passing the gates was wrong; only with `--deploy-each` was the correct one promoted. F06's AI patch was malformed |
| Deployment and rollback | 5/5 | 5/5 | Two releases in the browser with the final code: promoted in 147 s, rolled back in 139 s. A wrong patch that passed every gate (F05) was rolled back by the health window. Lab and release tests 4 of 4 | – |
| Jobs and crash recovery | 5/5 | 5/5 | [A killed run recovered](evidence/scenarios/D_f01_recovery.json); lost claims refused; the release test with a killed worker passed; `watch --restart-worker` restarted a killed worker | – |
| Approvals and workflows | 5/5 | 5/5 | Approval in the browser with the final code; own approval refused; F01's AI patch that needed a person was not deployed without one | – |
| Fault coverage | 1/3 | 2/3 | 12 of 12 detected with the separate experiment version; 60 checks of the healthy service raised no false alarm. The published pilot still covers 3. [Fault coverage](FAULT_EXPANSION_PLAN.md) | In 10 of 12 runs the file to repair was copied from the fault's description; the signals were designed knowing the faults |

## B Interface, 20 points

| Part | 21 Dec | Now | Evidence | Still missing |
|---|---|---|---|---|
| Visual quality | 4/5 | 4/5 | [Screenshots](UI_UX_AUDIT.md#screenshots), one design in both themes | Opinion of outside users |
| Navigation | 4/4 | 4/4 | Every record has an address; Back and reload work. Browser checks 69 of 69 in all three engines | – |
| Phone and tablet | 3/4 | 3/4 | Seven widths in Chromium, Firefox and WebKit; the list now scrolls to the record that is opened | A real phone; Safari itself |
| Accessibility | 2/3 | 2/3 | [No automatic finding](UI_UX_AUDIT.md#sizes-and-accessibility); focus moves to new content; keyboard checked; contrast of the warning colour corrected | A screen reader |
| Clarity and states | 4/4 | 4/4 | Loading, empty, error, offline, "no worker"; a dialog closed while sending shows the outcome on the page | – |

## C Code quality, 15 points

| Part | 21 Dec | Now | Evidence | Still missing |
|---|---|---|---|---|
| Architecture | 4/4 | 4/4 | Same design and tools; new parts in small modules. [Report](IMPLEMENTATION_REPORT.md) | – |
| Tests | 5/5 | 5/5 | 2,923 Python tests without Docker, all 56 Docker tests, 187 component checks, Java 11 of 11. New safety tests were each shown to fail when their rule is broken. [Results](TEST_RESULTS.md#final-results) | – |
| Style and types | 2/3 | 3/3 | `ruff`, `mypy`, ESLint and TypeScript without finding on 22 December; `mypy` checks values that may be missing, and the 9 real defects it showed are fixed with tests. [`mypy.ini`](../../mypy.ini) | The published overfitting check is left out on purpose: it is not edited, so that old results stay reproducible |
| Documents and old parts | 3/3 | 3/3 | Commands and links in the current documents are [tested](../../tests/test_docs.py); 51 checks pass | [Clean-up](CLEANUP_PLAN.md) is planned, not done |

## D Security, 15 points

| Part | 21 Dec | Now | Evidence | Still missing |
|---|---|---|---|---|
| Sign-in | 4/4 | 4/4 | Ending and revocable tokens, protected sessions, attempt limit, sign-out after 1 hour without use. Revoking ended sign-in and session at once with the final code. [Audit](SECURITY_AUDIT.md) | No single sign-on |
| Workspaces and API | 4/4 | 4/4 | Row-level security; each project names its workspaces; rights and input tests | All workspaces share one lab |
| Sandbox and running service | 3/4 | 3/4 | No network in the gates; the service runs without root, and its way to the network is removed right after the start; all 52 gate and hostile-container tests passed. [Containers](SECURITY_AUDIT.md#containers) | A short moment with network at the start; a patch written to deceive could [fake its test reports](KNOWN_LIMITATIONS.md#what-the-system-cant-promise) |
| Packages and browser | 2/3 | 2/3 | Python and npm: 0 known problems. Java: 3 advisories instead of 64, [none applies](SECURITY_AUDIT.md#java-advisories); scan passed on GitHub | The 3 need Spring Boot 4 |

No independent security test was made.

## E Performance, 15 points

| Part | 21 Dec | Now | Evidence | Still missing |
|---|---|---|---|---|
| Data and files | 5/5 | 5/5 | First data 47 kB instead of 444 kB compressed. [Report](PERFORMANCE_REPORT.md#pages) | – |
| Measured in the browser | 3/4 | 4/4 | Every page under 2.5 s on the slow phone profile with the final version; the research overview on a phone 2.35 s instead of 2.6 s. [Report](PERFORMANCE_REPORT.md#the-final-version) | Simulated phone only |
| API and database | 3/3 | 3/3 | 9 to 11 ms per request without load on 22 December | – |
| Streams and simultaneous use | 2/3 | 2/3 | 120 streams and 20 readers for 3 minutes: 13,680 requests, 0 failed, median 138 ms. [Load test](PERFORMANCE_REPORT.md#load-test) | One laptop as client and server; no real users |

## F Production readiness, 10 points

| Part | 21 Dec | Now | Evidence | Still missing |
|---|---|---|---|---|
| Setup and deployment | 1/3 | 2/3 | Installed fresh with the final code in 135 s, with HTTPS earlier, and on GitHub's Linux machines. Kubernetes files checked against the published schemas. [Guide](DEPLOYMENT_GUIDE.md) | Server, public certificate; Kubernetes files never deployed |
| CI | 1/2 | 1/2 | [Workflows run on GitHub](TEST_RESULTS.md#github); every job passed for `25bcc6e` except one check in each browser job, since corrected | The final version has not run on GitHub: it is not pushed |
| Monitoring and recovery | 2/3 | 2/3 | `status` and `watch` reported a stopped API and a killed worker with the final code, and `watch` restarted the worker; start with Windows | Nobody is told when the computer itself is off |
| Backup and secrets | 1/2 | 1/2 | Backup, damaged backup and restore with the final code; each backup is restored once before it counts; no secret in the Git history | A copy on another machine |

## Open problems by severity

| Severity | Problem |
|---|---|
| Critical | None known |
| High | The hidden tests of F07, F12 and F13 can't judge a patch, so their published labels have no basis in a hidden-test run; those of F08 and F09 pass some patches built to be wrong. A decision for the authors: [Research integrity](RESEARCH_INTEGRITY_REPORT.md#labels-without-a-record) |
| Medium | The console's data shows the correctness label of each patch, a deliberate choice: decide again before hosting it. All workspaces share one lab. In F05 the pipeline chose the shortest of three patches that passed every gate, and it was wrong |
| Low | See [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) |

**About the research:** the 12-fault runs used hand-built patches. In three runs with AI-written patches, the model found the right file and line each time. F13 and F01 were repaired; F01's patch is correct by the hidden tests, F13's can't be judged. F06's patch had the right change in a malformed diff and was rejected. Three runs give no success rate.

## What would bring more points

| Step | Needs |
|---|---|
| Test on real phones, with a screen reader and with outside users | Devices and people |
| Install on a server with a certificate, and keep backups elsewhere | Server and accounts |
| Load from several computers, for hours | Computers and time |
| Independent security test, and the second reviewer's check of the labels | Other people |
| Spring Boot 4 | Work; the hidden tests must be adapted |

Real phones and a screen reader could bring up to 2 points (B), a server with a certificate and backups elsewhere up to 3 (F), several computers for load 1 (E), an independent security test 1 to 2 (D). Repairing the hidden tests is the authors' decision and needs a new oracle version.

## Before the demonstration

1. Install the packages: `.\.venv\Scripts\python -m pip install -r requirements-platform.txt`.
2. Rehearse once with the [demo guide](FINAL_DEMO_GUIDE.md).
