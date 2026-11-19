# ADR-0003: Content-addressed, append-only artifact store with SHA-256 manifests

| Field | Value |
|---|---|
| Status | Proposed — pending integration sign-off |
| Date | 2026-11-19 |
| Package | P02 |
| Deciders | Integration owner and team. **Not signed.** Drafted by an AI agent. |
| Implementation | **PROPOSED.** Owner package: P04 (store and import). P06 sets the runner input/output rules; P18 handles backup and the optional S3 backend. |
| Defects addressed | D10, D11, D12 |
| Kernel references | `common.schema.json#/$defs/ArtifactRef`, `RuntimeArtifactRef`, `ArtifactRole`, `RetentionClass`, `Redaction`; [02 §3 retention](../02_domain_model.md), §4.26 |
| Replaces | Per-run files under `runs/<run_id>/<candidate_id>/` (`candidate.diff`, `gates.json`, `v0.log` ...); tool outputs written into `results/`; the repository-local `cache/` |

## Context

Today the bytes that make up the evidence live as plain files:

- `runs/<run_id>/` holds `run.json`, `incident.json`, `diagnosis.json`, `patches.json`, `choice.json`, `summary.json`, and one directory per candidate with `candidate.diff`, `gates.json`, `decision.json` and `v*.log`.
- `gates.json` stores only a 25-line log tail (`LOG_TAIL_LINES` in `pipeline/sandbox.py:43`).
- Analysis tools write their outputs into `results/` by default. Derived files there go stale and can overwrite earlier outputs (D11, D12).
- `cache/` holds about 100 provider responses as `<sha256>.json` (103 entries listed on 2026-11-19). It sits inside the repository folder, which is synced by OneDrive on the team laptop.
- Nothing records a hash manifest of a run. Nothing stops a later tool from rewriting a file.

The kernel requires the following:

- every byte payload is referenced by an `ArtifactRef` (`sha256`, `size_bytes`, `media_type`, `role`, `store`, `redaction`, `retention`);
- bytes are verified on every read;
- evaluator-only roles (`hidden_test_bundle`, `reference_fix`, `fault_injection`, `label_set`, `oracle_report`, `adjudication_record`, `blind_mapping`, `split_manifest`, `legacy_source`) live only in the `evaluator` store.

## Decision

1. **Content addressing.** The storage key is the SHA-256 of the exact bytes. Layout (PROPOSED): `<root>/sha256/<h[0:2]>/<h[2:4]>/<h>`. Identical bytes, such as the same diff in two runs, are stored once.
2. **Two physically separate stores**, matching `ArtifactRef.store`:

   | Store | Who can read and write it |
   |---|---|
   | `runtime` | `worker` (including the release job kinds) writes once, and `api` writes once for the upload roles `test_source` and `diff`; `api` reads, limited to the download allowlist; the evaluator reads |
   | `evaluator` | Only the offline evaluator reads and writes |

   - Each store has its own volume or bucket and its own credentials.
   - The evaluator store is never mounted into `api`, `worker` or any runner.
   - The kernel schema already forces evaluator roles into the evaluator store, and that store's retention to `evaluator_restricted`.
3. **Write protocol (append-only).**
   1. Stream the bytes to a temp file on the same filesystem, hashing while writing.
   2. `fsync` the file.
   3. If the final path is absent, `os.replace` into place and `fsync` the directory. If it is present, re-hash the existing file. Equal bytes are a no-op (idempotent). Different bytes are an integrity alarm: `artifact.integrity_failed` security Event.
   4. Only then commit the DB row that references the `ArtifactRef`.

   A crash leaves at most an unreferenced file, never a reference to missing bytes.
4. **Read protocol.** Re-hash on every read. A mismatch is a security Event, and for an in-flight run `RunFailure integrity_violation` (never retried).
5. **Orphan reconciliation.** A periodic job reports files that no row references and that are older than a grace period (proposed 24 h). It deletes nothing in v1 (point 9); it only reports.
6. **Manifests.**
   - A run's artifact manifest is the sorted list of its `ArtifactRef`s. It is itself stored as an artifact (role `export`), and its hash is recorded in the run's terminal Event.
   - Research datasets use `members_manifest` and `exclusions_manifest` ([02 §4.23](../02_domain_model.md)).
   - Every export bundle (UI snapshot, artifact package for the paper) carries a `SHA256SUMS` file.
