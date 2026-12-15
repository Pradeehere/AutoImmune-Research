# Phase 3 Research and Experiments Audit Report (P10–P15)

## A. Audit Metadata

| Field | Value |
|---|---|
| **Repository** | `AutoImmune` (`c:\Resume-Projects\AutoImmune`) |
| **Git Branch** | `upgrade/phase-01` |
| **Exact HEAD Commit** | `e6ed346e4f5a4cbbc32db615df2ea563aa8b8021` |
| **Audit Date & Time** | 2026-12-08 (UTC+05:30) |
| **Environment** | Windows 11, Python 3.12.1 (`PYTHONPATH=.venv\Lib\site-packages`), Docker Desktop not running |
| **Auditor** | Independent Senior Software Architect / Security & Research-Methodology Auditor |
| **Original Prompt Pack** | `AutoImmune_Final_Upgrade_Prompts/` (`P10`–`P15`) |
| **Pre-existing Working-Tree Changes** | `M tests/test_deploy_tools.py`, `M tools/gate_candidates.py`, `M tools/healthy_watch.py`, `M tools/load.py` |

---

## B. Phase Verdict

**Phase 3 Verdict: INCOMPLETE / PILOT-ONLY (`P10`–`P15` `NOT_STARTED` in `STATUS.md`; Pilot Infrastructure Only).**

While the repository contains substantial **pilot** research tooling (`analyse.py`, `tools/risk_model.py`, `tools/validation_cost.py`, `tools/cluster_statistics.py`, `tools/reproduce_research.py`, `tools/blinded_adjudication.py`, `docs/protocol_v1.md`), `docs/final_upgrade/STATUS.md` (lines 21–26) explicitly records **P10–P15 as `NOT_STARTED`**, and no `PHASE_03_REPORT.md` exists. Crucially:
1. `docs/data_split.json` still has `"held_out_test_faults": []` (empty held-out set!).
2. `docs/label_adjudication.csv` contains **zero** human reviewer rows (`Status: PENDING`).
3. `results/` is **stale** against `results/evidence.jsonl` (`analyse.py --check --quiet` exits 1).
4. Neither `B4`/`B5` runtime policies nor isolated full-gate diagnostic ablation (RQ3) exist.

---

## C. Prompt-by-Prompt Audit

### P10 — Literature review and frozen study protocol

| Field | Details |
|---|---|
| **Prompt ID and name** | `P10` — Literature gap verification and preregistered study |
| **Required functionality** | Verified literature review & gap analysis; RQ1–RQ3; preregistered multi-project study protocol (30–50 fault clusters); frozen data split with held-out faults; frozen evaluation metrics & configuration. |
| **Implementation location** | Pilot artifacts: `docs/protocol_v1.md`, `docs/data_split.json` (lines 1–7), `docs/research/related_work.md`, `docs/research/RESEARCH_GAP_ANALYSIS.md`, `docs/research/EXPERIMENT_PROTOCOL.md`. |
| **Evidence** | `docs/data_split.json:4-6` explicitly states `"development_faults": ["F01", "F04", "F06"], "held_out_test_faults": []`. `STATUS.md:21` (`NOT_STARTED`). |
| **Verification performed** | Read `docs/data_split.json`, `docs/research/related_work.md`, and `docs/research/RESEARCH_GAP_ANALYSIS.md`. |
| **Actual result** | Pilot `protocol_v1.md` exists, but no frozen multi-project study protocol for P11–P15 exists, and `held_out_test_faults` is empty. Also, local `docs/research/references.bib` had stale metadata for Zhang et al. (2024) (`year 2023`, wrong page range) as caught during independent verification. |
| **Missing requirements** | Multi-project held-out data split, preregistered sample-size/stopping criteria, and frozen P10 study protocol. |
| **Status** | `PARTIAL` |

### P11 — Benchmark and new candidate collection

| Field | Details |
|---|---|
| **Prompt ID and name** | `P11` — External benchmarks and controlled live collection |
| **Required functionality** | External benchmark integration (e.g., Defects4J / external deployable service); 30–50 distinct fault clusters; two accessible LLM families × 3 calls; planned-vs-executed accounting; strict separation of live, replay, and scripted cohorts. |
| **Implementation location** | Pilot faults only: `faults/F01`–`F09`, `F11`–`F13` (12 local `order-service` fault dirs; `F10` absent); `tools/evaluate_models.py`, `results/live_multimodel_eval.jsonl`. |
| **Evidence** | `Get-ChildItem faults` confirms only 12 local `order-service` fault directories; `00_READ_FIRST.md:13` notes 222 pilot evidence rows across 7 fault IDs. `STATUS.md:22` (`NOT_STARTED`). |
| **Verification performed** | Listed `faults/` directory; inspected `README.md` and `STATUS.md`. |
| **Actual result** | No external benchmark (Defects4J or external deployable service) or confirmatory multi-project LLM candidate collection has been executed. |
| **Missing requirements** | External benchmark harness, second onboarded service, confirmatory multi-model live collection, and planned-vs-executed ledger. |
| **Status** | `FAILED` (Missing implementation; `NOT_STARTED`) |

