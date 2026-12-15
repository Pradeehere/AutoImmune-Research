# Verification evidence

## 2026-12-15 final verification

Windows 11. Branch `upgrade/phase-01` at `e0f87c7`, with this session's changes uncommitted. Python 3.12.10, Temurin 17.0.21, Maven 3.9.11, Node with npm, and Docker Desktop engine 29.10.1. The database tests used a disposable PostgreSQL 17 on loopback through a `NOSUPERUSER NOBYPASSRLS` login without `DELETE`. Raw logs stay private. The 2026-12-14 sections further down are historical.

| Check | Command | Exit | Result |
|---|---|---|---|
| Baseline before changes | `python -m pytest -q -m "not docker"` | 0 | 2,088 passed, 3 skipped (no database), 31 deselected in 165 s |
| Baseline Docker, one command | `python -m pytest -m docker -rs -q` | 0 | 31 passed, 1,289 s. Collected only `tests/test_sandbox.py`; the new Docker tests did not exist yet. |
| Final non-Docker suite | `python -m pytest -q -m "not docker" -rs` with the test database | @@NONDOCKER_EXIT@@ | @@NONDOCKER@@ |
| Final Docker suite, one command | `python -m pytest -m docker -rs` with the test database | @@DOCKER_EXIT@@ | @@DOCKER@@ |
| Release integration | `python -m pytest tests/test_releases.py tests/test_persistence.py` | 0 | 37 collected: 32 release and 5 persistence tests. Real API, PostgreSQL, queue and worker handler; the Docker lab is a double. The final suites include them. |
| Docker release end to end | `python -m pytest -v -m docker tests/test_release_e2e.py` | 1, then 0 | The first attempt (1 passed, 2 failed in 601 s) exposed the lab handover defect. After the fix, 3 passed in 503.41 s: promotion, rollback in 5.3 s, and a killed worker reconciled in 7.5 s. [Release evidence](RELEASE_AND_ISOLATION_2026-12-15.md) |
| Docker runtime isolation | `python -m pytest -v -m docker tests/test_runtime_isolation.py` | 1, then 0 | The first resource run failed the memory cap (2,816 MiB held through swap). After `--memory-swap 2g` (`gates-v3`), 5 passed in 22.92 s. |
| Two projects validated concurrently | Private harness: two `pipeline.worker --once` processes, real API and Docker | @@CONCURRENT_EXIT@@ | @@CONCURRENT@@ |
| Bounded API load | Private harness: Uvicorn and PostgreSQL, 8 client threads, 600 authenticated GETs | @@LOAD_EXIT@@ | @@LOAD@@ |
| Migrations | `alembic upgrade head` on an empty database, repeated, then `downgrade 0001_platform` and `upgrade head` | 0 | Reached `0002_release`. Repeat and round trip clean. |
| Backup and restore | `pg_dump -Fc` then `pg_restore` into a fresh database | 0 | Counts identical: 216 releases, 163 approvals, 426 jobs, 2,910 events. Row-level security enabled and forced on both release tables after restore. |
| Frontend | `npm ci`, `npm test`, `npx tsc --noEmit`, `npm run build` | 0 | 85 of 85. Build passed with Vite's 768 kB chunk warning. npm skipped esbuild's install script, and the build still passed. |
| Oxfords check | `node oxfords/skills/oxfords/scripts/check.mjs frontend/src/Operations.tsx` | 1, then 0 | The first run flagged a side accent rail in the new release markup. It was replaced with a full rule, and the rerun found 0 failures and 0 warnings. |
| Browser release walkthrough | Private harness: real API, worker loop, Docker lab and Vite. `node tests/e2e/release.e2e.mjs` in Edge | 0 | The operator queued validation and requested the release. The operator saw no Approve control. The reviewer opened and cancelled the confirmation, then approved. The release reached `promoted`, with no page error, no HTTP 5xx and no horizontal overflow at 1920×1080, 1366×768 and 390×844. The baseline was restored in 7.3 s. |
| Browser regressions | `npm run test:e2e -- http://localhost:4174` against `vite preview` | @@REGRESSIONS_EXIT@@ | @@REGRESSIONS@@ |
| Maven | `mvn -B -q package` in `app/` | 0 | 11 tests passed. |
| Java startup | `java -jar app/target/order-service.jar --server.port=18099 --server.address=127.0.0.1` | — | Health UP after 8 s. `/api/orders` HTTP 200, order 1 total `950.00`, order 2 discount `900.00`, search HTTP 200. Stopped afterwards. |
| Original CLI | `python -m pipeline run --fault F01 --diag-mode rule --patch-mode scripted --gates-only --data-dir <private>` | 0 | `gates-v3`: 2 AUTO_APPLY and 3 REJECT (one failing each of V1, V2 and V3). Each decision matched all 7 historical rows for that candidate. The repository's `runs/` and `results/` were untouched. |
| Research freshness | `python analyse.py --check` | 0 | `results/` matches the current inputs. |
| Independent regeneration | `python analyse.py --quiet --out <private>` and byte comparison | 0 | 15 outputs compared, 0 differ. |
| Evidence integrity | `sha256sum -c` on the research output manifest and the session-start raw evidence list | 0 | 15 of 15 and 56 of 56 OK. `results/evidence.jsonl` is `bcdbcb2b…`. |
| Split | `python -m tools.study_inputs split-check docs/data_split.json` | 0 | 3 development and 0 held-out faults. Held-out evaluation unavailable; split SHA-256 `62ddc66c…`. |
| Claim ledger | `python tools/claim_ledger.py --out <private>` | 0 | 604 claims, 40 `correction_not_evident`. It differs from the committed historical CSV only by newer file hashes and the P01 resolution check. |
| Platform image context | Probe `docker build` with the repository `.dockerignore` | 0 | `config/decision.yaml`, used by the release API, is inside the image context. |
| Hosted CI | — | NOT_RUN | The workflow changed locally. A hosted run needs the branch pushed, which the owner has not authorized; the GitHub CLI is also not installed. |
| Compose | — | NOT_RUN | Not repeated after migration `0002_release`. The previous Compose pass used `0001_platform`. |