7. **Backends.**
   - **v1:** a local filesystem on Docker named volumes (PROPOSED `ai-artifacts-runtime`, `ai-artifacts-evaluator`). Never inside the OneDrive-synced working copy.
   - **S3-compatible** (for example MinIO): offered through the same interface only if P18 deploys to a VM that needs object storage. In that case use bucket versioning with object lock in compliance mode for append-only behaviour.
8. **Access and redaction.**
   - Runners never mount a store. They receive read-only copies of their inputs and a size-capped output directory (ADR-0005).
   - The API serves downloads only for roles on an allowlist per user role. `raw_restricted` artifacts (prompts, raw model output) are admin-only and never public.
   - Logs pass a deterministic secret-redaction filter before storage, and the `redaction` value records whether it changed anything.
9. **Retention.** `RetentionClass` follows [02 §3](../02_domain_model.md):

   | Class | Kept |
   |---|---|
   | `permanent` | Never deleted |
   | `study` | Study end + 1 year |
   | `operational` | 90 days after the run is terminal (proposed) |
   | `evaluator_restricted` | Evaluator store only |

   **No deletion in v1** (C8c): there is no purge role and no deletion `event_type` yet (05 API-7). The periods above only say when an artifact becomes *eligible*. Proposed for kernel-v2: a purge job with its own role and an `artifact.purged` event type; until then nothing is deleted, by hand or by job. An artifact referenced by a sealed `ResearchSnapshot` is never deleted while that snapshot exists. Legacy source bytes (role `legacy_source`) live in the evaluator store with retention `permanent` (schema rule; API-13 closed).
10. **Ephemeral scratch.** Workspaces and runner scratch directories are deleted at job end and never referenced by an `ArtifactRef`. Their full logs are stored as artifacts with role `gate_log`, not as tails.
11. **Legacy sources** (`runs/`, `results/`, `cache/`) are never modified. P04 imports their bytes as `legacy_source` artifacts into the evaluator store, with `line_sha256` idempotency (ADR-0015).

## Alternatives considered

| Option | Pros | Cons | Verdict |
|---|---|---|---|
| Bytes in PostgreSQL (`bytea` / large objects) | One store, one backup | Table bloat (logs and test reports can be MBs); slower backups; the kernel forbids inlining bytes; P04 rules out bloated rows | Rejected |
| Path-based mutable layout (`runs/<id>/...`, status quo) | Easy to browse by hand | Overwrites and collisions; no dedupe; no integrity check; tools write into evidence by default (D10, D12) | Rejected |
| Git LFS / DVC | Versioning tools | Not append-only by construction; developer tooling, not a runtime store; network remotes | Rejected |
| MinIO from day one | S3 API parity with cloud | One more container and credential set on every laptop; no measured need | Deferred (P18, only if a VM deployment needs it) |
| **Content-addressed write-once files on named volumes, two stores, manifests** | Dedupe; integrity verifiable on every read; exports reproducible; simple | Needs retention and orphan jobs; browsing needs a tool or the API | **Chosen** |

## Consequences

**Positive**
- Evidence cannot be silently rewritten. Every number in a snapshot can be traced to bytes with a hash (D11).
- Physical separation of evaluator bytes makes D12 a property of mounts and credentials.

**Negative**
- People can no longer browse `runs/` folders for new runs. P16 must provide artifact listing and download, and P04 a CLI export.
- Backups must be consistent: dump PostgreSQL first, then snapshot the artifact volume. Because rows only reference fully written files, a later volume snapshot is a superset. Restore is verified in P04/P18.

**Residual risks**
- An admin with volume access can still delete files outside the retention job. Detection: the read-time hash check and the periodic manifest verification (proposed: verify every manifest of sealed snapshots weekly).

## Verification (planned; not executed)

| Check | Owner |
|---|---|
| Kill during write: no row references a missing or partial file; a rerun is idempotent | P04 |
| Corrupt one stored file: the read raises an integrity failure and writes a security Event | P04 |
| A runtime container cannot see the evaluator volume (`docker inspect` mounts, plus an attempted read) | P06 |
| Legacy import twice: no duplicate logical records; byte hashes equal the source files | P04 |
