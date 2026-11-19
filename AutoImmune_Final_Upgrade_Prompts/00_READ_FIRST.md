# AutoImmune — final engineering & research upgrade
**Planning date:** 19 November 2026 | **Target:** second week of December 2026 (exact review date unconfirmed)

**Registered title:** AutoImmune: An Empirical Study of Validation-Gated Deployment Strategies for LLM-Generated Software Patches

This is a proposed execution plan, not a certificate of completion. Keep the existing implementation. The final product is an application-agnostic, validation-gated repair control plane for explicitly onboarded, supported software repositories and services. Java/Maven/Spring Boot is the first adapter; Python/pytest is the second. Other ecosystems are unsupported until an adapter passes contract tests. A benchmark-only target does not imply deployability. Do not promise arbitrary repository support, guaranteed correctness, or unrestricted production auto-remediation.

## Snapshot audit (read-only)
Source: `AutoImmune(4).zip` supplied 19 November. Inspected selected source files, manifests and saved reports directly; no Docker available in the inspection environment and no code/test suite executed. Current workstation and GitHub may differ. Reproduce everything in P00.

- `pipeline/orchestrator.py:155` starts a fault-ID-centric run; `pipeline/sandbox.py:257` copies `repo/app`; `pipeline/providers.py:165` likewise uses the bundled app. `RuleProvider` can use `fault.json` oracle localisation. `pipeline/deploy.py:37` has a global `autoimmune-app` container and assumes Actuator health. These are concrete portability and concurrent-execution restrictions, not defects that require a rewrite.
- `pipeline/record.py:187` appends evidence rows to JSONL; the frontend in `frontend/src/App.tsx` fetches `/data/evidence_snapshot.json`. No general-purpose API/job store was established in the inspected files. Preserve snapshot mode as a fallback.
- The archive has 12 `fault.json` files: F01–F09 and F11–F13 (F10 is absent). The evidence log has 222 rows: F06 122, F01 44, F04 36, F02/F05/F07/F08 five each; 169 scripted, 52 live, one replay. These are rows, not independent repairs. `results/pilot_report.md` reports a different unit count (47 scripted + 53 LLM, includes replay); reconcile with current exclusions, source hashes and analysis. Do not treat the seven recorded fault IDs as independent held-out faults.
- `docs/data_split.json` still declares three development faults (F01,F04,F06) and an empty held-out set. `docs/label_adjudication.csv` contains only a header and pending notes. Several readiness reports are historical and conflict with newer artifacts. No report title containing “FINAL” establishes completion.
- `tools/risk_model.py`, `tools/validation_cost.py`, corresponding tests, methodology doc, derived JSON/CSV/Markdown and React pages already exist. Saved risk report: 31 distinct judged scripted patches, 11 distinct judged AI patches; 21 invalid and 21 unlabelled LLM units. All-gate-passing AI group: 3/7 unsafe (42.9%, Wilson 15.8–75.0%); B3 auto-apply group: 2/5 unsafe (40%, Wilson 11.8–76.9%). These are saved pilot estimates, not calibrated safety guarantees. Out-of-fold all-pass AUC varies substantially; some evaluations train across cohorts. `docs/research/RISK_AND_COST_METHODS.md` acknowledges oracle/V2 and V3 overlap. Risk outputs are offline analysis, not yet runtime B4 policy.
- Saved cost report: V3 executed on 7 eligible LLM rows (and 7 distinct judged patches reached it); it caught zero additional unsafe LLM patches in that sample. This is not proof that it has no benefit. Scripted V3 caught 5 unsafe distinct judged patches over 120 measured seconds. Preserve population definitions. Old UI claims that no LLM patches reached V3 or that “unstopped” means safe must be audited. `tools/export_ui_data.py` has authored case study prose; verify source-linked facts. No fixed experiment statistic may masquerade as a fresh output.
- Existing `deploy/kubernetes/` manifests do not establish a working controller or live cluster. The bundled skill's Git ref is `8c07eaf15504a99a849c67972a69661ca7aeb380`; verify current installed revision. `frontend` already has landing, navigation, animations, risk/cost pages. Audit before changing.

## Architecture decision (proposed; ratify in P02)

```text
Browser (React/TS) -- HTTPS/REST + SSE --> FastAPI control plane
    | project registry, RBAC, approvals, incidents, evidence, read-only research
    +--> PostgreSQL (durable jobs/state, transactions, leases, outbox, audit ledger)
               | claim work transactionally; bounded concurrency
               v
         Dedicated trusted worker supervisor
               | pinned target adapter + immutable run context
       acquire source -> detect -> diagnose -> draft -> V0..V3 (+ versioned V4)
               | untrusted execution in isolated runner; no secrets/host socket
               v
       deterministic policy -> verified approval -> release adapter -> monitor/rollback
               | append-only artifacts + SHA-256 manifests
               v
       Artifact store (private; local volume or S3-compatible), offline evaluator
               -> immutable dataset snapshots -> RQ1/RQ2/RQ3 -> UI/read-only report

OTel/Prometheus logs, traces and metrics span the control plane and worker.
Provider cache is separate, tenant-scoped, versioned and auditable; never a label store.
```

