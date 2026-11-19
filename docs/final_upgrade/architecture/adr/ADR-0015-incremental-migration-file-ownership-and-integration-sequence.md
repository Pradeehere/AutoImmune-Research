# ADR-0015: Incremental migration of the existing pipeline (wrap, don't rewrite), file ownership and integration sequence

| Field | Value |
|---|---|
| Status | Proposed — pending integration sign-off |
| Date | 2026-11-19 |
| Package | P02 |
| Deciders | Integration owner and team. **Not signed.** Drafted by an AI agent. Package owners are the **proposals** from `00_READ_FIRST.md`. |
| Implementation | **PROPOSED** plan. Nothing has been migrated. |
| Defects addressed | All D1–D14 by sequencing the ADRs. Also protects the legacy evidence (integrity rules). |
| Kernel references | [02 §7 legacy mapping](../02_domain_model.md); `docs/final_upgrade/STATUS.md` |

## Context

- **What exists.** A working pipeline (`pipeline/*.py`, 3,478 lines at commit `dc56b50` by `git show | wc -l`) and pilot evidence: 222 legacy rows and their `runs/` directories. Analysis tools and a React console also exist.
- **In progress.** P01 is fixing current defects in the same working tree. While this ADR was being written, `git diff --stat -- pipeline` grew to 9 files, +1,803/−505 lines, uncommitted (plus changes in `tools/*` and `tests/*`). The legacy CLI that this migration preserves is therefore whatever P01 merges, not `dc56b50` itself.
- **Constraints.** 3 people, about 3 weeks; freeze target in the second week of December 2026.
- **00_READ_FIRST.** It says to keep the existing implementation and to use one branch or worktree per package on disjoint paths.

A rewrite would risk the only working end-to-end path and the reproducibility of the pilot numbers.

## Decision

1. **Strangler migration.** At every step the legacy CLI (`python -m pipeline run --fault ...`) still works. New kernel components wrap existing logic where its semantics are kept, and replace it only where a defect requires it.

   | Current (EXISTS) | Kernel destination (PROPOSED) | Kept semantics / change | Package |
   |---|---|---|---|
   | `pipeline/decide.py` `decide()` (policy `decide-v1`) | B3 implementation in `domain`, fed from `DecisionInput din-1` by a shim that builds the legacy `(gates, diagnosis, patch_meta, config)` arguments | **Unchanged semantics**. Acceptance target: the replay reproduces every legacy `decision.json` (240 per [02 §4.15](../02_domain_model.md), not re-counted here) | P05 (shim), P13 (replay test) |
   | `pipeline/sandbox.py` `run_gates`, `_maven`, `_semgrep`, `sandbox_args`, `new_findings` | `java-maven` adapter command plans and parsers, `runner` profiles, kernel `gate_verdict()` | V3 new-finding logic kept; PASS now needs positive evidence; baseline gates first | P03, P06 |
   | `pipeline/providers.py` (modes, retries, normalizer, scrubbing, cache) | `providers` boundary with `LlmCall` ledger and scoped cache | Modes and normalizer kept; rule-mode oracle path removed at runtime; scripted fixtures via the evaluator by hash | P07 |
   | `pipeline/detector.py`, `pipeline/observe.py` | `detect` loop writing `Observation` / `Incident`; probes from ProjectSpec | Rules and statistics kept; no `fault_id`; no per-fault probes | P07 |
   | `pipeline/deploy.py` | `release` adapter plus the release job kinds of `worker` | Smoke-before-cutover and health window kept; slots, route flip and digest verification added | P08 |
   | `pipeline/record.py` | `store` transactions (no JSONL for kernel runs) | Row validation idea kept (kernel schemas) | P04 |
   | `pipeline/orchestrator.py` `run()` | Job handlers per stage (`run.prepare` ... `release.execute`); the legacy CLI path stays as the benchmark runner | Stage order kept; baseline gates added before any model call | P05, P03 |
   | `pipeline/provenance.py` | `RunContext.config_bundle` (11 units) and `EngineRef` | `code_sha256` kept; `config_sha256` today covers only `decision.yaml` (D13), now all 11 units | P03, P05 |
   | `config/decision.yaml` | Split into decision-policy config (`max_diff_lines`, `sensitive_paths`), `ReleasePolicy`, `DetectionPolicy`, `ResourceLimits`, `LlmPolicy` | Values kept as v1 defaults, each hashed | P03 |
   | `config/probes.yaml` | `ProjectSpec.health.probes` (`ProbeSpec`) | Same 4 probes, re-recorded per baseline digest | P03, P08 |
   | `config/fault_probes.yaml`, `faults/*` | Evaluator / benchmark metadata (`BenchmarkCase`, `FixtureRecord`) | Never read by the runtime | P03, P11 |
   | `config/semgrep.yml` | Config unit `scanner_rules` (read-only mount) | Same rules; `--disable-nosem` added | P06 |
   | `cache/` | Legacy provider-cache entries (read-only import) | Files untouched | P04, P07 |
   | `runs/`, `results/` | Legacy sources imported to the research and evaluator stores | **Never modified** | P04 |
   | `analyse.py`, `tools/*` | Evaluator generators writing sealed snapshots | Numbers must reproduce; outputs no longer written into `results/` | P10, P13–P15 |
   | `tools/export_ui_data.py`, `frontend/` | Snapshot bundle exporter; live and snapshot modes | Existing pages kept; data from snapshots only | P16, P17 |
   | `deploy/kubernetes/` | Unsupported examples (ADR-0006) | Unchanged | P18 (optional) |

