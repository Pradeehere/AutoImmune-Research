# AutoImmune: Scientific Experiment Protocol & Anti-Leakage Specification

> **Document Version:** 1.0.0  
> **Target Status:** Research Protocol Specification  
> **Protocol Standard:** Leakage-Resistant Benchmarking in Automated Program Repair (APR)

> **Correction, 2026-12-17.** Statements about the code were corrected in place: what the LLM prompts contain (§3.1), the sandbox test's scope (§3.1), the fields recorded for LLM candidates (§4.1), and the cache key and replay behaviour (§5). §2 now says what exists today: 12 fault packages (F01–F09, F11–F13); 6 evaluated (F01, F02, F04, F05, F06, F07), with LLM patch runs only for F01, F04 and F06; the one F08 run excluded; F10 a specification only, with no package. [`docs/data_split.json`](../data_split.json) lists F01, F04 and F06 as development faults and no held-out faults, so every reported rate is a development-set (pilot) result. F02 is a case-insensitive search regression, not exception mapping (`faults/F02/fault.json`). The intended fault-level split is unchanged. Links to a local machine path were replaced with relative links.

---

## 1. Experimental Design & Objective

The objective of the AutoImmune empirical evaluation is to quantify:
1. **Unsafe Automatic Application Rate:** Proportion of deployed patches that violate hidden specification or security requirements.
2. **Correct Automatic Application Rate:** Proportion of semantically correct patches deployed without human intervention.
3. **Human Intervention Rate (HIR):** Proportion of candidates escalated for human review.
4. **Validation Gate Precision & Incremental Yield:** The specific failure categories intercepted by each successive gate ($V0, V1, V2, V3$).

---

## 2. Leakage-Resistant Data Split

To prevent benchmark overfitting and ensure sound generalizability claims, faults are to be partitioned at fault level into a development set and a held-out test set. The split recorded today ([`docs/data_split.json`](../data_split.json), frozen 2026-11-09) lists F01, F04 and F06 as development faults and **no held-out faults**, so every reported rate is a development-set (pilot) result. The diagram shows the 13 catalogued faults as they exist today:

```mermaid
graph LR
    Benchmark[13 Catalogued Fault Scenarios] --> DevSet[12 Fault Packages in faults/<br/>6 evaluated: F01, F02, F04, F05, F06, F07]
    Benchmark --> HeldOutSet[Specification Only: 1 Fault<br/>no package, and the held-out test set is empty]
    
    DevSet --> F01[F01: Null customer search]
    DevSet --> F02[F02: Case-insensitive customer search]
    DevSet --> F03[F03: OS file descriptor and lock leak]
    DevSet --> F04[F04: Config catalog disable]
    DevSet --> F05[F05: JSON serialization]
    DevSet --> F06[F06: Boundary discount threshold]
    DevSet --> F07[F07: Security path traversal]
    DevSet --> F08[F08: Concurrency race condition<br/>its one run is excluded]
    DevSet --> F09[F09: Algorithmic complexity]
    DevSet --> F11[F11: Negative quantity corruption]
    DevSet --> F12[F12: Actuator security exposure]
    DevSet --> F13[F13: Unchecked optional]

    HeldOutSet --> F10[F10: Transaction boundary]
```

### 2.1 Split Rules
1. **Unit of Splitting:** Splitting is performed strictly at the **fault level**, never by candidate or run.
2. **Implemented Fault Packages (12 Faults):** F01, F02, F03, F04, F05, F06, F07, F08, F09, F11, F12, F13.
   - Each package has an injection diff, a visible target test, a `hidden_tests/` directory, and 5–6 hand-built candidate diffs (61 in total) with `labels.json`. Offline oracle records (`results/oracle_report.jsonl`) exist only for F01, F04 and F06.
   - Evaluated so far: F01, F02, F04, F05, F06 and F07 (`results/pilot_report.md`); LLM patch runs cover only F01, F04 and F06. The one F08 run is excluded (invalid detection, `config/analysis_exclusions.json`); F03, F09, F11, F12 and F13 have not been run **in the pilot**.
   - *Added 2026-12-22:* a separately versioned experiment runs all 12 faults, see [FAULT_EXPANSION_PLAN.md](../upgrade/FAULT_EXPANSION_PLAN.md). Its results are never added to the pilot's.
   - Pipeline parameters come from `config/decision.yaml`. The intent is frozen parameters, but the file's first line still calls its thresholds placeholders, and the policy_version of all 217 valid rows is recorded as unknown (`results/pilot_report.md`).
3. **Specification-Only Fault (1 Fault):** F10.
   - Documented specification requiring microservice infrastructure extensions (persistent relational storage with Spring Data JPA and distributed transaction coordinator). It has no package in `faults/` and is not a held-out test set: `docs/data_split.json` lists no held-out faults.


---

## 3. Anti-Leakage & Sandbox Isolation Guarantee

In empirical automated repair research, **data leakage** occurs when test inputs, expected answers, or oracle specifications inadvertently enter the repair pipeline or LLM context. AutoImmune implements an architectural firewall to guarantee zero leakage:

```mermaid
flowchart TD
    subgraph Host Storage
        Repo[app/ Source Code]
        InjectDiff[faults/Fxx/inject.diff]
        TargetTest[faults/Fxx/target_test/]
        HiddenTests[faults/Fxx/hidden_tests/ - AIR-GAPPED]
        Labels[faults/Fxx/candidates/labels.json - AIR-GAPPED]
    end

    subgraph Repair Pipeline
        LLM[LLM Diagnosis & Patch Prompts]
        Sandbox[Docker Sandbox: V0-V3]
        Decision[Decision Engine: decide.py]
    end

    subgraph Offline Oracle Harness
        Oracle[tools/oracle.py - OFFLINE ONLY]
    end

    Repo --> Sandbox
    InjectDiff --> Sandbox
    TargetTest --> Sandbox
    Repo --> LLM
    InjectDiff -.->|only as injected source code, never the diff text| LLM
    
    HiddenTests -.->|STRICTLY BLOCKED| Sandbox
    HiddenTests -.->|STRICTLY BLOCKED| LLM
    Labels -.->|STRICTLY BLOCKED| Decision
    
    HiddenTests --> Oracle
    Labels --> Oracle
```