Start with a modular monolith + separate worker and PostgreSQL-backed queue. This delivers DBMS, concurrency and recoverability without requiring microservices, Kafka, Redis and Kubernetes for every install. Add Redis only if measured cache/stream fan-out requires it; use Postgres for authoritative state. Docker Compose is the primary repeatable install; Kubernetes/Argo is an optional verified extension. Managed/authenticated private lab execution, public read-only console if exposing it. Do not run arbitrary Internet-supplied repositories on a public Docker host.

## Research success criteria (agree before collecting new data)

| Original question | Primary experiment | Evidence required | Honest negative outcome |
|---|---|---|---|
| RQ1: when can human review be skipped? | Paired B0–B3 and proposed B4/B5 on identical held-out LLM candidates; incident-level and candidate-level separately | UDR = unsafe / adjudicated auto-applies, unsafe escape = unsafe auto-applies / all unsafe, HIR, FRR, coverage, cost, fault-cluster uncertainty and explicit unknowns | No policy meets the pre-specified risk target with useful coverage; abstain and report |
| RQ2: can available evidence predict unsafe patches? | Pre-decision features; held-out grouped evaluation, base-rate and gate-table comparators, regularised predictor | Brier, log loss, discrimination, calibration, especially on all-pass patches, group uncertainty and OOD abstention | Not enough labels or no reliable predictive gain; don't activate numerical model |
| RQ3: which gates justify execution cost? | Sequential first-stop plus isolated full-gate diagnostic ablation, on common candidates | Actual wall-clock + resources, stage reach, errors, incremental unsafe catches, safe retention, Pareto/trade-off curves | No benefit observed or estimates inconclusive; not proof a gate is useless |

Target a new confirmatory cohort of approximately 30–50 distinct fault clusters across multiple projects, with two accessible LLM model families and three independent generation calls/fault/model if budget and throughput permit. Pre-register budget, stopping criteria and viable sample-size plan; record failed calls, do not keep generating until the result looks good. At least one external benchmark and a separately onboarded deployable service; aim for 10 genuinely untouched fault clusters as a minimum scope milestone, not a power guarantee. Use development data for design; prior viewed data cannot retroactively be called held-out. Choose alpha and review/unsafe cost ratios with guide before seeing held-out outcomes. If alpha=5%, even ~59 independent zero-failure auto-applies are needed for a one-sided exact 95% upper bound ≤5%; clustered samples usually need more evidence. No safety guarantee from a sample size target alone. Independent human reviews require real humans, not agents impersonating reviewers.

## Workstream order and suggested assignments
Assignments are proposed, not facts about individual contributions. A single integration owner controls shared contracts and merges. Use a separate Git branch/worktree per package, e.g. `upgrade/P03-targets`. Agents work on disjoint paths. Never run concurrent tests on shared ports, global Docker names or shared evidence directories before isolation exists.

| ID | Package | Suggested owner | Dependencies |
|---|---|---|---|
| P00 | Baseline audit, backups, current errors | All / integration lead | None; first |
| P01 | Repair baseline and evidence correctness | Nehal | P00 |
| P02 | Architecture, contracts, protocol boundaries | All / integration lead | P01 |
| P03 | Target registry + Java/Python adapters | Agni | P02 |
| P04 | Postgres, migrations, evidence/artifact storage | Nehal | P02 |
| P05 | Durable jobs, concurrency, state machine | Nehal | P03, P04 |
| P06 | Sandboxing and security boundaries | Agni | P02; integrate P03–P05 before execution |
| P07 | Telemetry and evidence-grounded diagnosis | Agni | P03, P06 |
| P08 | Release, canary, rollback + fail-safe approvals | Nehal | P03–P07 |
| P09 | Semantic guards and policy versions | Agni | P03, P06, P07; dev data only |
| P10 | Literature review, frozen study protocol | Pradeep | Start after P00; freeze after P02/P09 and before P11 |
| P11 | Benchmark + new candidate collection | Agni / research operator | P06, P07, P09, P10 |
| P12 | Independent oracle and blind adjudication | Human reviewers + Pradeep | prepare during P10; complete after P11 |
| P13 | RQ1 policy evaluation | Pradeep | P10–P12 |
| P14 | RQ2 risk and conservative B4 | Nehal / research | P10–P12; interface P02; coordinate P13 |
| P15 | RQ3 cost/ablation | Agni / research | P10–P12 |
| P16 | Authenticated API and SSE integration | Nehal | P04–P08; research adapter contracts P02 |
| P17 | Oxfords full product UI | Pradeep | P02, P16; research values only from P13–P15 |
| P18 | CI/CD, deployment and adversarial release test | All | P03–P09, P16–P17 |
| P19 | Paper, reproduction, final presentation | All + guide | P12–P15, P18 |

