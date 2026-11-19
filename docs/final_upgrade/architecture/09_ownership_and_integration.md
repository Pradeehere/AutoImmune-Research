# 09 Ownership, integration sequence, frozen interfaces and AGENTS.md review

> **Status: PROPOSED for P02 integration sign-off. Nothing here is approved.** Written 2026-11-19 by an AI agent for package P02. Owners are the *suggested* owners from `AutoImmune_Final_Upgrade_Prompts/00_READ_FIRST.md` (Nehal, Agni, Pradeep). They are proposals, not facts about who does or did the work, until the team confirms them in `docs/final_upgrade/STATUS.md`. Every amendment to `AGENTS.md` in section 8 is **PROPOSED, requires owner approval, and does not edit `AGENTS.md`**. None of them removes or weakens an integrity protection.

Companion documents: [02_domain_model.md](02_domain_model.md), [03_state_machines.md](03_state_machines.md), [04_target_adapters.md](04_target_adapters.md), and the frozen-on-sign-off kernel in `contracts/v1/`.

## 1. Principles

1. **One integration owner** controls shared contracts, merges and `STATUS.md`. Nobody else edits `STATUS.md`, and no agent marks its own work approved (00_READ_FIRST, STATUS.md header). The owner is **not yet named** (open decision OD-I1, section 9).
2. **Disjoint paths.** Each package writes only to the paths it owns (section 3). Shared hot-spot files have exactly one owner (section 4); everyone else proposes changes to that owner.
3. **Behaviour-affecting code lives where the engine hash sees it.** `EngineRef.code_sha256` covers `pipeline/`, `contracts/`, `adapters/` and `worker/` (kernel `run_context.schema.json#/$defs/EngineRef`). Code that changes what a run does (gates, admission, policies, release, detection, prompts) must live under those roots, or D13 provenance silently misses it. Today `pipeline/provenance.py:43 code_sha256` hashes only `pipeline/*.py`, non-recursively; P04 must extend it (a new provenance version) before any of the new directories carry run behaviour.
4. **Raw history is read-only.** `runs/`, `results/`, `cache/`, `faults/*/hidden_tests/`, `faults/*/candidates/labels.json`, `docs/protocol_v1.md` (after P01) and `results/evidence.jsonl` are never rewritten. New outputs go to new, versioned locations.
5. **Legacy stays runnable.** `python -m pipeline run --fault <id> ...` remains the regression and benchmark entry point until P05 rewires it. New platform code is added beside it, not over it.
6. **No speculative complexity.** Nothing below adds a service, broker or cluster without a measured purpose. Docker Compose is the primary install, and Kubernetes stays optional until proven on a disposable cluster (P18).

## 2. Proposed repository layout (PROPOSED; needs the AGENTS.md layout amendment A10)

| Path | Contents | Owner (proposed) | In engine hash |
|---|---|---|---|
| `contracts/v1/` | kernel-v1 schemas, `state_machines.json`, `adapter_capabilities.json`, `event_catalog.json`, `openapi.yaml`, `network_policies.json`, `sandbox_profiles.json`, `research_allowlist.json`, `fixtures/` (SYNTHETIC contract fixtures in `fixtures/synthetic/`, negatives in `fixtures/synthetic/invalid/`, the schema-2 evidence-row snapshot in `fixtures/legacy/`) | integration owner (frozen at sign-off) | yes |
| `contracts/v1/openapi.yaml` | REST/SSE contract. **PROPOSED draft exists (P02 api task)**, contract-tested by `tests/contracts/test_openapi_v1.py` | integration owner; P16 implements | yes |
| `adapters/` | `target-adapter-v1` Protocol, registry, `java_maven/`, `python_pytest/`, runtime templates, manifests | P03 | yes |
| `pipeline/` | legacy pipeline and CLI (unchanged role) | per section 4 | yes |
| `pipeline/kernel/` | pure kernel functions: canonical JSON v1 and ids (P04); acquisition, admission `scope-v1`, JUnit parser, `gate_verdict()` (P03); DecisionInput `din-1` builder (P05, B3-preserving) | as listed | yes |
| `pipeline/policies/` | new policy modules only: `b4_*` (P14, after sign-off), `b5_*` (P09). `pipeline/decide.py` (B3) is not touched | P14, P09 | yes |
| `worker/` | supervisor, job loop, stage handlers | P05 | yes |
| `worker/runner/` | runner launch, profiles, workspaces, dependency seed | P06 | yes |
| `worker/detect/` | detector loop, telemetry ingestion, incident correlation | P07 | yes |
| `worker/release/` | lab release adapter, health window, rollback, preflight recheck | P08 | yes |
| `worker/gates/v4/` | versioned V4 gate | P09 | yes |
| `persistence/` | SQLAlchemy models, Alembic migrations, artifact store, legacy importer | P04 | no (stores facts; decides nothing) |
| `api/` | FastAPI control plane | P16 | no (commands go through jobs) |
| `evaluator/` | offline evaluator: oracle v2, blinding, benchmark harness (`evaluator/benchmarks/`) | P12, P11 | no, by design (never runtime) |
| `samples/<service>/` | second onboarded service | P03 | no (it is a target) |
| `tests/contracts/` | P02 contract tests (`test_contracts_v1.py`, `test_openapi_v1.py`, `test_profiles_policies_adapters_v1.py`, `test_architecture_docs_v1.py`, `reference_decide_v1.py`, `x_invariant_owners.json`); the fixtures they read live in `contracts/v1/fixtures/synthetic/`; `tests/contracts/adapters/` (P03) | integration owner, P03 | no |
| `tests/<area>/` | per-package tests (`persistence`, `worker`, `security`, `detect`, `release`, `api`, ...) | that package | no |
| `deploy/compose/`, `.github/workflows/` | install and CI | P18 | no |
| `docs/final_upgrade/architecture/changes/` | change requests (section 7.2) | integration owner | no |

