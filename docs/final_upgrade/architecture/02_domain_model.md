# 02 Domain model: kernel-v1 entities, invariants and legacy mapping

> **Status: PROPOSED for P02 integration sign-off. Not frozen, not approved.** Written 2026-11-19 by an AI agent for package P02. The schemas in `contracts/v1/` are the normative source; the field tables, rule lists and invariant lists of section 4 were generated from the first draft of the schemas; after the 2026-11-19 integration review the **complete and current** list of every schema rule and invariant (including nested `$defs` such as GateSubject, Scope, Metric, Capabilities, ReleaseConfig, Verification, LlmPolicy, TestCounts) is the generated index in section 9, which `tests/contracts/test_architecture_docs_v1.py` keeps in sync with the schemas. Where section 4 and section 9 differ, section 9 and the schemas win. Statements about behaviour that no executed check covers are marked *not verified*.

Base: the delivery proposal (complete schema bundle for every kind), with the mandatory safety grafts S-G1..S-G12 and research grafts R-G1..R-G6 applied, plus the SHOULD items R-G7..R-G13 where they are one field or one enum (section 6). Integrity rules of `AGENTS.md` are unchanged: hidden tests and labels never reach the runtime, unexecuted checks are never passes, B0-B3 keep their semantics, and the model is used only in `diagnose()` and `draft_patches()` with bounded, logged retries and no tools.

## 1. Conventions

| Topic | Rule |
|---|---|
| Files | `contracts/v1/common.schema.json` (shared `$defs`) and one file per requested entity. Supporting kinds live in the `$defs` of the file they belong to and are listed in each file's `x-kinds`. `$id` base: `https://autoimmune.local/contracts/v1/`; cross-file references are relative (`common.schema.json#/$defs/...`). |
| Draft | JSON Schema Draft 2020-12. Validate with `jsonschema` + `referencing` and a local registry built from `contracts/v1/*.schema.json` (no network). |
| Closed objects | Every kind and every named sub-object has `additionalProperties: false`, so an unknown key (`fault_id`, `candidate_kind`, ...) is a validation error. There is **no extension point in v1**. The only open schema is `common#/$defs/Envelope`, a mixin applied with `allOf` to every kind; each kind still lists its envelope fields itself and stays closed. |
| Presence | Every listed field is required to be present. "Optional" means nullable (`null`), never absent, so SQL and analysis never confuse missing with null. Unknown values are `null`, never `0` (D11). |
| Ids | UUIDv7 for every runtime and synthetic object (writer-generated before the first insert, so retries are idempotent); deterministic UUIDv5 for legacy imports. Ids are opaque, never authorisation and never in prompts. `OpaqueToken` (128-bit random hex) for attempt tokens, review tokens and approval nonces. |
| Time | UTC RFC 3339 with exactly milliseconds and `Z`, server clock only. Durations are integer milliseconds. |
| Hashes | Artifact hash = SHA-256 of exact bytes. Object hash `content_sha256` = SHA-256 of `json.dumps(obj minus content_sha256, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)` (canonical JSON v1; Python is the only hasher). Insert-only kinds carry it; references to them are `PinnedRef {id, content_sha256}` and are recomputed before use (S-G9). |
| Origin | `origin` = `runtime` / `legacy_import` / `synthetic_fixture`, tied by schema to `legacy`, the id version and the `created_by` prefix. Runtime tables accept only `runtime` (and `synthetic_fixture` in throwaway test databases); legacy imports live only in the evaluator/research store (S-G8). |
| Planes | `runtime` (control plane, worker, runner inputs), `research` (snapshots, protocols, metrics) and `evaluator` (benchmark identity, labels, oracle, blind review). Runtime kinds may only use `RuntimeArtifactRef` (runtime store, no evaluator role: `hidden_test_bundle`, `reference_fix`, `fault_injection`, `label_set`, `oracle_report`, `adjudication_record`, `blind_mapping`, `split_manifest`, `legacy_source`). |
| Versioning | `schema_version` is an integer per kind (1 here). Any change, including a new enum value, is a new version in a new bundle (`contracts/v2/`); stored rows are never rewritten. Readers accept an explicit version list. Changes need integration-owner review. |
| Config | Everything that changes behaviour is data in ProjectSpec/Environment/adapter manifests and is pinned by byte hash in RunContext (11 units, D13). API callers can name adapter command ids, never supply commands. |

## 2. Envelope and applicability

| Field | Type | Rule |
|---|---|---|
| `kind` | string | Kind discriminator (const per kind). |
| `schema_version` | SchemaVersion | Per-kind integer version (const 1 in kernel-v1). |
| `id` | Uuid | Object id: UUIDv7 for runtime and synthetic objects, UUIDv5 for legacy imports. |
| `tenant_id` | Uuid | Owning tenant (one lab tenant in v1, still mandatory). |
| `project_id` | Uuid | Owning project (required on project-scoped kinds). |
| `run_id` | Uuid | Owning run (required on run-scoped kinds). |
| `created_at` | Timestamp | Server-assigned creation time. |
| `created_by` | Principal | Authenticated writer. |
| `origin` | Origin | runtime \| legacy_import \| synthetic_fixture. |
| `legacy` | LegacyOrigin | Non-null exactly when origin = legacy_import. |
| `source_revision` | SourceRevision | Source this object refers to (source-bound kinds); null only on legacy imports. |
| `content_sha256` | Sha256 | Insert-only kinds: sha256(canonical_json_v1(object minus content_sha256)). Pinned by PinnedRef (S-G9). |
| `version` | integer [1..] | Mutable kinds: CAS counter. UPDATE ... WHERE id AND version [AND status]; 0 rows = 409 version_conflict / illegal_transition. |
| `updated_at` | Timestamp | Mutable kinds: last change (server clock). |

Shared envelope rules (`common#/$defs/Envelope`):
- origin legacy_import => legacy is a LegacyOrigin, id is UUIDv5, created_by is legacy:*
- origin runtime => legacy null, id is UUIDv7, created_by is user:* or service:*
- origin synthetic_fixture => legacy null, id is UUIDv7, created_by is test:*
- source_revision null => origin legacy_import

Applicability per kind (generated):

| Kind | File#pointer | tenant | project | run | source_revision | Mutability | Plane |
|---|---|---|---|---|---|---|---|
| ProjectSpec | `project_spec.schema.json` | required | required | - | - | insert-only (`content_sha256`) | runtime |
| Environment | `project_spec.schema.json#/$defs/Environment` | required | required | - | - | CAS (`version`) | runtime |
| TargetAdapterManifest | `target_adapter.schema.json` | - | - | - | - | insert-only (`content_sha256`) | runtime |
| SourceManifest | `run_context.schema.json#/$defs/SourceManifest` | required | required | - | - | insert-only (`content_sha256`) | runtime |
| Incident | `incident.schema.json` | required | required | - | nullable | CAS (`version`) | runtime |
| Observation | `observation.schema.json` | required | required | nullable | - | insert-only (`content_sha256`) | runtime |
| Run | `run_context.schema.json#/$defs/Run` | required | required | - | - | CAS (`version`) | runtime |
| RunContext | `run_context.schema.json` | required | required | required | nullable | insert-only (`content_sha256`) | runtime |
| Diagnosis | `diagnosis.schema.json` | required | required | required | nullable | insert-only (`content_sha256`) | runtime |
| LlmCall | `diagnosis.schema.json#/$defs/LlmCall` | required | required | required | - | intent + one completion update | runtime |
| PatchCandidate | `patch_candidate.schema.json` | required | required | required | nullable | insert-only (`content_sha256`) | runtime |
| CandidateSelection | `patch_candidate.schema.json#/$defs/CandidateSelection` | required | required | required | - | insert-only (`content_sha256`) | runtime |
| GateResult | `gate_result.schema.json` | required | required | required | nullable | insert-only (`content_sha256`) | runtime |
| DecisionInput | `decision.schema.json#/$defs/DecisionInput` | required | required | required | nullable | insert-only (`content_sha256`) | runtime |
| Decision | `decision.schema.json` | required | required | required | nullable | insert-only (`content_sha256`) | runtime |
| PolicyVersion | `decision.schema.json#/$defs/PolicyVersion` | required | nullable | - | - | CAS (`version`) | runtime |
| Approval | `approval.schema.json` | required | required | required | nullable | CAS (`version`) | runtime |
| Release | `release.schema.json` | required | required | required | nullable | CAS (`version`) | runtime |
| Job | `job.schema.json` | required | nullable | nullable | - | CAS (`version`) | runtime |
| EnvironmentLease | `job.schema.json#/$defs/EnvironmentLease` | required | required | - | - | CAS (`version`) | runtime |
| Event | `event.schema.json` | required | nullable | nullable | - | insert-only (`content_sha256`) | runtime |
| EventStreamHead | `event.schema.json#/$defs/EventStreamHead` | required | - | - | - | head row | runtime |
| ResearchSnapshot | `research_snapshot.schema.json` | required | nullable | - | - | insert-only (`content_sha256`) | research |
| ProtocolVersion | `research_snapshot.schema.json#/$defs/ProtocolVersion` | required | nullable | - | - | insert-only (`content_sha256`) | research |
| ProtocolDeviation | `research_snapshot.schema.json#/$defs/ProtocolDeviation` | required | nullable | - | - | insert-only (`content_sha256`) | research |
| BenchmarkCase | `research_snapshot.schema.json#/$defs/BenchmarkCase` | required | nullable | - | - | insert-only (`content_sha256`) | evaluator |
| StudyAttempt | `research_snapshot.schema.json#/$defs/StudyAttempt` | required | nullable | nullable | - | insert-only (`content_sha256`) | evaluator |
| BenchmarkExecution | `research_snapshot.schema.json#/$defs/BenchmarkExecution` | required | nullable | required | - | insert-only (`content_sha256`) | evaluator |
| FixtureRecord | `research_snapshot.schema.json#/$defs/FixtureRecord` | required | nullable | - | - | insert-only (`content_sha256`) | evaluator |
| OracleLabel | `research_snapshot.schema.json#/$defs/OracleLabel` | required | nullable | - | - | insert-only (`content_sha256`) | evaluator |
| Adjudication | `research_snapshot.schema.json#/$defs/Adjudication` | required | nullable | - | - | insert-only (`content_sha256`) | evaluator |
| BlindMapping | `research_snapshot.schema.json#/$defs/BlindMapping` | required | nullable | - | - | insert-only (`content_sha256`) | evaluator |
| DiagnosisScore | `research_snapshot.schema.json#/$defs/DiagnosisScore` | required | nullable | - | - | insert-only (`content_sha256`) | evaluator |

## 3. Retention classes

| Class | What | Kept |
|---|---|---|
| `permanent` | contracts, adapter manifests, ProjectSpec versions, PolicyVersions, protocols and deviations, sealed ResearchSnapshots, legacy source files (role `legacy_source`: evaluator store, retention `permanent`, schema rule; API-13 closed), security Events, Events of environment/project/tenant streams | never deleted |
| `study` | rows and artifacts of `study` / `study_ablation` runs | until study end + 1 year (then per guide) |
| `operational` | rows and artifacts of `repair`, `demo`, `contract_test` runs; Observations not tied to a study | 90 days after the run is terminal, unless a sealed snapshot references them (proposed default) |
| Jobs (row class) | Job rows of any run | 30 days after terminal (proposed; Events keep the audit trail) |
| `evaluator_restricted` | hidden tests, reference fixes, injections, labels, oracle reports, adjudications, blind mappings, split manifests | evaluator store only; until study end + 1 year |

**No deletion happens in v1**: runtime roles have INSERT + SELECT only, and there is no purge role, procedure or `event_type` yet (API-7). The retention periods above say when rows *become eligible* for purge once P04 defines that procedure (proposed for kernel-v2 together with an `artifact.purged` event type).

Workspaces and runner scratch are ephemeral (deleted at job end) and are never referenced by an `ArtifactRef`; their logs are stored as artifacts. Redaction: `none` / `redacted` / `raw_restricted` (prompts and raw model output are `raw_restricted`: admin download only, never public).

## 4. Entities

### 4.1 ProjectSpec

Schema: `contracts/v1/project_spec.schema.json`. Plane: runtime.

**Purpose.** Declarative, versioned, immutable project configuration. Stored as data; nothing in it is executable by an API caller (commands are adapter ids).

| Aspect | Contract |
|---|---|
| Identity / natural keys | UUIDv7; UNIQUE(project_id, spec_version); content_sha256 pinned by RunContext |
| Owns writes | API (admin) after the worker's CapabilityCheck passed; never updated (new spec_version) |
| Retention | `permanent` |

Envelope fields: `kind`, `schema_version`, `id`, `tenant_id`, `project_id`, `created_at`, `created_by`, `origin`, `legacy`, `content_sha256`.

| Field | Type | Null | Description |
|---|---|---|---|
| `spec_version` | integer [1..] |  | Monotonic per project; UNIQUE(project_id, spec_version). Immutable once written. |
| `slug` | Slug |  | Used in resource names. |
| `display_name` | string (<= 80) |  | Human name. |
| `source` | ProjectSource |  | Source. |
| `adapter` | AdapterBinding |  | Adapter. |
| `paths` | PathPolicy |  | Scope policy. |
| `commands` | CommandBinding |  | Command ids. |
| `target_tests` | array<TestRef> (<= 50) |  | Owner-declared invariant/reproducer tests. |
| `health` | HealthContract | yes | null for source-only targets. |
| `detection` | DetectionPolicy | yes | null for source-only targets (failed-test trigger only). |
| `runtime_policy` | PolicyBinding |  | Decision policy. |
| `llm` | LlmPolicy |  | Model settings. |
| `limits` | ResourceLimits |  | Runner limits. |
| `environment_ids` | array<Uuid> (<= 5) |  | Environments of this project. |
| `registration` | Registration |  | Registration provenance. |

Named sub-objects (same file): `AdapterBinding`, `CommandBinding`, `DetectionPolicy`, `HealthContract`, `LlmPolicy`, `PathPolicy`, `PolicyBinding`, `ProjectSource`, `Registration`, `ResourceLimits`, `TestRef`.

Schema-enforced rules (JSON Schema `allOf` if/then):
- common envelope rules (origin/legacy/id version/created_by/source_revision)
- registration.capability_check.result must be passed

Code-checked invariants (cross-field or cross-object; JSON Schema cannot express them):
- protected = adapter.default_protected UNION paths.extra_protected; a spec cannot remove a default
- production_roots resolved against the SourceManifest share no file with protected or test roots
- every commands.* id exists in the pinned adapter manifest
- health non-null => adapter capability health
- no evaluator/benchmark field names anywhere (ban-list contract test)

### 4.2 Environment

Schema: `contracts/v1/project_spec.schema.json#/$defs/Environment`. Plane: runtime.

**Purpose.** Deployment target of a project (mutable, CAS). One EnvironmentLease per environment is the only strict lock (D6).

| Aspect | Contract |
|---|---|
| Identity / natural keys | UUIDv7; UNIQUE(project_id, name) |
| Owns writes | API (admin) creates; release worker CAS-updates `current`/`quarantined`; API (admin) sets `kill_switch`, `release_mode`, recorded manual reconcile |
| Retention | `permanent` (history in Events) |

Envelope fields: `kind`, `schema_version`, `id`, `tenant_id`, `project_id`, `created_at`, `created_by`, `origin`, `legacy`, `version`, `updated_at`.

| Field | Type | Null | Description |
|---|---|---|---|
| `name` | Slug |  | e.g. lab. |
| `env_kind` | enum: lab, external |  | lab = owned lab environment; external = not owned by the lab (no releases in v1). |
| `deploy_mode` | enum: none, lab_container, compose_canary |  | v1: none or lab_container; canary optional. |
| `release_mode` | ReleaseMode |  | Replaces auto_apply_allowed (S-G6). Default approval_required. |
| `release_policy` | ReleasePolicy |  | Release policy. |
| `current` | EnvironmentCurrent |  | Current verified state. |
| `port_block` | array<integer [1024..65535]> (>= 2, <= 2) | yes | Host port range owned by this env. |
| `kill_switch` | boolean |  | true blocks new releases and aborts/rolls back active ones. |
| `quarantined` | boolean |  | Set when a Release ended UNVERIFIED; blocks releases until a recorded manual reconcile. |
| `quarantine_reason` | string (<= 500) | yes | Why. |

Named sub-objects (same file): `EnvironmentCurrent`, `ReleasePolicy`.

Schema-enforced rules (JSON Schema `allOf` if/then):
- common envelope rules (origin/legacy/id version/created_by/source_revision)
- release_mode auto_apply_lab => env_kind lab
- env_kind external => deploy_mode none
- deploy_mode none => release_mode disabled or pr_only
- quarantined => quarantine_reason set

Code-checked invariants (cross-field or cross-object; JSON Schema cannot express them):
- deploy_mode != none => the pinned adapter has capability deploy
- current changes only in the same transaction as a Release PROMOTED (or a recorded reconcile)
- quarantined is set in the same transaction as a Release UNVERIFIED

### 4.3 TargetAdapterManifest

Schema: `contracts/v1/target_adapter.schema.json`. Plane: runtime.

**Purpose.** Platform-level adapter manifest (code artifact, not tenant data). Identity = adapter_id@adapter_version + implementation_sha256. Adapters only plan commands and parse evidence; the kernel function gate_verdict() decides every status, so an adapter cannot weaken PASS rules.

| Aspect | Contract |
|---|---|
| Identity / natural keys | adapter_id@adapter_version + implementation_sha256 (platform level, no tenant) |
| Owns writes | adapter code release (reviewed); never updated |
| Retention | `permanent` |

Envelope fields: `kind`, `schema_version`, `id`, `created_at`, `created_by`, `origin`, `legacy`, `content_sha256`.