Every approval in the automated and browser runs came from a test reviewer credential, not from a person.

2026-12-14 IST. Branch `upgrade/phase-01` at `e6ed346e4f5a4cbbc32db615df2ea563aa8b8021`, including working-tree implementation changes.

| Check | Result | Scope |
|---|---|---|
| `python -m pytest -q -m 'not docker'` | Exit 0. 2,085 passed, 3 skipped, 31 deselected in 87.29 s. | The skipped tests require the PostgreSQL fixture and were subsequently exercised in the native database run. |
| `python -m pytest tests/contracts -q` | Exit 0. 1,175 passed. | Proposed schema, state and documentation contracts. |
| Fresh PostgreSQL 17.12 and `python -m alembic upgrade head` | Initial and repeated upgrades passed. 17 targeted checks passed on the migrated database. | Durable import and queue, private API, tenant isolation, expired lease fencing, incident deduplication and ordered event replay. The test server shut down successfully. |
| Historical evidence import and isolated backup restore | 222 historical rows imported once across two attempts. 250 fixture plus imported rows restored to an empty migrated database. | Binary COPY across the tenant-scoped tables. Compared counts and the evidence-row bytes and verified that a later event advanced the restored sequence. |
| `npm.cmd test` and production build | 85 tests passed. TypeScript and Vite exited 0. | Existing frontend and new Operations bundle. Vite reported its bundle-size warning. |
| Real browser operations and research regression suite | Operations flow passed and 11 existing browser tests passed. | Built frontend connected through Vite preview to Uvicorn and PostgreSQL. Tested an invalid token, sign-in, registration, queue, cancellation, live events and sign-out. Viewport screenshots at 1920×1080, 1366×768 and 390×844. |
| `node oxfords/skills/oxfords/scripts/check.mjs frontend/src/Operations.tsx` | Zero failures and warnings. | Installed Oxfords revision `8c07eaf15504a99a849c67972a69661ca7aeb380`. |
| `mvn.cmd -o -B package` and Java package smoke | 11 tests passed. Packaged service health UP and orders HTTP 200 with three records. | Trusted Spring Boot benchmark on a temporary loopback port. |
| `docker compose config --quiet` | Exit 0 with test configuration. | Template and variable validation. The Docker Linux engine remained unavailable, so Compose build/start and live Docker validation and release are unverified in this execution. |
| `npm sbom --sbom-format cyclonedx --package-lock-only` | Exit 0. CycloneDX 1.5, 192 components. | Frontend lockfile SHA-256 `931ece9cad8d45c12cc2a1bbc869718f73914d2667527f5a0e234940a1ce64a0`. Inventory SHA-256 `3a819cb0fe964dd07a986a193e1219630012c2d06cefc4655c6b11709e8b603a`. External npm advisory query did not run because automatic permission review timed out. |
| Pilot analysis, risk, cost, export, policy bounds and claim ledger | Private regeneration passed. Published freshness exited 1 for 14 outputs, and the private regeneration passed the freshness check. | Raw SHA-256 `bcdbcb2b35529b940658aeab109152ede9d2f3e37e1480ebb42cb88d2a179809`. No confirmatory evaluation. |
| `git diff --check` | Exit 0. | Tracked diff whitespace verification. |

