# 08 Migration plan: file-based pipeline (runs/, results/evidence.jsonl, cache/) to the kernel-v1 platform

> **Status: PROPOSED for P02 integration sign-off. Nothing here is implemented.** Written 2026-11-19 by an AI agent for package P02 (research task). The kernel-v1 contracts (`contracts/v1/*.schema.json`) are normative. This plan applies and refines the legacy mapping of [02_domain_model.md section 7](02_domain_model.md); where it refines that section, the refinement is marked and listed as a kernel issue (K-Rn, defined in [07 section 13](07_research_protocol_versioning.md)). Owners: P04 (store, importer, exporter), P05 (jobs), P08 (release), P13-P15 (research reproduction), P16/P17 (API, UI fallback).
>
> Counts and hashes were measured on 2026-11-19 from the working tree (commands in [07 section 14](07_research_protocol_versioning.md)). P01 is changing files in parallel, so P04 must re-measure everything at M0. No `faults/*/hidden_tests/` file and no `labels.json` was opened for this plan. Mappings for those paths are by path and role only.

## 1. Principles

1. **Raw history is immutable and only read.** `runs/`, `results/` and `cache/` are git-ignored (`.gitignore`), so git does not protect them. The P00 private checksummed backup and the M0 archive manifest are the copies of record. The migration never renames, rewrites, re-serialises, deletes or moves a raw file.
2. **One writer of record per run.** A run is either a legacy pipeline run (its files are authoritative and the database copy is derived) or a platform run (the database and artifact store are authoritative and any file view is derived). No run is written both ways.
3. **Legacy objects live only in the evaluator/research store** (kernel S-G8). They have `origin = legacy_import`, deterministic UUIDv5 ids, `created_by = legacy:<source>` and a `LegacyOrigin` block with flags. They are inserted terminal, never transition, and never reach prompts, decisions, releases or runtime tables.
4. **No evidence upgrade.** These values stay exactly as recorded:
   - `exit_code_only_legacy`, `gate_version 1`, `gs-legacy-1`;
   - `scope.status not_checked`;
   - `resolution unchecked_legacy`;
   - unauthenticated approvals;
   - unverified releases.

   Statuses are copied verbatim, never re-interpreted.
5. **Deterministic, idempotent and fail-closed.** A second import inserts nothing. A row that does not map cleanly, or that fails `contracts/v1` validation after mapping, is **quarantined** with a reason, the JSON path, the source file and the line number. It is never coerced, guessed or filled with 0.
6. **Reversible until promotion; restore-based after.** Insert-only kinds reject `DELETE` (DB trigger), so rollback after promotion is a restore from backup, never a row deletion.
7. **The file pipeline keeps working.** It remains the fallback until M6, and `python analyse.py --check` keeps its meaning throughout (P04: "deterministic export compatibility for analyse.py").

## 2. What exists today and what replaces it

| Store / path | Written by (current module) | Measured content (2026-11-19) | Platform replacement | Phase |
|---|---|---|---|---|
| `results/evidence.jsonl` | `pipeline/record.py` `append_row` (called by `pipeline/orchestrator.py`); unlocked, non-atomic append (D10) | 222 rows; 236,879 bytes; sha256 `bcdbcb2b35529b940658aeab109152ede9d2f3e37e1480ebb42cb88d2a179809`; 79 schema-1 + 143 schema-2 rows; 51 run ids; all LF | Legacy: `PatchCandidate`, `GateResult` ×4, `DecisionInput` (`din-0`), `Decision`, `Release`, `Approval` in the research store. Runtime: worker transactions with an `Event` outbox (P04/P05) | M1-M2 |
| `runs/<run_id>/` (73 pipeline directories; plus 26 `pytest-*` fixture directories, `healthy-watch-20261108t182609z`, `audit-verify-f03`) | `orchestrator.py` (`run.json`, `baseline.json`, `faulty_deploy.json`, `diagnosis.json`, `patches.json`, `<cand>/decision.json`, `choice.json`, `summary.json`, `error.json`, `evidence.jsonl`); `detector.py` (`incident.json`, `detector.json`); `sandbox.py` (`<cand>/gates.json`, `v0..v3.log`); `deploy.py` (`deploy.json`, `rollback.json`, `approval.json`) | 245 `candidate.diff`, 240 `decision.json`, 240 `gates.json`, 735 `*.log`, 73 `run.json`, 69 `baseline.json`, 69 `faulty_deploy.json`, 66 `incident.json`, 58 `diagnosis.json`, 57 `patches.json`, 52 `evidence.jsonl`, 21 `choice.json`, 21 `summary.json`, 21 `deploy.json`, 14 `error.json`, 6 `rollback.json`, 4 `approval.json`, 1 `NOTE.txt`, 1 `INTERRUPTED.txt` | Whole files go to the evaluator store as role `legacy_source`. Kernel objects come from section 5.2. The fixture directories are not imported (synthetic test output); `healthy-watch` and `audit-verify-f03` stay archive-only. | M1-M2 |
| `cache/*.json` | `pipeline/providers.py` (live mode) | 103 entries: 75 with `cache_key_version` (v2), 28 without (v1); keys `key`, `messages`, `model`, `provider`, `recorded_at`, `response`, `temperature` | Provider cache store (tenant-scoped, versioned; ADR-0007 in progress) and `LlmCall.replay_of_cache_entry_sha256` | M2 / M4 |
| `results/oracle_report.jsonl` | `tools/oracle.py` | 45 rows, all `oracle_version = oracle-v1` | Evaluator `OracleLabel` (legacy) | M2 (evaluator) |
| `faults/<id>/` | Authored by the team | 12 packages (F01-F09, F11-F13) | Evaluator `BenchmarkCase`, `FixtureRecord`, `BenchmarkExecution`; bundles as evaluator artifacts (P11/P12) | M2 (evaluator) |
| `config/decision.yaml`, `probes.yaml`, `fault_probes.yaml`, `semgrep.yml` | Hand-edited (and `probes.yaml` rewritten by `record_probes`, P00) | see 07 section 2 | `ProjectSpec` / `Environment` / adapter manifest data, pinned per run in `RunContext.config_bundle` (11 units). `fault_probes.yaml` is fault identity and goes to the harness/evaluator only (D14). | M4 |
| `docs/protocol_v1.md`, `docs/data_split.json`, `config/analysis_exclusions.json` | Humans | see 07 section 2 | `ProtocolVersion` (`protocol-v1`), evaluator split manifest, `DatasetSelection.exclusion_rules_sha256` | M2 |
| `results/*.csv`, `pilot_report.md`, `results/archive/`, `results/risk/*`, `results/cost/*`, `results/dashboard.html`, `results/evidence_snapshot.json`, `results/live_multimodel_eval.jsonl`, `frontend/public/data/evidence_snapshot.json`, `docs/research/*.csv` | `analyse.py`, `tools/risk_model.py`, `tools/validation_cost.py`, `tools/make_dashboard.py`, `tools/export_ui_data.py`, `tools/evaluate_models.py`, `tools/reproduce_research.py` | Derived (`regenerate_only` in the allowlist) | Regenerated inside sealed `ResearchSnapshot`s by the offline evaluator. Old files stay as an archive. | M5 |

