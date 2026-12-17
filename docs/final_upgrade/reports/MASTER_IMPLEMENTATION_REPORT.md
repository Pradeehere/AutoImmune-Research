# AutoImmune implementation report

2026-12-14 IST. Branch `upgrade/phase-01`, HEAD `e6ed346e4f5a4cbbc32db615df2ea563aa8b8021`, with implementation changes in the working tree. Overall status **PARTIAL**. The superseding directive removed workflow pauses, and implementation proceeded beyond P02.

## 2026-12-15 continuation

Branch `upgrade/phase-01`. The final suites ran on 2026-12-17 on `6df41ae` with a clean tree (see the 2026-12-17 section above); the earlier checks are attributed row by row in the verification evidence. Overall status remains **PARTIAL**: no prompt met all of its original acceptance criteria, and none was promoted to VERIFIED. Each P00–P19 report now ends with a per-criterion table.

This session connected authenticated release end to end. An HTTP request creates a durable release request that is bound to a succeeded validation job and its staged patch. A reviewer verdict must echo the binding hash, and the requester cannot approve. The approval queues a release job. The worker repeats every check, then drives the existing `deploy.release()`. Immediately before cutover it rechecks the abort marker and approval expiry, verifies the image ID, and records a cutover intent. A worker that dies mid-release is reconciled by its successor and never re-run. The API exposes the final state and the audit events.

In Docker, through the real API and worker processes:
- an approved fix was promoted;
- a slow candidate breached the 2,000 ms probe limit and was rolled back to the previous image ID in 5.3 s;
- a hard-killed worker's release was reconciled in 7.5 s.

On `a8a472a` the three cases were repeated with the lab container limits (rerun after database connect timeouts broke their setup in the full suite): release `813b68b4` was promoted, `76476a86` rolled back in 5.5 s and `6b807713` reconciled in 5.5 s. On 2026-12-16 the full Docker suite passed as one command on `f9b0073` (39 of 39): release `ed4d6fc3` was promoted, `9494c380` rolled back in 6.9 s and `8ed4534e` reconciled in 8.2 s.

A real-browser walkthrough also ended in `promoted`. The automated tests issued every approval through reviewer credentials, so no person approved these lab releases.

Isolation tests planted evaluator material and secrets on the host and probed the candidate container. The container saw neither, had no network, socket or capabilities, and did not reuse scratch space. Its memory, PID and scratch limits held after one defect fix: Docker allowed swap beyond the 2 GiB memory limit until the swap cap became `gates-v3`. Lab containers, which run the patched build, now also cap swap and PIDs and drop every capability. Evaluator separation from the shared host account and a VM-backed boundary remain BLOCKED.

Two projects were validated concurrently, and a worker killed during Docker gating had its job recovered by a new worker. A validation that cannot start, because the baseline target test errors or passes instead of failing by assertion, now says so in `not_run_reason`. Through the worker F01 is such a case: its gates stay `not_run`, and P03 traces it to a NullPointerException.

Code review of the release path found three defects, fixed in `a8a472a` with integration tests: an exception inside the cutover was reported as not deployed, a release whose job died stayed `running`, and a full tenant queue at approval gave HTTP 500. The job heartbeat also stopped after one database error, which left the first live Python adapter run stuck; it now retries and logs, and the live Python adapter run succeeded on `f9b0073`.

| Release gate (directive section 18) | Result |
|---|---|
| Authenticated API-to-release-worker integration | PASS, end to end in the local lab |
| Durable release reconciliation | PASS, killed worker reconciled in Docker, plus integration tests |
| Verified promotion and rollback | PASS, by image ID in the lab. No traffic canary. |
| Evaluator isolation at the required level | BLOCKED. Container level passes; host-account and VM separation are missing. |
| Multi-project isolation | NOT MET. Two projects were validated at the same time in separate, per-project gate containers (exits 0, 0 on the code before `a8a472a` and again on `f9b0073`). Release uses one shared lab. |
| Complete worker and validation workflow | PASS. Java Maven end to end. The live Python adapter validation, which failed before `a8a472a` (job stuck after a heartbeat error), succeeded on `f9b0073` (the code of `a8a472a`) with V0–V3 passing. Release stays limited to `java-maven`. |
| Full regression tests | PASS. Final runs on `6df41ae` on 2026-12-17, clean tree: non-Docker 2,250 passed, 1 skipped (symbolic links), 39 deselected, exit 0, with the PostgreSQL tests run; Docker as one command 39 passed, 2,251 deselected, exit 0. Earlier: non-Docker PASS on `a8a472a` in the repeated run (1 failed, 2,167 passed, 1 skipped, 39 deselected in 852.55 s, exit 1; repeated: 2,168 passed, 1 skipped, 39 deselected, exit 0 (one failure from a database connection timeout; it passed alone)). Docker: the full suite as one command passed 39 of 39 on `f9b0073` (the code of `a8a472a`) on 2026-12-16 (exit 0); an earlier run on `a8a472a` exited 1 from timeouts, and its 9 affected tests then passed rerun as one command. Frontend 95 of 95 unit tests passed, 0 failed. |
| Security and authorization tests | PASS in the tested scope. Independent security review is outstanding. |
| Research evidence integrity | PASS, raw evidence and outputs unchanged |
| Research output freshness | PASS. `results/` and the three committed `docs/research/*.csv` files match the current inputs: after the owner-approved regeneration of the CSVs on 2026-12-17, `tools/reproduce_research.py --check` exited 0 (on `6df41ae` it had exited 1, because they predated `reproduce-research-v2`). Later the same day the 53-unit, oracle and McNemar claims in the `docs/research/` prose, including the manuscript draft, were corrected to these outputs and the two PDFs regenerated. On a further owner instruction the remaining claim text in the research, top-level and `docs/` documents was re-checked against these outputs and corrected, with the corrections marked in dated documents. Then, on owner instruction, `results/risk/` and `results/cost/`, outside the official check, were regenerated with the current tools: no estimate changed, and the risk files now count 52 LLM units. Then, also on owner instruction, the UI exporter was fixed (`export-v4`) and the committed UI snapshot `frontend/public/data/evidence_snapshot.json`, an older schema-1 export, was replaced by a current export; the console tests pass on it, and a second regeneration of risk, cost and the snapshot matched apart from generation timestamps. |
| Reproducible setup | PASS on this machine. A person's second-machine install was not done; the README steps passed on a fresh GitHub-hosted Windows machine without Docker or a database (2026-12-17). |
| Verified infrastructure and CI | PASS in the tested scope. Hosted CI now runs: on 2026-12-17 a push trigger was added, and the first hosted run (`7156cb4`, GitHub Actions run 50015590797) passed every step: PostgreSQL migration, the Python, contract and database tests, the Java package and tests, and the frontend tests and build (the per-test counts were not read, because GitHub serves job logs only to signed-in users). The second hosted run (`dc6eaf7`, run 50044439704) also passed. Compose after `0002_release` passed all 15 checks on this machine on 2026-12-17 (`dc6eaf7`): configuration, migration to `0002_release`, row-level security enabled and forced on both release tables, a healthy API running as a non-root user, the web pages, and authenticated and unauthenticated requests through the proxy, then a clean teardown. The first attempt that day failed only on the check script's own wrong expected string for row-level security (`t` instead of `true`); the two attempts on 2026-12-16 had failed on network errors. |

