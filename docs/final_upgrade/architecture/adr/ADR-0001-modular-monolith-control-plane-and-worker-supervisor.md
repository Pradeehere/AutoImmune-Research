# ADR-0001: Modular-monolith control plane (FastAPI) with a separate trusted worker supervisor

| Field | Value |
|---|---|
| Status | Proposed — pending integration sign-off |
| Date | 2026-11-19 |
| Package | P02 (architecture, contracts and safety invariants) |
| Deciders | Integration owner and team. **Not signed.** Drafted by an AI agent. |
| Implementation | **PROPOSED.** Nothing in this ADR exists in code yet. Owner packages: P05 (worker and jobs), P16 (API), P18 (Compose packaging). |
| Defects addressed | D6, D7, D9, D10 (together with ADR-0002, ADR-0009, ADR-0011) |
| Kernel references | [03 state machines §1 owners](../03_state_machines.md), §8.9 trust matrix; [02 domain model §1 planes](../02_domain_model.md) |
| Wraps / replaces | `pipeline/orchestrator.py` `run()` (line 155, synchronous 10-step CLI pipeline), `pipeline/__main__.py` |

Code citations (`file:line`) in all ADRs refer to the committed P02 base `dc56b50`. P01 is changing these files in the uncommitted working tree, so working-tree line numbers differ, and some cited functions (e.g. `orchestrator._fault_probes`, `deploy.rollback_verified`) no longer exist there.

## Context

Today one CLI process does everything. `python -m pipeline run --fault F06` calls `orchestrator.run()`. That one process:

1. starts or reuses the baseline container;
2. builds and deploys the faulty image;
3. watches for an incident;
4. calls the provider;
5. runs gates through `sandbox.run_gates`;
6. calls `decide()`;
7. deploys through `deploy.release()`;
8. appends evidence through `record.append_row()`;
9. restores the baseline.

State lives in process memory and in `runs/<run_id>/run.json`. That file says `"outcome": "running"` until `finish()` runs. Four legacy runs never got that far (D9; [02 §7](../02_domain_model.md)). Container names are global: `APP_CONTAINER = "autoimmune-app"` in `pipeline/deploy.py:37` and `pipeline/detector.py:34`. A concurrent run therefore replaced another run's container (D6; `docs/protocol_v1.md` §9, run `f06-rule-scripted-20261111t165633z`). There is no API, so approvals are typed into stdin (D7). The frontend reads a static file.

The final product needs the following, on Windows laptops with Docker Desktop, for a team of 3 with about 3 weeks:

- an authenticated API with approvals and an event stream for the UI (P16, P17);
- durable, resumable jobs (P05);
- two targets processed at the same time without crosstalk (P05 acceptance);
- a clear trust split, so that the internet-facing process never holds host-level Docker access or provider keys (kernel S-G11).

## Decision

1. **One Python 3.12 codebase, one container image, several process roles** (selected by entrypoint). Each role maps to a kernel transition owner:

   | Process role (PROPOSED name) | Kernel owner(s) | DB role | May | Must never |
   |---|---|---|---|---|
   | `api` (FastAPI control plane) | `control_plane_api` | `ai_api` | authenticated commands (create run, cancel, verdicts, kill switch); reads; SSE from the outbox | hold the Docker socket, execute repository code, call a model, read the `evaluator` schema |
   | `worker` (trusted worker supervisor) | `worker`, `detector`, `reaper`, and the logical owner `release_worker` (job kinds `release.execute`, `release.reconcile`, `benchmark.stage`) | `ai_worker` | claim jobs; launch runner containers; model egress only inside `run.diagnose` / `run.draft` jobs (`Job.model_egress`); write `Release`, `Environment.current`, `EnvironmentLease` only from the release job kinds and only under the environment lease token | call a model from a release job; read evaluator data |
   | runner (not this codebase) | none | none | run adapter commands in an execution profile (ADR-0005) | open network, use secrets, mount the Docker socket, mount evaluator data |
   | offline evaluator (separate CLI, ADR-0010) | none at runtime | `ai_evaluator` | read runtime exports; write the research and evaluator stores | run inside `api` / `worker` |

2. **The supervisor manages bounded worker slots.** It runs N job slots (proposed default 2 on a laptop, measured in P18) as child processes. It renews leases every 15 s (kernel: TTL 60 s, reaper grace 15 s). It can kill a hung slot together with the containers that carry that slot's `io.autoimmune.*` labels, without losing the supervisor. Self-fencing follows [03 §3](../03_state_machines.md): after two failed heartbeats, or less than 20 s of remaining TTL, the slot starts no new external action and commits nothing more.

3. **Processes communicate only through PostgreSQL.** The API inserts a `Job` in the same transaction as the state change. Workers write facts, state and `Event` rows in one transaction. The API serves the event stream from the `events` table. There is no RPC between processes and no broker (ADR-0002).