The PostgreSQL API test passed with a dependency deprecation warning about its HTTP test client. The hosted CI workflow was added locally and has no hosted run result.

## Release remediation rerun

| Check | Current result |
|---|---|
| `python -m pytest -q -m 'not docker'` | Final rerun after the split change. 2,088 passed, 3 database checks skipped and 31 Docker checks deselected in 195.73 s. |
| Fresh PostgreSQL migrations and persistence, API and adapter tests | 17 passed on a native PostgreSQL 17.12 fixture. The browser harness repeated the same 17 checks on a separate migrated database. |
| Frontend unit tests and production build | 85 passed. TypeScript and Vite exited 0. Vite reported a 764.68 kB chunk. |
| `npm audit --omit=dev --json` | Exit 0. npm reported zero advisories in the production dependency scope at query time. |
| Browser | Real sign-in, project registration, queue submission, event feed and cancellation passed on loopback. All 11 browser regressions passed. |
| Maven offline package and loopback Java startup | 11 passed. Health UP and orders HTTP 200 with three records. |
| Docker-marked pytest cases | All 31 cases recorded passes across two runs. The first run printed 29 passing cases in collection order before its session became unavailable. The final two cases were rerun explicitly on 2026-12-15 and both passed in 114.73 s. No aggregate exit code is available for the initial run. |
| Docker Compose and PostgreSQL dump/restore | Configuration and image builds passed. The first startup correctly refused an empty token registry. After fixture provisioning, fresh migrations exited 0, PostgreSQL and API were healthy, the web route returned HTTP 200, and the API proxy returned HTTP 200 with a token and HTTP 401 without one. A `pg_dump -Fc` archive restored into a separate database and returned migration `0001_platform`. The fixture services were stopped after checking logs. |
| Durable worker and real Maven validation | A direct queue submission and a separate authenticated FastAPI submission reached `pipeline.worker --once`. The API returned the same job ID on a duplicate request. Each fixture failed its pinned baseline assertion, passed V0–V3 in isolated Docker containers, and persisted a successful job report after one attempt. The worker did not deploy. |
| Local deployment and rollback | The real lab adapter built and started candidate images under unique container names. Promotion verified the running image after 11 successful health checks. A deliberate mismatch in a real HTTP orders probe caused a distinct candidate cutover to roll back and restore the previous image ID in 13.5 s. The fixture exercised the release adapter directly and used no human approval record. |
| Research freshness and evidence integrity | Reproduced the 14-file failure. `python analyse.py --quiet` fixed the published copies. `python analyse.py --check` passed. An independent regeneration using the same default inputs matched each output byte for byte. Prior outputs are at `results/archive/0ef814bcdd4e`. Raw JSONL checksums matched before and after. |
| Research prerequisites | Registered split still has three development faults and zero holdouts. Six study-input tests passed, including prospective cluster leakage and source-count checks. A private pilot-review packet was generated for 61 existing candidates. No live study calls or completed human rating sheets. |

The 14 stale files were `approvals.csv`, `decisions_by_fault.csv`, `deployments.csv`, `first_stop.csv`, `gate_incremental.csv`, `llm_diagnosis.csv`, `llm_patch_utility.csv`, `llm_units.csv`, `pilot_report.md`, `policies.csv`, `rollbacks.csv`, `runs.csv`, `units.csv` and `unsafe_first_stop.csv`. Both reproductions used the checkout's raw evidence, faults, run ledger, exclusion manifest and oracle report. The checker detected stale generated content, so no checker or registered-methodology change was required.

On 2026-12-15 the first host-worker connection check failed because PostgreSQL was attached only to the internal Compose network. Adding a dedicated worker network and a loopback-only PostgreSQL port fixed the regression. A fresh Compose build and startup then verified restricted-role connectivity from the host, web proxy authentication, and database restore.
