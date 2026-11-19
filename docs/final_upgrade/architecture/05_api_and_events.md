# 05 Control-plane API, events and sequences (kernel-v1)

> **Status: PROPOSED for P02 integration sign-off. Nothing here is implemented.** Written 2026-11-19 by an AI agent for package P02 (api task). Normative files: `contracts/v1/openapi.yaml` (OpenAPI 3.1, the HTTP contract) and `contracts/v1/event_catalog.json` (event catalogue). Both reuse the frozen kernel (`contracts/v1/*.schema.json`, `state_machines.json`, `02_domain_model.md`, `03_state_machines.md`) by `$ref` and by id, and never restate or change it. Contract tests: `tests/contracts/test_openapi_v1.py`. P16 implements the API, P05 the jobs/outbox, P04 the tables, P08 the release side, and P17 consumes the API. Kernel problems found while writing this are listed in section 10 and are **not** fixed here.

Integrity rules from `AGENTS.md` still apply unchanged. Hidden tests and labels never reach the runtime or this API. An unexecuted check is never a pass. The model is used only in `diagnose()` and `draft_patches()`, with bounded logged retries and no tools. B0-B3 keep their semantics, and B4/B5 stay `offline_only` until a separate human sign-off.

## 1. What this replaces

The API is a thin, authenticated command/query layer over durable PostgreSQL state. It never executes repository code, never talks to Docker and never calls a model. Those things happen in the worker supervisor and the isolated runner (03 section 8.9). Every row below is a concrete current behaviour and what the v1 contract does instead.

| Current code | Current behaviour (defect) | v1 contract |
|---|---|---|
| `pipeline/__main__.py` `run --fault F06` -> `pipeline/orchestrator.py:155 run()` | Synchronous fault-ID-centric run; the fault id selects an injected fault (D14); Ctrl+C leaves `run.json` `running` (D9) | `createIncident` + `createRun` (202, Job `run.prepare`). Fault identity stays in the evaluator `BenchmarkCase`. The runtime only sees an Incident and, for study runs, an opaque `attempt_token` |
| `--diag-mode`, `--patch-mode` | Free choice per call | `RunRequest.provider`, validated against the pinned `ProjectSpec.llm`. Scripted drafting is allowed for every purpose except `repair` (the RunRequest allOf), with harness-uploaded diffs (no file names, so no candidate kind; ordinals follow diff_sha256) |
| `--candidate`, `--deploy-each` | Manual override and "deploy every AUTO_APPLY" | No equivalent. Selection is the deterministic `CandidateSelection`, with at most one Release per run (K16) |
| `--gates-only` | Skip deploy | `purpose` `study_ablation`/`contract_test`, or `release_mode` `disabled`/`pr_only` -> outcome `NOT_RELEASED` |
| `--run-id` | Caller-chosen, reusable string id (D10) | Server-generated UUIDv7. Human text goes only in `display_label` |
| `pipeline/deploy.py:482 approve_cli()` | Verdict read from stdin; `approval_source` is caller-declared; approval not bound to content (D7) | `approveCandidate` / `rejectCandidate`: interactive human session, role `reviewer`, separation of duties, echoed `binding_sha256`, fresh auth |
| `pipeline/deploy.py:409 may_deploy()` | ESCALATE plus any "approve" record allows a deploy | Release `basis` plus the release preflight (release job kinds of the worker) recheck (L1). Any drift invalidates the approval (A9) |
| `pipeline/deploy.py:37 APP_CONTAINER`, `CANDIDATE_CONTAINER` | Global container names and ports, no lock (D6) | `Environment` + `EnvironmentLease` (fencing tokens). Validation is namespaced by `resource_namespace` |
| `pipeline/sandbox.py:224 run_gates()` -> `gates.json` | PASS = tool exit code (D1) | `GateResult` with positive evidence, read-only through `listRunGateResults` |
| `pipeline/record.py:187 append_row()` -> `results/evidence.jsonl` | Non-atomic append, duplicates possible (D10) | DB rows + transactional outbox, read through the GET endpoints. JSONL becomes an export (P04) |
| `frontend/src/App.tsx:84` `fetch('/data/evidence_snapshot.json')`, `tools/export_ui_data.py` | Hard-coded claims, fake fallbacks (D11) | `listResearchSnapshots` / `getResearchSnapshot` (sealed, with stale flags). The legacy file stays a team-only fallback (legacy unsealed export, never public); the new fallback is `frontend/public/data/research/` (index.json + ResearchSnapshotView items) per `research_allowlist.json` static_fallback (C9) |
| `config/probes.yaml`, `config/fault_probes.yaml` | Fault-specific probes reach detection (D13, D14) | Probes exist only in `ProjectSpec.health` (owner-authored URL paths, checked on the healthy baseline at onboarding) and are pinned by hash in RunContext |

The CLI stays for lab use. P05 turns it into a client of the same application service, so the CLI and the API share one code path and one set of guards.

## 2. Resource map

Base path `/v1`. Roles are `viewer`, `operator`, `reviewer` and `admin` (the same values as `approval.schema.json#/$defs/Reviewer/properties/roles`). The table shows each command's kernel object, the transitions the API itself performs (the test checks the owner is `control_plane_api`), and its events.