### P12 — Independent oracle and blind adjudication

| Field | Details |
|---|---|
| **Prompt ID and name** | `P12` — Independent oracle and two-person blind review |
| **Required functionality** | Two-person independent blind human review; disagreement adjudication; Cohen's $\kappa$; protected reference fixes & evaluator-only labels; adjudicated dataset integrity. |
| **Implementation location** | Tooling exists: `tools/oracle.py`, `tools/blinded_adjudication.py`, `docs/research/reviewer_handoff/` (`REVIEWER_A_SCORING_SHEET.csv`, `REVIEWER_B_SCORING_SHEET.csv`), `docs/label_adjudication.csv` (lines 1–3). |
| **Evidence** | `docs/label_adjudication.csv:1-3` has **only header + 2 comment lines (`Status: PENDING`)**; `FINAL_RESEARCH_COMPLETION_REPORT.md:32` states `BLOCKED on external human software engineering reviewers`. `STATUS.md:23` (`NOT_STARTED`). |
| **Verification performed** | Read `docs/label_adjudication.csv` and `FINAL_RESEARCH_COMPLETION_REPORT.md` (without inspecting `hidden_tests/` or `labels.json`). |
| **Actual result** | Blinded review tooling and unit tests (`tests/test_blinded_adjudication.py`, `tests/test_oracle.py`) exist, but **zero** human adjudications have been completed. |
| **Missing requirements** | Completed scoring sheets from 2 independent human reviewers, computed Cohen's $\kappa$, and adjudicated ground-truth dataset. |
| **Status** | `BLOCKED` (Awaiting real external human reviewers) |

### P13 — RQ1 policy evaluation

| Field | Details |
|---|---|
| **Prompt ID and name** | `P13` — RQ1 deployment policies review and risk trade-offs |
| **Required functionality** | Paired policy comparisons (`B0`–`B3` + `B4`/`B5`) on identical held-out LLM candidates; UDR, unsafe escapes, HIR, FRR, coverage, cluster-robust uncertainty; strict cohort separation. |
| **Implementation location** | Pilot scripts: `analyse.py`, `tools/reproduce_research.py` (`reproduce-research-v2`), `tools/cluster_statistics.py`. |
| **Evidence** | `analyse.py --check --quiet` exits **1 (`STALE`)**; `reproduce_research.py` evaluates pilot `B0`–`B3` only; `STATUS.md:24` (`NOT_STARTED`). |
| **Verification performed** | Ran `analyse.py --check --quiet`; inspected `tools/reproduce_research.py` and `PHASE_01_REPORT.md`. |
| **Actual result** | Pilot `B0`–`B3` analysis code exists (`analyse-v2`), but published `results/` is stale, `B4`/`B5` policies do not exist, and no held-out LLM evaluation has occurred. |
| **Missing requirements** | Held-out LLM cohort evaluation, `B4`/`B5` policy comparison, and cluster-robust uncertainty persisted to research CSVs (`RESEARCH-VERSIONS-6`). |
| **Status** | `PARTIAL` |

### P14 — RQ2 risk estimation and conservative B4

| Field | Details |
|---|---|
| **Prompt ID and name** | `P14` — RQ2 probability from validation evidence |
| **Required functionality** | Pre-deployment evidence-based risk prediction; grouped/out-of-sample evaluation; calibration, Brier score, log loss, AUC; baseline comparators; frozen conservative `B4` policy without test-label leakage. |
| **Implementation location** | `tools/risk_model.py` (lines 1–60: `logistic-l2-v1`, offline analysis only). |
| **Evidence** | `tools/risk_model.py:11-12`: *"Offline analysis only. It does not change the decision engine... and its output is never used to deploy anything."* `tests/test_risk_model.py` and `tests/test_risk_cost_p01.py` pass. `STATUS.md:25` (`NOT_STARTED`). |
| **Verification performed** | Inspected `tools/risk_model.py` and ran non-Docker pytest (`test_risk_model.py`, `test_risk_cost_p01.py`). |
| **Actual result** | Offline pilot risk estimator (`base_rate`, `gate_table`, `logistic`) exists and passes unit tests on pilot data, but **runtime/frozen `B4` policy** and held-out grouped evaluation do not exist. |
| **Missing requirements** | Frozen `B4` policy artifact, held-out grouped evaluation, and OOD abstention verification. |
| **Status** | `PARTIAL` |

### P15 — RQ3 validation cost and ablation

