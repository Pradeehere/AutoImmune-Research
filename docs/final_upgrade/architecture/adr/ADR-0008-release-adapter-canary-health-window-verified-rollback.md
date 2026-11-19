# ADR-0008: Release adapter with smoke test, optional canary, health window and verified promotion/rollback

| Field | Value |
|---|---|
| Status | Proposed — pending integration sign-off |
| Date | 2026-11-19 |
| Package | P02 |
| Deciders | Integration owner and team. **Not signed.** Drafted by an AI agent. |
| Implementation | **PROPOSED.** The current `pipeline/deploy.py` (EXISTS) is replaced for kernel runs. Owner package: P08. P07 handles observation, P18 packaging. |
| Defects addressed | D5, D6, D7 (preflight recheck), D8, D9 |
| Kernel references | `release.schema.json` (`Release`, `CandidateBuild`, `HealthWindow`, `Verification`, `RollbackRecord`, `ReleaseRecheck`); `observation.schema.json`; `project_spec.schema.json#/$defs/Environment`, `ReleasePolicy`, `HealthContract`; [03 §4 release machine L0–L20 and the reconciliation table](../03_state_machines.md) |
| Replaces | `pipeline/deploy.py`: `release()` (line 420), `deploy()` (345), `_run_app()`, `health_window()` (213), `rollback_verified()` (388), `may_deploy()` (409); the fault-injection deploy in `orchestrator.run()` step 3 |

## Context

Today `deploy.release()` works like this:

1. checks `may_deploy()`;
2. builds the patched tree on the host (D5);
3. smoke-tests a side container `autoimmune-candidate`;
4. **stops** the global `autoimmune-app` container and starts the candidate on the same host port 18080 (`_run_app`);
5. watches a health window: `/actuator/health`, the probes in `config/probes.yaml`, and the p95 from `/actuator/prometheus`;
6. writes `deploy.json`, plus `rollback.json` when it rolls back.

Problems:

- **Unverified outcomes and skipped rollback (D8).** `promoted_image_verified` may be `None` and the outcome is still recorded as promoted. An exception after the swap skips rollback. An observer suspension restores the previous image but records no rollback.
- **Interrupted runs (D9).** The runtime is left on the faulty or candidate image, and only `orchestrator._restore_baseline()` at the end of a healthy run cleans up.
- **Global name and port (D6).** One release, or one fault injection, at a time.
- **Benchmark mixed with release.** Fault injection uses the same `deploy()` with `smoke=False`.

## Decision

1. **The kernel release machine is the only release lifecycle.**
   - Path: `PLANNED -> BUILDING -> SMOKE_TESTING -> [CANARY] -> CUTTING_OVER -> MONITORING -> PROMOTING -> PROMOTED`.
   - Compensation: `ROLLING_BACK -> ROLLED_BACK | UNVERIFIED`.
   - `RECONCILING` after a lease takeover. `ABORTED` only before any cutover intent.
   - Every transition is owned by `release_worker` and fenced by the `EnvironmentLease` token.
   - `cutover_intent_at` and the Event `release.cutover_intent {lease_token, candidate_digest, baseline_digest}` are committed **before** the first route or weight change (S-G4).
   - The handler wraps every post-intent state in `try/except BaseException`, moves to `ROLLING_BACK`, and re-raises only once the Release is terminal. A rollback is never cancelled.
2. **Authorisation and preflight (L0/L1).**
   - A Release exists only with basis `auto_apply` or `approved`:
     - `auto_apply`: Decision `AUTO_APPLY` and `Environment.release_mode = auto_apply_lab` on an `env_kind = lab` environment.
     - `approved`: an `Approval` that is `APPROVED` and is consumed at L1.
   - Defaults are conservative. `release_mode = approval_required`; environments with `env_kind = external` get `deploy_mode = none`, so no releases in v1.
   - Preflight (`ReleaseRecheck`) recomputes:
     - the approval binding;
     - expiry;
     - `build_input_sha256`;
     - scope admission on the exact diff bytes;
     - pinned hashes;
     - the running baseline digest;
     - whether the policy is active, the kill switch is off and the environment is not quarantined.

     Any failure goes to `ABORTED` and invalidates the approval.
