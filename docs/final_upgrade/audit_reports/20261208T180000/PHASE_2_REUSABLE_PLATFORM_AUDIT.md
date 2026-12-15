# Phase 2 Reusable Platform Audit Report (P03–P09)

## A. Audit Metadata

| Field | Value |
|---|---|
| **Repository** | `AutoImmune` (`c:\Resume-Projects\AutoImmune`) |
| **Git Branch** | `upgrade/phase-01` |
| **Exact HEAD Commit** | `e6ed346e4f5a4cbbc32db615df2ea563aa8b8021` |
| **Audit Date & Time** | 2026-12-08 (UTC+05:30) |
| **Environment** | Windows 11, Python 3.12.1 (`PYTHONPATH=.venv\Lib\site-packages`), Docker Desktop not running |
| **Auditor** | Independent Senior Software Architect / Security & Research-Methodology Auditor |
| **Original Prompt Pack** | `AutoImmune_Final_Upgrade_Prompts/` (`P03`–`P09`) |
| **Pre-existing Working-Tree Changes** | `M tests/test_deploy_tools.py`, `M tools/gate_candidates.py`, `M tools/healthy_watch.py`, `M tools/load.py` |

---

## B. Phase Verdict

**Phase 2 Verdict: INCOMPLETE / NOT STARTED FOR PLATFORM UPGRADE (`P03`–`P05` Missing; `P06`–`P09` Legacy/P01-Only Partial).**

`docs/final_upgrade/STATUS.md` (lines 14–20) explicitly records **P03 through P09 as `NOT_STARTED`**, blocked on P02 sign-off, and no `PHASE_02_REPORT.md` exists. Direct codebase inspection confirms that **zero** new platform infrastructure from P03–P05 exists (no project registry, no Python/pytest adapter, no PostgreSQL/Alembic database, no durable job queue or worker supervisor). Legacy/P01-hardened modules (`pipeline/sandbox.py`, `pipeline/observe.py`, `pipeline/providers.py`, `pipeline/deploy.py`, `pipeline/decide.py`) provide partial, single-app (`order-service`) functionality for P06–P09, but do not satisfy the multi-project, API/DB-backed, OTel-instrumented, or versioned-V4 requirements of P03–P09.

---

## C. Prompt-by-Prompt Audit

### P03 — General-purpose project onboarding and target adapters

| Field | Details |
|---|---|
| **Prompt ID and name** | `P03` — General-purpose project onboarding and target adapters |
| **Required functionality** | Declarative `ProjectSpec` registry; `TargetAdapter` plugin interface; Java/Maven/Spring Boot adapter and Python/pytest adapter; capability detection; unsupported-project refusal; decouple engine from hardcoded `app/`. |
| **Implementation location** | Missing (`pipeline/orchestrator.py`, `pipeline/sandbox.py`, `pipeline/providers.py` remain hardcoded to `app/` and `faults/<id>/`). Contract schemas only in `contracts/v1/project_spec.schema.json`, `target_adapter.schema.json`, `adapter_capabilities.json`. |
| **Evidence** | `STATUS.md:14` (`NOT_STARTED`); `README.md:3`; `config/decision.yaml:26-27` (`allowed_patch_roots: ["app/src/main/"]`). |
| **Verification performed** | Inspected directory tree, `pipeline/*.py`, and `STATUS.md`. |
| **Actual result** | No project registry, no `TargetAdapter` runtime implementation, and no Python/pytest adapter exist. |
| **Missing requirements** | Project onboarding registry, Java adapter extraction, Python/pytest adapter, capability-detection runner, and adapter contract tests. |
| **Status** | `FAILED` (Missing implementation; `NOT_STARTED`) |

### P04 — PostgreSQL, migrations and evidence storage