| Field | Type | Null | Description |
|---|---|---|---|
| `interface_version` | const "target-adapter-v1" |  | Python Protocol version the adapter implements. |
| `adapter_id` | AdapterId |  | Registered adapter. |
| `adapter_version` | Semver |  | Bumped on any behaviour change. |
| `implementation_sha256` | Sha256 |  | Hash of the adapter module source (LF-normalised). |
| `support_level` | enum: supported, experimental, benchmark_only |  | experimental until contract_tests.passed; benchmark_only = source-only, never deployed. |
| `ecosystem` | AdapterEcosystem |  | Matrix row. |
| `images` | AdapterImages |  | Digest-pinned toolchain images. |
| `commands` | array<AdapterCommand> (>= 1) |  | Allowlist. |
| `default_production_roots` | array<Glob> (>= 1) |  | Patchable production code, e.g. src/main/java/**. |
| `default_test_roots` | array<Glob> |  | Test sources (never patchable by a candidate). |
| `default_protected` | array<Glob> (>= 1) |  | Never patchable by a candidate. ProjectSpec may add, never remove (D2, D4, D5). |
| `test_reports` | TestReportSpec |  | Positive test evidence location (D1). |
| `scan` | ScanSpec | yes | Scanner contract; null if capabilities.scan is false. |
| `capabilities` | Capabilities |  | What the engine may do with this target. |
| `contract_tests` | ContractTests |  | Contract-test record. |

Named sub-objects (same file): `AdapterCommand`, `AdapterEcosystem`, `Capabilities`, `ContractTests`, `ScanSpec`, `TestReportSpec`.

Schema-enforced rules (JSON Schema `allOf` if/then):
- common envelope rules (origin/legacy/id version/created_by/source_revision)
- java-maven: default_protected contains every S-G3/D2 entry (build files, wrapper, Docker, tests, scanner ignores, test-classpath hooks, migrations, logging config, scripts, binaries)
- python-pytest: default_protected contains every S-G3/D2 entry (packaging, conftest, site hooks, .pth, tests, scanner ignores, Docker, scripts, binaries)
- support_level supported => contract_tests.passed true
- capabilities.scan true => scan contract present

Code-checked invariants (cross-field or cross-object; JSON Schema cannot express them):
- every ProjectSpec.commands.* id exists in commands
- commands with phase test_* write JUnit XML to test_reports.globs
- implementation_sha256 matches the loaded adapter module

### 4.4 SourceManifest

Schema: `contracts/v1/run_context.schema.json#/$defs/SourceManifest`. Plane: runtime.

**Purpose.** Immutable list of the pinned tree, produced without executing repository code.

| Aspect | Contract |
|---|---|
| Identity / natural keys | UUIDv7; manifest_sha256 = tree identity |
| Owns writes | worker (`run.prepare`), produced without executing repository code |
| Retention | run-scoped: `study` when the run purpose is study/study_ablation, else `operational` |

Envelope fields: `kind`, `schema_version`, `id`, `tenant_id`, `project_id`, `created_at`, `created_by`, `origin`, `legacy`, `content_sha256`.

| Field | Type | Null | Description |
|---|---|---|---|
| `commit` | GitCommit | yes | Commit acquired. |
| `adapter_id` | AdapterId |  | Classifier. |
| `adapter_version` | Semver |  | Classifier version. |
| `files` | array<ManifestFile> (<= 20000) |  | Sorted by path; unique case-insensitively. |
| `file_count` | integer [0..] |  | len(files). |
| `total_bytes` | integer [0..] |  | Sum of sizes. |
| `rejected_entries` | array<RejectedEntry> |  | Refused entries; any inside a root fails acquisition (v1). |
| `manifest_sha256` | Sha256 |  | sha256(canonical_json(files)) = the tree identity used everywhere. |

Named sub-objects (same file): `ManifestFile`, `RejectedEntry`.

Schema-enforced rules (JSON Schema `allOf` if/then):
- common envelope rules (origin/legacy/id version/created_by/source_revision)
- rejected entries may never include an evaluator path

Code-checked invariants (cross-field or cross-object; JSON Schema cannot express them):
- paths unique case-insensitively
- no path matching evaluator patterns (faults/, hidden_tests/, labels.json, oracle*) is ever listed; finding one fails registration/acquisition (D12, D14)
- manifest_sha256 == sha256(canonical_json(files)); file_count == len(files)

### 4.5 Incident

Schema: `contracts/v1/incident.schema.json`. Plane: runtime.

**Purpose.** An observed problem. Contains no fault id, expected symptom or oracle localisation (D14).

| Aspect | Contract |
|---|---|
| Identity / natural keys | UUIDv7; partial UNIQUE(project_id, environment_id, fingerprint) WHERE status IN (OPEN, REPAIRING) |
| Owns writes | detector or API webhook creates; detector/API update dedup counters; Run transitions move status (R1, R12-R24) |
| Retention | `operational` (`study` if linked to a study run) |

Envelope fields: `kind`, `schema_version`, `id`, `tenant_id`, `project_id`, `created_at`, `created_by`, `origin`, `legacy`, `source_revision`, `version`, `updated_at`.

| Field | Type | Null | Description |
|---|---|---|---|
| `environment_id` | Uuid | yes | null for source-only (failed-test/manual) incidents. |
| `running_image_digest` | ImageDigest | yes | What was running. |
| `trigger` | IncidentTrigger |  | Trigger. |
| `symptom` | IncidentSymptom |  | Symptom. |
| `fingerprint` | Sha256 |  | sha256(project, environment, trigger.type, endpoint\|test ids, error signature). |
| `observation_ids` | array<Uuid> (<= 100) |  | Evidence observations. |
| `dedup` | IncidentDedup |  | Dedup. |
| `raw` | RuntimeArtifactRef |  | Full raw detector record (redacted). |
| `status` | enum: OPEN, REPAIRING, RESOLVED, UNRESOLVED, DISMISSED |  | Lifecycle. |

Named sub-objects (same file): `IncidentDedup`, `IncidentSymptom`, `IncidentTrigger`.

Schema-enforced rules (JSON Schema `allOf` if/then):
- common envelope rules (origin/legacy/id version/created_by/source_revision)
- environment_id null => trigger.type failed_test or manual
- trigger failed_test => at least one failing test id

Code-checked invariants (cross-field or cross-object; JSON Schema cannot express them):
- partial UNIQUE(project_id, environment_id, fingerprint) WHERE status IN (OPEN, REPAIRING): a duplicate webhook/poll increments dedup.occurrences instead of opening a second incident
- RESOLVED only in the transaction that makes a Release PROMOTED

### 4.6 Observation

Schema: `contracts/v1/observation.schema.json`. Plane: runtime.

**Purpose.** One immutable health/probe/metrics measurement.

| Aspect | Contract |
|---|---|
| Identity / natural keys | UUIDv7; (observer, release_id or environment_id, check_seq) |
| Owns writes | detector, smoke, release monitor, reconciler (insert-only) |
| Retention | `operational` (`study` when referenced by a study run) |

Envelope fields: `kind`, `schema_version`, `id`, `tenant_id`, `project_id`, `run_id`, `created_at`, `created_by`, `origin`, `legacy`, `content_sha256`.

| Field | Type | Null | Description |
|---|---|---|---|
| `release_id` | Uuid | yes | Release, if any. |
| `observer` | enum: detector, release_monitor, smoke, reconciler, healthy_watch |  | Producer. |
| `check_seq` | integer [0..] |  | Sequence within the producer's window. |
| `observed_at` | Timestamp |  | Measurement time. |
| `gap_ms` | integer [0..] | yes | Time since the previous check (observer suspension detection). |
| `target` | ObservationTarget |  | Target. |
| `readiness` | ReadinessResult |  | Readiness. |
| `probes` | array<ProbeResult> |  | All probes. |
| `metrics` | MetricsResult | yes | null if the project has no metrics contract. |
| `verdict` | enum: ok, breach, unavailable, invalid |  | invalid = observer suspended; unavailable is never ok. |
| `breaches` | array<Breach> |  | Empty iff verdict == ok. |

Named sub-objects (same file): `Breach`, `MetricsResult`, `ObservationTarget`, `ProbeResult`, `ReadinessResult`.

Schema-enforced rules (JSON Schema `allOf` if/then):
- common envelope rules (origin/legacy/id version/created_by/source_revision)
- verdict ok => readiness ok, every probe body_ok and latency_ok, no breaches, running digest known
- verdict breach/unavailable/invalid => at least one breach
- metrics present and unavailable => verdict is not ok (missing telemetry is never good)

Code-checked invariants (cross-field or cross-object; JSON Schema cannot express them):
- expected_image_digest != null and running_image_digest != expected => breach foreign_image
- verdict ok => metrics.available when the release policy has telemetry_required

### 4.7 Run

Schema: `contracts/v1/run_context.schema.json#/$defs/Run`. Plane: runtime.

**Purpose.** Mutable lifecycle record of one repair attempt for one incident (one release at most per run, K16).

| Aspect | Contract |
|---|---|
| Identity / natural keys | UUIDv7; UNIQUE(tenant, requested_by, request_key); partial UNIQUE(incident_id) WHERE non-terminal |
| Owns writes | per transition (state_machines.json `run`) |
| Retention | run-scoped: `study` when the run purpose is study/study_ablation, else `operational` |

Envelope fields: `kind`, `schema_version`, `id`, `tenant_id`, `project_id`, `created_at`, `created_by`, `origin`, `legacy`, `version`, `updated_at`.

| Field | Type | Null | Description |
|---|---|---|---|
| `incident_id` | Uuid | yes | Incident being repaired; null only for legacy runs without incident.json. |
| `environment_id` | Uuid | yes | Target environment; null for source-only. |
| `display_label` | string (<= 96) |  | Human label (legacy string run ids live here). Not unique. |
| `purpose` | RunPurpose |  | Purpose. |
| `requested_by` | Principal |  | Who asked (separation-of-duties input). |
| `request_key` | string (<= 200) | yes | Client Idempotency-Key; UNIQUE(tenant, requested_by, request_key). |
| `request` | RunRequestRecord | yes | What the caller asked for (API-2 closed): write-once canonical RunRequest artifact (role config) plus the copied `diag_mode`, `patch_mode`, `model`, `n_patches`, `research_protocol_sha256`; reference check `run_request_bound` proves the frozen RunContext honours it. Null only on legacy imports. |
| `status` | enum: QUEUED, PREPARING, VALIDATING_BASELINE, DIAGNOSING, DRAFTING, VALIDATING, DECIDING, AWAITING_APPROVAL, RELEASING, COMPLETED, FAILED, CANCELLED |  | Lifecycle state (state_machines.json run). |
| `outcome` | enum: PROMOTED, ROLLED_BACK, RELEASE_ABORTED, NO_ACCEPTABLE_CANDIDATE, REVIEW_REJECTED, APPROVAL_EXPIRED, APPROVAL_INVALIDATED, NOT_RELEASED | yes | Result; non-null iff COMPLETED. |
| `not_released_reason` | enum: release_mode_disabled, release_mode_pr_only, no_environment, deploy_not_allowed, non_acting_purpose | yes | Non-null iff outcome NOT_RELEASED. |
| `failure` | RunFailure | yes | Non-null iff FAILED. |
| `run_context_id` | Uuid | yes | Set when PREPARING commits the immutable RunContext. |
| `run_context_sha256` | Sha256 | yes | RunContext content_sha256, copied for cheap integrity checks. |
| `baseline` | BaselineRefs | yes | Set when VALIDATING_BASELINE succeeds. |
| `selection_id` | Uuid | yes | CandidateSelection record. |
| `selected_candidate_id` | Uuid | yes | Deterministic selection result. |
| `cancel_requested_at` | Timestamp | yes | Set by the API; honoured at the next checkpoint. |
| `queued_at` | Timestamp |  | Queued. |
| `started_at` | Timestamp | yes | First claimed. |
| `finished_at` | Timestamp | yes | Terminal time. |

Named sub-objects (same file): `BaselineRefs`, `RunFailure`.

Schema-enforced rules (JSON Schema `allOf` if/then):
- common envelope rules (origin/legacy/id version/created_by/source_revision)
- COMPLETED => outcome set, failure null, finished_at set
- FAILED => outcome null, failure set, finished_at set
- CANCELLED => outcome null, finished_at set
- active states => outcome, failure and finished_at null
- VALIDATING_BASELINE and later active states => run_context_id set
- non-legacy run in DIAGNOSING or later active state => baseline refs set (no model call before the baseline gates)
- outcome NOT_RELEASED <=> not_released_reason set
- non-acting purposes never reach AWAITING_APPROVAL/RELEASING or a release outcome

Code-checked invariants (cross-field or cross-object; JSON Schema cannot express them):
- terminal rows are immutable (DB trigger)
- partial UNIQUE(incident_id) WHERE status is non-terminal (one active repair per incident)
- a run that FAILED in VALIDATING_BASELINE has zero LlmCall rows
- baseline.v1 status fail with reason tests_failed; v2 pass; v3 pass with coverage_complete

### 4.8 RunContext

Schema: `contracts/v1/run_context.schema.json`. Plane: runtime.

**Purpose.** Immutable, hashed snapshot of everything that can change run behaviour. Workers read configuration only from here (D13). Approvals and decisions pin its content_sha256.

| Aspect | Contract |
|---|---|
| Identity / natural keys | UUIDv7; UNIQUE(run_id); content_sha256 = context hash |
| Owns writes | worker (R4), insert-only |
| Retention | run-scoped: `study` when the run purpose is study/study_ablation, else `operational` |

Envelope fields: `kind`, `schema_version`, `id`, `tenant_id`, `project_id`, `run_id`, `created_at`, `created_by`, `origin`, `legacy`, `source_revision`, `content_sha256`.

| Field | Type | Null | Description |
|---|---|---|---|
| `incident_id` | Uuid | yes | Incident. |
| `purpose` | RunPurpose |  | Copied from Run. |
| `project_spec` | ProjectSpecRef |  | Pinned spec. |
| `adapter` | AdapterRef |  | Pinned adapter. |
| `source_manifest` | PinnedRef |  | SourceManifest object. |
| `source_manifest_artifact` | RuntimeArtifactRef |  | SourceManifest bytes (role source_manifest). |
| `engine` | EngineRef |  | Engine provenance. |
| `config_bundle` | array<ConfigItem> (>= 11, <= 11) |  | Exactly one item per behaviour-affecting config unit, sorted by name (D13). |
| `config_bundle_sha256` | Sha256 |  | sha256(canonical_json([[name, sha256], ...])). |
| `policy` | PolicyRef |  | Runtime (acting) policy. |
| `gate_suite` | const "gs-2" |  | Kernel runs always use gate suite gs-2. |
| `admission` | AdmissionPolicy |  | Scope rules. |
| `gates` | array<GatePlanItem> (>= 4, <= 5) |  | Frozen gate plan, in execution order. |
| `provider` | ProviderConfig |  | Provider. |
| `runner` | RunnerConfig |  | Runner. |
| `release` | ReleaseConfig |  | Release. |
| `resource_namespace` | string pattern |  | Prefix of every container/volume/image/workspace name of this run (D6). |
| `research_tag` | ResearchTag | yes | Required for study purposes (R-G3). |
| `environment_fingerprint` | EnvironmentFingerprint | yes | Execution environment (R-G12). |

Named sub-objects (same file): `AdapterRef`, `AdmissionPolicy`, `ConfigItem`, `EngineRef`, `EnvironmentFingerprint`, `GatePlanItem`, `ProjectSpecRef`, `ProviderConfig`, `ReleaseConfig`, `ResearchTag`, `RunnerConfig`.

Schema-enforced rules (JSON Schema `allOf` if/then):
- common envelope rules (origin/legacy/id version/created_by/source_revision)
- purpose study/study_ablation => research_tag set and engine.git_dirty false
- purpose repair/demo/contract_test => research_tag null
- execution_mode run_all only for study_ablation
- purpose study_ablation/contract_test => release.deploy_allowed false
- the acting policy reads din-1 and gate suite gs-2

Code-checked invariants (cross-field or cross-object; JSON Schema cannot express them):
- insert-only (DB trigger rejects UPDATE/DELETE); readers recompute content_sha256
- config_bundle names == the full set of 11 units (project_spec, adapter_manifest, decision_policy, gate_plan, scanner_rules, probes, detector, prompts, provider, release_policy, runner_profiles)
- source_revision.source_manifest_sha256 == SourceManifest.manifest_sha256
- when an environment is set, source manifest == Environment.current.source_revision (the run repairs what is actually running)
- study purposes: research_tag pins match the ProtocolVersion pins or a ProtocolDeviation covers them

### 4.9 Diagnosis

Schema: `contracts/v1/diagnosis.schema.json`. Plane: runtime.

**Purpose.** Output of diagnose(). Paths are untrusted until checked against the manifest.

| Aspect | Contract |
|---|---|
| Identity / natural keys | UUIDv7; UNIQUE(run_id) (one diagnosis per run in v1) |
| Owns writes | worker (`run.diagnose`), insert-only |
| Retention | run-scoped: `study` when the run purpose is study/study_ablation, else `operational` |

Envelope fields: `kind`, `schema_version`, `id`, `tenant_id`, `project_id`, `run_id`, `created_at`, `created_by`, `origin`, `legacy`, `source_revision`, `content_sha256`.

| Field | Type | Null | Description |
|---|---|---|---|
| `incident_id` | Uuid | yes | Incident. |
| `provider_mode` | DiagMode |  | diag_mode. |
| `producer_kind` | DiagProducerKind |  | cohort-v2 producer (R-G1). |
| `localisation_source` | LocalisationSource |  | Where the diagnosed location came from. |
| `status` | enum: ok, unknown, failed |  | unknown = no evidence-based localisation (e.g. rule mode without an application stack frame). Never oracle localisation. |
| `model` | string (<= 120) | yes | Model (live/replay). |
| `causes` | array<Cause> (<= 3) |  | Sample 0 causes, rank order. |
| `diagnosed_file` | DiagnosedFile | yes | Non-null iff causes[0].path_check == valid (D3). |
| `samples` | array<DiagnosisSample> (<= 5) |  | All samples. |
| `samples_disagree` | boolean | yes | null when one sample or rule mode. |
| `llm_call_ids` | array<Uuid> |  | All calls (rule mode: none). |
| `prompt_sha256` | Sha256 | yes | Hash of the exact first-attempt messages. |

Named sub-objects (same file): `Cause`, `DiagnosisSample`.

Schema-enforced rules (JSON Schema `allOf` if/then):
- common envelope rules (origin/legacy/id version/created_by/source_revision)
- status ok => >= 1 cause
- status unknown/failed => diagnosed_file null
- provider_mode rule <=> producer_kind rule_engine; no model, no LLM calls, localisation from stack trace / none / oracle_legacy
- provider_mode live => producer_kind llm_live, localisation model/none
- provider_mode replay => producer_kind llm_replay, localisation model/none
- non-legacy: no oracle_legacy localisation and no unchecked cause paths (D14, D3)

Code-checked invariants (cross-field or cross-object; JSON Schema cannot express them):
- diagnosed_file != null <=> causes[0].path_check == 'valid' and diagnosed_file.path == causes[0].path and diagnosed_file.sha256 == the manifest digest
- UNIQUE(run_id): one diagnosis per run in v1

### 4.10 LlmCall

Schema: `contracts/v1/diagnosis.schema.json#/$defs/LlmCall`. Plane: runtime.

**Purpose.** Ledger row for every model attempt (live or replay): intent before sending, completed once.

| Aspect | Contract |
|---|---|
| Identity / natural keys | UUIDv7; UNIQUE(run_id, stage, sample_index, attempt_no) across job retries |
| Owns writes | worker: intent row before sending, completed once by the issuing worker |
| Retention | run-scoped: `study` when the run purpose is study/study_ablation, else `operational`; request bytes `raw_restricted` |

Envelope fields: `kind`, `schema_version`, `id`, `tenant_id`, `project_id`, `run_id`, `created_at`, `created_by`, `origin`, `legacy`, `content_sha256`, `version`, `updated_at`.

| Field | Type | Null | Description |
|---|---|---|---|
| `stage` | enum: diagnose, draft |  | Only these two stages may call a model. |
| `sample_index` | integer [0..4] |  | Diagnosis sample index (0 for draft). |
| `attempt_no` | integer [1..3] |  | Attempt within the bounded retry budget for (run, stage, sample), counted ACROSS job retries: <= max_retries + 1 (R-G2). |
| `issued_by_job_id` | Uuid |  | Job that issued it (audit only; not part of the unique key). |
| `mode` | enum: live, replay |  | replay never touches the network. |
| `counts_as_live_attempt` | boolean |  | true iff mode live; replay is never counted as a new call. |
| `replay_of_call_id` | Uuid | yes | Replay: the original live LlmCall. |
| `replay_of_cache_entry_sha256` | Sha256 | yes | Replay of a legacy cache entry without a ledger row. |
| `cache_key` | Sha256 |  | providers.cache_key (content-addressed, run-independent). |
| `cache_key_version` | integer [1..] |  | Key scheme. |
| `endpoint_host` | string (<= 253) | yes | Host. |
| `model` | string (<= 120) |  | Model. |
| `temperature` | number [0..2] |  | Temperature used. |
| `tools_offered` | const false |  | No tool definitions are sent (fixed LLM boundary). |
| `prompt_leak_check` | const "passed" |  | R-G7 scan of the exact request bytes (fault ids, hidden_test, labels.json, oracle) ran clean before sending; a hit blocks the send. |
| `request` | RuntimeArtifactRef |  | Exact messages sent (role prompt, runtime store, raw_restricted). |
| `response` | RuntimeArtifactRef | yes | Raw response bytes (role raw_model_output). |
| `outcome` | enum: ok, invalid_response, transport_error, rate_limited, timeout, lost_in_flight |  | Inserted as lost_in_flight (pessimistic intent) BEFORE sending; updated exactly once by the issuing worker. A crash leaves lost_in_flight, which still counts as an attempt. |
| `error` | string (<= 2000) | yes | Error text. |
| `parse_repairs` | array<string (<= 80)> |  | Recorded deterministic parse repairs. |
| `started_at` | Timestamp |  | Sent. |
| `finished_at` | Timestamp | yes | Answered. |
| `latency_ms` | integer [0..] | yes | Latency. |
| `waited_ms` | integer [0..] | yes | Rate-limit wait before this attempt. |
| `prompt_tokens` | integer [0..] | yes | Usage if reported. |
| `completion_tokens` | integer [0..] | yes | Usage if reported. |

Schema-enforced rules (JSON Schema `allOf` if/then):
- common envelope rules (origin/legacy/id version/created_by/source_revision)
- mode live => counts_as_live_attempt true and no replay link
- mode replay => counts_as_live_attempt false and linked to the original call or cache entry
- outcome lost_in_flight => no response and no content hash; other outcomes => content hash set

Code-checked invariants (cross-field or cross-object; JSON Schema cannot express them):
- UNIQUE(run_id, stage, sample_index, attempt_no) spanning job retries
- count(mode=live rows of the run) <= RunContext.provider.max_calls_per_run, else budget_exhausted
- request bytes contain only allowlisted IncidentSymptom fields, manifest production sources and (for draft) Diagnosis causes; never ids, legacy objects or evaluator data

### 4.11 PatchCandidate

Schema: `contracts/v1/patch_candidate.schema.json`. Plane: runtime.

**Purpose.** One candidate patch. No candidate kind, label or file-name hint (D14).

| Aspect | Contract |
|---|---|
| Identity / natural keys | UUIDv7; UNIQUE(run_id, ordinal); patch_key = distinct patch |
| Owns writes | worker (`run.draft`), insert-only |
| Retention | run-scoped: `study` when the run purpose is study/study_ablation, else `operational` |

Envelope fields: `kind`, `schema_version`, `id`, `tenant_id`, `project_id`, `run_id`, `created_at`, `created_by`, `origin`, `legacy`, `source_revision`, `content_sha256`.

| Field | Type | Null | Description |
|---|---|---|---|
| `diagnosis_id` | Uuid | yes | Diagnosis used. |
| `ordinal` | integer [1..20] |  | Position within the run (display only; UNIQUE(run_id, ordinal)). |
| `producer` | CandidateOrigin |  | Producer (cohort-v2 producer_kind, model, call link). |
| `diff` | RuntimeArtifactRef |  | The exact text validated (role diff). |
| `diff_sha256` | Sha256 |  | == diff.sha256; same semantics as legacy patch_sha256. |
| `raw_diff_sha256` | Sha256 |  | Hash of the diff as drafted. |
| `patch_key` | Sha256 |  | sha256(source_manifest_sha256 + ':' + diff_sha256): distinct-patch identity. |
| `duplicate_of` | Uuid | yes | Earlier candidate of the same run with the same diff_sha256. |
| `format` | DiffFormat |  | Format audit. |
| `explanation` | BoundedText |  | Untrusted model text (plain text only). |
| `parsed` | ParsedDiff | yes | null iff format.status == invalid. |
| `scope` | Scope |  | Admission. |
| `apply_check` | ApplyCheck |  | Apply check. |

Named sub-objects (same file): `ApplyCheck`, `CandidateOrigin`, `DiffFormat`, `ParsedDiff`, `Scope`.

Schema-enforced rules (JSON Schema `allOf` if/then):
- common envelope rules (origin/legacy/id version/created_by/source_revision)
- format invalid => parsed null and scope inadmissible (malformed_diff) or legacy not_checked
- non-legacy => scope is admissible or inadmissible (never not_checked)

Code-checked invariants (cross-field or cross-object; JSON Schema cannot express them):
- scope admissible => every parsed path is a RelPath under production_roots, not protected/test, change in {modify, add, delete}, modify/delete => path in SourceManifest, file_count <= max_patch_files, diff_bytes <= max_patch_bytes
- UNIQUE(run_id, ordinal); duplicates are kept and marked via duplicate_of (protocol v1 counts every returned patch)

### 4.12 CandidateSelection

Schema: `contracts/v1/patch_candidate.schema.json#/$defs/CandidateSelection`. Plane: runtime.

**Purpose.** Immutable record of the deterministic candidate selection (R-G11).

| Aspect | Contract |
|---|---|
| Identity / natural keys | UUIDv7; UNIQUE(run_id) |
| Owns writes | worker (`run.decide`), insert-only |
| Retention | run-scoped: `study` when the run purpose is study/study_ablation, else `operational` |

Envelope fields: `kind`, `schema_version`, `id`, `tenant_id`, `project_id`, `run_id`, `created_at`, `created_by`, `origin`, `legacy`, `content_sha256`.

| Field | Type | Null | Description |
|---|---|---|---|
| `rule` | enum: select-v1, select-v1.1, deploy-each-legacy |  | select-v1 = legacy orchestrator.choose (tie-break on the legacy candidate id string); deploy-each-legacy = legacy --deploy-each (every AUTO_APPLY, fewest diff lines first); both legacy only. select-v1.1 = choose() with tie-break on ordinal. New rules (P09/B5) are new versions. |
| `considered` | array<Considered> (>= 1) |  | All candidates with their decisions. |
| `chosen` | array<Uuid> |  | Chosen candidate(s). Kernel runs choose at most one (K16). |
| `note` | string (<= 300) |  | Rule text. |

Named sub-objects (same file): `Considered`.

Schema-enforced rules (JSON Schema `allOf` if/then):
- common envelope rules (origin/legacy/id version/created_by/source_revision)
- select-v1 and deploy-each-legacy only on legacy imports
- non-legacy => at most one chosen candidate (one release per run, K16)

Code-checked invariants (cross-field or cross-object; JSON Schema cannot express them):
- chosen = the AUTO_APPLY with the fewest diff_lines (tie: lowest ordinal), else the first ESCALATE in the same order, else none

### 4.13 GateResult

Schema: `contracts/v1/gate_result.schema.json`. Plane: runtime.

**Purpose.** One execution (or non-execution) of one gate on one subject. D1: PASS needs positive evidence, not only an exit code.

| Aspect | Contract |
|---|---|
| Identity / natural keys | UUIDv7; UNIQUE(run_id, subject.type, subject.candidate_id, gate_id, attempt) |
| Owns writes | worker (`run.baseline`, `candidate.validate`), insert-only; status from gate_verdict() only |
| Retention | run-scoped: `study` when the run purpose is study/study_ablation, else `operational` |

Envelope fields: `kind`, `schema_version`, `id`, `tenant_id`, `project_id`, `run_id`, `created_at`, `created_by`, `origin`, `legacy`, `source_revision`, `content_sha256`.

| Field | Type | Null | Description |
|---|---|---|---|
| `subject` | GateSubject |  | Candidate or baseline. |
| `gate_id` | GateId |  | Gate. |
| `gate_version` | integer [1..2] |  | 1 = legacy exit-code semantics; 2 = kernel positive-evidence semantics. |
| `gate_suite` | GateSuite |  | Gate suite (never pooled across suites). |
| `execution_mode` | enum: first_stop, run_all |  | From the gate plan (R-G13). |
| `attempt` | integer [1..2] |  | UNIQUE(run_id, subject, gate_id, attempt); decisions use the highest attempt. |
| `status` | GateStatus |  | Outcome, decided only by the kernel function gate_verdict() (S-G2). |
| `reason_code` | enum: ok, apply_failed, compile_failed, build_files_changed, tests_failed, required_test_failed, new_high_finding, required_test_missing, no_tests_executed, baseline_tests_missing, skipped_increase, report_missing, report_unparseable, scan_coverage_incomplete, rules_not_loaded, ruleset_mismatch, suppression_not_disabled, findings_missing, baseline_missing, scanner_error, tool_error, timeout, prerequisite_not_passed, inadmissible_candidate, gate_disabled, run_cancelled, legacy_unclassified |  | Machine reason. RQ3 separates candidate failures (fail), tool problems (error/timeout) and missing evidence (inconclusive); only fail is a safety catch. |
| `reason` | string (<= 1000) |  | Human reason. |
| `evidence_grade` | EvidenceGrade |  | positive (gs-2) or exit_code_only_legacy (imported). |
| `runner` | GateRunner | yes | null iff not_run (or legacy without runner facts). |
| `timing` | GateTiming | yes | null iff not_run. |
| `evidence` | ExecutionEvidence | yes | Execution evidence; required for pass. |
| `not_run_because` | NotRunBecause | yes | Non-null iff not_run. |
| `logs` | array<RuntimeArtifactRef> (<= 10) |  | Full logs (role gate_log), not tails. |

Named sub-objects (same file): `GateRunner`, `GateSubject`, `GateTiming`, `NotRunBecause`.

Schema-enforced rules (JSON Schema `allOf` if/then):
- common envelope rules (origin/legacy/id version/created_by/source_revision)
- pass (positive) => reason ok, exit code 0, not timed out, evidence present
- V0 pass => build evidence: apply and build exit 0, build files unchanged, >= 1 compiled file
- V1/V2 pass => test evidence: >= 1 report, executed >= 1, failed = errored = 0, required tests present and passed, executed-id inventory recorded (D1: -DskipTests can never pass)
- V1 pass => selector reproducers and >= 1 required test
- V2 pass => selector suite_minus_reproducers
- candidate V1 pass => baseline V1 of the same run was fail/tests_failed (the reproducer reproduces)
- candidate V2 pass => baseline V2 passed, every baseline-executed test executed, skipped not increased
- V3 pass => scan evidence: suppressions disabled, no scanner errors of any level, nothing skipped, full coverage, rules loaded, findings list present, only low-severity new findings (D4)
- not_run => no runner, timing or evidence; not_run_because set
- executed statuses => not_run_because null
- fail => a candidate-failure reason
- inconclusive => an evidence-missing reason
- timeout => reason timeout
- error => reason tool_error/scanner_error
- exit_code_only_legacy => legacy import, gate_version 1, gate suite gs-legacy-1
- positive => gate_version 2, gate suite gs-2
- non-legacy executed result => runner and start/finish timestamps recorded
- non-legacy => positive evidence grade

Code-checked invariants (cross-field or cross-object; JSON Schema cannot express them):
- baseline_comparison copies equal the pinned baseline GateResult; missing_ids_count computed from the two test_inventory artifacts
- V3 pass => ruleset_sha256 == RunContext config_bundle[scanner_rules].sha256
- runner.image_digest equals the RunContext runner image for its profile
- a fail/inconclusive is never relabelled pass by any later step (insert-only)
- baseline V3 is scanned once per run and reused for every candidate

### 4.14 DecisionInput

Schema: `contracts/v1/decision.schema.json#/$defs/DecisionInput`. Plane: runtime.

**Purpose.** Stored, immutable record of everything a decision policy may read (R-G4). Built only from validated, pinned objects (D3). Offline B0-B5 evaluations run on stored DecisionInputs without re-execution or labels. No candidate kind, label, fault id or file-name hint.

| Aspect | Contract |
|---|---|
| Identity / natural keys | UUIDv7; UNIQUE(candidate_id, contract) |
| Owns writes | worker (`run.decide`), insert-only |
| Retention | run-scoped: `study` when the run purpose is study/study_ablation, else `operational` |

Envelope fields: `kind`, `schema_version`, `id`, `tenant_id`, `project_id`, `run_id`, `created_at`, `created_by`, `origin`, `legacy`, `source_revision`, `content_sha256`.

| Field | Type | Null | Description |
|---|---|---|---|
| `contract` | InputContract |  | din-0 legacy / din-1 kernel. |
| `candidate` | PinnedRef |  | PatchCandidate. |
| `source_manifest_sha256` | Sha256 | yes | Tree (null only in din-0). |
| `gates` | DinGates |  | Gate inputs. |
| `v3_new_findings` | array<DinFinding> | yes | null = V3 produced no findings list. |
| `diagnosis` | DinDiagnosis |  | Diagnosis inputs. |
| `patch` | DinPatch |  | Patch inputs. |
| `config` | DinConfig |  | Policy parameters. |

Named sub-objects (same file): `DinConfig`, `DinDiagnosis`, `DinFinding`, `DinGates`, `DinPatch`.

Schema-enforced rules (JSON Schema `allOf` if/then):
- common envelope rules (origin/legacy/id version/created_by/source_revision)
- din-1 => non-legacy, pinned gate results and diagnosis, resolved file, admission checked, manifest set
- din-0 => legacy import, unchecked file string, no gate inconclusive

Code-checked invariants (cross-field or cross-object; JSON Schema cannot express them):
- every pinned ref resolves and its content_sha256 matches (else integrity_violation)
- diagnosed_file.path is in the RunContext SourceManifest with class production and the same sha256
- UNIQUE(candidate_id, contract)

### 4.15 Decision

Schema: `contracts/v1/decision.schema.json`. Plane: runtime.

**Purpose.** Pure-function result policy(DecisionInput) for one candidate; the single acting decision (R-G4). AUTO_APPLY is a decision, not a deployment authorisation: the environment release_mode decides whether an Approval is still needed.

| Aspect | Contract |
|---|---|
| Identity / natural keys | UUIDv7; UNIQUE(candidate_id) (acting only) |
| Owns writes | worker (`run.decide`), insert-only |
| Retention | run-scoped: `study` when the run purpose is study/study_ablation, else `operational` |

Envelope fields: `kind`, `schema_version`, `id`, `tenant_id`, `project_id`, `run_id`, `created_at`, `created_by`, `origin`, `legacy`, `source_revision`, `content_sha256`.

| Field | Type | Null | Description |
|---|---|---|---|
| `candidate_id` | Uuid |  | Candidate. |
| `decision_input_id` | Uuid |  | Stored DecisionInput. |
| `decision_input_sha256` | Sha256 |  | Its content_sha256. Approvals bind to it. |
| `policy` | PolicyRef |  | Acting policy and condition. |
| `basis` | DecisionBasis |  | Copied input facts. |
| `tier` | Tier |  | Rule-based tier, not a probability. |
| `decision` | DecisionValue |  | Decision. |
| `reasons` | array<DecisionReason> (>= 1) |  | Reasons (decide-v1 sentences kept as text). |
| `acting` | const true |  | Decision rows are acting-only. Offline B0-B5 evaluations are rows inside analysis snapshots, never Decision rows. |

Named sub-objects (same file): `DecisionBasis`, `DecisionReason`.

Schema-enforced rules (JSON Schema `allOf` if/then):
- common envelope rules (origin/legacy/id version/created_by/source_revision)
- REJECT => tier high
- ESCALATE => tier medium
- AUTO_APPLY => tier low
- acting policies are B3, B4 or B5 only
- inadmissible candidate => REJECT
- B3: any of V0-V3 not pass, or a new high finding => REJECT (decide-v1 unchanged)
- AUTO_APPLY => V0-V3 pass and zero new findings
- AUTO_APPLY (non-legacy) => admissible, manifest-resolved diagnosed file, only that file, no sensitive path, within the size limit, samples do not disagree (D3)
- legacy => din-0 / gs-legacy-1; non-legacy => din-1 / gs-2

Code-checked invariants (cross-field or cross-object; JSON Schema cannot express them):
- recomputing policy(DecisionInput) reproduces tier, decision and reasons exactly (integrity alarm otherwise); opt-in real-data test: decide-v1 over runs/*/*/decision.json gives 240/240
- basis equals the facts derived from the pinned DecisionInput
- UNIQUE(candidate_id) for acting decisions
- policy equals RunContext.policy

