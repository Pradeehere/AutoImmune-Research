# ADR-0013: React console with an authenticated live mode and a static, digest-verified snapshot fallback

| Field | Value |
|---|---|
| Status | Proposed — pending integration sign-off |
| Date | 2026-11-19 |
| Package | P02 |
| Deciders | Integration owner and team. **Not signed.** Drafted by an AI agent. |
| Implementation | The static mode EXISTS in a legacy form (`frontend/src/App.tsx` fetches `/data/evidence_snapshot.json`). Live mode, the bundle format and verification are **PROPOSED**. Owner packages: P16 (API/SSE), P17 (UI), P13–P15 and the evaluator (snapshot export). |
| Defects addressed | D11 |
| Kernel references | `research_snapshot.schema.json` (`ResearchSnapshot`, `Metric`, `Claim`, `SnapshotTable`, `visibility`); `event.schema.json` (SSE ids); [02 §4.23](../02_domain_model.md) |
| Wraps | `frontend/src/App.tsx` (line 84 fetch), `frontend/public/data/evidence_snapshot.json`, `tools/export_ui_data.py` (default output path set at line 724) |

## Context

- **Data path.** The React/TypeScript/Vite console (`DESIGN.md`) loads one static file, `/data/evidence_snapshot.json`.
- **Producer.** `tools/export_ui_data.py` writes it to `frontend/public/data/` and `results/`.
- **Problems with that file (D11).** It includes authored case-study prose. The P00 audit found:
  - UI claims that are hard-coded and not source-linked;
  - fake fallbacks;
  - unknown values that could render as 0.
- **What is needed next.**
  - P16/P17 need a live operational console (projects, incidents, runs, approvals, releases) over an authenticated API with SSE.
  - The jury demo and any public page must work without a backend and without network.
  - The prompts require the static snapshot mode to stay as a fallback.

## Decision

1. **One app, two explicit data modes.** The mode is fixed at build or deploy time (PROPOSED `VITE_DATA_MODE=live|snapshot`) and shown permanently in the UI chrome.

   | Mode | Data source | Pages | Who uses it |
   |---|---|---|---|
   | `live` | Authenticated API (P16) and SSE from the outbox (`id: <stream type>:<stream id>:<seq>`, `Last-Event-ID` resume) | Operational: projects, incidents, runs, candidates and gates, approvals, releases, audit. Research pages read sealed snapshots **through the API** | Team on the private lab |
   | `snapshot` | A static, sealed snapshot bundle | Research pages and read-only evidence views permitted by the bundle's visibility | Public site; offline jury laptop |

2. **No silent fallback.**
   - If the API is unreachable in `live` mode, the console shows an explicit error and reconnect state. It may offer a link to a named snapshot (label, `sealed_at`).
   - It never quietly substitutes static data for live data.
   - Snapshot pages always show a banner with: snapshot label, layer, `sealed_at`, the first 12 hex characters of `snapshot_sha256`, the stale flag, and "static snapshot — not live".
3. **Bundle format.** The exact layout is specified by the sibling P02 document [07 §12](../07_research_protocol_versioning.md) (PROPOSED). This ADR adopts it and does not restate it:
   - `frontend/public/data/research/index.json`, with per-item `file` and `file_sha256`;
   - one `ResearchSnapshotView` file per snapshot;
   - team-build table bytes under `tables/<sha256>.<ext>`;
   - a **parity rule**: the static content equals what `GET /v1/public/research/snapshots/{id}` (public build) or `GET /v1/research/snapshots/{id}` (team build) returns.

   The architecture-level decisions are:
   - The bundle is produced only by the offline evaluator's exporter, from sealed snapshots.
   - The UI verifies every file's SHA-256 with WebCrypto (`crypto.subtle.digest`) before rendering. WebCrypto needs a secure context (https or `localhost`). When verification is unavailable or fails, the page shows "integrity not verified" or "integrity failed" and renders no numbers.
   - The UI does not recompute canonical-JSON `content_sha256` (Python is the only canonical hasher). It verifies byte hashes only.
4. **Rendering rules (D11).**
   - Only values present in the snapshot are rendered, each with its provenance: `metric_id`, `population_id`, cohort, unit of analysis, condition (`policy_label`, `gate_suite`, `input_contract`), numerator and denominator, interval method and bounds, and `source.selector`.
   - A `Metric.status` other than `available` is rendered as words ("undefined (zero denominator)", "insufficient data", "unavailable", ...). It is never rendered as 0, as an empty cell that reads like zero, or as a placeholder number.
   - No research metric is recomputed in React.
   - No count, rate or claim is hard-coded in TSX. Claims render with their `status` (verified, unverified, withdrawn).
   - Live, replay, scripted and rule badges are shown wherever the producer kind is relevant.