2. **New code location follows the kernel.**
   - The kernel's `EngineRef.code_sha256` is specified as a "hash over `pipeline/`, `contracts/`, `adapters/`, `worker/` sources" (`run_context.schema.json#/$defs/EngineRef`). Behaviour-affecting code must therefore live under those roots, or D13 provenance silently misses it.
   - This ADR adopts the repository layout and per-package path ownership of the sibling P02 document [09 §2–§4](../09_ownership_and_integration.md) (PROPOSED), which is built on those roots. The legacy `pipeline` modules and CLI keep working unchanged beside the new directories.

   | Logical module (ADR-0001) | Path (09 §2) | Owner (proposed) |
   |---|---|---|
   | contracts | `contracts/v1/` | Integration owner |
   | domain (`gate_verdict`, scope-v1, canonical JSON, `din-1` builder) | `pipeline/kernel/` | Shared; P03, P04, P05 per 09 |
   | new policies (B4, B5) | `pipeline/policies/`; `pipeline/decide.py` (B3) untouched | P14, P09 |
   | adapters | `adapters/` | P03 (Agni) |
   | store (DB, migrations, artifact store, legacy importer) | `persistence/` | P04 (Nehal) |
   | jobs, worker supervisor, stage handlers | `worker/` | P05 (Nehal) |
   | runner | `worker/runner/` | P06 (Agni) |
   | detect | `worker/detect/`; provider boundary stays in `pipeline/providers.py` (P07 sole owner after P01 merges) | P07 (Agni) |
   | release | `worker/release/` | P08 (Nehal) |
   | V4 gate | `worker/gates/v4/` | P09 (Agni) |
   | api | `api/` (implements [`contracts/v1/openapi.yaml`](../../../../contracts/v1/openapi.yaml)) | P16 (Nehal) |
   | evaluator | `evaluator/` | P10–P15 (research leads) |
   | UI | `frontend/` | P17 (Pradeep) |
   | install and CI | `deploy/compose/`, CI workflows | P18 (all) |

   - `api/` and `persistence/` are outside the engine hash by design: they decide nothing. Any decision logic must stay in hashed roots.
   - The detailed legacy-import and data migration steps (identity, hashing, field mapping, expected counts) are in the sibling P02 document [08 migration plan](../08_migration_plan.md). This ADR covers only the architectural strangler decision.

3. **Integration sequence** (after the P01 review and **P02 sign-off**; matches `STATUS.md` dependencies):
   1. P02 sign-off: ADRs, kernel commit hash recorded, AGENTS.md amendments approved or rejected.
   2. In parallel on disjoint paths: P03, P04, P06. P10 runs in parallel throughout.
   3. P05, which needs P03 and P04.
   4. P07, which needs P03 and P06.
   5. P08, which needs P03–P07.
   6. P09, which needs P03, P06 and P07; development data only.
   7. P16, which needs P04–P08. P17's UI shell can start against a synthetic fixture once the OpenAPI is frozen.
   8. P18.
   9. P11–P15 after P10's protocol freeze.
   10. P19.

   The integration owner merges only reviewed work, re-runs integration tests after each merge, and records the merged commit in `STATUS.md`.
4. **Evidence cut-over.**
   - Until the kernel engine passes P05 acceptance, the legacy CLI may keep appending to `results/evidence.jsonl` (with P01 fixes), and the importer re-imports idempotently (`line_sha256`).
   - At cut-over, the final line hash of `results/evidence.jsonl` is recorded in `STATUS.md`, the file is treated as frozen, and all new data goes through the kernel.
   - Datasets select by `origin` and `gate_suite`, so legacy (`gs-legacy-1`) and kernel (`gs-2`) data are never pooled.
   - The cut-over date is an **owner decision**.