### 4.16 PolicyVersion

Schema: `contracts/v1/decision.schema.json#/$defs/PolicyVersion`. Plane: runtime.

**Purpose.** Registered decision policy version (CAS on status only; semantics/config immutable once frozen).

| Aspect | Contract |
|---|---|
| Identity / natural keys | UUIDv7; UNIQUE(policy_label) |
| Owns writes | admin registers/freezes; evaluator registers B4/B5 as offline_only; status changes by admin only |
| Retention | `permanent` |

Envelope fields: `kind`, `schema_version`, `id`, `tenant_id`, `project_id`, `created_at`, `created_by`, `origin`, `legacy`, `version`, `updated_at`.

| Field | Type | Null | Description |
|---|---|---|---|
| `policy_id` | PolicyId |  | Family. B0-B3 semantics are frozen forever. |
| `policy_label` | PolicyLabel |  | Unique label. |
| `implementation` | string (<= 40) |  | e.g. decide-v1, policy-b1-v1. |
| `input_contracts` | array<InputContract> (>= 1) |  | Contracts it can read. |
| `config_sha256` | Sha256 | yes | Parameter bytes hash (decide-v1: max_diff_lines + sensitive_paths). |
| `code_sha256` | Sha256 | yes | Implementation code hash. |
| `status` | enum: draft, frozen, active_runtime, offline_only, retired |  | B0-B2 are offline_only comparators; B4/B5 start offline_only. |
| `semantics` | string (<= 2000) |  | Normative rule text. |
| `frozen_at` | Timestamp | yes | Freeze time. |
| `frozen_by` | UserPrincipal | yes | Human who froze it. |
| `runtime_signoff` | object | yes | Required for B4/B5 active_runtime. |

