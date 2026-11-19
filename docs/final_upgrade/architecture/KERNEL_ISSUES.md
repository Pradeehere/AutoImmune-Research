# Kernel issue register (kernel-v1, consolidated)

> **Status: PROPOSED.** Written 2026-11-19 by an AI agent during the P02 integration review. This is the **single** register of open kernel and integration issues. Every architecture document references these ids instead of its own numbering (review item C6/M8). Decisions marked "proposed" need the integration owner's sign-off in [SIGNOFF.md](SIGNOFF.md); no item here is approved by its author.

## Id prefixes (one list each, no collisions)

| Prefix | Source list | Old spelling (only in this column) |
|---|---|---|
| `API-n` | [05 section 10](05_api_and_events.md) | KI-1..KI-14 |
| `ADP-nn` | [04 section 15](04_target_adapters.md), `contracts/v1/adapter_capabilities.json` | KI-01..KI-12 |
| `ADR-KI-n` | [01 section 11](01_system_context.md) | KA-1..KA-6 |
| `SEC-KI-n` | [06 section 16](06_trust_and_threat_model.md) | K-1..K-5 |
| `K-Rn` | [07 section 13](07_research_protocol_versioning.md) | (unchanged) |
| `CAP-n` | capability rules, [04 section 4](04_target_adapters.md) | K-1..K-8 |
| `OD-ADP-nn`, `OD-SEC-n`, `OD-I-n` | owner decisions in 04, 06, 09 | OD-01..OD-04, OD-1..OD-9, OD-I1..OD-I5 |
| `FI-n` / `RF1..RF5` | frozen interfaces (09 section 7.1) / research freeze stages (07 section 8) | F-1..F-10 / F1..F5 |
| `XP-n` | cross-package integration issues found in the review | new |

Review item ids (C*, I-*, B*, M*, m*) refer to the 2026-11-19 integration review listed in [README.md](README.md); milestone ids M0-M6, M4a, M4b belong to [08 section 3](08_migration_plan.md).

## Register

Columns: severity; packages it blocks; must it close before the FI-1 kernel freeze; decision/status; decided by (all "proposed" until SIGNOFF.md is filled).

