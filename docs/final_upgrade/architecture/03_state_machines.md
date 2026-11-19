# 03 State machines, transition ownership and failure semantics (kernel-v1)

> **Status: PROPOSED for P02 integration sign-off. Not frozen, not approved.** Written 2026-11-19 by an AI agent. `contracts/v1/state_machines.json` is the normative, machine-readable source; the diagrams and tables below are generated from it. Nothing here was executed against PostgreSQL or Docker (*not verified*: P04, P05, P08 own those acceptance tests).

## 1. Owners and general rules

| Owner | Role and fencing |
|---|---|
| `control_plane_api` | FastAPI control plane. Executes authenticated commands only (no Docker socket, no repository code, no model egress). Fenced by CAS on version/status. |
| `detector` | Detector loop in the worker supervisor (Observation/Incident producer). CAS only. |
| `worker` | Trusted worker supervisor executing a job while holding that job's lease. Every write transaction first re-checks (job id, RUNNING, lease token) FOR UPDATE. |
| `release_worker` | Release handler holding the environment lease. **Logical owner only (M4):** it runs as the `release.execute` / `release.reconcile` job kinds inside the worker process, with DB role `ai_worker`; there is no separate container or `ai_release` role in v1. Every Release write and every Docker mutation is fenced by the environment lease token, except the API's abort flag (below). |
| `reaper` | Periodic maintenance.reap job: lease expiry, approval expiry/staleness, stall detection, labelled resource cleanup, enqueueing `release.reconcile` for a Release whose release job is DEAD (J1e) and, after 3 dead reconcile jobs, ending the Release UNVERIFIED under a newly acquired lease token (L22.*). It never cuts over, promotes or rolls back. Idempotent; CAS otherwise. |

- Every transition is ONE database transaction: CAS on (id, version, from-state), the state change, its new facts, the next job(s) and the Event row (transactional outbox). Zero rows updated => 409 illegal_transition / version_conflict, nothing else is written.
- Exactly one owner component may perform a given transition (from, to, event).
- Terminal states have no outgoing transitions; terminal rows are immutable (DB trigger).
- Job execution is at-least-once. An effect is exactly-once only where a unique key plus the fencing token enforce it; Docker side effects and model calls are not exactly-once (idempotent ensure operations, reconciliation, LlmCall intent rows).
- The only strict lock is the EnvironmentLease (one per environment). Runs are isolated by resource_namespace; one non-terminal Run per incident (partial unique index).
- **Release fencing exception (C4).** The API's only Release write is `UPDATE releases SET abort_requested_at = now() WHERE id = :id AND abort_requested_at IS NULL AND status NOT IN (terminal)`. It does not change version or status, is not a transition and is not lease-fenced. Every other Release write is lease-fenced.
- Recovery (D9): every non-terminal Release state has a lease-takeover edge (L20.*) and a reaper bound-exhausted edge to UNVERIFIED (L22.*); every Run state in which a job executes has a reaper-owned exit (R20.*, R24, R25). Contract tests `test_every_non_terminal_release_state_recovers_from_job_death` and `test_every_run_state_with_an_executing_job_has_a_reaper_exit` enforce this.

## 2. Run

Entity `Run` (`contracts/v1/run_context.schema.json#/$defs/Run`), field `status`. Initial `QUEUED`; terminal `COMPLETED`, `FAILED`, `CANCELLED`.

```mermaid
stateDiagram-v2
    [*] --> QUEUED : R1/R2 created
    QUEUED --> PREPARING : R3 job.claimed run.prepare (worker)
    PREPARING --> VALIDATING_BASELINE : R4 context.frozen (worker)
    VALIDATING_BASELINE --> DIAGNOSING : R5 baseline.reproduced (worker)
    VALIDATING_BASELINE --> FAILED : R6 baseline.rejected (worker)
    DIAGNOSING --> DRAFTING : R7 diagnosis.recorded (worker)
    DRAFTING --> VALIDATING : R8 candidates.recorded (worker)
    VALIDATING --> DECIDING : R9 validation.completed (worker)
    DECIDING --> AWAITING_APPROVAL : R10 decision.requires_approval (worker)
    DECIDING --> RELEASING : R11 decision.auto_apply_lab (worker)
    DECIDING --> COMPLETED : R12 decision.no_release (worker)
    AWAITING_APPROVAL --> RELEASING : R13 approval.approved (control_plane_api)
    AWAITING_APPROVAL --> COMPLETED : R14 approval.rejected (control_plane_api)
    AWAITING_APPROVAL --> COMPLETED : R15 approval.expired (reaper)
    AWAITING_APPROVAL --> COMPLETED : R16 approval.binding_stale (reaper)
    RELEASING --> COMPLETED : R17 release.terminal (release_worker)
    RELEASING --> FAILED : R18 release.unverified (release_worker)
    RELEASING --> FAILED : R24 release.job_dead_before_plan (reaper)
    RELEASING --> FAILED : R25 release.reconcile_exhausted (reaper)
    QUEUED --> CANCELLED : R21 run.cancel (control_plane_api)
    AWAITING_APPROVAL --> CANCELLED : R22 run.cancel (control_plane_api)
    PREPARING --> FAILED : R19 stage.failed (worker)
    PREPARING --> FAILED : R20 job.dead (reaper)
    PREPARING --> CANCELLED : R23 cancel.observed (worker)
    VALIDATING_BASELINE --> FAILED : R19 stage.failed (worker)
    VALIDATING_BASELINE --> FAILED : R20 job.dead (reaper)
    VALIDATING_BASELINE --> CANCELLED : R23 cancel.observed (worker)
    DIAGNOSING --> FAILED : R19 stage.failed (worker)
    DIAGNOSING --> FAILED : R20 job.dead (reaper)
    DIAGNOSING --> CANCELLED : R23 cancel.observed (worker)
    DRAFTING --> FAILED : R19 stage.failed (worker)
    DRAFTING --> FAILED : R20 job.dead (reaper)
    DRAFTING --> CANCELLED : R23 cancel.observed (worker)
    VALIDATING --> FAILED : R19 stage.failed (worker)
    VALIDATING --> FAILED : R20 job.dead (reaper)
    VALIDATING --> CANCELLED : R23 cancel.observed (worker)
    DECIDING --> FAILED : R19 stage.failed (worker)
    DECIDING --> FAILED : R20 job.dead (reaper)
    DECIDING --> CANCELLED : R23 cancel.observed (worker)
    COMPLETED --> [*]
    FAILED --> [*]
    CANCELLED --> [*]
```