Schema-enforced rules (JSON Schema `allOf` if/then):
- common envelope rules (origin/legacy/id version/created_by/source_revision)
- B0-B2 never act at runtime
- frozen/active/offline/retired => frozen_at and frozen_by set
- B4/B5 active_runtime => runtime_signoff set

Code-checked invariants (cross-field or cross-object; JSON Schema cannot express them):
- at most one active_runtime policy per project
- UNIQUE(policy_label)

### 4.17 Approval

Schema: `contracts/v1/approval.schema.json`. Plane: runtime.

**Purpose.** Human approval request and verdict bound to exact content (D7). One reviewer in v1.

| Aspect | Contract |
|---|---|
| Identity / natural keys | UUIDv7; partial UNIQUE(decision_id) WHERE status IN (PENDING, APPROVED); UNIQUE(consumed_by_release_id) |
| Owns writes | worker creates (A1); API verdicts (A2, A3, A7); reaper expiry/staleness (A4-A6); release worker consume/invalidate (A8, A9) |
| Retention | run-scoped: `study` when the run purpose is study/study_ablation, else `operational` |

Envelope fields: `kind`, `schema_version`, `id`, `tenant_id`, `project_id`, `run_id`, `created_at`, `created_by`, `origin`, `legacy`, `source_revision`, `version`, `updated_at`.

| Field | Type | Null | Description |
|---|---|---|---|
| `candidate_id` | Uuid |  | Candidate. |
| `decision_id` | Uuid |  | Decision. |
| `request_reason` | enum: escalate_decision, release_mode_requires_approval |  | ESCALATE, or AUTO_APPLY under release_mode approval_required. |
| `binding` | ApprovalBinding |  | Binding. |
| `binding_sha256` | Sha256 |  | sha256(canonical_json_v1(binding)); shown in the UI and echoed by the client. |
| `status` | enum: PENDING, APPROVED, REJECTED, EXPIRED, INVALIDATED, CONSUMED |  | Lifecycle (state_machines.json approval). |
| `run_requested_by` | Principal |  | Copied from Run for separation of duties. |
| `requested_at` | Timestamp |  | Requested. |
| `expires_at` | Timestamp |  | requested_at + approval_ttl_s. |
| `decided_at` | Timestamp | yes | Verdict time. |
| `reviewer` | Reviewer | yes | Non-null iff an authenticated human decided. |
| `binding_sha256_seen` | Sha256 | yes | Hash the reviewer's client displayed and echoed. |
| `comment` | string (<= 2000) | yes | Reviewer comment (plain text). |
| `invalidated_reason` | enum: candidate_changed, policy_changed, source_changed, baseline_changed, build_input_changed, run_cancelled, spec_changed, environment_quarantined | yes | Why invalidated. |
| `consumed_at` | Timestamp | yes | Consumption time. |
| `consumed_by_release_id` | Uuid | yes | Single use (UNIQUE). |

Named sub-objects (same file): `ApprovalBinding`, `Reviewer`.

Schema-enforced rules (JSON Schema `allOf` if/then):
- common envelope rules (origin/legacy/id version/created_by/source_revision)
- non-legacy decided statuses => authenticated reviewer, decided_at and echoed binding hash
- PENDING => no reviewer or verdict yet
- CONSUMED <=> consumed_at and consumed_by_release_id set
- INVALIDATED <=> invalidated_reason set
- non-legacy => full binding (context, manifest, build inputs, policy version, nonce)
- legacy => flagged approval_unauthenticated and no reviewer

Code-checked invariants (cross-field or cross-object; JSON Schema cannot express them):
- reviewer.principal != run_requested_by (separation of duties)
- binding_sha256 == sha256(canonical_json_v1(binding)) and binding_sha256_seen == binding_sha256
- decided_at - reviewer.authn.auth_time <= auth_freshness_s; decided_at < expires_at
- APPROVED -> CONSUMED at most once: UPDATE ... WHERE status='APPROVED' AND expires_at > now()
- partial UNIQUE(decision_id) WHERE status IN (PENDING, APPROVED)

### 4.18 Release

Schema: `contracts/v1/release.schema.json`. Plane: runtime.

**Purpose.** One release attempt of one candidate to one environment, including all compensation (D8). Terminal states distinguish verified outcomes (PROMOTED, ROLLED_BACK) from ABORTED (no candidate traffic ever) and UNVERIFIED (quarantines the environment).

