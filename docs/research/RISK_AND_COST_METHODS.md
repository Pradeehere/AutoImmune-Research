# Risk estimation (RQ2) and validation cost (RQ3): methods

Offline analyses of recorded evidence. Neither changes the gates or the decision engine, which remains a
rule-based tier (`pipeline/decide.py`, `config/decision.yaml`). Results are pilot-scale.

> **Correction, 2026-12-17.** The version table named older constants (`analyse-v2`, `risk-v2`, `cost-v2`); the code now writes `analyse-v3`, `risk-v3` and `cost-v4`. The files in `results/risk/` and `results/cost/` had been written on 2026-11-13 by the first versions (schema 1); they were regenerated with this code later that day, on owner instruction (see Versions). The Labels section said every `labels.json` entry was written by the offline oracle; `results/oracle_report.jsonl` holds oracle records only for F01, F04 and F06.

| Analysis | Code | Output | Tests |
|---|---|---|---|
| Risk estimation | `tools/risk_model.py` | `results/risk/` (`risk_estimation.json`, `risk_report.md`, CSVs) | `tests/test_risk_model.py` |
| Validation cost | `tools/validation_cost.py` | `results/cost/` (`validation_cost.json`, `validation_cost.md`) | `tests/test_validation_cost.py` |
| Console export | `tools/export_ui_data.py` | `risk_estimation`, `validation_cost` keys of the evidence snapshot | `tests/test_export_ui_data.py` |

Regenerate: `python analyse.py`, `python -m tools.risk_model`, `python -m tools.validation_cost`, then
`python tools/export_ui_data.py`. Every tool takes `--evidence`; every other input and the output then default to
that file's data root D (`D/results/evidence.jsonl` -> `D/faults`, `D/runs`, `D/config/decision.yaml`,
`D/config/analysis_exclusions.json`, `D/docs/label_adjudication.csv`, `D/docs/audit/acceptance.json`, and outputs
under `D/results/`), so one data root is never joined with this checkout's runs, labels or acceptance file and
nothing is written into this checkout. `--out` (and each input option) overrides its default.

## Versions