| Id | From -> To | Event | Owner | Guard | Same transaction | Fenced by |
|---|---|---|---|---|---|---|
| R1 | (none) -> QUEUED | `run.requested` | control_plane_api | Idempotency-Key; incident OPEN or UNRESOLVED; no non-terminal run for the incident; tenant queue bound (else 429 queue_full) | insert Run + Job run.prepare; Incident -> REPAIRING | cas |
| R2 | (none) -> QUEUED | `incident.auto_run` | detector | DetectionPolicy.auto_run; same guards as R1 | as R1, created_by service:detector | cas |
| R3 | QUEUED -> PREPARING | `job.claimed:run.prepare` | worker | worker claimed the run.prepare job | Run.started_at | job_lease |
| R4 | PREPARING -> VALIDATING_BASELINE | `context.frozen` | worker | SourceManifest acquired without executing repository code and without evaluator paths; RunContext valid against the schema and sealed; V1 has >= 1 reproducer test id | insert SourceManifest + RunContext; Run.run_context_id/sha256; Job run.baseline | job_lease |
| R5 | VALIDATING_BASELINE -> DIAGNOSING | `baseline.reproduced` | worker | baseline V1 = fail(tests_failed), V2 = pass, V3 = pass with coverage_complete (S-G1) | Run.baseline pinned refs; Job run.diagnose | job_lease |
| R6 | VALIDATING_BASELINE -> FAILED | `baseline.rejected` | worker | baseline V1 did not fail with tests_failed, V2 did not pass, or V3 inconclusive | RunFailure non_reproducing_reproducer \| baseline_suite_failing \| baseline_scan_inconclusive; zero LlmCall rows; Incident -> UNRESOLVED | job_lease |
| R7 | DIAGNOSING -> DRAFTING | `diagnosis.recorded` | worker | Diagnosis committed (ok or unknown) with all its LlmCall rows; live attempts within max_calls_per_run | Job run.draft | job_lease |
| R8 | DRAFTING -> VALIDATING | `candidates.recorded` | worker | >= 1 PatchCandidate committed; scope-v1 admission computed for each | one Job candidate.validate per admissible candidate; not_run(inadmissible_candidate) GateResults for the rest | job_lease |
| R9 | VALIDATING -> DECIDING | `validation.completed` | worker | the worker completing the last candidate.validate (run row FOR UPDATE) sees a final GateResult for every planned gate of every candidate | Job run.decide | job_lease |
| R10 | DECIDING -> AWAITING_APPROVAL | `decision.requires_approval` | worker | selected candidate is ESCALATE, or AUTO_APPLY under release_mode approval_required; deploy_allowed; kill switch off | DecisionInputs, Decisions, CandidateSelection; Approval PENDING (binding computed from pinned objects) | job_lease |
| R11 | DECIDING -> RELEASING | `decision.auto_apply_lab` | worker | selected candidate is AUTO_APPLY; release_mode auto_apply_lab on a lab environment; deploy_allowed; kill switch off; environment not quarantined | DecisionInputs, Decisions, CandidateSelection; Job release.execute | job_lease |
| R12 | DECIDING -> COMPLETED | `decision.no_release` | worker | all candidates REJECT (NO_ACCEPTABLE_CANDIDATE), or no release possible (NOT_RELEASED: release_mode disabled/pr_only, no environment, deploy not allowed, non-acting purpose) | DecisionInputs, Decisions, CandidateSelection; Incident -> UNRESOLVED | job_lease |
| R13 | AWAITING_APPROVAL -> RELEASING | `approval.approved` | control_plane_api | Approval PENDING -> APPROVED in the same transaction (authenticated reviewer, SoD, echoed binding hash, not expired) | Job release.execute | cas |
| R14 | AWAITING_APPROVAL -> COMPLETED | `approval.rejected` | control_plane_api | Approval PENDING -> REJECTED in the same transaction | outcome REVIEW_REJECTED; Incident -> UNRESOLVED | cas |
| R15 | AWAITING_APPROVAL -> COMPLETED | `approval.expired` | reaper | now > Approval.expires_at | Approval -> EXPIRED; outcome APPROVAL_EXPIRED; Incident -> UNRESOLVED | cas |
| R16 | AWAITING_APPROVAL -> COMPLETED | `approval.binding_stale` | reaper | the PENDING approval's binding is no longer true (new spec version, baseline changed, environment quarantined, policy retired) | Approval -> INVALIDATED; outcome APPROVAL_INVALIDATED; Incident -> UNRESOLVED | cas |
| R17 | RELEASING -> COMPLETED | `release.terminal` | release_worker | Release reached PROMOTED, ROLLED_BACK or ABORTED | outcome PROMOTED / ROLLED_BACK / RELEASE_ABORTED; Incident -> RESOLVED only on PROMOTED, else UNRESOLVED | environment_lease |
| R18 | RELEASING -> FAILED | `release.unverified` | release_worker | Release reached UNVERIFIED | RunFailure release_unverified; Environment.quarantined (same transaction as the Release); Incident -> UNRESOLVED | environment_lease |
| R25 | RELEASING -> FAILED | `release.reconcile_exhausted` | reaper | the Release ended UNVERIFIED through L22.* (reconcile bound reached) | RunFailure release_unverified; Incident -> UNRESOLVED (same transaction as L22.*) | environment_lease |
| R24 | RELEASING -> FAILED | `release.job_dead_before_plan` | reaper | the release.execute job became DEAD and NO Release row exists for the run (nothing was mutated) | RunFailure worker_lost \| infra_error; Incident -> UNRESOLVED | cas |
| R21 | QUEUED -> CANCELLED | `run.cancel` | control_plane_api | cancel requested; no job of the run claimed | queued jobs CANCELLED; Incident -> UNRESOLVED | cas |
| R22 | AWAITING_APPROVAL -> CANCELLED | `run.cancel` | control_plane_api | cancel requested | Approval PENDING -> INVALIDATED(run_cancelled); Incident -> UNRESOLVED | cas |
| R19 | {PREPARING, VALIDATING_BASELINE, DIAGNOSING, DRAFTING, VALIDATING, DECIDING} -> FAILED | `stage.failed` | worker | non-retryable stage error: source_acquisition, invalid_context, no_reproducer, provider_error, budget_exhausted, no_candidates, integrity_violation (never retried), internal_error | Job FAILED; owned containers/workspaces removed; Incident -> UNRESOLVED | job_lease |
| R20 | {PREPARING, VALIDATING_BASELINE, DIAGNOSING, DRAFTING, VALIDATING, DECIDING} -> FAILED | `job.dead` | reaper | the stage job became DEAD (lease expired with attempts exhausted, or infra retries exhausted) | RunFailure worker_lost \| infra_error; labelled resources reaped; Incident -> UNRESOLVED | cas |
| R23 | {PREPARING, VALIDATING_BASELINE, DIAGNOSING, DRAFTING, VALIDATING, DECIDING} -> CANCELLED | `cancel.observed` | worker | Run.cancel_requested_at seen at the next checkpoint (between stages and between gates) | owned containers and workspaces removed; Incident -> UNRESOLVED | job_lease |