| Aspect | Contract |
|---|---|
| Identity / natural keys | UUIDv7; UNIQUE(candidate_id, environment_id); partial UNIQUE(environment_id) WHERE non-terminal; one per run (K16) |
| Owns writes | release worker holding the environment lease, only |
| Retention | run-scoped: `study` when the run purpose is study/study_ablation, else `operational` (never shorter than the environment's audit history) |

Envelope fields: `kind`, `schema_version`, `id`, `tenant_id`, `project_id`, `run_id`, `created_at`, `created_by`, `origin`, `legacy`, `source_revision`, `version`, `updated_at`.

| Field | Type | Null | Description |
|---|---|---|---|
| `candidate_id` | Uuid |  | Candidate. |
| `decision_id` | Uuid |  | Decision. |
| `approval_id` | Uuid | yes | Consumed approval (basis approved). |
| `environment_id` | Uuid |  | Environment. |
| `basis` | enum: auto_apply, approved |  | Authorisation basis. |
| `release_mode` | enum: approval_required, auto_apply_lab |  | Environment release_mode snapshot; disabled and pr_only cannot create a Release (S-G6). |
| `recheck` | ReleaseRecheck | yes | Preflight recheck (null only while PLANNED). |
| `lease` | LeaseRef | yes | Fencing (null only on legacy releases, which had no lease). |
| `baseline` | BaselineRef |  | Rollback target. |
| `candidate_build` | CandidateBuild |  | Build. |
| `status` | enum: PLANNED, BUILDING, SMOKE_TESTING, CANARY, CUTTING_OVER, MONITORING, PROMOTING, ROLLING_BACK, RECONCILING, PROMOTED, ROLLED_BACK, ABORTED, UNVERIFIED |  | State (state_machines.json release). |
| `reconciled_from` | enum: PLANNED, BUILDING, SMOKE_TESTING, CANARY, CUTTING_OVER, MONITORING, PROMOTING, ROLLING_BACK | yes | State in which a new lease holder found the release. |
| `canary_steps_done` | integer [0..] | yes | null when no canary. |
| `cutover_intent_at` | Timestamp | yes | Committed with Event release.cutover_intent BEFORE the first route/container switch (S-G4). Reconciliation is keyed on it. |
| `cutover_at` | Timestamp | yes | First time candidate traffic was observed served. |
| `health_window` | HealthWindow | yes | Window. |
| `verification` | Verification | yes | Promotion verification. |
| `rollback` | RollbackRecord | yes | Compensation. |
| `failure` | ReleaseFailure | yes | Failure. |
| `recovery_ms` | DurationMs | yes | Breach -> verified healthy baseline. |
| `abort_requested_at` | Timestamp | yes | Kill switch / operator abort request. |
| `finished_at` | Timestamp | yes | Terminal time. |

Named sub-objects (same file): `BaselineRef`, `CandidateBuild`, `HealthWindow`, `LeaseRef`, `ReleaseFailure`, `ReleaseRecheck`, `RollbackRecord`, `Verification`.

Schema-enforced rules (JSON Schema `allOf` if/then):
- common envelope rules (origin/legacy/id version/created_by/source_revision)
- basis approved => approval_id set
- basis auto_apply => no approval and release_mode auto_apply_lab
- pre-cutover states and ABORTED => no cutover intent, no cutover
- non-legacy post-cutover states, PROMOTED and ROLLED_BACK => cutover intent recorded (legacy releases predate the intent marker)
- MONITORING/PROMOTING/PROMOTED => cutover observed and candidate image digest known
- CANARY/CUTTING_OVER => candidate image digest known
- PROMOTED => health window passed and verified promotion
- ROLLED_BACK => verified rollback
- ROLLING_BACK => rollback record present
- ABORTED => pre-cutover failure code
- UNVERIFIED => unverified failure code
- terminal => finished_at set; active => finished_at null
- RECONCILING <=> reconciled_from set
- non-legacy past PLANNED => recheck recorded
- non-legacy BUILDING onwards (except ABORTED/UNVERIFIED) => recheck ok (nothing mutates without a passing preflight)
- non-legacy => lease, digest baseline, isolated adapter-template build with build-input hash

Code-checked invariants (cross-field or cross-object; JSON Schema cannot express them):
- PROMOTED => verification.expected_digest == candidate_build.image_digest; Environment.current updated in the same transaction
- ROLLED_BACK => rollback.target_digest == baseline.image_digest == rollback.verification.running_digest
- UNVERIFIED => Environment.quarantined set in the same transaction
- candidate_build.build_input_sha256 == ApprovalBinding.build_input_sha256 (basis approved)
- every write is fenced: UPDATE ... WHERE version AND status AND the environment lease token is current
- partial UNIQUE(environment_id) WHERE status non-terminal; UNIQUE(candidate_id, environment_id); one Release per run (K16)

### 4.19 Job

Schema: `contracts/v1/job.schema.json`. Plane: runtime.

**Purpose.** Durable unit of work. Execution is at-least-once; effects are exactly-once only where a unique key plus the fencing token enforce it (D9, D10).

| Aspect | Contract |
|---|---|
| Identity / natural keys | UUIDv7; UNIQUE(tenant_id, job_kind, idempotency_key) |
| Owns writes | creators per J1a-J1d; lease holder; reaper; API cancel (QUEUED only) |
| Retention | `operational` (30 days after terminal is enough; Events keep the audit trail) |

Envelope fields: `kind`, `schema_version`, `id`, `tenant_id`, `project_id`, `run_id`, `created_at`, `created_by`, `origin`, `legacy`, `version`, `updated_at`.

| Field | Type | Null | Description |
|---|---|---|---|
| `job_kind` | enum: run.prepare, run.baseline, run.diagnose, run.draft, candidate.validate, run.decide, release.execute, maintenance.reap |  | Work type. |
| `payload` | JobPayload |  | References. |
| `idempotency_key` | string (<= 200) |  | UNIQUE(tenant_id, job_kind, idempotency_key). |
| `model_egress` | boolean |  | Model egress allowed for this job (S-G11): only run.diagnose and run.draft. |
| `status` | enum: QUEUED, RUNNING, SUCCEEDED, FAILED, DEAD, CANCELLED |  | State. |
| `priority` | integer [0..9] |  | Higher first. |
| `not_before` | Timestamp |  | Backoff. |
| `attempts` | integer [0..] |  | Claims so far. |
| `max_attempts` | integer [1..10] |  | Bound. |
| `lease` | JobLease | yes | Non-null iff RUNNING. |
| `cancel_requested` | boolean |  | Set by the API; observed at checkpoints. |
| `last_error` | JobError | yes | Last error. |
| `enqueued_at` | Timestamp |  | Enqueued. |
| `first_started_at` | Timestamp | yes | First claim. |
| `finished_at` | Timestamp | yes | Terminal. |

Named sub-objects (same file): `JobError`, `JobLease`, `JobPayload`.

Schema-enforced rules (JSON Schema `allOf` if/then):
- common envelope rules (origin/legacy/id version/created_by/source_revision)
- RUNNING => lease set
- not RUNNING => no lease
- FAILED/DEAD => last_error and finished_at set
- SUCCEEDED/CANCELLED => finished_at set
- QUEUED/RUNNING => finished_at null
- model egress only for run.diagnose and run.draft

Code-checked invariants (cross-field or cross-object; JSON Schema cannot express them):
- attempts <= max_attempts
- a release.execute retry never re-runs blind: it starts the Release in RECONCILING
- every job-scoped write transaction first runs SELECT ... FOR UPDATE on (id, status RUNNING, lease token); 0 rows => rollback and stop (self-fence)

### 4.20 EnvironmentLease

Schema: `contracts/v1/job.schema.json#/$defs/EnvironmentLease`. Plane: runtime.

**Purpose.** Exclusive right to mutate one environment (D6, D9). Takeover only after expiry, always with a higher token.

| Aspect | Contract |
|---|---|
| Identity / natural keys | one row per environment (PK environment_id); token from fencing_seq |
| Owns writes | release worker (acquire/renew); next holder takes over only after expiry |
| Retention | `operational` (current row only) |

Envelope fields: `kind`, `schema_version`, `id`, `tenant_id`, `project_id`, `created_at`, `created_by`, `origin`, `legacy`, `version`, `updated_at`.

| Field | Type | Null | Description |
|---|---|---|---|
| `environment_id` | Uuid |  | Primary key: one lease row per environment (the lock per target environment). |
| `holder_job_id` | Uuid |  | Holding release.execute job. |
| `holder_worker` | string (<= 120) |  | Worker instance. |
| `token` | integer [1..] |  | Strictly increasing fencing token (shared sequence fencing_seq). |
| `acquired_at` | Timestamp |  | Acquired. |
| `renewed_at` | Timestamp |  | Renewed. |
| `expires_at` | Timestamp |  | Expiry. |

Schema-enforced rules (JSON Schema `allOf` if/then):
- common envelope rules (origin/legacy/id version/created_by/source_revision)

Code-checked invariants (cross-field or cross-object; JSON Schema cannot express them):
- acquire in the same transaction that locks the Environment row and checks quarantine/kill switch
- Docker objects carry label io.autoimmune.lease_token; lower tokens are stale

### 4.21 Event

Schema: `contracts/v1/event.schema.json`. Plane: runtime.

**Purpose.** Append-only audit/outbox record written in the same transaction as the state change it describes.

| Aspect | Contract |
|---|---|
| Identity / natural keys | UUIDv7; UNIQUE(stream.type, stream.id, stream_seq) |
| Owns writes | whoever performs the change, in the same transaction (outbox); insert-only |
| Retention | follows its stream (run-scoped / `permanent` for environment, project, tenant streams); `security` events `permanent` |

Envelope fields: `kind`, `schema_version`, `id`, `tenant_id`, `project_id`, `run_id`, `created_at`, `created_by`, `origin`, `legacy`, `content_sha256`.

| Field | Type | Null | Description |
|---|---|---|---|
| `stream` | EventStream |  | Stream. |
| `stream_seq` | integer [1..] |  | Gapless per stream, assigned under the stream-head row lock. SSE id = <stream type>:<stream id>:<seq>. |
| `event_type` | enum: run.requested, run.state_changed, run.cancel_requested, run.stalled, context.frozen, baseline.recorded, provider.call_recorded, diagnosis.recorded, candidate.recorded, gate.completed, decision.recorded, selection.recorded, approval.requested, approval.decided, approval.expired, approval.invalidated, approval.consumed, release.state_changed, release.cutover_intent, release.effect_applied, release.verification_recorded, job.claimed, job.state_changed, job.lease_lost, lease.acquired, lease.released, lease.stale_write_rejected, environment.kill_switch_changed, environment.quarantined, environment.reconciled, incident.opened, incident.deduplicated, incident.state_changed, integrity.violation, artifact.integrity_failed, approval.binding_mismatch, snapshot.sealed, snapshot.withdrawn |  | Type. |
| `category` | enum: state, audit, security |  | Category. |
| `occurred_at` | Timestamp |  | When it happened (DB clock). |
| `actor` | Principal |  | Who caused it. |
| `causation_id` | Uuid | yes | Job id, API request id or causing event. |
| `correlation_id` | string (<= 64) | yes | Trace id (OpenTelemetry, P07). |
| `idempotency_key` | string (<= 200) | yes | UNIQUE(stream, idempotency_key) when set. |
| `lease_token` | integer [1..] | yes | Fencing token in force, if any. |
| `subject` | EventSubject | yes | Subject object. |
| `data` | EventData |  | Payload. |
| `visibility` | enum: private, project_members |  | Public visibility exists only via ResearchSnapshot. |

Named sub-objects (same file): `EventData`, `EventStream`, `EventSubject`.

Schema-enforced rules (JSON Schema `allOf` if/then):
- common envelope rules (origin/legacy/id version/created_by/source_revision)
- release.cutover_intent => lease token and both digests recorded (S-G4)
- security event types => category security
- run stream => run_id set

Code-checked invariants (cross-field or cross-object; JSON Schema cannot express them):
- UNIQUE(stream.type, stream.id, stream_seq)
- runtime DB roles have INSERT + SELECT only; a trigger rejects UPDATE/DELETE
- stream_seq == previous EventStreamHead.last_seq + 1 in the same transaction

### 4.22 EventStreamHead

Schema: `contracts/v1/event.schema.json#/$defs/EventStreamHead`. Plane: runtime.

**Purpose.** Stream-head row (S-G10). UPDATE event_streams SET last_seq = last_seq + 1 ... RETURNING last_seq inside the writing transaction gives a gapless, commit-ordered stream_seq for every stream type.

| Aspect | Contract |
|---|---|
| Identity / natural keys | PK (stream.type, stream.id) |
| Owns writes | the writer of each Event (row lock gives the gapless sequence) |
| Retention | `permanent` |

Envelope fields: `kind`, `schema_version`, `tenant_id`, `updated_at`.

| Field | Type | Null | Description |
|---|---|---|---|
| `stream` | EventStream |  | Stream (primary key: type + id). |
| `last_seq` | integer [0..] |  | Last assigned stream_seq. |

Named sub-objects (same file): `EventStream`.

### 4.23 ResearchSnapshot

Schema: `contracts/v1/research_snapshot.schema.json`. Plane: research.

**Purpose.** Immutable, digest-addressed research output; the only source of research numbers in the UI (D11). The static snapshot file stays as the UI fallback and is itself a publication snapshot.

| Aspect | Contract |
|---|---|
| Identity / natural keys | UUIDv7; snapshot_sha256; (label, sealed_at) |
| Owns writes | offline evaluator; inserted sealed; never updated |
| Retention | `permanent` |

Envelope fields: `kind`, `schema_version`, `id`, `tenant_id`, `project_id`, `created_at`, `created_by`, `origin`, `legacy`, `content_sha256`.

| Field | Type | Null | Description |
|---|---|---|---|
| `layer` | enum: dataset, analysis, publication |  | Snapshot DAG layer (R-G5). |
| `label` | string (<= 80) pattern |  | e.g. pilot-v1-legacy. |
| `study` | StudyRef |  | Study and protocol. |
| `parents` | array<SnapshotParent> |  | dataset: none; analysis: >= 1 dataset; publication: >= 1 analysis. |
| `supersedes` | SnapshotParent | yes | Earlier snapshot with the same label this one replaces. |
| `visibility` | enum: evaluator_only, team_private, public_ok |  | public_ok = publication with aggregate metrics and allowlisted text only. |
| `selection` | DatasetSelection | yes | dataset only. |
| `members_manifest` | ArtifactRef | yes | dataset: JSONL {kind, id, content_sha256} per member. |
| `exclusions_manifest` | ArtifactRef | yes | dataset: excluded records with reason and rule. |
| `inputs_sealed_at` | Timestamp | yes | dataset: input cut-off for the labels-after-inputs proof. |
| `label_set` | LabelSet | yes | dataset only; forces visibility evaluator_only. |
| `inputs` | array<SnapshotInput> |  | Sealed inputs. |
| `inputs_digest` | Sha256 |  | sha256(canonical_json(sorted [name, sha256])). |
| `generator` | Generator |  | Producer. |
| `outputs` | array<ArtifactRef> |  | Output artifacts. |
| `tables` | array<SnapshotTable> |  | Derived tables. |
| `metrics` | array<Metric> |  | Metrics; the UI renders publication metrics only. |
| `claims` | array<Claim> |  | Claims. |
| `sealed_at` | Timestamp |  | Seal time (rows are inserted sealed). |
| `sealed_by` | Principal |  | Sealer; confirmatory datasets and publications are sealed by a human. |
| `snapshot_sha256` | Sha256 |  | canonical_json(body without id, created_at, content_sha256, snapshot_sha256). |

Named sub-objects (same file): `Claim`, `DatasetSelection`, `Generator`, `LabelSet`, `Metric`, `SnapshotInput`, `SnapshotParent`, `SnapshotTable`, `StudyRef`.

Schema-enforced rules (JSON Schema `allOf` if/then):
- common envelope rules (origin/legacy/id version/created_by/source_revision)
- dataset => no parents, selection + members + exclusions + inputs_sealed_at, no metrics
- analysis/publication => >= 1 parent, no dataset fields
- label_set present => visibility evaluator_only
- public_ok => publication layer and no tables (aggregate metrics only)

Code-checked invariants (cross-field or cross-object; JSON Schema cannot express them):
- label_set.labels_frozen_at > inputs_sealed_at; every OracleLabel/Adjudication of the set has created_at > inputs_sealed_at; B4/B5 artifacts frozen before labels_frozen_at (labels-after-inputs)
- study datasets: every member run's research_tag matches the protocol pins unless a ProtocolDeviation covers it
- stale = an ancestor superseded/withdrawn or a newer sealed snapshot with the same label (API flag)
- public_ok never contains labels, diffs, logs, reviewer ids or hidden-test data

### 4.24 ProtocolVersion

Schema: `contracts/v1/research_snapshot.schema.json#/$defs/ProtocolVersion`. Plane: research.

**Purpose.** Immutable frozen study protocol (R-G3). protocol-v1 is registered as frozen at commit 6e1d2ac; protocol-v2 is P10's deliverable.

| Aspect | Contract |
|---|---|
| Identity / natural keys | UUIDv7; UNIQUE(protocol_id) |
| Owns writes | integration owner / P10 after human approval; insert-only |
| Retention | `permanent` |

Envelope fields: `kind`, `schema_version`, `id`, `tenant_id`, `project_id`, `created_at`, `created_by`, `origin`, `legacy`, `content_sha256`.

| Field | Type | Null | Description |
|---|---|---|---|
| `protocol_id` | string pattern |  | e.g. protocol-v1, protocol-v2. |
| `document` | ArtifactRef |  | Protocol document (role protocol_document). |
| `document_sha256` | Sha256 |  | == document.sha256. |
| `frozen_at` | Timestamp |  | Freeze time (before any confirmatory outcome is inspected). |
| `approved_by` | array<UserPrincipal> (>= 1) |  | Humans only. |
| `preregistration_ref` | string (<= 300) | yes | External preregistration, if any. |
| `policy_versions` | array<VersionPin> (>= 1) |  | Policy labels (B0-B3 unchanged; B4/B5 separate). |
| `gate_suites` | array<GateSuite> (>= 1) |  | Gate suites. |
| `prompt_sets` | array<VersionPin> |  | Prompt sets. |
| `model_pins` | array<VersionPin> |  | Model families/versions. |
| `cohort_function` | CohortFunction |  | Cohort function. |
| `unit_definitions` | VersionPin |  | Unit-of-analysis functions. |
| `split_manifest` | EvaluatorArtifactRef | yes | Development/confirmatory split (evaluator-only). |
| `analysis_plan` | ArtifactRef |  | Analysis plan. |
| `alpha` | number [0..0.5] | yes | Pre-specified alpha. |
| `cost_ratio_unsafe_to_review` | number [0..] | yes | Pre-specified cost ratio. |

Named sub-objects (same file): `EvaluatorArtifactRef`, `VersionPin`.

Schema-enforced rules (JSON Schema `allOf` if/then):
- common envelope rules (origin/legacy/id version/created_by/source_revision)

Code-checked invariants (cross-field or cross-object; JSON Schema cannot express them):
- document_sha256 == document.sha256
- insert-only once frozen

### 4.25 ProtocolDeviation

Schema: `contracts/v1/research_snapshot.schema.json#/$defs/ProtocolDeviation`. Plane: research.

**Purpose.** Immutable record of a protocol deviation (R-G3).

| Aspect | Contract |
|---|---|
| Identity / natural keys | UUIDv7 |
| Owns writes | evaluator, decided by a human; insert-only |
| Retention | `permanent` |

Envelope fields: `kind`, `schema_version`, `id`, `tenant_id`, `project_id`, `created_at`, `created_by`, `origin`, `legacy`, `content_sha256`.

| Field | Type | Null | Description |
|---|---|---|---|
| `protocol_id` | string pattern |  | Protocol. |
| `protocol_sha256` | Sha256 |  | Protocol document hash. |
| `detected_at` | Timestamp |  | When detected (recorded then, never retroactively removed). |
| `description` | string (<= 2000) |  | What deviated. |
| `affected_run_ids` | array<Uuid> |  | Runs. |
| `affected_snapshot_ids` | array<Uuid> |  | Snapshots. |
| `handling` | enum: include, exclude, sensitivity_only |  | Decided handling. |
| `decided_by` | UserPrincipal |  | Human. |
| `decided_at` | Timestamp |  | When. |

Schema-enforced rules (JSON Schema `allOf` if/then):
- common envelope rules (origin/legacy/id version/created_by/source_revision)

### 4.26 Shared types in `common.schema.json`

**ArtifactRef.** Reference to an immutable, content-addressed, write-once artifact. Bytes are never inlined (D10, D12).

| Field | Type | Null | Description |
|---|---|---|---|
| `sha256` | Sha256 |  | SHA-256 of the exact stored bytes; also the storage key. Verified on every read. |
| `size_bytes` | integer [0..] |  | Exact byte length. |
| `media_type` | string (<= 100) pattern |  | e.g. text/x-diff, application/xml. |
| `role` | ArtifactRole |  | What the bytes are. |
| `store` | enum: runtime, evaluator |  | Store holding the bytes (separate roots, volumes, DB schemas, roles). |
| `redaction` | Redaction |  | Redaction state. |
| `retention` | RetentionClass |  | Retention class. |

Schema-enforced rules (JSON Schema `allOf` if/then):
- an evaluator-only role must be stored in the evaluator store
- the evaluator store always has retention evaluator_restricted

**PinnedRef.** Reference to an insert-only object pinned by content hash.

| Field | Type | Null | Description |
|---|---|---|---|
| `id` | Uuid |  | Referenced object id. |
| `content_sha256` | Sha256 |  | That object's content_sha256 at the time of reference. Readers recompute it; a mismatch is RunFailure integrity_violation (never retried) plus a security Event (S-G9). |

**SourceRevision.** Immutable identity of the target source an object refers to.

| Field | Type | Null | Description |
|---|---|---|---|
| `commit` | GitCommit | yes | Pinned commit; null only for an operator-approved local_lab snapshot. |
| `source_manifest_sha256` | Sha256 |  | Digest of the SourceManifest file list: the tree identity. |

**DiagnosedFile.** A diagnosed file that exists in the RunContext SourceManifest under a production root (D3). The model's string is never used directly.

| Field | Type | Null | Description |
|---|---|---|---|
| `path` | RelPath |  | Path as listed in the RunContext SourceManifest. |
| `sha256` | Sha256 |  | Manifest digest of that file. |
| `path_class` | const "production" |  | Only a production-root file can be a diagnosed file. |

**PolicyRef.** Pinned decision policy and the experimental condition it is evaluated under (R-G4).

| Field | Type | Null | Description |
|---|---|---|---|
| `policy_version_id` | Uuid | yes | PolicyVersion row (null only on legacy imports). |
| `policy_id` | PolicyId |  | Policy family. |
| `policy_label` | PolicyLabel |  | Exact label. |
| `implementation` | string (<= 40) |  | e.g. decide-v1. |
| `config_sha256` | Sha256 | yes | Hash of the policy's parameter bytes (decide-v1: max_diff_lines + sensitive_paths). |
| `input_contract` | InputContract |  | DecisionInput contract the policy reads. |
| `gate_suite` | GateSuite |  | Gate suite whose results it reads. Report label: B<n>[policy_label, gate_suite, input_contract]. |

**LegacyOrigin.** Provenance of an imported legacy object. Such objects are inserted terminal, never transition, never reach prompts, decisions or releases, and live only in the evaluator/research store (S-G8).

| Field | Type | Null | Description |
|---|---|---|---|
| `source_file` | string (<= 200) |  | e.g. results/evidence.jsonl or runs/<id>/deploy.json. |
| `source_sha256` | Sha256 |  | SHA-256 of the whole source file at import time. |
| `line_no` | integer [1..] | yes | 1-based JSONL line, when the source is a JSONL file. |
| `line_sha256` | Sha256 | yes | SHA-256 of the exact line bytes (import idempotency key). |
| `evidence_schema_version` | enum: 1, 2 | yes | 1 = rows without schema_version/patch_sha256; 2 = S0 rows. A P01 schema-3 row is quarantined until this enum and the mapping are extended (new schema version). |
| `run_id` | string (<= 120) |  | Original string run id, e.g. f01-rule-scripted-20261111t174429z. |
| `candidate_id` | string (<= 120) | yes | Original candidate id (not unique across runs: audit F-05). |
| `original_timestamp` | string (<= 40) | yes | Timestamp exactly as written (offset form allowed). |
| `policy_version` | string (<= 60) | yes | decision.json policy_version, e.g. decide-v1+9c7da1ee. |
| `approval_source` | enum: human_cli, human_relayed, scripted_test | yes | Caller-declared, unauthenticated. Never counted as an authenticated approval. |
| `deploy_outcome` | string (<= 60) | yes | deploy.json outcome string exactly as recorded. |
| `new_findings_count` | integer [0..] | yes | Row new_findings.count (V3 only). |
| `new_findings_max_severity` | string (<= 20) | yes | Row new_findings.max_severity (V3 only). |
| `identity_quality` | enum: content_hash, run_scoped_id_only |  | content_hash when the diff hash is known (schema 2, or recomputed from candidate.diff). |
| `flags` | array<LegacyFlag> |  | Known limitations (R-G8). |

**BaselineComparison.** Comparison with the unpatched baseline, computed by the kernel function gate_verdict(), never by an adapter (S-G2).

| Field | Type | Null | Description |
|---|---|---|---|
| `baseline_gate_result` | PinnedRef |  | Baseline GateResult of the same run and gate (subject baseline). |
| `baseline_status` | GateStatus |  | Its status, copied. |
| `baseline_reason_code` | string (<= 60) |  | Its reason_code, copied. |
| `baseline_executed` | integer [0..] | yes | Tests executed on the baseline (test gates). |
| `baseline_skipped` | integer [0..] | yes | Tests skipped on the baseline (test gates). |
| `missing_ids_count` | integer [0..] | yes | V2: baseline executed ids NOT executed on the candidate (\|baseline.executed_ids minus candidate.executed_ids\|). |
| `skipped_increase` | integer [0..] | yes | V2: max(0, candidate skipped - baseline skipped). |


Code-checked invariants (cross-field or cross-object; JSON Schema cannot express them):
- copied fields equal the pinned baseline GateResult (content_sha256 recomputed)
- missing_ids_count is computed from the two test_inventory artifacts, not from counts

**BuildEvidence.** Positive execution evidence for V0.

| Field | Type | Null | Description |
|---|---|---|---|
| `type` | const "build" |  | Variant. |
| `command_id` | CommandId |  | Adapter command. |
| `apply_exit_code` | integer | yes | git apply in the fresh workspace. |
| `build_exit_code` | integer | yes | Build tool exit code. |
| `build_files_sha256` | Sha256 | yes | Hash over adapter-declared build files after patching. |
| `build_files_unchanged` | boolean | yes | Equal to the baseline hash (pom.xml, .mvn/**, ...). |
| `compiled_files` | integer [0..] | yes | Class/bytecode files produced in the fresh workspace. |
| `outputs` | array<RuntimeArtifactRef> |  | Build outputs. |

**TestEvidence.** Positive execution evidence for V1/V2 (D1).

| Field | Type | Null | Description |
|---|---|---|---|
| `type` | const "test" |  | Variant. |
| `command_id` | CommandId |  | Adapter command. |
| `selector` | enum: reproducers, suite_minus_reproducers |  | V1 runs only the reproducer tests; V2 runs the existing suite on a tree without them (fact 2). |
| `report_format` | const "junit-xml" |  | Format. |
| `reports` | array<RuntimeArtifactRef> |  | Report files (role test_report). |
| `counts` | TestCounts | yes | null if no parseable report. |
| `executed_ids_sha256` | Sha256 | yes | sha256 of the sorted, newline-joined executed test ids. |
| `executed_ids_ref` | RuntimeArtifactRef | yes | The executed-id inventory (role test_inventory). |
| `required_test_ids` | array<TestId> (<= 50) |  | V1: ids that must each be executed and pass. |
| `required_missing` | array<TestId> |  | Required ids absent from the reports. |
| `required_failed` | array<TestId> |  | Required ids that failed, errored or were skipped. |
| `baseline_comparison` | BaselineComparison | yes | Candidate subjects: comparison with the baseline. |

**ScanEvidence.** Positive execution evidence for V3 (D4).

| Field | Type | Null | Description |
|---|---|---|---|
| `type` | const "scan" |  | Variant. |
| `scanner` | const "semgrep" |  | v1 scanner. |
| `scanner_version` | string (<= 40) |  | e.g. 1.100.0. |
| `ruleset_sha256` | Sha256 |  | Must equal RunContext config_bundle[scanner_rules].sha256; mounted read-only. |
| `rules_loaded` | integer [0..] | yes | Rules the scanner reports as loaded. |
| `suppressions_disabled` | boolean |  | Run with --disable-nosem; a pass requires true (D4). |
| `files_expected` | integer [0..] |  | Manifest production files in scanned languages. |
| `files_scanned` | integer [0..] |  | Files the scanner reports as scanned. |
| `coverage_complete` | boolean |  | Kernel-computed: files_scanned == files_expected and every expected path scanned. |
| `files_skipped` | array<string (<= 512)> |  | Files skipped (any skip blocks a pass). |
| `changed_files_unscanned` | array<string (<= 512)> |  | Patched files the scanner did not scan. |
| `scanner_errors` | array<ScannerError> |  | Errors of ANY level. |
| `baseline_findings` | integer [0..] | yes | Findings on the baseline scan (scanned once per run). |
| `patched_findings` | integer [0..] | yes | Findings on the patched tree. |
| `new_findings` | array<Finding> | yes | New versus baseline; null = the scan produced no usable list. |


Code-checked invariants (cross-field or cross-object; JSON Schema cannot express them):
- coverage_complete == (files_scanned == files_expected and changed_files_unscanned == [])

Shared enums (exact values in the schema): `Origin`, `ProviderMode` (live, replay, scripted, rule), `DiagMode`, `PatchMode`, `DiagProducerKind`, `PatchProducerKind`, `LocalisationSource`, `Cohort` (cohort-v2), `CohortV1`, `GateId`, `GateStatus` (pass, fail, error, timeout, not_run, inconclusive), `LegacyGateStatus`, `GateSuite`, `InputContract`, `DecisionValue` (REJECT, ESCALATE, AUTO_APPLY), `Tier` (high, medium, low), `PolicyId`, `RunPurpose`, `ReleaseMode`, `EvidenceGrade`, `RetentionClass`, `Redaction`, `AdapterId`, `ArtifactRole`, `LegacyFlag`.

### 4.27 Evaluator catalogue (`research_snapshot.schema.json#/$defs/...`, plane evaluator)

These records exist only in the evaluator schema/store (DB role `ai_evaluator`; runtime roles have no `USAGE`). They are the only place where fault identity, scripted candidate kinds, labels and oracle localisation live (D12, D14). Owner: offline evaluator / benchmark harness / human reviewers. Retention: `evaluator_restricted`.

| Record | Purpose | Fields |
|---|---|---|
| BenchmarkCase | Fault/bug identity. Lives ONLY in the evaluator store (D14). | `case_label`, `source_kind`, `source_ref`, `license_spdx`, `split`, `cluster_id`, `injection`, `hidden_test_bundle`, `reference_fix`, `expected_symptom`, `oracle_localisation_file`, `contamination_notes` |
| StudyAttempt | Planned-versus-executed study matrix entry (P11). Failed calls are recorded, never silently regenerated. | `attempt_token`, `case_id`, `planned_no`, `model_family`, `call_index`, `status`, `reason` |
| BenchmarkExecution | Harness record of how a case was staged (replaces faulty_deploy.json). | `case_id`, `lab_revision_commit`, `injected_image_digest` |
| FixtureRecord | Where scripted candidate kinds live. | `fixture_sha256`, `case_id`, `candidate_kind`, `staged` |
| OracleLabel | Machine (oracle) label; distinct from human adjudication. | `patch_key`, `diff_sha256`, `label`, `oracle_version`, `hidden_tests_sha256`, `reasons`, `inputs_snapshot_sha256` |
| Adjudication | Independent human adjudication (P12). | `review_token`, `reviewer_pseudonym`, `rubric_version`, `verdict`, `notes`, `inputs_snapshot_sha256`, `frozen_at` |
| BlindMapping | Most restricted record: review token -> candidate. | `review_token`, `candidate_id` |
| DiagnosisScore | Evaluator-side localisation accuracy. | `diagnosis_id`, `sample_index`, `top1_hit`, `top3_hit`, `scored_against` |

## 5. D1-D14 traceability

| D | Contract mechanism | Where (schema rule / invariant) | Synthetic fixtures (scratch harness) |
|---|---|---|---|
| D1 | PASS needs positive evidence: V0 build evidence (apply+build exit 0, build files unchanged, >= 1 compiled file); V1/V2 JUnit reports, executed >= 1, failed = errored = 0, required tests present and passed, executed-id inventory; candidate V1 needs baseline V1 = fail/tests_failed; candidate V2 needs baseline V2 pass, no baseline test missing, no skipped increase. `inconclusive` status. Baseline gates before any model call (S-G1). | GateResult rules; `TestEvidence`, `BaselineComparison`; Run rule (baseline before DIAGNOSING); RunFailure baseline categories | 17 negatives |
| D2 | Adapter `default_protected` must contain the S-G3 list (build files, wrapper, Docker, tests, scanner ignores, test-classpath hooks, migrations, logging config, scripts, binaries); scope-v1 admission before execution; runtime candidates never `not_checked`; inadmissible => REJECT; re-admission at preflight (S-G5). | TargetAdapterManifest, PatchCandidate, Decision, ReleaseRecheck rules | 5 negatives |
| D3 | Decisions read a stored DecisionInput built from pinned objects; the diagnosed file is a `DiagnosedFile` from the SourceManifest (production class, digest); AUTO_APPLY requires a resolved file, only that file, admissible scope, all gates pass, zero findings. | Decision, DecisionInput, Diagnosis, Cause rules; purity invariant | 8 negatives |
| D4 | V3 pass requires `--disable-nosem`, no scanner error of any level, no skipped or unscanned changed file, complete coverage, rules loaded, a findings list, only low new findings; scanner config is a pinned config unit; `.semgrep*` protected. | GateResult V3 rule; ScanEvidence; adapter ScanSpec | 6 negatives |
| D5 | Kernel releases use `build-isolated`, network none, read-only seed cache, adapter template Dockerfile, `build_input_sha256`; images by digest only. | Release non-legacy rule; CandidateBuild; ImageDigest | 4 negatives |
| D6 | RunnerProfile consts (network none, no Docker socket, no secrets, no evaluator mounts); namespaced container names; `resource_namespace`; EnvironmentLease + fencing token on every Release write; Observation `foreign_image` breach. | RunContext, GateRunner, Release, EnvironmentLease, Observation | 4 negatives |
| D7 | Approval binds candidate (pinned), diff hash, decision (pinned), input hash, policy label/version, context, manifest, environment, baseline digest, build inputs and a nonce; reviewer is a user principal with role reviewer, authn oidc/local_password via web_ui/cli_authenticated, echoed binding hash; SoD and freshness in code; single use. | Approval rules + invariants; approval machine | 8 negatives |
| D8 | Release machine with verified terminals; PROMOTED/ROLLED_BACK need verified Verification; ABORTED only without cutover intent; `cutover_intent_at` before any effect (S-G4); UNVERIFIED with unverified codes and quarantine; reconcile keyed on the intent; missing telemetry never ok. | Release rules; release machine; Observation rules | 11 negatives |
| D9 | Durable Run/Job state, RUNNING iff lease, reaper (J9/J10, R20, R24), RECONCILING for release retries, stall detection. | Job, Run rules; run/job/release machines | 5 negatives |
| D10 | UUIDv7/UUIDv5 by origin, ms timestamps, natural unique keys, Idempotency-Key, content hashes, insert-only kinds, write-once artifacts. | Envelope rules; invariants | 4 negatives |
| D11 | ResearchSnapshot layers with parents, sealed, digest-addressed; Metric value only when available, rates need a denominator >= 1, cohort-v2 never pools replay, descriptive_all without policy; datasets exclude synthetic fixtures and engineering runs. | Metric, ResearchSnapshot, DatasetSelection rules | 8 negatives |
| D12 | RuntimeArtifactRef (runtime store, no evaluator roles); evaluator-only roles forced into the evaluator store; labelled datasets evaluator_only; evaluator catalogue separate. | ArtifactRef rules; ResearchSnapshot rule | 3 negatives |
| D13 | RunContext `config_bundle` has exactly the 11 behaviour-affecting units (project_spec, adapter_manifest, decision_policy, gate_plan, scanner_rules, probes, detector, prompts, provider, release_policy, runner_profiles) with byte hashes; engine code hash covers normalizer and selection code. | RunContext (minItems = maxItems = 11, unit enum) | 2 negatives |
| D14 | Closed objects + ban-list scan; probes project-level with URL paths only; rule diagnoses never `oracle_legacy` at runtime; LlmCall `prompt_leak_check`; evaluator facts only in the evaluator catalogue; scripted candidates carry only a content hash. | all runtime kinds; Diagnosis, LlmCall | 5 negatives + ban-list scan |

## 6. Graft traceability (judgement section 4)

**K16 (kernel decision, defined here):** at most one Release per Run. A kernel run selects at most one candidate (`CandidateSelection.chosen` has at most one item) and releases it at most once; UNIQUE(run_id) on non-legacy Releases enforces it (reference check `natural_keys_unique`). Legacy `--deploy-each` runs are imported as legacy and are exempt.

| Graft | Where it is in the contracts |
|---|---|
| S-G1 baseline gates first | Run state VALIDATING_BASELINE; `Run.baseline`; GateSubject baseline; RunFailure no_reproducer / non_reproducing_reproducer / baseline_suite_failing / baseline_scan_inconclusive; GatePlanItem.selector; invariant: zero LlmCall rows |
| S-G2 gate_verdict() | BaselineComparison (kernel-computed) + `executed_ids_sha256`/`executed_ids_ref` (role test_inventory); V1/V2 pass rules |
| S-G3 protected test-classpath hooks | TargetAdapterManifest `default_protected` contains-rules (java-maven, python-pytest) |
| S-G4 intent before cutover | `Release.cutover_intent_at`; Event `release.cutover_intent` rule; L5/L6; reconcile L16-L19 |
| S-G5 re-admission at preflight | `ReleaseRecheck.admission_ok`; failure `admission_recheck_failed` |
| S-G6 release mode | `ReleaseMode`; Environment rules; ReleaseConfig; Release `release_mode`/basis rules |
| S-G7 build-input binding | `ApprovalBinding.build_input_sha256`, `CandidateBuild.build_input_sha256`, `cache`, `dockerfile_source`; `ReleaseRecheck.build_input_ok` |
| S-G8 legacy destination | `origin` + Envelope rules; `EvidenceGrade` exit_code_only_legacy; legacy approvals flagged approval_unauthenticated |
| S-G9 pinned references | `content_sha256` on insert-only kinds; `PinnedRef`; RunFailure integrity_violation; Event integrity.violation (category security) |
| S-G10 stream heads | `EventStreamHead`; `Event.stream_seq`; SSE id `<type>:<id>:<seq>`; happy-path sequence in 03 section 8.8 |
| S-G11 access matrix | Job `model_egress` rule; RunnerProfile consts; 03 section 8.9 |
| S-G12 verdict authentication | `Authn.method` oidc/local_password, `channel`, `auth_time` + `ReleasePolicy.auth_freshness_s` |
| R-G1 cohort-v2 | `producer_kind` on Diagnosis/CandidateOrigin, `localisation_source`, `Cohort`, `CohortV1`, Metric cohort rules |
| R-G2 LLM attempt budget | LlmCall `attempt_no` (<= 3), key without job attempt, `lost_in_flight`, replay links, `counts_as_live_attempt`; `max_calls_per_run` <= 18 |
| R-G3 protocol binding | ProtocolVersion, ProtocolDeviation, `RunContext.research_tag` (required for study) |
| R-G4 DecisionInput record | DecisionInput din-0/din-1; Decision `decision_input_id/_sha256`, `acting`, PolicyRef `input_contract` + `gate_suite` |
| R-G5 snapshot layering | ResearchSnapshot `layer`, `parents`, dataset fields, `label_set` |
| R-G6 evaluator catalogue + OpaqueToken | section 4.27; `OpaqueToken` |
| R-G7 (SHOULD) valve rules | CapabilityCheck `evaluator_paths_absent`; LlmCall `prompt_leak_check`; neutral TestId names (description) |
| R-G8 (SHOULD) legacy flags | `LegacyFlag` / `LegacyOrigin.flags` |
| R-G9 (SHOULD) purposes and origin | `RunPurpose` contract_test; `Origin`; DatasetSelection |
| R-G10 (SHOULD) D6 detection | `ObservationTarget.expected_image_digest`, Breach `foreign_image` |
| R-G11 (SHOULD) selection record | CandidateSelection select-v1 / select-v1.1 / deploy-each-legacy |
| R-G12 (SHOULD) P15 measurements | GateTiming `queue_ms`, `cpu_ms`, `max_rss_bytes`, `cache_state`, `abandoned`; `RunContext.environment_fingerprint`; `GateSuite` |
| R-G13 (SHOULD) ablation | `GatePlanItem.execution_mode`; RunContext rule; purpose study_ablation never acts |

Removed per judgement section 5: per-stream hash chains, `project_seq`, deploy-each selection mode at runtime, platform kill switch and 2-approver support (one reviewer in v1), legacy rows in runtime tables, `api_token` verdicts, LlmCall key with job attempt, count-only V2 rule, pooled `llm` cohort for protocol-v2, per-run `event_seq`, non-acting Decision rows, global SSE cursor, extra Release/Run/Job states, `Measured<T>`, hash-bit UUIDv7 legacy ids, `operator` store, a separate CapabilityVerification kind, and B0 as a runtime policy.

## 7. Legacy evidence mapping (`results/evidence.jsonl` schema 1 and 2 -> kernel entities)

Principles: raw history is immutable and is only read. Imported objects get `origin = legacy_import`, deterministic UUIDv5 ids (`legacy_id(type, legacy keys...)`, keyed by `(run_id, candidate_id)` because candidate ids collide across runs), a `LegacyOrigin` block with flags, and are inserted terminal **into the evaluator/research store only** (S-G8). They never reach prompts, decisions or releases, and no evidence is upgraded (`exit_code_only_legacy`, `not_checked`, `unchecked`, unauthenticated approvals stay as such). Import idempotency: `line_sha256` unique; the same `(run_id, candidate_id)` with different bytes is quarantined and reported, never applied; a row that fails the schema after mapping is quarantined with the validation path.

| Legacy field (row) | Kernel target | Rule |
|---|---|---|
| `run_id` | Run (`legacy_id('run', run_id)`), `display_label`, `legacy.run_id` | one Run per distinct run id; `purpose = study`; `request = null`; status/outcome per the table below |
| `fault_id` | evaluator BenchmarkCase (`case_label`) + BenchmarkExecution(case, run) | never runtime (D14) |
| `candidate_id` | PatchCandidate (`legacy_id('cand', run_id, candidate_id)`), `legacy.candidate_id` | identity is run-scoped (audit F-05) |
| `candidate_kind` | evaluator FixtureRecord (`fixture_sha256` = scripted diff hash) | label-like (D14) |
| `diag_mode` | Diagnosis `provider_mode` + `producer_kind` (rule->rule_engine, live->llm_live, replay->llm_replay) | from `runs/<id>/diagnosis.json` where present |
| `patch_mode` | PatchCandidate `producer.provider_mode` + `producer_kind` (scripted->scripted_fixture) | a `rule` patch mode, if any row has it, is quarantined (rule never drafts) |
| `oracle_localisation` | Diagnosis `localisation_source = oracle_legacy` (true) else stack_trace/none; flag `oracle_localised_diagnosis`; Decision flag `oracle_assisted_decision` where the decision used it | evaluator copy of the boolean |
| `v0`..`v3` `{status, seconds}` | 4 GateResults: `gate_version 1`, `gate_suite gs-legacy-1`, `evidence_grade exit_code_only_legacy`, status verbatim, `reason_code` ok/legacy_unclassified, `runner = null`, `timing.wall_ms = round(seconds*1000)` (flag `timing_precision_100ms`), `not_run_because` from the first non-pass gate | statuses never re-interpreted; `gates.json` exit codes stay in the raw source |
| `new_findings {count, max_severity}` | GateResult(V3) `legacy.new_findings_*`; DecisionInput(din-0) `v3_new_findings` from `gates.json`; Decision `basis.new_findings` |  |
| `diff_lines`, `files_touched` | PatchCandidate `parsed`; DecisionInput `patch` |  |
| `apply_error` | PatchCandidate `apply_check` |  |
| `tier`, `decision`, `reasons` | Decision (`policy_label = 'B3:' + decision.json policy_version` or `B3:decide-v1`, `input_contract din-0`, `gate_suite gs-legacy-1`, reasons verbatim with code `legacy`) + DecisionInput(din-0: `file_as_stated` = rank-1 file, `resolution unchecked_legacy`) | B3 reproducible from the stored din-0 inputs (opt-in 240/240 replay test) |
| `deployed`, `rolled_back`, `recovery_s`, `invalid` | Release (only if deployed or a smoke failure was recorded), `recovery_ms = round(recovery_s*1000)`; legacy build shape `legacy_host_build`/`host_legacy`/`shared_legacy`/`repository_legacy`; flag `pre_digest_release` where no digest was recorded | status per the table below |
| `awaiting_review`, `approval_source` | Approval (if `approval.json` exists or `approval_source` is set): `reviewer = null`, flag `approval_unauthenticated`, `legacy.approval_source` verbatim | never counted as an authenticated approval (4 rows) |
| `top1_hit`, `top3_hit` | evaluator DiagnosisScore |  |
| `timestamp` | `created_at` normalised to ms `Z`; `legacy.original_timestamp`; flag `timestamp_normalised` |  |
| `diag_samples`, `samples_disagree`, `model`, `llm_attempts` | Diagnosis `samples`, `samples_disagree`, `model`; `llm_attempts` kept in the evaluator view | LlmCall rows are not reconstructable and are not imported (unknown, not zero) |
| `schema_version` (absent = 1), `patch_sha256` | `legacy.evidence_schema_version`; PatchCandidate `diff_sha256` | schema 1: recomputed from `candidate.diff` (flags `pre_s0`, `patch_sha_recomputed`) |
| `runs/<id>/choice.json` | CandidateSelection `select-v1` or `deploy-each-legacy` | legacy runs may choose several candidates; kernel runs at most one (K16) |
| `runs/<id>/incident.json` | Incident (legacy) | fault-specific probe names stay in the raw source only |
| `runs/<id>/faulty_deploy.json`, `baseline.json` | evaluator BenchmarkExecution; Release `baseline` |  |

Derived status mapping (D8 honesty; the original strings stay in `legacy.*`):

| Legacy evidence | Kernel object |
|---|---|
| `deploy.json outcome = promoted` and `promoted_image_verified = true` | Release PROMOTED with Verification |
| `outcome = promoted`, verification absent (pre-digest) | Release UNVERIFIED, failure `legacy_promoted_unverified`, flag `promotion_unverified` |
| `outcome = rolled_back` and `rollback.json restored_image_verified = true` | Release ROLLED_BACK |
| `outcome = rolled_back` without verification | Release UNVERIFIED, failure `legacy_rolled_back_unverified`, flag `rollback_unverified` |
| `outcome = smoke_failed` | Release ABORTED, failure `legacy_smoke_failed` |
| `invalid = observer_suspended` / `outcome = invalid` | Release UNVERIFIED, failure `legacy_observer_suspended` |
| `run.json outcome = completed` or missing (pre-S0) | Run COMPLETED; outcome PROMOTED > ROLLED_BACK > REVIEW_REJECTED > NO_ACCEPTABLE_CANDIDATE > NOT_RELEASED; any UNVERIFIED release => Run FAILED `release_unverified` |
| `run.json outcome = gates_only` | Run COMPLETED NOT_RELEASED (`release_mode_disabled`): legacy runs are `purpose = study`, which is not a non-acting purpose (only study_ablation and contract_test are), so `non_acting_purpose` would contradict the run_context rules (m12) |
| `run.json outcome = error` | Run FAILED `infra_error` |
| `run.json outcome = running` (4 runs) | Run FAILED `legacy_interrupted`, flag `interrupted_run` |

**Scope of the reference importer (m12, M5).** `tests/contracts/test_contracts_v1.py::import_legacy_rows` is the *specification* of the post-December kernel-object import (08 section 9: the v1 plan imports raw `legacy_source` artifacts and a generated pilot ResearchSnapshot only). It maps exactly two shapes honestly: non-deployed rows (Run COMPLETED, NO_ACCEPTABLE_CANDIDATE when every decision is REJECT, else NOT_RELEASED `deploy_not_allowed` because a `run.json` outcome is not part of its synthetic inputs) and **unverified** auto_apply releases (Release UNVERIFIED, Run FAILED `release_unverified`). Everything else (verified releases, approved releases, rows with new findings, schema 3) is **quarantined**, not guessed; the priority list above applies to the real importer.

**P01 schema 3.** P01 has started evidence schema 3 (approval_source `stdin_noninteractive`, deploy_outcome `invalid_window` / `error_rolled_back` / `error_rollback_failed`). `LegacyOrigin.evidence_schema_version` and `approval_source` now accept these values so quarantine records can name them, but the importer still quarantines schema-3 rows until this table defines their mapping (K-R12). That extension is a new `schema_version` of the affected kinds and needs integration-owner review. Counts from the P02 proposals (222 rows = 79 schema 1 + 143 schema 2; 21 deployed rows; 4 interrupted runs) are inputs to P04, not re-verified by this document.

## 7a. Normative definitions added by the integration review (2026-11-19)

| Definition | Formula / rule | Checked by |
|---|---|---|
| Admission hashes (I-01) | `protected_globs_sha256 = sha256(canonical_json_v1(sorted(set(adapter.default_protected + adapter.default_test_roots + spec.paths.extra_protected + spec.paths.test_roots))))`; `production_roots_sha256 = sha256(canonical_json_v1(sorted(spec.paths.production_roots)))`; `max_patch_*` equal the ProjectSpec limits | `derived_hashes` |
| scope-v1 (I-01) | one violation per file, first rule in this order: absolute_path, path_traversal, change type (rename_or_copy / symlink / binary_patch / mode_change), test_path, protected_path (case-insensitive globs), outside_production_roots, not_in_manifest (modify/delete), case_collision (add); then too_many_files, too_large. `admissible` needs >= 1 file, RelPath paths and change in {modify, add, delete} (schema rule) | `admission_recomputed` |
| Probes unit (I-06) | `config_bundle[probes].sha256 = sha256(canonical_json_v1(ProjectSpec.health.probes))`; config_bundle names unique (schema `contains`) and strictly sorted | `derived_hashes` |
| Build input (I-05) | `build_input_sha256 = sha256(canonical_json_v1({"source_manifest_sha256": baseline.source_manifest_sha256, "diff_sha256": PatchCandidate.diff_sha256, "recipe_sha256": recipe_sha256}))`; recipe_sha256 covers the adapter Dockerfile template and toolchain image digests and is required on kernel releases | `derived_hashes`, `approval_binding` |
| B3 under din-1 (I-12) | B3 reads **only** the decide-v1 config bytes pinned by `PolicyVersion.config_sha256` (= `DinConfig.max_diff_lines` + the literal `DinConfig.sensitive_paths` strings, matched by decide-v1 `_sensitive_match`). `ProjectSpec.paths.sensitive` (case-insensitive globs) is a B4/B5 parameter under its own label. din-1 B3 = scope precheck (inadmissible => REJECT, reason `inadmissible_candidate`) then decide-v1 exactly as committed at dc56b50 (`tests/contracts/reference_decide_v1.py`, hash-pinned) | `decision_recomputes` |
| Scripted ordinals (I-14b) | a scripted PatchCandidate's `ordinal` = 1 + rank of its `diff_sha256` (ascending) among the run's scripted candidates; scripted `explanation` is empty | `scripted_ordinals`, schema rule |
| LlmCall hash | `content_sha256` covers the completed row (after its single completion update), `version` and `updated_at` included | `content_hashes` |
| Legacy patch_key | `sha256('legacy:' + legacy_run_id + ':' + diff_sha256)` (no SourceManifest exists for legacy imports) | reference importer |
| Fencing exception (C4) | the API's only Release write sets `abort_requested_at` without changing version/status; every other Release write is lease-fenced | 03 section 8.3 |

## 7b. Open, for sign-off

- `logback*.xml` is listed as protected for java-maven (logging config can hide the stack traces detection relies on). The alternative is `sensitive` (ESCALATE). Owner decision.
- Approval TTL default 4 h (`approval_ttl_s` max 24 h) and `auth_freshness_s`: values need sign-off.
- Operational retention of 90 days and the 30-day Job retention are proposals; no deletion happens before P04 defines a purge procedure (API-7).
- K16 (one release per run, section 6) and fail-closed baseline gates (probe-only incidents without a reproducing test never reach a decision) need explicit owner acceptance.
- Empirical pre-freeze checks from the judgement section 7 (baseline suite passing on faulty trees, Semgrep 1.100.0 flags, Surefire under -DskipTests, PostgreSQL fencing) were not run.
- The working-tree `pipeline/decide.py` (another package) now reports `decide-v2`. That is a new policy and must get its own label (B4/B5 family or an explicitly versioned B3 successor), never `B3:decide-v1+...`; the contract suite uses the committed decide-v1 only. Owner decision, see KERNEL_ISSUES.md.

## 8. Validation

The scratch-harness output that used to stand here (15 schemas, 43/43 valid and 113/113 invalid fixtures, "562/562 checks") is **superseded on 2026-11-19**: every check now lives in the repository under `tests/contracts/`. Command and real result (repository root):

```text
PYTHONPATH=.venv/Lib/site-packages "/c/Program Files/Python312/python.exe" -B -m pytest tests/contracts -q
1175 passed in 10.12s   (exit code 0, 2026-11-19)
```

76 valid and 235 invalid synthetic fixtures (68 in the shared fixture world plus 8 lifecycle snapshots marked `snapshot_of`), all wrapper-marked SYNTHETIC.

The fixtures are synthetic (`origin = synthetic_fixture`, `created_by = test:*`) and test the contracts only; they are not results. PostgreSQL constraints, Docker behaviour (Semgrep `--disable-nosem` coverage reporting, Surefire under `-DskipTests`), API authentication and a lab release were **not** exercised (P04-P08, P16).

## 9. Generated rule index (all schema rules and invariants, nested `$defs` included)

<!-- BEGIN GENERATED RULE INDEX (tests/contracts/test_architecture_docs_v1.py regenerates and compares) -->
### approval.schema.json

- `#`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)
  - rule: non-legacy decided statuses => authenticated reviewer, decided_at and echoed binding hash
  - rule: PENDING => no reviewer or verdict yet
  - rule: CONSUMED <=> consumed_at and consumed_by_release_id set
  - rule: INVALIDATED <=> invalidated_reason set
  - rule: non-legacy => full binding (context, manifest, build inputs, policy version, nonce)
  - rule: legacy => flagged approval_unauthenticated and no reviewer
  - invariant: reviewer.principal != run_requested_by (separation of duties)
  - invariant: binding_sha256 == sha256(canonical_json_v1(binding)) and binding_sha256_seen == binding_sha256
  - invariant: decided_at - reviewer.authn.auth_time <= auth_freshness_s; decided_at < expires_at
  - invariant: APPROVED -> CONSUMED at most once: UPDATE ... WHERE status='APPROVED' AND expires_at > now()
  - invariant: partial UNIQUE(decision_id) WHERE status IN (PENDING, APPROVED)

### common.schema.json

- `/$defs/ArtifactRef`
  - rule: an evaluator-only role must be stored in the evaluator store
  - rule: the evaluator store has retention evaluator_restricted (or permanent for legacy_source)
  - rule: legacy_source => retention permanent; every other evaluator-only role => evaluator_restricted
- `/$defs/Envelope`
  - rule: origin legacy_import => legacy is a LegacyOrigin, id is UUIDv5, created_by is legacy:*
  - rule: origin runtime => legacy null, id is UUIDv7, created_by is user:* or service:*
  - rule: origin synthetic_fixture => legacy null, id is UUIDv7, created_by is test:*
  - rule: source_revision null => origin legacy_import
- `/$defs/TestCounts`
  - invariant: executed == passed + failed + errored; discovered >= executed + skipped
- `/$defs/BaselineComparison`
  - invariant: copied fields equal the pinned baseline GateResult (content_sha256 recomputed); the pinned result is the baseline-subject result of the same run and gate
  - invariant: missing_ids_count is computed from the two test_inventory artifacts, not from counts
- `/$defs/TestEvidence`
  - invariant: runner_summary agrees with counts: tests_run == executed + skipped, failures == failed, errors == errored, skipped == skipped
- `/$defs/ScanEvidence`
  - invariant: coverage_complete == (files_scanned == files_expected and scanned_paths_sha256 == expected_paths_sha256 and changed_files_unscanned == [])

### decision.schema.json

- `#`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)
  - rule: REJECT => tier high
  - rule: ESCALATE => tier medium
  - rule: AUTO_APPLY => tier low
  - rule: acting policies are B3, B4 or B5 only
  - rule: inadmissible candidate => REJECT
  - rule: B3: any of V0-V3 not pass, or a new high finding => REJECT (decide-v1 unchanged)
  - rule: AUTO_APPLY => V0-V3 pass and zero new findings
  - rule: AUTO_APPLY (non-legacy) => admissible, manifest-resolved diagnosed file, only that file, no sensitive path, within the size limit, samples do not disagree (D3)
  - rule: legacy => din-0 / gs-legacy-1; non-legacy => din-1 / gs-2
  - invariant: recomputing policy(DecisionInput) reproduces tier, decision and reasons exactly (integrity alarm otherwise): din-1 B3 = scope precheck (inadmissible => REJECT, reason inadmissible_candidate) then decide-v1 over the pinned gate statuses, the resolved diagnosed file and DinConfig; opt-in real-data test: decide-v1 over runs/*/*/decision.json gives 240/240
  - invariant: basis equals the facts derived from the pinned DecisionInput; DinPatch equals the pinned PatchCandidate (files, diff_lines, scope, diff hash); DinDiagnosis.diagnosed_file equals the pinned Diagnosis
  - invariant: UNIQUE(candidate_id) for acting decisions
  - invariant: policy equals RunContext.policy
- `/$defs/DinDiagnosis`
  - rule: resolution in_manifest_production <=> diagnosed_file set
- `/$defs/DinConfig`
  - invariant: sensitive_paths_sha256 == sha256(canonical_json_v1(sorted(sensitive_paths))); the policy label suffix == decide-v1 policy_version({max_diff_lines, sensitive_paths})
- `/$defs/DecisionInput`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)
  - rule: din-1 => non-legacy, pinned gate results and diagnosis, resolved file, admission checked, manifest set
  - rule: din-0 => legacy import, unchecked file string, no gate inconclusive
  - invariant: every pinned ref resolves and its content_sha256 matches (else integrity_violation)
  - invariant: diagnosed_file.path is in the RunContext SourceManifest with class production and the same sha256
  - invariant: UNIQUE(candidate_id, contract)
  - invariant: every gates[g] pins the candidate-subject GateResult of the same run and gate with the highest attempt, and status equals it; source_manifest_sha256 == RunContext(run_id).source_revision.source_manifest_sha256
- `/$defs/PolicyVersion`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)
  - rule: B0-B2 never act at runtime
  - rule: frozen/active/offline/retired => frozen_at and frozen_by set
  - rule: B4/B5 active_runtime => runtime_signoff set
  - invariant: at most one active_runtime policy per project
  - invariant: UNIQUE(policy_label)