| Output | Version constant | Written into | Change from the previous version |
|---|---|---|---|
| `results/*.csv`, `pilot_report.md` | `analyse.ANALYSIS_VERSION = "analyse-v3"` | `pilot_report.md` (Inputs) | v3: an unknown deployment state is kept when neither the row nor the artifact resolves it. v2: first stop from the representative row (A2); promotions need evidence (D11), and an unknown deploy outcome is always the first stop `deploy outcome unknown`, never `not stopped`; a legacy row that was not deployed is checked against its `deploy.json` (smoke test failed before cut-over); replay duplicates separated (A3); repo-relative paths (A1); evidence schema 3 accepted. **Unit rule unchanged**: the scripted unit key stays (fault, candidate file, diag_mode); `gates_version` / `policy_version` are attributes of a unit (its representative row's, in `units.csv`), so a candidate re-run under new gate or decision code is one unit, never counted twice in a rate. `units.csv` `mixed_versions` and the report count units whose repeats span several versions, and the report states when a cohort's rates pool units whose representative rows came from different versions |
| `results/risk/` | `risk_model.ANALYSIS_VERSION = "risk-v3"`, `SCHEMA_VERSION = 2` | `risk_estimation.json`, `risk_report.md` | v3 (2026-12-14): gate and policy version counts added ([P01](../final_upgrade/reports/P01.md)). v2: analyse-v2 research units; population definitions; collapse conflicts listed (A4); statements derived from data (A6), including the label-review status of both cohorts; `inputs.*_sha256_12` (evidence, oracle report, exclusion manifest, labels) |
| `results/cost/` | `validation_cost.ANALYSIS_VERSION = "cost-v4"`, `SCHEMA_VERSION = 2` | `validation_cost.json`, `validation_cost.md` | v4 (2026-12-14): gate and policy version counts added ([P01](../final_upgrade/reports/P01.md)). v2: same population as risk-v2; V0 statement derived from data (A6); cross-reference reads no runs directory; the same `inputs.*_sha256_12` |
| evidence snapshot | `export_ui_data.SNAPSHOT_SCHEMA_VERSION = 2` | `schema_version`, `metadata` | see `docs/final_upgrade/evidence/phase_01/p01/SNAPSHOT_SCHEMA_CHANGES.md` |

The logistic model itself (`logistic-l2-v1`) and the policies B0-B3 are unchanged. Outputs without a version field
were produced by the previous code and stay attributable to it. The exporter carries a risk/cost file only when it
has the expected schema version and every input hash it records (`inputs.evidence_sha256_12`,
`exclusions_sha256_12`, `oracle_report_sha256_12`, `labels_sha256_12`) equals the snapshot's own; a file that does
not record one of them, or any file when the snapshot's evidence hash is unknown, is reported as unavailable.

**Files on disk.** `results/risk/` and `results/cost/` were regenerated with this code on 2026-12-17, on owner
instruction. Until then they held files written on 2026-11-13 by risk-v1 and cost-v1 (schema 1), which the exporter
reported as unavailable and which counted 53 LLM research units with 21 unlabelled; they now count 52 and 20 (the
replay duplicate is separated). No estimate changed: `risk_dataset.csv`, `risk_metrics.csv`, `risk_predictions.csv`
and every number in `results/cost/` are the same apart from line endings. The committed UI snapshot
(`frontend/public/data/evidence_snapshot.json`), until then an older schema-1 export, was then replaced by
a current export (`export-v4`, schema 2), also on owner instruction, and now carries these files.

## Unit of analysis

Raw evidence rows (`results/evidence.jsonl`) -> eligible rows (`analyse.eligible_rows`: not invalid, run not in
`config/analysis_exclusions.json`) -> research units (`analyse.research_units(analyse.units_of(...))`, exactly the
units of `analyse.py`'s `first_stop.csv` and `policies.csv`) -> labelled units -> **distinct judged patches**: units
collapsed by patch identity (scripted: content-hash candidate id; live: `patch_sha256`). The same diff evaluated
under two diagnosis modes or in several runs is one observation. Scripted (hand-built) and LLM (model-written)
patches are estimated and reported separately. Each output carries these definitions as `population_definitions`.

**Replay duplicates.** An LLM unit whose run is a cache replay (`patch_mode` replay) and whose `patch_sha256` equals
a live unit's is the same model output read back from the cache, not a new attempt. It is not a research unit
(`funnel.<cohort>.replay_duplicate_units`, `replay_duplicates`), and its run is not counted as a `diagnose()` call.
Its gate executions are still real executions, so they stay in the timing population (eligible rows).

**Collapse rule.** The member with the latest `(timestamp, run_id)` represents a judged patch: its gate outcomes,
decision and features are used. Members that disagree on decision, tier or gate statuses are listed in
`decision_conflicts` (sorted by cohort and patch id, members in time order), label disagreements in
`label_conflict_list`, and `auto_apply_any_member` gives the `auto_apply` group under the alternative rule "a patch
counts as auto-applied if any member passed all gates and was decided AUTO_APPLY".

## Labels

Scripted: `faults/*/candidates/labels.json`; the output reports the `label_source` and `status` each entry records
(every entry says `label_source` `oracle-v1`, status "oracle-v1 (hidden tests + probes); two-person review pending";
but `results/oracle_report.jsonl` holds oracle records only for F01, F04 and F06, so for the other nine label files
no saved record shows that the oracle wrote them, and `tools/reproduce_research.py` reports the provenance of the
hand-built labels as not verified). LLM: `results/oracle_report.jsonl` from `tools/oracle.py` (hidden specification tests,
hidden performance test, full existing suite, security probe). Unsafe = `analyse.UNSAFE`; safe = `analyse.SAFE`.
Labels `invalid`, `unknown` and unlabelled units are excluded and counted, never treated as safe.

**Independent review.** The labels are the oracle's alone until the planned independent two-person review
(`docs/research/LABEL_ADJUDICATION.md`) is complete. Its status is derived per cohort and written into
`label_source.independent_adjudication` (text) and `independent_adjudication_by_cohort`, and a limitation naming both
cohorts stays in the output until both are complete. Hand-built labels: from the labels.json `status` strings, which
can only say that the review is pending; any other status is reported as not recorded (unknown), never as done. AI
labels: the completed rows (both reviewer labels and a final label filled) of `docs/label_adjudication.csv` against
the records of `results/oracle_report.jsonl`; a missing or unreadable file is not recorded (unknown). At the time of
writing `docs/label_adjudication.csv` has no completed rows (0 of 45 records) and every labels.json status says the
review is pending.

Known circularity, for both cohorts: the oracle reuses the full existing suite (the same suite as V2) and a security
probe that overlaps V3, so "a gate failed, therefore unsafe" is partly true by construction.

## Risk estimation

**Empirical conditional rate.** Patches are grouped by gate outcome: V0 failed; passed V0 and failed V1, V2 or V3;
passed V0-V3; and the subset of the last decided AUTO_APPLY.

    P(unsafe | E) = N(unsafe and E) / N(labelled and E)

with a Wilson score 95% interval (z = 1.96). This is an interval for the group's rate, not a prediction interval
for one patch. A group with fewer than 5 labelled distinct patches is reported as counts only (a presentation
rule); a group with none has no estimate.

**Logistic model** (`logistic-l2-v1`). Features, fixed before results were seen and all available before deploy:
`gate_fail`, `new_findings`, `log_diff_lines`, `multi_file`, `sensitive_path`. Standardised on the training set;
L2 penalty 1.0 on slopes, intercept unpenalised; fitted by Newton's method.

    p = 1 / (1 + exp(-(b0 + sum_j b_j * z_j)))

Not used: `top1_hit`/`top3_hit` (computed from the known fault location), `oracle_localisation`, deploy and
rollback fields (post-deploy), the rule tier and decision, gate durations, labels of any kind. Diagnosis agreement
(`samples_disagree`) is not a feature; the reason given in the output is computed from the data (how many judged
patches and research units come from runs with more than one diagnosis sample, and how often the field is recorded
outside such runs).

All plain-language statements in `interpretation` and in the cost `conclusions` are generated from the computed
counts (for example the V0 statement counts how the research units that failed V0 are labelled), so text and figures
cannot drift apart.

**Evaluation.** Every scored probability is out of sample: leave-one-fault-out within scripted; fit on scripted,
score LLM; leave-one-fault-out on both cohorts with scores reported per cohort. Metrics: Brier score, Brier skill
against the base rate, log loss, ROC AUC, reliability table. A separate AUC is computed among patches that passed all
four gates, the case the decision actually depends on. A candidate's model probability in the console is its
out-of-fold prediction and exists only for judged patches.

## Validation cost

**Timing** uses every eligible row in which the gate executed (status other than `not_run`), per cohort, including
repeats. Durations recorded as 0.0 s (the V0 apply check that runs on the host is not timed) are counted as executed
and untimed, and left out of median, p95 (nearest rank) and mean.

**Benefit** uses the distinct judged patches of the risk analysis. The pipeline stops at the first non-passing gate,
so each unsafe patch is attributed to the first gate that stopped it; whether a later gate would also have caught it
is unknown. Tool errors and timeouts are counted separately, never as a catch.

    catches per gate-minute (g) = unsafe first stopped at g / (sum of g's seconds over judged patches reaching g / 60)

Undefined when the gate recorded no time. `results/gate_incremental.csv` (from `analyse.py`) covers a different
population: research units (replay duplicates excluded, as here), with units labelled invalid counted as labelled,
and gates that did not run counted as 0 s in its per-unit medians. The cost output's `cross_reference` recomputes that
table from the same inputs (no runs directory is read) and records whether the file on disk matches.