3. **Release adapter interface (PROPOSED, P08).** All operations are idempotent *ensure* operations keyed by labels and digests:

   | Operation | Meaning |
   |---|---|
   | `ensure_network(env)` | Per-environment `internal` Docker networks `ai-lab-{slug}` (`env_proxy` and slots) and `ai-probe-{slug}` (`env_proxy` and the worker as trusted observer) |
   | `ensure_proxy(env, port_block)` | Environment reverse proxy `env_proxy` owning `Environment.port_block` |
   | `ensure_slot(env, slot, image_digest)` | Start the image by ID in slot `blue`/`green`/`candidate` (`ObservationTarget.slot`) |
   | `route(env, weights)` | Write the proxy config and reload (100/0 cutover or canary weights) |
   | `running_digest(env, slot)` | `docker inspect` of the slot container's `.Image` |
   | `observe(env, target)` | One `Observation` (readiness, probes, latency, metrics) |
   | `remove_owned(namespace)` | Remove only containers carrying this release's labels |

   - Before each mutation the holder re-checks its lease token with a 20 s margin.
   - Docker objects carry the labels `io.autoimmune.lease_token`, `io.autoimmune.release_id` and `io.autoimmune.environment_id`.
4. **Lab topology (`deploy_mode = lab_container`).**
   - Each environment has its own reverse proxy, two slots and two `internal` Docker networks (ADR-0006):
     - `ai-lab-{slug}`: `env_proxy` and slots only;
     - `ai-probe-{slug}`: `env_proxy` and the worker (detector, release monitor) only.

     Candidate code never shares a network with a trusted process; `edge_proxy` and `api` are on neither network (network_policies.json deny rule X-14, NT-13). The candidate smoke test uses an `env_proxy` listener that exists only on `ai-probe-{slug}`. Names follow `contracts/v1/network_policies.json` (one vocabulary, C1).
   - The baseline keeps serving from its slot while the candidate is smoke-tested in the other slot with **no traffic**.
   - Cutover is a route flip. Rollback is a route flip back to the still-running baseline, followed by `Verification`.
   - No container is stopped during the window, so `recovery_ms` measures breach to verified healthy baseline through a route flip.
   - The proxy product is chosen by a P08 spike between two options: the Traefik file provider (hot reload) and nginx upstream weights (graceful reload). Either is pinned by digest. The choice does not change this ADR.
5. **Canary (`deploy_mode = compose_canary`) is a contracts/v2 proposal, not v1 (M4).** The kernel keeps the CANARY state and transitions L6/L8/L12.CANARY/L20.CANARY so v2 needs no new states, but the Environment schema rule "deploy_mode compose_canary is not allowed in kernel-v1" (negative fixture `d08_environment_compose_canary_in_v1`) makes them unreachable in v1. The v2 design:
   - Same proxy, weighted routes per `ReleasePolicy.canary_steps` (`weight_pct`, `min_duration_s`, `min_requests`).
   - Each weight change is an Event `release.effect_applied`.
   - Traffic is lab-generated synthetic, sanitized read-only requests (in the style of `tools/load.py`). Side-effecting production transactions are never duplicated or replayed.
   - It would be enabled only if P08 demonstrates it with real request counts. In v1 the UI and the paper say "no canary".
6. **Health window (release monitor, `observer = release_monitor`).**
   - One `Observation` every `check_interval_s` for `health_window_s`.
   - **Checks:** readiness (`HealthContract.readiness`, e.g. `/actuator/health` for order-service as data), every project probe (`ProbeSpec`, URL path only, expected bodies recorded from the baseline digest), `latency_limit_ms`, and metrics (`MetricsSpec`: p95, 5xx share in basis points, `min_requests`) when configured.
   - **Missing data.** With `telemetry_required = true` (the default), missing telemetry is a breach. `unavailable` is never ok.
   - **Observer suspension.** Detected via `gap_ms`, as in today's `observe.suspension()`. It makes the window `invalid` and triggers compensation, never "passed".
   - **Interrupted window.** A window interrupted by a crash is `incomplete`, never passed.
   - **Wrong image.** A running digest different from the expected one is a `foreign_image` breach (D6 detection).
   - Only `breach` and `telemetry_missing` rollbacks count as "the health window caught the candidate", and only in **non-study demonstrations** (product evidence). Study runs never release, so release rollbacks are not RQ evidence ([07](../07_research_protocol_versioning.md); m4).