### diagnosis.schema.json

- `#`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)
  - rule: status ok => >= 1 cause
  - rule: status unknown/failed => diagnosed_file null
  - rule: provider_mode rule <=> producer_kind rule_engine; no model, no LLM calls, localisation from stack trace / none / oracle_legacy
  - rule: provider_mode live => producer_kind llm_live, localisation model/none
  - rule: provider_mode replay => producer_kind llm_replay, localisation model/none
  - rule: non-legacy: no oracle_legacy localisation and no unchecked cause paths (D14, D3)
  - invariant: diagnosed_file != null <=> causes[0].path_check == 'valid' and diagnosed_file.path == causes[0].path and diagnosed_file.sha256 == the manifest digest
  - invariant: UNIQUE(run_id): one diagnosis per run in v1
- `/$defs/Cause`
  - rule: path_check valid <=> file_sha256 set
- `/$defs/LlmCall`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)
  - rule: mode live => counts_as_live_attempt true and no replay link
  - rule: mode replay => counts_as_live_attempt false and linked to the original call or cache entry
  - rule: outcome lost_in_flight => no response and no content hash; other outcomes => content hash set
  - invariant: UNIQUE(run_id, stage, sample_index, attempt_no) spanning job retries
  - invariant: count(mode=live rows of the run) <= RunContext.provider.max_calls_per_run, else budget_exhausted
  - invariant: request bytes contain only allowlisted IncidentSymptom fields, manifest production sources and (for draft) Diagnosis causes; never ids, legacy objects or evaluator data