Two naming notes. Do not create a top-level `platform/` package: it shadows the Python standard-library module `platform`. And kernel names (`worker`, `adapters`) are used as the kernel's `EngineRef` description spells them.

## 3. Path ownership per package (P03–P19)

"Owns" = may create and edit. "Narrow edits" = existing files the package may change, only for the stated purpose. Everything else is read-only for that package. Every package may add its section to the phase report and its own tests.

| Pkg | Owner (proposed) | Owns | Narrow edits to existing files | Must not edit |
|---|---|---|---|---|
| P03 | Agni | `adapters/**`; `pipeline/kernel/{acquire,admission,junit,gate_verdict}.py`; `tests/contracts/adapters/**`; `samples/<second service>/**`; onboarding runbook `docs/final_upgrade/onboarding.md` | none; benchmark-mode wiring of `pipeline/orchestrator.py` only through a change handed to P05 | `contracts/v1/**` (change request only), `pipeline/decide.py`, `config/decision.yaml`, `faults/**`, `app/**` |
| P04 | Nehal | `persistence/**`; `pipeline/kernel/canonical.py`; `tests/persistence/**`; ERD/backup docs | `pipeline/provenance.py` (new provenance version: recursive engine hash, section 1.3) | raw history (imports read-only), `contracts/v1/**` |
| P05 | Nehal | `worker/` except `runner/`, `detect/`, `release/`, `gates/`; `pipeline/kernel/decision_input.py`; `tests/worker/**` | `pipeline/__main__.py`, `pipeline/orchestrator.py` (legacy CLI on top of the application service, with old-behaviour regression tests) | `adapters/**`, `pipeline/decide.py` |
| P06 | Agni | `worker/runner/**`; `tests/security/**`; threat-model and isolation docs | `config/semgrep.yml` only via a `scanner_rules` version bump reviewed with P09 | `pipeline/sandbox.py` (legacy; security fixes go through its owner, section 4) |
| P07 | Agni | `worker/detect/**`; `tests/detect/**` | `pipeline/providers.py` (sole owner after P01 merges), `pipeline/observe.py`, `pipeline/detector.py` | `config/fault_probes.yaml` (legacy, frozen) |
| P08 | Nehal | `worker/release/**`; `tests/release/**` | `pipeline/deploy.py` (legacy fixes only) | `adapters/templates/**` (P03) |
| P09 | Agni | `worker/gates/v4/**`; `pipeline/policies/b5_*.py`; `config/policies/b5*.yaml` | `config/semgrep.yml` (new `scanner_rules` version, with P06) | `pipeline/decide.py`, `config/decision.yaml` (B3 frozen) |
| P10 | Pradeep | `docs/research/protocol_v2/**`; `docs/data_split_v2.json`; literature matrix | `docs/research/RESEARCH_GAP_ANALYSIS.md`, `related_work.md`, `references.bib`; change-log lines in `docs/protocol_v1.md` only | `docs/data_split.json` (v1 kept), held-out outcomes (never inspected) |
| P11 | Agni / research operator | `evaluator/benchmarks/**`; private study store (outside the repository; hashes only in the repo) | `faults/**` add-only for **development** packages; held-out packages live only in the private evaluator store | runtime paths; existing fault packages |
| P12 | human reviewers + Pradeep | `evaluator/**` (except `benchmarks/`); private review store | `tools/oracle.py`, `tools/blinded_adjudication.py`, `docs/label_adjudication.csv` (human-entered rows only) | any label written by an agent |
| P13 | Pradeep | `tools/rq1_*.py`; `results/protocol-v2/rq1/**` (git-ignored, private) | `config/analysis_exclusions.json` v1 frozen, new v2 file beside it | `analyse.py` (original analysis frozen) |
| P14 | Nehal / research | `results/protocol-v2/rq2/**`; `pipeline/policies/b4_*.py` (inactive until separate sign-off) | `tools/risk_model.py`, `tests/test_risk_model.py` (extend; historical outputs kept) | `pipeline/decide.py` |
| P15 | Agni / research | `results/protocol-v2/rq3/**` | `tools/validation_cost.py`, `tests/test_validation_cost.py` (extend) | production gate order |
| P16 | Nehal | `api/**`; `tests/api/**` | `contracts/v1/openapi.yaml` through change requests only | runner, Docker socket |
| P17 | Pradeep | `frontend/**`; `DESIGN.md` | `tools/export_ui_data.py` (reads sealed snapshots only); `frontend/public/data/` snapshot fallback | research values not from P13–P15 snapshots |
| P18 | All (integration owner coordinates) | `deploy/compose/**`, `.github/workflows/**`, `deploy/kubernetes/**` (optional), runbooks under `docs/production/` | `requirements.txt`, `requirements.lock`, `pytest.ini`, `reproduce.ps1` | secrets in any file |
| P19 | All + guide | manuscript, artifact package, claim ledger outputs | `tools/claim_ledger.py`, `docs/claim_ledger.csv`, `README.md`, `SUBMISSION.md` | numbers without a sealed source |