5. **Public versus team.**

   | Site | Bundle | Contains | Infrastructure |
   |---|---|---|---|
   | Public | `public_ok` publication snapshot | Aggregate metrics and allowlisted claims only: no tables, diffs, logs, labels, reviewer ids or hidden-test data (schema rule) | Static hosting only; no API, no login, no runner, no model endpoint |
   | Team / jury | `team_private` snapshot (may include tables) | Per-candidate tables | Served on `localhost` from the team laptop; never deployed publicly |

   Pages that need per-candidate tables (e.g. the patch inspector) are disabled in public mode with an explanation. They are never filled with placeholder data.

   **Relation to the OpenAPI public endpoints.** The OpenAPI draft defines unauthenticated `GET /v1/public/research/snapshots[/{id}]` (`public_ok` only). They are useful inside the private lab and as the parity reference for the exporter. **This ADR decides that the control-plane API is not exposed to the internet.** The internet-facing public console is static hosting of the exported public bundle.

   Exposing only `/v1/public/*` to the internet through a reverse-proxy path allowlist is a recorded alternative. It is rejected for v1 because the internet would then reach a process that holds DB credentials. It needs explicit owner approval and a P18 security review if chosen.
6. **Transition from the legacy file.**
   - The current `evidence_snapshot.json` is **not** `public_ok`. It contains per-candidate oracle labels, diffs and authored prose ([07 §12](../07_research_protocol_versioning.md)). It is therefore excluded from any public build **now**.
   - It stays readable in the team build only, until P17 ships the bundle reader, with the banner "legacy, unsealed development-pilot export (not a research snapshot)". The file itself is not modified. *Note, 2026-12-17: on owner instruction it was later replaced by a current `tools/export_ui_data.py` export (`export-v4`, schema 2); the earlier file remains in Git history, and the replacement is still not `public_ok`.*
   - The research part of `tools/export_ui_data.py` becomes the bundle exporter (evaluator generator). Authored prose moves into `Claim` text that is linked to metric ids, or is dropped.
7. **Synthetic UI fixtures.**
   - The UI may be developed against a checked-in synthetic TEST fixture (`origin = synthetic_fixture`, `created_by = test:*`), clearly segregated from real data.
   - A release build in `snapshot` mode refuses a bundle whose snapshot origin is `synthetic_fixture` (build-time check).

## Alternatives considered

| Option | Pros | Cons | Verdict |
|---|---|---|---|
| Live-only console | One code path | The jury demo and public page depend on a backend and network | Rejected |
| Automatic silent fallback to static data | Always shows something | Stale data shown as live is misleading (D11) | Rejected |
| Keep the authored export (status quo) | No work | Hard-coded and unsourced claims; no seal; zero-for-unknown risk | Rejected |
| Server-side rendering of research pages | Hides raw files | Needs a server for the public site; more infrastructure; no integrity gain | Rejected |
| Public site backed by the live API with read-only roles | Always current | Exposes the private lab API surface to the internet | Rejected |
| Internet exposure of only `/v1/public/*` through a proxy path allowlist | No export step | The internet reaches the API process (DB credentials, shared runtime); the allowlist is a single misconfiguration away from the private API | Rejected for v1; open for owner decision with a P18 review |
| **Live mode for operations; sealed, digest-verified static bundles for research and public** | Honest provenance; offline demo; minimal public attack surface | Two modes to test; bundles must be re-exported per snapshot | **Chosen** |

## Consequences

**Positive**
- Every number on screen can be traced to a sealed snapshot and its generator.
- The public site has no server-side attack surface.

**Negative**
- Research pages change only when a new snapshot is sealed and exported, not live. This is intentional.
- P17 must implement the integrity check and the non-value rendering states. Playwright tests cover missing data, a corrupted file and a stale snapshot.

## Verification (planned; not executed)

| Check | Owner |
|---|---|
| A bundle with one modified byte shows "integrity failed" and renders no numbers | P17 |
| A metric with `status = undefined_zero_denominator` renders as words, not 0 | P17 |
| A `public_ok` build contains no tables, diffs or labels (bundle content scan) | P17/P18 |
| API down in live mode shows an explicit error state, with no silent swap | P17 |
| The release build rejects a synthetic fixture bundle | P17 |
