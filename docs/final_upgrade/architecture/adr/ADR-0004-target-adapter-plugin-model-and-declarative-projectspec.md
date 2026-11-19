# ADR-0004: Target adapter plugin model with a declarative ProjectSpec; no arbitrary command execution from API callers

| Field | Value |
|---|---|
| Status | Proposed — pending integration sign-off |
| Date | 2026-11-19 |
| Package | P02 |
| Deciders | Integration owner and team. **Not signed.** Drafted by an AI agent. |
| Implementation | **PROPOSED.** Owner package: P03 (adapter interface, `java-maven` and `python-pytest` adapters, registration). P06 handles input hardening. |
| Defects addressed | D1 (positive evidence parsing), D2, D3 (manifest), D4 (protected scanner files), D5 (adapter Dockerfile template), D13, D14 |
| Kernel references | `project_spec.schema.json` (`ProjectSpec`, `Environment`), `target_adapter.schema.json` (`TargetAdapterManifest`), `run_context.schema.json#/$defs/SourceManifest`; [02 §4.1–4.4](../02_domain_model.md) |
| Replaces / wraps | Hard-wired order-service logic in `pipeline/sandbox.py`, `pipeline/providers.py`, `pipeline/deploy.py`, `pipeline/orchestrator.py`; `config/probes.yaml`, `config/fault_probes.yaml` |

## Context

The runtime is hard-wired to one Java service and to the fault catalogue:

**Source and runner setup**
- `sandbox.prepare_patched_app()` and `run_gates()` copy `repo/app` and apply `faults/<id>/inject.diff`.
- `MAVEN_IMAGE = "maven:3.9-eclipse-temurin-17"` and `SEMGREP_IMAGE = "semgrep/semgrep:1.100.0"` are tags, not digests (`pipeline/sandbox.py:38-39`).
- Maven flags are code constants (`MVN`, line 44).
- `providers.py` assumes `JAVA_ROOT = "app/src/main/java/"` (line 64 at `dc56b50`).

**Deployment and detection**
- `deploy.py` assumes `/actuator/health` and one Dockerfile in the patched tree.
- `orchestrator._fault_probes()` (line 33) selects detection probes from `config/fault_probes.yaml` by **fault id**. Detection therefore knows which fault it is looking for (D14).

**Patch scope**
- Nothing restricts which files a candidate may change (D2). A candidate can add `app/.mvn/maven.config` with `-DskipTests`, so tests do not run while the exit code is 0 (D1).
- A candidate can also edit `pom.xml`, `Dockerfile`, tests or `.semgrepignore` (D4, D5).

**Required next**
- P03 needs a second ecosystem (Python/pytest) and a second deployable service, without forking the engine.
- An unknown stack must be rejected clearly.

## Decision

1. **Adapters are reviewed platform code, not tenant data.**
   - Each adapter is a Python module implementing interface `target-adapter-v1`, plus a `TargetAdapterManifest` identified by `adapter_id@adapter_version` and `implementation_sha256`.
   - v1 adapters: `java-maven`, `python-pytest` (`AdapterId` enum).
   - Adapters ship in the platform image. There is no runtime plugin discovery: no Python entry points, no `pip install` of third-party adapters, no URLs.
   - Adding an ecosystem is a code change with review, contract tests and a new `AdapterId` in a new contracts version (ADR-0014).
2. **Adapters plan and parse; the kernel decides.**

   | Adapter does | Kernel does |
   |---|---|
   | Classifies files into `ManifestFile.class` (`production`, `test`, `build`, `config`, `protected`, `sensitive`, `other`) | Builds the `SourceManifest` without executing repository code |
   | Plans commands from its fixed exec-form `AdapterCommand.argv` (no shell; the only placeholder is `{test_selector}`, filled from validated `TestId`s) | Runs scope admission `scope-v1` on the parsed diff |
   | Parses evidence: JUnit XML into `TestEvidence` and test inventories; Semgrep JSON into `ScanEvidence`; compile output into `BuildEvidence` | Computes every `GateStatus` with `gate_verdict()` (S-G2), so an adapter cannot weaken PASS rules |
   | Supplies the package recipe and the Dockerfile **template** (ADR-0005) | Records `CandidateBuild` and verifies digests |
   | Runs its capability check at registration | Stores `Registration.capability_check` |

   The Python `Protocol` signatures are owned by P03. The JSON contract is fixed by the kernel.