- A Run is never cancelled while RELEASING: cancel sets Release.abort_requested_at instead.
- Once a Release row exists, RELEASING ends only through a terminal Release (R17/R18/R25); R24 covers a release job that died before creating one.
- R1/R2 for purposes study/study_ablation additionally require that the run's BenchmarkExecution holds the environment lease (`holder_kind benchmark_stage`, job `benchmark.stage`); the lease is held until the run is terminal and the environment is verified back on the baseline digest (I-07/M6, D6).
- Stall detection: the reaper re-enqueues the idempotent job of a non-terminal run that has no queued or leased job, no PENDING/APPROVED approval and no non-terminal Release (Event run.stalled).

## 3. Job

Entity `Job` (`contracts/v1/job.schema.json`), field `status`. Initial `QUEUED`; terminal `SUCCEEDED`, `FAILED`, `DEAD`, `CANCELLED`.

```mermaid
stateDiagram-v2
    [*] --> QUEUED : J1a/J1b/J1c/J1d/J1e created
    QUEUED --> RUNNING : J2 job.claimed (worker)
    QUEUED --> CANCELLED : J3 job.cancelled (control_plane_api)
    RUNNING --> SUCCEEDED : J4 job.completed (worker)
    RUNNING --> QUEUED : J5 job.retry_scheduled (worker)
    RUNNING --> FAILED : J6 job.failed (worker)
    RUNNING --> DEAD : J7 job.attempts_exhausted (worker)
    RUNNING --> CANCELLED : J8 job.cancel_acknowledged (worker)
    RUNNING --> QUEUED : J9 job.lease_expired (reaper)
    RUNNING --> DEAD : J10 job.lease_expired_final (reaper)
    SUCCEEDED --> [*]
    FAILED --> [*]
    DEAD --> [*]
    CANCELLED --> [*]
```

| Id | From -> To | Event | Owner | Guard | Same transaction | Fenced by |
|---|---|---|---|---|---|---|
| J1a | (none) -> QUEUED | `job.enqueued_by_api` | control_plane_api | UNIQUE(tenant, job_kind, idempotency_key) | run.prepare (R1) or release.execute (R13) | cas |
| J1b | (none) -> QUEUED | `job.enqueued_by_stage` | worker | UNIQUE(tenant, job_kind, idempotency_key); inside the stage-completion transaction | next stage job | cas |
| J1c | (none) -> QUEUED | `job.enqueued_by_reaper` | reaper | UNIQUE(tenant, job_kind, idempotency_key) | maintenance.reap schedule; stall re-enqueue | cas |
| J1d | (none) -> QUEUED | `job.enqueued_by_detector` | detector | UNIQUE(tenant, job_kind, idempotency_key) | run.prepare for an auto_run incident (R2) | cas |
| J1e | (none) -> QUEUED | `job.reconcile_enqueued` | reaper | the release job of a non-terminal Release is DEAD; fewer than 3 release.reconcile jobs exist for it | Job release.reconcile, key `reconcile:<release_id>:<n>`, model_egress false (I-10, D9) | cas |
| J2 | QUEUED -> RUNNING | `job.claimed` | worker | FOR UPDATE SKIP LOCKED; not_before <= now; concurrency budget available | attempts + 1; new lease token from fencing_seq | cas |
| J3 | QUEUED -> CANCELLED | `job.cancelled` | control_plane_api | run cancel (R21/R22) |  | cas |
| J4 | RUNNING -> SUCCEEDED | `job.completed` | worker | lease token matches and lease unexpired | outputs, next jobs and the run transition in the same transaction | job_lease |
| J5 | RUNNING -> QUEUED | `job.retry_scheduled` | worker | retryable category (infra, provider transport, lease_lost) and attempts < max_attempts | not_before = now + min(300 s, 10 s * 2^(attempts-1)) + jitter(0-5 s) | job_lease |
| J6 | RUNNING -> FAILED | `job.failed` | worker | non-retryable category (validation, integrity, internal) | Run R19 in the same transaction | job_lease |
| J7 | RUNNING -> DEAD | `job.attempts_exhausted` | worker | retryable error, attempts exhausted | Run R20 handled by the reaper sweep | job_lease |
| J8 | RUNNING -> CANCELLED | `job.cancel_acknowledged` | worker | cancel_requested seen at a checkpoint; never while a Release is ROLLING_BACK |  | job_lease |
| J9 | RUNNING -> QUEUED | `job.lease_expired` | reaper | lease_expires_at < now - grace and attempts < max_attempts | lease cleared; backoff | cas |
| J10 | RUNNING -> DEAD | `job.lease_expired_final` | reaper | lease_expires_at < now - grace and attempts >= max_attempts | lease cleared; Run R20 | cas |

- Leases: TTL 60 s, heartbeat 15 s, reaper grace 15 s. Self-fencing: after two failed heartbeats or remaining TTL < 20 s the worker starts no new external action and commits nothing more.
- A release.execute retry never re-runs blind: the Release goes to RECONCILING first.
- Gate errors/timeouts are recorded GateResult outcomes, not job failures.

Retry matrix:

| job_kind | max_attempts | Retryable categories | Notes |
|---|---|---|---|
| `run.prepare` | 3 | infra | restricted git fetch; no repository code executed |
| `run.baseline` | 2 | infra | baseline V1/V2/V3 on the unpatched tree; V3 baseline scanned once per run |
| `run.diagnose`, `run.draft` | 2 | infra, provider transport | a job retry shares the run's attempt budget: `attempt_no` continues, it never restarts at 1 (R-G2); recorded `ok` LlmCalls are reused, not re-asked |
| `candidate.validate` | 2 | infra only before the first gate starts | gate error/timeout is a recorded GateResult, not a job failure; `retry_on_error` default 0 |
| `run.decide` | 3 | infra | pure; re-running yields the same rows (unique keys) |
| `release.execute` | 5 | infra, lease_lost | every retry starts the Release in RECONCILING |
| `release.reconcile` | 1 per job, at most 3 jobs per Release (J1e) | infra, lease_lost (via a new J1e job) | enters through L20.*; after 3 DEAD jobs the reaper ends the Release UNVERIFIED (L22.*) |
| `benchmark.stage` | 2 | infra | evaluator-issued staging under the EnvironmentLease (`holder_kind benchmark_stage`); payload = opaque staging ref hash + image digest, never a fault id |
| `project.check` | 2 | infra | onboarding capability check for an OnboardingRequest (API-1) |
| `maintenance.reap` | periodic | all | idempotent |

## 4. Release (D5, D8)

Entity `Release` (`contracts/v1/release.schema.json`), field `status`. Initial `PLANNED`; terminal `PROMOTED`, `ROLLED_BACK`, `ABORTED`, `UNVERIFIED`.

```mermaid
stateDiagram-v2
    [*] --> PLANNED : L0 created
    PLANNED --> BUILDING : L1 preflight.passed (release_worker)
    PLANNED --> ABORTED : L2 preflight.failed (release_worker)
    BUILDING --> SMOKE_TESTING : L3 build.succeeded (release_worker)
    BUILDING --> ABORTED : L4 build.failed (release_worker)
    SMOKE_TESTING --> CUTTING_OVER : L5 cutover.intent (release_worker)
    SMOKE_TESTING --> CANARY : L6 canary.intent (release_worker)
    SMOKE_TESTING --> ABORTED : L7 smoke.failed (release_worker)
    CANARY --> CUTTING_OVER : L8 canary.steps_passed (release_worker)
    CUTTING_OVER --> MONITORING : L9 cutover.verified (release_worker)
    MONITORING --> PROMOTING : L10 window.passed (release_worker)
    PROMOTING --> PROMOTED : L11 promotion.verified (release_worker)
    ROLLING_BACK --> ROLLED_BACK : L13 rollback.verified (release_worker)
    ROLLING_BACK --> UNVERIFIED : L14 rollback.unverifiable (release_worker)
    RECONCILING --> ABORTED : L16 reconcile.no_intent (release_worker)
    RECONCILING --> ROLLING_BACK : L17 reconcile.intent_recorded (release_worker)
    RECONCILING --> PROMOTED : L18 reconcile.promotion_verified (release_worker)
    RECONCILING --> UNVERIFIED : L19 reconcile.uninspectable (release_worker)
    PLANNED --> ABORTED : L15 abort.observed (release_worker)
    BUILDING --> ABORTED : L15 abort.observed (release_worker)
    SMOKE_TESTING --> ABORTED : L15 abort.observed (release_worker)
    CANARY --> ROLLING_BACK : L12 compensation.started (release_worker)
    CUTTING_OVER --> ROLLING_BACK : L12 compensation.started (release_worker)
    MONITORING --> ROLLING_BACK : L12 compensation.started (release_worker)
    PROMOTING --> ROLLING_BACK : L12 compensation.started (release_worker)
    PLANNED --> RECONCILING : L20 lease.taken_over (release_worker)
    BUILDING --> RECONCILING : L20 lease.taken_over (release_worker)
    SMOKE_TESTING --> RECONCILING : L20 lease.taken_over (release_worker)
    CANARY --> RECONCILING : L20 lease.taken_over (release_worker)
    CUTTING_OVER --> RECONCILING : L20 lease.taken_over (release_worker)
    MONITORING --> RECONCILING : L20 lease.taken_over (release_worker)
    PROMOTING --> RECONCILING : L20 lease.taken_over (release_worker)
    ROLLING_BACK --> RECONCILING : L20 lease.taken_over (release_worker)
    RECONCILING --> RECONCILING : L20 lease.taken_over (release_worker)
    PLANNED --> UNVERIFIED : L22 release.reconcile_exhausted (reaper)
    BUILDING --> UNVERIFIED : L22 release.reconcile_exhausted (reaper)
    SMOKE_TESTING --> UNVERIFIED : L22 release.reconcile_exhausted (reaper)
    CANARY --> UNVERIFIED : L22 release.reconcile_exhausted (reaper)
    CUTTING_OVER --> UNVERIFIED : L22 release.reconcile_exhausted (reaper)
    MONITORING --> UNVERIFIED : L22 release.reconcile_exhausted (reaper)
    PROMOTING --> UNVERIFIED : L22 release.reconcile_exhausted (reaper)
    ROLLING_BACK --> UNVERIFIED : L22 release.reconcile_exhausted (reaper)
    RECONCILING --> UNVERIFIED : L22 release.reconcile_exhausted (reaper)
    PROMOTED --> [*]
    ROLLED_BACK --> [*]
    ABORTED --> [*]
    UNVERIFIED --> [*]
```

