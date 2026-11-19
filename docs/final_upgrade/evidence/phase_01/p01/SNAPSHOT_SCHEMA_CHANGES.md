# Evidence snapshot: schema 1 -> 2 (P01, work package "analysis")

Producer: `tools/export_ui_data.py` (`SNAPSHOT_SCHEMA_VERSION = 2`, `EXPORT_VERSION = "export-v2"`).
Consumer: the frontend package (`frontend/src/types/evidence.ts` and the pages that read the snapshot).
Schema 1 is every snapshot without a `schema_version` field (exported up to 2026-11-13).

Rule for this change: a field the UI reads is kept unless its value was false; a false value is corrected in place;
a field that pooled cohorts is replaced by a cohort-separated field (a pooled copy is kept only where the UI reads it,
under an explicit `_pooled` name plus a deprecated alias). Nothing that was not recorded is shown as a value: it is
`null` or the string `"unknown"`.

## How the snapshot is now produced

| Aspect | Schema 1 | Schema 2 |
|---|---|---|
| Tables (policies, deployments, first stops, ...) | parsed from `results/*.csv` on disk, which could be stale | computed in memory by `analyse.analyse()` (`analyse-v2`) from the same evidence file at export time (A5) |
| `risk_estimation`, `validation_cost` | copied if `schema_version == 1` | copied only if `schema_version == 2` **and** every input hash the file records under `data.inputs` (`evidence_sha256_12`, `exclusions_sha256_12`, `oracle_report_sha256_12`, `labels_sha256_12`) equals the snapshot's own (`metadata.data_sources`). A file that does not record one of them, or any file when the snapshot has no evidence hash (no evidence file), is `{available: false, reason}` (A5, review R4: fail-closed) |
| Output files | `--out` **and** `results/evidence_snapshot.json`, always | only `--out` when given; without `--out` the two default targets as before (W1), under the data root |
| Data root | always this checkout | `--evidence --runs --faults --results --oracle --exclusions --acceptance`; every option left out defaults to the data root D of `--evidence` (`D/runs`, `D/faults`, `D/results`, `D/docs/audit/acceptance.json`, and without `--out` `D/frontend/public/data/` + `D/results/`), so two data roots are never joined by accident (review R8). Without `--evidence`, D is this checkout, i.e. the old default |
| Line endings | platform default | LF; JSON ends with a newline |

## Top level

| Field | Change | UI impact |
|---|---|---|
| `schema_version` | **new**, `2` | none |
| `gate_stats` | **removed** (pooled scripted + LLM units, X3) | not read by any page (only declared in `types/evidence.ts`); drop it from the type |
| `gate_stats_by_cohort` | **new**: `{scripted: {V0..V3: stats}, llm: {...}}`, same per-gate shape as the old `gate_stats` | use instead of `gate_stats` |
| `first_stop_by_cohort` | **new**: `{scripted: {stop: count}, llm: {stop: count}}` over research units (replay duplicates excluded) | Overview, Landing and ResearchResults should switch to it |
| `first_stop_distribution_pooled` | **new**: the pooled counts, explicitly named | only if a pooled figure is wanted at all |
| `first_stop_distribution` | **deprecated alias** of `first_stop_distribution_pooled`, kept because Overview.tsx, PipelineFeatures.tsx and ResearchResults.tsx read it. Values change: computed from each unit's representative row (A2) and without the replay duplicate (A3); with the current evidence `not stopped` 20 -> 22, `rollback` 3 -> 1, `V0` 31 -> 30 | the pages' hard-coded fallbacks (`?? 20`, `?? 3`, `?? 31`, ...) are stale numbers and should be removed |
| `intervals` | **new**: rows of analyse.py `intervals.csv` (fault-cluster bootstrap) | none |
| `case_studies` | **rebuilt** (X2), see below | ResearchResults renders `research_takeaway`, which no longer exists |
| `research_questions` | `summary` now computed from the tables; new `source` per question; no significance wording (X7b) | not rendered |
| `policies`, `gate_incremental`, `unsafe_first_stop`, `deployments`, `rollbacks`, `approvals`, `llm_diagnosis`, `llm_patch_utility`, `run_ledger` | same row shape (list of string dicts) plus new columns: `first_stop`/`unsafe_first_stop` + `ever_rolled_back`, `deploy_outcome`; `deployments` + `outcome_source`, `promotion_verified`, `rollback_verified`, `superseded`; `rollbacks` + `rollback_verified`; `approvals` + `approval_answer`. `deployments.outcome` is `promoted` only with evidence of a promotion, otherwise the recorded outcome or `unknown` (D11) | none for existing columns |

## `metadata`

