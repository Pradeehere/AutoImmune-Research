# Figure 3: Candidate Survival Funnel Through Validation Gates

> **Correction, 2026-12-17.** The 30 Gate V0 stops are `git apply` failures, not compilation failures (`results/llm_units.csv`), and their V0 time is not measured. The escalation reasons, the deployment count (21 deployed rows across 16 runs, not 13 deployments) and the rollbacks (3 staged, 0 real, recovery 4.0, 5.1 and 5.9 s, not 2 rollbacks in 5.0 s) were corrected to the decision records, `results/deployments.csv` and `results/rollbacks.csv`.

Survival funnel across all 99 primary candidate units evaluated in AutoImmune (47 Scripted mechanism checks and 52 Live LLM attempts; corrected 2026-12-17: a cache replay of an earlier live patch is counted once):

```mermaid
flowchart TD
    Total["All Candidate Units Evaluated: 99 (100.0%)"] --> V0["Gate V0 Pass: 69 (69.7%)"]
    Total -.->|Failed git apply: 30 LLM| StopV0["Stopped at V0 (30.3%)"]
    
    V0 --> V1["Gate V1 Pass: 45 (45.5%)"]
    V0 -.->|Failed Target Test: 24 (9 Scripted, 15 LLM)| StopV1["Stopped at V1 (24.2%)"]
    
    V1 --> V2["Gate V2 Pass: 36 (36.4%)"]
    V1 -.->|Failed Regression Suite: 9 Scripted| StopV2["Stopped at V2 (9.1%)"]
    
    V2 --> V3["Gate V3 Pass: 28 (28.3%)"]
    V2 -.->|Failed Semgrep AST Scan: 8 Scripted| StopV3["Stopped at V3 (8.1%)"]
    
    V3 --> Scope["Scope Evaluation: 28 Surviving Candidates"]
    Scope -.->|File Outside Diagnosed File (4) / Sensitive Path (3), 0 Large Diff: 5 Candidates| Escalate["ESCALATE to Human: 5 (5.1%)"]
    Scope --> AutoApply["AUTO_APPLY Decisions: 23 (23.2%)"]
    
    AutoApply --> Canary["Canary Health Evaluation<br/>(21 Deployed Rows Across 16 Runs,<br/>incl. 3 Human-Approved Escalations)"]
    Canary -.->|Breached 2000ms SLA: F06 slow| Rollback["Canary Rollback Triggered<br/>(3 Staged Rollbacks, 0 Real)"]
    Canary --> Promoted["Healthy Canary Window Verified: 15 Promoted Rows<br/>(3 Further Rows Unknown: Contaminated Window)"]
```

### Key Statistical Funnel Observations
1. **Apply Interception:** Gate V0 filters 30 of 99 candidates (30.3%, all from LLM synthesis): every one of the 30 diffs failed `git apply`, and none failed compilation, so no test gate ran on them. The apply check on the host is not timed (`results/first_stop.csv` records 0.0 or 0.1 s of V0 time for these units).
2. **Regression Interception:** Gate V2 intercepts 9 candidates (9.1%) that fixed the immediate incident but broke pre-existing endpoints.
3. **Security Interception:** Gate V3 intercepts 8 candidates (8.1%) that passed all functional tests but introduced static AST vulnerabilities.
4. **Scope Escalation:** Risk rules pause 5 candidates (5.1%) for human review: 4 touch a file outside the diagnosed file and 3 touch a sensitive path (`application.properties`); none was escalated for diff size.
5. **Decisions vs. Deployments:** 23 candidate units received `AUTO_APPLY` decisions (18 Scripted, 5 LLM). Deployment ran for 21 candidate rows (18 Scripted, 3 LLM) across 16 runs, including 3 escalated rows a human approved at the CLI; 15 were promoted, 3 rolled back and 3 are unknown (contaminated health window in run `f06-rule-scripted-20261111t165633z`) (`results/deployments.csv`). All 3 rollbacks are staged, on the planted slow candidate `F06-scripted-7509cb64`: post-deployment probing detected the latency breach (probe `order2-discount-at-threshold` at 3015-3016 ms against the 2000 ms limit, `runs/<run_id>/F06-scripted-7509cb64/rollback.json`: 4 files, 3 counted rollbacks, the fourth from the contaminated run) and restored the run's faulty pre-patch image in 4.0, 5.1 and 5.9 s. There were 0 real rollbacks (`results/rollbacks.csv`).