| Id | From -> To | Event | Owner | Guard | Same transaction | Fenced by |
|---|---|---|---|---|---|---|
| L0 | (none) -> PLANNED | `release.planned` | release_worker | release.execute claimed; environment lease acquired in the transaction that locks the Environment row (not quarantined, kill switch off); basis valid: AUTO_APPLY + auto_apply_lab, or Approval APPROVED | insert Release(lease token, basis, release_mode, baseline digest) | cas |
| L1 | PLANNED -> BUILDING | `preflight.passed` | release_worker | recheck ok: binding recomputed and equal, approval unexpired, build_input_sha256 equal, scope-v1 re-run admissible on the exact diff bytes, pinned content hashes intact, running digest == expected baseline, policy active, kill switch off, not quarantined | ReleaseRecheck(ok); Approval APPROVED -> CONSUMED (conditional UPDATE, exactly 1 row) | environment_lease |
| L2 | PLANNED -> ABORTED | `preflight.failed` | release_worker | any recheck failed | ReleaseRecheck(ok=false); Approval APPROVED -> INVALIDATED; failure recheck_failed / admission_recheck_failed / approval_invalid / baseline_drift / kill_switch | environment_lease |
| L3 | BUILDING -> SMOKE_TESTING | `build.succeeded` | release_worker | package ran in build-isolated (network none, read-only seed); image built from the adapter template; build_artifact_sha256 + image_digest recorded |  | environment_lease |
| L4 | BUILDING -> ABORTED | `build.failed` | release_worker | build failed or timed out | candidate resources removed; failure build_failed / build_timeout | environment_lease |
| L5 | SMOKE_TESTING -> CUTTING_OVER | `cutover.intent` | release_worker | candidate container (ephemeral port, no traffic) ready and every probe ok; no canary | cutover_intent_at + Event release.cutover_intent{lease_token, candidate_digest, baseline_digest} committed BEFORE the route/container switch (S-G4) | environment_lease |
| L6 | SMOKE_TESTING -> CANARY | `canary.intent` | release_worker | smoke ok; canary enabled | cutover_intent_at + Event release.cutover_intent before the first weight change | environment_lease |
| L7 | SMOKE_TESTING -> ABORTED | `smoke.failed` | release_worker | readiness or a probe failed | candidate resources removed; failure smoke_failed | environment_lease |
| L8 | CANARY -> CUTTING_OVER | `canary.steps_passed` | release_worker | every step within thresholds with >= min_requests; missing telemetry is a breach | each weight change is Event release.effect_applied | environment_lease |
| L9 | CUTTING_OVER -> MONITORING | `cutover.verified` | release_worker | switch applied and candidate digest observed serving | cutover_at | environment_lease |
| L10 | MONITORING -> PROMOTING | `window.passed` | release_worker | health window passed: every check ok; metrics available when telemetry_required |  | environment_lease |
| L11 | PROMOTING -> PROMOTED | `promotion.verified` | release_worker | Verification: running digest of the active slot == candidate digest, readiness and all probes ok in one Observation after the switch, route ok when a router exists | Environment.current := candidate; Run R17 (PROMOTED); Incident RESOLVED; lease released | environment_lease |
| L13 | ROLLING_BACK -> ROLLED_BACK | `rollback.verified` | release_worker | baseline digest serving in the active slot, readiness and probes ok (Verification) | recovery_ms; Run R17 (ROLLED_BACK); lease released | environment_lease |
| L14 | ROLLING_BACK -> UNVERIFIED | `rollback.unverifiable` | release_worker | bounded rollback attempts (3) exhausted or state cannot be verified | failure rollback_unverified; Environment.quarantined + kill switch; Run R18 | environment_lease |
| L16 | RECONCILING -> ABORTED | `reconcile.no_intent` | release_worker | cutover_intent_at is null (no candidate traffic was ever switched) | labelled candidate resources removed; failure worker_lost_pre_cutover | environment_lease |
| L17 | RECONCILING -> ROLLING_BACK | `reconcile.intent_recorded` | release_worker | cutover_intent_at set and the release cannot be verified as promoted | RollbackRecord(worker_lost_post_cutover); an interrupted window is incomplete, never passed | environment_lease |
| L18 | RECONCILING -> PROMOTED | `reconcile.promotion_verified` | release_worker | reconciled_from PROMOTING and a fresh Verification shows the candidate digest serving with readiness and probes ok | as L11 | environment_lease |
| L19 | RECONCILING -> UNVERIFIED | `reconcile.uninspectable` | release_worker | environment state cannot be inspected after bounded attempts | failure abort_baseline_unverified (no intent) or rollback_unverified (intent); quarantine; Run R18 | environment_lease |
| L15 | {PLANNED, BUILDING, SMOKE_TESTING} -> ABORTED | `abort.observed` | release_worker | kill switch on or Release.abort_requested_at set, before any cutover intent | candidate resources removed; failure kill_switch / operator_abort | environment_lease |
| L12 | {CANARY, CUTTING_OVER, MONITORING, PROMOTING} -> ROLLING_BACK | `compensation.started` | release_worker | breach, telemetry missing, observer suspended, ANY exception (try/except BaseException), kill switch, abort request, cutover or verification failed | RollbackRecord(reason_code); rollback is never interrupted | environment_lease |
| L20 | {PLANNED, BUILDING, SMOKE_TESTING, CANARY, CUTTING_OVER, MONITORING, PROMOTING, ROLLING_BACK, RECONCILING} -> RECONCILING | `lease.taken_over` | release_worker | a new holder (a release.execute retry or a reaper-enqueued release.reconcile job, J1e) acquired the environment lease with a higher token and found the Release non-terminal | reconciled_from := found state (kept when already RECONCILING) | environment_lease |
| L22 | {PLANNED, BUILDING, SMOKE_TESTING, CANARY, CUTTING_OVER, MONITORING, PROMOTING, ROLLING_BACK, RECONCILING} -> UNVERIFIED | `release.reconcile_exhausted` | reaper | 3 release.reconcile jobs of this Release are DEAD (bound reached) and the environment lease is expired | reaper takes the lease with token+1 (fences any zombie holder); failure rollback_unverified (intent recorded) or abort_baseline_unverified (none); quarantine + kill switch; Run R25; lease released | environment_lease |

- The API can only set Release.abort_requested_at (the one non-fenced Release write, see section 1) or Environment.kill_switch; it never moves a Release. The flag write does not bump `version`, so the lease holder's next version-fenced write still matches during a rollback ("rollback is never interrupted").
- The lease is released in the terminal transaction of every terminal state, including ABORTED and UNVERIFIED (API-6 closed).
- No post-cutover edge leads to ABORTED; PROMOTED is reachable only through verification (L11, L18).
- Docker operations are idempotent ensure operations keyed by labels and digests (ensure_slot, remove_owned, running_digest).

Reconciliation after a crash or lease loss (keyed on `cutover_intent_at`, S-G4):