**Modules replaced or wrapped:**

- `pipeline/orchestrator.py` → worker supervisor and the run state machine ([03 section 2](03_state_machines.md)); each step becomes a job.
- `pipeline/record.py` → transactional writes plus the outbox; the legacy writer is kept until M6.
- `pipeline/sandbox.py` → runner adapter emitting `GateResult` with positive evidence (`gs-2`, kernel `gate_verdict()`).
- `pipeline/decide.py` → **wrapped unchanged** as the B3 implementation. A pure adapter (PROPOSED) turns a `din-1` `DecisionInput` into the exact `(gates, diagnosis, patch_meta, config)` arguments `decide()` reads:
  - V0-V3 statuses;
  - V3 `new_findings` (null stays null);
  - `causes = [{rank: 1, file: diagnosed_file.path}]`, or `[]` when unresolved;
  - `samples_disagree`;
  - `files_touched` and `diff_lines`;
  - `max_diff_lines` and `sensitive_paths` from the `PolicyVersion` config bytes.
- `pipeline/deploy.py` → release worker (Release state machine).
- `pipeline/providers.py` → stays the only model boundary, with the `LlmCall` ledger and cache store added.
- `pipeline/provenance.py` → `RunContext.engine` and `config_bundle`.
- `analyse.py` and `tools/*` → offline evaluator generators.

## 3. Phases

Calendar targets follow `00_READ_FIRST.md` and are PROPOSED.

**v1 plan after the integration review (B2, M5):**

- **Legacy import = the file-level archive import** (formerly the section 9 fallback): the M0 archive manifest, every legacy source file stored once as `legacy_source` (evaluator store, retention `permanent`), and a pilot ResearchSnapshot generated by `analyse.py` from the archived bytes with the generator hash recorded. Only checks **V-09, V-10 and V-14** apply. The **kernel-object import** (V-01..V-08, V-11, V-15..V-17; `tests/contracts/test_contracts_v1.py::import_legacy_rows` is its specification) is a **post-December stretch goal**, so K-R10/K-R11 no longer block December.
- **M4 is split.** **M4a = P03 adapter + P04 artifact store + P06 runner profiles**: enough for the non-acting *study runner* mode (07 section 13, K-R7 decision), which writes contract-validated gs-2/din-1 objects write-once into the artifact store for later import with `origin = runtime`. **M4a is the P11 prerequisite.** **M4b = P05 durable jobs + P08 release**: product path only; it adds nothing to study data because study purposes never reach RELEASING.

| Phase | Work | Exit criteria | Rollback |
|---|---|---|---|
| **M0 Seal** (P04, Nov 23) | Re-verify the P00 private backup against its manifest. Write a legacy archive manifest (relative path, size, sha256) over `runs/`, `results/`, `cache/`, `config/`, `docs/data_split.json`, `docs/protocol_v1.md` at `6e1d2ac` and `HEAD`, and `faults/` (hashed by the evaluator operator; contents not opened by agents). Record the **legacy seal** of `results/evidence.jsonl` (sha256 and line count). Keep the manifest outside the repository, with the backup. | Manifest stored and its own sha256 recorded in the P04 report. Re-measured counts equal section 8.1 or the differences are explained (P01 activity). | Nothing to roll back (read-only). |
| **M1 Dry-run import** (P04, Nov 23-25) | Parse all sources and map them (section 5). Validate every produced object against `contracts/v1` with a local `referencing` registry (Draft 2020-12, no network). Compute `content_sha256`. Emit an **import report**: counts per kind, a quarantine list (reason, JSON path, source file, line), and the expected-versus-actual table of section 8.1. No database writes. | Every difference explained. The quarantine list is reviewed by a human, and the blocking kernel issues K-R10/K-R11 are decided (section 9). | n/a |
| **M2 Staging import and promotion** (P04, Nov 26-28) | Insert into a staging schema under the evaluator database role. Run V-01 to V-08 and V-13 to V-17 (V-09 to V-12 belong to M3/M4). Run the importer a second time and require 0 inserts. Back up the database (`pg_dump`). In **one transaction**, copy staging into the research/evaluator store and store the import report as an artifact (evaluator store). Back up again. | All checks pass; restore of the post-promotion backup verified on an isolated database (P04 acceptance). | Before promotion: drop the staging schema. After promotion: restore the pre-promotion backup. No row deletes. |
| **M3 Parity export** (P04, Nov 28-29) | Exporter (a): rebuild `results/evidence.jsonl` from the stored `legacy_source` bytes ordered by `line_no` (V-09). Exporter (b): run `analyse.py` on the exported file and on the original, each into its own scratch output directory, and compare (V-10). Recompute decide-v1 over `din-0` (V-11). | Byte-identical results. | n/a (read-only) |
| **M4a Study runner live** (P03/P04/P06, by Nov 30) | Study-runner CLI writes RunContext, Diagnosis, LlmCall, PatchCandidate, GateResult (gs-2), DecisionInput (din-1), Decision and StudyAttempt write-once into the artifact store (UUIDv7, temp-file+rename, planned-vs-executed manifest). | Contract validation of every written object; P06 isolation tests. | Stop the CLI; written objects stay (insert-only). |
| **M4b Platform runtime live** (P05/P08, Nov 30-Dec 5) | New runs have `origin = runtime` and are authoritative in PostgreSQL and the artifact store (`gs-2`, `din-1`). The file pipeline remains for fallback and demo (section 4.6). | P05/P08 acceptance; V-13 holds after the first platform runs. | Kill switch and stop the workers; the file pipeline continues. Platform data is kept (insert-only) and exported. |
| **M5 Research cutover** (P13-P17, Dec 6-8) | Seal `pilot-v1-legacy` (dataset, analysis, publication) from imported objects (07 section 5.4). P13-P15 generators read snapshots. Switch the static fallback to the 07 section 12 format. Freeze `results/*.csv` as an archive; it can still be reproduced by `analyse.py --check` from the raw files. | V-14: pilot publication metrics equal `results/policies.csv`. | The team build points the UI back at the legacy fallback file. A wrong snapshot is withdrawn (`Event` `snapshot.withdrawn`), never deleted. |
| **M6 Legacy freeze** (P18 freeze) | `results/evidence.jsonl` is closed for appends. This is team agreement plus a PROPOSED guard in `record.append_row` (P01/P05) that refuses once a seal marker exists. The file pipeline then writes only `demo` output to a separate evidence path. | Integration-owner sign-off. | Remove the guard (reviewed code change). |

## 4. Identity, hashing and immutability

### 4.1 Legacy ids