4. **Module boundaries inside the codebase (logical modules, PROPOSED).**
   - Physical paths follow the kernel `EngineRef.code_sha256` roots and the sibling [09 §2](../09_ownership_and_integration.md) layout, adopted in ADR-0015:

     | Logical module | Path |
     |---|---|
     | `domain` | `pipeline/kernel/` |
     | `adapters` | `adapters/` |
     | `jobs`, worker | `worker/` |
     | `runner` | `worker/runner/` |
     | `detect` | `worker/detect/` |
     | `release` | `worker/release/` |
     | `store` | `persistence/` |
     | `api` | `api/` |
     | `providers` | `pipeline/providers.py` |

   - Dependencies point inward to `domain` and `contracts`.
   - `api` never imports `runner`, `providers` or `release`. A pytest import-walk test enforces this (no extra dependency).

   | Module | Content | Origin |
   |---|---|---|
   | `contracts` | Loads and validates `contracts/v1` | new |
   | `domain` | Pure code: `gate_verdict()`, scope admission `scope-v1`, decision policies (B3 = `decide-v1`), selection `select-v1.1`, canonical JSON hashing | wraps `pipeline/decide.py` (unchanged semantics) |
   | `store` | Postgres repositories; artifact store (ADR-0003) | replaces `pipeline/record.py` for kernel runs |
   | `jobs` | Claim, lease, retry, outbox | new |
   | `adapters` | `java-maven`, `python-pytest` (ADR-0004) | absorbs `pipeline/sandbox.py` command logic |
   | `providers` | LLM boundary (ADR-0007) | wraps `pipeline/providers.py` |
   | `runner` | Docker launch of execution profiles (ADR-0005) | absorbs `sandbox_args`, `run_container` |
   | `release` | Release adapter (ADR-0008) | replaces `pipeline/deploy.py` release path |
   | `detect` | Detector loop and observation (ADR-0012) | wraps `pipeline/detector.py`, `pipeline/observe.py` |
   | `api` | FastAPI routers | new |
   | `telemetry` | OpenTelemetry and Prometheus setup | new |

5. **The legacy CLI stays.** `python -m pipeline run --fault ...` remains the legacy benchmark path until the cut-over in ADR-0015. A new CLI (PROPOSED) is an authenticated API client. It never bypasses the API to issue verdicts.

## Alternatives considered

| Option | Pros | Cons | Verdict |
|---|---|---|---|
| A. Keep the synchronous CLI with file state (status quo) | No new infrastructure; works today | No durable state or recovery (D9); no concurrency control (D6); no authenticated approvals (D7); nothing for P16/P17 to call | Rejected |
| B. Microservices (detection, diagnosis, validation, decision, release, research as separate services with a broker) | Independent scaling and deploys; per-service fault isolation | 6+ deployables, a broker, per-service outboxes and version skew; distributed transactions across stages; heavy on Docker Desktop laptops; no measured scaling need (P18's example SLO is 2 isolated jobs); does not fit 3 people and 3 weeks | Rejected |
| C. Monolith in which the API process also executes jobs (in-process background tasks) | One process, simplest deploy | The internet-facing process would need the Docker socket and provider keys (breaks S-G11); a job crash or memory blow-up takes request handling down | Rejected |
| D. Workflow engine (Temporal, Airflow, Argo Workflows) | Durable execution and retries built in | New heavy infrastructure (server, own DB, or Kubernetes); new programming model; still needs our own fencing for Docker side effects; learning curve; no measured need | Rejected for v1 |
| **E. Modular monolith API plus one trusted worker supervisor (which also runs the release job kinds), one image, coordinated through PostgreSQL** | Trust split between the internet-facing API and the worker by process role and DB role; one image and one migration set; contract changes in one PR; fits Compose | The worker holds Docker access (see consequences); single host | **Chosen** |
| F. E plus a separate `release-worker` container with DB role `ai_release` (the first draft) | Separate audit identity for release writes | On one Docker Desktop host both hold the root-equivalent socket, so the split is audit-only (RR-06) and costs a container, a role and the write-once artifact gap ADR-KI-2; P08 is one person in one week | Rejected for v1 (M4); the logical owner `release_worker` and lease fencing stay, so a later split needs no contract change |

## Consequences

**Positive**
- The internet-facing component has no Docker socket, no repository code execution and no model egress. Its compromise exposes DB rows that `ai_api` can read, not the host.
- One image and one migration set keep the integration overhead low enough for a 3-person team.
- Every transition in `contracts/v1/state_machines.json` maps to exactly one process role. That makes ownership testable.

**Negative**
- `worker` (including the release job kinds) talks to the Docker Engine. That is effectively root on the Docker Desktop VM, so a compromise of those processes compromises the lab host. Mitigations:
  - they run only reviewed code;
  - they never execute repository code themselves (runners do);
  - they publish no ports;
  - the API never gets the socket.
- On one Docker Desktop host a worker/release split would share one daemon and be for audit only, **not** a security boundary ([03 §8.3](../03_state_machines.md)), so v1 does not split them (M4). Release writes are still separated logically: owner `release_worker`, environment-lease fencing, and the trust matrix in 03 §8.9.
- Scaling beyond one host needs the optional Kubernetes path (ADR-0006). High availability is not claimed.

**Residual risks**
- A bug in `domain` affects all roles. The guards are the contract tests and the B3 replay test over legacy decisions. [02 §4.15](../02_domain_model.md) reports 240/240; this ADR did not re-run it.

## AGENTS.md impact (needs owner approval; AGENTS.md is not edited by this ADR)

- *Stack*: adds FastAPI, PostgreSQL and a worker service next to the Python CLI.
- *Layout*: adds new packages. `pipeline/` stays for the legacy CLI.
- The *LLM boundary* and *Integrity rules* sections stay unchanged.

## Verification (planned; nothing executed for this ADR)

| Check | Owner |
|---|---|
| Import-boundary pytest: `api` does not import `runner`, `providers` or `release` | P05/P16 |
| `docker inspect` of the Compose `api` container shows no `/var/run/docker.sock` mount and no provider key in its environment | P18 |
| Worker kill during gating, approval wait and release; lease recovery; stale-worker fencing | P05/P08 |
| Two targets processed concurrently with no shared names, ports or rows | P05 |

## Open questions for sign-off

- Default slot count (2) and per-project `max_concurrent_validations`: measure on the team laptops (P18).
- Whether `detector` and `reaper` run inside the `worker` container (proposed) or as a separate container. A separate container is only worth it if the detector poll interval suffers under gate load. Measure first.