| Field | Details |
|---|---|
| **Prompt ID and name** | `P04` — Database, provenance and evidence store |
| **Required functionality** | PostgreSQL schema and Alembic/SQL migrations; durable project/incident/run/candidate/gate/decision/approval/release records; content-addressed append-only artifact store with SHA-256 manifests; persistence across restarts. |
| **Implementation location** | Missing. Persistence remains flat-file JSONL (`pipeline/record.py`, `results/evidence.jsonl`) and local `runs/<run_id>/` directories. |
| **Evidence** | `Select-String` across `pipeline/*.py` and `tools/*.py` for `psycopg|sqlalchemy|alembic` returned **0 matches**. `requirements.lock` contains no DB driver. `STATUS.md:15` (`NOT_STARTED`). |
| **Verification performed** | Searched repo for DB/migration files and Python DB imports; inspected `requirements.lock` and `pipeline/record.py`. |
| **Actual result** | Zero PostgreSQL, migration, or content-addressed artifact-store implementation exists. |
| **Missing requirements** | PostgreSQL schema, migrations, repository/DAO layer, content-addressed artifact store, and legacy JSONL archive importer. |
| **Status** | `FAILED` (Missing implementation; `NOT_STARTED`) |

### P05 — Durable jobs, concurrency and state machine

| Field | Details |
|---|---|
| **Prompt ID and name** | `P05` — Durable execution, job scheduling and concurrency |
| **Required functionality** | PostgreSQL-backed durable job queue (`SKIP LOCKED` / leases / heartbeats); dedicated worker supervisor; state-machine transitions; retries and idempotency keys; per-target/environment concurrency locks; crash recovery. |
| **Implementation location** | Missing. Execution is synchronous CLI (`pipeline/orchestrator.py`, `pipeline/__main__.py`) with only a local file-based `LabBusy` lock (`pipeline/deploy.py`). |
| **Evidence** | `STATUS.md:16` (`NOT_STARTED`); `contracts/v1/job.schema.json` and `state_machines.json` are unimplemented schemas only. |
| **Verification performed** | Inspected `pipeline/orchestrator.py`, `pipeline/deploy.py`, and `STATUS.md`. |
| **Actual result** | No job queue, worker supervisor, lease renewal, or DB-backed idempotency exists. |
| **Missing requirements** | Job queue, worker supervisor, state-machine enforcement, idempotency, and concurrent multi-project execution. |
| **Status** | `FAILED` (Missing implementation; `NOT_STARTED`) |

### P06 — Sandboxing and security boundaries

| Field | Details |
|---|---|
| **Prompt ID and name** | `P06` — Security-first untrusted code isolation |
| **Required functionality** | Isolated untrusted execution (`--network none`, resource limits, capability drop); credential isolation; patch-path restrictions; isolated image builds (closing P00 finding G4); hidden-test/label isolation from workers and LLM prompts; negative security tests. |
| **Implementation location** | Partial in `pipeline/sandbox.py` (lines 1–60: `gates-v2` patch-scope policy, whole-tree apply snapshot, `--network none`, `--memory 2g`, `--cpus 2`, `--pids-limit 512`, `--cap-drop ALL`, `no-new-privileges`, read-only `autoimmune-m2`, `--disable-nosem`, `hidden_tests/` excluded). |
| **Evidence** | `tests/test_sandbox.py` (31 `docker`-marked tests, plus non-Docker policy unit tests). `STATUS.md:17` (`NOT_STARTED` for P06 upgrade). |
| **Verification performed** | Inspected `pipeline/sandbox.py` and `PHASE_01_REPORT.md`; attempted `docker info` (daemon offline). |
| **Actual result** | Single-app `gates-v2` sandbox hardening from P01 exists, but P06's multi-project runner profiles (`contracts/v1/sandbox_profiles.json`), isolated image builds (G4), and Python-ecosystem sandboxing are not implemented; live Docker verification is `BLOCKED`. |
| **Missing requirements** | Isolated image build (P01 open P0 `G4`), multi-adapter sandbox profiles, and live Docker execution in current audit environment. |
| **Status** | `PARTIAL` (P01 single-app sandbox present; P06 upgrade not started; Docker tests `BLOCKED`) |

### P07 — Observability and evidence-grounded diagnosis