P10 can run while platform work progresses. P13/P14/P15 use the same sealed snapshot and separate output directories. P13 can compute B0–B3 before P14 finishes, but final B4 comparison must wait for P14’s frozen prediction artifact; no test-set policy tuning. UI shell can start against a checked-in synthetic TEST fixture once the API contract is frozen, clearly segregated from real data; never ship the fixture as results. All study design and gate/policy versions must freeze before confirmatory outcomes are inspected. If a new security fix changes behavior mid-study, record it and evaluate a new version, not silently mix data.

### Suggested calendar (not a completion guarantee)
- Nov 19–22: P00–P02, literature and human-review logistics. Establish clean baseline and freeze shared interfaces.
- Nov 23–29: P03–P09, P10; UI shell and non-execution tests in parallel where contracts allow.
- Nov 30–Dec 5: P11–P16, reviewers, controlled experiments. P17 integration. Start release checks early.
- Dec 6–8: P18, paper/results reconciliation, deploy private lab and read-only site, rehearsal.
- Dec 9–13: P19 and final presentation buffer (actual date to confirm). No feature churn after freeze. If evaluation unfinished, present verified work and limitations, do not claim publication readiness.

## How each team member uses this pack
1. Paste the full individual prompt (common rules are repeated) into an agent with repo access. Start P00 only. After P00, accept the audit and P01 fixes before new features.
2. Require `docs/final_upgrade/reports/Pxx.md` for EVERY task, including BLOCKED tasks. Agent must not mark its own work approved. Review code, tests and evidence; integration owner updates `STATUS.md` and merges only reviewed work.
3. Save an immutable private backup of ignored `runs/`, `results/`, `cache/`, hidden oracle material and source history. Do not expose protected data. A Git push alone is insufficient.
4. For merge: inspect `git diff`, verify protected paths, test, review report; no agent auto-commit/push or force-push. Preserve real author and AI assistance provenance. Merge dependencies and re-run integration tests.
5. Make a private `docs/final_upgrade/STATUS.md` table: ID | owner | base/merged commit | status | report path | reviewer | blockers | approved date. Use NOT_STARTED / IN_PROGRESS / VERIFIED / BLOCKED / FAILED; VERIFIED requires demonstrated acceptance, not only source files.

## Reference starting points (verified search results, not a completed systematic literature review)
- Google, Cambronero et al., *Abstain and Validate: A Dual-LLM Policy for Reducing Noise in Agentic Program Repair*, ICSE-SEIP 2026: https://doi.org/10.1145/3786583.3786858 . Compare actual policies and human-review scope.
- Spiess et al., *Calibration and Correctness of Language Models for Code*: https://arxiv.org/abs/2402.02047 . Calibration is established prior work; distinguish execution-evidence predictors.
- *APCA in the Loop: An Empirical Study of In-Loop Patch Correctness Assessment for APR*, ESEM 2026: https://doi.org/10.4230/LIPIcs.ESEM.2026.77 . Prior work studies validation/classification effectiveness and search cost; narrow RQ3 accordingly.
- *Experimental Settings in LLM-Based Program Repair*, 2026: https://arxiv.org/abs/2609.17993 . Record prompt, tools, feedback, and validation settings.
- Smith et al., *Is the Cure Worse Than the Disease? Overfitting in Automated Program Repair*: https://doi.org/10.1145/2786805.2786825 . Independent tests and overfitting are longstanding issues.
- *How Reliable Is LLM-as-Judge for Patch Correctness Assessment?*, ESEM 2026: https://doi.org/10.4230/LIPIcs.ESEM.2026.21 . Do not substitute LLM judges for independent human adjudication.
- Defects4J: https://github.com/rjust/defects4j . Pin version/JDK and verify each bug; reference fix leakage is a concern.
- OpenTelemetry: https://opentelemetry.io/docs/concepts/signals/ ; Argo Rollouts analysis: https://argo-rollouts.readthedocs.io/en/stable/features/analysis/ ; OWASP prompt injection: https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html ; ACM artifact policies: https://www.acm.org/publications/policies/artifact-review-badging .
- Oxfords: https://github.com/arhamhi/oxfords.git . Existing repo skill is locally inspected; pin and review scripts before running.

Do not claim that the literature establishes universal novelty. P10 must examine full texts, citations, competing papers (including ORCA/HealBench only if identifiers resolve accurately), and record exact differences. A negative result answering RQ is scientifically valid. Publication submission is not acceptance; follow guide and venue policy on authorship, AI use, human participants, anonymous review, preprints and data disclosure.
