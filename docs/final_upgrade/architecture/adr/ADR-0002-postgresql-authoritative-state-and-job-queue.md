# ADR-0002: PostgreSQL as authoritative state with a Postgres-backed job queue, leases and transactional outbox

| Field | Value |
|---|---|
| Status | Proposed — pending integration sign-off |
| Date | 2026-11-19 |
| Package | P02 |
| Deciders | Integration owner and team. **Not signed.** Drafted by an AI agent. |
| Implementation | **PROPOSED.** No database exists in the repository today. Owner packages: P04 (schema, migrations, roles, import), P05 (queue, leases, reaper). |
| Defects addressed | D6, D9, D10, D12 (DB roles) |
| Kernel references | [03 §3 Job machine and retry matrix](../03_state_machines.md), §8.1–8.3, §8.6; [02 §4.19–4.22](../02_domain_model.md) (`Job`, `EnvironmentLease`, `Event`, `EventStreamHead`) |
| Replaces | `runs/<run_id>/*.json` as live state; `pipeline/record.py` `append_row()` (line 187) for kernel runs |

## Context

All state today is files:

- **Live run state.** `runs/<run_id>/run.json` is rewritten on finish. If the process dies, it stays `"outcome": "running"` (D9).
- **Evidence rows.** `record.append_row()` validates a row against `EVIDENCE_SCHEMA`, then opens `results/evidence.jsonl` in append mode and writes one line. Nothing makes the append atomic or deduplicated. A crash mid-write or a repeated call duplicates or truncates rows (D10).
- **Run ids.** Ids like `f01-rule-scripted-20261111t174429z` are derived from a timestamp and can be reused.
- **Candidate ids.** Ids like `F01-scripted-17c59e87` collide across runs (audit F-05).
- **Concurrency.** There is no queue and no lock. Two overlapping runs on 2026-11-11 contaminated deploy outcomes (D6, `docs/protocol_v1.md` §9).

The kernel needs features that only a transactional DBMS provides:

- compare-and-set transitions in one transaction with the next job and the Event row ([03 §1](../03_state_machines.md));
- gapless per-stream event sequences;
- leases with strictly increasing fencing tokens;
- partial unique indexes ("one non-terminal Run per incident", "one non-terminal Release per environment");
- insert-only triggers;
- separate DB roles per plane.

## Decision

1. **PostgreSQL is the single authoritative store** for runtime, research and evaluator metadata.
   - Version: PostgreSQL 16, image pinned by digest. Version PROPOSED, to be confirmed in P04.
   - Schemas: `runtime`, `research` and `evaluator`.
   - Roles, as in the [03 §8.9 trust matrix](../03_state_machines.md): `ai_api`, `ai_worker` (which also performs the release job kinds; no `ai_release` in v1, M4) and `ai_evaluator`, plus a migration-only owner role (PROPOSED `ai_migrator`).
   - Runtime roles have no `USAGE` on `evaluator`.
   - Event rows: runtime roles may `INSERT` and `SELECT` only; a trigger rejects `UPDATE`/`DELETE`.
2. **The job queue is a table** (`Job`, `job.schema.json`).
   - **Claim.** `SELECT ... FOR UPDATE SKIP LOCKED`, ordered by `priority DESC, not_before`, within a global and per-project concurrency budget (J2).
   - **Lease.** Each claim takes a token from `fencing_seq`. TTL 60 s, heartbeat 15 s, reaper grace 15 s.
   - **Self-fence.** The first statement of every job-scoped write transaction is `SELECT 1 FROM jobs WHERE id = :job AND status = 'RUNNING' AND lease_token = :token FOR UPDATE`. Zero rows means roll back and stop.
   - **Retries.** `max_attempts` and backoff follow the [03 §3 retry matrix](../03_state_machines.md).
   - **Dead letters.** `DEAD` is the dead-letter state. The reaper turns a dead stage job into Run `FAILED` (R20, R24).
3. **Transactional outbox.**
   - Every state transition writes its `Event` in the same transaction.
   - `stream_seq` comes from `UPDATE event_streams SET last_seq = last_seq + 1 ... RETURNING last_seq` (S-G10). It is gapless per stream in commit order.
   - SSE readers resume from `(stream type, stream id, seq)`. There is no global `bigserial` cursor ([03 §8.6](../03_state_machines.md)).
   - `LISTEN/NOTIFY` may wake workers and SSE handlers as a latency hint only (PROPOSED). Correctness never depends on it: workers and SSE handlers also poll (proposed 1–2 s).
