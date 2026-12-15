# AutoImmune implementation report

2026-12-14 IST. Branch `upgrade/phase-01`, HEAD `e6ed346e4f5a4cbbc32db615df2ea563aa8b8021`, with implementation changes in the working tree. Overall status **PARTIAL**. The superseding directive removed workflow pauses, and implementation proceeded beyond P02.

## 2026-12-15 continuation

Branch `upgrade/phase-01` at `e0f87c7`, with this session's work uncommitted. Overall status remains **PARTIAL**: no prompt met all of its original acceptance criteria, and none was promoted to VERIFIED. Each P00–P19 report now ends with a per-criterion table.

This session connected authenticated release end to end. An HTTP request creates a durable release request that is bound to a succeeded validation job and its staged patch. A reviewer verdict must echo the binding hash, and the requester cannot approve. The approval queues a release job. The worker repeats every check, then drives the existing `deploy.release()`. Immediately before cutover it rechecks the abort marker and approval expiry, verifies the image ID, and records a cutover intent. A worker that dies mid-release is reconciled by its successor and never re-run. The API exposes the final state and the audit events.

In Docker, through the real API and worker processes:
- an approved fix was promoted;
- a slow candidate breached the 2,000 ms probe limit and was rolled back to the previous image ID in 5.3 s;
- a hard-killed worker's release was reconciled in 7.5 s.

A real-browser walkthrough also ended in `promoted`. The automated tests issued every approval through reviewer credentials, so no person approved these lab releases.

Isolation tests planted evaluator material and secrets on the host and probed the candidate container. The container saw neither, had no network, socket or capabilities, and did not reuse scratch space. Its memory, PID and scratch limits held after one defect fix: Docker allowed swap beyond the 2 GiB memory limit until the swap cap became `gates-v3`. Evaluator separation from the shared host account and a VM-backed boundary remain BLOCKED.

| Release gate (directive section 18) | Result |
|---|---|
| Authenticated API-to-release-worker integration | PASS, end to end in the local lab |
| Durable release reconciliation | PASS, killed worker reconciled in Docker, plus integration tests |
| Verified promotion and rollback | PASS, by image ID in the lab. No traffic canary. |
| Evaluator isolation at the required level | BLOCKED. Container level passes; host-account and VM separation are missing. |
| Multi-project isolation | NOT MET. @@CONCURRENT_GATE@@ Release uses one shared lab. |
| Complete worker and validation workflow | PASS for Java Maven. A live Python adapter run was not repeated. |
| Full regression tests | @@SUITES_GATE@@ |
| Security and authorization tests | PASS in the tested scope. Independent security review is outstanding. |
| Research evidence integrity | PASS, raw evidence and outputs unchanged |
| Research output freshness | PASS |
| Reproducible setup | PASS on this machine. A second-machine install was not done. |
| Verified infrastructure and CI | BLOCKED. Hosted CI did not run, and Compose was not repeated after `0002_release`. |

**The software is not release-ready.** Research publication is a separate gate. It is also not met: there are 0 held-out faults, no live model runs, no independent human ratings, no frozen protocol v2 and no independent reproduction. The manuscript remains NOT_READY. Details: [execution state](../EXECUTION_STATE.md) · [verification evidence](../evidence/FINAL_VERIFICATION.md#2026-12-15-final-verification) · [release and isolation evidence](../evidence/RELEASE_AND_ISOLATION_2026-12-15.md).

## 2026-12-14 status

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