| Found in (`reconciled_from`) | `cutover_intent_at` | Observed by the new holder | Action |
|---|---|---|---|
| PLANNED / BUILDING / SMOKE_TESTING | null | anything inspectable | remove labelled candidate resources -> ABORTED (`worker_lost_pre_cutover`); the baseline was never switched |
| any | null | environment cannot be inspected after bounded attempts | UNVERIFIED (`abort_baseline_unverified`) + quarantine |
| CANARY / CUTTING_OVER / MONITORING | set | anything | ROLLING_BACK (`worker_lost_post_cutover`); an interrupted window is `incomplete`, never `passed` |
| PROMOTING | set | candidate digest serving, readiness and probes ok in a fresh Observation | PROMOTED (verification recorded now, L18) |
| PROMOTING | set | otherwise | ROLLING_BACK |
| ROLLING_BACK | set | any | continue idempotently -> ROLLED_BACK or UNVERIFIED |
| any | set | environment cannot be inspected | UNVERIFIED (`rollback_unverified`) + quarantine |

Compensation rule (code level): the release handler wraps every state after the cutover intent in `try/except BaseException` (so `KeyboardInterrupt` is included), records the exception, moves to ROLLING_BACK and re-raises only after the Release is terminal. A rollback is never cancelled. UNVERIFIED quarantines the environment (and engages its kill switch) until an admin performs a recorded manual reconcile (`environment.reconciled` Event with an Observation of the running digest).

## 5. Approval (D7)

Entity `Approval` (`contracts/v1/approval.schema.json`), field `status`. Initial `PENDING`; terminal `REJECTED`, `EXPIRED`, `INVALIDATED`, `CONSUMED`.

```mermaid
stateDiagram-v2
    [*] --> PENDING : A1 created
    PENDING --> APPROVED : A2 approval.approved (control_plane_api)
    PENDING --> REJECTED : A3 approval.rejected (control_plane_api)
    PENDING --> EXPIRED : A4 approval.expired (reaper)
    APPROVED --> EXPIRED : A5 approval.expired (reaper)
    PENDING --> INVALIDATED : A6 approval.binding_stale (reaper)
    PENDING --> INVALIDATED : A7 approval.run_cancelled (control_plane_api)
    APPROVED --> CONSUMED : A8 approval.consumed (release_worker)
    APPROVED --> INVALIDATED : A9 approval.preflight_failed (release_worker)
    REJECTED --> [*]
    EXPIRED --> [*]
    INVALIDATED --> [*]
    CONSUMED --> [*]
```

| Id | From -> To | Event | Owner | Guard | Same transaction | Fenced by |
|---|---|---|---|---|---|---|
| A1 | (none) -> PENDING | `approval.requested` | worker | in the R10 transaction; binding computed from pinned objects; expires_at = requested_at + approval_ttl_s | Approval PENDING; partial UNIQUE(decision_id) WHERE status IN (PENDING, APPROVED) | cas |
| A2 | PENDING -> APPROVED | `approval.approved` | control_plane_api | authenticated user with role reviewer; reviewer != run requester (SoD); echoed binding_sha256 equal (else 409 binding_mismatch + security Event); now < expires_at; auth fresh; Run AWAITING_APPROVAL | Run R13; Job release.execute | cas |
| A3 | PENDING -> REJECTED | `approval.rejected` | control_plane_api | same authn/role/SoD/binding rules | Run R14 | cas |
| A4 | PENDING -> EXPIRED | `approval.expired` | reaper | now > expires_at | Run R15 | cas |
| A5 | APPROVED -> EXPIRED | `approval.expired` | reaper | now > expires_at and not consumed | the queued release preflight then fails (L2) | cas |
| A6 | PENDING -> INVALIDATED | `approval.binding_stale` | reaper | binding no longer true (spec_changed, baseline_changed, environment_quarantined, policy_changed) | Run R16 | cas |
| A7 | PENDING -> INVALIDATED | `approval.run_cancelled` | control_plane_api | run cancelled (R22) |  | cas |
| A8 | APPROVED -> CONSUMED | `approval.consumed` | release_worker | release preflight passed (L1); UPDATE ... WHERE status='APPROVED' AND expires_at > now() affects 1 row | consumed_by_release_id (UNIQUE: single use) | environment_lease |
| A9 | APPROVED -> INVALIDATED | `approval.preflight_failed` | release_worker | release preflight recheck failed (L2) | invalidated_reason candidate_changed / policy_changed / source_changed / baseline_changed / build_input_changed | environment_lease |

- Verdicts come only from the authenticated API (user principal, role reviewer, oidc/local_password, fresh auth, interactive channel). Piped stdin and api tokens are not verdict channels.
- APPROVED is not terminal: it is consumed by a release preflight or expires.

## 6. Incident lifecycle (not machine-checked in v1)

`OPEN -> REPAIRING` (R1/R2). `REPAIRING -> RESOLVED` only in the transaction that makes a Release PROMOTED; `REPAIRING -> UNRESOLVED` on any other run end (stated explicitly on every run-ending transition, including R18 and R25). `UNRESOLVED -> REPAIRING` when a new run starts. `OPEN | UNRESOLVED -> DISMISSED` is an operator action (API). Dedup: partial UNIQUE(project_id, environment_id, fingerprint) WHERE status IN (OPEN, REPAIRING); duplicates only increment `dedup.occurrences`.

## 7. Transition ownership summary

| Machine | `control_plane_api` | `detector` | `worker` | `release_worker` | `reaper` |
|---|---|---|---|---|---|
| run | 5 | 1 | 22 | 2 | 10 |
| job | 2 | 1 | 7 | 0 | 4 |
| release | 0 | 0 | 0 | 34 | 9 |
| approval | 3 | 0 | 1 | 2 | 3 |

Counts include creation entries and per-state expansions (for example R19 appears once per stage state). Each `(from, to, event)` has exactly one owner; `tests/contracts/test_contracts_v1.py::test_state_machine_is_well_formed` checks it. Counts regenerated from `state_machines.json` on 2026-11-19 after the integration review (J1e, L22.*, R25 added).

## 8. Failure and compensation semantics

### 8.1 Delivery and effects

Tasks (jobs) are delivered **at least once**. An effect is **exactly once only where a unique key plus the fencing token enforce it**; nothing else is claimed.