The kernel defines `Uuid5 = uuid5(LEGACY_NS, '\x1f'.join(parts))` with `LEGACY_NS = uuid5(NAMESPACE_URL, 'urn:autoimmune:legacy:v1')`. Re-import yields identical ids. The tags `run` and `cand` come from 02 section 7. The other tags are PROPOSED and must be fixed before the first promotion, because they become permanent ids.

| Kind | `parts` | Notes |
|---|---|---|
| tenant / project envelope ids | `('tenant', 'lab')`, `('project', 'order-service')` | Envelope ids only; no `ProjectSpec` is imported. |
| `Run` | `('run', run_id)` | `display_label = run_id`; `legacy.run_id` |
| `Incident` | `('incident', run_id)` | |
| `Diagnosis` | `('diag', run_id)` | One per run (UNIQUE `run_id`) |
| `PatchCandidate` | `('cand', run_id, candidate_id)` | Candidate ids collide across runs (audit F-05) |
| `GateResult` | `('gate', run_id, candidate_id, gate_id)` | `subject.type = candidate`, `attempt = 1` |
| `DecisionInput` / `Decision` | `('din', run_id, candidate_id)` / `('decision', run_id, candidate_id)` | |
| `CandidateSelection` | `('selection', run_id)` | |
| `Release` / `Approval` | `('release', run_id, candidate_id)` / `('approval', run_id, candidate_id)` | |
| `BenchmarkCase` / `BenchmarkExecution` | `('case', fault_id)` / `('bexec', run_id)` | Evaluator |
| `FixtureRecord` | `('fixture', fault_id, scripted_source_sha256)` | Evaluator |
| `OracleLabel` | `('oracle', line_sha256)` | One per `oracle_report.jsonl` line |
| `DiagnosisScore` | `('dscore', run_id, sample_index)` | Evaluator |

`ProtocolVersion` (`protocol-v1`), the `PolicyVersion` rows for B0-B3 and the `ProtocolDeviation` rows (07 section 6.2) are **new registrations**, not legacy imports. They get `origin = runtime`, UUIDv7 and a human or service principal. `LegacyOrigin.run_id` is required, and these objects have no legacy run.

### 4.2 Bytes

- **Every legacy source file** is stored once, byte for byte, as role `legacy_source` in the evaluator store with retention `permanent` (the kernel rule since the integration review: role `legacy_source` => `permanent`; API-13 closed), so raw history is never deleted. Its sha256 equals `LegacyOrigin.source_sha256` and the M0 manifest entry.
- **Copies are binary.** There is no text-mode read/write and no newline translation. All measured sources are LF, and the git `eol=lf` rule does not apply to ignored paths.
- **Candidate diffs** are also stored in the runtime artifact store as role `diff` (retention `study`), because `PatchCandidate.diff` is a `RuntimeArtifactRef`. A diff contains no fault identity: all 222 rows touch only `app/src/main/…`.
- **Legacy gate logs are evaluator-only** `legacy_source` bytes, because test names such as `F01TargetTest` carry fault identity (D14, R9). Legacy `GateResult.logs` is therefore `[]`.
- **Health-window checks** in `deploy.json` are kept in the raw bytes. No legacy `Observation` rows are created in v1, so `HealthWindow.observation_ids` is `[]`.

### 4.3 Object hashes and pinning

- `content_sha256` is computed after mapping (canonical JSON v1).
- `Decision.decision_input_sha256` pins its `DecisionInput`. In `din-0`, `DinGate.gate_result` and `DinDiagnosis.diagnosis` are null (kernel: "null only in din-0").
- Readers recompute every hash. A mismatch is `integrity_violation` plus a security `Event` (S-G9).

### 4.4 Duplicate and dual sources

- **Canonical source.** `results/evidence.jsonl` is canonical. `runs/<id>/evidence.jsonl` (52 files, 228 lines) is a cross-check: 222 of its lines are byte-identical to `results/evidence.jsonl` and map to the same object (`source_file = results/evidence.jsonl`).
- **Six per-run-only lines.** They appear only in `runs/f06-rule-scripted-20261023t141305z/evidence.jsonl`. They are imported from that file and excluded from `pilot-v1-legacy` by the rule `not_in_results_evidence` (protocol-v1 section 2 already notes this run: "6 run rows, 0 in results").
- **Decisions without rows.** 18 `decision.json` files have no evidence row. They come from 5 runs: three pre-S0 runs from 2026-10-23/26, and the interrupted runs `f06-rule-scripted-20261108t190401z` and `f06-rule-scripted-20261111t170659z`. Their candidates, gates and decisions are imported from the run directory (so the decide-v1 purity check covers all 240) and excluded from the pilot by the same rule.
- **Conflicting duplicates.** The same `(run_id, candidate_id)` with different bytes in two sources sends both copies to quarantine, and the conflict is reported. Measured: 0.

### 4.5 Time

- `created_at` is the original timestamp normalised to milliseconds with a `Z` suffix. The original string is kept in `legacy.original_timestamp`, with flag `timestamp_normalised` (02 section 7). All 222 rows use the `+00:00` offset form.
- Durations: `wall_ms = round(seconds * 1000)` with flag `timing_precision_100ms`.
- Executed gates recorded as `0.0` s get `timing = null` (K-R4; 28 V0 `fail` rows). They are never 0 ms.

### 4.6 Running both pipelines during M4-M6

- **Legacy pipeline runs after M2** (if any) are a new import batch, file to database. They have a new `source_sha256` because the file changed, and the importer refuses to treat a changed file as the already-imported source. Only lines after the sealed line count are new, and the bytes of earlier lines must be unchanged (otherwise the batch is quarantined).
- **Platform runs are never appended to `results/evidence.jsonl`.** If existing tools need a legacy-shaped view during the transition, the exporter writes it to a separate, git-ignored, versioned directory (PROPOSED `exports/runtime/<export_id>/evidence.jsonl` with its own manifest) whose name states `gs-2/din-1`. It is never concatenated with the legacy file, because gate suites are never pooled. Analyses on such views are exploratory. Confirmatory analysis reads snapshots.

## 5. Field-by-field mapping

### 5.1 Evidence row (schema 1 and 2), 33 fields

Schema 1 rows have 31 fields; schema 2 adds `schema_version` and `patch_sha256` (measured). "Evaluator" means the evaluator schema/store (D12, D14).

