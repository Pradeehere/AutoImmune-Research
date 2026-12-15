# AutoImmune implementation report

2026-12-14 IST. Branch `upgrade/phase-01`, HEAD `e6ed346e4f5a4cbbc32db615df2ea563aa8b8021`, with implementation changes in the working tree. Overall status **PARTIAL**. The superseding directive removed workflow pauses, and implementation proceeded beyond P02.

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
