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

- Checkout: `upgrade/phase-01`. The 2026-12-14 working tree is committed as `32da518`. The owner committed this session's code and earlier document updates as `bdc1aad`, `a5f7224`, `be14ea0` and `a8a472a`; most 2026-12-15 checks ran on the working tree as it developed into those commits, and the batches that recorded a HEAD recorded `a8a472a`. The 2026-12-15 report updates were committed as `f9b0073` at the owner's request and reached `research/main` through a push the agent did not make. The 2026-12-16 live checks ran on `f9b0073`, whose code equals `a8a472a`; their report updates were committed as `5d91ecf`. The agent pushed and reset nothing.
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
- Hardened the sandbox: the container swap limit now equals the memory limit, recorded as `gates-v3`. Lab containers gained the same swap cap, a 512 PID limit, a capability drop and `no-new-privileges` (`deploy.LAB_LIMITS`, recorded in each `deploy.json`). The CI workflow gained a PostgreSQL service and restricted-role migrations.
- Defects found and fixed during verification:
  - consecutive releases were refused by the adapter's baseline-only ownership rule;
  - reconciliation omitted the final rollback event;
  - a candidate could hold 2,816 MiB under `--memory 2g` through swap;
  - the new console markup used a side accent rail;
  - a validation stopped by a baseline target test that errors or passes gave no reason. F01's NullPointerException is such an error. Reports now carry `not_run_reason`, and the console shows it;
  - the console offered a release for a job whose gates had not passed, which the API always refuses, and kept saying `Release approved and queued` after a release had finished;
  - lab containers had no swap cap, PID limit or capability drop;
  - code review of the release path found that an exception inside the cutover was reported as not deployed, that a release whose job died stayed `running` forever, and that a full tenant queue at approval gave HTTP 500. They are fixed in `a8a472a`, with integration tests;
  - the job heartbeat stopped after one database error, so a long validation lost its lease and its result was dropped without a log line. It now retries and logs (`a8a472a`).
- Verified end to end:
  - three Docker releases through the real API, worker and lab adapter: promoted, rolled back in 5.3 s, and reconciled after a killed worker in 7.5 s. On `a8a472a` they were repeated, rerun after database connect timeouts broke their setup in the full suite: rolled back in 5.5 s and reconciled in 5.5 s. On 2026-12-16 the full Docker suite passed as one command on `f9b0073` (39 of 39): promoted, rolled back in 6.9 s and reconciled in 8.2 s;
  - a real-browser release walkthrough ending in `promoted`, on the console before `a8a472a` and again on the final console;
  - runtime isolation probes with planted evaluator material;
  - two projects validated at the same time by two worker processes (exits 0, 0, and again 0, 0 on `f9b0073`);
  - the live Python adapter validation on `f9b0073`: the job succeeded on attempt 1 with V0–V3 passing (exit 0);
  - a worker killed during Docker gating, whose job a new worker recovered after the lease expired (exit 0, attempt 2 succeeded, on the code before `a8a472a` and again on `f9b0073`);
  - a bounded API load check of 600 authenticated requests from 8 threads: on the code before `a8a472a` no server error (exit 0), then 3 HTTP 503s whose cause was not logged (exit 1); on `f9b0073` no server error (exit 0).