| Field | Details |
|---|---|
| **Prompt ID and name** | `P07` — Observability, incident correlation and diagnosis quality |
| **Required functionality** | OpenTelemetry traces/metrics/logs linking incident -> run -> diagnosis -> gates -> release; Prometheus metrics; evidence-grounded diagnosis without fabricated/hardcoded fault metadata; bounded logged model retries. |
| **Implementation location** | Partial in `pipeline/observe.py` (`observer-v2`, `bounded_get`), `pipeline/detector.py`, `pipeline/providers.py` (bounded retries, `prompts_sha256`, `diag_mode`/`patch_mode`). No OpenTelemetry (`0` imports). |
| **Evidence** | `Select-String` for `opentelemetry` returned **0 matches**; `README.md:3` notes `RuleProvider` still uses `fault.json` oracle localisation for non-stack-trace faults (F04, F06). `STATUS.md:18` (`NOT_STARTED`). |
| **Verification performed** | Inspected `pipeline/observe.py`, `README.md`, and searched for OTel instrumentation. |
| **Actual result** | Bounded HTTP observation and provider provenance exist for `order-service`, but OTel tracing, Prometheus exporter integration, and multi-project incident correlation are absent. |
| **Missing requirements** | OpenTelemetry spans/metrics, cross-service trace correlation, and elimination of `fault.json` oracle-localisation fallback in non-benchmark mode. |
| **Status** | `PARTIAL` |

### P08 — Release, canary, rollback and approvals

| Field | Details |
|---|---|
| **Prompt ID and name** | `P08` — Safe release, approvals and real canary rollback |
| **Required functionality** | `ReleaseAdapter` abstraction; canary traffic shifting and analysis; authenticated human approvals (RBAC/user identity); health monitoring and verified rollback; failed health checks never silently promote. |
| **Implementation location** | Partial in `pipeline/deploy.py` (`health-window-v2`, image-ID verified rollback, `approve_cli` bound to `patch_sha256`, `stdin_noninteractive` refused). |
| **Evidence** | `tests/test_deploy.py`, `tests/test_deploy_tools.py`, `integration_review.md` (`FAIL-OPEN-8`: `window_p95` silently dropped if first `/actuator/prometheus` scrape fails). `STATUS.md:19` (`NOT_STARTED`). |
| **Verification performed** | Inspected `pipeline/deploy.py` references, `integration_review.md`, and `STATUS.md`. |
| **Actual result** | Local Docker swap + health-window rollback and CLI approval binding exist for `order-service`, but there is no `ReleaseAdapter`, no real canary traffic shifting, no authenticated RBAC approval service, and `FAIL-OPEN-8` remains open. |
| **Missing requirements** | `ReleaseAdapter`, real canary traffic routing, authenticated API/RBAC approvals, and fix for `FAIL-OPEN-8`. |
| **Status** | `PARTIAL` |

### P09 — Semantic guards and policy versions

| Field | Details |
|---|---|
| **Prompt ID and name** | `P09` — Advanced semantic validation and conservative selection |
| **Required functionality** | Versioned semantic guards (`V4` / AST / invariant / differential checks); conservative multi-candidate selection; versioned deterministic deployment policies (`REJECT` / `ESCALATE` / `AUTO_APPLY`); dev regression suite. |
| **Implementation location** | Partial in `pipeline/decide.py` (`POLICY = "decide-v2"`, lines 1–59) and `config/decision.yaml` (lines 1–48). |
| **Evidence** | `tests/test_decide.py`, `tests/test_gate_policy.py` pass in non-Docker pytest; `STATUS.md:20` (`NOT_STARTED`). |
| **Verification performed** | Inspected `pipeline/decide.py` and `config/decision.yaml`. |
| **Actual result** | Deterministic `decide-v2` rules (`V0`–`V3` + scope/severity/diff-size/disagreement) are implemented and tested, but P09's `V4` semantic guard and conservative selection policy upgrades are not implemented. |
| **Missing requirements** | `V4` semantic validation gate, conservative selection beyond smallest-diff tie-break, and `XP-1` policy-label resolution. |
| **Status** | `PARTIAL` |

---

## D. Acceptance Criteria Matrix

