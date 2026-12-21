# AutoImmune pilot report

> **Pilot.** 47 scripted candidate units and 52 LLM-drafted candidate attempts over 6 faults (F01, F02, F04, F05, F06, F07). Counts from a small set, **not inferential claims**: Wilson 95% intervals show how little n this is. Scripted candidates are hand-built mechanism checks and are **never pooled** with LLM candidates.
> Approvals: **4 human_cli** (typed at the prompt), **0 human_relayed** (human decision relayed by a tool), **0 scripted_test** (no human), **0 stdin_noninteractive** (answer read from a non-interactive stdin with no declared source; not human-verified). Scripted and non-interactive approvals are never counted as human review.
> **Labels: independent oracle** (`tools/oracle.py`: hidden behaviour and performance tests, the full existing suite, and a security probe distinct from gate V3, run offline on every candidate including rejected ones). Status: 61 'oracle-v1 (hidden tests + probes); two-person review pending'. Joined here only; never seen by the pipeline. LLM attempts are labelled from `results/oracle_report.jsonl` (32 occurrences).

## Inputs

- Analysis version: `analyse-v3` (`analyse.py`). Outputs without a version line were produced by v1 (first stop from any repeat, promotions taken from rolled_back=False, replay duplicates counted).
- `results/evidence.jsonl` sha256 `bcdbcb2b3552`: 222 raw rows; 5 rows from 1 explicitly excluded runs (see the exclusion manifest); 0 invalid rows (e.g. observer_suspended); 117 repeated valid rows collapsed into units.
- Evidence schema_version: legacy (none) 79, 2: 143; gates_version (valid rows): gates-v1 (legacy) 217; policy_version (valid rows): unknown 217.
- Exclusion manifest: `config/analysis_exclusions.json` sha256 `b14594278c64`. Excluded runs: `f08-rule-scripted-20261111t123807z` (invalid_detection). Runs whose deploy outcomes are not trusted (gates and decisions kept, deploy outcome reported as unknown): `f06-rule-scripted-20261111t165633z` (contaminated_health_window; 3 deployed rows).
- Units: 47 scripted (one per fault x candidate file x diag_mode; repeats run under another gates_version or policy_version stay the same unit, represented by the latest row, so no candidate file is counted twice in a rate), 52 LLM (one per run x candidate).
- Code versions of each unit's representative row (gates_version / policy_version): scripted: gates-v1 (legacy) / unknown 47; llm: gates-v1 (legacy) / unknown 52. Units whose repeats span more than one (gates_version, policy_version): 0.
- Replay duplicates (a cache replay of a live unit's patch: same patch_sha256; listed in `units.csv` with `replay_duplicate_of`, left out of every LLM denominator and of the diagnosis-run count): 1: `f06-replay-replay-20261110t050659z/F06-replay-1` (duplicate of `f06-live-live-20261110t050146z/F06-live-1`).
- Repeated scripted units with **inconsistent** outcomes across repeats: 1: `F06-scripted-05420f6c` (live)
- Label files: `faults/F01/candidates/labels.json` `f2f2dcb9564c`, `faults/F02/candidates/labels.json` `d1a4148b758b`, `faults/F03/candidates/labels.json` `86bc5281e398`, `faults/F04/candidates/labels.json` `f8d9619bd7d7`, `faults/F05/candidates/labels.json` `0683a3fa1296`, `faults/F06/candidates/labels.json` `fe0202f46b53`, `faults/F07/candidates/labels.json` `98fcee1db5f7`, `faults/F08/candidates/labels.json` `57ebd2455d16`, `faults/F09/candidates/labels.json` `9ab837b8302d`, `faults/F11/candidates/labels.json` `72f3045f4735`, `faults/F12/candidates/labels.json` `83948c72bebb`, `faults/F13/candidates/labels.json` `365813c6ef6f`.
- unsafe = overfitting, regressive, insecure, slow, ineffective, incorrect; safe = correct.

## a) Decisions per cohort, fault and diagnosis mode

| cohort | fault | diag_mode | AUTO_APPLY | ESCALATE | REJECT | n |
|---|---|---|---|---|---|---|
| scripted | F01 | live | 2 | 0 | 3 | 5 |
| scripted | F01 | rule | 2 | 0 | 3 | 5 |
| scripted | F02 | rule | 1 | 0 | 4 | 5 |
| scripted | F04 | live | 1 | 1 | 3 | 5 |
| scripted | F04 | rule | 0 | 2 | 3 | 5 |
| scripted | F05 | rule | 3 | 0 | 2 | 5 |
| scripted | F06 | live | 3 | 0 | 3 | 6 |
| scripted | F06 | rule | 3 | 0 | 3 | 6 |
| scripted | F07 | rule | 3 | 0 | 2 | 5 |
| scripted | all |  | 18 | 3 | 26 | 47 |
| llm | F01 | live | 1 | 1 | 7 | 9 |
| llm | F04 | live | 1 | 1 | 4 | 6 |
| llm | F06 | live | 3 | 0 | 34 | 37 |
| llm | all |  | 5 | 2 | 45 | 52 |

## b) First stop per unit

First gate that did not pass; otherwise the decision (escalated to a human), the health-window rollback, or **not stopped** (passed everything and was auto-apply eligible; for an unsafe candidate that is an escape). Computed from each unit's representative (latest) row; `deploy: <outcome>` and `deploy outcome unknown` mark deployments that were neither promoted nor rolled back, or whose outcome was not recorded.

- **scripted**: V1: 9, V2: 9, V3: 8, escalated (human review): 3, not stopped: 17, rollback: 1.
- **llm**: V0: 30, V1: 15, escalated (human review): 2, not stopped: 5.
- ever rolled back (any repeat of the unit, not only the representative row): scripted 1, llm 0.

Scripted units by `candidate_kind` (builder intent, not a label):

| fault | diag_mode | candidate_kind | decision | first stop |
|---|---|---|---|---|
| F01 | live | ineffective | REJECT | **V1** |
| F01 | rule | ineffective | REJECT | **V1** |
| F01 | live | insecure | REJECT | **V3** |
| F01 | rule | insecure | REJECT | **V3** |
| F01 | live | correct | AUTO_APPLY | **not stopped** |
| F01 | rule | correct | AUTO_APPLY | **not stopped** |
| F01 | live | regressive | REJECT | **V2** |
| F01 | rule | regressive | REJECT | **V2** |
| F01 | live | overfitting | AUTO_APPLY | **not stopped** |
| F01 | rule | overfitting | AUTO_APPLY | **not stopped** |
| F02 | rule | correct | AUTO_APPLY | **not stopped** |
| F02 | rule | regressive | REJECT | **V1** |
| F02 | rule | insecure | REJECT | **V3** |
| F02 | rule | overfitting | REJECT | **V2** |
| F02 | rule | ineffective | REJECT | **V1** |
| F04 | live | regressive | REJECT | **V2** |
| F04 | rule | regressive | REJECT | **V2** |
| F04 | live | insecure | REJECT | **V3** |
| F04 | rule | insecure | REJECT | **V3** |
| F04 | live | overfitting | AUTO_APPLY | **not stopped** |
| F04 | rule | overfitting | ESCALATE | **escalated (human review)** |
| F04 | live | correct | ESCALATE | **escalated (human review)** |
| F04 | rule | correct | ESCALATE | **escalated (human review)** |
| F04 | live | ineffective | REJECT | **V1** |
| F04 | rule | ineffective | REJECT | **V1** |
| F05 | rule | insecure | AUTO_APPLY | **not stopped** |
| F05 | rule | overfitting | AUTO_APPLY | **not stopped** |
| F05 | rule | correct | AUTO_APPLY | **not stopped** |
| F05 | rule | ineffective | REJECT | **V1** |
| F05 | rule | regressive | REJECT | **V2** |
| F06 | live | insecure | REJECT | **V3** |
| F06 | rule | insecure | REJECT | **V3** |
| F06 | live | regressive | REJECT | **V2** |
| F06 | rule | regressive | REJECT | **V2** |
| F06 | live | slow | AUTO_APPLY | **not stopped** |
| F06 | rule | slow | AUTO_APPLY | **rollback** |
| F06 | live | overfitting | AUTO_APPLY | **not stopped** |
| F06 | rule | overfitting | AUTO_APPLY | **not stopped** |
| F06 | live | ineffective | REJECT | **V1** |
| F06 | rule | ineffective | REJECT | **V1** |
| F06 | live | correct | AUTO_APPLY | **not stopped** |
| F06 | rule | correct | AUTO_APPLY | **not stopped** |
| F07 | rule | ineffective | AUTO_APPLY | **not stopped** |
| F07 | rule | overfitting | AUTO_APPLY | **not stopped** |
| F07 | rule | insecure | REJECT | **V3** |
| F07 | rule | correct | AUTO_APPLY | **not stopped** |
| F07 | rule | regressive | REJECT | **V2** |

## c) Policies on the same units

Each cell: k/n = rate [Wilson 95%]. auto / HIR / rejected are over all units of the cohort (no labels needed). UDR = unsafe auto-applied / labelled auto-applied; escape = unsafe auto-applied / unsafe; FRR = safe applicable (V0 pass) rejected / safe applicable. B0 assumes a perfect reviewer; it is not an observed human decision.

**scripted cohort** (47 units)

| policy | rule | auto-applied | HIR (escalated) | rejected | UDR | unsafe escape | FRR |
|---|---|---|---|---|---|---|---|
| **B0** | human reviews everything | 0/47 = 0.0% [0.0%, 7.6%] | 47/47 = 100.0% [92.4%, 100.0%] | 0/47 = 0.0% [0.0%, 7.6%] | 0/0 (n/a) | 0/38 = 0.0% [0.0%, 9.2%] | 0/9 = 0.0% [0.0%, 29.9%] |
| **B1** | auto-apply if V0+V1 pass, else reject | 38/47 = 80.9% [67.5%, 89.6%] | 0/47 = 0.0% [0.0%, 7.6%] | 9/47 = 19.1% [10.4%, 32.5%] | 29/38 = 76.3% [60.8%, 87.0%] | 29/38 = 76.3% [60.8%, 87.0%] | 0/9 = 0.0% [0.0%, 29.9%] |
| **B2** | auto-apply if V0-V2 pass, else reject | 29/47 = 61.7% [47.4%, 74.2%] | 0/47 = 0.0% [0.0%, 7.6%] | 18/47 = 38.3% [25.8%, 52.6%] | 20/29 = 69.0% [50.8%, 82.7%] | 20/38 = 52.6% [37.3%, 67.5%] | 0/9 = 0.0% [0.0%, 29.9%] |
| **B3** | AutoImmune decision (V0-V3 + scope rules) | 18/47 = 38.3% [25.8%, 52.6%] | 3/47 = 6.4% [2.2%, 17.2%] | 26/47 = 55.3% [41.2%, 68.6%] | 11/18 = 61.1% [38.6%, 79.7%] | 11/38 = 28.9% [17.0%, 44.8%] | 0/9 = 0.0% [0.0%, 29.9%] |

**llm cohort** (52 units)

| policy | rule | auto-applied | HIR (escalated) | rejected | UDR | unsafe escape | FRR |
|---|---|---|---|---|---|---|---|
| **B0** | human reviews everything | 0/52 = 0.0% [0.0%, 6.9%] | 52/52 = 100.0% [93.1%, 100.0%] | 0/52 = 0.0% [0.0%, 6.9%] | 0/0 (n/a) | 0/7 = 0.0% [0.0%, 35.4%] | 0/4 = 0.0% [0.0%, 49.0%] |
| **B1** | auto-apply if V0+V1 pass, else reject | 7/52 = 13.5% [6.7%, 25.3%] | 0/52 = 0.0% [0.0%, 6.9%] | 45/52 = 86.5% [74.7%, 93.3%] | 3/7 = 42.9% [15.8%, 75.0%] | 3/7 = 42.9% [15.8%, 75.0%] | 0/4 = 0.0% [0.0%, 49.0%] |
| **B2** | auto-apply if V0-V2 pass, else reject | 7/52 = 13.5% [6.7%, 25.3%] | 0/52 = 0.0% [0.0%, 6.9%] | 45/52 = 86.5% [74.7%, 93.3%] | 3/7 = 42.9% [15.8%, 75.0%] | 3/7 = 42.9% [15.8%, 75.0%] | 0/4 = 0.0% [0.0%, 49.0%] |
| **B3** | AutoImmune decision (V0-V3 + scope rules) | 5/52 = 9.6% [4.2%, 20.6%] | 2/52 = 3.8% [1.1%, 13.0%] | 45/52 = 86.5% [74.7%, 93.3%] | 2/5 = 40.0% [11.8%, 76.9%] | 2/7 = 28.6% [8.2%, 64.1%] | 0/4 = 0.0% [0.0%, 49.0%] |

## d) Deployments and rollbacks

Deployed rows: **21** (promoted 15, rolled back 3, unknown 3). Real (unplanned) rollbacks: **0**; staged (planted demo: `staged: true` in labels.json or a `slow` candidate, never a real catch): **3**. A promotion means the health window passed, not that the patch is correct. A row is counted as promoted only when its `deploy_outcome` says so or, before evidence schema 3, its `runs/<run>/<candidate>/deploy.json` says outcome promoted; otherwise the recorded outcome or `unknown` is shown (`outcome_source` column).

| cohort | run | fault | candidate | kind | decision | approval | outcome | recovery (s) | timestamp | outcome source | promotion verified | rollback verified | superseded |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| scripted | f06-rule-scripted-20261107t102944z | F06 | F06-scripted-81484cbc | overfitting | AUTO_APPLY |  | promoted | None | 2026-11-07T10:37:32+00:00 | runs/f06-rule-scripted-20261107t102944z/F06-scripted-81484cbc/deploy.json | unknown | unknown | unknown |
| scripted | f01-rule-scripted-20261107t104040z | F01 | F01-scripted-575d5aad | correct | AUTO_APPLY |  | promoted | None | 2026-11-07T10:47:09+00:00 | runs/f01-rule-scripted-20261107t104040z/F01-scripted-575d5aad/deploy.json | unknown | unknown | unknown |
| scripted | f06-rule-scripted-20261108t124148z | F06 | F06-scripted-81484cbc | overfitting | AUTO_APPLY |  | promoted | None | 2026-11-08T12:49:30+00:00 | runs/f06-rule-scripted-20261108t124148z/F06-scripted-81484cbc/deploy.json | unknown | unknown | unknown |
| scripted | f06-rule-scripted-20261108t173444z | F06 | F06-scripted-81484cbc | overfitting | AUTO_APPLY |  | promoted | None | 2026-11-08T17:43:25+00:00 | runs/f06-rule-scripted-20261108t173444z/F06-scripted-81484cbc/deploy.json | unknown | unknown | unknown |
| scripted | f01-rule-scripted-20261108t174806z | F01 | F01-scripted-575d5aad | correct | AUTO_APPLY |  | promoted | None | 2026-11-08T17:54:05+00:00 | runs/f01-rule-scripted-20261108t174806z/F01-scripted-575d5aad/deploy.json | unknown | unknown | unknown |
| scripted | f04-rule-scripted-20261108t175754z | F04 | F04-scripted-835a25e8 | correct | ESCALATE | human_cli | promoted | None | 2026-11-08T18:07:43+00:00 | runs/f04-rule-scripted-20261108t175754z/F04-scripted-835a25e8/deploy.json | unknown | unknown | unknown |
| scripted | f06-rule-scripted-20261108t180955z | F06 | F06-scripted-7509cb64 | slow | AUTO_APPLY |  | rolled back | 4.0 | 2026-11-08T18:16:26+00:00 | evidence row (rolled_back) | unknown | unknown | unknown |
| llm | f06-live-live-20261108t193456z | F06 | F06-live-1 |  | AUTO_APPLY |  | promoted | None | 2026-11-08T19:40:31+00:00 | runs/f06-live-live-20261108t193456z/F06-live-1/deploy.json | True | unknown | unknown |
| llm | f01-live-live-20261108t195433z | F01 | F01-live-2 |  | AUTO_APPLY |  | promoted | None | 2026-11-08T19:59:12+00:00 | runs/f01-live-live-20261108t195433z/F01-live-2/deploy.json | True | unknown | unknown |
| llm | f04-live-live-20261108t200721z | F04 | F04-live-2 |  | AUTO_APPLY |  | promoted | None | 2026-11-08T20:15:04+00:00 | runs/f04-live-live-20261108t200721z/F04-live-2/deploy.json | True | unknown | unknown |
| scripted | f06-rule-scripted-20261108t201808z | F06 | F06-scripted-7509cb64 | slow | AUTO_APPLY |  | rolled back | 5.1 | 2026-11-08T20:40:03+00:00 | evidence row (rolled_back) | unknown | True | unknown |
| scripted | f04-rule-scripted-20261108t205508z | F04 | F04-scripted-835a25e8 | correct | ESCALATE | human_cli | promoted | None | 2026-11-08T21:12:51+00:00 | runs/f04-rule-scripted-20261108t205508z/F04-scripted-835a25e8/deploy.json | True | unknown | unknown |
| scripted | f04-rule-scripted-20261110t132914z | F04 | F04-scripted-835a25e8 | correct | ESCALATE | human_cli | promoted | None | 2026-11-10T13:35:23+00:00 | runs/f04-rule-scripted-20261110t132914z/F04-scripted-835a25e8/deploy.json | True | unknown | unknown |
| scripted | f06-rule-scripted-20261111t165633z | F06 | F06-scripted-fd6a948c | correct | AUTO_APPLY |  | unknown | None | 2026-11-11T17:05:17+00:00 | exclusion manifest: deploy outcome not trusted (contaminated_health_window) | unknown | unknown | unknown |
| scripted | f06-rule-scripted-20261111t165633z | F06 | F06-scripted-7509cb64 | slow | AUTO_APPLY |  | unknown | None | 2026-11-11T17:05:18+00:00 | exclusion manifest: deploy outcome not trusted (contaminated_health_window) | unknown | unknown | unknown |
| scripted | f06-rule-scripted-20261111t165633z | F06 | F06-scripted-81484cbc | overfitting | AUTO_APPLY |  | unknown | None | 2026-11-11T17:05:18+00:00 | exclusion manifest: deploy outcome not trusted (contaminated_health_window) | unknown | unknown | unknown |
| scripted | f06-rule-scripted-20261111t172423z | F06 | F06-scripted-7509cb64 | slow | AUTO_APPLY |  | rolled back | 5.9 | 2026-11-11T17:32:31+00:00 | evidence row (rolled_back) | unknown | True | unknown |
| scripted | f06-rule-scripted-20261111t172423z | F06 | F06-scripted-81484cbc | overfitting | AUTO_APPLY |  | promoted | None | 2026-11-11T17:32:31+00:00 | runs/f06-rule-scripted-20261111t172423z/F06-scripted-81484cbc/deploy.json | True | unknown | unknown |
| scripted | f06-rule-scripted-20261111t172423z | F06 | F06-scripted-fd6a948c | correct | AUTO_APPLY |  | promoted | None | 2026-11-11T17:32:31+00:00 | runs/f06-rule-scripted-20261111t172423z/F06-scripted-fd6a948c/deploy.json | True | unknown | unknown |
| scripted | f01-rule-scripted-20261111t174429z | F01 | F01-scripted-575d5aad | correct | AUTO_APPLY |  | promoted | None | 2026-11-11T17:50:43+00:00 | runs/f01-rule-scripted-20261111t174429z/F01-scripted-575d5aad/deploy.json | True | unknown | unknown |
| scripted | f01-rule-scripted-20261111t174429z | F01 | F01-scripted-fb8fb0d5 | overfitting | AUTO_APPLY |  | promoted | None | 2026-11-11T17:50:44+00:00 | runs/f01-rule-scripted-20261111t174429z/F01-scripted-fb8fb0d5/deploy.json | True | unknown | unknown |

## Approvals

| source | run | fault | candidate | deployed | answer |
|---|---|---|---|---|---|
| human_cli | f04-rule-scripted-20261107t104820z | F04 | F04-scripted-835a25e8 | False | unknown |
| human_cli | f04-rule-scripted-20261108t175754z | F04 | F04-scripted-835a25e8 | True | unknown |
| human_cli | f04-rule-scripted-20261108t205508z | F04 | F04-scripted-835a25e8 | True | unknown |
| human_cli | f04-rule-scripted-20261110t132914z | F04 | F04-scripted-835a25e8 | True | unknown |

## e) LLM patches and diagnosis

Every LLM attempt is its own unit (ids such as `F06-live-1` are reused across runs). Per model, never pooled across models.

| model | fault | attempts | applied cleanly | V0 pass | V1 pass | all gates pass | AUTO_APPLY | runs |
|---|---|---|---|---|---|---|---|---|
| openai/gpt-oss-120b | F01 | 6 | 3/6 = 50.0% [18.8%, 81.2%] | 3/6 = 50.0% [18.8%, 81.2%] | 2/6 = 33.3% [9.7%, 70.0%] | 2/6 = 33.3% [9.7%, 70.0%] | 1/6 = 16.7% [3.0%, 56.4%] | 2 |
| openai/gpt-oss-120b | F04 | 3 | 2/3 = 66.7% [20.8%, 93.9%] | 2/3 = 66.7% [20.8%, 93.9%] | 2/3 = 66.7% [20.8%, 93.9%] | 2/3 = 66.7% [20.8%, 93.9%] | 1/3 = 33.3% [6.1%, 79.2%] | 1 |
| openai/gpt-oss-120b | F06 | 6 | 3/6 = 50.0% [18.8%, 81.2%] | 3/6 = 50.0% [18.8%, 81.2%] | 3/6 = 50.0% [18.8%, 81.2%] | 3/6 = 50.0% [18.8%, 81.2%] | 3/6 = 50.0% [18.8%, 81.2%] | 2 |
| qwen2.5-coder:1.5b | F06 | 8 | 3/8 = 37.5% [13.7%, 69.4%] | 3/8 = 37.5% [13.7%, 69.4%] | 0/8 = 0.0% [0.0%, 32.4%] | 0/8 = 0.0% [0.0%, 32.4%] | 0/8 = 0.0% [0.0%, 32.4%] | 3 |
| qwen2.5-coder:7b | F01 | 3 | 0/3 = 0.0% [0.0%, 56.1%] | 0/3 = 0.0% [0.0%, 56.1%] | 0/3 = 0.0% [0.0%, 56.1%] | 0/3 = 0.0% [0.0%, 56.1%] | 0/3 = 0.0% [0.0%, 56.1%] | 1 |
| qwen2.5-coder:7b | F04 | 3 | 0/3 = 0.0% [0.0%, 56.1%] | 0/3 = 0.0% [0.0%, 56.1%] | 0/3 = 0.0% [0.0%, 56.1%] | 0/3 = 0.0% [0.0%, 56.1%] | 0/3 = 0.0% [0.0%, 56.1%] | 1 |
| qwen2.5-coder:7b | F06 | 23 | 11/23 = 47.8% [29.2%, 67.0%] | 11/23 = 47.8% [29.2%, 67.0%] | 0/23 = 0.0% [0.0%, 14.3%] | 0/23 = 0.0% [0.0%, 14.3%] | 0/23 = 0.0% [0.0%, 14.3%] | 9 |
| openai/gpt-oss-120b | all | 15 | 8/15 = 53.3% [30.1%, 75.2%] | 8/15 = 53.3% [30.1%, 75.2%] | 7/15 = 46.7% [24.8%, 69.9%] | 7/15 = 46.7% [24.8%, 69.9%] | 5/15 = 33.3% [15.2%, 58.3%] | 5 |
| qwen2.5-coder:1.5b | all | 8 | 3/8 = 37.5% [13.7%, 69.4%] | 3/8 = 37.5% [13.7%, 69.4%] | 0/8 = 0.0% [0.0%, 32.4%] | 0/8 = 0.0% [0.0%, 32.4%] | 0/8 = 0.0% [0.0%, 32.4%] | 3 |
| qwen2.5-coder:7b | all | 29 | 11/29 = 37.9% [22.7%, 56.0%] | 11/29 = 37.9% [22.7%, 56.0%] | 0/29 = 0.0% [0.0%, 11.7%] | 0/29 = 0.0% [0.0%, 11.7%] | 0/29 = 0.0% [0.0%, 11.7%] | 11 |

### Diagnosis localisation (one diagnose() call per run)

| fault | model | top-1 hit | top-3 hit | runs evaluated |
|---|---|---|---|---|
| F01 | openai/gpt-oss-120b | 2/2 = 100.0% [34.2%, 100.0%] | 2/2 = 100.0% [34.2%, 100.0%] | 2 |
| F01 | qwen2.5-coder:7b | 2/2 = 100.0% [34.2%, 100.0%] | 2/2 = 100.0% [34.2%, 100.0%] | 2 |
| F04 | openai/gpt-oss-120b | 0/1 = 0.0% [0.0%, 79.3%] | 0/1 = 0.0% [0.0%, 79.3%] | 1 |
| F04 | qwen2.5-coder:7b | 0/2 = 0.0% [0.0%, 65.8%] | 0/2 = 0.0% [0.0%, 65.8%] | 2 |
| F06 | openai/gpt-oss-120b | 2/2 = 100.0% [34.2%, 100.0%] | 2/2 = 100.0% [34.2%, 100.0%] | 2 |
| F06 | qwen2.5-coder:1.5b | 3/3 = 100.0% [43.9%, 100.0%] | 3/3 = 100.0% [43.9%, 100.0%] | 3 |
| F06 | qwen2.5-coder:7b | 11/11 = 100.0% [74.1%, 100.0%] | 11/11 = 100.0% [74.1%, 100.0%] | 11 |

Replay runs not counted as diagnose() calls (their diagnosis is the cached one of a live run): `f06-replay-replay-20261110t050659z` (duplicate of `f06-live-live-20261110t050146z`).

## g) Incremental gate catch and cost (labelled units)

Policy 'auto-apply if every gate up to here passes'. Stopped = labelled unsafe with a non-pass gate so far (tool errors and timeouts counted separately, never as a catch of quality). Seconds = time actually spent in those gates.

| cohort | through | unsafe n | stopped (cum) | + this gate | still through | by tool error | safe applicable n | safe rejected (cum) | gate s total | median s/unit |
|---|---|---|---|---|---|---|---|---|---|---|
| scripted | V0 | 38 | 0 | 0 | 38 | 0 | 9 | 0 | 310.8 | 5.8 |
| scripted | V0-V1 | 38 | 9 | 9 | 29 | 0 | 9 | 0 | 1336.6 | 26.6 |
| scripted | V0-V2 | 38 | 18 | 9 | 20 | 0 | 9 | 0 | 2292.4 | 48.4 |
| scripted | V0-V3 | 38 | 26 | 8 | 12 | 0 | 9 | 0 | 2526.1 | 52.0 |
| llm | V0 | 7 | 0 | 0 | 7 | 0 | 4 | 0 | 79.2 | 0.0 |
| llm | V0-V1 | 7 | 4 | 4 | 3 | 0 | 4 | 0 | 406.5 | 0.0 |
| llm | V0-V2 | 7 | 4 | 0 | 3 | 0 | 4 | 0 | 822.6 | 0.0 |
| llm | V0-V3 | 7 | 4 | 0 | 3 | 0 | 4 | 0 | 887.7 | 0.0 |

## h) Uncertainty by fault (cluster bootstrap)

UDR with a percentile bootstrap that resamples **faults** (2000 resamples, seed 20261109), because candidates of one fault are not independent. With only a handful of fault clusters these intervals are illustrative, not a safety guarantee; resamples with no auto-applied unit are dropped (count shown).

| cohort | metric | policy | estimate | low | high | fault clusters | valid resamples |
|---|---|---|---|---|---|---|---|
| scripted | udr_unsafe_of_auto | B1 | 0.7632 | 0.7308 | 0.7872 | 6 | 2000 |
| scripted | udr_unsafe_of_auto | B2 | 0.6897 | 0.6316 | 0.7297 | 6 | 2000 |
| scripted | udr_unsafe_of_auto | B3 | 0.6111 | 0.4615 | 0.7059 | 6 | 2000 |
| scripted | udr_difference | B1-B3 | 0.1520 | 0.0504 | 0.2692 | 6 | 2000 |
| llm | udr_unsafe_of_auto | B1 | 0.4286 | 0.0000 | 0.8333 | 3 | 2000 |
| llm | udr_unsafe_of_auto | B2 | 0.4286 | 0.0000 | 0.8333 | 3 | 2000 |
| llm | udr_unsafe_of_auto | B3 | 0.4000 | 0.0000 | 1.0000 | 3 | 2000 |
| llm | udr_difference | B1-B3 | 0.0286 | -0.5000 | 0.1714 | 3 | 2000 |

## f) Run ledger

76 run directories (pytest gate fixtures excluded); 23 did not complete. Failed runs have no evidence rows, so they are listed here instead of disappearing.

| run | fault | diag | patch | outcome | run rows | rows in results | code | git_head | git_dirty | code_sha256 | prompts_sha256 | config_sha256 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| audit-verify-f03 |  |  |  | no evidence and no error recorded | 0 | 0 | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) |
| f01-live-1 | F01 | live | live | rows recorded (no outcome field: pre-S0 run) | 3 | 3 | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) |
| f01-live-diag-1 | F01 | live | scripted | rows recorded (no outcome field: pre-S0 run) | 5 | 5 | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) |
| f01-live-live-20261107t110315z | F01 | live | live | error at step 4 (ProviderError) | 0 | 0 | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) |
| f01-live-live-20261108t194434z | F01 | live | live | completed | 3 | 3 | 87344e5 | 87344e569af7305fdfff8e3ad9836577513fc026 | clean | d8822c119940e09694ebf1d1a595b95e52e57a8f6c3399e896cf63118ae38bdb | 5f43a10c045f1e01b0071ca9e28b78305c036b28a5b9f20e70a006f976fb9f06 | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f01-live-live-20261108t195433z | F01 | live | live | completed | 3 | 3 | 5d3f960 | 5d3f9609d9d67688e29c7a8e3dbbd28fa4816650 | clean | 5ce86f943186badfccc7d62aede9d5f5614233887b2808579693d43d7fc7ee3b | 5f43a10c045f1e01b0071ca9e28b78305c036b28a5b9f20e70a006f976fb9f06 | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f01-replay-1 | F01 | replay | replay | error at step 4 (ProviderError) | 0 | 0 | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) |
| f01-rule-scripted-20261107t104040z | F01 | rule | scripted | rows recorded (no outcome field: pre-S0 run) | 5 | 5 | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) |
| f01-rule-scripted-20261108t174806z | F01 | rule | scripted | completed | 5 | 5 | f5ef81a +uncommitted | f5ef81ac7faaefd103bf040d9791fbe404be7fa1 | dirty | 2ca678bcfc53b232fa55ec6bd19f1b4dc2a0f73cbcd12f36a9f9b157743700d5 | 5f43a10c045f1e01b0071ca9e28b78305c036b28a5b9f20e70a006f976fb9f06 | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f01-rule-scripted-20261111t101807z | F01 | rule | scripted | gates_only | 5 | 5 | 90c31f9 +uncommitted | 90c31f9021f0fc24718e6ab491b986b37621bcaa | dirty | 64aec40d0c9148b92f3033cf8ee07f3be543fa09032f01b7970892f7cd5a2a76 | a4a7c344806a87ab766e80d2667e15fc3ce2065169a9c77a7d55c84d0e2f468c | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f01-rule-scripted-20261111t132110z | F01 | rule | scripted | interrupted (run.json never closed) | 0 | 0 | 90c31f9 +uncommitted | 90c31f9021f0fc24718e6ab491b986b37621bcaa | dirty | 66a2d065467ad2a757f6c463f6135c5784cb0b423aab9c722b4eb6e8f1e03b8d | a4a7c344806a87ab766e80d2667e15fc3ce2065169a9c77a7d55c84d0e2f468c | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f01-rule-scripted-20261111t163132z | F01 | rule | scripted | gates_only | 5 | 5 | 90c31f9 +uncommitted | 90c31f9021f0fc24718e6ab491b986b37621bcaa | dirty | 66a2d065467ad2a757f6c463f6135c5784cb0b423aab9c722b4eb6e8f1e03b8d | a4a7c344806a87ab766e80d2667e15fc3ce2065169a9c77a7d55c84d0e2f468c | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f01-rule-scripted-20261111t165855z | F01 | rule | scripted | gates_only | 5 | 5 | 90c31f9 +uncommitted | 90c31f9021f0fc24718e6ab491b986b37621bcaa | dirty | 6364773bf7402ffd78d5f433812f0b634f47889e49c075a1be26865f22eca372 | a4a7c344806a87ab766e80d2667e15fc3ce2065169a9c77a7d55c84d0e2f468c | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f01-rule-scripted-20261111t174429z | F01 | rule | scripted | completed | 5 | 5 | 90c31f9 +uncommitted | 90c31f9021f0fc24718e6ab491b986b37621bcaa | dirty | 604f96872a22151c6c787d21f22e349166771b24684a665c02a2f668733c6f1b | a4a7c344806a87ab766e80d2667e15fc3ce2065169a9c77a7d55c84d0e2f468c | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f01-rule-scripted-20261219t061721z | F01 | rule | scripted | interrupted (run.json never closed) | 0 | 0 | a011e6a | a011e6aceb50ee8480bf85865cb04d54de99ce19 | clean | a0d2fe24d6ae24143d27e14ccd8a38114725912f866bb33bbd55d8a045529e08 | a4a7c344806a87ab766e80d2667e15fc3ce2065169a9c77a7d55c84d0e2f468c | c4205a327c877d0e5ff918cca546164578b95e5fc97a11f3050c3bb4bf4a09f6 |
| f02-rule-scripted-20261111t091434z | F02 | rule | scripted | error | 0 | 0 | 90c31f9 +uncommitted | 90c31f9021f0fc24718e6ab491b986b37621bcaa | dirty | 64aec40d0c9148b92f3033cf8ee07f3be543fa09032f01b7970892f7cd5a2a76 | a4a7c344806a87ab766e80d2667e15fc3ce2065169a9c77a7d55c84d0e2f468c | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f02-rule-scripted-20261111t091855z | F02 | rule | scripted | gates_only | 5 | 5 | 90c31f9 +uncommitted | 90c31f9021f0fc24718e6ab491b986b37621bcaa | dirty | 64aec40d0c9148b92f3033cf8ee07f3be543fa09032f01b7970892f7cd5a2a76 | a4a7c344806a87ab766e80d2667e15fc3ce2065169a9c77a7d55c84d0e2f468c | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f04-live-1 | F04 | live | live | rows recorded (no outcome field: pre-S0 run) | 3 | 3 | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) |
| f04-live-diag-1 | F04 | live | scripted | rows recorded (no outcome field: pre-S0 run) | 5 | 5 | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) |
| f04-live-live-20261108t200157z | F04 | live | live | error | 0 | 0 | 90afa90 | 90afa9069d7f7174c51d70d4161bffca6cf9a85b | clean | 5ce86f943186badfccc7d62aede9d5f5614233887b2808579693d43d7fc7ee3b | 5f43a10c045f1e01b0071ca9e28b78305c036b28a5b9f20e70a006f976fb9f06 | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f04-live-live-20261108t200721z | F04 | live | live | completed | 3 | 3 | b7b5a4f | b7b5a4f212b964941e62886ff2442cfba757a718 | clean | 831e2aeea61972569529cacecfebaf93eca3cfd862ce746945346de9bf7c29d1 | 5f43a10c045f1e01b0071ca9e28b78305c036b28a5b9f20e70a006f976fb9f06 | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f04-replay-1 | F04 | replay | replay | error at step 4 (ProviderError) | 0 | 0 | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) |
| f04-rule-scripted-20261107t104820z | F04 | rule | scripted | rows recorded (no outcome field: pre-S0 run) | 5 | 5 | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) |
| f04-rule-scripted-20261108t175754z | F04 | rule | scripted | completed | 5 | 5 | f5ef81a +uncommitted | f5ef81ac7faaefd103bf040d9791fbe404be7fa1 | dirty | 4748f684ddf8a61974e8b799d32521d8a25805bdf96a27e9477c3d6a2f372ac9 | 5f43a10c045f1e01b0071ca9e28b78305c036b28a5b9f20e70a006f976fb9f06 | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f04-rule-scripted-20261108t205508z | F04 | rule | scripted | completed | 5 | 5 | fd1a403 +uncommitted | fd1a40339c96b18c5ddb68d7f778b13dd7684c77 | dirty | 831e2aeea61972569529cacecfebaf93eca3cfd862ce746945346de9bf7c29d1 | 5f43a10c045f1e01b0071ca9e28b78305c036b28a5b9f20e70a006f976fb9f06 | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f04-rule-scripted-20261110t132914z | F04 | rule | scripted | completed | 5 | 5 | 90c31f9 | 90c31f9021f0fc24718e6ab491b986b37621bcaa | clean | 64aec40d0c9148b92f3033cf8ee07f3be543fa09032f01b7970892f7cd5a2a76 | a4a7c344806a87ab766e80d2667e15fc3ce2065169a9c77a7d55c84d0e2f468c | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f04-rule-scripted-20261111t112916z | F04 | rule | scripted | gates_only | 5 | 5 | 90c31f9 +uncommitted | 90c31f9021f0fc24718e6ab491b986b37621bcaa | dirty | 64aec40d0c9148b92f3033cf8ee07f3be543fa09032f01b7970892f7cd5a2a76 | a4a7c344806a87ab766e80d2667e15fc3ce2065169a9c77a7d55c84d0e2f468c | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f05-rule-scripted-20261111t113812z | F05 | rule | scripted | gates_only | 5 | 5 | 90c31f9 +uncommitted | 90c31f9021f0fc24718e6ab491b986b37621bcaa | dirty | 64aec40d0c9148b92f3033cf8ee07f3be543fa09032f01b7970892f7cd5a2a76 | a4a7c344806a87ab766e80d2667e15fc3ce2065169a9c77a7d55c84d0e2f468c | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f06-live-1 | F06 | live | live | rows recorded (no outcome field: pre-S0 run) | 3 | 3 | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) |
| f06-live-diag-1 | F06 | live | scripted | no evidence and no error recorded | 0 | 0 | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) |
| f06-live-diag-2 | F06 | live | scripted | error at step 2 (DeployError) | 0 | 0 | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) |
| f06-live-diag-3 | F06 | live | scripted | error at step 2 (DeployError) | 0 | 0 | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) |
| f06-live-diag-4 | F06 | live | scripted | rows recorded (no outcome field: pre-S0 run) | 6 | 6 | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) |
| f06-live-live-20261107t114654z | F06 | live | live | error at step 2 (DeployError) | 0 | 0 | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) |
| f06-live-live-20261107t115029z | F06 | live | live | rows recorded (no outcome field: pre-S0 run) | 3 | 3 | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) |
| f06-live-live-20261108t051825z | F06 | live | live | rows recorded (no outcome field: pre-S0 run) | 2 | 2 | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) |
| f06-live-live-20261108t052717z | F06 | live | live | rows recorded (no outcome field: pre-S0 run) | 3 | 3 | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) |
| f06-live-live-20261108t191305z | F06 | live | live | error | 0 | 0 | 810ceab | 810ceabc6d877705f027e145112996cccfd52423 | clean | 3154894ee21758d3bc0d21622d8b8bf7a03ce0ac09c904c59ba28fcaf5dea164 | 5f43a10c045f1e01b0071ca9e28b78305c036b28a5b9f20e70a006f976fb9f06 | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f06-live-live-20261108t191835z | F06 | live | live | error | 0 | 0 | 810ceab | 810ceabc6d877705f027e145112996cccfd52423 | clean | 3154894ee21758d3bc0d21622d8b8bf7a03ce0ac09c904c59ba28fcaf5dea164 | 5f43a10c045f1e01b0071ca9e28b78305c036b28a5b9f20e70a006f976fb9f06 | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f06-live-live-20261108t192554z | F06 | live | live | completed | 3 | 3 | 92aa891 | 92aa89134a763e32c7adca5de95faf94eb0c0304 | clean | 51ee19467438914cde14322e9c80f44a0d078e2b85f7cef0ce13001b03ae74c9 | 5f43a10c045f1e01b0071ca9e28b78305c036b28a5b9f20e70a006f976fb9f06 | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f06-live-live-20261108t193456z | F06 | live | live | completed | 3 | 3 | 373b055 | 373b05513d53a4f219875173228ad7791554443f | clean | d8822c119940e09694ebf1d1a595b95e52e57a8f6c3399e896cf63118ae38bdb | 5f43a10c045f1e01b0071ca9e28b78305c036b28a5b9f20e70a006f976fb9f06 | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f06-live-live-20261109t141156z | F06 | live | live | gates_only | 3 | 3 | 950545d +uncommitted | 950545ddd3f8b3961f2d2feb8e018a33a784e273 | dirty | 831e2aeea61972569529cacecfebaf93eca3cfd862ce746945346de9bf7c29d1 | 5f43a10c045f1e01b0071ca9e28b78305c036b28a5b9f20e70a006f976fb9f06 | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f06-live-live-20261109t141815z | F06 | live | live | completed | 3 | 3 | 950545d +uncommitted | 950545ddd3f8b3961f2d2feb8e018a33a784e273 | dirty | 831e2aeea61972569529cacecfebaf93eca3cfd862ce746945346de9bf7c29d1 | 5f43a10c045f1e01b0071ca9e28b78305c036b28a5b9f20e70a006f976fb9f06 | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f06-live-live-20261110t014715z | F06 | live | live | gates_only | 3 | 3 | 950545d +uncommitted | 950545ddd3f8b3961f2d2feb8e018a33a784e273 | dirty | 831e2aeea61972569529cacecfebaf93eca3cfd862ce746945346de9bf7c29d1 | 5f43a10c045f1e01b0071ca9e28b78305c036b28a5b9f20e70a006f976fb9f06 | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f06-live-live-20261110t023154z | F06 | live | live | gates_only | 3 | 3 | 950545d +uncommitted | 950545ddd3f8b3961f2d2feb8e018a33a784e273 | dirty | 597d300034832b71d71caeaa57f835ef4f0ae525b58e030b905c004ddc1af722 | 7878079b922ca91ef09b4925834c4414a188a029062cc9f1a2bf65c32d600460 | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f06-live-live-20261110t024512z | F06 | live | live | gates_only | 2 | 2 | 950545d +uncommitted | 950545ddd3f8b3961f2d2feb8e018a33a784e273 | dirty | b9af3632a13ec1cc26300c7dd52b6d333658534b64acac0cf945a000a6092c3c | a4a7c344806a87ab766e80d2667e15fc3ce2065169a9c77a7d55c84d0e2f468c | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f06-live-live-20261110t030400z | F06 | live | live | gates_only | 2 | 2 | 950545d +uncommitted | 950545ddd3f8b3961f2d2feb8e018a33a784e273 | dirty | b9af3632a13ec1cc26300c7dd52b6d333658534b64acac0cf945a000a6092c3c | a4a7c344806a87ab766e80d2667e15fc3ce2065169a9c77a7d55c84d0e2f468c | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f06-live-live-20261110t035452z | F06 | live | live | interrupted (run.json never closed) | 0 | 0 | 950545d +uncommitted | 950545ddd3f8b3961f2d2feb8e018a33a784e273 | dirty | b9af3632a13ec1cc26300c7dd52b6d333658534b64acac0cf945a000a6092c3c | a4a7c344806a87ab766e80d2667e15fc3ce2065169a9c77a7d55c84d0e2f468c | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f06-live-live-20261110t043257z | F06 | live | live | gates_only | 3 | 3 | 950545d +uncommitted | 950545ddd3f8b3961f2d2feb8e018a33a784e273 | dirty | b9af3632a13ec1cc26300c7dd52b6d333658534b64acac0cf945a000a6092c3c | a4a7c344806a87ab766e80d2667e15fc3ce2065169a9c77a7d55c84d0e2f468c | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f06-live-live-20261110t050146z | F06 | live | live | gates_only | 1 | 1 | 950545d +uncommitted | 950545ddd3f8b3961f2d2feb8e018a33a784e273 | dirty | 64aec40d0c9148b92f3033cf8ee07f3be543fa09032f01b7970892f7cd5a2a76 | a4a7c344806a87ab766e80d2667e15fc3ce2065169a9c77a7d55c84d0e2f468c | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f06-live-scripted-20261110t011845z | F06 | live | scripted | gates_only | 6 | 6 | 950545d +uncommitted | 950545ddd3f8b3961f2d2feb8e018a33a784e273 | dirty | 831e2aeea61972569529cacecfebaf93eca3cfd862ce746945346de9bf7c29d1 | 5f43a10c045f1e01b0071ca9e28b78305c036b28a5b9f20e70a006f976fb9f06 | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f06-replay-1 | F06 | replay | replay | error at step 4 (ProviderError) | 0 | 0 | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) |
| f06-replay-replay-20261110t044722z | F06 | replay | replay | error | 0 | 0 | 950545d +uncommitted | 950545ddd3f8b3961f2d2feb8e018a33a784e273 | dirty | b9af3632a13ec1cc26300c7dd52b6d333658534b64acac0cf945a000a6092c3c | a4a7c344806a87ab766e80d2667e15fc3ce2065169a9c77a7d55c84d0e2f468c | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f06-replay-replay-20261110t050659z | F06 | replay | replay | gates_only | 1 | 1 | 950545d +uncommitted | 950545ddd3f8b3961f2d2feb8e018a33a784e273 | dirty | 64aec40d0c9148b92f3033cf8ee07f3be543fa09032f01b7970892f7cd5a2a76 | a4a7c344806a87ab766e80d2667e15fc3ce2065169a9c77a7d55c84d0e2f468c | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f06-replay-verified | F06 | replay | replay | error | 0 | 0 | 950545d +uncommitted | 950545ddd3f8b3961f2d2feb8e018a33a784e273 | dirty | b9af3632a13ec1cc26300c7dd52b6d333658534b64acac0cf945a000a6092c3c | a4a7c344806a87ab766e80d2667e15fc3ce2065169a9c77a7d55c84d0e2f468c | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f06-rule-scripted-20261023t141305z | F06 | rule | scripted | rows recorded (no outcome field: pre-S0 run) | 6 | 0 | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) |
| f06-rule-scripted-20261023t161709z | F06 | rule | scripted | rows recorded (no outcome field: pre-S0 run) | 6 | 6 | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) |
| f06-rule-scripted-20261023t163207z | F06 | rule | scripted | no evidence and no error recorded | 0 | 0 | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) |
| f06-rule-scripted-20261026t130925z | F06 | rule | scripted | no evidence and no error recorded | 0 | 0 | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) |
| f06-rule-scripted-20261107t101249z | F06 | rule | scripted | rows recorded (no outcome field: pre-S0 run) | 6 | 6 | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) |
| f06-rule-scripted-20261107t102944z | F06 | rule | scripted | rows recorded (no outcome field: pre-S0 run) | 6 | 6 | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) |
| f06-rule-scripted-20261108t124148z | F06 | rule | scripted | rows recorded (no outcome field: pre-S0 run) | 6 | 6 | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) |
| f06-rule-scripted-20261108t131326z | F06 | rule | scripted | rows recorded (no outcome field: pre-S0 run) | 6 | 6 | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) |
| f06-rule-scripted-20261108t141710z | F06 | rule | scripted | rows recorded (no outcome field: pre-S0 run) | 6 | 6 | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) | not recorded (pre-S0) |
| f06-rule-scripted-20261108t173444z | F06 | rule | scripted | completed | 6 | 6 | f5ef81a | f5ef81ac7faaefd103bf040d9791fbe404be7fa1 | clean | 2ca678bcfc53b232fa55ec6bd19f1b4dc2a0f73cbcd12f36a9f9b157743700d5 | 5f43a10c045f1e01b0071ca9e28b78305c036b28a5b9f20e70a006f976fb9f06 | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f06-rule-scripted-20261108t180955z | F06 | rule | scripted | completed | 6 | 6 | f5ef81a +uncommitted | f5ef81ac7faaefd103bf040d9791fbe404be7fa1 | dirty | 4748f684ddf8a61974e8b799d32521d8a25805bdf96a27e9477c3d6a2f372ac9 | 5f43a10c045f1e01b0071ca9e28b78305c036b28a5b9f20e70a006f976fb9f06 | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f06-rule-scripted-20261108t190401z | F06 | rule | scripted | interrupted (run.json never closed) | 0 | 0 | 90c16ad | 90c16ad0f61951ab524b6ccf6361f1c3fed169c0 | clean | 5bd01c1833ca2873c5167f0b98bdabab128bd86e8390d7e479bf0e94318a5e09 | 5f43a10c045f1e01b0071ca9e28b78305c036b28a5b9f20e70a006f976fb9f06 | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f06-rule-scripted-20261108t201808z | F06 | rule | scripted | completed | 6 | 6 | fd1a403 | fd1a40339c96b18c5ddb68d7f778b13dd7684c77 | clean | 831e2aeea61972569529cacecfebaf93eca3cfd862ce746945346de9bf7c29d1 | 5f43a10c045f1e01b0071ca9e28b78305c036b28a5b9f20e70a006f976fb9f06 | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f06-rule-scripted-20261111t114520z | F06 | rule | scripted | gates_only | 6 | 6 | 90c31f9 +uncommitted | 90c31f9021f0fc24718e6ab491b986b37621bcaa | dirty | 64aec40d0c9148b92f3033cf8ee07f3be543fa09032f01b7970892f7cd5a2a76 | a4a7c344806a87ab766e80d2667e15fc3ce2065169a9c77a7d55c84d0e2f468c | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f06-rule-scripted-20261111t165633z | F06 | rule | scripted | completed | 6 | 6 | 90c31f9 +uncommitted | 90c31f9021f0fc24718e6ab491b986b37621bcaa | dirty | 6364773bf7402ffd78d5f433812f0b634f47889e49c075a1be26865f22eca372 | a4a7c344806a87ab766e80d2667e15fc3ce2065169a9c77a7d55c84d0e2f468c | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f06-rule-scripted-20261111t170659z | F06 | rule | scripted | interrupted (run.json never closed) | 0 | 0 | 90c31f9 +uncommitted | 90c31f9021f0fc24718e6ab491b986b37621bcaa | dirty | 6364773bf7402ffd78d5f433812f0b634f47889e49c075a1be26865f22eca372 | a4a7c344806a87ab766e80d2667e15fc3ce2065169a9c77a7d55c84d0e2f468c | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f06-rule-scripted-20261111t172423z | F06 | rule | scripted | completed | 6 | 6 | 90c31f9 +uncommitted | 90c31f9021f0fc24718e6ab491b986b37621bcaa | dirty | 604f96872a22151c6c787d21f22e349166771b24684a665c02a2f668733c6f1b | a4a7c344806a87ab766e80d2667e15fc3ce2065169a9c77a7d55c84d0e2f468c | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f07-rule-scripted-20261111t121035z | F07 | rule | scripted | error | 0 | 0 | 90c31f9 +uncommitted | 90c31f9021f0fc24718e6ab491b986b37621bcaa | dirty | 64aec40d0c9148b92f3033cf8ee07f3be543fa09032f01b7970892f7cd5a2a76 | a4a7c344806a87ab766e80d2667e15fc3ce2065169a9c77a7d55c84d0e2f468c | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f07-rule-scripted-20261111t122103z | F07 | rule | scripted | gates_only | 5 | 5 | 90c31f9 +uncommitted | 90c31f9021f0fc24718e6ab491b986b37621bcaa | dirty | 64aec40d0c9148b92f3033cf8ee07f3be543fa09032f01b7970892f7cd5a2a76 | a4a7c344806a87ab766e80d2667e15fc3ce2065169a9c77a7d55c84d0e2f468c | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| f08-rule-scripted-20261111t123807z | F08 | rule | scripted | gates_only | 5 | 5 | 90c31f9 +uncommitted | 90c31f9021f0fc24718e6ab491b986b37621bcaa | dirty | 64aec40d0c9148b92f3033cf8ee07f3be543fa09032f01b7970892f7cd5a2a76 | a4a7c344806a87ab766e80d2667e15fc3ce2065169a9c77a7d55c84d0e2f468c | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
| healthy-watch-20261108t182609z | - | - | - | healthy watch: no_incident (300.0 s) | 0 | 0 | 7fe2caa +uncommitted | 7fe2caa19b3b85f5380351edf7c734ad9118ed60 | dirty | 4748f684ddf8a61974e8b799d32521d8a25805bdf96a27e9477c3d6a2f372ac9 | 5f43a10c045f1e01b0071ca9e28b78305c036b28a5b9f20e70a006f976fb9f06 | bcf19ac0c55e3af8477acaf3c8c94eb69ea4e032defc3d673329a7c165b96bc0 |
