# ADR-0010: Research protocol versioning, immutable research snapshots and a separate offline evaluator plane

| Field | Value |
|---|---|
| Status | Proposed — pending integration sign-off |
| Date | 2026-11-19 |
| Package | P02 |
| Deciders | Integration owner, the research lead (P10) and the guide. **Not signed.** Drafted by an AI agent. |
| Implementation | **PROPOSED.** Existing analysis tools EXIST and are wrapped, not replaced. Owner packages: P10 (protocol v2), P11 (benchmark harness and study attempts), P12 (oracle and adjudication), P13–P15 (analyses), P04 (evaluator schema and store). |
| Defects addressed | D11, D12, D14 |
| Kernel references | `research_snapshot.schema.json` (`ResearchSnapshot`, `ProtocolVersion`, `ProtocolDeviation`, evaluator catalogue `BenchmarkCase`, `StudyAttempt`, `BenchmarkExecution`, `FixtureRecord`, `OracleLabel`, `Adjudication`, `BlindMapping`, `DiagnosisScore`); `decision.schema.json#/$defs/PolicyVersion`; `run_context.schema.json` `research_tag`; [02 §4.23–4.27](../02_domain_model.md) |
| Wraps | `analyse.py`, `tools/oracle.py`, `tools/risk_model.py`, `tools/validation_cost.py`, `tools/cluster_statistics.py`, `tools/blinded_adjudication.py`, `tools/export_ui_data.py`; `docs/protocol_v1.md`, `docs/data_split.json`; `faults/` |

## Context

**Protocol v1.** `docs/protocol_v1.md` was frozen at commit `6e1d2ac` (2026-11-08 19:03 UTC). It was written during the pilot, so it is **not** a preregistration. Its deviations were logged afterwards:

- post-freeze model changes;
- uncommitted probes used on 2026-11-11;
- runs on faults outside `docs/data_split.json`;
- one concurrency-contaminated run.

**Data split and adjudication.** `docs/data_split.json` has no held-out faults. `docs/label_adjudication.csv` holds a header only.

**Plane leaks today.**

- **D12.** Evaluator material lives next to runtime code: `faults/<id>/hidden_tests/`, `labels.json`, `fault.json` with oracle localisation, and scripted candidate kinds by file name. Analysis tools also write derived outputs into `results/`.
- **D14.** The runtime reads `fault.json` (rule mode) and `fault_probes.yaml`.
- **D11.** UI numbers come from `tools/export_ui_data.py`, whose output contains authored prose.

**Downstream needs.**

- B0–B3 must keep their semantics.
- P13 needs B4/B5 as separate versions and labels, plus paired evaluation on frozen inputs.
- P14 needs pre-decision features only.
- P15 needs ablations that are clearly separated from actual runs.

## Decision

### 1. Three planes, physically separated

| Plane | Holds | Store and DB | Accessed by |
|---|---|---|---|
| runtime | ProjectSpec ... Release, Job, Event (no fault identity, no labels) | `runtime` schema; runtime artifact store | `api`, `worker`, `release-worker`; evaluator read-only via export |
| research | `ResearchSnapshot`, `ProtocolVersion`, `ProtocolDeviation`, `PolicyVersion` registrations of offline policies | `research` schema; runtime store (outputs) | evaluator writes; `api` reads `team_private`/`public_ok` snapshots |
| evaluator | `BenchmarkCase`, `StudyAttempt`, `BenchmarkExecution`, `FixtureRecord`, `OracleLabel`, `Adjudication`, `BlindMapping`, `DiagnosisScore`; hidden tests, reference fixes, injections, label sets, split manifests | `evaluator` schema; evaluator artifact store | **only** the `ai_evaluator` role and the offline evaluator CLI |

- Runtime roles have no `USAGE` on the `evaluator` schema.
- Runners never mount the evaluator store.
- Prompts pass `prompt_leak_check`.
- `SourceManifest` refuses evaluator paths.

### 2. The offline evaluator is a separate program