**The software is not release-ready.** Research publication is a separate gate. It is also not met: there are 0 held-out faults, only 3 descriptive post-freeze live model runs, no independent human ratings, no frozen protocol v2 and no independent reproduction. The manuscript remains NOT_READY. Details: [execution state](../EXECUTION_STATE.md) · [verification evidence](../evidence/FINAL_VERIFICATION.md#2026-12-15-final-verification) · [release and isolation evidence](../evidence/RELEASE_AND_ISOLATION_2026-12-15.md).

## Earlier status (2026-12-14, with an earlier 2026-12-15 Docker rerun)

| Prompts | Status in this execution | Evidence |
|---|---|---|
| P00 | PARTIAL | [Forensic audit, acceptance matrix and command results](P00.md) |
| P01 | PARTIAL | [Defect repairs, regression results and staged evidence](P01.md) |
| P02 | PARTIAL | Proposed contracts passed 1,175 tests. Human sign-off and interface freeze are pending. [P02 report](P02.md) |
| P03–P09 | PARTIAL | Pinned local targets, PostgreSQL evidence and jobs, sandbox and benchmark controls. [Phase 2 report](PHASE_2_REUSABLE_PLATFORM_REPORT.md) |
| P10–P15 | PARTIAL | Literature checks, private reviewer packets and reproducible pilot analysis. [Phase 3 report](PHASE_3_RESEARCH_REPORT.md) |
| P16–P19 | PARTIAL | Private API and browser workflow, Compose configuration and manuscript draft. [Phase 4 report](PHASE_4_PRODUCT_PUBLICATION_REPORT.md) |

The private application started on loopback with a production frontend build, Uvicorn and PostgreSQL 17.12. The browser verified sign-in, registration, queue submission, event delivery and cancellation. Database tests verified migrations, transactions and worker fencing. The original 222-row evidence archive imported idempotently, and a 250-row test database restored from an isolated binary COPY backup. Maven packaged the Java service and all 11 tests passed. Runtime smoke checks returned health UP and orders HTTP 200.

The remediation pass connected to Docker's local `desktop-linux` context. Compose image builds, fresh migrations, startup, authentication and a standard PostgreSQL dump/restore smoke check passed. An authenticated API request reached the real worker, completed Maven V0–V3 and persisted the result. The separate lab release adapter verified promotion and rollback after an injected probe mismatch. The private API still exposes validation only. It has no authenticated release endpoint.

The 2026-12-15 continuation verified PostgreSQL access from the host worker over a loopback-only port. All 31 Docker-marked cases recorded passes across two runs. The original run recorded the first 29 passes before its session became unavailable, and both remaining cases passed on explicit rerun.

The remediation pass reproduced stale content in 14 published analysis files, archived the previous versions and regenerated them with the canonical command. The official freshness check passed. All generated analysis files matched a separate regeneration byte for byte and the raw research JSONL hashes were preserved.

The risk, validation-cost and static UI export also regenerated privately. The checked-in static research snapshot still needs a reviewed publication refresh under P00-04. P00-07 remains open for physical evaluator separation and the VM-backed third-party execution boundary.

The prospective split checker now requires per-fault provenance, rejects cross-split fault clusters, and requires two held-out sources. The frozen pilot has three development faults and zero held-out faults. No new model calls or reviewer ratings enter the regenerated pilot. Independent review and interface sign-off remain open for P00–P02. The manuscript is NOT_READY, and no prompt met all original acceptance criteria.

[Setup and reproduction](../LOCAL_PLATFORM.md) · [Sanitized verification evidence](../evidence/FINAL_VERIFICATION.md) · [Execution tracker](../EXECUTION_STATE.md)