3. **ProjectSpec is declarative, closed and immutable** (`project_spec.schema.json`).

   | Field | Content |
   |---|---|
   | `source` | `git` with an `https` URL on the operator host allowlist (SSRF guard), or `local_lab` with a worker-configured `local_root_id`, never a raw path |
   | `adapter` | Binding pinned by manifest hash |
   | `paths` | `production_roots`, `test_roots`, `extra_protected`, `sensitive`, `max_patch_bytes`, `max_patch_files` |
   | `commands` | `CommandId`s that must exist in the pinned adapter manifest |
   | `target_tests` | Owner-declared reproducer and invariant tests |
   | `health` | `HealthContract`: readiness, probes with URL paths only, metrics |
   | `detection` | `DetectionPolicy` |
   | `runtime_policy` | Policy label plus decision-config artifact |
   | `llm` | `LlmPolicy` |
   | `limits` | `ResourceLimits` |
   | `environment_ids`, `registration` | Environments and the human approver |

   - A change is a new `spec_version`; rows are never updated.
   - `RunContext` pins the spec, the adapter and nine further behaviour-affecting units by byte hash: 11 config units in total (D13).
4. **No arbitrary command execution from API callers.**
   - The API accepts only a ProjectSpec JSON that validates against the closed schema.
   - No field is a shell string, a free-form `argv`, an environment variable map, a Dockerfile or a script path.
   - `argv` lives only in reviewed adapter manifests.
   - Repository-provided configuration (CI files, `.autoimmune.yml`, the repo `Dockerfile`) is never read as instructions.
5. **Protected paths are enforced before execution (D2).**
   - Each adapter's `default_protected` must contain the S-G3 list. The kernel schema enforces this per adapter:
     - **java-maven:** build files, the Maven wrapper and `.mvn/`, Docker files, tests, scanner ignores, test-classpath hooks, migrations, logging config, scripts, binaries.
     - **python-pytest:** packaging files, `conftest.py`, site hooks and `.pth` files, tests, scanner ignores, Docker files, scripts, binaries.
   - A ProjectSpec may add protected paths, never remove them.
   - Inadmissible means: a protected path, a test path, a path outside `production_roots`, traversal, a symlink or binary, or a size over the limits. An inadmissible candidate gets `not_run (inadmissible_candidate)` for every gate and a `REJECT` decision. Nothing executes.
   - Admission is re-run on the exact diff bytes at release preflight (S-G5).
6. **Support levels and the capability matrix.**

   | `support_level` | Meaning |
   |---|---|
   | `supported` | `contract_tests.passed = true` (the schema enforces this) |
   | `experimental` | Until the contract tests pass |
   | `benchmark_only` | Source-only, `capabilities.deploy = false` |

   An unknown ecosystem is refused at registration with an explicit reason. Registration also refuses any source root that contains `faults/`, `hidden_tests/` or `labels.json` (`CapabilityCheck.evaluator_paths_absent`).
7. **Order-service is onboarded like any other project.**
   - Its ProjectSpec uses `java-maven`. Health is `HealthContract.readiness.path = /actuator/health` as data, not code.
   - The 4 probes in `config/probes.yaml` become `ProbeSpec`s with `recorded_from_digest`.
   - `config/fault_probes.yaml` and everything under `faults/` move to benchmark/evaluator metadata (ADR-0010). The runtime detector uses the project's full probe set, never a per-fault subset.

### Capability matrix (summary; every cell is PROPOSED until the P03 contract tests pass)

The detailed, machine-readable matrix is the sibling P02 data file [`contracts/v1/adapter_capabilities.json`](../../../../contracts/v1/adapter_capabilities.json) (PROPOSED, not a kernel file). If this summary and that file disagree, the kernel schemas win first and then that file. This table only records the architecture-level consequence.

