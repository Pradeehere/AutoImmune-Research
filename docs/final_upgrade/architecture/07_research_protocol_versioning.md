# 07 Research protocol versioning, immutable inputs, data split, study matrix and publication allowlist

> **Status: PROPOSED for P02 integration sign-off. Not frozen, not approved, not implemented.** Written 2026-11-19 by an AI agent for package P02 (research task). The kernel-v1 contracts in `contracts/v1/*.schema.json` are normative; entity, field, state and enum names below are theirs (see [02_domain_model.md](02_domain_model.md), [03_state_machines.md](03_state_machines.md)). The machine-readable companion of sections 9, 10 and 12 is [`contracts/v1/research_allowlist.json`](../../../contracts/v1/research_allowlist.json). The migration of the existing files is [08_migration_plan.md](08_migration_plan.md).
>
> Facts about the repository were measured on 2026-11-19 against the working tree (branch `upgrade/phase-01`, base `dc56b50`, with uncommitted P01 work in progress). The commands are listed in section 14. Numbers marked *cited* come from another report and were not re-measured here. No file under `faults/*/hidden_tests/` and no `faults/*/candidates/labels.json` was opened for this document.

## 1. Scope and principles

This document fixes how research results stay reproducible and honest while the file-based pilot becomes the platform:

1. **Every research number is a `Metric` of a sealed `ResearchSnapshot`** (D11). The UI, the static fallback and the paper render snapshot values only. A derived file such as `results/policies.csv` is never a source in its own right. It is an output that must be regenerated inside a snapshot.
2. **A reported policy result always names its condition**: `B<n>[policy_label, gate_suite, input_contract]` (kernel `PolicyRef`, `MetricCondition`). Results under different conditions, cohort functions (`cohort-v1` vs `cohort-v2`) or gate suites (`gs-legacy-1` vs `gs-2`) are never pooled.
3. **B0-B3 keep their semantics forever.** New behaviour gets a new family label (B4, B5) and a new `PolicyVersion`. Nothing is renamed after the fact.
4. **Only `pass` is a pass**, and unknown is never 0. `error`, `timeout`, `not_run` and `inconclusive` are non-pass for every policy. A `Metric` without a value carries a `status` (`undefined_zero_denominator`, `insufficient_data`, `unavailable`, `not_computed`, `suppressed_small_n`), and the UI shows that status text.
5. **Data that has been viewed is never relabelled as held-out**, and deviations are recorded rather than fixed silently (`ProtocolDeviation`).
6. **The fixed LLM boundary is unchanged.** B4 and B5 are deterministic functions of stored `DecisionInput` objects plus frozen parameter artifacts. They make no model call.
7. **Engineering acceptance is not research evidence** (section 7.2). Runs with purpose `repair`, `demo` or `contract_test`, and synthetic fixtures, never enter a study dataset (kernel `DatasetSelection`, RV-5).

## 2. Version registry

Each row is something whose change can alter a reported number. *Today* describes the current files; *kernel record* names the field that pins it on the platform. "Bump rule" is the policy of section 11 applied to that component.