Dependency additions (FastAPI, SQLAlchemy, Alembic, psycopg, ...) go into `requirements.*` only through the integration owner, so one lock file stays authoritative. None of them is installed in the current venv (P02 task brief).

## 4. Shared hot-spot files: one owner each

| File | Today | Owner from now (proposed) | Rule |
|---|---|---|---|
| `pipeline/decide.py`, `config/decision.yaml` | B3 `decide-v1` and its thresholds | integration owner | **Frozen.** Any change is a new policy version through section 7.2; B0–B3 reproducibility test must pass |
| `pipeline/orchestrator.py`, `pipeline/__main__.py` | legacy CLI run | P01 until merged, then P05 | others hand changes to P05 |
| `pipeline/sandbox.py` | legacy V0–V3 | P01 until merged, then P06 (bug and security fixes only) | new gate execution goes to `worker/` + `adapters/`, never here |
| `pipeline/providers.py` | provider modes, prompts, cache | P01 until merged (currently modified in the working tree), then P07 | LLM boundary unchanged; prompt changes bump prompt versions |
| `pipeline/deploy.py` | legacy release | P01, then P08 (fixes only) | new release code in `worker/release/` |
| `pipeline/observe.py`, `pipeline/detector.py` | legacy detection | P01, then P07 | |
| `pipeline/record.py` | appends `results/evidence.jsonl` (`pipeline/record.py:29,187`) | P01, then P04 | legacy writer frozen; P04 decides how post-freeze legacy runs are labelled (A7) |
| `pipeline/provenance.py` | provenance v1 | P04 | new version for the recursive engine hash |
| `analyse.py` | original analysis | frozen | new analysis in new scripts (P13–P15) |
| `config/probes.yaml`, `config/fault_probes.yaml` | probe expectations; per-fault selection | P03 | `probes.yaml` becomes order-service ProjectSpec data; `fault_probes.yaml` stays legacy-only |
| `config/semgrep.yml` | V3 ruleset | P06 with P09 | every change is a new `scanner_rules` version (D13) |
| `frontend/src/**` | console | P17 | |
| `app/**` | order-service target | integration owner | editing it changes the benchmark baseline; owner approval and a recorded reason required |

## 5. Integration sequence

### 5.1 Branches and worktrees

Current practice already isolates P01 work: branches `p01/{analysis,frontend,gates,providers,research-tools,runtime}` in worktrees under `../AutoImmune_wt/<area>`, merged into `upgrade/phase-01`. Proposal: keep that pattern. Use `pNN/<area>` branches in `../AutoImmune_wt/<area>` worktrees, and one phase integration branch `upgrade/phase-0N` owned by the integration owner. A phase branch is merged to `main` only after the phase readiness review. No agent commits, pushes, force-pushes or rewrites history unless a human asks.

### 5.2 Order (calendar from 00_READ_FIRST; target second week of December 2026)

```mermaid
flowchart LR
    P00 --> P01 --> P02["P02 sign-off<br/>(freeze FI-1..FI-6)"]
    P02 --> P03 & P04 & P06
    P02 --> P10
    P03 & P04 --> P05
    P03 & P06 --> P07
    P05 & P07 --> P08
    P03 & P06 & P07 --> P09
    P03 & P04 & P06 --> M4a["M4a study runner<br/>(P03 + P04 store + P06 runner)"]
    P09 -.->|"by Nov 28 cutoff, else V4/B5 excluded"| P10F["P10 freeze<br/>(protocol v2)"]
    P10 --> P10F
    M4a --> P11
    P10F --> P11 --> P12 --> P13 & P14 & P15
    P04 & P05 & P08 --> P16 --> P17
    P13 & P14 & P15 --> P17
    P08 & P09 & P16 & P17 --> P18 --> P19
    P12 --> P19
```

| Phase (dates) | Packages | Integration rule |
|---|---|---|
| 1 (Nov 19–22) | P00 (VERIFIED_CANDIDATE), P01 (in progress), P02 | P01 merges first; P02 sign-off freezes FI-1..FI-6 (section 7.1). No parallel implementation before sign-off (P02 acceptance) |
| 2 (Nov 23–29) | Wave A in parallel on disjoint paths: P03, P04, P06 (+ P10 literature). Wave B: P05 (after P03+P04), P07 (after P03+P06). Wave C: P08 (after P03–P07), P09 (after P03, P06, P07). UI shell (P17) against a synthetic TEST fixture once FI-7 OpenAPI is frozen | P06's minimal runner profile lands before P03 runs any Docker contract test on a new target |
| 3 (Nov 30–Dec 5) | P10 freeze (P09 by a dated cutoff, proposed Nov 28; otherwise protocol-v2 freezes with V4/B5 excluded, as 07 RF1 allows; m5) → P11 (needs M4a only: P03 + P04 artifact store + P06 runner; not P05/P08, B2) → P12 (real humans) → P13, P14, P15 on one sealed snapshot; P16 after P04–P08; P17 integration | no study data before the P10 freeze; no held-out inspection |
| 4 (Dec 6–13) | P18, then P19 | feature freeze before P19; if evaluation is unfinished, present verified work and limitations |

**Critical paths and load (factual from the proposed owners; OD-I2).** The platform path P04 → P05 → P08 → P16 is entirely Nehal's, plus P14 and the in-progress P01. The research-data path P03 → P06 → P07 → P09 → P11 is entirely Agni's, plus P15. Pradeep holds P10, P12 coordination, P13 and P17. In Phase 2 (one week) Nehal has three sequential packages and Agni four. Scope cuts already in the contracts reduce load: `python-pytest` is source-only (04 OD-ADP-01), canary is off, Kubernetes is optional. Re-balancing, for example a second person on P16's read-only endpoints after FI-7 or on P07, is an owner decision.