| Criterion | Expected behaviour | Actual evidence | Status | Evidence path |
|---|---|---|---|---|
| **P03.1** Project registry & Java/Python adapters | Onboard Java and Python repos via `TargetAdapter` | No registry or Python adapter; hardcoded to `app/` | `FAIL` | `pipeline/sandbox.py`, `STATUS.md:14` |
| **P04.1** PostgreSQL & migrations | DB schema, migrations, content-addressed artifact store | Zero DB/Alembic code; JSONL only | `FAIL` | `pipeline/record.py`, `STATUS.md:15` |
| **P05.1** Durable job queue & concurrency | Postgres queue, worker supervisor, locks, retries | Synchronous CLI only; local file `LabBusy` lock | `FAIL` | `pipeline/orchestrator.py`, `STATUS.md:16` |
| **P06.1** Sandbox isolation & negative tests | `--network none`, resource caps, isolated image build | `gates-v2` sandbox present; isolated image build (`G4`) missing; Docker offline | `BLOCKED` | `pipeline/sandbox.py`, `tests/test_sandbox.py` |
| **P07.1** OTel traces & grounded diagnosis | End-to-end OTel traces + non-fabricated diagnosis | Zero OTel; `bounded_get` and `providers.py` provenance present | `FAIL` | `pipeline/observe.py`, `pipeline/providers.py` |
| **P08.1** Release adapter, canary & auth approvals | `ReleaseAdapter`, canary, RBAC approvals, verified rollback | Local CLI `approve_cli` + image-ID rollback only; `FAIL-OPEN-8` open | `FAIL` | `pipeline/deploy.py`, `integration_review.md` |
| **P09.1** Semantic guards (`V4`) & policy versions | `V4` semantic guard + versioned conservative policies | `decide-v2` (`V0`–`V3` + scope) present; no `V4` | `FAIL` | `pipeline/decide.py`, `config/decision.yaml` |

---

## E. Test and Integration Results

- **Non-Docker Python Suite (`pytest -m "not docker" -q`):** `2,046 passed, 2 failed, 31 deselected` (exit code 1). Existing tests for `decide.py`, `observe.py`, `detector.py`, `providers.py`, `record.py` pass except `tests/test_detector.py:202` and `tests/test_gate_candidates.py:72`.
- **Docker Sandbox/Deploy Tests (`tests/test_sandbox.py`, 31 tests):** `BLOCKED` — Docker daemon is not running on the workstation.
- **P03–P05 Unit/Integration Tests:** **0 tests exist** (modules do not exist).

---

## F. Defects and Gaps

1. **P03–P05 Completely Unimplemented (Critical):** No multi-project adapters, no PostgreSQL/Alembic persistence, and no durable job queue/worker supervisor exist.
2. **Host Image Build Without Isolation (`G4`, Critical):** `pipeline/deploy.py` builds candidate images on the host Docker daemon without `--network none` build isolation.
3. **Silent `window_p95` Drop (`FAIL-OPEN-8`, Medium):** If the first `/actuator/prometheus` scrape fails during `health_window`, the p95 latency check is silently skipped.
4. **Zero OpenTelemetry Instrumentation (Medium):** No distributed traces or OTel metrics link incidents to runs, gates, and releases.
5. **No `V4` Semantic Guard (Medium):** P09 semantic validation upgrades have not started.

---

## G. Final Phase Verdict

- **Total prompts in phase:** 7 (`P03`–`P09`)
- **VERIFIED_CANDIDATE:** 0
- **PARTIAL:** 4 (`P06`, `P07`, `P08`, `P09` — legacy/P01 single-app implementations only)
- **FAILED:** 3 (`P03`, `P04`, `P05` — completely missing / `NOT_STARTED`)
- **BLOCKED:** 0 (31 Docker tests are environment-blocked)
- **Not adequately tested:** 31 Docker tests unexecuted; 0 tests exist for P03–P05.
- **Most important outstanding work:** Obtain P02 sign-off, then implement P03 (TargetAdapter + Python/pytest), P04 (PostgreSQL + migrations + artifact store), P05 (durable queue/workers), P06 `G4` isolated builds, P07 OTel, P08 `ReleaseAdapter` + auth approvals, and P09 `V4`.
- **Can Phase 2 be considered complete?** **No.** Phase 2 has not started as an upgrade phase (`STATUS.md` lists P03–P09 as `NOT_STARTED`).
