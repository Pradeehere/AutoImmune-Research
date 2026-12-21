# Final scorecard

For the project team and examiners. 21 December 2026. The same reviewer built the upgrade and gave these points, so an independent review could judge differently.

**84 of 100, up from 62. The target of 95 was not reached.** Points were given only for what was tested here. Most of the missing points need a server, other devices or a decision by the team, not more code.

| Verdict | |
|---|---|
| Demonstration | **Ready** on this computer, after the two steps [below](#before-the-demonstration) |
| Production | **Not ready** |

| Area | Before | Now |
|---|---|---|
| A Functionality | 17/25 | **22/25** |
| B Interface | 11/20 | **17/20** |
| C Code quality | 12/15 | **14/15** |
| D Security | 11/15 | **13/15** |
| E Performance | 8/15 | **13/15** |
| F Production readiness | 3/10 | **5/10** |
| **Total** | **62** | **84** |

## A Functionality, 22 of 25

| Part | Points | Evidence | Why not more |
|---|---|---|---|
| Pipeline and faults | 6/7 | F01, F04 and F06 ran from fault to result | F08 is accepted, but its race condition isn't detected |
| Deployment and rollback | 5/5 | Real releases and rollbacks; the restored image was verified | |
| Jobs and crash recovery | 5/5 | Killed runs and workers recovered; lost claims refused | |
| Approvals and workflows | 5/5 | Two people in the browser; own approval refused | |
| Fault coverage | 1/3 | All 12 documented | 3 of 12 work; 8 stay off until you approve them |

## B Interface, 17 of 20

| Part | Points | Evidence | Why not more |
|---|---|---|---|
| Visual quality | 4/5 | Screenshots, one design in both themes | No opinion from outside users |
| Navigation | 4/4 | Every record has an address; Back and reload work | |
| Phone and tablet | 3/4 | Seven widths without defects | No real phone |
| Accessibility | 2/3 | No automatic finding; keyboard checked | No screen reader |
| Clarity and states | 4/4 | Loading, empty, error, offline, "no worker" | |

## C Code quality, 14 of 15

| Part | Points | Evidence | Why not more |
|---|---|---|---|
| Architecture | 4/4 | Same design and tools; new parts in small modules | |
| Tests | 5/5 | 2,358 Python, 41 Docker, 125 component and 52 browser checks | |
| Style and types | 2/3 | `ruff`, ESLint and TypeScript without findings | Python types aren't checked |
| Documents and old parts | 3/3 | Twelve current documents, README | |

## D Security, 13 of 15

| Part | Points | Evidence | Why not more |
|---|---|---|---|
| Sign-in | 4/4 | Ending and revocable tokens, protected sessions, attempt limit | |
| Workspaces and API | 4/4 | Row-level security, rights and input tests | |
| Sandbox and running service | 3/4 | No network in the gates; the service runs without root | A deployed patch can reach the network |
| Packages and browser | 2/3 | Python and npm 0, security headers, strict script rules | 64 Java advisories until the update is approved |

## E Performance, 13 of 15

| Part | Points | Evidence | Why not more |
|---|---|---|---|
| Data and files | 5/5 | First data 89% smaller, pages load separately | |
| Measured in the browser | 3/4 | Landing page 9.8 s → 2.3 s | Simulated phone only; overview 2.6 s |
| API and database | 3/3 | 5 to 32 ms | |
| Streams and simultaneous use | 2/3 | 120 streams at 11 ms | One laptop; no long test |

## F Production readiness, 5 of 10

| Part | Points | Evidence | Why not more |
|---|---|---|---|
| Setup and deployment | 1/3 | Real installation with HTTPS on this computer | No server, no public certificate |
| CI | 1/2 | Workflows written, syntax checked | They never ran on GitHub |
| Monitoring and recovery | 2/3 | Status, logs, recovery tested | No alerts |
| Backup and secrets | 1/2 | Backup restored and compared | No copy on another machine |

## Open problems by severity

| Severity | Problem |
|---|---|
| Critical | None known |
| High | 9 of 12 faults don't work from start to end: 8 are refused with a reason, F08 isn't detected. Changing that changes the experiment |
| Medium | Java libraries of the demo app (some advisories are rated critical, none of those was found reachable); network access of a deployed patch; correctness labels in the public data file |
| Low | See [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) |

## How to get closer to 95

| Step | Points | Needs |
|---|---|---|
| Enable and test the other faults, detect F08 | up to 3 | Your approval as a new experiment version |
| Push and let the workflows run | 1 | Your approval |
| Adopt the Java update; limit the network of deployed patches | 2 | Your approval; some work |
| Test on real phones, with a screen reader and with users | 3 | Devices and people |
| Install on a server with a certificate, alerts and backups elsewhere | 4 | Server and accounts |
| Python type check, faster overview, longer load test | 3 | Work only |

## Before the demonstration

1. Install the new package: `.\.venv\Scripts\python -m pip install -r requirements-platform.txt`.
2. Rehearse once with the [demo guide](FINAL_DEMO_GUIDE.md).