| # | Legacy field | Kernel target | Rule |
|---|---|---|---|
| 1 | `run_id` | `Run.id = legacy_id('run', run_id)`; `Run.display_label`; envelope `run_id` of every run-scoped object; `LegacyOrigin.run_id` | One `Run` per run directory (73), not only per run with rows (51). |
| 2 | `fault_id` | Evaluator `BenchmarkCase.case_label` + `BenchmarkExecution(case_id, run_id)` | Never in any runtime or research object field (D14). |
| 3 | `candidate_id` | `PatchCandidate.id = legacy_id('cand', run_id, candidate_id)`; `LegacyOrigin.candidate_id` verbatim | `ordinal` is the 1-based position in `patches.json`, else the row order within the run. |
| 4 | `candidate_kind` | Evaluator `FixtureRecord.candidate_kind` (`fixture_sha256` = scripted diff hash) | `ineffective` (31 rows) is not in the enum. Quarantine that `FixtureRecord` and never map it to `other` (K-R2). Null for LLM rows. |
| 5 | `diag_mode` | `Diagnosis.provider_mode` + `producer_kind` (rule → `rule_engine`, live → `llm_live`, replay → `llm_replay`); `DinDiagnosis.diag_mode` | Measured: rule 147, live 74, replay 1. |
| 6 | `patch_mode` | `PatchCandidate.producer.provider_mode` + `producer_kind` (scripted → `scripted_fixture`, live → `llm_live`, replay → `llm_replay`) | A `rule` patch mode would be quarantined (rule never drafts). Measured: none. |
| 7 | `oracle_localisation` | `Diagnosis.localisation_source = oracle_legacy` when true, else `stack_trace` or `none`; flag `oracle_localised_diagnosis`; `Decision` flag `oracle_assisted_decision` | 117 rows true. An evaluator copy of the boolean is kept. |
| 8-11 | `v0`..`v3` `{status, seconds}` | 4 × `GateResult`: `gate_id` V0..V3, `gate_version 1`, `gate_suite gs-legacy-1`, `evidence_grade exit_code_only_legacy`, `execution_mode first_stop`, `attempt 1`, `status` verbatim | `reason_code`: `ok` for pass, `legacy_unclassified` for fail/error/timeout, `prerequisite_not_passed` for not_run, with `not_run_because {code: prerequisite_not_passed, gate_id/status of the first non-pass gate}`. `runner = null`, `evidence = null`, `timing.wall_ms = round(seconds*1000)` (null when not_run, or executed with 0.0 s, K-R4). `gates.json` exit codes stay in the raw source. |
| 12 | `new_findings {count, max_severity}` | V3 `GateResult.legacy.new_findings_count` / `new_findings_max_severity`; `DecisionInput.v3_new_findings` from `gates.json` `V3.new_findings` (each finding → `DinFinding` `rule_id`, `severity`, `severity_class`, `path`, `line`); `Decision.basis.new_findings` (`FindingCounts` `low`/`high`, using decide-v1's high set {ERROR, HIGH, CRITICAL}) | `count = null` means V3 produced no list, so `v3_new_findings = null`. Never 0. |
| 13 | `diff_lines` | `PatchCandidate.parsed.diff_lines`; `DinPatch.diff_lines` | Copied. `parsed.files[].added/removed` are recomputed from the diff bytes and must sum to it, else quarantine. |
| 14 | `files_touched` | `PatchCandidate.parsed.files[].path` (`change` from the diff headers), `parsed.file_count`; `DinPatch.files_touched` | `parsed.diff_bytes` = byte length of `candidate.diff`. |
| 15 | `tier` | `Decision.tier` | Kernel rules: REJECT ⇔ high, ESCALATE ⇔ medium, AUTO_APPLY ⇔ low. |
| 16 | `decision` | `Decision.decision`; `Decision.policy = {policy_version_id: null, policy_id: B3, policy_label: 'B3:' + decision.json policy_version, implementation: decide-v1, config_sha256: 9c7da1ee…e557, input_contract: din-0, gate_suite: gs-legacy-1}` | Measured: REJECT 137, AUTO_APPLY 72, ESCALATE 13 (rows); 240/240 `decision.json` carry `decide-v1+9c7da1ee`. |
| 17 | `reasons` | `Decision.reasons[] = {code: legacy, text: <verbatim>}` | Verbatim, in order. |
| 18 | `deployed` | Existence of a `Release` (with `deploy.json`) | 21 rows true = 21 `deploy.json`. |
| 19 | `rolled_back` | `Release.status` per section 5.7; `Release.rollback` | 6 rows true = 6 `rollback.json`. |
| 20 | `awaiting_review` | No kernel object of its own (the ESCALATE `Decision` records it); kept in the evaluator view | 10 rows true. Never turned into a fake `Approval`. |
| 21 | `recovery_s` | `Release.recovery_ms = round(recovery_s*1000)` | 6 non-null. |
| 22 | `approval_source` | `Approval.legacy.approval_source` verbatim; `reviewer = null`; flag `approval_unauthenticated` | 4 rows `human_cli` = 4 `approval.json`. Never counted as an authenticated approval. |
| 23 | `invalid` | `Release.status UNVERIFIED`, `failure.code legacy_observer_suspended`; dataset exclusion | Measured: 0 non-null. |
| 24 | `timestamp` | `created_at` (normalised); `legacy.original_timestamp`; flag `timestamp_normalised` | Section 4.5 |
| 25 | `diag_samples` | `Diagnosis.samples` length / evaluator view | Null on non-LLM rows stays null. |
| 26 | `samples_disagree` | `Diagnosis.samples_disagree`; `DinDiagnosis.samples_disagree` | Null stays null. |
| 27-28 | `top1_hit`, `top3_hit` | Evaluator `DiagnosisScore` (`scored_against = BenchmarkCase`) | Never on runtime or research objects. |
| 29 | `model` | `Diagnosis.model` only | The P01 schema-3 docstring states `model` is the diagnosis model. In 22 rows a live diagnosis is paired with a scripted patch (diag_mode live 74 vs patch_mode live 52), so `PatchCandidate.producer.model` comes from `patches.json` per patch (null for scripted), never from this field. |
| 30 | `llm_attempts` | Evaluator view only | Per P01 this is a floored per-sample diagnosis attempt count, not the number of HTTP attempts. `LlmCall` rows cannot be reconstructed and are not imported (unknown, not zero). |
| 31 | `apply_error` | `PatchCandidate.apply_check = {status: does_not_apply, error}` when set | When null: `applies` if `patches.json` `applies` is true, else `not_checked`. |
| 32 | `schema_version` | `LegacyOrigin.evidence_schema_version` (absent → 1) | 79 / 143 |
| 33 | `patch_sha256` | `PatchCandidate.diff_sha256` (= `diff.sha256`) | Schema 2: verbatim; measured equal to sha256(`candidate.diff` bytes) for 143/143. Schema 1: recomputed from `candidate.diff` (all 79 present) with flags `pre_s0` and `patch_sha_recomputed`. `identity_quality = content_hash` in both cases. |

**Fields the kernel requires that the legacy row does not provide** (blocking, decide at M1):

- `PatchCandidate.patch_key`: no legacy `SourceManifest` exists (K-R11).
- `PatchCandidate.format.status` and `raw_diff_sha256`: null in `patches.json` for 204 scripted and 17 early live patches (K-R10).
- `PatchCandidate.scope`: `{status: not_checked, admission_version: scope-v1, violations: []}` (legacy only).
- `DinDiagnosis`: `resolution = unchecked_legacy`, with `file_as_stated` = rank-1 `file` of `diagnosis.json`.

### 5.2 Run directory artifacts

| Source file | Kernel target | Rule |
|---|---|---|
| `run.json` | `Run` (`status`, `outcome`, `failure`, `queued_at`/`started_at`/`finished_at` from `started_at`/`ended_at`); `purpose = study` (02 section 7) | `provenance` (git head, dirty files, code/prompt/config hashes, model, Docker version) has no typed field (K-R6). It stays in `legacy_source` bytes and in a P04 evaluator view. `llm_base_url` is reduced to its host in any derived view (R1). `fault_id` is evaluator-only. |
| `incident.json` (66) | `Incident` (legacy): `trigger.type` from `rule`, `symptom` (`kind`, `endpoint`, `http_status`, `expected`, `actual`, `stack_trace`) | `fault_id`, probe names (`failing_check`, `rules_fired`, `evidence`) stay raw only (D14). Unknown `rule`/`kind` values are quarantined. |
| `detector.json` | Raw only | |
| `diagnosis.json` (58) | `Diagnosis`: `causes[]` (`rank`, `path` = `file`, `line`, `reason`, `evidence`, `path_check = unchecked`), `samples`, `samples_disagree`, `model`, `localisation_source`; `status = ok` if ≥1 cause, else `unknown` | `top1_hit`/`top3_hit` → `DiagnosisScore`. `attempts` → evaluator view (no `LlmCall`). Every run with a `decision.json` has a `diagnosis.json` (measured). |
| `patches.json` (57) | `PatchCandidate.producer` (`raw_output_sha256`, `response_index`), `format` (`format_status`, `format_problems`, `normalizer_version`, `normalizer_rules`), `raw_diff_sha256`, `explanation`, `duplicate_of`; `scripted_source_sha256` for scripted | `candidate_kind` and `explanation` text such as "scripted candidate correct.diff" reveal the kind. They go to the evaluator (`FixtureRecord`) only, and the research copy of `explanation` is the empty string for scripted rows. Null `format_status`/`raw_diff_sha256` → K-R10. |
| `<cand>/candidate.diff` (245) | `PatchCandidate.diff` (runtime store, role `diff`); `parsed` | Bytes verbatim. |
| `<cand>/gates.json` (240) | `GateResult` statuses (cross-check with the row); `DecisionInput.v3_new_findings`; V3 baseline and patched counts stay raw | `sandbox` block (images, network, limits) is raw only. `runner = null` (no runner facts; the Maven image is a tag, not a digest). |
| `<cand>/v*.log` (735) | Evaluator `legacy_source` only | `GateResult.logs = []` (section 4.2). |
| `<cand>/decision.json` (240) | `Decision` + `DecisionInput` (`din-0`): `patch_meta` → `DinPatch`; `policy_version` → `legacy.policy_version` | Purity check V-11. |
| `choice.json` (21) | `CandidateSelection`: `rule = deploy-each-legacy` when the note says `--deploy-each`, else `select-v1`; `considered[]` from all candidates; `chosen[]` | Legacy runs may choose several candidates (kernel allows this for legacy only). |
| `summary.json` (21) | Cross-check only | Derived by the orchestrator. |
| `baseline.json` (69), `faulty_deploy.json` (69) | Evaluator `BenchmarkExecution` (`injected_image_digest` = `new_image_id` when present); `Release.baseline` for the run's releases | The faulty-image deploy is the harness staging the fault, not a `Release`. |
| `<cand>/deploy.json` (21) | `Release`: `candidate_build {profile legacy_host_build, network host_legacy, cache shared_legacy, dockerfile_source repository_legacy, image_digest from new_image_id}`, `cutover_at` = `swap_started_at`, `health_window` (`window_s`, `interval_s`, `latency_limit_ms`, `checks_done` = number of checks, `verdict` from `passed`), `verification`, `finished_at`; flag `pre_digest_release` when no image id | `status` per section 5.7. `authorised_by` and the decision copy are a cross-check. `cutover_intent_at = null` (legacy releases predate the marker; kernel rule). |
| `<cand>/rollback.json` (6) | `Release.rollback` (`reason_code`, `started_at`/`finished_at`, `target_digest`, `verification`) | `restored_image_verified` absent → UNVERIFIED (section 5.7). |
| `<cand>/approval.json` (4) | `Approval` (legacy): `status` APPROVED or REJECTED from `answer`, `reviewer = null`, flag `approval_unauthenticated`, `legacy.approval_source` | The `user` field stays only in the raw bytes (R4). |
| `error.json` (14) | `Run.failure` (`category`, `code` = `type`, `message` = redacted `error`) | Refinement K-R5 (section 5.7). `traceback` stays raw only. |
| `evidence.jsonl` (52) | Cross-check (section 4.4) | |
| `INTERRUPTED.txt`, `NOTE.txt` | Raw only; flag `interrupted_run` on the run where it applies | |

### 5.3 `cache/` entries

- **Storage:** each entry file is stored as a raw artifact in the provider cache store. Its byte sha256 is the value `LlmCall.replay_of_cache_entry_sha256` refers to when a platform replay uses a legacy entry. Redaction is `raw_restricted`, because entries hold full prompts and responses (R2).
- **Key versions:** `cache_key_version` 2 entries (75) may be replay-eligible. Version-1 entries (28) stay ineligible: `providers.py` already reports them as a version mismatch.
- **Leak scan:** every entry is scanned with the `LlmCall.prompt_leak_check` rule (fault ids, `faults/`, `hidden_test`, `labels.json`, oracle words). A hit makes the entry **not replayable**. It stays only in the evaluator archive, because pre-P01 rule-mode prompts could carry oracle localisation text (P00 E1).
- **Legacy calls:** no `LlmCall` rows are fabricated for legacy calls.

### 5.4 Evaluator files (mapped by path; contents not opened by this package)

| Path | Evaluator target |
|---|---|
| `faults/<id>/fault.json` | `BenchmarkCase` (`case_label`, `source_kind seeded_fault`, `expected_symptom`, `oracle_localisation_file`, `split` from the split manifest, `cluster_id`) |
| `faults/<id>/inject.diff` | `BenchmarkCase.injection` (role `fault_injection`) |
| `faults/<id>/hidden_tests/**` | `BenchmarkCase.hidden_test_bundle` (role `hidden_test_bundle`) |
| `faults/<id>/candidates/*.diff` | `FixtureRecord` (`fixture_sha256`, `candidate_kind`, `staged`) |
| `faults/<id>/candidates/labels.json` | `LabelSet` manifest (role `label_set`) + `OracleLabel` only where the label is a real oracle output. Author-assigned labels need a decision (K-R3, PD-07). |
| `faults/<id>/target_test/**` | Runtime-visible tests (role `test_source`); after P03, `ProjectSpec.target_tests` / `GatePlanItem.required_test_ids` with neutral names (R-G7) |
| `results/oracle_report.jsonl` | `OracleLabel` (`oracle_version oracle-v1`, `diff_sha256`, `label`, `reasons`); `inputs_snapshot_sha256` = the inputs-only `pilot-v1-legacy` dataset (K-R8, PD-09) |
| `docs/label_adjudication.csv`, `docs/research/BLINDED_REVIEW_PACK.csv`, `docs/research/reviewer_handoff/**` | Evaluator `legacy_source` only; no `Adjudication` rows exist to import (header only) |

### 5.5 Configuration

| File | Target |
|---|---|
| `config/decision.yaml` | `max_diff_lines` and `sensitive_paths` → B3 `PolicyVersion` config bytes (the decide-v1 material, 07 section 3.1). Health-window, metrics and port keys → `Environment.release_policy` / `ProjectSpec.health`/`detection` (P03/P08). `gate_timeouts_s` → `GatePlanItem.timeout_s`. `diag_*` → `ProviderConfig`. |
| `config/probes.yaml` | `ProjectSpec.health` probe contract (URL paths only, D14) |
| `config/fault_probes.yaml` | Harness / evaluator only (fault-specific probes, D14) |
| `config/semgrep.yml` | Adapter `ScanSpec` + `config_bundle[scanner_rules]` |
| `config/analysis_exclusions.json` | Research: `DatasetSelection.exclusion_rules_sha256`, `exclusions_manifest` |

### 5.6 Derived outputs

Derived outputs are **not imported as facts** (`regenerate_only` in `research_allowlist.json`). `results/*.csv`, `pilot_report.md`, `results/risk/*`, `results/cost/*`, `results/dashboard.html`, both copies of `evidence_snapshot.json`, `results/live_multimodel_eval.jsonl`, `results/archive/**` and `docs/research/*.csv`/`tables`/`figures` are archived as files (M0 manifest). At M5 they are regenerated by their generators inside snapshots. V-14 compares the regenerated values with the archived ones; it never copies the archived values into a snapshot.

### 5.7 Status mapping, with expected counts

Release (02 section 7 rules; counts measured from `deploy.json` and `rollback.json`):

| Legacy evidence | Kernel object | Expected |
|---|---|---|
| `outcome = promoted`, `promoted_image_verified = true` | `PROMOTED` with `Verification` | 9 |
| `outcome = promoted`, flag absent | `UNVERIFIED`, failure `legacy_promoted_unverified`, flag `promotion_unverified` | 6 |
| `outcome = rolled_back`, `rollback.json restored_image_verified = true` | `ROLLED_BACK` | 5 |
| `outcome = rolled_back`, verification absent | `UNVERIFIED`, failure `legacy_rolled_back_unverified`, flag `rollback_unverified` | 1 |
| `smoke_failed` / `invalid` | `ABORTED` `legacy_smoke_failed` / `UNVERIFIED` `legacy_observer_suspended` | 0 / 0 |

Run (02 section 7, **refined** per K-R5; `run.json` outcomes measured):

- **`running` (4 runs):** `FAILED`, category `legacy_interrupted`, flag `interrupted_run`.
- **`error` (7 runs):** `FAILED`. The category comes from `error.json` `type`: `ProviderError` → `provider_error` (4 runs), any other type → `infra_error` (3 `RuntimeError`).
- **No `outcome` (28 pre-S0 runs) with `error.json` (7 runs):** `FAILED`, category from `type` (4 `ProviderError`, 3 `DeployError` → `infra_error`).
  - *Refinement:* 02 section 7 maps all pre-S0 runs to COMPLETED.
- **No `outcome` without `error.json` (21 runs), and `completed` (16 runs):** `COMPLETED`, with the outcome chosen by priority PROMOTED > ROLLED_BACK > REVIEW_REJECTED > NO_ACCEPTABLE_CANDIDATE > NOT_RELEASED.
  - Any `UNVERIFIED` release makes the run `FAILED` with category `release_unverified`.
- **`gates_only` (18 runs):** `COMPLETED`, outcome `NOT_RELEASED`, reason `release_mode_disabled` (legacy runs are `purpose = study`, which is not a non-acting purpose; m12).

## 6. Evidence schema 3 (P01): TO BE COMPLETED AFTER P01

> **Placeholder, intentionally incomplete.** P01 is in progress and may add evidence-row fields (schema 3). The integration owner completes this section from the merged P01 diff of `pipeline/record.py`. Until then the kernel-v1 importer **quarantines every schema-3 row** (`LegacyOrigin.evidence_schema_version` accepts only 1 and 2). Extending it is a new `schema_version` of the affected kinds in `contracts/v2` (kernel rule).

**Known on 2026-11-19 (working tree, uncommitted, may still change):**

- `pipeline/record.py` now has `SCHEMA_VERSION = 3` and `LEGACY_SCHEMA_VERSIONS = (None, 2)`. `append_rows` validates all rows, takes an OS lock on `<path>.lock` and makes one write + flush + fsync (addresses D10 for the file pipeline). The destination can be redirected with `AUTOIMMUNE_DATA_DIR`.
- `results/evidence.jsonl` still has 222 rows (79 schema 1, 143 schema 2) and the same sha256 `bcdbcb2b…`. **No schema-3 row exists yet.**
- `pipeline/providers.py`: `CANDIDATE_ID_VERSION = 2` (LLM ids `f"{fault}-{mode}-{i}-{sha8}"`), `PATCH_PROMPT_VERSION = 2` (`scrub_causes`, `prompt_scrubs`), and cache write records (`cache_file`, `cache_write`, `cache_later_versions`).
- `tools/oracle.py`: `ORACLE_VERSION = "oracle-v2"`, fail-closed, with `evidence_complete` per row.

**Preliminary schema-3 mapping** (from the working-tree `V3_FIELDS`; must be re-checked against the merged P01 diff):

| Schema-3 field | Type (record.py) | Preliminary kernel target | Needs `contracts/v2`? |
|---|---|---|---|
| `gates_version` | string or null (`"gates-v2"`; null = legacy gates-v1) | No kernel-v1 field. Legacy `GateResult` stays `gate_version 1` / `gs-legacy-1` / `exit_code_only_legacy` (K-R7); the value is kept in an evaluator view. | yes (e.g. `LegacyOrigin.gates_version`, possibly a new evidence grade) |
| `policy_version` | string or null | `LegacyOrigin.policy_version` (exists) | no |
| `deploy_outcome` | enum: `not_deployed`, `awaiting_review`, `human_rejected`, `smoke_failed`, `promoted`, `promotion_unverified`, `rolled_back`, `rollback_unverified`, `invalid_window`, `error_rolled_back`, `error_rollback_failed`, null | `LegacyOrigin.deploy_outcome` (exists) plus the `Release.status` mapping of section 5.7, extended: `promotion_unverified` → `UNVERIFIED legacy_promoted_unverified`; `rollback_unverified` → `UNVERIFIED legacy_rolled_back_unverified`; `smoke_failed` → `ABORTED legacy_smoke_failed`; `not_deployed`/`awaiting_review`/`human_rejected` → no `Release` | yes, for `invalid_window`, `error_rolled_back` and `error_rollback_failed` (no `legacy_*` `ReleaseFailure` code fits) |
| `promotion_verified` / `rollback_verified` | bool or null | `Release.verification.verified` / `Release.rollback.verification.verified`; must agree with `deploy.json`/`rollback.json` (else quarantine) | no |
| `superseded` | bool or null | No field (a `--deploy-each` replacement). Evaluator view; `CandidateSelection.rule = deploy-each-legacy` | maybe |
| `approval_answer` | enum: `approve`, `reject`, `no_answer`, null | `Approval.status`: approve → `APPROVED`, reject → `REJECTED`; `no_answer` has no honest legacy status, so quarantine | decision needed |
| `approval_source` (new value `stdin_noninteractive`) | enum | `LegacyOrigin.approval_source` accepts only `human_cli`, `human_relayed`, `scripted_test` | yes |
| `gates_only` | bool or null | Cross-check of `Run.outcome NOT_RELEASED` / `release_mode_disabled` | no |
| `diag_attempts` / `patch_attempts` | int ≥ 0 or null | Evaluator view (no `LlmCall` reconstruction; unknown stays null) | no |
| `patch_model` | string or null | `PatchCandidate.producer.model` | no |

**Fill in after P01:**

| Item | Value (after P01) |
|---|---|
| P01 commit that introduced schema 3; first schema-3 row timestamp; row counts per schema | _tbd_ |
| Final field list (confirm or correct the preliminary table above) | _tbd_ |
| Final mapping decisions for the "yes"/"decision needed" rows, as a `contracts/v2` proposal | _tbd_ |
| Whether any field claims positive test or scan evidence: it still maps to `exit_code_only_legacy` under kernel-v1 (K-R7) unless v2 defines a new grade | _tbd_ |
| `patches.json` `candidate_id_version` 1 vs 2: `LegacyOrigin.candidate_id` verbatim; identity via `diff_sha256` in both cases | rule fixed now; counts _tbd_ |
| oracle-v1 vs oracle-v2 rows: separate `LabelSet.sources`, never mixed (PD-11) | rule fixed now; counts _tbd_ |
| Synthetic fixtures for schema-3 import and quarantine | _tbd_ |
| Updated expected counts in section 8.1 | _tbd_ |

## 7. How hashes and immutability are preserved

| Mechanism | Where |
|---|---|
| Archive manifest of every raw file (path, size, sha256), stored with the P00 backup, re-verified before M1 and after M2 | M0 |
| `LegacyOrigin.source_sha256` (whole file at import) and `line_sha256` (import idempotency key, UNIQUE) | every legacy object |
| Raw bytes stored once as `legacy_source`; sha256 is the storage key and is verified on every read | section 4.2 |
| Byte-identical regeneration of `results/evidence.jsonl` from stored bytes | V-09 |
| `content_sha256` on insert-only kinds plus `PinnedRef` recomputation; DB trigger rejects UPDATE/DELETE | kernel |
| Deterministic UUIDv5 ids, so re-import yields identical ids | section 4.1 |
| No evidence upgrade; flags only add caveats (`LegacyFlag`) | section 1 |
| Raw files never written: the importer opens sources read-only; staging and stores live outside the repository and outside OneDrive-synced folders (section 10) | M1-M2 |

## 8. Verification

### 8.1 Expected counts (measured 2026-11-19; P04 re-measures at M0)

| Item | Expected |
|---|---|
| `results/evidence.jsonl` lines / sha256 | 222 / `bcdbcb2b…9809` |
| Rows by `evidence_schema_version` | 1: 79, 2: 143 |
| Distinct `line_sha256` (results source) | 222 |
| Distinct run ids in rows / run directories imported as `Run` | 51 / 73 |
| `run.json` outcome: none / gates_only / completed / error / running | 28 / 18 / 16 / 7 / 4 |
| Per-run `evidence.jsonl` lines / identical to results / only in per-run file | 228 / 222 / 6 |
| `PatchCandidate` from directories (`candidate.diff`) | 245 |
| `Decision` / `DecisionInput` (`decision.json`) | 240 / 240 (18 without an evidence row) |
| `GateResult` for the 222 results rows | 888 (4 per row) |
| V0 pass / fail | 191 / 31 |
| V1 pass / fail / not_run | 146 / 45 / 31 |
| V2 pass / fail / error / not_run | 114 / 31 / 1 / 76 |
| V3 pass / fail / not_run | 85 / 29 / 108 |
| Executed gates with 0.0 s (→ `timing = null`) | 28 (all V0 `fail`) |
| Rows: REJECT / AUTO_APPLY / ESCALATE | 137 / 72 / 13 |
| `Release` | 21 (9 PROMOTED, 5 ROLLED_BACK, 7 UNVERIFIED) |
| `Approval` (legacy, unauthenticated) | 4 |
| `oracle_localisation = true` rows | 117 |
| schema-2 rows whose `patch_sha256` equals sha256(`candidate.diff`) | 143 / 143 |
| Cache entries v2 / v1 | 75 / 28 |
| `OracleLabel` (oracle_report lines, oracle-v1) | 45 |
| Expected quarantine before kernel decisions | every legacy `PatchCandidate` (K-R11 `patch_key`) unless decided; 221 for `format.status`/`raw_diff_sha256` (K-R10); 31 `FixtureRecord` with `ineffective` (K-R2) |

### 8.2 Checks

The SQL uses placeholder names: one table per kind in snake_case, `legacy` as JSONB, schemas `research` and `evaluator`. P04 adapts the names to its ERD and keeps the meaning. Python checks run in the P04 test suite.

```sql
-- V-01 row parity by legacy schema version (expect 1:79, 2:143)
SELECT legacy->>'evidence_schema_version' AS v, count(*)
FROM research.patch_candidate
WHERE origin = 'legacy_import' AND legacy->>'source_file' = 'results/evidence.jsonl'
GROUP BY 1 ORDER BY 1;

-- V-02 idempotency key unique (expect 222 = 222) and a second import inserts 0 rows (importer report)
SELECT count(*), count(DISTINCT legacy->>'line_sha256')
FROM research.patch_candidate
WHERE legacy->>'source_file' = 'results/evidence.jsonl';

-- V-03 one sealed source hash per source file (expect one row: bcdbcb2b...9809)
SELECT DISTINCT legacy->>'source_sha256'
FROM research.patch_candidate WHERE legacy->>'source_file' = 'results/evidence.jsonl';

-- V-04 four legacy gate results per candidate, never upgraded (expect 0 rows from both queries)
SELECT candidate_id FROM research.gate_result WHERE origin = 'legacy_import'
GROUP BY candidate_id HAVING count(*) <> 4;
SELECT id FROM research.gate_result WHERE origin = 'legacy_import'
  AND (gate_version <> 1 OR gate_suite <> 'gs-legacy-1' OR evidence_grade <> 'exit_code_only_legacy'
       OR status = 'inconclusive');
-- plus: status distribution per gate_id equals section 8.1

-- V-05 no authenticated legacy approvals (expect 0, and 4 flagged rows)
SELECT count(*) FROM research.approval WHERE origin = 'legacy_import' AND reviewer IS NOT NULL;
SELECT count(*) FROM research.approval WHERE origin = 'legacy_import'
  AND legacy->'flags' ? 'approval_unauthenticated';

-- V-06 legacy decisions (expect 240 rows, one label, din-0, gs-legacy-1; tier/decision pairs consistent)
SELECT policy->>'policy_label', policy->>'input_contract', policy->>'gate_suite', tier, decision, count(*)
FROM research.decision WHERE origin = 'legacy_import' GROUP BY 1,2,3,4,5;

-- V-07 releases (expect PROMOTED 9, ROLLED_BACK 5, UNVERIFIED 7; recovery_ms = round(recovery_s*1000))
SELECT status, failure->>'code', count(*) FROM research.release
WHERE origin = 'legacy_import' GROUP BY 1,2;

-- V-08 runs (expect 73; status/outcome/failure per section 5.7)
SELECT status, outcome, failure->>'category', count(*) FROM research.run
WHERE origin = 'legacy_import' GROUP BY 1,2,3;
```

- **V-09 byte parity (Python):** take the stored `legacy_source` bytes of `results/evidence.jsonl`, split them, and order by `line_no`. Each stored `line_sha256` must equal the sha256 of its line. The re-joined bytes (LF-terminated) must equal the original file sha256 `bcdbcb2b…`.
- **V-10 analysis parity (Python):** call `analyse.main(evidence=<export>, out_dir=<scratch A>)` and `analyse.main(evidence=results/evidence.jsonl, out_dir=<scratch B>)`, both with `runs_dir=runs`. Every output file must be byte-identical. The live `results/` directory is never written. Note that `analyse.main` without `check=True` writes to `out_dir`, so it must point at a scratch directory.
- **V-11 decide-v1 purity (Python):** for all 240 `din-0` inputs, `decide()` (via the adapter of section 2) reproduces `tier`, `decision` and `reasons` exactly. 02 section 4.15 claims 240/240; not re-verified here.

```sql
-- V-12 no viewed case is confirmatory (expect 0 rows)
SELECT bc.case_label FROM evaluator.benchmark_case bc
WHERE bc.split = 'confirmatory' AND (
  EXISTS (SELECT 1 FROM evaluator.benchmark_execution be WHERE be.case_id = bc.id AND be.origin = 'legacy_import')
  OR EXISTS (SELECT 1 FROM evaluator.study_attempt sa JOIN research.run r ON r.id = sa.run_id
             WHERE sa.case_id = bc.id AND sa.status = 'executed'
               AND r.created_at < (SELECT frozen_at FROM research.protocol_version WHERE protocol_id = 'protocol-v2')));

-- V-13 plane separation (expect 0 rows; plus a permission test: the runtime DB role gets "permission denied"
--      on any evaluator.* table, and no runtime ArtifactRef carries an evaluator role)
SELECT 'run' AS kind, count(*) FROM runtime.run WHERE origin = 'legacy_import'
UNION ALL SELECT 'patch_candidate', count(*) FROM runtime.patch_candidate WHERE origin = 'legacy_import';
```

- **V-14 pilot reproduction:** the `Metric` rows of the pilot analysis/publication snapshot (`cohort-v1`, `gs-legacy-1`, `din-0`) give `numerator`/`denominator` equal to `k`/`n` of every row of `results/policies.csv` (2 cohorts × 4 policies × 6 metrics = 48 rows). The UI snapshot's `policies` list currently has 48 entries.
- **V-15 hash recomputation:** recompute `content_sha256` of every legacy object; every `PinnedRef` resolves with an equal hash.
- **V-16 patch identity:** for schema-2 candidates, `diff_sha256 == legacy patch_sha256 == sha256(candidate.diff bytes)` (143). Schema-1 candidates carry flags `pre_s0` and `patch_sha_recomputed` (79).
- **V-17 quarantine report:** counts by reason equal the M1 report. Every quarantined item is listed with its source file and line, and nothing is silently dropped. Lines read = imported + quarantined + deduplicated.

## 9. Blocking decisions before M2 (kernel issues; see 07 section 13)

| Issue | Blocks | Options |
|---|---|---|
| K-R11 `patch_key` needs `source_manifest_sha256` | every legacy `PatchCandidate` and every legacy `OracleLabel` | (a) contracts/v2 defines a legacy surrogate; (b) owner approves a documented surrogate `sha256('legacy-tree-v1:' + <legacy tree id> + ':' + diff_sha256)`, flagged and never compared with runtime keys |
| K-R10 `format.status` / `raw_diff_sha256` non-null | 221 legacy patches (204 scripted, 17 early live) | (a) contracts/v2 adds `not_recorded`; (b) for scripted patches only, owner rules that the drafted diff *is* the fixture file (`raw_diff_sha256 = diff_sha256`, a definitional fact), while `format.status` still needs (a) |
| K-R2 / K-R3 enum gaps | 31 `FixtureRecord`s; scripted label import | contracts/v2 enum values; no lossy mapping |
| K-R4 untimed executed gates | 28 V0 timings | `timing = null` (schema-valid) with a documented exception to "null iff not_run" |
| K-R5 run mapping refinement | 14 runs with `error.json` | Approve the section 5.7 refinement |
| K-R7 confirmatory collection path | P11 | **Decided (B2):** study-runner mode after M4a; P05/P08 are not P11 prerequisites |
| K-R12 schema-3 values without a kernel-v1 home | Only if schema-3 rows exist at M0 (none on 2026-11-19) | Quarantine (02 section 7), then the `contracts/v2` proposal of section 6 |

**This is now the v1 plan (M5).** M1-M3 run as a **file-level archive import**: `legacy_source` artifacts and an evaluator view, with no kernel `PatchCandidate` rows. The pilot snapshot is then produced by `analyse.py` from the archived bytes (generator recorded), and the import report says so explicitly.

## 10. Risks

- **P01 changes files in parallel.** All counts above must be re-measured at M0. Any change to `results/evidence.jsonl` after M0 is a new batch (section 4.6).
- **The repository sits in a OneDrive-synced folder.** Sync can lock files, create conflict copies or upload partial files. The artifact store, the staging directories and the PostgreSQL volume must live outside synced folders (for example a Docker Desktop named volume or a local non-synced path), and the M0 manifest is re-verified after any sync incident.
- **Windows tools may translate newlines.** Copies use binary I/O, and V-09 detects any translation.
- **Scope creep.** The plan imports what the research needs (pilot reproduction, deviation analysis, ledger) and keeps everything else as raw bytes. `Observation` reconstruction, `LlmCall` reconstruction and incident deduplication of legacy data are explicitly out of scope.
- **Concurrent writers.** No concurrent pipeline run may write `results/evidence.jsonl` during M0-M3 (D6: the pilot has no locks). The team agrees on a quiet window, or the seal check catches the change.