- PROPOSED name: `evaluator` package plus CLI. It runs as a Compose one-shot profile or on the research operator's host, never inside `api` / `worker`.
- **Reads:** a sealed **runtime export** (snapshot input `runtime_export`) and the evaluator store.
- **Writes:** only the research and evaluator stores.
- **Its own Docker use** is the oracle sandbox: hidden tests run there, with network `none`.
- Existing tools become **generators**. A generator is recorded as `Generator {tool, tool_version, code_sha256, git_commit, command, params_sha256, seeds}`, and its outputs become `ArtifactRef`s of a sealed snapshot.
- Historical files in `results/` stay as they are, as immutable legacy sources. New outputs never overwrite them.

### 3. Benchmark harness (evaluator plane, P11)

- **What it does.** It stages benchmark cases: it applies an injection to a lab environment it controls (`BenchmarkExecution.injected_image_digest`) and then either lets the real detector find the incident or submits the symptom the way an external trigger would.
- **What the engine sees.** Only an `Incident` and a `RunContext.research_tag {protocol_id, protocol_sha256, attempt_token}`. The engine never sees a case id, fault id or expected symptom.
- **Plan versus execution.** `StudyAttempt` rows record planned versus executed attempts (`planned`, `executed`, `failed`, `skipped`, `detection_miss`). A failed generation is recorded and never silently regenerated.

### 4. Protocol versioning

- **v1.** `ProtocolVersion` rows are insert-only. `protocol-v1` is registered as frozen at `6e1d2ac` and retained unchanged.
- **v2.** `protocol-v2` is P10's deliverable, frozen and human-approved before any confirmatory outcome is inspected. It pins:
  - policy versions and gate suites;
  - prompt sets and model pins;
  - the cohort function (`cohort-v2`) and unit definitions;
  - the split manifest (evaluator-only) and the analysis plan;
  - `alpha` and `cost_ratio_unsafe_to_review`.
- **Study runs.** Purposes `study` and `study_ablation` require a `research_tag` and `engine.git_dirty = false`.
- **Deviations.** A pin mismatch needs a `ProtocolDeviation`, decided by a human as `include`, `exclude` or `sensitivity_only`. Deviations are recorded when detected and never removed retroactively.
- **Mid-study changes.** A security fix that changes behaviour mid-study is a new version with a new label, never silently mixed.

### 5. Policies

| Policy | Status | Rule |
|---|---|---|
| B0, B1, B2 | `offline_only` comparators | Never act at runtime (schema rule) |
| B3 | `decide-v1`, frozen semantics, config hash recorded (`B3:decide-v1+<8hex>`) | The acting runtime policy |
| B4 (risk, P14), B5 (semantic/incident rules, P09) | New `PolicyVersion` labels, start `offline_only` | `active_runtime` requires `runtime_signoff`; at most one `active_runtime` policy per project |

- Offline policy evaluations are rows in analysis snapshots, **never** `Decision` rows (`Decision.acting = true` always).
- Report label: `B<n>[policy_label, gate_suite, input_contract]`.
- Gate suites `gs-legacy-1` and `gs-2` are never pooled.
- Replay is never pooled with live (cohort-v2).
- Offline B0–B5 evaluations read stored `DecisionInput`s (`din-0` legacy, `din-1` kernel). They never re-execute and never read labels.

### 6. Immutable research snapshots (D11)

- **Layers.** `dataset -> analysis -> publication` (`ResearchSnapshot.layer`, `parents`).
- **Sealing.** Snapshots are inserted sealed and are digest-addressed (`snapshot_sha256`). A stale flag is set when an ancestor is superseded or withdrawn.
- **Labels-after-inputs proof.** `label_set.labels_frozen_at > inputs_sealed_at`, and B4/B5 artifacts are frozen before the labels.
- **Visibility.**

  | Value | Who sees it |
  |---|---|
  | `evaluator_only` | Any snapshot that holds labels |
  | `team_private` | The team |
  | `public_ok` | Anyone: publication layer, aggregate metrics and allowlisted claim text only; no tables, labels, diffs, logs, reviewer ids or hidden-test data |

- **Metrics.** A value is present only when `status = available`. A rate needs a denominator of at least 1. Everything else is a typed non-value (`undefined_zero_denominator`, `insufficient_data`, `unavailable`, ...), never 0.

### 7. Study matrix versus engineering acceptance

