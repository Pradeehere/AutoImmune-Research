# P02 sign-off record (ADRs and interface freezes)

> **Status: NOT SIGNED.** This file is the place where humans record acceptance of each P02 decision (review item M3). An AI agent created it on 2026-11-19 and filled no decision column: no agent may mark its own work approved. P02 stays IN_PROGRESS in `docs/final_upgrade/STATUS.md` until every row below has a human decision.

How to sign: the integration owner fills **Decision** (`accept` / `reject` / `accept with changes: <CR id>`), **Name** and **Date** per row, commits the bundle (`contracts/`, `docs/final_upgrade/architecture/`, `tests/contracts/`), and writes that commit hash into the freeze rows and into `STATUS.md`. A rejected ADR keeps its file with status "Rejected" and the reason.

## ADRs

| ADR | Title (short) | Decision | Name | Date |
|---|---|---|---|---|
| [ADR-0001](adr/ADR-0001-modular-monolith-control-plane-and-worker-supervisor.md) | Modular-monolith control plane + worker supervisor (release job kinds in the worker, M4) | | | |
| [ADR-0002](adr/ADR-0002-postgresql-authoritative-state-and-job-queue.md) | PostgreSQL authoritative state and job queue | | | |
| [ADR-0003](adr/ADR-0003-content-addressed-append-only-artifact-store.md) | Content-addressed append-only artifact store (no deletion in v1) | | | |
| [ADR-0004](adr/ADR-0004-target-adapter-plugin-model-and-declarative-projectspec.md) | Target adapter plugin model and declarative ProjectSpec | | | |
| [ADR-0005](adr/ADR-0005-isolated-execution-profiles-and-isolated-image-builds.md) | Isolated execution profiles and isolated image builds | | | |
| [ADR-0006](adr/ADR-0006-docker-compose-primary-kubernetes-optional.md) | Docker Compose primary, Kubernetes optional (memory budget) | | | |
| [ADR-0007](adr/ADR-0007-fixed-llm-boundary-provider-modes-and-provider-cache.md) | Fixed LLM boundary, provider modes, provider cache | | | |
| [ADR-0008](adr/ADR-0008-release-adapter-canary-health-window-verified-rollback.md) | Release adapter, health window, verified rollback (canary in v2) | | | |
| [ADR-0009](adr/ADR-0009-idempotency-concurrency-and-failure-semantics.md) | Idempotency, concurrency and failure semantics | | | |
| [ADR-0010](adr/ADR-0010-research-protocol-versioning-and-offline-evaluator.md) | Research protocol versioning and offline evaluator | | | |
| [ADR-0011](adr/ADR-0011-authentication-authorization-rbac-and-approvals.md) | Authentication (local_password v1), RBAC, approvals | | | |
| [ADR-0012](adr/ADR-0012-observability-opentelemetry-and-prometheus.md) | Observability (OpenTelemetry, Prometheus; profile, deferred) | | | |
| [ADR-0013](adr/ADR-0013-ui-live-console-with-static-snapshot-fallback.md) | UI live console with static snapshot fallback | | | |
| [ADR-0014](adr/ADR-0014-contract-first-kernel-v1-and-schema-evolution.md) | Contract-first kernel-v1 and schema evolution (labels as data) | | | |
| [ADR-0015](adr/ADR-0015-incremental-migration-file-ownership-and-integration-sequence.md) | Incremental migration, file ownership, integration sequence | | | |

## Interface freezes (09 section 7.1)

| Freeze | Interface | Precondition | Decision | Name | Date | Freeze commit |
|---|---|---|---|---|---|---|
| FI-1 | `contracts/v1/*.schema.json` + `state_machines.json` | every "close before FI-1 = yes" row of [KERNEL_ISSUES.md](KERNEL_ISSUES.md) closed or explicitly waived | | | | |
| FI-2 | Canonical JSON v1, id rules, artifact hashing and roles | XP-3 helper landed by P04 | | | | |
| FI-3 | `target-adapter-v1`, capability names, `adapter-contract-v1` ids | - | | | | |
| FI-4 | Resource naming grammar and Docker labels | ADP-08 closed (done in the review) | | | | |
| FI-5 | Event types, stream sequencing, SSE ids (`event_catalog.json`) | - | | | | |
| FI-6 | The 11 config units of `RunContext.config_bundle` | - | | | | |
| FI-7 | `contracts/v1/openapi.yaml` | before P16/P17 parallel work | | | | |

## Scope and policy decisions that need a human

| Item | Where | Decision | Name | Date |
|---|---|---|---|---|
| Scope table MUST / SHOULD / DEFER | [09 section 5.2a](09_ownership_and_integration.md) | | | |
| Named integration owner (OD-I1) and load rebalancing (P16 read-only + SSE to Pradeep; second owner for P07 telemetry) | 09 sections 5.2a, 9 | | | |
| K-R7 / B2: study-runner mode, M4a as the only P11 prerequisite | [07 section 13](07_research_protocol_versioning.md), [08 section 3](08_migration_plan.md) | | | |
| M5: v1 legacy import = file-level archive import; kernel-object import is a stretch goal | 08 section 3 | | | |
| XP-1: label for the working-tree `decide-v2` (never B3) | KERNEL_ISSUES.md | | | |
| K16 (one release per run) and fail-closed baseline gates | [02 sections 6, 7b](02_domain_model.md) | | | |
| Retention values (operational 90 days, Jobs 30 days) and "no deletion in v1" | 02 section 3 | | | |
