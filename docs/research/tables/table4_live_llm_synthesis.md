# Table 4: Live LLM Patch Synthesis & Repair Efficacy (N = 52)

> **Correction, 2026-12-17.** The cause of the 30 Gate V0 failures was corrected: all 30 diffs failed `git apply`, and none failed compilation (`results/llm_units.csv`).

Evaluation of one-shot patch synthesis by open-weights local code models (`qwen2.5-coder:1.5b`, `qwen2.5-coder:7b`) and historical GPT-OSS endpoints across primary faults. Counts from `results/llm_units.csv` and `results/oracle_report.jsonl`, with Wilson 95% intervals (corrected 2026-12-17: 52 units, not 53, because a cache replay of an earlier live patch is counted once; the per-model counts and the oracle results were also wrong).

| Model Synthesizer | Evaluated Attempts | Passed Compilation (Gate V0) | Fixed Incident (Gate V1) | Passed Regression (Gate V2) | Passed Security (Gate V3) | Auto-Apply Decision (B3) | Oracle Labels (correct / incorrect / invalid / unlabelled) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `qwen2.5-coder:1.5b` | 8 | 3 (37.5%)<br/>[13.7%, 69.4%] | 0 (0.0%)<br/>[0.0%, 32.4%] | 0 (0.0%)<br/>[0.0%, 32.4%] | 0 (0.0%)<br/>[0.0%, 32.4%] | 0 (0.0%)<br/>[0.0%, 32.4%] | 0 / 3 / 5 / 0 |
| `qwen2.5-coder:7b` | 29 | 11 (37.9%)<br/>[22.7%, 56.0%] | 0 (0.0%)<br/>[0.0%, 11.7%] | 0 (0.0%)<br/>[0.0%, 11.7%] | 0 (0.0%)<br/>[0.0%, 11.7%] | 0 (0.0%)<br/>[0.0%, 11.7%] | 0 / 0 / 9 / 20 |
| `openai/gpt-oss-120b` | 15 | 8 (53.3%)<br/>[30.1%, 75.2%] | 7 (46.7%)<br/>[24.8%, 69.9%] | 7 (46.7%)<br/>[24.8%, 69.9%] | 7 (46.7%)<br/>[24.8%, 69.9%] | 5 (33.3%)<br/>[15.2%, 58.3%] | 4 / 4 / 7 / 0 |
| **All Live LLM Cohorts** | **52** | **22 (42.3%)**<br/>[29.9%, 55.8%] | **7 (13.5%)**<br/>[6.7%, 25.3%] | **7 (13.5%)**<br/>[6.7%, 25.3%] | **7 (13.5%)**<br/>[6.7%, 25.3%] | **5 (9.6%)**<br/>[4.2%, 20.6%] | **4 / 7 / 21 / 20** |

**Key Empirical Insights:**
1. **Apply Barrier:** 57.7% (30 of 52) of LLM patches fail at Gate V0 because `git apply` rejects the diff (malformed diff, no valid patch, or hunks that do not match), so none of the 30 reaches compilation (`results/llm_units.csv`: `applied_cleanly` is False for all 30).
2. **Few Verified Repairs:** Of the 32 LLM attempts the project's oracle labelled (`results/oracle_report.jsonl`), 4 are `correct`, all from `gpt-oss-120b`; 7 are `incorrect` and 21 `invalid` (the diff does not apply or the code does not compile). 20 attempts are unlabelled. No attempt by the local `qwen2.5-coder` models is labelled correct.
3. **Safety Shield:** Under B3, AutoImmune rejected **86.5% (45/52)** of the LLM patches before deployment and escalated 2; of the 5 it auto-applied, the oracle labels 2 unsafe.