| Effect | Guarantee | Mechanism |
|---|---|---|
| Job execution | at-least-once | leases, reaper, bounded retries |
| GateResult per (run, subject, gate, attempt) | exactly-once record | unique key + fenced transaction |
| Acting Decision per candidate; DecisionInput per (candidate, contract) | exactly-once record | unique keys; decide() is pure |
| Approval consumption | exactly-once | `UPDATE ... WHERE status='APPROVED' AND expires_at > now()` must affect 1 row; UNIQUE(consumed_by_release_id) |
| Release per (candidate, environment); one active per environment | exactly-once / mutual exclusion | unique keys + EnvironmentLease + fencing token |
| Environment.current change | exactly-once per verified promotion | same transaction as PROMOTED, fenced |
| Event per change | exactly-once, gapless per stream | outbox in the same transaction; stream-head row lock |
| Docker side effects (run, rm, build, route switch) | **not** exactly-once | idempotent ensure operations keyed by labels and digests; `io.autoimmune.lease_token` label; reconciliation |
| Model calls | **not** exactly-once | LlmCall intent row before sending (`lost_in_flight`); every live attempt counts against `max_calls_per_run` |
| SSE delivery | at-least-once | clients deduplicate by (stream, seq) |

### 8.2 Idempotency keys

- API: every create/decide `POST` requires `Idempotency-Key`; table `idempotency_keys(tenant_id, principal, key, request_sha256, status_code, response_ref, expires_at = +24 h)`. Same key + same body replays the stored response; same key + different body = 409 `idempotency_key_reused`.
- Jobs: UNIQUE(tenant_id, job_kind, idempotency_key), e.g. `validate:<candidate_id>`, so a stage transaction retried after a crash cannot enqueue twice.
- Objects: ids are generated before the first insert attempt; natural unique keys are listed per entity in 02_domain_model.md section 4.

### 8.3 Locks, leases and fencing (lock per target environment)

- One sequence `fencing_seq` issues strictly increasing tokens for job leases and environment leases.
- Job lease: claim with `FOR UPDATE SKIP LOCKED`; TTL 60 s, heartbeat 15 s; the first statement of every job-scoped write transaction is `SELECT 1 FROM jobs WHERE id = :job AND status = 'RUNNING' AND lease_token = :token FOR UPDATE` (0 rows => rollback and stop).
- EnvironmentLease: the **only strict lock**, one row per environment, acquired in the transaction that locks the Environment row and checks quarantine and kill switch; takeover only after expiry, always with a higher token. Every Release write is `UPDATE ... WHERE id AND version AND status AND EXISTS(lease with this token, unexpired)`. Before each Docker mutation the holder re-checks the token with a 20 s margin.
- Validation is not locked per target: runs are isolated by `resource_namespace` (`ai-<slug>-<run12>`), per-run workspaces and ephemeral ports (D6). Per-project concurrency is bounded by `max_concurrent_validations`; one non-terminal Run per incident (partial unique index).
- **Release fencing exception (C4).** The API's only Release write is `UPDATE releases SET abort_requested_at = now() WHERE id = :id AND abort_requested_at IS NULL AND status NOT IN (terminal)`. It does not change version or status, is not a transition and is not lease-fenced. Every other Release write is lease-fenced.
- Resource names are namespaced (`ai-<slug>-<run12>` for runs, `ai-<slug>-deps-<12hex>` for dependency caches, `ai-lab-<slug>` / `ai-probe-<slug>` for networks). Slugs are 3-20 characters and may not start with `lab-`/`probe-` or end with `-deps`, so names never collide (m13); ownership of a Docker object is nevertheless decided **only** by its `io.autoimmune.*` labels, never by its name.
- **Residual risk (not eliminated):** Docker cannot check a token. A worker that freezes (laptop sleep) between its self-fence check and a Docker call can perform one stale action. The margin, idempotent ensure operations and label-based reconciliation bound it; P05/P08 must test it with a paused worker. On one Docker Desktop host a worker/release split would be audit-only (RR-06), so v1 runs the release job kinds inside the worker process (M4).

### 8.4 Failure taxonomy

| Where | Category | Recorded as | Retried |
|---|---|---|---|
| Candidate makes a gate fail | (outcome) | GateResult `fail` | no |
| Tool crash, OOM, Docker error during a gate | (outcome) | GateResult `error` (`tool_error`) | only if `retry_on_error = 1` |
| Gate timeout | (outcome) | GateResult `timeout` | no |
| Tool exits 0 but evidence missing/contradictory | (outcome) | GateResult `inconclusive` | no |
| Baseline does not reproduce / suite failing / scan inconclusive | (outcome) | Run FAILED (baseline categories), zero model calls | no |
| Docker daemon unreachable before any gate | `infra` | Job error | yes (job) |
| Model transport, 429, invalid JSON | `provider` | LlmCall rows | bounded in-call retries, then the job, within the shared attempt budget |
| Attempt budget exceeded | `provider` | Run FAILED `budget_exhausted` | no |
| Invalid manifest/spec/schema | `validation` | Run FAILED `invalid_context` | no |
| Pinned hash mismatch | `integrity` | Run FAILED `integrity_violation` + security Event | never |
| Lease lost | `lease_lost` | Job error; stale writes match 0 rows | yes; releases reconcile |
| Bug | `internal` | Job FAILED, Run FAILED `internal_error` | no |

RQ3 consequence: only `fail` is a candidate catch; `error`, `timeout` and `inconclusive` are infrastructure or evidence stops and are never reported as safety catches. Only `breach` and `telemetry_missing` rollbacks count as the health window catching a candidate.

### 8.5 Crash and recovery

| Crash point | Durable state | Recovery |
|---|---|---|
| Worker dies during a stage | Job RUNNING with expired lease | reaper J9 (retry) or J10 + R20 (Run FAILED `worker_lost`); labelled containers reaped |
| Crash after an LlmCall intent row, before the response | LlmCall `lost_in_flight` | counts as an attempt; the retry continues `attempt_no` |
| Crash between a stage commit and the next job enqueue | impossible: same transaction | - |
| Run with no job, no approval and no Release | non-terminal Run | reaper stall detection re-enqueues the idempotent job (`run.stalled`) |
| Release worker dies before the cutover intent | Release pre-cutover, intent null | next holder: RECONCILING -> ABORTED |
| Release worker dies after the intent | intent set | RECONCILING -> ROLLING_BACK (or PROMOTED only after fresh verification from PROMOTING) |
| Release job dead before any Release row | Run RELEASING, no Release | reaper R24 (nothing was mutated) |
| Release job DEAD while the Release is non-terminal (any state, including RECONCILING) | Release non-terminal, lease expiring | reaper J1e enqueues `release.reconcile` (key `reconcile:<release_id>:<n>`, n <= 3), which takes the lease over (L20.*) and reconciles; after 3 dead reconcile jobs the reaper ends it UNVERIFIED + quarantine (L22.*) and the Run FAILED (R25) |

