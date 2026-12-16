# Figure 1: AutoImmune Closed-Loop System Architecture

> **Correction, 2026-12-17.** Gate times are now the scripted medians per execution from `results/cost/validation_cost.md`; the diff-size limit is 20 lines (`config/decision.yaml`), not 15; the escalation rules name the diagnosed-file check; the rollback restores the run's faulty pre-patch image, with recovery times from `results/rollbacks.csv`; and the deployment is a container swap in a local lab, not canary traffic shifting to production (`pipeline/deploy.py`).

```mermaid
flowchart TD
    subgraph S1["1. Observation & Anomaly Detection"]
        Metrics["Prometheus Scraper<br/>(/actuator/prometheus)"] --> Detector["Incident Detector<br/>(detector.watch)"]
        HealthProbes["HTTP SLA Health Probes<br/>(config/fault_probes.yaml)"] --> Detector
        Detector --> IncidentDoc["Incident Record<br/>(runs/<run_id>/incident.json)"]
    end

    subgraph S2["2. Untrusted LLM Boundary (Stateless)"]
        IncidentDoc --> Provider["Provider Interface<br/>(live / replay / scripted / rule)"]
        Provider --> Prompt["One-Shot LLM Prompt<br/>(Zero Tool Access, Zero Shell)"]
        Prompt --> Model["Code LLM Synthesizer<br/>(Qwen-Coder / GPT-OSS)"]
        Model --> PatchDraft["Candidate Patches<br/>(Unified Diff Format)"]
    end

    subgraph S3["3. Deterministic Validation Pipeline (Air-Gapped Docker)"]
        PatchDraft --> V0["Gate V0: git apply + mvn compile<br/>(Applies & Compiles; scripted median 6.2 s per execution)"]
        V0 -->|Pass| V1["Gate V1: Incident Target Test<br/>(Incident Verification; scripted median 25.4 s)"]
        V1 -->|Pass| V2["Gate V2: Full Regression Suite<br/>(mvn test app suite; scripted median 29.0 s)"]
        V2 -->|Pass| V3["Gate V3: Semgrep AST Security Scan<br/>(Offline Rule Engine; scripted median 7.2 s)"]
        V0 -->|Fail| Reject["REJECT: High Risk<br/>(Quarantined in runs/)"]
        V1 -->|Fail| Reject
        V2 -->|Fail| Reject
        V3 -->|Fail| Reject
    end

    subgraph S4["4. Risk Tiering & Closed-Loop Canary Deployment"]
        V3 -->|Pass| DecisionEngine["Risk Decision Engine<br/>(config/decision.yaml)"]
        DecisionEngine -->|Diff Lines > 20 OR File Outside Diagnosed File OR Sensitive Path| Escalate["ESCALATE: Medium Risk<br/>(Pauses for Operator CLI Signature)"]
        DecisionEngine -->|Diagnosed File Only & At Most 20 Diff Lines & No New Findings| AutoApply["AUTO_APPLY: Low Risk<br/>(Canary Deployment)"]
        AutoApply --> CanaryDeploy["Container Swap to Patched Image<br/>(Previous Image Kept; Local Lab)"]
        CanaryDeploy --> SLACheck{"Canary Health Probe<br/>(Response Time < 2000 ms)"}
        SLACheck -->|SLA Breach| AutoRollback["Automated Container Rollback<br/>(Restores the Run's Faulty Pre-Patch Image;<br/>4.0 / 5.1 / 5.9 s in 3 Staged Rollbacks)"]
        SLACheck -->|Healthy| Promoted["Promoted<br/>(Logged in results/evidence.jsonl)"]
    end
```