| Kind of run | Run purpose | In datasets? |
|---|---|---|
| Engineering acceptance (contract tests, demos, failure-injection tests for P05/P08/P18) | `contract_test`, `demo` | Excluded by `DatasetSelection.run_purposes`; synthetic fixtures excluded by `origin` |
| Study (the planned matrix in `StudyAttempt`) | `study` | Included, under the protocol pins |
| Ablation (P15) | `study_ablation`, `execution_mode = run_all` | Included, but never acts (no release) |

Engineering PASS never counts as research evidence, and research coverage never counts as engineering acceptance.

### 8. Legacy pilot

- The 222 legacy rows and their run directories are imported into the research and evaluator stores with `LegacyOrigin` flags ([02 §7](../02_domain_model.md)).
- The pilot stays a development-set study. Faults with recorded evidence (F01, F02, F04, F05, F06, F07, F08) can never become held-out.
- Whether never-run faults (F03, F09, F11–F13) may form a separately reported internal set is a human decision ([07 §13](../07_research_protocol_versioning.md)).

### 9. Detailed protocol rules live in 07

The sibling P02 document [07_research_protocol_versioning.md](../07_research_protocol_versioning.md) (PROPOSED) holds the detailed rules this ADR relies on:
- the version registry and B0–B2 kernel labels (`B0:policy-b0-v1`, `B1:policy-b1-v1`, `B2:policy-b2-v1`, `B3:decide-v1+9c7da1ee`);
- what "B3 unchanged under `gs-2` / `din-1`" means;
- the B4/B5 monotone-conservative rule;
- freeze points, the deviation register and the source-artifact allowlist;
- the static fallback format.

This ADR records the architectural decision (planes, evaluator separation, insert-only protocols and snapshots). If the two disagree, the kernel wins, and the integration owner resolves the difference between 07 and this ADR.

## Alternatives considered

| Option | Pros | Cons | Verdict |
|---|---|---|---|
| One store with column-level filtering | Simple | Any query bug or broad grant leaks labels into the runtime; hard to prove absence | Rejected |
| Online oracle inside the worker (label as you go) | Fast feedback | The runtime would have hidden-test access, so decisions could be contaminated (D12) | Rejected |
| Ad-hoc scripts writing to `results/` (status quo) | Familiar | Stale and overwritable outputs; no seal; no provenance (D11, D12) | Rejected |
| External experiment tracker (MLflow, W&B) | Dashboards | Not built for label segregation or sealing; cloud data egress; one more service | Rejected |
| Rewrite all analysis tools | Clean slate | Wastes verified work; risks changing numbers | Rejected: wrap them as generators |
| **Three planes, insert-only protocols and snapshots, separate evaluator CLI** | Leakage provable by roles and mounts; reproducible claims | More ceremony for research operators | **Chosen** |

## Consequences

**Positive**
- Every research number in the UI or the paper traces to a sealed snapshot, its inputs and its generator code hash.
- B0–B3 remain reproducible from stored inputs. The B3 replay over legacy `decision.json` is reported as 240/240 in [02 §4.15](../02_domain_model.md); it was not re-run for this ADR, and P13 must re-verify it.

**Negative**
- Research operators need separate credentials and commands.
- Analysis iteration means producing new snapshots, not editing files.

**Residual risk**
- Humans can still look at evaluator data and then tune runtime policy. Protocol freezing before confirmatory outcomes, deviations, and the labels-after-inputs proof make this visible, not impossible.

## AGENTS.md impact (needs owner approval)

*Integrity rules* are unchanged and strengthened. Add: "evaluator data lives only in the evaluator schema and store; tools never write into protected evidence; new policies are B4/B5 with separate labels; B0–B3 semantics are frozen".

## Verification (planned; not executed)

| Check | Owner |
|---|---|
| `ai_worker` and `ai_api` get a permission error on `evaluator.*` | P04 |
| Snapshot seal: recomputed `snapshot_sha256` and `inputs_digest` equal the stored values; a `public_ok` snapshot with a table is rejected | P04/P13 |
| B3 replay over legacy decisions gives 240/240 | P13 |
| `protocol-v1` row matches the document hash at `6e1d2ac` | P10 |