### event.schema.json

- `#`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)
  - rule: release.cutover_intent => lease token and both digests recorded (S-G4)
  - rule: security event types => category security
  - rule: run stream => run_id set
  - invariant: UNIQUE(stream.type, stream.id, stream_seq)
  - invariant: runtime DB roles have INSERT + SELECT only; a trigger rejects UPDATE/DELETE
  - invariant: stream_seq == previous EventStreamHead.last_seq + 1 in the same transaction

### gate_result.schema.json

- `#`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)
  - rule: pass (positive) => reason ok, exit code 0, not timed out, evidence present
  - rule: V0 pass => build evidence: apply and build exit 0, build files unchanged, >= 1 compiled file
  - rule: V1/V2 pass => test evidence: >= 1 report, executed >= 1, failed = errored = 0, required tests present and passed, executed-id inventory recorded (D1: -DskipTests can never pass)
  - rule: V1 pass => selector reproducers and >= 1 required test
  - rule: V2 pass => selector suite_minus_reproducers
  - rule: candidate V1 pass => baseline V1 of the same run was fail/tests_failed (the reproducer reproduces)
  - rule: candidate V2 pass => baseline V2 passed, every baseline-executed test executed, skipped not increased
  - rule: V3 pass => scan evidence: suppressions disabled, no scanner errors of any level, nothing skipped, full coverage, rules loaded, findings list present, only low-severity new findings (D4)
  - rule: not_run => no runner, timing or evidence; not_run_because set
  - rule: executed statuses => not_run_because null
  - rule: fail => a candidate-failure reason
  - rule: inconclusive => an evidence-missing reason
  - rule: timeout => reason timeout
  - rule: error => reason tool_error/scanner_error
  - rule: exit_code_only_legacy => legacy import, gate_version 1, gate suite gs-legacy-1
  - rule: positive => gate_version >= 2 and a numbered gate suite (gs-2 or later, never gs-legacy-1)
  - rule: non-legacy executed result => runner and start/finish timestamps recorded
  - rule: non-legacy => positive evidence grade
  - rule: V0 pass => class namespace check passed (no compiled class outside the production namespace; D1/D2 shadowing)
  - rule: V3 pass => baseline and patched finding counts and expected/scanned path-set hashes recorded (unknown never reads as 'no new findings')
  - rule: V4 => not_run with gate_disabled in kernel-v1 (no V4 evidence variant exists before contracts/v2)
  - rule: V1/V2 pass => runner console summary recorded (cross-checked against the JUnit XML counts in code)
  - invariant: baseline_comparison pins the baseline-subject GateResult of the same run and gate and its copies equal it; missing_ids_count computed from the two test_inventory artifacts
  - invariant: V3 pass => ruleset_sha256 == RunContext config_bundle[scanner_rules].sha256
  - invariant: runner.image_digest equals the RunContext runner image for its profile
  - invariant: a fail/inconclusive is never relabelled pass by any later step (insert-only)
  - invariant: baseline V3 is scanned once per run and reused for every candidate
  - invariant: UNIQUE(run_id, subject.type, subject.candidate_id, gate_id, attempt); a DecisionInput pins the highest attempt
  - invariant: runner.container_name starts with RunContext(run_id).resource_namespace + '-'
  - invariant: V3: scanner_version == TargetAdapterManifest.scan.scanner_version; a candidate's baseline_findings == the patched_findings of the run's pinned baseline V3