| Field | Details |
|---|---|
| **Prompt ID and name** | `P15` — RQ3 gate safety benefit and validation cost |
| **Required functionality** | Per-gate execution cost & resource measurements; sequential first-stop analysis; **isolated full-gate diagnostic ablation** on a common candidate population; incremental catches per gate-minute. |
| **Implementation location** | `tools/validation_cost.py` (lines 1–46: `cost-v2`). |
| **Evidence** | `tools/validation_cost.py:14-15`: *"The pipeline stops a patch at its first non-passing gate... Whether a later gate would also have caught it is unknown, because later gates never ran."* `STATUS.md:26` (`NOT_STARTED`). |
| **Verification performed** | Inspected `tools/validation_cost.py` and ran `tests/test_validation_cost.py` via pytest. |
| **Actual result** | Sequential first-stop cost analysis (`cost-v2`) exists on pilot data, but **isolated full-gate diagnostic ablation** (running all gates independently without fail-stop) and CPU/memory resource measurements do not exist. |
| **Missing requirements** | Full-gate ablation dataset/runner, per-gate CPU/memory resource logging, and held-out Pareto trade-off curves. |
| **Status** | `PARTIAL` |

---

## D. Acceptance Criteria Matrix

| Criterion | Expected behaviour | Actual evidence | Status | Evidence path |
|---|---|---|---|---|
| **P10.1** Frozen multi-project study protocol & split | Held-out fault set populated and protocol frozen | `held_out_test_faults: []` in `data_split.json` | `FAIL` | `docs/data_split.json#L4-L6` |
| **P11.1** External benchmark & confirmatory LLM collection | 30–50 fault clusters, external repo, 2 LLM families | Only 12 local `order-service` faults; no external benchmark | `FAIL` | `faults/`, `STATUS.md:22` |
| **P12.1** Two-person blind human adjudication | Completed blind scoring + Cohen's $\kappa$ | `label_adjudication.csv` empty (`Status: PENDING`) | `BLOCKED` | `docs/label_adjudication.csv#L1-L3` |
| **P13.1** Paired `B0`–`B5` policy evaluation on held-out set | Held-out `B0`–`B5` comparison with cluster uncertainty | Pilot `B0`–`B3` only; `results/` stale (`analyse.py --check` exit 1) | `FAIL` | `analyse.py`, `tools/reproduce_research.py` |
| **P14.1** Out-of-sample risk model & conservative `B4` | Calibrated predictor + frozen `B4` on held-out data | Offline pilot `risk_model.py` only; no `B4` policy | `FAIL` | `tools/risk_model.py#L8-L43` |
| **P15.1** Sequential cost + full-gate diagnostic ablation | First-stop cost + non-fail-stop ablation on common set | Sequential first-stop `cost-v2` only; no ablation | `FAIL` | `tools/validation_cost.py#L13-L19` |

---

## E. Test and Integration Results

- **Research Unit Tests (part of `pytest -m "not docker"`):** `test_analyse.py`, `test_analyse_p01.py`, `test_blinded_adjudication.py`, `test_cluster_statistics.py`, `test_oracle.py`, `test_reproduce_research.py`, `test_risk_model.py`, `test_risk_cost_p01.py`, `test_validation_cost.py` **all passed** (newly executed 2026-12-08).
- **Results Freshness (`python analyse.py --check --quiet`):** **Exit 1 (`STALE`)** — 14 CSV/MD files in `results/` do not match current `analyse-v2` outputs.
- **Live Multi-Model / Confirmatory Collection:** `NOT_RUN` (no P11 collection executed).

---

## F. Defects and Gaps

1. **Empty Held-Out Set (Critical):** `docs/data_split.json` has zero held-out faults; all research results remain development-set pilot numbers.
2. **Human Adjudication Blocked (Critical):** `docs/label_adjudication.csv` has zero human annotations (`BLOCKED` on external reviewers).
3. **Published `results/` Stale (High):** `analyse.py --check` fails (exit 1) because `results/` still holds pre-P01 v1 outputs.
4. **No `B4`/`B5` Policy or Full-Gate Ablation (High):** RQ1 (`B4`/`B5`), RQ2 (runtime `B4`), and RQ3 (full-gate ablation) upgrade deliverables are absent.
5. **Silent Version Mixing in `risk_model.py` / `validation_cost.py` (`RESEARCH-VERSIONS-2`, Medium):** Offline tools do not record or warn when pooling `gates-v1` and `gates-v2` rows.

---

## G. Final Phase Verdict

- **Total prompts in phase:** 6 (`P10`–`P15`)
- **VERIFIED_CANDIDATE:** 0
- **PARTIAL:** 4 (`P10`, `P13`, `P14`, `P15` — pilot tools exist; upgrade scope not started)
- **FAILED:** 1 (`P11` — missing external benchmarks & confirmatory collection)
- **BLOCKED:** 1 (`P12` — awaiting external human reviewers)
- **Not adequately tested:** Held-out evaluation, `B4` policy, and full-gate ablation have 0 tests.
- **Most important outstanding work:** Complete P12 human adjudication, define held-out external fault clusters (P10/P11), regenerate `results/` with owner approval, implement `B4` (P14) and full-gate ablation (P15), and run confirmatory RQ1–RQ3 evaluations.
- **Can Phase 3 be considered complete?** **No.**