| Field | Change |
|---|---|
| `snapshot_schema_version`, `export_version`, `analysis_version` | **new** (`2`, `export-v2`, `analyse-v2`) |
| `data_sources` | **new**: evidence / runs / faults / results / oracle report / exclusion manifest / acceptance paths relative to the data root, plus the input hashes `evidence_sha256_12`, `exclusions_sha256_12`, `oracle_report_sha256_12`, `labels_sha256_12` (null when the file is absent) that research extensions are verified against |
| `replay_duplicate_units_count` | **new** |
| `deprecated_fields` | **new**: names the deprecated alias(es) and what replaces them |
| `analyse_check` | now computed in process against `--results` on the same inputs: `{exit_code, status: PASS / STALE / NOT_CHECKED, stale_files, checked_dir, message}`; was a subprocess `analyse.py --check` against this checkout regardless of the data exported |
| `acceptance_as_of` | `"unknown"` when `docs/audit/acceptance.json` or its `as_of` is missing; was the invented fallback `"2026-11-08"` (X7c). TopNav.tsx also has a `'2026-11-08'` fallback that should go |
| `git.dirty` | `null` (unknown) when git fails; was `false` (X7d). `git.head` / `git.branch` stay `"unknown"`; `git.error` added on failure |
| `total_units`, `llm_units_count` | research units only (replay duplicate excluded: 100 -> 99, 53 -> 52 on the current evidence) |
| `provenance_note` | reworded to say what is actually guaranteed |

## `runs[]`

| Field | Change |
|---|---|
| `fault_name` | from `faults/<id>/fault.json`: `title` or `name` if present, else `"<id> <category>"`; the seven hand-typed names (four of them wrong: F02, F05, F07, F08) are gone (X1). `"unknown"` when the run names no fault |
| `fault_description` | from fault.json; `null` when absent (was `""`) |
| `fault_source` | **new**: path of the fault.json used |
| `outcome` | from the run's artifacts (X4): run.json `outcome` (other than `running`); else `"error"` if error.json exists; else `"interrupted"` for a run.json left at `running`; `"healthy_watch"` for a healthy-watch run; otherwise `"unknown"`. The invented `"finished"` and `"deployed"` fallbacks are gone (7 errored runs were shown as finished) |
| `outcome_detail`, `outcome_source` | **new**: e.g. `error at step 4 (ProviderError)` / `error.json` |
| `plain_outcome` | derived from per-candidate deploy outcomes (X5, X7a): `Promoted`, `Rolled back`, `Deployed: 2 promoted, 1 rolled back`, `Deployed: 1 unknown` (deployed, outcome not recorded), ...; a run that deployed nothing is never "Auto-applied" (now `AUTO_APPLY decided, not deployed (gates-only run)`); a run whose candidates' deployment is not recorded either way says so (`AUTO_APPLY decided, deployment not recorded (unknown)`, `Gates evaluated, deployment not recorded (unknown)`), never "not deployed"; `Smoke test failed before cut-over (not deployed)`; `No candidates` for runs without candidate directories |
| `headline` | `"<fault_name>, <plain_outcome>"` with the new values |
| `deployments` | **new**: one entry per candidate that was deployed (`deployed` true, also when its outcome is unknown) or has a deploy.json / rollback.json, chronological by `swap_started_at`: `{candidate_id, deploy_outcome, deployed, deploy_outcome_source, swap_started_at, deploy, rollback}` (X7a, review R1) |
| `deploy_artifact`, `rollback_artifact` | kept (PipelineExplorer reads them) but now the **same** candidate's pair: the chronologically last deployment of the run. Schema 1 combined the last candidate's deploy with another candidate's rollback by name order |
| `deploy_artifact_candidate_id` | **new**: whose pair the two fields above are |
| `timeline_stages` | `validation` is `pass` only if some candidate passed all four gates, `fail` if gates ran but none passed all, else `not_run` (X6; 6 runs change pass -> fail); `approval` is `pass` only with an `approve` answer (or a legacy row that was then deployed), `fail` for reject/no answer, else `unknown`; `deployment`/`recovery` list every deployment entry; `deployment` is `pass` if a candidate cut over, `fail` if the only attempts failed their smoke test, `unknown` if nothing is recorded either way for a candidate that could have been deployed (review R1), else `not_run`; `recovery` is `fail` if any candidate rolled back, `pass` if all were promoted and no deployment is unknown, `not_run` if nothing cut over, else `unknown`; `evidence` checks the run's own directory |
| `artifact_errors` | **new**: run artifacts that exist but cannot be parsed |

## `candidates[]` (also inside `runs[].candidates`)