### 5.2a Scope table (signed together with the ADRs; B3)

Everything below is **PROPOSED** and needs the team's sign-off in [SIGNOFF.md](SIGNOFF.md). It exists so that a slip cuts SHOULD/DEFER items, never research integrity.

| Class | Items (Dec 5 target) |
|---|---|
| **MUST** (research path plus D1-D4, D7, D8 on one lab environment) | java-maven adapter; validate and scan profiles; scope-v1 admission; `gate_verdict()` with positive evidence; provider with the LlmCall ledger; din-1 and the B3 decision (decide-v1 as committed); content-addressed artifact store; study-runner mode (M4a); offline evaluator; sealed snapshot and static UI fallback |
| **SHOULD** | PostgreSQL jobs, leases and reaper (P05); read-only API, approvals and SSE (P16); lab release with verified rollback on one environment (P08) |
| **DEFER** (post-December or v2) | canary (`compose_canary`, schema-blocked in v1); OIDC and device flow; the observability profile; python-pytest deploy; Kubernetes; the kernel-object legacy import (08 section 3); public hosting |

**Load rebalancing (proposal, recorded here because `STATUS.md` is outside P02's file scope):** name the integration owner before Wave A (OD-I1); move P16's read-only endpoints and SSE to Pradeep, who consumes them in P17; give P07 telemetry a second owner. The integration owner copies these decisions into `docs/final_upgrade/STATUS.md`.

### 5.3 Lab Docker lock until isolation lands

The legacy pipeline uses global names and ports (`autoimmune-app`, `autoimmune-candidate`, host port 18080, volume `autoimmune-m2`; `pipeline/deploy.py:37-38`, `config/decision.yaml:25`, `pipeline/sandbox.py:40`), and a concurrent run already contaminated recorded results (D6). Until P05 (resource namespaces) and P08 (environment lease) are merged and AT-D19 passes, Docker-based tests and pipeline runs are serialised: one person at a time per laptop, announced in the team channel, never two worktrees running Docker on the same host at once.

## 6. Merge gates and integration checkpoints

Every merge into a phase branch (PROPOSED):

| Gate | Check | Evidence in the report |
|---|---|---|
| MG-1 report | the package's section in `docs/final_upgrade/reports/PHASE_0N_REPORT.md` with exact commands, exit codes, real output, failures, blockers; reviewer is a human other than the author | report link |
| MG-2 scope | `git diff --name-only <phase-base>...HEAD` lists only owned paths and allowed narrow edits (section 3) | the command and its output |
| MG-3 protected data | no change under `runs/`, `results/` (except new `results/protocol-v2/<own rq>/`), `cache/`, `faults/*/hidden_tests/`, `faults/*/candidates/labels.json`, `contracts/v1/` (without an approved change request), `docs/data_split.json`; raw-history hashes equal the P00 manifest | hash comparison output |
| MG-4 tests | full `pytest` suite plus `tests/contracts/` and the package's tests, counts as printed (no invented counts, no skip-to-green) | pytest summary lines |
| MG-5 legacy regression | `python -m pipeline run --fault F01 --diag-mode rule --patch-mode scripted --gates-only` in the lab (under the lock in 5.3) and `analyse.py --check` unchanged, or a written reason why not run | command output |
| MG-6 integrity | secret scan clean; ban-list scan finds no fault ids or evaluator names in runtime paths, prompts or adapter outputs; model calls only in `diagnose()`/`draft_patches()` | scan output |
| MG-7 versioning | any behaviour change to gates, policies, prompts, adapters or config units bumps its version label; B0–B3 reproducibility test passes | test output |
| MG-8 status | only the integration owner updates `STATUS.md`; VERIFIED needs demonstrated acceptance | STATUS row |

Integration checkpoints (PROPOSED dates, each a joint run with all three members):

| Id | When | Demonstrates |
|---|---|---|
| IC-1 | ~Nov 26 | `java-maven` static contract tests green; AT-D02, D04, D05, D11 on order-service through the P06 runner; P04 migrations on an empty database |
| IC-2 | ~Nov 29 | P05: two concurrent runs of order-service with disjoint names (AT-D19) and crash recovery; P07 failed-test trigger on the `python-pytest` sample |
| IC-3 | ~Dec 3 | P08: authenticated approval, lab release, verified rollback, UNVERIFIED path; P09 V4/B5 on development data only |
| IC-4 | ~Dec 5 | P16 API + SSE against a real worker; P17 UI against the API and in snapshot fallback mode |
| IC-5 | ~Dec 8 | P18 clean install on a second laptop; release candidate frozen |

## 7. Frozen interfaces and the change process

### 7.1 What freezes, and when

| Id | Interface | Freezes at | Notes |
|---|---|---|---|
| FI-1 | `contracts/v1/*.schema.json` + `state_machines.json` (kernel-v1) | P02 sign-off, and only after every item marked "must close before FI-1" in [KERNEL_ISSUES.md](KERNEL_ISSUES.md) is closed (B1) | 02 section 9 and 03 tables are generated/checked from them |
| FI-2 | Canonical JSON v1, id rules (UUIDv7/UUIDv5), artifact hashing and roles | P02 sign-off | 02 §1 |
| FI-3 | Target adapter interface `target-adapter-v1`, capability names and rules, `adapter-contract-v1` test ids (04 + `adapter_capabilities.json`) | P02 sign-off | the `adapters` section values (argv, digests) stay P03-owned until each `adapter_version` passes the suite, then freeze per version |
| FI-4 | Resource naming grammar and Docker labels (`resource_namespace`, `io.autoimmune.*`) | P02 sign-off | ADP-08 resolved (Slug 3-20 characters, reserved segments) |
| FI-5 | Event types, stream sequencing and SSE id format (03 §8.6) | P02 sign-off | P16 implements |
| FI-6 | Config units of `RunContext.config_bundle` (11 names) | P02 sign-off | D13 |
| FI-7 | `contracts/v1/openapi.yaml` | draft written (PROPOSED); freeze before P16/P17 parallel work | contract-tested; auth operations (M7) added by the integration review |
| FI-8 | B0–B3 definitions, `decide-v1` code and `config/decision.yaml` bytes | already, permanently | new policies are B4/B5 with their own labels |
| FI-9 | Legacy evidence formats (`results/evidence.jsonl` schema 1/2, `runs/` layout) | already, read-only | importer quarantines anything else |
| FI-10 | Study protocol v2, gate suite `gs-2`, policy labels and versions used in the study | P10 freeze, before P11 | changes afterwards need a ProtocolDeviation |

Not frozen: internal module APIs, the physical database schema (it must satisfy FI-1), the UI.

### 7.2 Change process (PROPOSED)

1. **Request.** File `docs/final_upgrade/architecture/changes/CR-NNN-<slug>.md`: motivation, affected kinds and fields, effect on D1–D14 invariants and on research semantics, migration and compatibility, tests.
2. **Review.** Integration owner plus one other member who is not the author. Anything touching gates, policies, labels, metrics or cohorts also needs the P10 owner; after the study freeze it also needs the guide.
3. **Kernel rule.** After FI-1 freezes, `contracts/v1/` is never edited in place. Any change, including one new enum value, ships as a new bundle `contracts/v2/`. Readers accept explicit version lists, and stored rows are never rewritten (02 §1). Before sign-off, v1 fixes are allowed through a CR with regenerated 02/03 docs and the validation harness re-run.
4. **After the study freeze.** A behaviour change gets a new version label and a ProtocolDeviation record, and data from different versions is never pooled.
5. **Emergency security fix.** It may land first with integration-owner approval. The CR follows within 24 h, the fix gets a new version, and affected runs are flagged.
6. **Kernel issues.** Packages list them in their report's `kernel_issues`. The integration owner triages them daily during Phase 2. **The single consolidated register is [KERNEL_ISSUES.md](KERNEL_ISSUES.md)** (unique prefixes API-, ADP-, ADR-KI-, SEC-KI-, K-R, CAP-, OD-ADP-, OD-SEC-, OD-I; duplicates cross-linked, e.g. ADP-07 = ADR-KI-4 = SEC-KI-1 and ADP-11 = API-1/API-3 = ADR-KI-6 = SEC-KI-2), with severity, blocking package, "must close before FI-1" and decision columns. Every document references it instead of keeping its own numbering.
7. **Version labels are data (M1).** A new gate suite (`gs-N`), selection rule (`select-vN`) or adapter id is a new label in the existing pattern, not a contracts/v2 bundle; closed enums and fields still need v2.

## 8. AGENTS.md conflict review (PROPOSED amendments, owner approval required)

`AGENTS.md` is not edited by this package. The rules are numbered A1–A34 in file order. Verdicts: **KEEP** (unchanged), **KEEP+** (unchanged text plus an added sentence), **AMEND** (text replaced), **FACT** (factually stale). Under "Integrity" every row says *unchanged* or *strengthened*; no amendment weakens a protection.

### 8.1 Summary

| # | Section | Rule (short) | Verdict | Integrity |
|---|---|---|---|---|
| A1 | Project | prototype for a Java Spring Boot "order-service" | AMEND | unchanged |
| A2 | Project | flow observe → ... → record evidence; 3 candidates | AMEND | strengthened |
| A3 | Project | research question | KEEP | unchanged |
| A4 | Stack | Python orchestrator in `pipeline/`, CLI `--fault F06` | AMEND | strengthened (fault ids confined to benchmark mode) |
| A5 | Stack | Java 17, Spring Boot 3, Maven for `app/` only | AMEND | strengthened |
| A6 | Stack | Docker for sandbox and deployment; Semgrep for V3 | KEEP+ | strengthened |
| A7 | Stack | JSON in `runs/<run_id>/`, one row per candidate in `evidence.jsonl` | AMEND | strengthened (D10) |
| A8 | Layout | `app/` order-service | KEEP+ | unchanged |
| A9 | Layout | `faults/F01, F04, F06/` with listed candidates | FACT + AMEND | strengthened (D12/D14) |
| A10 | Layout | `pipeline/` module list | AMEND | unchanged |
| A11 | Layout | `config/decision.yaml`: all thresholds | AMEND | strengthened (D13) |
| A12 | Layout | `cache/`, `runs/`, `analyse.py`, `tests/` | AMEND | unchanged |
| A13 | LLM | model only in `diagnose()` and `draft_patches()` | KEEP+ | strengthened |
| A14 | LLM | no agent loops, no tool calling, bounded logged retries | KEEP+ | strengthened |
| A15 | LLM | one provider interface, four modes, modes recorded | KEEP+ | strengthened (no oracle localisation at runtime) |
| A16 | LLM | keys only from environment variables | KEEP+ | strengthened |
| A17 | Gates | one definition, Docker `--network none` | KEEP+ | unchanged |
| A18 | Gates | V0 = apply + `mvn compile` | AMEND | strengthened (D1, D2) |
| A19 | Gates | V1 = visible target test for the fault passes | AMEND | strengthened (D1, D14) |
| A20 | Gates | V2 = full existing suite passes | AMEND | strengthened (D1) |
| A21 | Gates | V3 = new Semgrep findings with severity | KEEP+ | strengthened (D4) |
| A22 | Gates | timeout or tool error is not a pass | KEEP+ | strengthened |
| A23 | Decision | REJECT rule | KEEP+ | strengthened |
| A24 | Decision | ESCALATE rule | KEEP+ | strengthened (D3) |
| A25 | Decision | AUTO_APPLY rule | KEEP+ | strengthened (D3) |
| A26 | Decision | tier/decision/reasons recorded; thresholds in `decision.yaml` | KEEP+ | strengthened |
| A27 | Deploy | build image from patched source; keep previous tag | AMEND | strengthened (D5) |
| A28 | Deploy | health window on `/actuator/health` + probes | AMEND | strengthened (D8, D14) |
| A29 | Deploy | breach → swap back; never git reset/checkout | KEEP+ | strengthened (D8) |
| A30 | Deploy | REJECT before deploy, rollback after; recorded separately | KEEP | unchanged |
| A31 | Integrity | hidden tests and labels never mounted or shown | KEEP+ | strengthened (D12) |
| A32 | Integrity | never invent results; unexecuted checks are not passes | KEEP+ | strengthened (D11) |
| A33 | Integrity | one module per prompt; pytest tests; show commands and output | AMEND | unchanged |
| A34 | Integrity | do not commit, push or rewrite history unless asked | KEEP | unchanged |

### 8.2 Proposed text (only rows that change)

**A1** (AMEND). *Conflict:* the platform onboards supported targets; order-service is the first, not the only one.
> PROPOSED: B.Tech research prototype: a validation-gated repair control plane for explicitly onboarded, supported targets. order-service (`app/`) is the first target. Supported ecosystems are only those whose adapter passed `adapter-contract-v1` (`docs/final_upgrade/architecture/04_target_adapters.md`). No claim of arbitrary-repository support, guaranteed correctness or unrestricted production auto-remediation.

**A2** (AMEND). *Conflict:* the kernel adds baseline gates before any model call (S-G1), admission, authenticated approval and verified release; the candidate count is configurable (`LlmPolicy.n_patches`, 1–5).
> PROPOSED: Flow: observe → detect → freeze the RunContext → baseline gates (the reproducer must fail; suite and scan must pass) → diagnose → draft candidates (default 3) → admission `scope-v1` → V0–V3 in the isolated runner (V4 only in a versioned study) → decide (versioned policy) → authenticated approval when required → isolated build → deploy → health window → verified promote or verified rollback → record evidence. Legacy CLI runs keep the original flow and are labelled as legacy.

**A4** (AMEND). *Conflict:* fault-ID-centric CLI vs incident-driven platform (`pipeline/orchestrator.py:155`).
> PROPOSED: Python 3.12. The legacy pipeline and CLI stay in `pipeline/` (`python -m pipeline run --fault <id>` is the benchmark and regression entry point; fault ids exist only there and in the evaluator). Platform: FastAPI control plane (`api/`), PostgreSQL for durable state, jobs, leases, outbox and audit, a worker supervisor (`worker/`), target adapters (`adapters/`). Docker Compose is the primary install; Kubernetes is optional and unverified until tested on a disposable cluster.

**A5** (AMEND).
> PROPOSED: Target toolchains run only inside digest-pinned adapter images: Java 17 / Maven / JUnit 5 (`java-maven`) and Python 3.12 / pip / pytest (`python-pytest`). The host never runs a target's build tool or Dockerfile.

**A6** (KEEP+).
> ADD: Images are referenced by digest. Candidate images are built only in the isolated build profile from the adapter template (network none, read-only dependency seed). Semgrep is pinned and run with `--disable-nosem` and a worker-written ignore file.

**A7** (AMEND). *Conflict:* JSONL appends are non-atomic and duplicable (D10); `pipeline/record.py:187 append_row` still appends to `results/evidence.jsonl`.
> PROPOSED: Platform runs record kernel-v1 objects (`contracts/v1/`) in PostgreSQL and write-once, SHA-256-addressed artifacts. `runs/` and `results/evidence.jsonl` are frozen legacy history: read-only, imported into the research/evaluator store with `origin legacy_import`, never rewritten. Legacy CLI runs made after the freeze are labelled as such and never enter study datasets.

**A8** (KEEP+).
> ADD: order-service is registered as a target through a worker root mapping to `app/` (never the repository root, which contains `faults/`). Editing `app/` changes the benchmark baseline and needs owner approval.

**A9** (FACT + AMEND). *Stale facts:* there are 12 fault packages (F01–F09, F11–F13; F10 absent), not three, and F06 also has an `ineffective` candidate. *Conflict:* fault packages are evaluator data (D12, D14).
> PROPOSED: `faults/<id>/` (F01–F09, F11–F13; see `docs/fault_catalog.csv`) are benchmark and evaluator-only fault packages (`fault.json`, `inject.diff`, `target_test/`, `hidden_tests/`, `candidates/`). Only the benchmark harness and the offline evaluator read them. Runtime components, prompts, the decision engine, the release path and the UI never do. Held-out packages live only in the private evaluator store.

**A10** (AMEND). *Stale:* `pipeline/` also has `provenance.py` and `terminal.py`; new top-level directories are proposed.
> PROPOSED: `pipeline/`: legacy modules (`observe`, `detector`, `providers`, `sandbox`, `decide`, `deploy`, `record`, `orchestrator`, `provenance`, `terminal`, `__main__`) plus `pipeline/kernel/` and `pipeline/policies/`. New: `adapters/`, `worker/`, `persistence/`, `api/`, `evaluator/`, `contracts/`. Ownership in `docs/final_upgrade/architecture/09_ownership_and_integration.md`.

**A11** (AMEND).
> PROPOSED: `config/decision.yaml` holds the B3 (`decide-v1`) thresholds, frozen and pinned by hash. Every behaviour-affecting configuration is a versioned config unit pinned in `RunContext.config_bundle` (D13). New policies (B4/B5) get their own files and labels.

**A12** (AMEND).
> PROPOSED: `cache/` is the provider replay cache, never a label store (tenant-scoped in the platform). `runs/` is legacy run artifacts (read-only). `analyse.py` is the original analysis (frozen); new analyses are new scripts under `tools/`. `tests/` holds pytest suites; `tests/contracts/` holds contract tests and synthetic fixtures labelled as such.

**A13** (KEEP+).
> ADD: Only `run.diagnose` and `run.draft` jobs have model egress. Every attempt is an `LlmCall` row recorded before sending, and the exact request passes the prompt leak check first.

**A14** (KEEP+).
> ADD: The retry budget is shared across job retries (`max_calls_per_run`); a crashed attempt still counts.

**A15** (KEEP+). *Behaviour note:* today `RuleProvider` falls back to `fault.json` localisation (`pipeline/providers.py:405`). The amendment makes runtime rule mode return `unknown` instead. That is a new rule-mode version; legacy rows keep their `oracle_localisation` flag.
> ADD: Rule mode never uses oracle localisation at runtime; without evidence it reports `unknown`. Cohorts are recorded by producer (`producer_kind`), and replay is never pooled with live.

**A16** (KEEP+).
> ADD: Workers hold secret references only. Secrets never enter the API, database, logs, prompts, runners or artifacts.

**A17** (KEEP+).
> ADD: The one definition is the kernel function `gate_verdict()`. Adapters only plan commands and parse evidence.

**A18** (AMEND). *Conflict:* exit-code-only PASS (D1) and no path restriction (D2).
> PROPOSED: V0: the candidate passed admission `scope-v1` (no protected, test, build or out-of-root path); it applies in a fresh workspace; the adapter compile command exits 0; build and protected files are unchanged; at least one compiled file was produced.

**A19** (AMEND). *Conflict:* fault-named target tests leak the fault identity (D14) and nothing checks that the test reproduces.
> PROPOSED: V1: the required reproducer tests (the incident's failing tests or the project's target tests, with neutral names) are executed and pass, and they failed on the unpatched baseline.

**A20** (AMEND). *Conflict:* `-DskipTests` or a skipped/removed test could pass (D1).
> PROPOSED: V2: the existing suite, without the reproducers, passes with JUnit evidence: at least one test executed, no failures or errors, every test executed on the baseline also executed, and no increase in skipped tests.

**A21** (KEEP+).
> ADD: Run with `--disable-nosem`, a worker-written ignore file and the pinned ruleset. Any scanner error (warnings included), skipped file or unscanned changed file is not a pass.

**A22** (KEEP+).
> ADD: Neither is `inconclusive` (missing or contradictory evidence) nor `not_run`. Only status `pass` with positive evidence is a pass.

**A23–A25** (KEEP+). B3 semantics unchanged.
> ADD: An inadmissible candidate is REJECTed before execution. "The diagnosed file" means the file resolved against the run's SourceManifest (a production file with its digest), never the model's raw string. AUTO_APPLY reaches an environment only if that environment's release mode allows it (default `approval_required`).

**A26** (KEEP+).
> ADD: Each decision also records the policy label (`B0`–`B5:<version>`) and the hash of its DecisionInput. B0–B3 keep their semantics. New policies are B4/B5 with separate versions and labels, and become active only after a separate human sign-off.

**A27** (AMEND). *Conflict:* host build of the candidate's own Dockerfile with network and a shared cache (D5); tags float.
> PROPOSED: Build the candidate image in the isolated build profile from the adapter template (network none, read-only dependency seed). Reference images by digest. The previous verified digest (`Environment.current`) is the rollback target.

**A28** (AMEND). *Conflict:* Actuator path hard-coded and probes selected per fault (D14).
> PROPOSED: Health window: the project's readiness check (`ProjectSpec.health`), every project-level probe on every check, and the latency and metrics limits. Missing telemetry is a breach, never good. Probes are never selected per fault.

**A29** (KEEP+).
> ADD: Rollback is verified by digest, readiness and probes. An unverifiable rollback or promotion ends `UNVERIFIED` and quarantines the environment.

**A31** (KEEP+).
> ADD: The same holds for all evaluator-only data (fault ids, `fault.json`, `inject.diff`, reference fixes, oracle reports, adjudications, blind mappings, split manifests). It lives only in the evaluator store and is never mounted in runners or shown to the provider, the decision engine, the release path or the public UI.

**A32** (KEEP+).
> ADD: Unknown is shown as unknown, never 0. The UI renders only sealed snapshot values with provenance, and the static snapshot mode stays as a fallback.

**A33** (AMEND). *Conflict:* platform packages span several modules (P04 alone needs models, migrations, an artifact store and an importer), so "one module per prompt" cannot be followed literally. Path ownership is the stricter boundary in practice.
> PROPOSED: One work package per prompt, touching only the paths that package owns (09 section 3); add pytest tests; show the commands you ran and their real output.

### 8.3 Rules missing from AGENTS.md (PROPOSED additions)

| Id | Proposed rule | Closes |
|---|---|---|
| N1 | A human approval counts only when an authenticated reviewer (role reviewer, web UI or authenticated CLI) approves a binding of candidate sha256, decision, policy version, RunContext and environment; it is single-use and expires; reviewer ≠ requester. Scripted or piped approvals are recorded as scripted, never as human. | D7 |
| N2 | No global runtime names or ports: every container, volume, image and workspace is named from the run's resource namespace, and deployments hold the environment lease. Until that is merged, Docker runs are serialised (09 §5.3). | D6 |
| N3 | No API caller supplies commands, paths to execute or environment variables; only allowlisted adapter command ids. | D2, D13 |
| N4 | Unknown stacks are rejected, not emulated. Benchmark-only targets are never deployed. Internet-supplied repositories are not executed on a public host. | scope |
| N5 | `contracts/v1/` is frozen after P02 sign-off; changes follow 09 §7.2 and ship as a new bundle. | contracts |
| N6 | Gate suites (`gs-legacy-1`, `gs-2`) and cohorts are never pooled. After the study freeze any behaviour change gets a new version and a ProtocolDeviation. | research |
| N7 | Raw history (`runs/`, `results/`, `cache/`) is read-only; tools write new outputs to new versioned locations. | D12 |
| N8 | Every package writes its phase-report section; only the integration owner updates `STATUS.md`; an agent never marks its own work approved. | process |

### 8.4 Stale instruction files

`docs/AGENTS.md`, `docs/PLAN.md` and `docs/TEAM_WORKFLOW.md` are task prompts that were pasted into files ("TASK: Create the ..."), not operating rules. `docs/TEAM_WORKFLOW.md` assigns modules that do not exist (`pipeline/llm_provider.py`, `pipeline/diagnose.py`, `pipeline/patch_generator.py`, `pipeline/rollback.py`) and branch names (`feat/...`) that differ from the `p01/<area>` practice in use. PROPOSED: mark all three as historical with a one-line header pointing to `AGENTS.md` and this document. That needs owner approval, and this package does not edit them.

## 9. Open decisions for sign-off

| Id | Decision | Options / proposal |
|---|---|---|
| OD-I1 | Who is the integration owner? | 00_READ_FIRST names the role but not the person. Load data in 5.2 suggests the person with the lightest Phase 2 platform load, but this is a team decision |
| OD-I2 | Re-balance the two single-person critical paths? | second person on P16 read-only endpoints after FI-7, or on P07; otherwise accept the risk and cut scope first |
| OD-I3 | Approve the layout (section 2) and the `AGENTS.md` amendments (section 8) | per row; any row can be rejected without affecting the others |
| OD-I4 | Legacy CLI evidence after the freeze (A7) | P04 proposes a label or a separate output path; until then, legacy runs after the freeze are excluded from study datasets |
| OD-I5 | Adapter owner decisions OD-ADP-01..OD-ADP-04 and kernel issues ADP-01..ADP-12 | see 04 §15 |

## 10. Validation (executed 2026-11-19)

The factual claims above were checked against the working tree on branch `upgrade/phase-01` at base `dc56b50` (uncommitted P00–P02 work present):

- `git worktree list` and `git branch --list`: P01 worktrees `../AutoImmune_wt/{analysis,frontend,gates,providers,research-tools,runtime}` on branches `p01/*`, all at `dc56b50`.
- `ls faults`: F01–F09, F11–F13 (12 packages, F10 absent); `ls faults/F06/candidates`: `correct`, `ineffective`, `insecure`, `overfitting`, `regressive`, `slow` diffs. The `labels.json` file was listed, not opened.
- `ls pipeline`: includes `provenance.py` and `terminal.py`, which `AGENTS.md` omits. `pipeline/provenance.py:43-50` at `dc56b50` confirms the non-recursive `pipeline/*.py` code hash.
- `.gitignore`: `runs/*`, `cache/*` and `results/*` are ignored (so `results/protocol-v2/**` outputs stay private), as are `**/hidden_tests/` and `**/labels.json`.
- **Citation base.** Every `file:line` citation in this document refers to commit `dc56b50`. P01 is changing `pipeline/{deploy,observe,detector,orchestrator,provenance,providers,record,terminal,__main__}.py` and `config/fault_probes.yaml` in uncommitted work, so working-tree line numbers differ. That is itself an example of why section 4 assigns hot-spot files a single owner. The citations `pipeline/deploy.py:37-38`, `pipeline/sandbox.py:40`, `config/decision.yaml:25`, `pipeline/record.py:29,187`, `pipeline/providers.py:405` and `pipeline/orchestrator.py:155` were checked with `git show dc56b50:<path> | grep -n`. The adapter-related citations are machine-checked against `dc56b50` by the scratch harness described in 04 §16.

Not verified: owner availability, the calendar, and anything about future packages. These are proposals.