### 3.1 Structural Isolation Rules
1. **Hidden Tests are Excluded from Git & Docker Mounts:**
   - Directory `faults/*/hidden_tests/` is ignored by container mounts.
   - Unit test [`tests/test_sandbox.py`](../../tests/test_sandbox.py) (`test_trees_never_contain_hidden_tests_and_v2_excludes_target`, F06, with Docker faked) checks the files copied into each gate container's tree and asserts:
     $$\forall p \in \text{Mounts}: \text{"hidden\_tests"} \notin p \land \text{"labels.json"} \notin p$$
2. **Network Isolation During Gate Execution:**
   - All gate validation containers run with `--network none`.
   - Inbound and outbound socket calls fail with `UnknownHostException` / `Network unreachable` ([`docs/audit/isolation_test.txt`](../audit/isolation_test.txt)).
   - No test telemetry or candidate data can leak to external LLM providers or remote endpoints during validation.
3. **Prompt Sanitization:**
   - Online LLM prompts (system prompts `DIAGNOSE_SYSTEM` and `PATCH_SYSTEM`; user messages built by `LLMProvider.diagnosis_messages` and `_patch_prompt` in [`pipeline/providers.py`](../../pipeline/providers.py)) are supplied exclusively with:
     - The incident fields `kind`, `endpoint`, `status`, `expected` and `actual` (the observed response value). The stack trace recorded in `incident.json` is not sent.
     - Every production source file of the faulty build (`.java` and `.properties` under `app/src/main`, `_source_files` in `pipeline/orchestrator.py`), not only the diagnosed file.
     - For the patch prompt, the diagnosis causes after `scrub_causes()` has removed fault ids, `faults/` paths and hidden-test, label and oracle words.
     - The visible target test is **not** sent.
   - Prompts **never** contain hidden test source code, hidden-test assertion values, or ground-truth diffs. They do contain the incident's `expected` value (the probe's expected response).

---

## 4. Controlled Policy Execution Protocol

For each fault scenario, repair candidates are evaluated under four distinct policies to measure the incremental contribution of each gate:

$$\begin{aligned}
\text{Policy } B_0(c) &= \text{ESCALATE} \quad \forall c \\
\text{Policy } B_1(c) &= \begin{cases} \text{AUTO\_APPLY} & \text{if } V0(c) = \text{pass} \land V1(c) = \text{pass} \\ \text{REJECT} & \text{otherwise} \end{cases} \\
\text{Policy } B_2(c) &= \begin{cases} \text{AUTO\_APPLY} & \text{if } \bigwedge_{i=0}^2 Vi(c) = \text{pass} \\ \text{REJECT} & \text{otherwise} \end{cases} \\
\text{Policy } B_3(c) &= \text{AutoImmune Rule Tier } (V0 \dots V3, \text{Scope, Path, Diff Size})
\end{aligned}$$

### 4.1 Candidate Cohort Separation
- **Scripted Cohort:** Evaluates hand-built candidates (`correct`, `overfitting`, `regressive`, `insecure`, `ineffective`, `slow`). Demonstrates deterministic gate mechanics without stochastic model noise.
- **LLM Cohort:** Evaluates model-generated candidates. Each candidate records the model name (`model` in `evidence.jsonl` and `patches.json`) and its normalized diff (`diff` in `patches.json`); each request attempt records its cache key (§5), which hashes the prompt messages, model, endpoint and temperature. There is no per-candidate prompt hash: `run.json` records `provenance.prompts_sha256` (a hash of the two system prompts) per run. The temperature is stored in the cache entry; `run.json` records only `config.diag_temperature`. Fields added later are absent from the earliest runs: the raw response hash (attempt `raw_sha256`, patch `raw_output_sha256`), `patch_sha256` in `evidence.jsonl`, and `provenance.prompts_sha256`.

---

## 5. Offline Replay & Reproducibility Protocol

1. **Deterministic Cache Hashing:**
   - Each LLM request is keyed by SHA-256 over the JSON list `[CACHE_KEY_VERSION (2), base_url, model, messages (JSON, sorted keys), temperature, sample_index]` (`LLMProvider.cache_key` in `pipeline/providers.py`). `max_tokens` is not part of the key.
   - Stored in [`cache/<HASH>.json`](../../cache/) with the provider URL, model, temperature, messages, response and recording time.
2. **Replay Mode Execution:**
   - Invoked via: `python -m pipeline run --fault <ID> --diag-mode replay --patch-mode replay`.
   - In replay mode the provider makes no network request. It reads `cache/<HASH>.json`; a missing entry stops the run with a `ProviderError` ("replay cache miss: ... not found"), and an entry recorded under cache key version 1 with "replay cache version mismatch".
   - Replay reproduces a recorded live response without an API key only when its version-2 entry is present. Of the 103 entries in the local `cache/`, 28 predate cache key version 2 and are rejected by replay; `cache/` is git-ignored apart from 40 committed entries, 28 of them version 1. Of the six replay runs in `runs/`, one completed (`f06-replay-replay-20261110t050659z`, whose patch duplicates `f06-live-live-20261110t050146z/F06-live-1`); five stopped on a replay cache miss.