| `Capabilities` field | `java-maven` (order-service) | `python-pytest` (sample service chosen in P03) | Evidence the kernel requires |
|---|---|---|---|
| `source_acquire`, `build`, `test`, `test_selection`, `test_inventory` | true | true | `SourceManifest`; `BuildEvidence.compiled_files >= 1`, `build_files_unchanged`; JUnit XML `TestEvidence` with an executed-id inventory |
| `scan`, `scan_coverage` | true (Semgrep 1.100.0, `--disable-nosem`) | true | `ScanEvidence.coverage_complete`, `suppressions_disabled` |
| `package`, `deploy`, `health`, `metrics`, `logs`, `rollback` | true (Spring Boot executable jar via the adapter template, `lab_container`) | **false in v1**: source-only, incidents arrive as failed-test triggers. The adapter file records that kernel-v1 has no field for a runtime entrypoint, container port or metric convention (its ADP-03). | `CandidateBuild`, `Observation`, `Verification` |
| `canary` | false until P08 delivers the canary and it passes acceptance (then a new `adapter_version`) | false | Release machine L6/L8 |

Other ecosystems (Gradle, multi-module Maven, npm, Go, .NET, Python without pip/pytest, Java 8/11 Defects4J builds) are **unsupported** until an adapter passes the contract tests and a `contracts/v2` `AdapterId` exists.

**Consequence for P03 acceptance.** P03 asks for "a second unrelated deployable example service". With `python-pytest` source-only in kernel-v1, there are two options, and the integration owner must choose:
- **(a)** a second, unrelated Spring Boot service on `java-maven`, which is deployable;
- **(b)** a kernel v2 change that adds deploy fields for Python.

Option (a) needs no kernel change, and it is what the adapter file proposes as owner decision OD-ADP-01.

**Registering order-service.** `ProjectSource` has no subdirectory field, and the repository root contains `faults/`, which registration refuses. Order-service is therefore registered as `local_lab` with a worker-side root mapping to `<repository>/app` (sibling ADP-10), never the repository root.

## Alternatives considered

| Option | Pros | Cons | Verdict |
|---|---|---|---|
| Free-form commands in project config (CI-style `run:` strings) | Works for any build | Any API caller with project-write rights can run arbitrary commands on platform workers; conflicts with the P02 rule; argv cannot be reviewed | Rejected |
| Repository-provided config or Dockerfile | Zero onboarding effort | Candidate patches can modify it (D2, D5); the config is untrusted input | Rejected |
| Dynamically loaded third-party adapter packages | Extensible | Supply-chain risk: unreviewed code inside the trusted worker | Rejected |
| Auto-detection / buildpacks | Little configuration | Network access, non-determinism, hidden behaviour; hard to hash into provenance | Rejected |
| **Reviewed in-tree adapters plus a closed declarative ProjectSpec** | D2 enforced before execution; behaviour hashed (D13); reviewable | Every ecosystem needs developer work; non-standard builds are unsupported | **Chosen** |

## Consequences

**Positive**
- `-DskipTests` via `.mvn/maven.config`, test or scanner-ignore edits, and Dockerfile edits are rejected before any container starts.
- Even if something slipped through, V1/V2 PASS still needs positive test evidence (ADR-0005, GateResult rules).

**Negative**
- Detection behaviour changes for F01/F06-style runs. Moving from fault-specific probes to the full project probe set means kernel-engine study runs are a new condition. They must not be pooled with legacy runs: their gate suite is `gs-2`, they carry a `research_tag`, and they need a `ProtocolDeviation` if a frozen protocol assumed the old behaviour.
- Some patches that the legacy engine sent to ESCALATE (e.g. a diff touching `pom.xml` = "outside diagnosed file") are now REJECTed by admission. B3 semantics are unchanged: every gate is `not_run`, and decide-v1 rejects any gate that did not pass. What changes is which candidates reach the gates. RQ1 must report this as an admission effect.

## AGENTS.md impact (needs owner approval)

- *Decision*: ESCALATE still lists "a config/security-sensitive path". This ADR adds a step **before** the gates: patches to protected paths (build files, tests, scanner config, Docker files, migrations) are inadmissible and REJECTed.
- *Layout*: `faults/` stays, but becomes evaluator/benchmark data that the runtime never reads.

## Verification (planned; not executed)

| Check | Owner |
|---|---|
| Adapter contract tests for both ecosystems, with sample manifests (positive and negative) | P03 |
| Negative tests: a candidate adds `.mvn/maven.config`, edits `pom.xml`, `Dockerfile`, a test or `.semgrepignore`; each is inadmissible and no container runs | P03/P06 |
| Registration refuses an unknown ecosystem, a traversal or symlink escape, an oversized file, a non-allowlisted URL, and a source tree with `faults/` | P03/P06 |
| The kernel ban-list scan finds no `fault_id`, `candidate_kind` or label field in runtime payloads | P02/P03 |
