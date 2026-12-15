# AutoImmune execution state

- Historical checkpoint: P00 forensic audit and P01 defect repair were PARTIAL with independent sign-off unrecorded.
- Completed: P00 backup and restore, evidence reconciliation, architecture map and defect ledger. P01 repaired the two reproduced regressions, strengthened healthy-watch load checks and evidence output isolation, and corrected deployment and gate-cost evidence handling.
- Verified existing behavior: real gates-only policy and schema-3 writers, existing approval and rollback evidence paths, frontend build and static browsing. No implementation was skipped on the basis of archived results.
- Files changed: `analyse.py`, `tools/{export_ui_data,gate_candidates,healthy_watch,load,validation_cost}.py`, six focused Python test files and the reports, tracker and execution state. Pre-audit edits to `tools/load.py`, `tools/healthy_watch.py`, `tools/gate_candidates.py` and `tests/test_deploy_tools.py` were preserved.
- Tests: 2,064 pinned non-Docker Python tests and 31 live Docker tests passed. The real F01 gates-only CLI passed all four stages. Frontend 85/85 and browser 11/11 passed. Trusted Spring Boot tests passed 11/11 and packaged startup returned health UP and orders HTTP 200. See [P01 command results](reports/P01.md#5-commands-and-measurements).
- On 2026-12-14, P01 risk and cost outputs gained gate and policy version counts. The 105 focused analysis tests passed and the private outputs regenerated successfully. P02 contract verification passed all 1,175 tests against the proposed architecture.
- Outstanding: authorized lab release and rollback, P01 review and P02 interface freeze. Integrated control-plane services require the later packages. Published views remain stale and the checked private replacement candidate was retained separately.
- The superseding directive allows engineering to proceed while independent verification is outstanding. P00–P19 all have current individual reports. None was promoted to VERIFIED.

## Implementation state on 2026-12-14

- Current checkpoint: P19 reporting and final verification. Consult the acceptance tables for remaining scope.
- Current checkout: `upgrade/phase-01`, base `e6ed346e4f5a4cbbc32db615df2ea563aa8b8021`. The implementation is retained in the working tree.
- P03–P09: added pinned local intake and adapter validation, PostgreSQL persistence, a durable queue, incident deduplication, isolation checks, lab pause handling and offline semantic selection. The new validation worker does not deploy.
- P10–P15: verified primary references, checked dataset separation, prepared private review tooling and regenerated policy, risk and cost pilot analyses. The current split contains zero held-out faults. Independent adjudication and new approved study runs remain outstanding.
- P16–P19: added the private API and Operations view, Compose configuration, initial CI, the setup guide, a pilot draft and a jury walkthrough. Real loopback API, browser and PostgreSQL verification ran.
- Tests: 2,085 Python passes, three conditional database skips and 31 Docker tests deselected in the no-Docker suite. All 17 targeted PostgreSQL/adapter/API tests passed in the native database harness. The browser exercised the operations path plus 11 static regression checks. Frontend unit tests passed 85/85. Maven passed 11/11 and the packaged Java service responded on loopback.
- Release checks: Compose configuration passed and the frontend lockfile produced a CycloneDX inventory. Docker startup and the external advisory query remain unverified.
- Outstanding: current Docker execution, live release and rollback, the wider generic API and worker acceptance suite, independent study and publication evidence, and final production release verification. See [individual reports](reports/README.md) and [verification evidence](evidence/FINAL_VERIFICATION.md).
- Available resumption point: a functioning Docker daemon is required for live validation of the new adapters and the release workflow. Prospective research requires frozen eligible cases and independent reviewer evidence.

Audit prerequisites and private evidence locations are recorded in [P00](reports/P00.md).

## Release remediation on 2026-12-14

- Baseline remains `upgrade/phase-01` at `e6ed346e4f5a4cbbc32db615df2ea563aa8b8021`, with prior working-tree changes retained.
- The official freshness check initially failed for 14 generated files. The published copies predated the current implementation. Canonical generation with identical source inputs in two output locations produced byte-identical results. The official published freshness check passed and all raw JSONL checksums matched the baseline.
- The registered split still contains three development faults and zero held-out faults. P11 requires held-out cases from at least two distinct sources or projects. No provider API key was visible to the run, and no independent ratings were received.
- Prospective split validation now rejects groups spanning development and held-out sets and requires per-fault provenance and at least two held-out sources. The frozen pilot split retained its original SHA-256.
- Authenticated FastAPI submission reached the durable worker and persisted its V0–V3 report. The separate benchmark lab release verified promotion and rollback in Docker. Compose builds, fresh startup, proxy authentication and standard PostgreSQL dump/restore passed. A single API-to-release transaction and independent study inputs remain outstanding. See [verification evidence](evidence/FINAL_VERIFICATION.md).
- 2026-12-15 continuation fixed the Compose host worker's PostgreSQL connection using a dedicated network and loopback binding. The fresh Compose test passed with a restricted login. Research freshness still passes.
- Final test state: 2,088 non-Docker Python passes, 17 PostgreSQL integration passes, 31 Docker passes across two runs, 85 frontend unit passes, 11 browser regression passes plus the Operations path, and 11 Java passes. Next release requirements are tracked per prompt and include authenticated release, evaluator isolation, and independent study data and review.

## Continuation on 2026-12-15

- Checkout: `upgrade/phase-01` at HEAD `e0f87c7`. The 2026-12-14 working tree is committed as `32da518`. This session's implementation is uncommitted, and nothing was committed, pushed or reset.
- Environment provisioned:
  - Python 3.12.10 virtual environment, Temurin JDK 17.0.21 and Maven 3.9.11.
  - Docker Desktop engine 29.10.1 with the Maven, Semgrep and PostgreSQL 17 images.
  - The seeded read-only `autoimmune-m2` cache and Playwright Chromium.
  - A disposable PostgreSQL 17 on loopback with a `NOSUPERUSER NOBYPASSRLS` login without `DELETE`.
- Backups outside the repository: a Git bundle of every ref (`git bundle verify`: complete history) and SHA-256 checksums of 56 raw evidence files, taken before any change. All 56 matched at the end.
- Baseline rerun before changes: non-Docker 2,088 passed, 3 skipped and 31 deselected (exit 0). Docker 31 passed as one command (exit 0). Frontend 85 of 85, Maven 11 of 11.
- Implemented authenticated release:
  - migration `0002_release` with forced row-level security;
  - `pipeline/releases.py`, the API release, approval, abort and status endpoints, and the worker `target.release` handler;
  - a `before_cutover` hook in the existing `deploy.release()`;
  - a lab handover rule decided from durable state;
  - reconciliation of interrupted releases with final events;
  - reviewer-only verdicts with separation of duties by subject;
  - the console release section with confirmation.
- Hardened the sandbox: the container swap limit now equals the memory limit, recorded as `gates-v3`. The CI workflow gained a PostgreSQL service and restricted-role migrations.
- Defects found and fixed during verification:
  - consecutive releases were refused by the adapter's baseline-only ownership rule;
  - reconciliation omitted the final rollback event;
  - a candidate could hold 2,816 MiB under `--memory 2g` through swap;
  - the new console markup used a side accent rail.
- Verified end to end:
  - three Docker releases through the real API, worker and lab adapter: promoted, rolled back in 5.3 s, and reconciled after a killed worker;
  - a real-browser release walkthrough ending in `promoted`;
  - runtime isolation probes with planted evaluator material.
- Final suites are listed in [verification evidence](evidence/FINAL_VERIFICATION.md#2026-12-15-final-verification).
- Still BLOCKED or NOT_RUN:
  - evaluator separation from the shared host account, and VM-backed isolation;
  - routed canaries and per-project lab isolation;
  - OpenTelemetry and Prometheus, and OAuth sessions;
  - a live second-ecosystem adapter run;
  - held-out data (0 held-out faults), live model runs (no credential) and two human reviews;
  - hosted CI (needs a push the owner has not authorized) and an install on a second machine.
- The manuscript remains NOT_READY. The software is not release-ready.