| Id | Duplicates | Severity | Blocks | Close before FI-1 | Decision / status | Decided by |
|---|---|---|---|---|---|---|
| API-1 | ADP-11, ADR-KI-6 (part), SEC-KI-2 (part) | high | P03, P16 | yes | CLOSED: kernel kind `OnboardingRequest`, job_kind `project.check`, events `project.onboarding_requested` / `project.capability_checked` / `project.spec_registered` | proposed (review B1) |
| API-2 | - | high | P05, P11, P16 | yes | CLOSED: `Run.request` (RunRequestRecord) + reference check `run_request_bound` | proposed (review B1) |
| API-3 | SEC-KI-2 (part) | medium | P16 | yes | CLOSED for v1: `environment.created`, `policy.status_changed`; `environment.release_mode_changed` reserved, no v1 operation changes release_mode | proposed |
| API-4 | - | medium | P15, P17 | no | OPEN: no runtime writer for `snapshot.sealed`/`withdrawn`; proposal: evaluator writes through a dedicated import job in v2 | - |
| API-5 | - | medium | P04, P05 | no | CLARIFIED: separate audit transaction; API writes `approval.binding_mismatch`, new lease holder/reconciler writes `lease.stale_write_rejected` | proposed |
| API-6 | - | medium | P05, P08 | no | REWRITTEN with real numbers (150 s backoff vs 3600 s window); lease released on every terminal; `lease_busy` category proposed for v2 | proposed |
| API-7 | C8 | medium | P04 | no | OPEN: no deletion in v1; purge job + `artifact.purged` for v2 | proposed |
| API-8 | C7 | low | all | no | CLOSED: paths are `contracts/v1/openapi.yaml`, `tests/contracts/` | review |
| API-9 | ADR-KI-1 | low | all | yes | CLOSED in tests (PROPOSED or FROZEN, one marker); the freeze itself = SIGNOFF.md + commit hash | proposed |
| API-10 | - | low | P16 | no | OPEN (v2): `EventData.artifact_sha256` | - |
| API-11 | - | low | P16 | no | PARTLY CLOSED: R18/R25 state the Incident effect; incident machine in v2 | proposed |
| API-12 | API-1 | low | P03 | no | CLOSED by OnboardingRequest | proposed |
| API-13 | C8b | low | P04 | yes | CLOSED: role `legacy_source` => retention `permanent` (schema rule) | proposed |
| API-14 | - | low | - | no | OPEN: trigger names mapped in `event_catalog.json` | - |
| ADP-01 | - | low | P03 | no | OPEN (v2): code rules P-1..P-3 | - |
| ADP-02 | M1 | medium | P11 | yes | CLOSED for ids: `AdapterId` is a pattern; ecosystem enums v2 | proposed |
| ADP-03 | - | low | P03 | no | OPEN (v2): python-pytest source-only (OD-ADP-01) | - |
| ADP-04 | - | low | P03 | no | OPEN: precedence in 04 section 6.2 | - |
| ADP-05 | I-13 | high | P03, P06 | yes | CLOSED: namespace-scoped java roots (schema) + V0 `class_namespace_ok` (schema) | proposed |
| ADP-06 | - | low | P03 | no | OPEN: error/tool_error mapping | - |
| ADP-07 | ADR-KI-4, SEC-KI-1 | medium | P06 | no | DECIDED for v1: host-only CLI `deps-seed`, seed manifest as `config` artifact; typed record v2 | proposed (m15) |
| ADP-08 | B1c | high | P03, P05 | yes | CLOSED: `Slug` 3-20 characters, reserved segments | proposed |
| ADP-09 | - | low | P03 | no | OPEN: reserved (P-6) | - |
| ADP-10 | - | low | P03 | no | OPEN: local_lab root mapping | - |
| ADP-11 | API-1 | high | P03 | yes | CLOSED (see API-1) | proposed |
| ADP-12 | m3 | low | P03, P06 | yes | CLOSED for option-like ids: `TestId` pattern | proposed |
| ADR-KI-1 | API-9 | process | all | yes | OPEN until SIGNOFF.md is filled and the bundle is committed (the bundle is still untracked in git) | owner |
| ADR-KI-2 | C3 | medium | P04, P08 | yes | CLOSED: no `ai_release` role (M4); `ai_worker` writes build artifacts write-once | proposed |
| ADR-KI-3 | - | low | P06, P08 | no | DOCUMENTED: `build` = `build-isolated` (CandidateBuild.profile description, contract test) | proposed |
| ADR-KI-4 | ADP-07 | medium | P06 | no | see ADP-07 | - |
| ADR-KI-5 | - | medium | P07 | no | OPEN: provider cache index table keyed (tenant, project, cache_key_version, cache_key); kind in v2 | - |
| ADR-KI-6 | API-1, SEC-KI-2 | medium | P16 | yes | CLOSED for v1: `auth.*` event types + `/v1/auth/*` operations | proposed (M7) |
| SEC-KI-1 | ADP-07 | medium | P06 | no | see ADP-07 | - |
| SEC-KI-2 | API-1, API-3, ADR-KI-6 | high | P16 | yes | CLOSED for v1 by the new event types (06 section 16) | proposed |
| SEC-KI-3 | - | low | P07 | no | OPEN (v2): endpoint scheme enum | - |
| SEC-KI-4 | - | low | P08 | no | OPEN (v2): package runner facts | - |
| SEC-KI-5 | - | low | P06 | no | OPEN (v2): applied argv hash | - |
| K-R1 | I-14a | high | P10, P11 | yes | CLOSED: `ProtocolVersion.config_pins` + check `protocol_config_pins` | proposed |
| K-R2, K-R3 | - | medium | P04 import (stretch) | no | DEFERRED with the kernel-object import (M5) | proposed |
| K-R4, K-R5, K-R6, K-R8 | - | low/medium | P04 import (stretch) | no | DEFERRED with the kernel-object import | proposed |
| K-R7 | B2 | high | P11 | yes | DECIDED: study-runner mode; gs-2 = how gates execute; P11 needs M4a only | proposed |
| K-R10, K-R11 | M5 | blocking (import only) | P04 import (stretch) | no | DEFERRED: v1 = file-level archive import; legacy patch_key surrogate defined (02 section 7a) | proposed |
| K-R12 | M1 | medium | P04 | no | PARTLY CLOSED: schema-3 values representable; mapping open | proposed |
| XP-1 | - | **high** | P01, P13 | yes | **NEW**: the working-tree `pipeline/decide.py` (another package, uncommitted) now reports `POLICY = "decide-v2"` with different matching rules. B3 must stay decide-v1 (AGENTS.md); decide-v2 needs its own policy label and must not be recorded as `B3:decide-v1+...`. The contract suite pins decide-v1 from commit `dc56b50` (`tests/contracts/reference_decide_v1.py`). | owner decision required |
| XP-2 | - | medium | P04 | no | `tests/contracts/__init__.py` makes the test folder importable as `contracts`, shadowing the repository `contracts/` directory in a pytest session (m6). P02 may not delete files; the owner should delete it (module basenames are unique). | owner |
| XP-3 | - | medium | P03, P04, P05, P16 | no | Shared helpers (`canonical_json_v1`, `content_sha256`, UUIDv7, the local registry) exist only in test code (m2). P02 may not create `pipeline/kernel/`; 09 assigns `pipeline/kernel/canonical.py` to P04, who must land it before Wave A and make `tests/contracts` import it. | owner / P04 |
| XP-4 | - | process | all | yes | `docs/final_upgrade/STATUS.md` and `docs/final_upgrade/reports/PHASE_01_REPORT.md` are outside P02's file scope; the integration owner must copy the P02 report section, the named integration owner and the reassignments (09 section 5.2a) into them (M3, B3). | owner |
