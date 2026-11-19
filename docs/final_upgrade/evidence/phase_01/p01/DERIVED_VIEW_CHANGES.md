# P01 (analysis package): regenerated derived views vs the published ones

> Integrator note (2026-11-19): the same views were regenerated from the merged working tree of branch
> `upgrade/phase-01` (all P01 packages). Every CSV and `pilot_report.md` is byte-identical to the analysis
> package's output described here; `risk_estimation.json` and `validation_cost.json` differ only in
> `analysis_timestamp` and the recorded hash of `config/decision.yaml` (changed by the gates package). The
> regenerated files are kept outside the repository at `%USERPROFILE%\AutoImmune_private_backups\p01_derived_final\`
> until a human approves replacing the published views.

**Not published.** P01 requires human approval before a published derived view is replaced. Everything here was
written into this scratch directory only. The main repository was read and never written. First regeneration: SHA-256
of all 315 files under `results/`, `frontend/public/data/` and `config/` was identical before and after, and so was
the list of the 4398 files under `results/`, `frontend/public/data/`, `config/` and `runs/`. Final regeneration
(after the review fix-ups, section 7): SHA-256 of every file under `results/`, `frontend/public/data/`, `config/`,
`docs/` and `faults/*/candidates/`, plus path and size of every file under `runs/` (4626 entries), was identical before
and after, except for two new files `docs/final_upgrade/architecture/adr/ADR-0001-*.md` and `ADR-0002-*.md`, created
at 21:27-21:28 by another process (none of these commands writes outside this scratch directory).

This file describes the **final** regeneration (code with the review fix-ups P01-R1 to R11). The first
regeneration and its CHANGES.md are kept in
`<scratch>/p01/analysis/fixup/derived_before_fixup/`;
section 7 lists every value that differs between the two.

## Inputs and code

- Data (read-only): `<repo>`. It holds `results/evidence.jsonl` (sha256
  `bcdbcb2b3552`, 222 rows), `results/oracle_report.jsonl` (`bee08d6f80e9`), `config/analysis_exclusions.json`
  (`07809b21c3d4`), `config/decision.yaml`, `faults/`, `runs/` and `docs/audit/acceptance.json`.
- Code: worktree `<analysis worktree>` (HEAD dc56b50 plus the P01 analysis changes and the review
  fix-ups). Versions: `analyse-v2`, `risk-v2` (schema 2), `cost-v2` (schema 2), snapshot schema 2 (`export-v2`).
- Commands (run from the worktree; M = the data root, D = this directory):
  - `python -B analyse.py --evidence M/results/evidence.jsonl --faults M/faults --runs M/runs --out D/results --quiet` gave exit 0. A `--check` against D/results gave exit 0 ("OK"). A `--check` against M/results (read-only) gave exit 1, STALE for 14 files.
  - `python -B -m tools.risk_model --evidence ... --faults M/faults --config M/config/decision.yaml --oracle M/results/oracle_report.jsonl --adjudication M/docs/label_adjudication.csv --out D/results/risk` gave exit 0.
  - `python -B -m tools.validation_cost --evidence ... --faults M/faults --config M/config/decision.yaml --oracle ... --results D/results --out D/results/cost` gave exit 0.
  - `python -B tools/export_ui_data.py --out D/evidence_snapshot.json --evidence ... --runs M/runs --faults M/faults --results D/results --oracle ... --acceptance M/docs/audit/acceptance.json` gave exit 0 (75 runs, 241 candidates; risk and cost carried: all four input hashes match).
  - Determinism: a second analyse run gave byte-identical files. A second export was identical apart from `metadata.exported_at`.
- Compared against `M/results/*.csv`, `M/results/pilot_report.md`, `M/results/risk/`, `M/results/cost/` and
  `M/frontend/public/data/evidence_snapshot.json`. The last is byte-identical to `M/results/evidence_snapshot.json`
  and was exported 2026-11-13T13:14:29Z.

Two kinds of change are mixed below, and each item names its kind:
- **[stale]**: the published `results/*.csv` and `pilot_report.md` were built from the first 217 rows (sha
  `38ec7334dcd1`). Rows 218-222 (run `f01-rule-scripted-20261111t174429z`) were never analysed (A7). Any
  regeneration would show these changes, whatever the code version.
- **[vN fix]**: changed by a P01 defect fix (ledger id in brackets).

## 1. `results/*.csv` and `pilot_report.md` (analyse-v1 -> analyse-v2)

| File | Change | Reason |
|---|---|---|
| all CSVs | new columns appended. units: `deploy_outcome`, `ever_rolled_back`, `replay_duplicate_of`, `gates_version`, `policy_version`, `mixed_versions` (False for all 100: every row is legacy). first_stop / unsafe_first_stop: `ever_rolled_back`, `deploy_outcome`. deployments: `outcome_source`, `promotion_verified`, `rollback_verified`, `superseded`. rollbacks: `rollback_verified`. approvals: `approval_answer`. Existing columns keep their order. | [fix A2, D11, schema 3] Fields missing from legacy rows are written as `unknown`, never False or 0. |
| units.csv | 5 F01 rule units (`17c59e87`, `4eeb7107`, `575d5aad`, `b0cc1dd7`, `fb8fb0d5`) move their representative run from `...165855z` to `...174429z`, with repeats 5 -> 6. `575d5aad` and `fb8fb0d5` change deployed False -> True and rolled_back '' -> False. Rows stay at 100 (the replay unit is kept and marked). | [stale] newest run |
| units.csv | `f06-replay-replay-20261110t050659z/F06-replay-1` gets `replay_duplicate_of = f06-live-live-20261110t050146z/F06-live-1`. | [fix A3] same patch_sha256, a cache replay of the live run |
| first_stop.csv | 100 -> 99 rows: the replay duplicate is removed. | [fix A3] |
| first_stop.csv | `F06-scripted-81484cbc` (rule, oracle label incorrect) and `F06-scripted-fd6a948c` (rule, correct) change `rollback` -> `not stopped`; both have `ever_rolled_back` True. | [fix A2] Their representative row (run `172423z`) was promoted. The rollback happened only in the earlier run `165633z` (see W3 below). |
| first_stop.csv | gate seconds of the 5 F01 rule units | [stale] newest run |
| unsafe_first_stop.csv | `81484cbc` changes `rollback` -> `not stopped`. Scripted unsafe first stops: not stopped 9 -> **10**, rollback 2 -> **1**. LLM unchanged. | [fix A2] An unsafe patch that the latest run promoted is an escape, not a catch. |
| decisions_by_fault.csv | row `llm,F06,replay` (0/0/1, n=1) removed. `llm,all`: REJECT 46 -> 45, n 53 -> 52. | [fix A3] |
| policies.csv | every LLM label-free metric changes n 53 -> 52. B1/B2/B3 `rejected` 46/53 -> 45/52. B1/B2 `auto_applied` 7/53 -> 7/52 (13.2% -> 13.5%). B3 `auto_applied` 5/53 -> 5/52, B3 `hir_escalated` 2/53 -> 2/52. The Wilson bounds shift. **All label-based metrics (UDR, unsafe escape, FRR) are unchanged**, and the scripted cohort is unchanged. | [fix A3] the replay unit was unlabelled and a V0 REJECT |
| llm_units.csv | 53 -> 52 rows (replay duplicate removed). | [fix A3] |
| llm_patch_utility.csv | qwen2.5-coder:7b F06: attempts 24 -> 23, runs 10 -> 9. qwen all: attempts 30 -> 29, runs 12 -> 11. The k values are unchanged (the replay failed V0 and did not apply). | [fix A3] |
| llm_diagnosis.csv | F06/qwen2.5-coder:7b: diagnosis_runs 12 -> 11, top-1 12/12 -> 11/11, top-3 12/12 -> 11/11, Wilson low 0.7575 -> 0.7412. | [fix A3] The replay re-used the live run's cached diagnosis, so it is not a second diagnose() call. |
| deployments.csv | 19 -> 21 rows: two new promoted rows from `f01-rule-scripted-20261111t174429z` (`575d5aad` correct, `fb8fb0d5` overfitting). | [stale] |
| deployments.csv | No outcome value changed: every legacy row shown as promoted has a `deploy.json` with outcome promoted, which is now required and named in `outcome_source`. `promotion_verified` is True for 9 of the 15 promoted rows (from deploy.json `promoted_image_verified`) and unknown for the 6 older ones. `rollback_verified` is True for 5 rolled-back rows and unknown for 1. `superseded` is unknown for all rows (not recorded before schema 3). | [fix D11] |
| rollbacks.csv | same 6 rows (2 real, 4 staged), plus `rollback_verified`. | schema 3 |
| approvals.csv | same 4 human_cli rows, plus `approval_answer` = unknown (not recorded before schema 3). | schema 3 |
| runs.csv | 74 -> 75 rows: `f01-rule-scripted-20261111t174429z` (completed, 5 rows) added. Other rows unchanged. | [stale] |
| gate_incremental.csv | scripted timing: V0 320.4 -> 310.8 s total (median 6.3 -> 5.8); V0-V1 1383.8 -> 1336.6 (28.9 -> 26.6); V0-V2 2375.8 -> 2292.4 (49.0 -> 48.4); V0-V3 2619.0 -> 2526.1 (54.0 -> 52.0). Counts unchanged; LLM unchanged. | [stale] representative rows of the 5 F01 units |
| intervals.csv | **identical** | the bootstrap uses labelled units only; the replay unit was unlabelled |
| pilot_report.md | header "53 LLM-drafted candidate attempts" -> 52. New Inputs lines: analysis version, evidence schema_version counts (legacy 79, v2 143), gates/policy version, excluded runs listed (`f08-rule-scripted-20261111t123807z (invalid_detection)`), replay duplicates. The manifest path `D:\14\config\analysis_exclusions.json` -> `config/analysis_exclusions.json`. Evidence 217 -> 222 raw rows, 112 -> 117 repeated rows, sha `38ec7334dcd1` -> `bcdbcb2b3552`. Section b: scripted not stopped 15 -> 17, rollback 3 -> 1; LLM V0 31 -> 30; new "ever rolled back" line (scripted 3, llm 0). Section c: LLM cohort 53 -> 52 units. Section d: deployed 19 -> 21, promoted 13 -> 15, rolled back 6, real 2, staged 4, plus a note on what counts as promoted and four new table columns. Approvals: stdin_noninteractive count (0) and an answer column. Section e: the replay-duplicate line. Section f: 75 run directories. Units line: states that repeats under another gates_version / policy_version stay one unit; new line with the code versions of the representative rows (scripted: gates-v1 (legacy) / unknown 47; llm: gates-v1 (legacy) / unknown 52) and 0 mixed-version units. | [fix A1, A2, A3, D11, TESTS-TOOLING-13, schema 3, review R2] and [stale] |

## 2. `results/risk/` (risk-v1 schema 1 -> risk-v2 schema 2)

- **No estimate changed.** The empirical group rates, out-of-sample metrics, all-pass AUCs, reliability bins,
  coefficients and `risk_dataset.csv` / `risk_predictions.csv` / `risk_metrics.csv` values are identical. (The published
  risk files were already built from the 222-row evidence.)
- `funnel.llm.research_units` 53 -> 52, `excluded_units.unlabelled` 21 -> 20, new `replay_duplicate_units` (llm 1,
  scripted 0), `candidates` 100 -> 99 (replay duplicate removed). [fix A3/A5: the same research units as analyse.py]
- New: `analysis_version`, `inputs` (evidence/oracle/exclusions paths and sha), `population_definitions`,
  `collapse_rule`, `replay_duplicates`, `label_conflict_list` (empty), and `decision_conflicts`. The latter has
  1 entry: `F04-scripted-34e008d0` (label incorrect), AUTO_APPLY/low in `f04-live-diag-1` vs ESCALATE/medium in
  `f04-rule-scripted-20261111t112916z`; the latter represents. Also new: `auto_apply_any_member` (scripted 8/13 unsafe
  vs 7/12 in the estimate; llm 2/5, unchanged). [fix A4]
- Statements corrected [fix A6]:
  - `model.not_used.diagnosis_agreement`: "every run used one diagnosis sample ... samples_disagree is empty" ->
    computed: 0 of 42 judged patches (representative members), but 26 of 99 research units come from runs with
    diag_samples > 1 (samples_disagree False on all 26).
  - `interpretation.observed`: "Every judged patch that passed V0 and then failed a gate was unsafe ... V0 failures
    were all labelled invalid" -> counts only, and the V0 failures broken down: AI 21 labelled invalid, 9 unlabelled
    (scripted: none).
  - `interpretation.inconclusive`: 21 -> 20 unlabelled AI units; the review status is read from labels.json.
  - `label_source.scripted`: "hand-assigned when the candidates were built" -> what labels.json records (label_source
    oracle-v1 for all 61; status "oracle-v1 (hidden tests + probes); two-person review pending").
    `limitations`: the circularity applies to both cohorts.
  - `label_source.independent_adjudication` [review R3]: "pending according to labels.json status for 61 of 61
    scripted labels" -> both cohorts: "hand-built (scripted): labels.json status says the two-person review is pending
    for 61 of 61 hand-built labels; AI (LLM): docs/label_adjudication.csv has no completed rows (0 of 45 records of the
    oracle report)"; new `independent_adjudication_by_cohort` (status pending / pending). Limitation "Labels are oracle
    labels; the label_source block states ..." -> "Labels come from the offline oracle alone: the planned independent
    two-person review is pending for the hand-built cohort and pending for the AI cohort". The `inconclusive`
    interpretation now names both cohorts' review status.
  - `model.not_used.diagnosis_agreement` [review R7]: the fixed sentence "Elsewhere it is null (one sample, or a rule
    or scripted diagnosis), so as a feature it would mostly encode the diagnosis mode" -> computed: outside multi-sample
    runs samples_disagree is recorded for 0 of 42 judged patches and 0 of 73 research units (null: live 42, rule 31).
- `source_artifacts` now also lists the exclusion manifest and `docs/label_adjudication.csv`, and its paths are relative
  to the data root. `inputs` gains `labels_sha256_12` (`80380f2fed04`) [review R4].

## 3. `results/cost/` (cost-v1 schema 1 -> cost-v2 schema 2)

- **No timing or benefit number changed** (both cohorts, all gates).
- `conclusions` [fix A6]: the fixed V0 sentence ("Those are labelled invalid ... by definition") is replaced. LLM now
  reads "V0 (patch applies and compiles) failed on 30 AI-written research units: 21 labelled invalid, 9 unlabelled".
  Scripted now uses the generic per-gate sentence (V0 stopped no unsafe hand-built patch among 31 judged patches).
- `cross_reference.on_disk_matches` False -> True, because it is compared with the regenerated `D/results/gate_incremental.csv`
  (against the published file it is still False, [stale]). The cross-reference no longer reads any runs directory.
- New: `analysis_version`, `inputs` (including `labels_sha256_12`, review R4), `population_definitions` (identical
  wording to risk where the populations are the same) [fix A5].

## 4. `evidence_snapshot.json` (schema 1 -> 2; field list in `docs/final_upgrade/evidence/phase_01/p01/SNAPSHOT_SCHEMA_CHANGES.md`)

| Field | Published -> regenerated | Reason |
|---|---|---|
| `metadata.total_units`, `llm_units_count` | 100 -> 99, 53 -> 52 | [fix A3] |
| `metadata.analyse_check` | STALE (7 files) -> PASS against `D/results`. The published results/ would be STALE for 14 files. | [fix A5] in-process check on the same inputs |
| `metadata.git` | the exporting checkout (`fcf4d49`, main) -> worktree `dc56b50`, branch p01/analysis, dirty | code provenance of the export |
| `first_stop_distribution` (pooled, deprecated alias) | V0 31 -> 30, not stopped 20 -> 22, rollback 3 -> 1; others unchanged | [fix A2, A3]; cohort split now in `first_stop_by_cohort` (scripted: V1 9, V2 9, V3 8, escalated 3, not stopped 17, rollback 1; llm: V0 30, V1 15, escalated 2, not stopped 5) [fix X3] |
| `gate_stats` | removed -> `gate_stats_by_cohort` | [fix X3] |
| `deployments` 19 -> 21, `run_ledger` 74 -> 75, `gate_incremental` scripted timings | as in section 1 | [stale, fix A5]: the published snapshot mixed stale CSVs with current evidence |
| `policies`, `llm_diagnosis`, `llm_patch_utility`, `unsafe_first_stop` | as in section 1 | [fix A2, A3] |
| `risk_estimation`, `validation_cost` | available (schema 1) -> available (schema 2; evidence `bcdbcb2b3552`, exclusions `07809b21c3d4`, oracle report `bee08d6f80e9`, labels `80380f2fed04` all equal the snapshot's, now listed in `metadata.data_sources`) | [fix A5, review R4] |
| `runs[].fault_name` (75 runs) | F06 "discount threshold boundary" -> "F06 business logic" (44). F01 "customer search null guard" -> "F01 null error" (13). F04 "catalog health config" -> "F04 configuration" (10). **F02 "item price precision" -> "F02 api contract" (2). F05 "order status transition" -> "F05 api contract" (1). F07 "tax calculation rounding" -> "F07 security" (2). F08 "inventory stock check" -> "F08 concurrency" (1).** "Audit baseline verification" -> unknown (1). | [fix X1] from fault.json; the bold names were false |
| `runs[].outcome` | finished -> error (7: 4 ProviderError, 3 DeployError, from error.json); finished -> unknown (19); finished -> healthy_watch (1); deployed -> unknown (3 pre-S0 runs); running -> interrupted (4) | [fix X4] |
| `runs[].plain_outcome` | "Auto-applied" -> "AUTO_APPLY decided, not deployed (gates-only run)" (19). "Auto-applied" -> "AUTO_APPLY decided, deployment not recorded (unknown)" (2 interrupted runs, `f06-rule-scripted-20261108t190401z` and `20261111t170659z`: AUTO_APPLY candidates with no evidence row and no deploy.json). "Gates evaluated" -> "Gates evaluated, deployment not recorded (unknown)" (`audit-verify-f03`: no run.json, no decision). "Gates evaluated" -> "No candidates" (18). "Rolled back" -> "Deployed: 2 promoted, 1 rolled back" (`f06-rule-scripted-20261111t172423z`). | [fix X5, X7a, review R1] |
| `runs[].timeline_stages` validation | pass -> fail for 6 runs: `f06-live-live-20261108t052717z`, `20261109t141815z`, `20261110t014715z`, `20261110t024512z`, `20261110t030400z`, `20261110t043257z` | [fix X6] no candidate passed all four gates |
| `runs[].timeline_stages` deployment / recovery | not_run -> unknown for the 3 runs above with a candidate whose deployment is not recorded | [review R1] |
| `runs[].timeline_stages` approval | pass -> unknown for `f04-rule-scripted-20261107t104820z` (human_cli asked, nothing deployed, answer not recorded) | "Approved via" was not supported by any artifact |
| `runs[].deploy_artifact` / `rollback_artifact` | `165633z`: fd6a948c pair -> 7509cb64 pair (chronologically last; both are consistent pairs). `172423z`: fd6a948c's deploy + 7509cb64's rollback (mismatched) -> 7509cb64's deploy + rollback. Every run has a new `deployments` list with all candidates. | [fix X7a] |
| `candidates[].offline_oracle_note` | 21 unlabelled LLM candidates: "Independent offline ground truth evaluation ..." -> "No offline oracle label recorded for this candidate (unknown)." `offline_oracle_label` '' -> null. | [fix X7e] |
| `candidates[].first_stop` | was set for representative rows only; now computed per candidate from its own row (124 newly set). 2 change rollback -> not stopped (the `172423z` rows of 81484cbc and fd6a948c). | [fix A2] |
| `candidates[].outcome` | null / deploy.json value -> resolved deploy outcome (`not_deployed`, `promoted`, `rolled_back`, `unknown`, ...). New `deploy_outcome`, `deploy_outcome_source`, `offline_oracle_label_source`, `approval_answer`, `candidate_kind`, `in_evidence`. | [fix D11, schema 3] |
| `candidates[].deployed`, `rolled_back` (19 candidates without an evidence row) | false / false -> false / false with an artifact as source for 14 (`not_deployed` from `run.json` gates_only: 9, in the three gates-only runs `f06-rule-scripted-20261023t141305z`, `20261023t163207z`, `20261026t130925z`; from `decision.json` REJECT, which is never deployed: 5, in the two interrupted runs) and false / false -> **null / null** (`unknown`) for 5: the 4 AUTO_APPLY candidates of the two interrupted runs and `audit-verify-f03/F03-scripted-a2205a81`. All 222 candidates with an evidence row: unchanged (21 deployed). | [review R1] missing is unknown, never False |
| `candidates[]` new `model_source`, `patch_mode_source`, `gates_source`, `decision_source` (all 241) | - | [review R10] |
| `case_studies[].sources.provider` | the evidence file for every case -> the artifact actually read: `runs/f01-live-live-20261108t195433z/run.json` and `runs/f06-live-live-20261108t193456z/run.json` for the two LLM cases (model from run.json provenance); the evidence file for the two scripted cases (candidate_kind) | [review R10] |
| `case_studies` | 4 hand-written -> 4 derived (same 2 LLM candidates). The rollback case is now the first match, `f06-rule-scripted-20261108t180955z/F06-scripted-7509cb64` (rolled back in 4.0 s), replacing `...201808z`. The escalation case is now `f04-rule-scripted-20261108t175754z/F04-scripted-835a25e8`, replacing `...205508z`. `research_takeaway` removed, `sources` and `selection_rule` added. Removed false details: "`name != null`", "corrupted database state", "OrderService.java:28", "misconfigured connection pool". | [fix X2] |
| `research_questions[].summary` | authored text with "significantly", "eliminates", "~20-40s" -> computed (RQ1 B1/B3 UDR and bootstrap difference per cohort; RQ2 all-pass and later-gate groups from risk; RQ3 per-gate marginal catches and seconds) plus `source` | [fix X7b] |
| `metadata.acceptance_as_of` | unchanged ("2026-11-09 (after the claim audit)"). It would now be "unknown" if missing, instead of "2026-11-08". | [fix X7c] |

## 5. Sensitivity: deploy outcomes of `f06-rule-scripted-20261111t165633z` (finding W3). Computed, NOT applied

Background (W3): the run overlapped `f01-rule-scripted-20261111t165855z`, which rebuilt the baseline and swapped in
its own faulty image. Its health window also used an uncommitted probe `report-path-traversal` that no F06 build
could pass. All three of its deployments "rolled back" on that probe. Two variants were computed in scratch
(`<scratch>/p01/analysis/sensitivity/`):

- **A**: keep the run's gate and decision data, treat its 3 deploy outcomes as unknown (scratch evidence copy with
  `deploy_outcome: "unknown"` on those 3 rows).
- **B**: exclude the whole run (scratch exclusion manifest with one extra entry).

| Headline | published (v1) | regenerated v2 | v2 + A | v2 + B | v1 code + run excluded |
|---|---|---|---|---|---|
| scripted first stop: not stopped / rollback | 15 / 3 | 17 / 1 | 17 / 1 | 17 / 1 | 17 / 1 |
| scripted unsafe first stop: not stopped / rollback | 9 / 2 | 10 / 1 | 10 / 1 | 10 / 1 | 10 / 1 |
| scripted units ever rolled back | - | 3 | 1 | 1 | - |
| deployed rows (promoted / rolled back / unknown) | 19 (13 / 6 / -) | 21 (15 / 6 / 0) | 21 (15 / 3 / 3) | 18 (15 / 3 / -) | 18 (15 / 3 / -) |
| real (unplanned) rollbacks | **2** | **2** | **0** | **0** | **0** |
| staged rollbacks | 4 | 4 | 3 | 3 | 3 |
| decisions, policies (B0-B3, all metrics), intervals, gate_incremental, LLM tables | - | - | identical to v2 | identical to v2 | - |
| risk estimates and metrics | - | - | identical | identical (scripted eligible rows 164 -> 158) | - |
| cost timing, scripted (B only) | - | executions V0 164, V1 164, V2 134, V3 103 | identical | executions 158 / 158 / 129 / 99; median V2 29.0 -> 28.7 s (V0, V1, V3 medians unchanged); mean V0 7.12 -> 7.15, V1 49.10 -> 50.00, V2 30.24 -> 30.17, V3 8.28 -> 8.29 s; p95 V0 12.6 -> 12.7, V1 41.3 -> 41.7, V3 15.6 -> 16.1 s | - |

Reading: under analyse-v2 the first-stop tables no longer depend on this run, because both affected units are
represented by the later run `172423z`. What still depends on it is the deployment record. Both "real" rollbacks
(`fd6a948c` correct, `81484cbc` incorrect, 8.0 s and 8.1 s) come only from this run. If its deploy outcomes are not
trusted, **no real health-window rollback remains in the evidence**: the 3 remaining rollbacks are the staged slow
candidate. Under v1 code the same exclusion also moves the scripted first stops from rollback 3 to 1 (the v1 figures
in the published report). Whether to mark the run in `config/analysis_exclusions.json`, or to annotate only its
deploy outcomes, is for the humans to decide. Nothing was changed.

Re-run with the final code (review fix-ups), same inputs, outputs in
`<scratch>/p01/analysis/fixup/sensitivity/`:
every CSV of A and B is byte-identical to the first computation except `units.csv` (only the new `mixed_versions`
column, False everywhere); the risk CSVs of B are identical; the cost JSON of B differs only in its timestamp, the new
`inputs.labels_sha256_12` and the code hash. **Every number in the table above holds.**

## 6. Unchanged

`intervals.csv`; every label-based policy metric (UDR, unsafe escape, FRR) in both cohorts; all scripted policy
metrics; the risk model estimates and evaluation; all cost timing and benefit numbers; `acceptance`; the set of 75
runs and 241 candidates in the snapshot.

## 7. Review fix-ups (P01-R1 to R11): what changed against the first regeneration

Compared file by file with the first regeneration (kept in `.../p01/analysis/fixup/derived_before_fixup/`).

| Output | Difference | Fix-up |
|---|---|---|
| `results/*.csv` except `units.csv` | **byte-identical** (approvals, decisions_by_fault, deployments, first_stop, gate_incremental, intervals, llm_*, policies, rollbacks, runs, unsafe_first_stop) | - |
| `units.csv` | new last column `mixed_versions`: False for all 100 units; no other cell changed | R2: versions are attributes, the unit key is unchanged |
| `pilot_report.md` | Units line reworded (repeats under another code version stay one unit) and a new line with the representative rows' code versions per cohort and the number of mixed-version units (0) | R2 |
| `pilot_report.md` deployed-rows sentence | unchanged on this data (no `rollback_unverified` row) | R6 |
| first stops | unchanged on this data: every deployed row's outcome is resolved from a deploy.json or the row, so no first stop is `deploy outcome unknown`, and no legacy not-deployed row has a deploy.json | R5 |
| `risk/*.csv` | byte-identical | - |
| `risk_estimation.json` / `risk_report.md` | `label_source.independent_adjudication` (both cohorts), new `independent_adjudication_by_cohort`, the review limitation, the `inconclusive` text, the `diagnosis_agreement` reason, `inputs.labels_sha256_12`, `source_artifacts` (+ `docs/label_adjudication.csv`), timestamp. No estimate or metric changed | R3, R7, R4 |
| `validation_cost.json` / `.md` | `inputs.labels_sha256_12`, code hash in `source_artifacts`, timestamp. Markdown byte-identical | R4 |
| `evidence_snapshot.json` | 19 candidates without an evidence row: deploy state from artifacts or unknown (section 4); 3 runs' `plain_outcome`, `headline`, deployment/recovery stages; `runs[].deployments[].deployed` added (21 entries); new `*_source` fields on all 241 candidates; case-study provider sources; `metadata.data_sources` gains the exclusions, oracle report and labels hashes; the embedded risk/cost documents as above | R1, R10, R4 |

Downstream effect outside this package (not regenerated here, nothing written): `tools/reproduce_research.py`
(owned by another package) calls `analyse.first_stop(u, set())` without a runs directory. With R5 an unresolved
promotion is `deploy outcome unknown`, so on this evidence its `survived_not_stopped` would fall from scripted 17 to
13 and llm 5 to 2 (7 promoted units become `deploy outcome unknown`). Passing
`deploy_outcome=analyse.deploy_record(u, runs_dir)["outcome"]` restores 17 and 5 with evidence for every promotion
(computed by `.../p01/analysis/fixup/repro_first_stop.py`).

## 8. Final regeneration after the cross-package integration review (2026-11-19, final merged tree)

Same inputs (evidence sha256 `bcdbcb2b3552`, 222 rows) and the same four commands as above, run from the merged
working tree after the integrator's last fixes. Outputs are kept outside the repository in
`%USERPROFILE%\AutoImmune_private_backups\p01_derived_final\`; the previous set is kept beside it as
`p01_derived_before_integration_fixes\`. Nothing under `results/` or `frontend/public/data/` was written.

| Output | Difference against the previous regeneration | Cause |
|---|---|---|
| all 14 `results/*.csv`, `pilot_report.md` | **byte-identical** | `analyse.py` did not change |
| `risk/risk_dataset.csv`, `risk_predictions.csv`, `risk_metrics.csv`, `risk_report.md` | **byte-identical** | model features and estimates did not change |
| `risk/risk_estimation.json` | `candidates[].inputs.new_findings_count` is `null` instead of `0` for 63 of 99 candidates (V3 produced no findings list: not run, error or timeout); new `candidates[].feature_imputed` list (63 non-empty, 36 empty); timestamp; one source-code hash | integration review EVIDENCE-CONTRACT-1: unknown is not reported as 0. The model still imputes 0 for these inputs (stated per candidate) |
| `cost/validation_cost.json` | timestamp only | - |
| `cost/validation_cost.md` | **byte-identical** | - |
| `evidence_snapshot.json` (sha256 `a71a374babba`) | the embedded risk document as above, the two embedded hashes of the risk and cost files, timestamps | - |
| `docs_research/final_results.csv`, `policy_comparison.csv`, `fault_level_results.csv` | regenerated with `reproduce-research-v2` after the fix for FAIL-OPEN-1: the population is `analyse.research_units` (99 units: 47 hand-built, 52 AI-written) and the deploy outcome is resolved from the run artifacts. Every fault/cohort row sums to its unit count. Hand-built: V1 9, V2 9, V3 8, escalated 3, rollback 1, not stopped 17, deploy outcome unknown 0, ever rolled back 3. AI-written: V0 30, V1 15, escalated 2, not stopped 5, deploy outcome unknown 0 | these agree with `first_stop.csv` of `analyse-v2` |

The two sensitivity variants (section 5) were not recomputed: they depend only on `analyse.py`, on
`validation_cost.py` and on the risk CSVs, none of which changed.

The frontend was checked against this final snapshot from a scratch copy of the build (the repository's
`frontend/public/data/evidence_snapshot.json` was not touched): 84 component tests pass, 11 browser regression
checks pass, all 7 routes load with no console or page error, and the Risk Estimation page shows
"unknown (not scanned)" for an unrecorded findings count.
