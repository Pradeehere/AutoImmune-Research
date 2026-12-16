# Figure 2: AutoImmune Risk Tiering & Decision Logic

> **Correction, 2026-12-17.** The diff-size limit is 20 lines (`config/decision.yaml`), not 15. There is no file-count rule: the "Files Modified == 1" node was replaced by the rule that exists, a changed file outside the diagnosed file, and the duplicate diagnosed-file node was removed. The V0 and V3 reject labels now match what the gates check, and the rollback time is the measured 4.0-5.9 s in 3 staged rollbacks (`results/rollbacks.csv`), not 5.0 s.

```mermaid
flowchart TD
    Start["Candidate Patch Generated"] --> V0Check{"Gate V0: git apply && mvn compile?"}
    V0Check -->|Fail| R0["REJECT (Patch Does Not Apply or Does Not Compile)"]
    V0Check -->|Pass| V1Check{"Gate V1: Visible Target Test Passes?"}
    
    V1Check -->|Fail| R1["REJECT (Ineffective: Fails Incident Fix)"]
    V1Check -->|Pass| V2Check{"Gate V2: Full Regression Suite Passes?"}
    
    V2Check -->|Fail| R2["REJECT (Regressive: Breaks Existing Suite)"]
    V2Check -->|Pass| V3Check{"Gate V3: Semgrep AST Security Scan Clean?"}
    
    V3Check -->|New High Severity Finding| R3["REJECT (Insecure: New High-Severity Semgrep Finding)"]
    V3Check -->|Pass| Scope1{"Diff Line Count <= 20?"}
    
    Scope1 -->|No: Large Diff| E1["ESCALATE (Diff Size Limit Exceeded)"]
    Scope1 -->|Yes| Scope2{"All Changed Files == Diagnosed File?"}
    
    Scope2 -->|No: File Outside Diagnosed File| E2["ESCALATE (File Scope Mismatch)"]
    Scope2 -->|Yes| Scope3{"Modified File Resides in Sensitive Path?"}
    
    Scope3 -->|Yes: application.properties| E3["ESCALATE (Sensitive Infrastructure Config)"]
    Scope3 -->|No| Auto["AUTO_APPLY (Eligible for Canary Deployment)"]
    
    Auto --> Canary{"Canary SLA Health Window (Latency < 2000 ms)"}
    Canary -->|Breach| Rollback["Automated Rollback (4.0-5.9 s in 3 Staged Rollbacks)"]
    Canary -->|Healthy| Promoted["Promoted"]
```

The ESCALATE checks are not applied in order: `pipeline/decide.py` checks every rule and records each reason that applies. Not drawn: a new lower-severity Semgrep finding and diagnosis samples that disagree also escalate, and since decide-v3 (2026-12-17) so does an overfitting check that flags the patch or did not pass.