| Component | Today (measured 2026-11-19) | Kernel record | Bump rule |
|---|---|---|---|
| Study protocol | `protocol-v1` = `docs/protocol_v1.md`, frozen at commit `6e1d2ac` (2026-11-08 19:03 UTC). Bytes at that commit: sha256 `5d4cf9b1310c9c44fd0888a2cf19ca722515032417fdf200a841ee4eb82efe62`. The file was edited afterwards: `HEAD` = `11da129c…`, working tree = `43d1bb8f…` (uncommitted P00 change-log lines). | `ProtocolVersion` (`protocol_id`, `document_sha256`, `frozen_at`, `approved_by`); `RunContext.research_tag`; `StudyRef` | `protocol-v1` pins the `6e1d2ac` bytes. Later edits are `ProtocolDeviation` rows, not a re-freeze. The next protocol is `protocol-v2` (P10). |
| Decision policies | B0, B1, B2: `analyse.py` `policy_b0..policy_b2`, `POLICIES`. B3: `pipeline/decide.py` `POLICY = "decide-v1"`; label `decide-v1+9c7da1ee` (recomputed from `config/decision.yaml`) on 240/240 `runs/*/*/decision.json`. | `PolicyVersion` (`policy_id`, `policy_label`, `implementation`, `config_sha256`, `code_sha256`, `status`); `PolicyRef` | B0-B3 are frozen. Any change of rule or parameter becomes a B4/B5 label (section 4). |
| Decision input contract | Pilot decisions read the unchecked rank-1 file string. | `DecisionInput.contract`: `din-0` (legacy), `din-1` (manifest-resolved) | A new input (e.g. a feature B4 needs that `din-1` lacks) is a new contract value in `contracts/v2`. |
| Gate suite | `gs-legacy-1`: `pipeline/sandbox.py` PASS = tool exit code (D1); Semgrep image `semgrep/semgrep:1.100.0`; Maven image by tag `maven:3.9-eclipse-temurin-17` (not a digest). | `GateResult.gate_suite`/`gate_version`/`evidence_grade`; `RunContext.gate_suite` (const `gs-2`) | New gate semantics need a new `GateSuite` value (`contracts/v2`). |
| V4 study gate | Does not exist yet (P09). | `GateId` `V4`; `GatePlanItem.enabled`; bytes in the `gate_plan` config unit | Every change to the V4 specification produces new `gate_plan` bytes, which the protocol pins (issue K-R1). |
| Scanner rules | `config/semgrep.yml` | `ScanEvidence.ruleset_sha256` == `RunContext.config_bundle[scanner_rules].sha256` | Any byte change gives a new hash. A change after RF1 is a deviation and a separate condition. |
| Other behaviour config | `config/decision.yaml`, `config/probes.yaml`, `config/fault_probes.yaml`. Legacy `run.json` `config_sha256` hashes only the loaded `decision.yaml` (P00: probe drift was invisible). | `RunContext.config_bundle` (exactly 11 units) + `config_bundle_sha256` | Pinned per run. Study pins live in the protocol's analysis plan (K-R1). |
| Cohort function | `analyse.cohort_of`: `patch_mode` live or replay → `llm`, else `scripted` (`cohort-v1`, which pools replay with live) | `CohortFunction`; `Metric.cohort_function`; `DatasetSelection.cohort_function` | `cohort-v2` for `protocol-v2`. Replay is never pooled with live. |
| Units of analysis | `analyse.unit_key`/`units_of`: scripted = (fault, candidate_id, diag_mode), collapsed to the latest valid row; LLM = (run_id, candidate_id). `tools/risk_model.patch_id` uses distinct patches. `tools/validation_cost` uses every eligible execution for timing. | `ProtocolVersion.unit_definitions` (`VersionPin`); `DatasetSelection.unit_definitions_sha256`; `Metric.unit_of_analysis` | Named `units-v1` (PROPOSED) and pinned by code hash. Any change is a new name. |
| Exclusion rules | `config/analysis_exclusions.json` `schema_version` 1, one excluded run (F08, `invalid_detection`). sha256 `07809b21…` (the file starts with a UTF-8 BOM, which the hash includes). | `DatasetSelection.exclusion_rules_sha256`; dataset `exclusions_manifest` | Append-only. Entries are never edited in place; a new rule set is a new file version. |
| Data split | `docs/data_split.json`, frozen 2026-11-09, unchanged since `6e1d2ac`. sha256 `62ddc66c32001812d40dd287362ff453b2dfa64cf5601afb8ff5e258d602cf83`. | `ProtocolVersion.split_manifest` (evaluator store, role `split_manifest`); `BenchmarkCase.split` | Never edited. `protocol-v2` gets a new split manifest (section 6). |
| Oracle | `tools/oracle.py`: committed `oracle-v1` (protocol-v1 section 4). The working tree now has `ORACLE_VERSION = "oracle-v2"` (P01, uncommitted, fail-closed). `results/oracle_report.jsonl` has 45 rows, all `oracle-v1`. | `OracleLabel.oracle_version`, `hidden_tests_sha256` | New labelling rules or hidden tests mean a new `oracle_version`. oracle-v2 is a deviation from protocol-v1 section 4 (PD-11). |
| Label taxonomy and safe/unsafe map | `analyse.UNSAFE` (overfitting, regressive, insecure, slow, ineffective, incorrect), `SAFE` (correct), `NOT_APPLICABLE` (invalid, unknown) | No dedicated field (K-R1, K-R3). Pinned through the analysis plan. | A change is a new `label-map` version (PROPOSED name `label-map-v1` for today's sets). |
| Label sources | Scripted: `faults/*/candidates/labels.json` (P00: 45 of 61 scripted labels claim `oracle-v1` but were never produced by `tools/oracle.py`). LLM: `results/oracle_report.jsonl`. Human: none (`docs/label_adjudication.csv` has a header only). | `LabelSet.sources`; `OracleLabel`; `Adjudication.rubric_version` | P12 adds `human-adjudication-v1` with a rubric version. |
| Prompt set and provider behaviour | `prompts_sha256` (`pipeline/provenance.py`, over `DIAGNOSE_SYSTEM` + `PATCH_SYSTEM`); `CACHE_KEY_VERSION` 2; `NORMALIZER_VERSION` 3; `CANDIDATE_ID_VERSION` 2 and `PATCH_PROMPT_VERSION` 2 (P01, uncommitted) | `ProtocolVersion.prompt_sets`; `ProviderConfig.prompts_sha256`, `cache_key_version`; `config_bundle[prompts, provider]`; `DiffFormat.normalizer_version` | Any change is a new pin. A change after RF1 is a deviation and a separate condition. |
| Model pins | Evidence-row `model` values: `qwen2.5-coder:7b` (52 rows), `qwen2.5-coder:1.5b` (8), `openai/gpt-oss-120b` (15), null (147) | `ProtocolVersion.model_pins`; `LlmCall.model`; `ProviderConfig.model` | P10 pins model families and versions before RF1. |
| Generation parameters | `config/decision.yaml` `diag_samples: 1`, `diag_temperature: 0.7`; 3 patches requested; at most 2 retries (protocol-v1 section 8) | `ProviderConfig` (`temperature`, `sample_temperature`, `diag_samples`, `n_patches`, `max_retries`, `max_calls_per_run`) | `diag_samples` matters for B3: with 1 sample, `samples_disagree` is null and the B3 disagreement rule cannot fire. The protocol pins it. |
| Analysis generators | `analyse.py` sha256 `5ff3ef3d…`; `tools/risk_model.py` (`MODEL_VERSION = "logistic-l2-v1"`, `SCHEMA_VERSION = 1`); `tools/validation_cost.py` (`SCHEMA_VERSION = 1`); `tools/cluster_statistics.py` | `Generator` (`tool`, `tool_version`, `code_sha256`, `git_commit`, `command`, `params_sha256`, `seeds`) | Every sealed snapshot records its generator. A code change is a new snapshot, never an overwrite. |
| Contracts | none (pilot) / `kernel-v1` | `EngineRef.contracts_version` (const `kernel-v1`); per-kind `schema_version` | Section 11. |
| Engine code | Legacy `run.json` `provenance.code_sha256` covers `pipeline/*.py` only | `EngineRef.code_sha256` covers `pipeline/`, `contracts/`, `adapters/`, `worker/` | The schemes differ, so a legacy code hash is never compared with a kernel one. |
| Legacy evidence row schema | 1 = no `schema_version` (79 rows); 2 = S0 (143 rows). The working-tree `pipeline/record.py` (P01, uncommitted) now writes `SCHEMA_VERSION = 3` (11 new nullable fields); no schema-3 row exists yet. | `LegacyOrigin.evidence_schema_version` (enum 1, 2) | Schema 3 needs `contracts/v2` ([08](08_migration_plan.md) section 6, K-R12). |

## 3. The original policies B0-B3 (frozen definitions)

The definitions below are stated from the current code. They are the reference that every reimplementation (P13) must reproduce exactly.

### 3.1 Rules

| Policy | Rule exactly as implemented | Source |
|---|---|---|
| **B0** | Every unit gets `ESCALATE` ("human reviews everything"). This is an assumed perfect reviewer, not an observed human decision. Its UDR is undefined (zero auto-applies), not 0. | `analyse.policy_b0`; protocol-v1 section 3 |
| **B1** | `AUTO_APPLY` iff `status(V0) == "pass"` and `status(V1) == "pass"`, otherwise `REJECT`. Never `ESCALATE`. Ignores V2, V3, findings, scope and diagnosis. | `analyse.policy_b1` |
| **B2** | `AUTO_APPLY` iff V0, V1 and V2 are all `"pass"`, otherwise `REJECT`. Never `ESCALATE`. | `analyse.policy_b2` |
| **B3** | In the pilot analysis, `analyse.policy_b3` returns the decision **recorded at run time** (`u["decision"]`) and does not recompute it. Recorded decisions all carry `decide-v1+9c7da1ee` (240/240 `decision.json`). The decide-v1 rules are given below. | `analyse.policy_b3`; `pipeline/decide.py` |

**decide-v1** (`pipeline/decide.py`, sha256 `26d69544511e10dc2447dd88bf4e88d85f0ac24642b0d965c569ea3d719981cc`, unchanged since commit `4e35f4f`, 2026-10-20):

- **REJECT / high** (first match):
  1. The first of V0, V1, V2 whose status is not `pass` (a missing status counts as `not_run`).
  2. Otherwise, a V3 new finding with severity in {ERROR, HIGH, CRITICAL} (case-insensitive).
  3. Otherwise, V3 status not `pass`.
  4. Otherwise, V3 `pass` with `new_findings` null ("passed without a findings list").
- **ESCALATE / medium** (every reason that applies is collected):
  - V3 new lower-severity findings.
  - `diff_lines > max_diff_lines` (20).
  - The rank-1 cause names no file.
  - Any touched file differs from the diagnosed file.
  - Any touched file matches `sensitive_paths` (`application.properties`, `security/`). A trailing `/` is a directory-segment match; anything else is a path-suffix match.
  - The diagnosis `provider_mode` is live or replay and `samples_disagree is True`.
- **AUTO_APPLY / low** otherwise.
- `patch_meta`: `files_touched` comes from the `diff --git` and `+++`/`---` headers. `diff_lines` counts lines starting with `+` or `-`, excluding the headers. P00 G5 found that binary, rename and mode-only patches count 0 lines. That behaviour belongs to decide-v1 as recorded, and fixing it is a new policy label.
- Label: `policy_version() = "decide-v1+" + sha256(material)[:8]`, where `material = json.dumps({"max_diff_lines": 20, "sensitive_paths": sorted([...])}, sort_keys=True)` with Python's default separators (not canonical JSON v1). Today `material` is `{"max_diff_lines": 20, "sensitive_paths": ["application.properties", "security/"]}` and its sha256 is `9c7da1ee661a9dc6a1c4f67b4a086e2483115274fb5e40d47a8df76e37d4e557`. The kernel `PolicyRef.config_sha256` for B3 is this hash, computed with this material, so it matches the label suffix.

**Pilot metric definitions** (`analyse.py` docstring; protocol-v1 section 5):

- **auto_applied, HIR, rejected:** count over all units of the cohort; no labels needed.
- **UDR:** unsafe `AUTO_APPLY` / labelled `AUTO_APPLY`, excluding invalid and unknown labels.
- **unsafe_escape:** unsafe `AUTO_APPLY` / unsafe units.
- **FRR:** safe applicable units rejected / safe applicable units, where applicable means V0 `pass`.

### 3.2 Kernel registration (PROPOSED labels for B0-B2)

| Family | `policy_label` | `implementation` | `input_contracts` | `status` | Acts at runtime |
|---|---|---|---|---|---|
| B0 | `B0:policy-b0-v1` | `policy-b0-v1` | `din-0`, `din-1` | `offline_only` | never (schema rule "B0-B2 never act at runtime") |
| B1 | `B1:policy-b1-v1` | `policy-b1-v1` | `din-0`, `din-1` | `offline_only` | never |
| B2 | `B2:policy-b2-v1` | `policy-b2-v1` | `din-0`, `din-1` | `offline_only` | never |
| B3 | `B3:decide-v1+9c7da1ee` | `decide-v1` | `din-0`, `din-1` | `frozen` → `active_runtime` (lab) | yes, the only acting policy until B4/B5 sign-off |

For B0-B2 the `code_sha256` is PROPOSED to be the hash of a dedicated module that P13 extracts from `analyse.py` (for example `research/policies.py`). Until that exists it is the `analyse.py` hash at the freezing commit. An equivalence test must show the extracted module reproduces `analyse.py` on the pilot units byte for byte.

### 3.3 What "unchanged" means under `gs-2` / `din-1`

**Normative (I-12):** B3 reads **only** the decide-v1 config bytes pinned by `PolicyVersion.config_sha256` / `ProjectSpec.runtime_policy.decision_config`: `max_diff_lines` plus the literal `sensitive_paths` strings of `config/decision.yaml` (`["application.properties", "security/"]`), matched with decide-v1's own `_sensitive_match`. These are carried verbatim in `DinConfig.sensitive_paths` (hash `sensitive_paths_sha256`; the label suffix is decide-v1 `policy_version()` over exactly these values). `ProjectSpec.paths.sensitive` (case-insensitive globs such as `**/application*.properties`) is a **B4/B5 parameter under its own label**; under decide-v1 the paths `src/main/resources/application-prod.properties`, `Application.properties` and `com/x/Security/Auth.java` do not match, and B3 must keep that behaviour. The contract suite recomputes every din-1 B3 Decision with decide-v1 exactly as committed at `dc56b50` (`tests/contracts/reference_decide_v1.py`; reference check `decision_recomputes`; negatives `d03_decision_b3_escalates_on_glob_sensitive_path`, `d03_decision_input_sensitive_paths_not_decide_v1`). The working-tree `pipeline/decide.py` now reports `decide-v2` (another package); that is a new policy and needs its own label, never `B3:decide-v1+...`.

1. **Same rule text and parameters; only the condition changes, and the condition is part of the label.** The pilot is `B3[B3:decide-v1+9c7da1ee, gs-legacy-1, din-0]`. The platform is `B3[B3:decide-v1+9c7da1ee, gs-2, din-1]`. These are two conditions and are never pooled.
2. **`inconclusive` (new in gs-2) is non-pass.** B1 and B2 give `REJECT`, B3 gives `REJECT`. This is the existing "only pass is a pass" rule applied to a new status value; no rule changes.
3. **An inadmissible candidate (scope-v1) has every gate `not_run` with `not_run_because.code = inadmissible_candidate`.** B1, B2 and B3 therefore give `REJECT` and B0 gives `ESCALATE`. The kernel rule "inadmissible ⇒ REJECT" for acting decisions agrees with decide-v1's own first branch.
4. **The diagnosed file is read from `DinDiagnosis.diagnosed_file` (manifest-resolved, D3)** instead of the model's string. A path that does not resolve gives `resolution` ≠ `in_manifest_production`, and decide-v1's existing "names no file" branch makes it `ESCALATE`. The inputs change; the rule does not.
5. **Reproduction checks (PROPOSED, P13):**
   - B0-B3 evaluated over the imported `din-0` inputs must reproduce `results/policies.csv` for the pilot snapshot.
   - Recomputing decide-v1 must reproduce every recorded decision. 02 section 4.15 states 240/240; this package did not re-verify that.
6. **Oracle-assisted decisions in the pilot.** For F04/F06 rule-mode runs, the B3 pilot result includes decisions made from oracle-localised diagnoses (`oracle_localisation: true`). Imported decisions carry the `LegacyFlag` `oracle_assisted_decision`, and the pilot analysis reports B3 both with and without them.

## 4. Proposed new policies B4 and B5

Both are PROPOSED. Both start as `PolicyVersion.status = offline_only` and can only become `active_runtime` with a separate human `runtime_signoff` (kernel rule). The kernel allows at most one active runtime policy per project. Both are **monotone-conservative with respect to B3**:

> AUTO_APPLY(B4) ⊆ AUTO_APPLY(B3), AUTO_APPLY(B5) ⊆ AUTO_APPLY(B3), and a B3 `REJECT` stays `REJECT`.

A property test over every stored `DecisionInput` enforces this. A proposal that violates it is not B4 or B5 under this document and needs its own protocol decision. B4 and B5 are evaluated offline as rows inside analysis snapshots (`Decision.acting` is const `true`, so they are never `Decision` rows) until signed off.

### 4.1 B4: risk veto (owner P14)

- **Label:** `B4:risk-veto-v1+<h8>`, where `<h8>` is the first 8 hex digits of `config_sha256` over the frozen parameter bytes. Those bytes cover:
  - the feature schema;
  - the model coefficients or group table;
  - the threshold `τ`;
  - the confidence level;
  - the support rule.

  The pattern is valid against `PolicyLabel` `^B[0-5]:[a-z0-9.-]+(\+[0-9a-f]{8})?$`. `code_sha256` is the hash of the implementation module.
- **Rule:**
  - If B3 gives `REJECT` or `ESCALATE`, B4 gives the same decision with the same reasons.
  - If B3 gives `AUTO_APPLY`, B4 computes `r(x)`, the frozen estimator's upper confidence bound on P(unsafe | x) at the preregistered level. B4 keeps `AUTO_APPLY` only if all three hold:
    - the estimate's status is available;
    - `x` lies inside the model's declared support;
    - `r(x) ≤ τ`.
  - Otherwise B4 gives `ESCALATE` with a reason naming the bound, `τ` and the model label.
- **Threshold:** `τ` comes from the preregistered `ProtocolVersion.cost_ratio_unsafe_to_review` (for example `τ = 1 / ratio`) and/or `alpha`. Humans fix it at RF1 and nobody tunes it on data.
- **Inputs:** only `DecisionInput` (`din-1`) fields plus the frozen parameter artifact:
  - `gates.*.status`;
  - `v3_new_findings`;
  - `patch.diff_lines`, `patch.files_touched`, `patch.scope_status`;
  - `diagnosis.samples_disagree`, `diagnosis.resolution`;
  - `config`.
- **Inputs never read:** labels, oracle localisation, `top1_hit`/`top3_hit`, post-deploy observations, candidate kinds. This is the same exclusion list as `tools/risk_model.py` ("Deliberately NOT used").
- **Feature coverage:** the current features (`gate_fail`, `new_findings`, `log_diff_lines`, `multi_file`, `sensitive_path`) are all derivable from `din-1`. Within B3's AUTO_APPLY set, `gate_fail` is always 0, so the veto works on all-pass candidates only. A feature outside `din-1` (for example gate durations) needs a new input contract in `contracts/v2`; B4 cannot read `GateResult` or `RunContext` directly.
- **Training data:** development snapshots only. The parameter artifact is frozen at RF1 (section 8). That is stricter than the kernel invariant, which only requires B4/B5 artifacts to be frozen before `labels_frozen_at`.
- **Honest expected outcome on pilot data** (*cited*, `00_READ_FIRST.md` saved risk report, not re-verified):
  - All-gate-passing AI patches: 3/7 unsafe (Wilson 15.8-75.0%).
  - B3 auto-apply group: 2/5 unsafe (Wilson 11.8-76.9%).
  - With any `τ` below about 0.75, B4 would escalate every B3 `AUTO_APPLY`. That is a legitimate result and must be reported as "no auto-apply coverage", never as "safe".

### 4.2 B5: semantic and incident rules (owner P09)

- **Label:** `B5:semantic-v1+<h8>`. `<h8>` covers the parameter bytes: the V4 enablement, the V4 specification hash (the `gate_plan` unit), any added sensitive or health paths, and the selection-rule id.
- **Candidate level:** start from B3, then:
  - If V4 is enabled in the frozen gate plan and its status is `fail`, the result is `REJECT`.
  - If V4's status is `error`, `timeout`, `inconclusive` or `not_run`, the result is `ESCALATE` (PROPOSED; P09 may choose `REJECT`, but must freeze the choice at RF1).
  - The extra P09 constraints (config, health and security-sensitive paths) only add `ESCALATE` reasons. They never remove one.
- **Incident level:** P09's deterministic selection ("escalate when passing candidates show conflicting observable behaviour") is a new `CandidateSelection.rule` value (for example `select-v2`). kernel-v1 only has `select-v1`, `select-v1.1` and `deploy-each-legacy`, so this needs `contracts/v2` (expected by the kernel, not a defect).
- **Data:** V4 and B5 are designed and tuned on development cases only. P09 states it explicitly: "Do not claim new gate is generally safer until held-out test".

No composite label (for example "B5 then B4 veto") exists in v1. If wanted, it is defined explicitly as another B4/B5 version before RF1.

## 5. Immutable input snapshots and digests

### 5.1 Hashing (kernel rules, restated)

- **Artifact:** `sha256` of the exact bytes. It is also the storage key and is verified on every read (`ArtifactRef`).
- **Object:** `content_sha256` = sha256 of canonical JSON v1 of the object without `content_sha256`. References are `PinnedRef {id, content_sha256}`, recomputed before use (S-G9).
- **Snapshot:**
  - `snapshot_sha256` = canonical JSON of the body without `id`, `created_at`, `content_sha256` and `snapshot_sha256`.
  - `inputs_digest` = sha256(canonical_json(sorted `[name, sha256]`)).
  - Datasets carry `members_manifest` (JSONL `{kind, id, content_sha256}` per member) and `exclusions_manifest` (excluded records with reason and rule).
- **Legacy source:** `LegacyOrigin.source_sha256` (whole file at import time) and `line_sha256` (exact JSONL line bytes, the import idempotency key).

### 5.2 Snapshot DAG for a protocol-bound study (PROPOSED order)

```text
D_in   dataset, label_set = null, sealed (inputs_sealed_at)         visibility team_private
  │      selection: origins [runtime], run_purposes [study|study_ablation], cohort-v2, gate_suites [gs-2]
  ▼
labels OracleLabel / Adjudication, created_at > D_in.inputs_sealed_at, inputs_snapshot_sha256 = D_in.snapshot_sha256
  ▼
D_lab  dataset, same members_manifest.sha256 and inputs_sealed_at as D_in, label_set set   visibility evaluator_only
  ▼
A_rq1, A_rq2, A_rq3   analysis, parents [D_lab] (+ A_rq2 outputs as risk_predictions input to A_rq1 if B4 is used)
  ▼
P      publication, parents [A_*], sealed by a human (UserPrincipal)   visibility public_ok (aggregate only) or team_private
```

**Builder checks (code-checked kernel invariants plus PROPOSED checks):**

- `D_lab.members_manifest.sha256 == D_in.members_manifest.sha256`.
- `labels_frozen_at > inputs_sealed_at`.
- Every member run's `research_tag` matches the protocol pins, unless a `ProtocolDeviation` covers it.
- The frozen config-unit hashes of the analysis plan equal every member `RunContext.config_bundle` entry (K-R1).
- B4 and B5 `PolicyVersion.frozen_at` < the first `StudyAttempt` executed (stricter than the kernel).

**Immutability:**

- Snapshots are inserted sealed and never updated.
- A replacement is a new snapshot with `supersedes` set.
- A withdrawal is an `Event` `snapshot.withdrawn`.
- The API derives `stale`/`withdrawn` flags (`SnapshotFlags` in the concurrent P02 OpenAPI draft `contracts/v1/openapi.yaml`). The UI shows them.

### 5.3 Snapshot inputs mapped to today's files

| `SnapshotInput.name` | Today's source | Store | Notes |
|---|---|---|---|
| `legacy_evidence` | `results/evidence.jsonl` (222 rows, sha256 `bcdbcb2b35529b940658aeab109152ede9d2f3e37e1480ebb42cb88d2a179809`) plus `runs/**` JSON artifacts | evaluator (role `legacy_source`) | Imported per [08](08_migration_plan.md). Never re-written. |
| `exclusions` | `config/analysis_exclusions.json` | research | Its sha256 is `DatasetSelection.exclusion_rules_sha256`. |
| `data_split` | `docs/data_split.json` | evaluator copy (role `split_manifest`) | The repo file stays as the frozen record. |
| `labels` | `faults/*/candidates/labels.json` | evaluator only (role `label_set`) | Not opened by this package. |
| `oracle_report` | `results/oracle_report.jsonl` | evaluator only (role `oracle_report`) | 45 rows, `oracle-v1`. |
| `adjudication` | `docs/label_adjudication.csv` (header only) | evaluator only (role `adjudication_record`) | Empty until P12. |
| `decision_inputs` | Reconstructed `din-0` objects for the pilot; `din-1` from the platform | research | |
| `risk_predictions` | `results/risk/risk_predictions.csv` today | research (as an output of a sealed analysis snapshot) | A loose file is not accepted. |
| `cost_measurements` | `results/cost/validation_cost.json` today | research (as an output of a sealed analysis snapshot) | Same rule. |
| `runtime_export` | Platform export | research | |

### 5.4 The pilot snapshot (PROPOSED)

| Attribute | Value |
|---|---|
| Dataset label | `pilot-v1-legacy` (the kernel's own example) |
| `study_id` | `pilot-v1` |
| Protocol | `protocol-v1`, `protocol_sha256 = 5d4cf9b1…efe62` |
| `DatasetSelection` | origins `[legacy_import]`, run_purposes `[study]`, cohort_function `cohort-v1`, gate_suites `[gs-legacy-1]`, `exclusion_rules_sha256 = 07809b21…` |
| Members | 222 rows of `results/evidence.jsonl`. The 6 rows found only in `runs/f06-rule-scripted-20261023t141305z/evidence.jsonl` are excluded by rule `not_in_results_evidence` ([08](08_migration_plan.md) section 4.4). |
| Visibility | Inputs-only `team_private`; labelled variant `evaluator_only` |

**Labels-after-inputs is not established for the pilot.** The labels predate any import, so a check based on import order would be satisfied vacuously (K-R8). The pilot therefore stays a development, exploratory snapshot and is never used as confirmatory evidence (PD-09).

## 6. Development versus held-out data

### 6.1 Current state (measured)

- **`docs/data_split.json`** (frozen 2026-11-09, sha256 `62ddc66c…`) contains:
  - `development_faults`: F01, F04, F06;
  - `held_out_test_faults`: `[]`;
  - the note "every reported rate is a development-set (pilot) result".
- **Evidence rows per fault:**

  | Fault | Rows |
  |---|---|
  | F01 | 44 |
  | F02 | 5 |
  | F04 | 36 |
  | F05 | 5 |
  | F06 | 122 |
  | F07 | 5 |
  | F08 | 5 |

  F02, F05, F07 and F08 rows are all timestamped **2026-11-11** (09:22, 11:42, 12:25 and 12:42 UTC). That is **after** the split freeze, for faults the split does not list. F08's only run is excluded (`config/analysis_exclusions.json`). These four faults are development faults by use.
- **Not a silent fix:** `docs/data_split.json` is **not** edited. The discrepancy becomes a `ProtocolDeviation` (PD-03 below), and `protocol-v2` gets its own split manifest that lists them as development.
- **Rows after the protocol freeze instant:** 121 of 222 rows (30 runs) are timestamped after 2026-11-08 19:03 UTC.

  | Day | Rows after the freeze |
  |---|---|
  | 2026-11-08 | 26 |
  | 2026-11-09 | 6 |
  | 2026-11-10 | 26 |
  | 2026-11-11 | 63 |

  The section 9 log in protocol-v1 names the 2026-11-08 evening runs and the 2026-11-11 extended-fault, probe and `--deploy-each` issues explicitly. The remaining post-freeze rows (F01/F04/F06 on 11-09 to 11-11) are covered here by PD-06.
- **`docs/research/EXPERIMENT_PROTOCOL.md` section 2 states a different split**: 12 implemented faults as a "calibrated benchmark" and F10 as held-out, but `faults/F10` does not exist (P00). It is not the frozen split. `docs/data_split.json` governs protocol-v1, and P10 must resolve the conflict.
- **F03, F09, F11, F12 and F13** have fault packages but no evidence rows. The team wrote them (injection, target test, hidden tests, scripted candidates and labels), and P00 found asset defects that will need edits. Their status is **author-seen, outcome-unseen**.
  - Recommendation: do **not** use them as the primary confirmatory cohort.
  - P10 may declare them a separately reported internal confirmatory set, frozen before any run on them, with the limitation stated. They are never pooled with externally sourced, untouched cases.
  - This is a human decision at RF1.

### 6.2 Deviation register (PROPOSED `ProtocolDeviation` rows; `handling` must be decided by a human)

`ProtocolDeviation` requires `decided_by` (a human `UserPrincipal`) and `handling` (`include` / `exclude` / `sensitivity_only`). Until a human decides, the entries below are *pending*, and `docs/protocol_v1.md` section 9 remains the human-readable log. The "proposed handling" column is a suggestion only. `affected_run_ids` are the legacy `Run` ids `legacy_id('run', <run_id>)` ([08](08_migration_plan.md) section 4.1).

| Id | Deviation from protocol-v1 | Already logged in section 9? | Proposed handling |
|---|---|---|---|
| PD-01 | Post-freeze live runs (2026-11-08 19:04-20:55 UTC) with models not named at the freeze (`openai/gpt-oss-120b`; one failed `llama-3.3-70b-versatile` run) | yes | include (development, exploratory) |
| PD-02 | Pipeline code changed after the freeze and between runs (commits `33bd4b2`-`b7b5a4f`: normalizer v1-v3, cache key, parse repairs, 429 backoff, oracle `--only-new`) | yes | include, conditioned by recorded commit |
| PD-03 | F02/F05/F07/F08 runs on 2026-11-11 outside `docs/data_split.json` | yes (P00 line, uncommitted) | include as development; F08 stays excluded |
| PD-04 | Uncommitted probes (`search-alice-uppercase`, `report-path-traversal`) and `--deploy-each` on 2026-11-11; `config_sha256` covered only `decision.yaml` | yes (P00 line, uncommitted) | `sensitivity_only` for deploy outcomes |
| PD-05 | Concurrent overlap: `f06-rule-scripted-20261111t165633z` / `f01-rule-scripted-20261111t165855z` (container replaced; both non-staged rollbacks) | as an open question (P00.9) | `sensitivity_only` (human decision pending) |
| PD-06 | Other post-freeze rows (2026-11-09 to 2026-11-11, F01/F04/F06) not individually logged | no | include (development) |
| PD-07 | 45 scripted labels of the extended faults claim `oracle-v1` but were not produced by `tools/oracle.py` (P00 APP-FAULTS-2) | no | `sensitivity_only`; never cited as oracle-v1 labels |
| PD-08 | Protocol-v1 section 4 requires a two-person blind review of labels; `docs/label_adjudication.csv` has a header only | no | include, every label reported as "unadjudicated machine/author label" |
| PD-09 | Labels-after-inputs cannot be established for the pilot (legacy labels predate import) | no | include as development only; never confirmatory |
| PD-10 | `docs/protocol_v1.md` edited after the freeze (change log 2026-11-09, P00 lines 2026-11-19) | partly | `ProtocolVersion` pins the `6e1d2ac` bytes; the edits are documentation |
| PD-11 | Oracle rule change to `oracle-v2` (fail-closed) in the working tree (P01, uncommitted); `tools/oracle.py` itself says §9 must log it before any oracle-v2 label is used | no | include; oracle-v1 and oracle-v2 labels are separate `LabelSet.sources` and never mixed |
| PD-12 | Post-freeze live runs on 2026-12-17, one each for F01, F04 and F06 (Groq free tier, `openai/gpt-oss-120b`; code `77c9f37`, `gates-v4`, `decide-v3`), written with `--data-dir` outside `runs/` and `results/` and published in `post_freeze/2026-12-17_live_groq/` | yes | exclude from the pilot; reported separately as descriptive data (owner's choice, 2026-12-17) |
| PD-13 | The patch prompt changed during the pilot from "Give exactly {n} distinct alternative patches." to "Generate between 1 and {n} candidate patches. Correctness is more important than quantity." (n = 3; committed in `56d0c5b`, 2026-11-10 05:20 UTC). The F06 `qwen2.5-coder:7b` live runs `f06-live-live-20261110t024512z`, `…030400z`, `…043257z` and `…050146z` and the replay `f06-replay-replay-20261110t050659z` (9 evidence rows) used the new wording from an uncommitted tree on `950545d`; every earlier live run in the pilot used the old one | yes (logged afterwards, 2026-12-17) | include (development), with the prompt wording reported per run |

### 6.3 Separation mechanism (PROPOSED, enforced by kernel-v1 structures)

- **The split lives only in the evaluator store:** `BenchmarkCase.split` (`development` / `confirmatory`) and `ProtocolVersion.split_manifest` (`EvaluatorArtifactRef`, role `split_manifest`).
- **The runtime never learns case identity or split.** `RunContext.research_tag` carries only `protocol_id`, `protocol_sha256` and an opaque `attempt_token`; the evaluator's `StudyAttempt` joins token → case.
- **"Prior viewed data is never confirmatory"** (`BenchmarkCase.split` description) is checked mechanically. A case cannot be `confirmatory` if any of these exists for it:
  - a `legacy_import` object;
  - a `StudyAttempt` executed before `protocol-v2` `frozen_at`;
  - a run with purpose `repair`/`demo`.

  See verification query V-12 in [08](08_migration_plan.md).
- **Development-only tuning:** P09 (V4/B5) and P14 (B4) fit and tune only on dataset snapshots whose `members_manifest` contains only development cases. Confirmatory datasets stay `evaluator_only` until RF3.
- **One-shot evaluation:** each confirmatory analysis generator runs once with the code pinned at RF1. A re-run with changed code is a new snapshot that `supersedes` the old one, and the supersession is reported.

## 7. Study matrix versus engineering acceptance

### 7.1 Study matrix (research evidence)

Metric ids follow `<rq>.<measure>.<condition>.<cohort>.<unit_of_analysis>`, for example `rq1.udr.b3.llm_live.candidate_occurrence`. This is PROPOSED; it matches the kernel pattern `^[a-z0-9_.:-]+$`. Every row is computed on sealed snapshots and reported per cohort.

| Row | Question | Run purpose / data | Cohort (cohort-v2) | Unit | Conditions | Primary metrics | Labels | Uncertainty | Owner | Honest negative outcome |
|---|---|---|---|---|---|---|---|---|---|---|
| RQ1-C | When can review be skipped (candidate level)? | `study`; confirmatory `D_lab` (protocol-v2) | `llm_live` primary; `scripted` mechanism check; `llm_replay` separate | `candidate_occurrence` (+ `distinct_patch` sensitivity) | B0-B3 `[gs-2, din-1]`; B4/B5 only if frozen at RF1 | auto_applied, HIR, rejected, UDR, unsafe_escape, FRR, coverage; invalid/unknown reported separately; missing-label best/worst bounds | human adjudication primary; oracle as sensitivity; overlapping V2/V3-oracle evidence as sensitivity | `cluster_bootstrap` over fault clusters (`MetricInterval.clusters`); `exact_binomial` one-sided bound for the UDR target | P13 | No policy meets the preregistered target with useful coverage: abstain. Zero auto-applies is never "safe". |
| RQ1-I | Same, incident level | `study`; same dataset | `llm_live` | `incident_run` | Deterministic selection applied once (`select-v1.1`; B5's rule only with contracts/v2) | resolved / unresolved incidents, reviewer workload; release outcomes (`Release` status) reported separately from decisions | same | same | P13 | same |
| RQ2 | Can pre-decision evidence predict unsafe patches? | `study`; development datasets for fitting, confirmatory `D_lab` for a single evaluation | `llm_live` primary; scripted transfer reported separately | `distinct_patch` | Features from `DecisionInput` (`din-1`) only; base_rate and gate_table comparators | Brier, log loss, AUC where both classes exist, calibration where support permits; the all-pass subgroup is critical | same | group-rate Wilson vs individual probability kept distinct; cluster uncertainty | P14 | Too few labels or no gain: B4 is not activated and `Metric.status` says so. |
| RQ3-S | Which gates justify their cost (sequential)? | `study` (`execution_mode first_stop`) | per cohort | stages **A0 admission (scope-v1)**, V0, V1, V2, V3 (V4 when enabled): a candidate stopped by scope-v1 (e.g. `-DskipTests` via `.mvn/maven.config`) is a first-stop catch of A0, with the admission wall time as its cost (m4); timing: `gate_execution` (every eligible execution, repeats count, `GateTiming.abandoned` excluded); safety: `distinct_patch` with first-stop attribution | `gs-2` gate plan as frozen | `seconds` per gate (p50/p95 with n), catches per gate-minute, safe retention; `error`/`timeout`/`inconclusive` counted apart (only `fail` is a safety catch) | same | descriptive counts or cluster bootstrap | P15 | No observed benefit is not proof a gate is useless. |
| RQ3-A | Marginal gate contribution (ablation) | `study_ablation` (`execution_mode run_all`; never acts) on the frozen candidate pool | per cohort | `distinct_patch`, `gate_execution` | predefined gate subsets/orders incl. V4 | incremental unsafe catches, safe retention, cost frontier | same | as preregistered | P15 | Incomplete counterfactuals: no causal claim. |
| PILOT | Reproduce the development pilot (descriptive) | `pilot-v1-legacy` (legacy imports) | `cohort-v1` (`scripted`, `llm`) | as `analyse.py` (`units-v1`) | B0-B3 `[gs-legacy-1, din-0]` | exactly `results/policies.csv`, `gate_incremental.csv`, `intervals.csv` | legacy labels (PD-07, PD-08) | as `analyse.py` (Wilson; fault bootstrap, seed 20261109, 2000 resamples) | P13 | Always labelled "development pilot, unadjudicated, exit-code gates"; never pooled with protocol-v2. |

### 7.2 Engineering acceptance (not research evidence)

| Package | Accepted thing | Purpose / origin | Evidence form | Enters a study dataset? |
|---|---|---|---|---|
| P03 adapters | Adapter contract tests, onboarding of a second target | `contract_test` / `synthetic_fixture` | test report | never |
| P04 store and import | Migration parity, idempotency, backup/restore | none (import) | verification report ([08](08_migration_plan.md) section 8) | no; the import creates legacy objects only |
| P05 jobs | Lease, crash and recovery tests | `contract_test` | test report | never |
| P06 sandbox | D1/D2/D4/D5 attack fixtures fail closed | `contract_test` / `synthetic_fixture` | test report | never |
| P07 detection/diagnosis | Detection works on onboarded services | `repair` / `demo` | engineering report | no; diagnosis-quality numbers for the paper come from `study` runs only |
| P08 release | Lab release, health window, verified rollback | `repair` / `demo` | `Release` rows | no; a demo rollback is not RQ evidence (study runs never release; ADR-0008 counts health-window rollbacks only for non-study demonstrations) |
| P16-P18 | API contract tests, UI tests, CI, deployment | n/a | test reports, screenshots | never |

A green engineering check is never cited as a research result. A research claim never relies on a `repair`, `demo` or `contract_test` run. This is enforced by `DatasetSelection.run_purposes ⊆ {study, study_ablation}` and `origins ⊆ {runtime, legacy_import}`.

## 8. Freeze points (what must be frozen before confirmatory data)

Target dates follow the `00_READ_FIRST.md` calendar and are PROPOSED.

| Freeze | Must be frozen | Recorded as | Enforcement | Signs | Target |
|---|---|---|---|---|---|
| **F0** kernel | `contracts/v1/*` incl. this allowlist; state machines; docs 02, 03, 07, 08 | git commit + integration-owner approval | contract tests; `contracts/v1` never edited after F0 (section 11) | integration owner | Nov 22 |
| **RF1** protocol-v2 (before any confirmatory `StudyAttempt` executes) | see the list below | `ProtocolVersion` (`document`, `analysis_plan`, `policy_versions`, `gate_suites`, `prompt_sets`, `model_pins`, `cohort_function` `cohort-v2`, `unit_definitions`, `split_manifest`, `alpha`, `cost_ratio_unsafe_to_review`, `approved_by` humans); B4/B5 `PolicyVersion.frozen_at`/`frozen_by` | `RunContext.research_tag` required for `study`; `engine.git_dirty = false`; builder pin checks (section 5.2) | humans (guide + team), never an agent | Nov 29 (after P09, before P11) |
| **RF2** candidate pool / inputs seal | `StudyAttempt` ledger complete (`planned` → `executed`/`failed`/`skipped`/`detection_miss`, failures kept); `D_in` sealed | `ResearchSnapshot` `layer = dataset`, `inputs_sealed_at` | no label may exist before this time | human sealer for confirmatory datasets | ~Dec 5 |
| **RF3** labels and unblinding | oracle labels + two independent human adjudications, conflicts resolved and recorded | `OracleLabel`, `Adjudication.frozen_at`, `LabelSet.labels_frozen_at`; `D_lab` | `labels_frozen_at > inputs_sealed_at`; after RF3, per-unit labelled tables may become `team_private` | human reviewers (real people, P12) | after P11 |
| **RF4** analyses | `A_rq1..3` from generators pinned at RF1 | analysis snapshots (`Generator.code_sha256`, `params_sha256`, `seeds`) | one-shot; a re-run supersedes visibly | P13-P15 owners | Dec 6-8 |
| **RF5** publication | aggregate metrics and claims | publication snapshot, `sealed_by` human; `Claim.metric_ids` | `public_ok` ⇒ no tables, no labels or diffs (kernel) | humans | Dec 8-13 |

**What RF1 must freeze:**

- the protocol document and the machine-readable analysis plan, including the `frozen_config_units` table of K-R1;
- the split manifest with fault clusters;
- B0-B3 registered `frozen`, and B4/B5 frozen or explicitly excluded;
- gate suite `gs-2` plus the V4 specification (if used);
- the scanner rules, probes, detector, runner profiles, prompts and provider hashes;
- the model pins: families and versions, temperature, `diag_samples`, `n_patches`, `max_retries`, `max_calls_per_run`;
- the budget and stopping rule;
- cohort-v2 and the unit definitions;
- the label sources, oracle version and rubric version;
- the primary metrics and their denominators;
- alpha, the cost ratio, the cluster method and the multiple-comparison policy;
- the exclusion rules.

**Rules stricter than the kernel:**

- B4/B5 are frozen at RF1, not merely before `labels_frozen_at`.
- Policy designers do not inspect confirmatory gate outcomes before RF1.
- A gate/security fix after RF1 becomes a new config/gate version plus a `ProtocolDeviation`. The affected runs form a separate condition and are never mixed silently (`00_READ_FIRST.md`).

## 9. Source-artifact allowlist (summary of `contracts/v1/research_allowlist.json`)

The JSON file is the enforceable list. The snapshot builder (offline evaluator), the API research endpoints (P16), the static-fallback exporter (P17) and the paper tooling (P19) read it. Its model:

- **Consumers:**
  - `dataset_snapshot`, `analysis_snapshot`, `publication_snapshot`;
  - `ui_public` (only `public_ok` publication snapshots);
  - `ui_team` (snapshots up to `team_private`, plus runtime objects through the authenticated API);
  - `paper`;
  - `static_fallback_public` and `static_fallback_team`;
  - `evaluator`.
- **Sources:** each declares:
  - its locator (kernel kind, artifact role or legacy path glob);
  - its plane and store;
  - its `SnapshotInput.name`;
  - `row_level_max_visibility`, the highest `ResearchSnapshot.visibility` of a snapshot that may contain its row-level values;
  - `aggregate_public`, whether aggregate `Metric` values computed from it may appear in a `public_ok` snapshot;
  - its paper use;
  - the redaction rules that apply.

  The builder sets a snapshot's visibility to at most the minimum `row_level_max_visibility` over the sources whose row-level values it contains.
- **Denied list:** sources that never feed any non-evaluator consumer, with the defect that motivated each entry.
- **Public field allowlist:** the exact `ResearchSnapshot`, `Metric`, `Claim`, `StudyRef` and `Generator` fields a `public_ok` view may contain, and the allowlisted text (kernel: "aggregate metrics and allowlisted text only").
- **Derived outputs:** `results/*.csv`, `pilot_report.md`, `results/risk/*`, `results/cost/*`, `docs/research/*.csv`, tables, figures and the current UI snapshot are classified `regenerate_only`. They are never inputs; their generator is re-run inside a snapshot.

**Observed conflicts with the allowlist** (measured; the files were not changed by this package):

| File | Observation | Consequence |
|---|---|---|
| `frontend/public/data/evidence_snapshot.json` (git-tracked) | `offline_oracle_label` set on 220 of 241 candidates; `diff_snippet` on 241; 4 authored `case_studies` with `oracle_ground_truth`; authored `research_questions` summaries; `metadata.analyse_check` = `STALE` at export (2026-11-13, git dirty). *Note, 2026-12-17: the file was replaced on owner instruction by an `export-v4` export (schema 2) whose `analyse_check` is `PASS`; it still holds the same 220 labels, diff snippets on 241 candidates and the 4 case studies.* | Not `public_ok`. Team-mode legacy view only, with a banner; to be excluded from any public build (P17/P18). |
| `docs/research/BLINDED_REVIEW_PACK.csv` (git-tracked, 61 rows) | Columns include `fault_id` and `diff_sha12` next to `blind_id` | Join keys from blind token to candidate. P12 must regenerate the packets without join keys (R8); `BlindMapping` is evaluator-only. |
| `results/oracle_report.jsonl` (git-ignored) | Labels live under `results/`, which tools also treat as general output | Evaluator store only. |
| `tools/oracle.py` | By default writes `faults/<id>/candidates/labels.json` (D12) | P12: write only to the evaluator store. |
| `docs/research/*.csv`, `tables/`, `figures/` (git-tracked) | Aggregates written by `tools/reproduce_research.py`, not snapshot-backed; `policy_comparison.csv` has McNemar statistics on clustered units | `regenerate_only`; P13 decides whether McNemar stays descriptive. |

## 10. Redaction rules

These rules are referenced by id in the JSON (`redaction_rules`). Redaction runs before bytes are stored (`ArtifactRef.redaction`), not at display time.

| Id | Rule |
|---|---|
| **R1 Secrets** | API keys, bearer tokens, `Authorization` headers and `.env*` contents are never stored. Every artifact is scanned before storage, and a hit is redacted (`redaction = redacted`) or the write is refused. Legacy `run.json` `provenance.llm_base_url` is reduced to its host (`ProviderConfig.endpoint_host`: "Host only, never a key"). |
| **R2 Model I/O** | Exact prompts (role `prompt`) and raw model output (role `raw_model_output`) are `raw_restricted`: admin download only, never in any snapshot, never public. Research exports carry `LlmCall` metadata only (`mode`, `model`, `outcome`, `attempt_no`, `latency_ms`, token counts). |
| **R3 Host identity** | Absolute host paths (for example `C:\Users\<name>\…`, `/home/<name>/…`), host names and container ids in logs and `Generator.command` are replaced by placeholders (`<HOST_HOME>`, `<HOST>`). Commands are recorded with repository-relative paths. |
| **R4 People** | Reviewers appear only as `reviewer_pseudonym`. `UserPrincipal` UUIDs may appear in team views. No names or student ids appear in public output unless consent is recorded (P17). The legacy `approval.json` `user` field stays only inside the evaluator `legacy_source` bytes. |
| **R5 Evaluator data** | Hidden tests, reference fixes, injections, labels, oracle reports, adjudications, blind mappings and split manifests never leave the evaluator store, except as hashes (for example `OracleLabel.hidden_tests_sha256`) or as aggregate `Metric` values. |
| **R6 Public content** | A `public_ok` snapshot contains aggregate `Metric` rows and allowlisted text only. That text is `Claim.text` (status `verified` or `withdrawn`), `Metric.notes`, `Metric.population_id`, `PolicyVersion.semantics` and decided `ProtocolDeviation.description`. It has no tables, diffs, logs, per-candidate rows, labels, reviewer ids or hidden-test data (kernel invariant). |
| **R7 Small cells** | In public output, a per-cluster or per-fault rate with denominator < 5 (`tools/risk_model.MIN_GROUP_N`) gets `status = suppressed_small_n`. Whole-cohort metrics are never suppressed silently. P10 may change the threshold before RF1. |
| **R8 Blind packets** | Review packets contain the defect specification and the diff context only. They carry no candidate id, run id, diff hash, model, candidate kind, gate result or decision. Tokens are `OpaqueToken`. |
| **R9 Benchmark identity** | Fault ids, case labels, expected symptoms and oracle localisation never appear in runtime objects or prompts (D14). Legacy `incident.json` and `run.json` (which contain `fault_id`) are stored only as evaluator `legacy_source` bytes. |
| **R10 Logs** | Gate logs (role `gate_log`) are full logs, `team_private` after R1/R3, never public. Log tails are never presented as full logs. |
| **R11 Unknowns** | A `Metric` without a value renders its `status` text. No consumer may substitute 0, a hard-coded number or authored prose. |

## 11. Schema evolution policy

1. **Per-kind integer `schema_version`** (kernel `SchemaVersion`). `contracts/v1/*` is frozen at F0 and never edited afterwards. Any change creates a new bundle `contracts/v2/` (copy-on-change): a new nullable field, a new enum value, a renamed or removed field, or a changed meaning. This includes `research_allowlist.json` (`schema_version` 1).
2. **Additive vs breaking:**
   - *Additive* changes (a new nullable field, or an appended enum value) keep old rows valid under their own version. New readers accept both versions.
   - *Breaking* changes (remove or rename a field, change a meaning, narrow a type) need a written migration note and an explicit reader adapter.
   - Either way the kind gets a new integer version, because the kernel rule is "any change, including a new enum value, is a new version".
3. **Stored rows are never rewritten.** Writers write only the newest version they are configured for.
4. **Readers declare an explicit accepted list per kind** (for example `GateResult: [1, 2]`) and fail closed. An unknown version is quarantined with a reason, never read as the nearest known version. Upcasting happens in memory only, through pure, tested `vN → vN+1` functions; an upcast object is never persisted.
5. **Research semantics never reuse a version name:**
   - policy rules → a new B4/B5 label;
   - gate semantics → a new `GateSuite`;
   - cohort → `cohort-vN`;
   - units → a new `unit_definitions` pin;
   - oracle → a new `oracle_version`;
   - label map → `label-map-vN`;
   - protocol → a new `protocol_id`.
6. **Workflow:**
   1. Proposal.
   2. Integration-owner review.
   3. A new bundle with synthetic fixtures for every version still accepted.
   4. Reader lists updated.
   5. If a study is running, a `ProtocolDeviation` plus a new condition label.
7. **Legacy row schemas:**
   - The legacy importer and `analyse.py` read evidence rows of schema 1 (no `schema_version`) and 2.
   - Schema 3 (P01) is quarantined by the kernel-v1 importer until `contracts/v2` extends `LegacyOrigin.evidence_schema_version` and the mapping ([08](08_migration_plan.md) section 6).
   - Derived-file schemas follow the same rules: `tools/risk_model.SCHEMA_VERSION` 1, `tools/validation_cost.SCHEMA_VERSION` 1, `config/analysis_exclusions.json` `schema_version` 1, and the static fallback `fallback_version` 1.

## 12. Static snapshot fallback

The fallback serves the UI without the API (jury-demo backup, public read-only site). It is PROPOSED for P16 and P17.

**Format.** A directory `frontend/public/data/research/` (proposed path) containing:

- `index.json`:
  - `fallback_version: 1`;
  - the exporter `Generator`;
  - `items`, a list of `SnapshotSummary` objects plus `file` and `file_sha256` per item (shape from the concurrent P02 OpenAPI draft, `contracts/v1/openapi.yaml`).
- One file per snapshot, holding a `ResearchSnapshotView` (`{snapshot, flags}`). `snapshot` is the `ResearchSnapshot` exactly as stored, valid against `contracts/v1/research_snapshot.schema.json`. `flags` is `SnapshotFlags` as computed at export.
- **Parity rule:** the fallback object is byte-identical in content to what `GET /v1/public/research/snapshots/{id}` (public build) or `GET /v1/research/snapshots/{id}` (team build) returns.

**Builds.**

- The **public build** includes only `layer = publication` with `visibility = public_ok`, so it has no tables (kernel rule).
- The **team build** may also include `team_private` publication and analysis snapshots and their table bytes under `tables/<sha256>.<ext>`, each verified against `SnapshotTable.ref.sha256`.

**Loader rules (P17):**

- Verify `file_sha256` with SubtleCrypto before rendering. On a mismatch, show an error state, never cached or stale numbers.
- Show `label`, `sealed_at`, the `snapshot_sha256` prefix, `study.protocol_id` and a stale banner when `flags.stale` is set.
- Render `Metric.status` text when `value` is null.
- Never recompute a number in React, and never fall back to a hard-coded number.

**Exporter.** It replaces the research part of `tools/export_ui_data.py`. It reads sealed snapshots only, from the research store or a sealed-snapshot export directory, and never reads `results/*.csv`, `runs/` or `faults/`.

**Legacy file.** `frontend/public/data/evidence_snapshot.json` stays in the repository as a historical, unsealed export and is not modified here. *Note, 2026-12-17: on owner instruction it was later replaced by a current `tools/export_ui_data.py` export (`export-v4`, schema 2); the earlier file remains in Git history. It is still a legacy, unsealed export and not `public_ok`. The banner text in this paragraph, also in `contracts/v1/research_allowlist.json`, describes the earlier export and was not changed.* It is not `public_ok`, because it contains per-candidate oracle labels, diffs and authored prose. It may only be shown in the team build with the banner "legacy, unsealed development-pilot export (2026-11-13; analyse --check STALE at export)". P18 excludes it from the public build. `frontend/src/App.tsx` currently fetches it from `/data/evidence_snapshot.json`.

## 13. Open decisions and kernel issues

**Human decisions** (not decided here):

- The handling of PD-01 to PD-11.
- Whether F03/F09/F11-F13 may form a separately reported internal confirmatory set.
- The values of `τ`, `alpha` and the cost ratio.
- B5's handling of V4 `error`/`inconclusive` (`ESCALATE` proposed).
- The small-cell threshold (R7).
- ~~Whether confirmatory collection waits for the platform runtime (K-R7).~~ **Decided by the integration review (B2), pending sign-off:** `gs-2` is defined by **how gates execute**, not by the storage or orchestration backend: P06 validate/scan profiles, the P03 adapter, scope-v1 admission, the kernel `gate_verdict()` and positive evidence. A non-acting **study runner** mode (worker library code driven by a CLI; no API, approval or release; purposes study/study_ablation only) writes contract-validated RunContext, Diagnosis, LlmCall, PatchCandidate, GateResult (gs-2), DecisionInput (din-1), Decision and StudyAttempt objects write-once into the content-addressed artifact store, with UUIDv7 ids, temp-file+rename writes and the planned-versus-executed manifest. These objects are later imported unchanged with `origin = runtime`, so they count as gs-2 evidence. Confirmatory collection therefore needs only milestone **M4a** (P03 adapter + P04 artifact store + P06 runner), not P05 durable jobs or P08 release ([08 section 3](08_migration_plan.md), [09 section 5.2](09_ownership_and_integration.md)).

**Kernel issues** found while writing 07/08 (also reported in the P02 return; kernel files were not edited):

| Id | Issue | Interim handling proposed here |
|---|---|---|
| K-R1 | **[CLOSED (I-14a): ProtocolVersion.config_pins + reference check protocol_config_pins]** `ProtocolVersion` cannot pin the run-behaviour config units (`scanner_rules`, `gate_plan` incl. V4, `probes`, `detector`, `runner_profiles`), the oracle version or the label map. The "research_tag pins match protocol pins" invariant cannot detect a mid-study change of these (D13 for research). | A machine-readable `frozen_config_units` table inside the pinned `analysis_plan` artifact, checked by the snapshot builder against every member `RunContext.config_bundle`. Fix in v2: `ProtocolVersion.config_pins: array<VersionPin>`. |
| K-R2 | **[OPEN (blocks only the kernel-object import, now a post-December stretch goal; M5)]** `FixtureRecord.candidate_kind` lacks `ineffective`, which 31 of 222 evidence rows carry (all 7 faults with evidence). | Quarantine those FixtureRecords (do not map to `other`) until v2 adds the value. |
| K-R3 | `OracleLabel.label` lacks `overfitting` and `ineffective` (both in `analyse.UNSAFE`). Author-assigned scripted labels (not oracle output, P00 APP-FAULTS-2) have no kernel home distinct from `OracleLabel` and `Adjudication`. Whether `labels.json` uses these values was not checked (file not opened). | Evaluator decides in P12; no lossy mapping. |
| K-R4 | `GateTiming.wall_ms` is required when timing is present, and the field doc says "timing null iff not_run". 28 legacy V0 `fail` results recorded `0.0` s (untimed host-side apply check), which would import as a measured 0 ms. | Import those 28 with `timing = null` (schema-valid; contradicts the "iff" description) and document it, or v2 adds a flag. Never 0. |
| K-R5 | The 02 section 7 run mapping sends pre-S0 runs without `outcome` to COMPLETED and `error` runs to `infra_error`. 7 pre-S0 runs have `error.json` (3 `DeployError`, 4 `ProviderError`), and 4 of the 7 `error` runs failed with `ProviderError`. | `error.json` present ⇒ `FAILED`; `ProviderError` ⇒ `RunFailure.category = provider_error`, others `infra_error` ([08](08_migration_plan.md) section 5.7). |
| K-R6 | Legacy run provenance (`git_head`, `git_dirty`, `code_sha256`, `prompts_sha256`, `config_sha256`, model, Docker version) has no typed field for legacy runs (no `RunContext`). | Kept in `legacy_source` bytes; an evaluator view (P04) exposes it for deviation analysis. |
| K-R7 | **[DECIDED (B2): study-runner mode; gs-2 defined by gate execution, not backend]** File-pipeline data can only be imported as `gs-legacy-1` / `exit_code_only_legacy`, even if P01's schema 3 adds positive test evidence. Confirmatory data collected with the file pipeline could never count as `gs-2`. | Confirmatory collection runs on the platform runtime, or v2 defines a separate legacy-positive grade. Integration-owner decision. |
| K-R8 | No `LegacyFlag` marks that labels predate inputs; for legacy label sets the labels-after-inputs check is satisfied vacuously by import order. | PD-09; the builder refuses `legacy_import` label sets in any snapshot whose study is confirmatory. |
| K-R10 | **[DEFERRED with the kernel-object import (M5); the v1 plan imports legacy_source bytes only]** `PatchCandidate.format.status` (`DiffFormat`) and `raw_diff_sha256` are required non-null with no legacy value. 221 legacy patches in `runs/*/patches.json` (204 scripted, 17 early live) have `format_status = null` and `raw_diff_sha256 = null`. | Quarantine, or v2 adds `not_recorded`. Never guess `raw_valid`. |
| K-R11 | **[PARTLY CLOSED: legacy patch_key surrogate defined in 02 section 7a; import deferred (M5)]** `PatchCandidate.patch_key` = sha256(`source_manifest_sha256` + ':' + `diff_sha256`) is required, and `OracleLabel.patch_key` is required. Legacy imports have no `SourceManifest` (`source_revision` null). | v2 defines a legacy surrogate, or P04 proposes one for owner approval (for example `sha256('legacy-tree-v1:' + <legacy tree id> + ':' + diff_sha256)`), flagged and never compared with runtime patch keys. |

| K-R12 | **[PARTLY CLOSED: LegacyOrigin accepts the schema-3 values; mapping still open]** P01 evidence schema 3 (working tree) carries values kernel-v1 cannot represent: `approval_source = stdin_noninteractive` (`LegacyOrigin.approval_source` has 3 values), `deploy_outcome` `invalid_window` / `error_rolled_back` / `error_rollback_failed` (no `legacy_*` `ReleaseFailure` code), `gates_version` (no field; legacy gates stay `gs-legacy-1`), and `approval_answer = no_answer` (no honest `Approval.status`). | Quarantined by the kernel-v1 importer (02 section 7 already quarantines schema 3). These are inputs to the `contracts/v2` proposal in [08](08_migration_plan.md) section 6. |

(K-R9 was dropped: B5's incident rule needing a new `CandidateSelection.rule` value is expected by the kernel and is not an issue.)

## 14. How the facts were measured (2026-11-19)

All commands ran from the repository root with `PYTHONPATH=.venv/Lib/site-packages "/c/Program Files/Python312/python.exe" -B -` (scripts given inline on stdin; none were saved in the repository), plus `git` and `sha256sum` in Git Bash:

- **Evidence rows:** counts by `schema_version`, fault, mode, timestamp, `candidate_kind`, approval and deploy fields; `files_touched` outside `app/src/main/` (0).
- **Hashes:** sha256 of `results/evidence.jsonl`, `pipeline/decide.py`, `analyse.py`, `config/decision.yaml`, `config/analysis_exclusions.json`, `docs/data_split.json` and `docs/protocol_v1.md` (working tree, `HEAD`, `6e1d2ac`); `git log` for the freeze commits; line endings checked (LF; working tree equals committed blobs except `docs/protocol_v1.md`).
- **decide-v1:** `policy_version()` recomputed from `config/decision.yaml` gives `decide-v1+9c7da1ee`, with the full material hash shown above.
- **Run directories:** run directories and artifacts counted; `deploy.json` outcomes and verification flags; `rollback.json`, `approval.json`, `error.json` (`type`) and `patches.json` (`format_status`, `raw_diff_sha256`) checked; per-run `evidence.jsonl` compared with `results/evidence.jsonl` by line hash; `patch_sha256` compared with sha256 of `candidate.diff` bytes (143/143 match).
- **Cache:** `cache/*.json` key sets (103 entries; 75 with `cache_key_version`).
- **UI and review files:** field counts in `frontend/public/data/evidence_snapshot.json`; header of `docs/research/BLINDED_REVIEW_PACK.csv`; `git ls-files` for tracked status.
- **Kernel:** names and enums loaded from `contracts/v1/*.schema.json` with Python's `json` module, read-only.