| Operation (operationId) | Role | Kernel object returned | API-owned transitions | Events written |
|---|---|---|---|---|
| `POST /auth/login` (`login`) | public (rate-limited) | Session | - | `auth.login_succeeded` / `auth.login_failed` |
| `POST /auth/logout` (`logout`), `POST /auth/reauth` (`reauthenticate`) | any signed-in role | Session | - | `auth.login_*` (reauth) |
| `POST /admin/users` (`createUser`), `POST /admin/users/{id}/roles` (`setUserRoles`), `POST /admin/users/{id}/disable` (`disableUser`) | admin | UserView | - | `auth.role_changed`, `auth.user_disabled` |
| `POST /onboarding-requests` (`createOnboardingRequest`) | admin | OnboardingRequest (kernel kind since the integration review; API-1 closed) | - | `project.onboarding_requested` (then `project.capability_checked` by the worker's `project.check` job and `project.spec_registered` on approval) |
| `POST /projects/{project_id}/environments` (`createEnvironment`) | admin | `Environment` | - | `environment.created` (API-3 closed for creation; no v1 operation changes release_mode) |
| `POST /environments/{id}/kill-switch` (`setKillSwitch`) | operator (on), admin (off) | `Environment` | - | `environment.kill_switch_changed` |
| `POST /environments/{id}/reconcile` (`recordEnvironmentReconcile`) | admin | `Environment` | - | `environment.reconciled` |
| `POST /projects/{project_id}/input-artifacts` (`uploadInputArtifact`) | operator | `RuntimeArtifactRef` | - | - |
| `POST /projects/{project_id}/incidents` (`createIncident`) | operator | `Incident` (201, or 200 when deduplicated) | - | `incident.opened` / `incident.deduplicated` |
| `POST /incidents/{id}/dismiss` (`dismissIncident`) | operator | `Incident` | (03 section 6, no id: API-11) | `incident.state_changed` |
| `POST /incidents/{id}/runs` (`createRun`) | operator | `Run` (202) | R1, J1a | `run.requested`, `job.state_changed`, `incident.state_changed` |
| `POST /runs/{id}/cancel` (`cancelRun`) | operator | `Run` (202) | R21, R22, J3, A7 | `run.cancel_requested`, `run.state_changed`, `job.state_changed`, `approval.invalidated`, `incident.state_changed` |
| `POST /approvals/{id}/approve` (`approveCandidate`) | reviewer | `Approval` | A2, R13, J1a | `approval.decided`, `run.state_changed`, `job.state_changed` (or `approval.binding_mismatch`) |
| `POST /approvals/{id}/reject` (`rejectCandidate`) | reviewer | `Approval` | A3, R14 | `approval.decided`, `run.state_changed`, `incident.state_changed` (or `approval.binding_mismatch`) |

The read side is 49 GET operations. Each returns kernel objects verbatim or paginated pages of them. Projects and specs (`ProjectSpec`), adapters (`TargetAdapterManifest`) and policies (`PolicyVersion`) come first. Then environments, the lease (`EnvironmentLease`) and observations (`Observation`). Then incidents (`Incident`), runs (`Run`, `RunContext`, `Diagnosis`, `PatchCandidate`, diff text, `GateResult`, `Decision`, `DecisionInput`, `CandidateSelection`, `Job`, allowlisted artifacts), approvals (`Approval`) and releases (`Release`). Last come event streams (`Event`, JSON and SSE), research snapshots (`ResearchSnapshot` plus flags, team and public) and meta (liveness, readiness, version, session). In total: 57 paths, 60 operations, 11 POST, 20 paginated lists and 5 public GETs.

**Deliberately absent in v1:** PUT, PATCH and DELETE. There is no endpoint that writes a GateResult, Decision, Release state, research snapshot or policy activation. There is no job-cancel endpoint (Job cancellation belongs to the run, J3 guard), no release-mode change (API-3), no webhook ingestion, no OIDC or device flow (v2; v1 has the local-password `/v1/auth/*` operations above, M7), and nothing that accepts a command, script, Dockerfile, path or build argument.

## 3. Cross-cutting rules

### 3.1 Authentication, authorisation and tenancy

| Scheme | Who | Can approve/reject | Notes |
|---|---|---|---|
| `sessionCookie` (`__Host-ai_session`, HttpOnly, Secure, SameSite=Strict, always; TLS through the edge proxy) + `csrfHeader` (`X-CSRF-Token`) on every POST | Browser users after local-password login (`POST /v1/auth/login`) | yes, and the **only** verdict channel (`channel` `web_ui`, I-16b) | Idle 30 min, absolute 8 h (proposed); verdicts need `POST /v1/auth/reauth` within `auth_freshness_s` |
| `serviceToken` (opaque `ait_...`, stored hashed) | `service:benchmark-harness`, `service:ci` | **never** (S-G12) | Scoped to viewer/operator. Can create incidents/runs, upload harness inputs and cancel. Cannot onboard, approve or change environments |

The tenant always comes from the principal, never from a path, query or body. Ids are UUIDv7 and opaque, never authorisation. An id of another tenant, or of a project the caller is not a member of, answers **404** (no existence oracle). No default or embedded credentials exist. CORS uses an exact origin list (no wildcard, credentials same-origin only). TLS terminates at the reverse proxy for any non-loopback exposure (P18). The Compose install binds the API to `127.0.0.1`.

| Capability | viewer | operator | reviewer | admin | service token |
|---|---|---|---|---|---|
| Read runs, gates, decisions, releases, events (project members) | yes | yes | yes | yes | yes |
| Diff text and allowlisted artifacts | - | yes | yes | yes (+ `raw_restricted`: prompts, raw model output) | operator scope |
| Create incident or run, cancel run, upload inputs | - | yes | - | yes | operator scope |
| Approve or reject | - | - | yes (not on own run; fresh interactive auth) | only with role reviewer | never |
| Kill switch on | - | yes | - | yes | - |
| Kill switch off, reconcile, onboarding, environments | - | - | - | yes | - |
| Private (security) events, tenant stream | - | - | - | yes | - |
| Public publication snapshots | anyone | anyone | anyone | anyone | anyone |

### 3.2 Idempotency and failure semantics at the API boundary

- Every POST requires `Idempotency-Key`. Keys live in `idempotency_keys(tenant_id, principal, key, request_sha256, status_code, response_ref, expires_at = +24 h)` (03 section 8.2), written in the **same transaction** as the command's state change. The cases are:
  - Same key and same canonical body: the stored response is replayed with `Idempotency-Replayed: true`.
  - Same key and a different body: `409 idempotency_key_reused`.
  - Same key while the first request is in flight: `409 idempotency_in_progress` with `Retry-After`.
- The cases above give these crash semantics:
  - Crash before commit: nothing happened, so the client retries with the same key.
  - Crash after commit but before the response: the retry replays the stored response.
  - The client never needs to guess.
- `createRun` additionally stores the key as `Run.request_key` (UNIQUE(tenant, requested_by, request_key)), so a duplicate start is rejected even after 24 h. A second start with a different key for the same incident is `409 active_run_exists` (partial unique index).
- Mutable resources use CAS. Commands carry `expected_version`, and a stale version answers `409 version_conflict` with `current_version`. Kernel transitions use CAS on (id, version, from-state); zero rows means `409 illegal_transition`.
- The API acknowledges a command, not its effect. `createRun` and `cancelRun` return 202. Progress arrives as events, and effects happen in jobs that are at-least-once with exactly-once effects only where a unique key plus a fencing token enforce them (03 section 8.1). The API never claims more.

### 3.3 Pagination, errors, limits

- Every `list*` operation takes `limit` (1-200, default 50) and an opaque `cursor`, and returns `{items, next_cursor}`. Ordering is newest first by UUIDv7, except event lists, which are ascending by `stream_seq`. There the cursor is the decimal `stream_seq`, which is a stable cursor because the sequence is gapless.
- There is one error body, `application/problem+json` (`Problem`, RFC 9457): `type`, `title`, `status`, `detail`, `instance`, `code`, `correlation_id`, `errors[]` (JSON pointers), `retry_after_s` and `current_version`. It never contains stack traces, SQL, file paths, secrets, diffs or logs.

| HTTP | Problem codes |
|---|---|
| 400 | `malformed_request`, `idempotency_key_missing` |
| 401 | `unauthenticated`, `auth_not_fresh` (re-authenticate before a verdict) |
| 403 | `forbidden`, `csrf_failed`, `verdict_channel_not_allowed`, `separation_of_duties` |
| 404 | `not_found` (also other tenant or project) |
| 409 | `version_conflict`, `illegal_transition`, `binding_mismatch`, `approval_expired`, `active_run_exists`, `incident_not_runnable`, `environment_quarantined`, `kill_switch_active`, `duplicate_name`, `idempotency_key_reused`, `idempotency_in_progress` |
| 413 | `payload_too_large` (uploads, 64 KiB) |
| 422 | `validation_failed`, `unsupported_adapter` |
| 429 | `rate_limited`, `queue_full` (tenant run-queue bound, R1 guard) |
| 503 | `service_unavailable`, `artifact_integrity_failed` |
| 500 | `internal_error`: only the correlation id. Tested paths must not produce it (P16 acceptance) |

Rate limits are proposals for P16 to measure: 60 POST/min per principal, 600 GET/min per principal and 60/min per IP on public endpoints. `X-Correlation-Id` is echoed or generated and stored as `Event.correlation_id` (OTel trace id, P07).

### 3.4 What a caller can never submit (D1-D14 at the boundary)

| Defect | Contract at the API |
|---|---|
| D1 | The API only relays kernel `GateResult` statuses. No endpoint accepts a gate status or evidence, and the UI never shows `pass` without evidence. |
| D2 | Onboarding drafts reuse kernel `PathPolicy` (can only add protected globs). Admission `scope-v1` is visible on each `PatchCandidate`. No API field names a file path to patch. |
| D3 | No endpoint accepts a diagnosed file, decision, tier or risk. Decisions and `DecisionInput` are read-only. The verdict body is only `{binding_sha256_seen, comment}` (test-enforced). |
| D4 | Scanner config is a pinned config unit, set through adapters, not the API. `.semgrep*` is protected by adapter defaults that a draft cannot remove. |
| D5 | Releases are read-only. No build parameters, images or Dockerfiles in any request. |
| D6 | `getEnvironmentLease` makes the lock visible. One active run per incident (409). Namespaced runtime resources. |
| D7 | The verdict is bound to `binding_sha256`. `getCandidateDiff` returns `X-Content-SHA256` equal to `ApprovalBinding.candidate_diff_sha256`, so the client can prove that the displayed diff is the approved one. |
| D8 | Release statuses are returned verbatim, including `UNVERIFIED`. The API never moves a Release; it can only set the kill switch or request an abort through `cancelRun`. |
| D9 | Jobs, leases and attempts are visible. Cancel semantics follow the state machines. |
| D10 | `Idempotency-Key`, server UUIDv7 ids, `request_key`, content hashes. |
| D11 | Research numbers come only from sealed snapshots with `stale` / `withdrawn` flags, and metrics carry their own status and denominator. Unknown is `null`, never `0`. |
| D12 | Evaluator roles are rejected on upload and never served. `evaluator_only` snapshots are never served by this API. |
| D13 | `getVersion` returns `contracts_sha256`. `getRunContext` shows the 11 pinned config units with byte hashes. Behaviour changes only through a new `ProjectSpec` version. |
| D14 | Request DTOs are closed (`additionalProperties: false`), and a test bans `fault_id`, `candidate_kind`, `oracle*`, `hidden_tests`, `expected_symptom` and command-like names. Manual incident `expected`/`actual` text is untrusted plain text. |

## 4. Events

### 4.1 Catalogue

`contracts/v1/event_catalog.json` covers each of the 38 kernel `Event.event_type` values, in enum order. Every entry has a category, stream types (the ordering key), producers (state-machine owners), consumers, the subject kind with its schema `$ref`, the payload schema (`event.schema.json#/$defs/EventData`) and which `EventData` fields are set. It also lists the producer idempotency-key template, the kernel transitions that emit it, visibility, retention and any related kernel issues. A scratch generator built the catalogue from `state_machines.json`, so transition ids and owners cannot drift. The tests re-derive them.

| Event types | Stream (ordering key) | Producers | Category |
|---|---|---|---|
| `run.requested`, `run.state_changed`, `run.cancel_requested`, `run.stalled` | run | API (R1, R13, R14, R21, R22), detector (R2), worker, release worker (R17, R18), reaper (R15, R16, R20, R24) | state / audit |
| `context.frozen`, `baseline.recorded`, `provider.call_recorded`, `diagnosis.recorded`, `candidate.recorded`, `gate.completed`, `decision.recorded`, `selection.recorded` | run | worker | state (`provider.call_recorded`: audit) |
| `approval.requested`, `approval.decided`, `approval.expired`, `approval.invalidated`, `approval.consumed` | run | worker (A1), API (A2, A3, A7), reaper (A4-A6), release worker (A8, A9) | state |
| `release.state_changed`, `release.cutover_intent`, `release.effect_applied`, `release.verification_recorded` | run | release worker only | state |
| `job.claimed`, `job.state_changed`, `job.lease_lost` | run (tenant for `maintenance.reap`) | worker, API (J1a, J3), detector (J1d), reaper (J9, J10) | state / audit |
| `lease.acquired`, `lease.released` | environment | release worker | state |
| `environment.kill_switch_changed`, `environment.quarantined`, `environment.reconciled` | environment | API (switch, reconcile), release worker (quarantine) | audit / state |
| `incident.opened`, `incident.deduplicated` | project | detector, API | state / audit |
| `incident.state_changed` | run (when caused by a run transition, same transaction) or project (dismissal) | all owners | state |
| `integrity.violation`, `artifact.integrity_failed`, `lease.stale_write_rejected`, `approval.binding_mismatch` | run / project / environment | worker, release worker, API | **security** (private, permanent) |
| `snapshot.sealed`, `snapshot.withdrawn` | tenant / project | offline evaluator (**no write path in kernel-v1, API-4**) | audit |

Consumers:
- `console_ui`, through the API SSE endpoint; display only.
- `offline_evaluator`, which reads terminal study-run streams for timing and provenance.
- `security_audit`, an admin query over security and environment audit events.

### 4.2 Delivery semantics

- **Write:** exactly once per state change. The Event row is inserted in the same transaction as the change (transactional outbox). `stream_seq` comes from the `EventStreamHead` row lock (S-G10): gapless, in commit order, per stream. `Event.idempotency_key` is UNIQUE per stream, so a retried producer transaction cannot emit twice. The exception is a security event about a *rejected* write (`approval.binding_mismatch`, `lease.stale_write_rejected`), which must be written in a separate audit transaction because the rejected one rolled back (API-5).
- **Read:** at least once. The dedupe key is `(stream.type, stream.id, stream_seq)`, which is also the SSE id and is equivalent to `Event.id`.
- **Ordering:** total within a stream, none across streams. `occurred_at` is the DB clock and only a hint; use `causation_id` for causality.
- **Events are never commands.** No component changes state because it consumed an event; work is driven only by Job rows claimed with `FOR UPDATE SKIP LOCKED`. Duplicate delivery therefore cannot duplicate an effect.
- **Content:** ids, states, codes, digests and a detail of at most 500 characters. Never diffs, logs, prompts, model output, secrets, fault ids or labels.

### 4.3 SSE protocol (`streamEvents`)

```text
GET /v1/streams/{stream_type}/{stream_id}/sse      Accept: text/event-stream
retry: 3000

id: run:01a1ee56-5e02-7002-8ccc-cccccccccccc:2
event: run.state_changed
data: {"kind":"Event", ... one Event object per line (event.schema.json) ...}

: hb
```

- **Resume:** with the `Last-Event-ID` header (EventSource sends it on reconnect) or with `after_seq` on the first connection. The server sends every event with `stream_seq` greater than that value, in order, then live events.
- **Live delivery:** the server polls the outbox table by `stream_seq`. `LISTEN/NOTIFY` may be used only as a wake-up hint, never as the source of truth (03 section 8.6 rejects a global cursor because sequence values are allocated before commit).
- **Heartbeat:** every 15 s.
- **Bounds:** these are proposals for P16 to measure:
  - 3 streams per session and 200 per instance (429 `rate_limited` beyond that).
  - A replay backlog of at most 1000 events, after which the server closes the stream and the client pages with `listStreamEvents`.
  - A connection lifetime of at most 15 min.
- **Authorization:** checked at subscription and again at every reconnect. The server closes the stream when the session expires or the role is revoked. Private events go to admins only.

## 5. Sequence: incident -> run -> gates -> decision -> approval -> release -> promote or roll back

The numbers in brackets refer to transitions in `state_machines.json`. Every `tx` is one PostgreSQL transaction that also inserts its Event rows (outbox).

```mermaid
sequenceDiagram
    autonumber
    actor Op as Operator (browser)
    actor Rv as Reviewer (browser)
    participant API as Control plane API
    participant DB as PostgreSQL (state, jobs, outbox)
    participant W as Worker supervisor
    participant RN as Isolated runner (network none)
    participant LLM as Model endpoint
    participant RW as Release worker
    participant ENV as Lab environment (Docker)

    Op->>API: POST /v1/projects/{project_id}/incidents (Idempotency-Key)
    API->>DB: tx: Incident OPEN, event incident.opened (project stream)
    API-->>Op: 201 Incident
    Op->>API: POST /v1/incidents/{incident_id}/runs (Idempotency-Key K, RunRequest)
    API->>DB: tx [R1, J1a]: Run QUEUED (request_key K), Job run.prepare, Incident REPAIRING, run.requested
    API-->>Op: 202 Run and Location
    Op->>API: GET /v1/streams/run/{run_id}/sse
    W->>DB: claim run.prepare FOR UPDATE SKIP LOCKED [J2], job lease token t1
    W->>W: acquire pinned commit without executing repository code, SourceManifest, freeze RunContext
    W->>DB: tx [R4]: SourceManifest, RunContext, Job run.baseline, context.frozen
    W->>RN: baseline V1, V2, V3 on the unpatched tree
    RN-->>W: JUnit reports, executed-test inventory, scan report (artifacts by sha256)
    W->>DB: tx [R5]: 3 baseline GateResults, Run.baseline, Job run.diagnose, baseline.recorded
    W->>LLM: diagnose() with LlmCall intent row first, bounded retries, no tools
    W->>DB: tx [R7]: Diagnosis (diagnosed_file resolved in the manifest), Job run.draft
    W->>LLM: draft_patches()
    W->>DB: tx [R8]: PatchCandidates with scope-v1 admission, one candidate.validate Job each
    loop each admissible candidate, bounded by max_concurrent_validations
        W->>RN: V0 to V3 in containers prefixed with the run resource_namespace
        RN-->>W: positive evidence
        W->>DB: GateResult and gate.completed
    end
    W->>DB: tx [R9] then run.decide: DecisionInputs, Decisions (B3 decide-v1), CandidateSelection
    alt every candidate REJECT, or release_mode disabled or pr_only
        W->>DB: tx [R12]: Run COMPLETED (NO_ACCEPTABLE_CANDIDATE or NOT_RELEASED), Incident UNRESOLVED
    else selected AUTO_APPLY and release_mode auto_apply_lab
        W->>DB: tx [R11]: Run RELEASING, Job release.execute
    else ESCALATE, or AUTO_APPLY under approval_required
        W->>DB: tx [R10, A1]: Run AWAITING_APPROVAL, Approval PENDING with binding and binding_sha256
        API-->>Rv: SSE approval.requested
        Rv->>API: GET /v1/approvals/{approval_id} and GET /v1/candidates/{candidate_id}/diff
        Rv->>API: POST /v1/approvals/{approval_id}/approve (binding_sha256_seen, CSRF, Idempotency-Key)
        API->>DB: tx [A2, R13, J1a]: Approval APPROVED, Run RELEASING, Job release.execute
        API-->>Rv: 200 Approval
    end
    RW->>DB: claim release.execute, lock Environment row, EnvironmentLease token T [L0], lease.acquired
    RW->>DB: tx [A8, L1]: preflight recheck ok, Approval CONSUMED, Release BUILDING
    RW->>ENV: isolated build (network none, read-only seed cache), image recorded by digest
    RW->>ENV: smoke candidate on an ephemeral port with no traffic
    RW->>DB: tx [L5]: cutover_intent_at and release.cutover_intent (token T, both digests) committed first
    RW->>ENV: switch to the candidate digest
    RW->>DB: tx [L9]: MONITORING, release.effect_applied
    loop health window, every check_interval_s
        RW->>ENV: readiness, owner probes, metrics
        RW->>DB: Observation
    end
    alt every check ok
        RW->>DB: tx [L10, L11, R17]: PROMOTED with Verification, Environment.current, Run COMPLETED PROMOTED, Incident RESOLVED, lease.released
    else breach, missing telemetry, kill switch or any exception
        RW->>DB: tx [L12]: ROLLING_BACK with RollbackRecord
        RW->>ENV: switch back to the baseline digest (never git reset or checkout)
        alt baseline digest verified serving
            RW->>DB: tx [L13, R17]: ROLLED_BACK, Run COMPLETED ROLLED_BACK, Incident UNRESOLVED, lease.released
        else not verifiable after 3 attempts
            RW->>DB: tx [L14, R18]: UNVERIFIED, Environment quarantined and kill switch on, Run FAILED release_unverified
        end
    end
```

REJECT happens before any release (R12), and rollback happens only after cutover (L12-L14). They are separate records, as `AGENTS.md` requires.

## 6. Sequence: interrupted worker recovery

```mermaid
sequenceDiagram
    autonumber
    participant W1 as Worker W1
    participant W2 as Worker W2
    participant DB as PostgreSQL
    participant RP as Reaper (maintenance.reap)
    participant RN as Runner containers
    participant RW1 as Release worker RW1
    participant RW2 as Release worker RW2
    participant ENV as Lab environment

    Note over W1,RN: Part 1, a worker dies while validating
    W1->>DB: claim candidate.validate [J2], job lease token 41, attempts 1
    W1->>RN: run V2 in a container labelled with the run namespace and token 41
    Note over W1: W1 is killed or the laptop sleeps, heartbeats stop
    RP->>DB: lease expired plus 15 s grace [J9]: job QUEUED again with backoff, job.lease_lost
    RP->>RN: remove only containers labelled with this job and token 41
    W2->>DB: claim the same job [J2], token 57, attempts 2
    W2->>RN: run the gate again as a new attempt (GateResult unique per run, subject, gate, attempt)
    W1->>DB: wakes up, first statement of its write tx is SELECT job WHERE token 41 FOR UPDATE
    DB-->>W1: 0 rows, rollback, stop (self-fenced)
    W1->>DB: separate audit tx lease.stale_write_rejected (API-5)
    W2->>DB: tx [J4]: GateResult, gate.completed, Job SUCCEEDED (token 57 matches)
    Note over RP,DB: if attempts were exhausted instead [J10, R20] Run FAILED worker_lost, Incident UNRESOLVED
    Note over RP,DB: a non-terminal run with no job, approval or release is re-enqueued by stall detection, run.stalled

    Note over RW1,ENV: Part 2, a release worker dies after the cutover intent
    RW1->>DB: tx [L5]: release.cutover_intent with environment lease token 90 and both digests
    RW1->>ENV: switch to the candidate
    Note over RW1: RW1 dies during MONITORING
    RP->>DB: job lease expired [J9]: release.execute QUEUED again
    RW2->>DB: claim release.execute, environment lease expired, take over with token 113 [L20 RECONCILING]
    RW2->>ENV: inspect the running digest and labelled objects
    alt cutover_intent_at is null
        RW2->>DB: tx [L16]: ABORTED, labelled candidate resources removed
    else intent recorded and not verified as promoted
        RW2->>DB: tx [L17]: ROLLING_BACK, interrupted window counts as incomplete, never passed
        RW2->>ENV: switch to the baseline digest
        RW2->>DB: tx [L13] ROLLED_BACK verified, or [L14] UNVERIFIED and quarantine
    end
    RW1->>ENV: if it wakes, re-checks token 90 with a 20 s margin before any Docker call, sees 113, stops
    Note over RW1,ENV: residual risk, a frozen worker can perform one stale Docker action between its check and the call (03 section 8.3)
```

The API side of recovery is read-only. Operators watch `job.lease_lost`, `run.stalled` and `release.state_changed RECONCILING` on the run stream, and see the lease on `getEnvironmentLease`. `cancelRun` during RECONCILING only sets `abort_requested_at`, because a rollback is never interrupted (J8 guard).

## 7. Sequence: concurrent runs contending for one target lock

```mermaid
sequenceDiagram
    autonumber
    actor OpA as Operator A
    actor OpB as Operator B
    participant API as Control plane API
    participant DB as PostgreSQL
    participant RWa as Release worker (job A)
    participant RWb as Release worker (job B)
    participant ENV as Lab environment

    OpA->>API: POST /v1/incidents/{i1}/runs (key kA)
    API->>DB: tx [R1]: run A QUEUED
    OpA->>API: same request again with key kA (network retry)
    API-->>OpA: 202 replay of the stored response, Idempotency-Replayed true
    OpB->>API: POST /v1/incidents/{i1}/runs (key kB, same incident)
    API-->>OpB: 409 active_run_exists (one non-terminal run per incident)
    OpB->>API: POST /v1/incidents/{i2}/runs (key kB2, other incident, same environment)
    API->>DB: tx [R1]: run B QUEUED
    Note over DB: A and B validate concurrently in separate namespaces (no lock), bounded per project
    Note over DB: A reaches RELEASING via auto_apply_lab. B reaches RELEASING after approval against baseline digest D0
    RWa->>DB: tx: lock Environment row, no unexpired lease, lease token 120 [L0] Release A PLANNED
    RWb->>DB: tx: lock Environment row (waits for A's tx), lease held by job A
    DB-->>RWb: cannot acquire, no Release row inserted
    RWb->>DB: requeue release.execute with not_before (today J5, which consumes an attempt, API-6)
    RWa->>ENV: build, smoke, cutover intent, switch, health window
    RWa->>DB: tx [L11]: PROMOTED, Environment.current D1, lease.released
    RWb->>DB: claim again, lease token 131 [L0] Release B PLANNED
    RWb->>DB: preflight recheck, running digest D1 differs from expected_baseline_digest D0
    RWb->>DB: tx [L2, A9, R17]: ABORTED baseline_drift, Approval INVALIDATED baseline_changed, Run B COMPLETED RELEASE_ABORTED
    Note over OpB,API: B's incident is UNRESOLVED. A new run must be validated and approved against D1. An approval never carries over to another baseline
```

The backstops behind the lease are partial UNIQUE(environment_id) WHERE the Release is non-terminal, the fencing token on every Release write, and the `io.autoimmune.lease_token` label on every Docker object. This is the structural answer to D6: concurrent CLI runs with global container names contaminated recorded results.

## 8. Data retention per entity class

Classes and defaults come from 02 section 3 (`RetentionClass`). The 90-day and 30-day values are proposals awaiting sign-off (02 section 7b). "Run-scoped" means `study` when `Run.purpose` is `study`/`study_ablation`, else `operational`. An `operational` object referenced by a sealed snapshot is kept as long as the snapshot.

| Data | Class | Kept | Served by this API |
|---|---|---|---|
| ProjectSpec versions, TargetAdapterManifest, PolicyVersion, Environment (history in events), EventStreamHead | `permanent` | never deleted | yes (read) |
| Run, RunContext, SourceManifest, Diagnosis, LlmCall, PatchCandidate, CandidateSelection, GateResult, DecisionInput, Decision, Approval, Release | run-scoped | study: until study end + 1 year. operational: 90 days after the run is terminal | yes (read) |
| Incident, Observation | `operational` (`study` when linked to a study run) | as above | yes (read) |
| Job | Jobs row class | 30 days after terminal (Events keep the audit trail; 02 section 3) | yes (read) |
| EnvironmentLease | `operational` | current row only | yes (read) |
| Event | follows its stream: run stream = the run's class; environment/project/tenant streams `permanent`; category `security` always `permanent` | see class | yes (members; private events to admins) |
| ResearchSnapshot, ProtocolVersion, ProtocolDeviation | `permanent` | never deleted | team_private and public_ok only. evaluator_only never |
| Evaluator catalogue (BenchmarkCase, StudyAttempt, OracleLabel, Adjudication, BlindMapping, ...) and evaluator artifact roles | `evaluator_restricted` | evaluator store only, study end + 1 year | **never** (D12) |
| Artifacts `diff`, `gate_log`, `test_report`, `test_inventory`, `scan_report`, `build_log`, `build_output`, `image_manifest`, `source_manifest`, referenced `test_source` | class of the owning run or incident | as owner | allowlisted download (operator/reviewer) |
| Artifacts `prompt`, `raw_model_output`, `raw_diff` | class of the owning run, redaction `raw_restricted` | as owner | admin download only, never public |
| Artifacts `capability_report`, `config` (pinned config units) | `permanent` (referenced by ProjectSpec / RunContext) | never deleted | admin |
| Snapshot artifacts (`snapshot_table`, `dataset_members`, `dataset_exclusions`, `analysis_output`, `protocol_document`, `analysis_plan`, `export`) | `permanent` | never deleted | through snapshot views only |
| API: `idempotency_keys` | API-owned | 24 h (createRun keeps `Run.request_key` with the run) | no |
| API: sessions | API-owned | idle 30 min, absolute 8 h. Only `session_ref_sha256` survives, inside `Approval.reviewer.authn` | no |
| OnboardingRequest (kernel kind, API-1 closed) | `operational` | 90 days (a passed check is preserved in `ProjectSpec.registration`) | yes |
| API: unreferenced uploads (`uploadInputArtifact`) | API-owned | eligible for purge after 24 h once P04 defines the purge procedure (API-7) | no |
| API: request logs | `operational` | 30 days, redacted (no bodies, cookies or tokens; correlation ids only) | no |
| API: rate-limit counters, SSE connection state | memory | not persisted | no |
| Workspaces and runner scratch | ephemeral | deleted at job end, never referenced by an ArtifactRef | no |
| Static UI fallback, legacy file `frontend/public/data/evidence_snapshot.json` | `legacy_unsealed_export` (team build only, banner; never public) | in git | served by the frontend, not the API |
| Static UI fallback, new: `frontend/public/data/research/` (index.json + ResearchSnapshotView items) | sealed publication/analysis snapshot views, digest-verified | in git (exported) | served by the frontend, not the API |

Purge is not specified in the kernel: runtime roles are INSERT + SELECT on insert-only tables and a trigger rejects DELETE (API-7). Until P04 defines a purge owner, nothing is deleted. Retention here is a ceiling, not a promise of deletion.

## 9. Schema evolution and versioning of the API

- The path prefix `/v1` pairs with the kernel-v1 bundle. Response bodies are kernel objects, which are closed (`additionalProperties: false`), so **any** change to a returned kind is a new kernel bundle (`contracts/v2/`) and a new API path prefix. Stored rows are never rewritten (02 section 1).
- API-only DTOs (Problem, RunRequest, VerdictRequest, pages, ...) are also closed. Additive changes bump `info.version` and need integration-owner review plus green contract tests. Breaking changes go to `/v2`.
- `getVersion` exposes `contracts_sha256` (sha256 over the sorted `(path, sha256)` list of `contracts/v1/*`) and the accepted `schema_version` per kind, so the UI and P19 can show exactly which contract produced a page.

## 10. Kernel issues found (status after the 2026-11-19 integration review; the consolidated register is [KERNEL_ISSUES.md](KERNEL_ISSUES.md))

| Id | Severity | Issue | Proposal |
|---|---|---|---|
| API-1 | high | **[CLOSED: OnboardingRequest kernel kind, job_kind project.check, project.* event types]** Onboarding has no kernel home. `ProjectSpec` may only exist after `registration.capability_check.result = passed` ("worker's CapabilityCheck"), but `Job.job_kind` has no capability-check kind, no kind holds a pending request, and `Event.event_type` has no project/spec events. | kernel-v2: `job_kind project.check`, an `OnboardingRequest` kind (or Job + artifact), events `project.spec_registered`, `onboarding.check_completed`. v1 API: `OnboardingRequest` is an API-only DTO, polled. |
| API-2 | high | **[CLOSED: Run.request (RunRequestRecord) + reference check run_request_bound]** Caller-selected run parameters (diag_mode, patch_mode, scripted diffs, research_tag) have no field on `Run` between R1 (API) and R4 (worker freezes RunContext). `JobPayload` is references only. | Add `Run.request` (a RuntimeArtifactRef of the canonical RunRequest, role `config`) or a `RunRequest` kind. |
| API-3 | medium | **[CLOSED for v1: environment.created, policy.status_changed, project.spec_registered; environment.release_mode_changed reserved (no v1 operation changes release_mode)]** No audit event types for security-relevant configuration: Environment create, `release_mode` change (for example to `auto_apply_lab`), PolicyVersion status changes (frozen, active_runtime), ProjectSpec registration, Observation recorded (health-window progress over SSE), release abort request (v1 reuses `run.cancel_requested`). | Add event types in v2. v1 API exposes no release-mode change at all. |
| API-4 | medium | **[OPEN (medium, v2): no runtime writer for snapshot.* events]** `snapshot.sealed` / `snapshot.withdrawn` are runtime-plane Events, but the only ResearchSnapshot writer is the offline evaluator, which is read-only on the runtime schema (03 section 8.9). No owner can write them, and there is no withdrawal record kind, so `withdrawn` (and part of `stale`) has no writable source. | A reviewed "publish snapshot" import step owned by the API (admin) or a research-plane event table. |
| API-5 | medium | **[CLARIFIED: separate audit transaction; writers are the API (approval.binding_mismatch) and the new lease holder or reconciler (lease.stale_write_rejected), never a self-fenced worker]** The general rule says every transition writes its event in the same transaction. Security events about *rejected* writes (`approval.binding_mismatch`, `lease.stale_write_rejected`) cannot be: their transaction is rolled back, and a self-fenced worker "commits nothing more". | Explicit rule: separate best-effort audit transaction; the API writes approval.binding_mismatch, the new lease holder or the reconciler writes lease.stale_write_rejected (m2). |
| API-6 | medium | **[REWRITTEN (m9) and partly CLOSED: lease released in every terminal transaction]** Lease contention at L0 is unspecified and a busy environment is not a JobError category. `release.execute` has `max_attempts` 5 (03 section 3 retry matrix), so J5 backoff totals about 10+20+40+80 = 150 s before DEAD, versus a health window of up to 3600 s held by another release. A waiting job can therefore go DEAD and R24 fails its run as worker_lost or infra_error. | Add JobError category `lease_busy` that re-queues without consuming an attempt (bounded by a wall-clock limit) in v2; until then P05 waits for the lease before claiming (`not_before` = lease expiry). |
| API-7 | medium | **[OPEN (medium): no deletion in v1; purge job + artifact.purged proposed for v2]** Retention vs immutability: operational retention needs deletion, but runtime roles are INSERT + SELECT and a trigger rejects UPDATE/DELETE. No purge owner, role or procedure exists. Purging a run stream while keeping its security events leaves gaps in a "gapless" stream. | P04: a separate purge role and procedure (snapshot-reference check, tombstone count per stream). |
| API-8 | low | **[CLOSED (C7): all docs name contracts/v1/openapi.yaml and tests/contracts/]** Naming: 02 section 7a names the API file `contracts/v1/openapi.yaml` and the test folder `tests/contracts/`; this package was assigned `contracts/v1/openapi.yaml` and `tests/contracts/`. | Owner picks one and updates 02 section 7a. |
| API-9 | low | **[CLOSED (m1): tests accept PROPOSED or FROZEN with one consistent marker; the freeze itself waits for SIGNOFF.md]** Kernel files say "PROPOSED for P02 integration sign-off (not frozen until the owner approves)" (`event.schema.json` `x-status`, 02/03 headers), while this task treats the kernel as FROZEN. | Resolve the status label at sign-off. |
| API-10 | low | **[OPEN (low, v2): EventData.artifact_sha256]** `EventSubject.id` is a Uuid, so `artifact.integrity_failed` cannot name the artifact (sha256) except in free-text `detail`. | `EventData.artifact_sha256` (nullable) in v2. |
| API-11 | low | **[PARTLY CLOSED: R18/R25 state the Incident effect; an incident machine stays v2]** The Incident lifecycle is not machine-checked (03 section 6), so the API dismissal (OPEN or UNRESOLVED to DISMISSED) has no transition id and no owner check. | Add an `incident` machine. |
| API-12 | low | **[CLOSED: OnboardingRequest represents a project before its first ProjectSpec]** There is no Project registry kind. Project identity exists only as ProjectSpec versions (slug/display_name per version), so a project that has never passed onboarding cannot exist (ties to API-1). | Accept, or add a minimal `Project` kind in v2. |
| API-13 | low | **[CLOSED: role legacy_source => retention permanent (schema rule)]** `RetentionClass` and 02 section 3 say legacy source files are `permanent`, but the `ArtifactRef` rule forces role `legacy_source` into store evaluator with retention `evaluator_restricted` (study end + 1 year). | Decide which wins. Raw history must stay immutable and preserved. |
| API-14 | low | **[OPEN (low): mapped in event_catalog.json]** State-machine trigger names overlap the `event_type` namespace but differ (`approval.approved` vs `approval.decided`, `candidates.recorded` vs `candidate.recorded`, `approval.binding_stale` vs `approval.invalidated`, `release.planned` vs `release.state_changed`). | Rename triggers (for example a `t:` prefix) or add an explicit `event_type` per transition. `event_catalog.json` maps them for now. |

## 11. Validation (executed 2026-11-19)

Commands were run from the repository root with `PYTHONPATH=.venv/Lib/site-packages "/c/Program Files/Python312/python.exe" -B` (jsonschema 4.26.0, PyYAML 6.0.3, pytest 9.2.0). No server, database or Docker was involved, because nothing here is implemented.

**Superseded on 2026-11-19 by the integration review.** Current result of the whole contract suite (repository command): `PYTHONPATH=.venv/Lib/site-packages "/c/Program Files/Python312/python.exe" -B -m pytest tests/contracts -q` -> 1175 passed, exit 0. The OpenAPI document now has 66 operations (17 POST, 49 GET; 6 unauthenticated: 5 public GET plus `login`). The table below is the original draft's record.

| Check | Result |
|---|---|
| `-m pytest tests/contracts/test_openapi_v1.py -q -p no:cacheprovider` | `26 passed` |
| Mutation check (scratch script, 16 injected defects in scratch copies of `contracts/v1`): missing Idempotency-Key, broken kernel `$ref`, duplicate YAML key, unquoted timestamp, invalid example, tampered example hash, service token on a verdict, `decision` field in a verdict body, worker transition claimed by the API, non-problem error body, list without cursor, anonymous mutation, public POST, catalogue missing an event, wrong category, wrong producer | each defect made the targeted test(s) fail |
| Synthetic Event example validated against `event.schema.json` through the local registry; `content_sha256` recomputed with canonical JSON v1 | 0 errors |
| Contract size | 57 paths, 60 operations (11 POST, 49 GET, 5 public), 20 paginated lists, 12 validated examples, 562 `$ref`s in the OpenAPI document (147 into kernel files) |
| `-m pytest -q -m "not docker"` (whole suite, run once while other P02 tasks were writing files) | `5 failed, 712 passed, 4 skipped, 16 deselected`. The 5 failures are all in `tests/contracts/test_contracts_v1.py`, a parallel P02 task's file that expects `contracts/v1/fixtures/synthetic/` (not yet present). None are in this task's files. |

Not verified: whether FastAPI/pydantic can generate this exact document (they are not installed), real SSE behaviour, latency, rate limits, and every behavioural guard described in prose (SoD, freshness, preflight recheck). Those are P16/P05/P08 acceptance tests.