7. **Verified terminal states (D8).**

   | State | Requires |
   |---|---|
   | `PROMOTED` | `Verification`: running digest of the active slot equals the candidate digest; readiness and all probes ok in one Observation after the switch; `route_ok` true. `Environment.current` is updated in the same transaction. |
   | `ROLLED_BACK` | The baseline digest is verified serving in the same way. |
   | `UNVERIFIED` | Reached when 3 bounded rollback attempts fail, or when the state cannot be inspected. Quarantines the environment and engages its kill switch until an admin performs a recorded manual reconcile (`environment.reconciled` Event with an Observation of the running digest). |

8. **Reconciliation after a crash** follows the [03 §4 reconciliation table](../03_state_machines.md), keyed on `cutover_intent_at`. A `release.execute` retry always starts in `RECONCILING`; it never re-runs blind.
9. **Fault injection is not a Release, but it holds the same lease (M6, I-07).** Benchmark staging of a faulty build is a `BenchmarkExecution` (evaluator plane, `injected_image_digest`). The worker runs it as job kind `benchmark.stage` under the `EnvironmentLease` (`holder_kind benchmark_stage`); the payload is an opaque evaluator-issued staging-ref hash plus the injected image digest, never a fault id. `BenchmarkExecution.environment_id` and `lease_token` record the lease (schema rule; negative fixture `d06_benchmark_execution_without_lease`). A study run starts only while its BenchmarkExecution holds the lease, and the lease is held until the run is terminal and the environment is verified back on the baseline digest, so no concurrent fault deploy can contaminate another run (P00 contamination). A dedicated `env_kind benchmark` environment never receives releases (schema rule).
10. **Scope limits.**
    - Targets whose patches could change a database schema are out of scope. Migration paths are protected (ADR-0004), so such patches are inadmissible.
    - There is no autonomous rollback across incompatible migrations.
    - API callers can only set `Release.abort_requested_at` or `Environment.kill_switch`. They never move a Release state.

## Alternatives considered

| Option | Pros | Cons | Verdict |
|---|---|---|---|
| Container swap on a fixed name and port (status quo) | Simple | Downtime on swap; global name (D6); rollback restarts the old image, so recovery includes a JVM start; exceptions skip rollback (D8) | Rejected |
| Docker network-alias flip without a proxy | No extra container | No weights, so no canary; alias resolution caching in clients; harder to verify the route | Rejected |
| Argo Rollouts on Kubernetes as primary | Real controller with analysis | See ADR-0006; analysis results would still need mirroring into Observations | Optional |
| Shadow or replay of real production traffic | Realistic load | Side effects; privacy; not allowed by P08 | Rejected |
| **Per-environment proxy, blue/green slots, kernel release machine, optional weighted canary** | Verified states; rollback by route flip; works on Compose | One more container per environment; double memory during a release | **Chosen** |

## Consequences

**Positive**
- No recorded promotion or rollback without digest verification.
- Crashes at any point have a defined reconciliation.
- Two environments can release at the same time (separate leases, networks and port blocks).

**Negative**
- Kernel `recovery_ms` (route flip) is **not comparable** with legacy `recovery_s` (container restart). RQ tables must keep them apart.
- Probe expected values must be re-recorded per baseline digest.
- Latency now includes one proxy hop for both baseline and candidate, so the comparison stays fair, but absolute values differ from the pilot.

**Residual risk**
- A worker frozen (laptop sleep) between its token check and a Docker call can perform one stale action. This is bounded by the 20 s margin, idempotent operations and label-based reconciliation ([03 §8.3](../03_state_machines.md)). P05/P08 test it with a paused worker.

## AGENTS.md impact (needs owner approval)

*Deploy and rollback* keeps its intent: health window, rollback on breach, never git reset/checkout, REJECT before deploy, and rollback recorded separately. The changes:

- "/actuator/health UP" becomes "the project's `HealthContract` readiness".
- "swap back to the previous image" becomes "route back to the still-running baseline digest and verify it".
- Add the states `ABORTED` (before cutover) and `UNVERIFIED` (quarantine).

## Verification (planned; not executed)

| Check | Owner |
|---|---|
| Approved good repair promoted with digest and route verified | P08 |
| A REJECT never creates a Release | P08 |
| A staged slow or semantically failing candidate is rolled back with the baseline digest verified; `recovery_ms` reported | P08 |
| Missing health signal: breach, then rollback (never promote) | P08 |
| Kill the release worker in SMOKE_TESTING (goes to ABORTED) and in MONITORING (goes to ROLLED_BACK); kill switch during MONITORING | P08 |
| Expired or stale approval fails preflight; a second Release for the same candidate and environment is impossible | P08 |