- Final suites are listed in [verification evidence](evidence/FINAL_VERIFICATION.md#2026-12-15-final-verification).
- Still BLOCKED or NOT_RUN:
  - evaluator separation from the shared host account, and VM-backed isolation;
  - routed canaries and per-project lab isolation;
  - OpenTelemetry and Prometheus, and OAuth sessions;
  - held-out data (0 held-out faults), live model runs (no credential; on 2026-12-17 the owner supplied a valid Ollama Cloud key, but the account answered 402 Payment Required for `gpt-oss:120b`) and two human reviews;
  - hosted CI: the workflow starts only on a pull request or a manual start, and the project's four GitHub repositories had no Actions run when checked on 2026-12-16 *(no longer blocked: on 2026-12-17 a push trigger was added and the first hosted run passed)*;
  - Compose after migration `0002_release`: two attempts on 2026-12-16 failed on network errors: a Docker Hub lookup, then a PyPI read timeout in the migration image build after PostgreSQL and the runtime role had started *(no longer blocked: on 2026-12-17 it passed all 15 checks)*;
  - an install on a second machine;
- The manuscript remains NOT_READY. The software is not release-ready.

## Final runs on 2026-12-17

- Checkout: `upgrade/phase-01` at `6df41ae`, clean. The owner committed the 2026-12-17 code as it was written: the worker's database-error retry with backoff (`29edf4b`, tests `844c36c` and `67a6718`), the overfitting check (`overfit-v1`, sandbox `gates-v4`, decision policy `decide-v3`) and docstring updates in `pipeline/releases.py` (`6df41ae`). The agent pushed and reset nothing.
- The overfitting check is not a gate: gate reports keep V0–V3 under `gates` and record the check beside them as `overfit`. It runs on the host after V3 passes, reads only the diff and the visible target test, and escalates instead of rejecting. Operator-staged release patches still escalate under `decide-v3`, because they carry no diagnosis and the check is not run for them.
- Final suites on `6df41ae`, one at a time, after the local site was stopped and the lab baseline restored:
  - non-Docker with the PostgreSQL test database: 2,250 passed, 1 skipped (symbolic links), 39 deselected, exit 0;
  - Docker as one command: 39 passed, 2,251 deselected, exit 0;
  - research checks exit 0; reproduction check exit 1 (the three stale `docs/research/*.csv` files);
  - the original F01 CLI with `gates-v4`: exit 0, 2 AUTO_APPLY and 3 REJECT, each matching all 7 historical rows for its candidate ID; the overfitting check passed both AUTO_APPLY candidates, including F01's scripted overfitting candidate, a partial fix the check does not catch.
- Report corrections: a check of the report values against the raw logs found no wrong suite totals, release timings or latencies. It found wrong details and unsupported claims, now corrected: an exit-code sequence (an API load check recorded as 1, then 0, that was 0, 1, then 0), a duration (PyPI request times), a per-file test count (25, not 20, `test_sandbox` passes), a preview port, the stage at which Compose failed, a stale "not committed" note, causes stated without a log (host overload, database timeouts), probe values that came from test assertions rather than printed output, a skipped symlink test counted under a passing row, and checks attributed to `a8a472a` whose logs predate it.
- Outstanding after the release, by owner decision of 2026-12-17: the overfitting check result is not yet in `evidence.jsonl`, the analysis tables, the snapshot, the dashboard or the console. Adding it will make `analyse.py --check` and `reproduce_research.py --check` stale until their outputs are regenerated.
- After the final runs, `5f55e5b` added assertions on the recorded `overfit` entry to the Docker scripted-candidate cases in `tests/test_sandbox.py` and corrected the comment that only hidden tests catch the overfitting candidates. The 16 cases passed in Docker on `5f55e5b` (exit 0, 816.82 s; run by another session, whose log header was written after the run), so their assertions held; the quiet log prints no per-case values. The assertions are that F06's overfitting candidate is flagged (`fail`, `flag`, literal `2`), that F01's and F04's pass the check as partial fixes, and that the check is `not_run` when V3 does not pass. Still outstanding: the flag-to-ESCALATE decision is tested only with a simulated Docker client.
- Research CSVs: after the final runs, on owner instruction, the three `docs/research/*.csv` files were regenerated on `b8d77e1` with `python tools/reproduce_research.py` (the dashboard was written to a private file, so `results/` did not change), and `--check` then exited 0. They now count 52 AI-written units, not 53, and report nested-policy counts without a McNemar test. Criteria rescored: P14 #1 and P19 #2 from FAIL to BLOCKED, because what remains is independent or human reproduction; P13 #5 stays FAIL. Later the same day, on owner instruction, the 53-unit, oracle and McNemar claims in the `docs/research/` prose were corrected to the generated outputs and the two PDFs regenerated; the per-model LLM table and the "0 of 53 correct" claim were wrong, since the oracle labels 4 correct. Later still, on owner instruction and split across agents, the remaining claim text was re-checked and corrected in 33 documents, including the paper's deployment counts (21 deployed rows: 15 promoted, 3 rolled back in staged runs, 3 unknown; not 13 deployments and 2 rollbacks), and the PDFs regenerated. Then, on owner instruction, `results/risk/` and `results/cost/` were regenerated with the current tools (no estimate changed; the risk files now count 52 LLM units, not 53) and `docs/audit/acceptance.json` was updated to the current figures, with no status changed. Then, also on owner instruction, the UI exporter was fixed (`export-v4`: a run whose fault cannot be resolved gets no fault name instead of the word "unknown") and the committed UI snapshot `frontend/public/data/evidence_snapshot.json`, an older schema-1 export, was replaced by a current export. The console tests pass on it (95 of 95), and a second regeneration of risk, cost and the snapshot matched apart from generation timestamps. P13 #5 now passes; its claim text is checked by reading, not generated by a tool. The release gate on research output freshness is now PASS. After that commit, on owner instruction, both suites ran again on `68e4309` with a clean tree, the PostgreSQL test database and the Docker lab: non-Docker 2,251 passed and 1 skipped (exit 0; the 45 database tests that had been skipped passed, and the skip needs symbolic links), Docker 39 passed (exit 0). The hosted CI workflow had never run, because it started only on pull requests and by hand; a push trigger for `main` was added, and the first hosted run (`7156cb4`, GitHub Actions run 50015590797) passed every step; the per-test counts were not read, because GitHub serves job logs only to signed-in users. By owner decision the oracle labels stay in the tracked UI snapshot, with the policy text corrected (TESTS-TOOLING-22). Compose after `0002_release` passed all 15 checks on this machine on 2026-12-17 (`dc6eaf7`): configuration, migration to `0002_release`, row-level security enabled and forced on both release tables, a healthy API running as a non-root user, the web pages, and authenticated and unauthenticated requests through the proxy, then a clean teardown. The second hosted CI run (`dc6eaf7`) passed, and a live LLM smoke test with the owner's Ollama Cloud key (kept in the gitignored `.env`) reached the service, but `gpt-oss:120b` was refused with 402 Payment Required, so no live run exists yet.
- The manuscript remains NOT_READY. The software is not release-ready.