4. **EnvironmentLease** is one row per environment. It is the only strict lock (ADR-0009). Every `Release` write is fenced by its token, with one explicit exception: The API's only Release write is `UPDATE releases SET abort_requested_at = now() WHERE id = :id AND abort_requested_at IS NULL AND status NOT IN (terminal)`; it does not change version or status, is not a transition and is not lease-fenced (C4).
5. **Integrity in the database.** The database enforces:
   - partial unique indexes and natural keys from [02 §4](../02_domain_model.md);
   - CHECK constraints for the schema rules SQL can express;
   - insert-only triggers for the kinds marked insert-only in [02 §2](../02_domain_model.md); `LlmCall` ("intent + one completion update") gets a trigger allowing exactly one UPDATE from outcome `lost_in_flight` (m7);
   - triggers that make terminal rows immutable.

   JSON Schema validation still runs in Python at the write boundary, as `record.validate_row()` does today. The kernel schema is normative (ADR-0014).
6. **Access layer.** SQLAlchemy 2.x Core with psycopg 3, and Alembic migrations (PROPOSED, P04). State transitions are explicit SQL (`UPDATE ... WHERE id AND version AND status`), not ORM unit-of-work magic. That keeps the CAS visible and testable.
7. **Bytes are never stored in rows.** Diffs, logs, reports, prompts and model output go to the artifact store (ADR-0003). Rows hold `ArtifactRef`s.
8. **Storage location.** Postgres data lives in a Docker named volume. It never goes in the OneDrive-synced working copy, where sync and file locking can corrupt a live database.
9. **Redis, Kafka and RabbitMQ are not deployed in v1.** Redis may be added later only if all of these hold:
   - a measured need appears, for example SSE fan-out beyond what Postgres polling sustains in the P18 load test;
   - it serves only as a cache or notification layer;
   - it never holds authoritative state.

## Alternatives considered

| Option | Pros | Cons | Verdict |
|---|---|---|---|
| Files (status quo) | Simple, human-readable | No transactions, locks, uniqueness or recovery (D6, D9, D10) | Rejected |
| SQLite | One file, zero ops | One writer at a time; no `SKIP LOCKED`, no roles or schemas (so no D12 role separation), no `LISTEN/NOTIFY`; weak for concurrent workers | Rejected |
| Redis (RQ/Celery) as queue plus Postgres for state | Mature task libraries | Two stores, so enqueue and state change are not atomic and an outbox is needed anyway; visibility-timeout semantics differ from kernel leases and give no fencing token; one more stateful container and its persistence settings | Rejected |
| Kafka / RabbitMQ | Streaming and fan-out at scale | Heavy to operate on laptops; throughput need is tens of jobs per hour; still needs a DB for state | Rejected |
| Managed cloud queue (SQS etc.) | No ops | External dependency and cost; does not work offline for the jury demo; credentials | Rejected |
| Postgres queue libraries (e.g. procrastinate) | Less code to write | Their lease, retry and fencing semantics must match J1–J10 exactly; one more dependency to audit | **Option for P05**: use only if it maps 1:1 to the kernel job machine, otherwise hand-write about 200 lines of SQL |
| **PostgreSQL for state, queue, leases and outbox** | One transactional boundary for state, next job and event; roles enforce planes; mature, free, one container | Polling load; Postgres is a single point of failure | **Chosen** |

## Consequences

**Positive**
- A crash between a stage commit and the next enqueue is impossible, because both happen in one transaction ([03 §8.5](../03_state_machines.md)).
- Duplicate jobs, decisions, gate results and approval consumptions are blocked by unique keys. Concurrent release attempts are blocked by the fencing token (ADR-0009).
- DB roles make "the runtime cannot read labels" a database fact, not a convention (D12).

**Negative**
- Postgres is a single point of failure. P04/P18 must deliver and verify backup and restore (logical dump plus artifact volume snapshot, ADR-0003).
- Polling costs a little CPU. That is acceptable at lab scale; P18 measures it.
- Docker Desktop VM clock jumps after laptop sleep can expire leases early. Leases and timestamps use the DB server clock (`now()`), and the self-fencing margin covers short jumps. The residual risk is a stale Docker action (ADR-0009).

## AGENTS.md impact (needs owner approval)

*Stack* says "JSON artifacts per run in runs/<run_id>/ and one row per candidate in evidence.jsonl". For kernel runs this becomes "rows in PostgreSQL plus content-addressed artifacts". `runs/` and `results/evidence.jsonl` remain immutable legacy sources (ADR-0015).

## Verification (planned; not executed)

| Check | Owner |
|---|---|
| Migrations on an empty DB and on a migrated DB; downgrade path | P04 |
| Claim race: N workers, M jobs, every job claimed once per attempt; expired lease taken over with a higher token; stale write matches 0 rows | P05 |
| Interrupted transaction leaves no half-state (kill between statements) | P04/P05 |
| `ai_worker` cannot `SELECT` from `evaluator.*` (permission error expected) | P04 |
| Event `stream_seq` gapless under concurrent writers; SSE resume with `Last-Event-ID` | P05/P16 |
| Backup and restore on an isolated DB, with row and hash parity | P04/P18 |