| Field | Change |
|---|---|
| `deploy_outcome`, `deploy_outcome_source` | **new**: analyse.deploy_record (schema-3 `deploy_outcome`; legacy: rolled_back=True from the row, promotion only from deploy.json, a not-deployed row checked against its deploy.json for `smoke_failed`); for a candidate without an evidence row: its deploy.json, else `run.json` `gates_only` (`not_deployed`), else `decision.json` REJECT (`not_deployed`: REJECT is never deployed), else `unknown` |
| `outcome` | same value as `deploy_outcome` (was deploy.json outcome or the deployments.csv string, else null). Overview.tsx shows it with `_` replaced by a space |
| `deployed`, `rolled_back` | **tri-state** (review R1): `true` / `false` / `null` = unknown, never `false` for missing. `deployed` is true after cut-over, false before it (not deployed, awaiting review, rejected, smoke test failed), and for an unknown outcome what the evidence row (`deployed`) and a readable deploy.json say when they agree, else null. `rolled_back` (health-window rollback) is true for `rolled_back` / `rollback_unverified`, false for a promotion or anything not deployed, null otherwise (unknown outcome, invalid window, deploy error). Schema 2 drafts gave `false` for a deployed candidate whose outcome was unknown |
| `model_source`, `patch_mode_source`, `gates_source`, `decision_source` | **new**: the artifact each value was read from (`runs/<run>/run.json`, the evidence file, `runs/<run>/diagnosis.json`, `runs/<run>/<cand>/gates.json` / `decision.json`), or null |
| `passed_all_gates` | computed from the four gate statuses; `null` if unknown (was `false` when gates.json lacked the field) |
| `first_stop` | computed from this candidate's own evidence row (was set only for the analyse.py representative row and null elsewhere); `first_stop_note` **new** |
| `offline_oracle_label` | `null` when unlabelled (was `""`); scripted from labels.json, LLM from oracle_report.jsonl |
| `offline_oracle_label_source` | **new**: path the label came from |
| `offline_oracle_note` | the "Independent offline ground truth evaluation ..." note only for labelled candidates; unlabelled ones say `No offline oracle label recorded for this candidate (unknown).` (X7e; 21 candidates) |
| `candidate_kind`, `approval_answer`, `in_evidence` | **new** |
| `approval_source` | `null` instead of `""` when none |

## `case_studies[]` (X2)

Schema 1 had four hand-written case studies with invented details (a `name != null` check that is not in the diff,
"database state" in an app without a database, `OrderService.java:28` instead of line 42, a "connection pool"
that the diff does not touch) and authored takeaways. Schema 2 selects one candidate per rule, in run start order,
skipping excluded runs, and copies every field from an artifact:

| Rule id | Selection rule |
|---|---|
| `llm-auto-applied-unsafe` | cohort llm; V0-V3 pass; AUTO_APPLY; deploy outcome promoted; oracle label unsafe |
| `llm-auto-applied-correct` | cohort llm; V0-V3 pass; AUTO_APPLY; deploy outcome promoted; oracle label correct |
| `health-window-rollback` | deploy outcome rolled back, with rollback.json |
| `escalated-human-approved` | ESCALATE; approval_source human_cli; deploy outcome promoted |

Fields: `id`, `title` (the rule's name), `subtitle` (fault name and run), `selection_rule`, `run_id`, `candidate_id`,
`fault_id`, `fault_description`, `provider` (model, or `scripted (<candidate_kind>)`; `sources.provider` names the
artifact the value was read from: run.json provenance, the evidence row or diagnosis.json), `gates_result` (gates.json),
`decision_result` (decision.json: decision, tier, first reason), `approval`, `health_result` (deploy outcome; rollback
seconds and reason from rollback.json), `oracle_ground_truth`, `what_happened` (the fields above joined into a
sentence, nothing added), and **new** `sources` (`field -> path` relative to the data root). **Removed:**
`research_takeaway` (an authored claim). A rule with no matching candidate yields no case study.

## Frontend follow-ups (not done here)

1. Read `first_stop_by_cohort` and `gate_stats_by_cohort`; stop using `first_stop_distribution` and its hard-coded fallbacks.
2. Drop `research_takeaway` from `CaseStudy` and from ResearchResults.tsx; optionally show `sources` and `selection_rule`.
3. Drop the `'2026-11-08'` fallback for `acceptance_as_of` in TopNav.tsx; show `unknown`.
4. Show `outcome` values `error`, `interrupted`, `unknown`, `healthy_watch` (the value `finished` no longer occurs).
5. Use `runs[].deployments` for multi-candidate (deploy-each) runs instead of the single run-level pair.
6. Handle `timeline_stages[].status == "unknown"`.
7. Handle `candidates[].deployed` / `rolled_back` being `null` (unknown). PatchInspector.tsx returns `'Promoted'` for
   any deployed candidate; it must use `deploy_outcome` (a deployed candidate can be `unknown`, `invalid_window`, ...).
8. RiskEstimation.tsx renders `label_source.independent_adjudication` (still a string, now covering both cohorts);
   `independent_adjudication_by_cohort` holds the structured status.