- `/$defs/GateSubject`
  - rule: candidate => candidate_id set
  - rule: baseline => candidate_id null

### incident.schema.json

- `#`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)
  - rule: environment_id null => trigger.type failed_test or manual
  - rule: trigger failed_test => at least one failing test id
  - invariant: partial UNIQUE(project_id, environment_id, fingerprint) WHERE status IN (OPEN, REPAIRING): a duplicate webhook/poll increments dedup.occurrences instead of opening a second incident
  - invariant: RESOLVED only in the transaction that makes a Release PROMOTED

### job.schema.json

- `#`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)
  - rule: RUNNING => lease set
  - rule: not RUNNING => no lease
  - rule: FAILED/DEAD => last_error and finished_at set
  - rule: SUCCEEDED/CANCELLED => finished_at set
  - rule: QUEUED/RUNNING => finished_at null
  - rule: model egress only for run.diagnose and run.draft
  - invariant: attempts <= max_attempts
  - invariant: a release.execute retry never re-runs blind: it starts the Release in RECONCILING
  - invariant: every job-scoped write transaction first runs SELECT ... FOR UPDATE on (id, status RUNNING, lease token); 0 rows => rollback and stop (self-fence)
  - invariant: UNIQUE(tenant_id, job_kind, idempotency_key); release.reconcile keys are reconcile:<release_id>:<n> with n <= 3
- `/$defs/EnvironmentLease`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)
  - invariant: acquire in the same transaction that locks the Environment row and checks quarantine/kill switch
  - invariant: Docker objects carry label io.autoimmune.lease_token; lower tokens are stale
  - invariant: holder_kind equals the job_kind of holder_job_id

### observation.schema.json

- `#`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)
  - rule: verdict ok => readiness ok, every probe body_ok and latency_ok, no breaches, running digest known
  - rule: verdict breach/unavailable/invalid => at least one breach
  - rule: metrics present and unavailable => verdict is not ok (missing telemetry is never good)
  - rule: verdict ok => expected image digest known (a foreign image can be detected)
  - invariant: expected_image_digest != null and running_image_digest != expected => breach foreign_image
  - invariant: verdict ok => metrics.available when the release policy has telemetry_required
  - invariant: probe_id set == the ProjectSpec.health.probes ids pinned by RunContext(run_id) (or the project's current spec); verdict ok => running_image_digest == expected_image_digest
- `/$defs/ReadinessResult`
  - rule: ok => an HTTP status was received and no transport error
- `/$defs/ProbeResult`
  - rule: body_ok => an HTTP status was received and no transport error
- `/$defs/MetricsResult`
  - rule: available false => reason_unavailable set and measured values null

### patch_candidate.schema.json

- `#`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)
  - rule: format invalid => parsed null and scope inadmissible (malformed_diff) or legacy not_checked
  - rule: non-legacy => scope is admissible or inadmissible (never not_checked)
  - rule: non-legacy admissible => apply_check computed (applies or does_not_apply); an inadmissible candidate may skip git apply --check
  - rule: scope admissible => >= 1 parsed file, every path a RelPath, change in {modify, add, delete} (D2)
  - rule: scripted producer => explanation empty (no fixture file name or kind reaches reviewers; D14)
  - invariant: scope admissible => every parsed path is a RelPath under production_roots, not protected/test, change in {modify, add, delete}, modify/delete => path in SourceManifest, add => path not in it, file_count <= max_patch_files, diff_bytes <= max_patch_bytes; recomputed from the pinned ProjectSpec/TargetAdapterManifest/SourceManifest of RunContext(run_id); an inadmissible candidate has only not_run/inadmissible_candidate GateResults
  - invariant: UNIQUE(run_id, ordinal); duplicates are kept and marked via duplicate_of (protocol v1 counts every returned patch)
  - invariant: scripted candidates of a run: ordinal == 1 + rank of diff_sha256 (ascending)
- `/$defs/CandidateOrigin`
  - rule: scripted => producer scripted_fixture, no LLM call, source hash set
  - rule: live => producer llm_live
  - rule: replay => producer llm_replay
- `/$defs/Scope`
  - rule: admissible/not_checked => no violations
  - rule: inadmissible => >= 1 violation
- `/$defs/CandidateSelection`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)
  - rule: select-v1 and deploy-each-legacy only on legacy imports
  - rule: non-legacy => at most one chosen candidate (one release per run, K16)
  - invariant: chosen = the AUTO_APPLY with the fewest diff_lines (tie: lowest ordinal), else the first ESCALATE in the same order, else none

### project_spec.schema.json

- `#`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)
  - rule: registration.capability_check.result must be passed
  - rule: adapter java-maven => production roots namespace-scoped (src/main/java/<a>/<b>/...) or single resource files (D1/D2 shadowing)
  - invariant: protected = adapter.default_protected UNION adapter.default_test_roots UNION paths.extra_protected UNION paths.test_roots; a spec cannot remove a default (RunContext.admission.protected_globs_sha256)
  - invariant: production_roots resolved against the SourceManifest share no file with protected or test roots
  - invariant: every commands.* id exists in the pinned adapter manifest
  - invariant: health non-null => adapter capability health
  - invariant: no evaluator/benchmark field names anywhere (ban-list contract test)
- `/$defs/ProjectSource`
  - rule: git => repo_url set, local_root_id null
  - rule: local_lab => repo_url null, local_root_id set
- `/$defs/LlmPolicy`
  - rule: enabled => endpoint_host and model set
  - invariant: max_calls_per_run <= diag_samples * (max_retries + 1) + (max_retries + 1)
- `/$defs/CapabilityCheck`
  - rule: result passed => baseline_probes_ok and evaluator_paths_absent
- `/$defs/Environment`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)
  - rule: release_mode auto_apply_lab => env_kind lab
  - rule: env_kind external => deploy_mode none
  - rule: deploy_mode none => release_mode disabled or pr_only
  - rule: quarantined => quarantine_reason set
  - rule: deploy_mode compose_canary is not allowed in kernel-v1 (canary moves to contracts/v2)
  - rule: env_kind benchmark => release_mode disabled
  - invariant: deploy_mode != none => the pinned adapter has capability deploy
  - invariant: current changes only in the same transaction as a Release PROMOTED (or a recorded reconcile)
  - invariant: quarantined is set in the same transaction as a Release UNVERIFIED
- `/$defs/OnboardingRequest`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)
  - rule: PENDING => not checked, undecided, no spec
  - rule: CHECKED/APPROVED => project.check job and report recorded
  - rule: APPROVED => check passed and a human admin decided; project and spec ids set
  - rule: REJECTED => a human admin decided; no spec
  - invariant: one non-terminal OnboardingRequest per (tenant_id, slug)

### release.schema.json

- `#`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)
  - rule: basis approved => approval_id set
  - rule: basis auto_apply => no approval and release_mode auto_apply_lab
  - rule: pre-cutover states and ABORTED => no cutover intent, no cutover
  - rule: non-legacy post-cutover states, PROMOTED and ROLLED_BACK => cutover intent recorded (legacy releases predate the intent marker)
  - rule: MONITORING/PROMOTING/PROMOTED => cutover observed and candidate image digest known
  - rule: CANARY/CUTTING_OVER => candidate image digest known
  - rule: PROMOTED => health window passed and verified promotion
  - rule: ROLLED_BACK => verified rollback
  - rule: ROLLING_BACK => rollback record present
  - rule: ABORTED => pre-cutover failure code
  - rule: UNVERIFIED => unverified failure code
  - rule: terminal => finished_at set; active => finished_at null
  - rule: RECONCILING <=> reconciled_from set
  - rule: non-legacy past PLANNED => recheck recorded
  - rule: non-legacy BUILDING onwards (except ABORTED/UNVERIFIED) => recheck ok (nothing mutates without a passing preflight)
  - rule: non-legacy => lease, digest baseline, isolated adapter-template build with build-input and recipe hashes
  - invariant: PROMOTED => verification.expected_digest == candidate_build.image_digest == verification.running_digest; Environment.current updated in the same transaction
  - invariant: ROLLED_BACK => rollback.target_digest == baseline.image_digest == rollback.verification.expected_digest == rollback.verification.running_digest
  - invariant: UNVERIFIED => Environment.quarantined set in the same transaction
  - invariant: candidate_build.build_input_sha256 == ApprovalBinding.build_input_sha256 (basis approved)
  - invariant: every write except the API's abort_requested_at flag is fenced: UPDATE ... WHERE version AND status AND the environment lease token is current; lease.environment_lease_token <= EnvironmentLease.token and equals the token of every release.cutover_intent Event; lease.job_id is a release.execute/release.reconcile Job of the same run and candidate
  - invariant: partial UNIQUE(environment_id) WHERE status non-terminal; UNIQUE(candidate_id, environment_id); one Release per run (K16)
  - invariant: decision_id is an acting Decision of candidate_id: AUTO_APPLY when basis auto_apply, ESCALATE or AUTO_APPLY when basis approved; RunContext(run_id).release.deploy_allowed
  - invariant: build_input_sha256 == sha256(canonical_json_v1({source_manifest_sha256, diff_sha256, recipe_sha256}))
- `/$defs/Verification`
  - rule: verified => readiness and probes ok, route not false, running digest known
  - invariant: verified => running_digest == expected_digest
- `/$defs/ReleaseRecheck`
  - rule: ok => every check true (approval checks true or not applicable)
- `/$defs/HealthWindow`
  - rule: passed => >= 1 check done and >= 1 observation recorded
  - invariant: checks_done == len(observation_ids) >= ceil(window_s / interval_s); window_s/interval_s equal RunContext.release; every observation is an ok Observation of this release

### research_snapshot.schema.json

- `#`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)
  - rule: dataset => no parents, selection + members + exclusions + inputs_sealed_at, no metrics
  - rule: analysis/publication => >= 1 parent, no dataset fields
  - rule: label_set present => visibility evaluator_only
  - rule: public_ok => publication layer and no tables (aggregate metrics only)
  - invariant: label_set.labels_frozen_at > inputs_sealed_at; every OracleLabel/Adjudication of the set has created_at > inputs_sealed_at; B4/B5 artifacts frozen before labels_frozen_at (labels-after-inputs)
  - invariant: study datasets: every member run's research_tag matches the protocol pins unless a ProtocolDeviation covers it
  - invariant: stale = an ancestor superseded/withdrawn or a newer sealed snapshot with the same label (API flag)
  - invariant: public_ok never contains labels, diffs, logs, reviewer ids or hidden-test data
  - invariant: every Claim.metric_ids entry is a metric of the same snapshot or of a pinned parent; a verified Claim cites only available metrics
- `/$defs/Metric`
  - rule: available => value is a number
  - rule: not available => value and interval null
  - rule: undefined_zero_denominator => denominator 0
  - rule: available rate => integer numerator and denominator >= 1
  - rule: cohort-v2 => cohort in scripted/llm_live/llm_replay/descriptive_all
  - rule: cohort-v1 => cohort scripted/llm (pilot reproduction only)
  - rule: descriptive_all => metric_id descriptive.* and no policy label (RV-4)
  - rule: available rate/probability => value in [0, 1]
  - invariant: available rate: numerator <= denominator and |value - numerator/denominator| <= 1e-9 (builder check)
- `/$defs/ProtocolVersion`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)
  - invariant: document_sha256 == document.sha256
  - invariant: insert-only once frozen
  - invariant: every study RunContext with research_tag.protocol_sha256 == document_sha256 has config_bundle[name].sha256 == pin unless a ProtocolDeviation lists the run
- `/$defs/ProtocolDeviation`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)
- `/$defs/BenchmarkCase`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)
- `/$defs/StudyAttempt`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)
- `/$defs/BenchmarkExecution`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)
  - rule: non-legacy => staged under an environment lease (environment_id and lease_token set)
- `/$defs/FixtureRecord`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)
- `/$defs/OracleLabel`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)
- `/$defs/Adjudication`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)
- `/$defs/BlindMapping`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)
- `/$defs/DiagnosisScore`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)

### run_context.schema.json

- `#`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)
  - rule: purpose study/study_ablation => research_tag set and engine.git_dirty false
  - rule: purpose repair/demo/contract_test => research_tag null
  - rule: execution_mode run_all only for study_ablation
  - rule: purpose study_ablation/contract_test => release.deploy_allowed false
  - rule: the acting policy reads din-1 and gate suite gs-2
  - invariant: insert-only (DB trigger rejects UPDATE/DELETE); readers recompute content_sha256
  - invariant: config_bundle names == the full set of 11 units (project_spec, adapter_manifest, decision_policy, gate_plan, scanner_rules, probes, detector, prompts, provider, release_policy, runner_profiles), each exactly once (schema contains-rules) and strictly sorted; probes.sha256 == sha256(canonical_json_v1(ProjectSpec.health.probes))
  - invariant: source_revision.source_manifest_sha256 == SourceManifest.manifest_sha256
  - invariant: when an environment is set, source manifest == Environment.current.source_revision (the run repairs what is actually running)
  - invariant: study purposes: research_tag pins match the ProtocolVersion pins or a ProtocolDeviation covers them
  - invariant: admission hashes and limits are recomputed from the pinned TargetAdapterManifest and ProjectSpec
- `/$defs/GatePlanItem`
  - rule: V1 => selector reproducers and >= 1 required test
  - rule: V2 => selector suite_minus_reproducers
  - rule: V4 => disabled in kernel-v1 (a versioned study enables it only with a contracts/v2 V4 evidence variant)
- `/$defs/ProviderConfig`
  - rule: patch_mode scripted => >= 1 scripted candidate ref
  - rule: patch_mode live/replay => no scripted candidate refs
  - invariant: max_calls_per_run <= diag_samples * (max_retries + 1) + (max_retries + 1)
- `/$defs/ReleaseConfig`
  - rule: release_mode disabled/pr_only => deploy_allowed false
  - rule: deploy_allowed => environment and expected baseline digest known
- `/$defs/SourceManifest`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)
  - rule: rejected entries may never include an evaluator path
  - invariant: paths unique case-insensitively
  - invariant: no path matching evaluator patterns (faults/, hidden_tests/, labels.json, oracle*) is ever listed; finding one fails registration/acquisition (D12, D14)
  - invariant: manifest_sha256 == sha256(canonical_json(files)); file_count == len(files)
- `/$defs/Run`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)
  - rule: COMPLETED => outcome set, failure null, finished_at set
  - rule: FAILED => outcome null, failure set, finished_at set
  - rule: CANCELLED => outcome null, finished_at set
  - rule: active states => outcome, failure and finished_at null
  - rule: VALIDATING_BASELINE and later active states => run_context_id set
  - rule: non-legacy run in DIAGNOSING or later active state => baseline refs set (no model call before the baseline gates)
  - rule: outcome NOT_RELEASED <=> not_released_reason set
  - rule: non-acting purposes never reach AWAITING_APPROVAL/RELEASING or a release outcome
  - rule: non-legacy => request recorded
  - invariant: terminal rows are immutable (DB trigger)
  - invariant: partial UNIQUE(incident_id) WHERE status is non-terminal (one active repair per incident)
  - invariant: a run that FAILED in VALIDATING_BASELINE has zero LlmCall rows
  - invariant: request equals RunContext(run_context_id): purpose, provider.diag_mode/patch_mode/model/n_patches, research_tag.protocol_sha256
  - invariant: baseline v1/v2/v3 pin baseline-subject GateResults of this run: V1 fail/tests_failed, V2 pass, V3 pass with coverage_complete
  - invariant: study/study_ablation: the run starts only while its BenchmarkExecution holds the EnvironmentLease (holder_kind benchmark_stage) and that lease is held until the run is terminal and the environment is verified back on the baseline digest

### target_adapter.schema.json

- `#`
  - rule: common envelope rules (origin/legacy/id version/created_by/source_revision)
  - rule: java-maven: default_protected contains every S-G3/D2 entry (build files, wrapper, Docker, tests, scanner ignores, test-classpath hooks, migrations, logging config, scripts, binaries)
  - rule: python-pytest: default_protected contains every S-G3/D2 entry (packaging, conftest, site hooks, .pth, tests, scanner ignores, Docker, scripts, binaries)
  - rule: support_level supported => contract_tests.passed true
  - rule: capabilities.scan true => scan contract present
  - invariant: every ProjectSpec.commands.* id exists in commands
  - invariant: commands with phase test_* write JUnit XML to test_reports.globs
  - invariant: implementation_sha256 matches the loaded adapter module
- `/$defs/Capabilities`
  - rule: deploy => package, health and rollback
  - rule: canary => deploy and metrics
  - rule: test => test_inventory (positive evidence needs executed ids)
  - rule: scan => scan_coverage
<!-- END GENERATED RULE INDEX -->