### 8.6 Events and SSE

Every transition writes its Event in the same transaction. `stream_seq` comes from `UPDATE event_streams SET last_seq = last_seq + 1 WHERE stream_type = :t AND stream_id = :id RETURNING last_seq`; the row lock serialises writers, so the sequence is gapless in commit order for every stream type (S-G10). SSE sends `id: <stream type>:<stream id>:<seq>` and resumes with `stream_seq > :last`. A global `bigserial` cursor is not used: sequence values are allocated before commit, so a reader could skip a row for ever. Event data carries ids, states, codes and digests only, never diffs, logs, prompts or secrets; runtime roles have INSERT + SELECT, and a trigger rejects UPDATE/DELETE.

### 8.7 LLM attempt budget (R-G2)

`LlmCall` is unique on `(run_id, stage, sample_index, attempt_no)` across job retries, `attempt_no <= max_retries + 1 <= 3`, and live rows per run `<= max_calls_per_run <= diag_samples x (max_retries + 1) + (max_retries + 1)` (at most 18). Replay rows never count as live attempts and must link to the original call or cache entry. The model is called only by `run.diagnose` and `run.draft` jobs (`model_egress`), with no tools.

### 8.8 Canonical happy-path event sequence (run stream; contract for P05/P16 tests)

1. `run.requested`
2. `run.state_changed QUEUED->PREPARING`
3. `context.frozen`
4. `run.state_changed PREPARING->VALIDATING_BASELINE`
5. `gate.completed x3 (baseline V1 fail/tests_failed, V2 pass, V3 pass)`
6. `baseline.recorded`
7. `run.state_changed VALIDATING_BASELINE->DIAGNOSING`
8. `provider.call_recorded ...`
9. `diagnosis.recorded`
10. `run.state_changed DIAGNOSING->DRAFTING`
11. `provider.call_recorded ...`
12. `candidate.recorded xn`
13. `run.state_changed DRAFTING->VALIDATING`
14. `gate.completed (V0..V3 per admissible candidate; not_run for inadmissible)`
15. `run.state_changed VALIDATING->DECIDING`
16. `decision.recorded xn`
17. `selection.recorded`
18. `run.state_changed DECIDING->AWAITING_APPROVAL`
19. `approval.requested`
20. `approval.decided (APPROVED)`
21. `run.state_changed AWAITING_APPROVAL->RELEASING`
22. `lease.acquired (environment stream)`
23. `release.state_changed (none)->PLANNED`
24. `approval.consumed + release.state_changed PLANNED->BUILDING`
25. `release.state_changed BUILDING->SMOKE_TESTING`
26. `release.cutover_intent + release.state_changed SMOKE_TESTING->CUTTING_OVER`
27. `release.effect_applied + release.state_changed CUTTING_OVER->MONITORING`
28. `release.state_changed MONITORING->PROMOTING`
29. `release.verification_recorded + release.state_changed PROMOTING->PROMOTED`
30. `run.state_changed RELEASING->COMPLETED (PROMOTED) + incident.state_changed RESOLVED`
31. `lease.released (environment stream)`

### 8.9 Who may do what (trust matrix, S-G11; P04 turns this into grants)

M4: there is no `ai_release` role in v1; the release job kinds run inside the worker process with `ai_worker` (the ADR-KI-2 write-access gap disappears). The logical owner `release_worker` stays in `state_machines.json`, and its writes stay lease-fenced.

| Capability | `ai_api` (control plane) | `ai_worker` (incl. release job kinds) | runner | `ai_evaluator` | browser |
|---|---|---|---|---|---|
| runtime schema | R; W runs (R1/R13/R14/R21/R22), jobs (J1a/J3), approvals (A2/A3/A7), incidents (create/dismiss), environments (create, kill switch, reconcile), `releases.abort_requested_at` only, onboarding_requests, users/sessions (auth), idempotency_keys; INSERT events/event_streams | R; W facts and run/job state (stage transitions), releases, environment_leases, environments (current, quarantine, kill switch), approvals (A1/A8/A9), runs (R17/R18/R25), incidents (L11/R17/R18); INSERT observations, events/event_streams | - | R only | via API |
| evaluator schema | - | - | - | R/W | - |
| runtime artifacts | R + write-once for roles `test_source`, `diff` (uploadInputArtifact) | write-once/R (incl. `build_log`, `build_output`, `image_manifest`) | read-only copies of inputs; size-capped output dir | R | via API allowlist |
| evaluator artifacts | - | - | - | R/W | - |
| model egress | - | `run.diagnose`/`run.draft` jobs only, egress allowlist | - | - (no LLM judges) | - |
| Docker | - | runner launch, isolated build, lab environment (release job kinds, lease-fenced), benchmark staging | none (no socket) | oracle sandbox, only in the separate `evaluator` Compose profile (M6) | - |
| secrets | session signing key | provider keys (env vars), registry credentials if any | none | none | none |

## 9. Validation

The scratch-harness output that used to stand here (43/43 valid, 113/113 invalid, 562 checks) is **superseded on 2026-11-19**: the checks now live in the repository. Command and real result (run from the repository root):

```text
PYTHONPATH=.venv/Lib/site-packages "/c/Program Files/Python312/python.exe" -B -m pytest tests/contracts -q
1175 passed in 10.12s   (exit code 0, 2026-11-19)
```

State-machine checks in `tests/contracts/test_contracts_v1.py`: states equal the schema `status` enum; one initial state; terminal states without outgoing edges; exactly one known owner per `(from, to, event)`; every state reachable and able to reach a terminal state; the checker detects 7 injected defects per machine; no post-cutover edge to ABORTED; PROMOTED only via verification; Release transitions owned by `release_worker`, plus the reaper only for the bound-exhausted UNVERIFIED end; recovery from job death for every non-terminal Release and Run state; approval verdicts only via `control_plane_api`; CONSUMED only from APPROVED. `tests/contracts/test_openapi_v1.py` adds: every transition has an event, and repeatable transitions have monotonic idempotency keys (C5).