5. **Fallback if time runs out.**
   - If a kernel component is not accepted by the freeze, the demo and paper present the legacy pipeline as the pilot system, plus the components that were verified.
   - Unverified components are listed as not delivered. Nothing is claimed beyond what was demonstrated.

### AGENTS.md amendments this ADR set requires (owner approval needed; AGENTS.md is not edited here)

The full proposed AGENTS.md text, row by row, is in the sibling [09 §8](../09_ownership_and_integration.md). The table below is the ADR-level summary, kept so that each ADR's amendment is traceable. If the wording differs, the owner signs off one consolidated text.

| AGENTS.md text | Proposed amendment | ADR |
|---|---|---|
| *Stack*: Python CLI; JSON artifacts in `runs/<run_id>/`; one row per candidate in `evidence.jsonl` | Add FastAPI control plane, worker supervisor and PostgreSQL. Kernel runs store rows in PostgreSQL and bytes in the artifact store. `runs/` and `results/` become immutable legacy sources | 0001, 0002, 0003 |
| *Layout* | Add the new package directories; `faults/` becomes evaluator / benchmark data the runtime never reads | 0004, 0015 |
| *Gates* V1 "visible target test passes", V2 "full existing test suite passes" | V1 passes only if the baseline reproducer failed first. V2 runs the suite minus reproducers with no missing or extra-skipped tests vs the baseline. PASS needs positive evidence. V3 runs with suppressions disabled and full coverage | 0005 |
| *Decision* ESCALATE "config/security-sensitive path" | Add the pre-gate admission: protected paths (build, tests, scanner config, Docker files, migrations) are inadmissible and REJECTed. Sensitive paths still ESCALATE | 0004 |
| *Deploy and rollback*: build from patched source, keep previous image tag, `/actuator/health` | Package in the isolated `build` profile; image from the adapter template; digests not tags; health from the project's `HealthContract`; rollback by route flip with verification; `ABORTED` / `UNVERIFIED` states | 0005, 0008 |
| (approvals; not in AGENTS.md today) | Approvals only from authenticated reviewers via the API or the authenticated CLI; bound to content; single use; caller-declared sources are legacy-only | 0011 |
| *LLM boundary* | Unchanged. Add: runtime rule mode never reads `fault.json`; the provider cache is scoped per tenant and project | 0007 |
| *Integrity rules* | Unchanged. Add: evaluator data only in the evaluator schema and store; tools never write into protected evidence; B0–B3 frozen; new policies B4/B5 | 0010 |

No amendment removes an integrity protection. If the owner rejects an amendment, the ADR that depends on it must be revised before implementation starts.

## Alternatives considered

| Option | Pros | Cons | Verdict |
|---|---|---|---|
| Big-bang rewrite into the new architecture | Clean structure | Loses the only working path for weeks; risks pilot reproducibility; impossible to review in 3 weeks | Rejected |
| Extend the legacy `pipeline/` modules in place | No new directories | Every change risks the legacy CLI and its tests; the P01 and P03 branches collide on the same files | Rejected (only pure kernel functions go into the new `pipeline/kernel/` and `pipeline/policies/` subpackages) |
| A single new top-level package (e.g. `autoimmune/`) | One import root | Outside the kernel `EngineRef.code_sha256` roots, so engine provenance would miss behaviour-affecting code (D13) | Rejected |
| **Strangler on the kernel-named roots (`adapters/`, `worker/`, `pipeline/kernel/`) beside the legacy modules; wrap kept semantics; replace defective parts; disjoint ownership** | Legacy keeps working; parallel work on disjoint paths; engine hash covers new behaviour; reproducible pilot | Two code paths coexist for a while; a cut-over decision is needed | **Chosen** |

## Consequences

**Positive**
- Every package can merge independently behind the CLI.
- The pilot stays reproducible from untouched sources.

**Negative**
- Temporary duplication (legacy `sandbox.py` beside the adapter code). It is removed only after the cut-over is approved.
- The integration owner carries the merge load.

## Verification (planned; not executed)

| Check | Owner |
|---|---|
| The legacy CLI test suite still passes after each package merge | integration owner |
| Legacy import parity: row counts and hashes match the raw files | P04 |
| B3 replay 240/240 through the kernel shim | P13 |
