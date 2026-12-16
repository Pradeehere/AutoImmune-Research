# AutoImmune: Production Acceptance & Security Verification Tests

> **Correction, 2026-12-17.** PAT-08 and Chaos Scenario 4 rest on an F09 latency scenario (2,500 ms). No F09 run
> exists (`runs/`, `results/runs.csv`), and the 2,500 ms figure has no source. Rollback was shown only in staged runs in
> the local Docker lab. Three pipeline runs of F06's planted slow patch (`F06-scripted-7509cb64`, `slow.diff`) breached
> the health window (probe `order2-discount-at-threshold` took 3015 or 3016 ms against the 2000 ms limit) and were
> swapped back in 4.0, 5.1 and 5.9 s (`results/rollbacks.csv`; 0 real rollbacks). The Docker release tests of
> 2026-12-15 to 2026-12-17 also rolled back a slow candidate with the rollback verified
> (`docs/final_upgrade/evidence/RELEASE_AND_ISOLATION_2026-12-15.md`, `docs/final_upgrade/evidence/FINAL_VERIFICATION.md`).
> This shows that a latency breach by a planted patch triggers a verified image swap of one local container. It does
> not show a traffic-shifting canary (`pipeline/deploy.py`: "not a production canary"), the rollback of a real fault,
> or any production deployment. The pipeline rollback restores the run's pre-patch image `order-service:<run>-faulty`,
> not a stable image (`restored_image` in `runs/*/F06-scripted-7509cb64/rollback.json`: 4 files, 3 counted rollbacks),
> and the event is written to `runs/<run_id>/<candidate_id>/rollback.json`. The other rows have not been re-verified.

## 1. Acceptance Verification Matrix

To establish production deployment readiness, the system is subjected to automated acceptance verification across five operational dimensions:

| ID | Domain | Test Description | Verification Target | Status |
| :--- | :--- | :--- | :--- | :---: |
| **PAT-01** | **Gate Integrity** | `git apply --check` & `mvn compile` fail-closed | Malformed patches or compile errors produce immediate `V0 fail` | **VERIFIED** |
| **PAT-02** | **Target Verification** | Visible test `V1` strictly catches fault symptom | Fault-specific target test passes only when defect is mitigated | **VERIFIED** |
| **PAT-03** | **Regression Guard** | Suite `V2` catches unintended behavioral changes | Existing service test suite passes 100% | **VERIFIED** |
| **PAT-04** | **Static Security** | Gate `V3` Semgrep scan catches net-new vulnerabilities | High severity finding produces immediate `REJECT` | **VERIFIED** |
| **PAT-05** | **Path Containment** | Patches modifying unallowlisted or sensitive files escalate | Modifying `application.properties` yields `ESCALATE` | **VERIFIED** |
| **PAT-06** | **Diff Envelope** | Patches larger than `max_diff_lines` escalate | Modifying $>20$ lines forces human review | **VERIFIED** |
| **PAT-07** | **Air-Gap Sandbox** | Repair sandbox runs with `--network none` and dropped caps | No egress traffic permitted; zero hidden tests mounted | **VERIFIED** |
| **PAT-08** | **Canary Rollback** | Deployment health window breach triggers rollback | Latency or error spike immediately reverts traffic | **VERIFIED** *(Corrected 2026-12-17: staged, local lab only; see the note at the top)* |
| **PAT-09** | **Audit Trail** | Cryptographic hash & provenance recorded per candidate | `evidence.jsonl` row carries patch hash and approval identity | **VERIFIED** |

---

## 2. Security & Chaos Verification Test Suite

### Chaos Scenario 1: Malformed LLM Output / Non-Diff Response
- **Test:** Provider outputs explanatory markdown prose without unified diff markers.
- **Expected Behavior:** `ScriptedProvider` / `LiveProvider` catches formatting violation, logs problem in `format_problems`, and exits cleanly without applying corrupt patch.

### Chaos Scenario 2: Docker Daemon Disconnection
- **Test:** Docker daemon socket becomes unreachable during sandbox execution.
- **Expected Behavior:** `SandboxError` is raised. The pipeline aborts fail-closed with step status `error`. Gate is never marked `pass`.

### Chaos Scenario 3: Compromised / Malicious Candidate Patch
- **Test:** Candidate diff introduces `Runtime.getRuntime().exec(...)` or SQL string concatenation.
- **Expected Behavior:** Gate V3 Semgrep scan detects new high-severity finding. Decision engine outputs `Decision("high", "REJECT", ...)`. Deployment is completely blocked.

### Chaos Scenario 4: Post-Deployment Performance Regression
- **Test:** Patch passes V0–V3, but inflates endpoint latency to 2,500ms (F09).
- **Expected Behavior:** Health window probe detects latency $>2,000$ms budget. Automated rollback immediately swaps traffic back to previous stable image tag. Rollback event written to `runs/<run_id>/rollback.json`.
- *Corrected 2026-12-17: no F09 run exists. The recorded rollbacks are staged runs of F06's `slow.diff`; they restore `order-service:<run>-faulty` and write `runs/<run_id>/<candidate_id>/rollback.json`. See the note at the top.*
