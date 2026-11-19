# 04 Target adapters: plugin contract, capabilities and supported ecosystems (kernel-v1)

> **Status: PROPOSED for P02 integration sign-off. Not frozen, not approved, not implemented.** Written 2026-11-19 by an AI agent for package P02 (adapters task). No adapter, registry, kernel function or contract test described here exists in the repository yet; every "the adapter does X" sentence below is a requirement on the P03 implementation. The machine-readable form is [`contracts/v1/adapter_capabilities.json`](../../../contracts/v1/adapter_capabilities.json). Both are subordinate to the frozen kernel: `contracts/v1/target_adapter.schema.json` and the other `contracts/v1/*.schema.json` files win any disagreement, and a disagreement is a defect of this document.

Names in `code` are kernel names (entities, fields, enum values) from `contracts/v1/` and [02_domain_model.md](02_domain_model.md) / [03_state_machines.md](03_state_machines.md). Defects D1–D14 are the P00 baseline audit facts. `KI-xx`, `OD-xx` and `EV-xx` are the open items in section 15. Every `file:line` citation of current code refers to commit `dc56b50`, the base of `upgrade/phase-01`. P01 is editing several of those files in uncommitted work, so working-tree line numbers can differ; resolve a citation with `git show dc56b50:<path>`.

## 0. Decisions in one page

1. **A target adapter plans and parses; it never decides and never executes.** It classifies source paths, renders allowlisted exec-form commands, maps JUnit testcases to test ids, names scan targets and extracts stack frames. The worker executes plans in the isolated runner; the kernel function `gate_verdict()` decides every `GateStatus`; `decide-v1` and later policies decide tiers; the Release state machine decides release outcomes. An adapter therefore cannot weaken a PASS rule (D1).
2. **Commands are adapter-owned, versioned and hashed.** API callers and `ProjectSpec` name `CommandId`s only (`CommandBinding`), never argv, paths or environment variables. Changing an argv is a new `adapter_version` and a new `implementation_sha256`, pinned in every `RunContext` (D13).
3. **Every adapter declares production roots and protected paths.** `default_protected` must contain the kernel list for its ecosystem (schema `contains` rules) and may only grow; `ProjectSpec.paths` may narrow production roots and add protection, never remove it. Admission `scope-v1` rejects out-of-scope candidates before any execution and again at release preflight (D2).
4. **Each capability has a required-evidence list.** A capability counts as exercised only when the kernel-recorded evidence in section 7 exists; exit codes alone never pass (D1, D4).
5. **Two ecosystems in v1.** `java-maven` (Java 17, Maven 3.9, JUnit 5; deployable for Spring Boot 3 executable jars) is the first adapter; `python-pytest` (Python 3.12, pip, pytest) is the second and is **source-only in v1** because kernel-v1 has no field for a runtime entrypoint or container port (ADP-03, OD-ADP-01). Everything else is unsupported until it has an `AdapterId` and passes `adapter-contract-v1`.
6. **Support is earned by contract tests.** A manifest is `experimental` until the 35-test suite `adapter-contract-v1` passes on its reference service at a recorded engine commit (`ContractTests`); study runs require `supported` (rule P-7). Benchmark-only targets are never deployable.

## 1. Terms and boundaries

| Term | Meaning in this document |
|---|---|
| Target adapter | Code module implementing interface `target-adapter-v1` plus its `TargetAdapterManifest` row. Identity `adapter_id@adapter_version` + `implementation_sha256`. Platform-level, not tenant data. |
| Release adapter | P08's environment driver (`deploy_mode` `lab_container`, optional `compose_canary`). Generic over target adapters; it consumes the target adapter's runtime template and never runs repository commands itself. |
| Benchmark harness | P11's evaluator-side tool that turns a fault package (`faults/<id>/`) into a source commit and a failed-test trigger. It is not an adapter and never runs inside the runtime plane. |
| Kernel | Pure, adapter-independent engine functions (acquisition, admission `scope-v1`, JUnit parsing, `gate_verdict()`, hashing) plus the state machines. Proposed location in 09 section 2. |
| Reference service | The sample service on which an adapter's contract tests run (order-service for `java-maven`; a new service chosen by P03 for `python-pytest`). |

What sits where (PROPOSED; no box exists yet):

```mermaid
flowchart LR
    PS["ProjectSpec + Environment<br/>(declarative data, API)"] --> RC["RunContext<br/>(immutable, hashed, 11 config units)"]
    TAM["TargetAdapterManifest<br/>(code release, hashed)"] --> RC
    RC --> W["worker stage handler"]
    W -- "classify / plan / render" --> A["target adapter<br/>(pure functions)"]
    A -- "CommandPlan (argv, profile, writes, env)" --> W
    W -- "launch, network none,<br/>no secrets, no evaluator mounts" --> R["isolated runner"]
    R -- "exit code, logs, report files" --> W
    W -- "parse_junit + adapter id mapping" --> A
    W --> GV["kernel gate_verdict()"]
    GV --> GR["GateResult (insert-only)"]
```

## 2. Interface `target-adapter-v1` (PROPOSED)

The kernel fixes `interface_version` to the constant `target-adapter-v1` and says adapters "only plan commands and parse evidence". The Python surface below makes that concrete for P03. All methods are pure: no I/O, no Docker, no network, no clock, no randomness. That keeps every adapter unit-testable without Docker (static contract tests AT-M/AT-P/AT-R/AT-S).

```python
class TargetAdapter(Protocol):                       # PROPOSED, adapters/base.py
    manifest: TargetAdapterManifest                  # static data; content_sha256 recomputed on load

    # source (capability source_acquire)
    def classify(self, path: RelPath, policy: MergedPathPolicy) -> ManifestClass: ...
    def check_layout(self, files: Sequence[ManifestFile]) -> list[str]: ...        # [] = layout supported

    # planning (capabilities build, test, test_selection, package)
    def plan(self, phase: CommandPhase, command_id: CommandId,
             test_ids: Sequence[TestId] = ()) -> CommandPlan: ...                   # argv rendered, env allowlist, writes
    def reproducer_paths(self, test_ids: Sequence[TestId]) -> list[RelPath]: ...    # where supplied test_source goes

    # evidence parsing (capabilities test, test_inventory, scan_coverage, logs)
    def junit_case_to_test_id(self, classname: str, name: str, file: str | None) -> TestId | None: ...
    def scan_targets(self, files: Sequence[ManifestFile]) -> list[RelPath]: ...     # files_expected for V3
    def stack_frames(self, text: str) -> list[Frame]: ...                           # resolved by the kernel

    # release (only when capabilities.package / deploy / metrics are true)
    def runtime_template(self) -> RuntimeTemplate: ...       # adapter-owned Dockerfile text, container port
    def package_artifact(self, produced: Sequence[RelPath]) -> RelPath: ...          # exactly one, else error
    def metrics_convention(self) -> MetricsConvention | None: ...
```

Kernel functions that adapters must not reimplement: source fetch and blob reading, `scope-v1` admission, the build-files hash, report-directory reset, the JUnit XML parser, `TestCounts`, the executed-id inventory and `BaselineComparison`, the Semgrep argv built from `ScanSpec`, `gate_verdict()`, and all hashing (canonical JSON v1).

Adapter-owned constants that are not manifest fields (container port, metric family, stack-trace grammar, test-id grammar, compiled-output globs, report directory, environment allowlist) live in the adapter module, so `implementation_sha256` and the engine `code_sha256` cover them (D13). They are listed per adapter in `adapter_capabilities.json#/adapters/*/adapter_owned_constants`.

## 3. Lifecycle

Every operation below runs inside a job that holds its lease (03 section 8.3) and writes its facts in one transaction. "Executes repository code" means the step runs code from the target tree and therefore only happens inside the isolated runner.

| # | Operation | Capability | Kernel place | Runner profile | Executes repo code | Adapter part | Replaces / wraps today |
|---|---|---|---|---|---|---|---|
| 1 | Acquire source | `source_acquire` | Run `PREPARING`, job `run.prepare`; registration `CapabilityCheck` | none (worker) | no | `classify`, `check_layout` | `pipeline/sandbox.py:203 prepare_patched_app`, `:224 run_gates` copying `repo/app`; `pipeline/orchestrator.py:101 _source_files` |
| 2 | Admit candidate | (kernel) | `run.draft`; again at `ReleaseRecheck` (S-G5) | none | no | path classes | nothing today (P00 ledger G1: no path restriction) |
| 3 | Build (V0) | `build` | `candidate.validate` | `validate` | yes | `plan(compile)` | `pipeline/sandbox.py:224` V0 block, `:115 classify` |
| 4 | Reproducer tests (V1) | `test_selection` | `run.baseline` (must fail), `candidate.validate` | `validate` | yes | `plan(test_reproducers)`, `reproducer_paths` | V1 block copying fault-named `faults/<id>/target_test/*.java` |
| 5 | Existing suite (V2) | `test`, `test_inventory` | `run.baseline` (must pass), `candidate.validate` | `validate` | yes | `plan(test_suite)`, `junit_case_to_test_id` | V2 block (`mvn -o test`, exit code only) |
| 6 | Scan (V3) | `scan`, `scan_coverage` | `run.baseline` (once per run), `candidate.validate` | `scan` | no | `scan_targets` | `pipeline/sandbox.py:163 _semgrep` |
| 7 | Package | `package` | Release `BUILDING` | `build` | yes | `plan(package)`, `package_artifact`, `runtime_template` | `pipeline/deploy.py:119 build_image`, `app/Dockerfile` |
| 8 | Deploy | `deploy` | Release `SMOKE_TESTING` .. `PROMOTING` | none (release worker) | yes | runtime template only | `pipeline/deploy.py:345 deploy`, `:420 release`, `:138 _run_app` |
| 9 | Health | `health` | detector, smoke test, health window, verifications | none | no | none (ProjectSpec data) | `pipeline/deploy.py:157 _health`, `pipeline/observe.py:140 check`, `config/fault_probes.yaml` |
| 10 | Metrics | `metrics` | detector windows, health window | none | no | `metrics_convention` | `pipeline/observe.py:87 REQUEST_METRIC`, `:126 scrape` |
| 11 | Logs | `logs` | incident creation | none | no | `stack_frames` | `pipeline/detector.py:156 docker_logs`, `pipeline/providers.py:388 FRAME_RE` |
| 12 | Rollback | `rollback` | Release `ROLLING_BACK` | none | yes | runtime template only | `pipeline/deploy.py:379 rollback`, `:388 rollback_verified`, `:286 restore_baseline` |
| 13 | Canary | `canary` | Release `CANARY` (optional, P08) | none | yes | none | nothing (current release is "local simulated traffic, not a production canary") |

### 3.1 Acquire source (no repository code runs)

PROPOSED kernel procedure for P03:

1. Resolve `ProjectSource`: `git` (https, host on the operator allowlist, `credentials_ref` resolved only in the worker) or `local_lab` (a worker-configured root id, never a raw path from the API).
2. Read the pinned commit's tree with `git ls-tree -r -z <commit>` and blob bytes with `git cat-file --batch`. No checkout, so no hooks, no `.gitattributes` filters or `eol` conversion (identical bytes on Windows and Linux), no LFS smudge, no submodule recursion. Mode `120000` (symlink) and `160000` (gitlink) entries become `RejectedEntry`.
3. Normalise paths to `RelPath`; refuse traversal, Windows-reserved characters, case collisions (Docker Desktop on Windows mounts case-insensitive filesystems), oversize files, more than 20 000 files, and every evaluator pattern (`faults/`, `hidden_tests/`, `labels.json`, `oracle*`). In v1 any refused entry inside a production or test root fails acquisition (`source_acquisition`).
4. The adapter classifies each file (section 6.2) and checks the layout.
5. The kernel computes `manifest_sha256` and stores the manifest as a write-once artifact (role `source_manifest`). Workspaces are materialised from these stored bytes, never from a live checkout, so later edits on the host cannot leak into a run.

### 3.2 Build, test and scan (V0–V3)

The frozen gate plan (`RunContext.gates`) always contains V0–V3 (V4 only when a versioned study enables it). For each gate the worker:

1. creates a fresh workspace from the manifest bytes, applies the exact candidate diff bytes (`git apply`, host-side, no repository code), and for V1 copies the supplied reproducer sources (`Incident.symptom.supplied_tests`, role `test_source`) to `reproducer_paths()`. Reproducer sources never enter the V2 tree, prompts or the release build;
2. computes `build_files_sha256` over workspace files of class `build` or `protected` and compares it with the manifest (V0);
3. deletes and recreates the adapter's report directory (`target/surefire-reports/`, `.ai-reports/`), so a report planted in the tree is never counted (AT-D08);
4. asks the adapter for a `CommandPlan` and launches it in the runner profile with `--network none`, the adapter's environment allowlist (everything else empty), the per-project read-only dependency seed, non-root user, dropped capabilities, no Docker socket, no secrets and no evaluator mounts (`RunnerProfile` constants; P06 hardens further);
5. reads reports only from `test_reports.globs`, parses them with the kernel parser (DOCTYPE/entities refused, size caps), maps testcases to ids with the adapter, records the inventory and calls `gate_verdict()`.

V3 is kernel-driven: the scanner argv comes from `ScanSpec` (`semgrep`, pinned `scanner_version`, `--disable-nosem`), the ruleset is the `scanner_rules` config unit mounted read-only, and the worker writes its own `.semgrepignore` at the scan root (`trusted_ignore_file`). Adapters declare no `scan`-phase command (rule P-6, ADP-09). The adapter only says which manifest files the scan must cover (`scan_languages_by_extension`), from which the kernel computes `files_expected`, `files_scanned`, `changed_files_unscanned` and `coverage_complete`.

### 3.3 Package, deploy, health, metrics, logs, rollback

- **Package (D5).** Runs `plan(package)` in the `build` runner profile: network none, read-only dependency seed (`CandidateBuild.cache` = `readonly_seed`). The kernel then builds the image from the **adapter template**, never from the repository's `Dockerfile` (protected path): `FROM` the digest-pinned `images.runtime_base`, `COPY` the single packaged artifact, non-root `USER`, fixed `ENTRYPOINT`, and no `RUN` step. It records `build_input_sha256`, `recipe_sha256`, `build_artifact_sha256` and the image digest. Skipping tests inside the adapter-owned package argv (`-Dmaven.test.skip=true`) is safe only because package runs after V1/V2 passed on the same diff bytes, bound by `build_input_sha256`. A candidate cannot set it, because `.mvn/**` and `pom.xml` are protected.
- **Deploy (D6, D8).** The release worker holds the `EnvironmentLease`, names every container from `RunContext.resource_namespace`, publishes only ports from `Environment.port_block`, and records `cutover_intent_at` before the first switch. The adapter contributes only the template's container port (`java-maven`: `SERVER_PORT=8080`). No adapter chooses a container name, host port, volume or image tag.
- **Health and metrics.** Health is project data (`ProjectSpec.health`: readiness path and expected status, project-level GET probes, latency limit), so no Actuator path is assumed. Every probe runs on every check; `CapabilityCheck.baseline_probes_ok` rejects probes that fail on the healthy baseline. That retires `config/fault_probes.yaml`, which selects probes per fault id today (P00 ledger PR1/PR2, D14). Metrics use the adapter's `metrics_convention` (histogram family and labels); windows below `min_requests` are never judged "good", and with `telemetry_required` missing metrics are a breach.
- **Logs.** The detector reads bounded, redacted logs of the namespaced container. The adapter's `stack_frames()` handles plain and structured logs (order-service logs JSON through logstash-logback-encoder). The kernel resolves frames to manifest production files. Without an application frame, rule-mode diagnosis returns `status unknown`; oracle localisation from `fault.json` (`pipeline/providers.py:405 RuleProvider`) is never used at runtime (D14).
- **Rollback.** Swap back to `Release.baseline.image_digest` and verify it (`Verification.running_digest == expected_digest`, readiness and probes OK). If verification fails, the release ends `UNVERIFIED` and the environment is quarantined (D8). Rollback never uses git (AGENTS.md rule kept).

## 4. Capability flags

The kernel defines 14 flags (`target_adapter.schema.json#/$defs/Capabilities`). "Anything false is refused by the engine, never emulated" (rule P-9): no fallback to host builds, global containers or default probes.

| Group | Flags | Rule |
|---|---|---|
| Validation minimum | `source_acquire`, `build`, `test`, `test_selection`, `test_inventory`, `scan`, `scan_coverage` | Required for any adapter bound to a Run (P-4). The gate plan always holds V0–V3, and `decide-v1` turns every non-pass into REJECT, so without these an adapter can only ever produce REJECT. |
| Release | `package`, `deploy`, `health`, `rollback` | All or nothing: kernel CAP-1 (`deploy => package, health and rollback`). |
| Observability | `metrics`, `logs` | `metrics` is required by `canary` (CAP-2) and by health windows with `telemetry_required`. `logs` is needed for stack-trace incidents. |
| Optional | `canary` | P08 only, after AT-D22 passes. False in every v1 proposal. |

Rules (K = kernel, enforced by schema or kernel invariant; P = PROPOSED code check, see `capability_rules` in the JSON):

| Id | Rule | Enforced by |
|---|---|---|
| CAP-1..CAP-4 | `deploy => package, health, rollback`; `canary => deploy, metrics`; `test => test_inventory`; `scan => scan_coverage` | schema |
| CAP-5, CAP-6 | `supported => contract_tests.passed`; `scan => ScanSpec present` | schema |
| CAP-7, CAP-8 | `ProjectSpec.health` non-null needs `health`; `deploy_mode != none` needs `deploy` | kernel invariants (code) |
| P-1 | `benchmark_only => deploy = canary = false, runtime_base null` | code + AT-M04 (**schema gap, verified**, ADP-01) |
| P-2 | `deploy = false => runtime_base null, no package binding, deploy_mode none` | code + AT-M04 (**schema gap, verified**) |
| P-3 | `contract_tests.passed => passed_at_commit and report set` | code + AT-M04 (**schema gap, verified**) |
| P-4 | validation minimum present for any adapter bound to a Run | code at registration and RunContext freeze |
| P-5 | argv exec-form: `argv[0]` in the adapter tool allowlist, no shell or inline-script flag, one `{test_selector}` at most | code + AT-M03 (**schema cannot express it; `sh -c` validates**) |
| P-6 | no `scan`- or `inventory`-phase commands in v1 | code + AT-M03 |
| P-7 | `study` / `study_ablation` runs require `supported` | code at RunContext freeze (P05) |
| P-8 | `experimental` adapters never bound to `release_mode auto_apply_lab` | code at Environment update (P08) |
| P-9 | false capabilities are refused, never emulated | code (P03, P05, P08) |
| P-10 | production roots are namespace-scoped (section 6.3) | code at registration + AT-P04 |

How capabilities propagate (all existing kernel rules): `ProjectSpec.commands.*` ids must exist in the manifest; `RunContext.release.deploy_allowed` = adapter `deploy` AND `deploy_mode != none` AND a release mode that creates releases AND a purpose that permits acting; `GatePlanItem.command_id` references the bound command ids; `CandidateBuild.recipe_sha256` covers the adapter template.

## 5. Declarative configuration and the command allowlist

No API caller can make the engine run a command it chose. The only executable strings are `AdapterCommand.argv` entries shipped in a reviewed adapter release.

| Item | Set by | Form | Can carry a command? |
|---|---|---|---|
| `ProjectSpec.adapter` (`AdapterBinding`) | admin via API | `adapter_id`, exact `adapter_version`, `manifest_content_sha256` | no |
| `ProjectSpec.commands` (`CommandBinding`) | admin | one `CommandId` per slot (`build`, `test_selected`, `test_all`, `package`) that exists in the pinned manifest | no |
| `ProjectSpec.paths` (`PathPolicy`) | admin | globs: production roots narrow the adapter defaults; `extra_protected` only adds; `sensitive`; admission limits | no |
| `ProjectSpec.target_tests` | admin | `TestId`s that must match the adapter grammar | no |
| `ProjectSpec.health` | admin | URL paths (`UrlPath`, no host), `GET` only, expected status/body | no |
| `ProjectSpec.limits` | admin | numbers; gate timeouts can only lower `timeout_s_default` | no |
| `ProjectSpec.source` | admin, after owner approval | allowlisted https URL or worker root id; `credentials_ref` is a secret name | no |
| Run request | operator | project, incident, purpose, `Idempotency-Key` | no |
| Adapter argv, images, environment, templates | adapter code release (reviewed PR, new version) | versioned, hashed into `implementation_sha256` and `RunContext.config_bundle[adapter_manifest]` | yes, only here |

Placeholder rules (ADP-12). The only placeholder is `{test_selector}`, filled from at most 50 sorted, de-duplicated `TestId`s that pass the **adapter** grammar. The kernel `TestId` pattern (`^[^\s]+$`) alone admits option-like ids such as `-p` and `--rootdir=/` (verified by the scratch probe, section 16), so the adapter grammar is the real guard:

| Adapter | Grammar | Rendering |
|---|---|---|
| `java-maven` | `^[A-Za-z_$][A-Za-z0-9_$]*(\.[A-Za-z_$][A-Za-z0-9_$]*)+(#[A-Za-z_$][A-Za-z0-9_$]*)?$` | one argv element `-Dtest=<id>,<id>` |
| `python-pytest` | `^(?!-)[A-Za-z0-9_][A-Za-z0-9_./-]*\.py(::[A-Za-z_][A-Za-z0-9_]*)+$` | one argv element per id |

A failing id fails the run as `invalid_context` before anything executes. Neutral names only: a reproducer id never contains a fault id (D14; today's `F01TargetTest` naming is replaced by harness-supplied neutral names).

Runner environment: the adapter's `env_allowlist` is the whole environment, and variables that change tool behaviour are set empty on purpose: `MAVEN_OPTS`, `MAVEN_ARGS`, `JAVA_TOOL_OPTIONS`, `JDK_JAVA_OPTIONS`, `PYTEST_ADDOPTS`, `PYTEST_PLUGINS`. They are among the ways a test run can be switched off outside the repository (D1).

## 6. Path policy: production roots, test roots and protected paths (D2)

### 6.1 Per-adapter defaults (full lists in the JSON)

| | `java-maven` | `python-pytest` |
|---|---|---|
| Production roots (upper bound) | `src/main/java/**`, `src/main/resources/application*.properties`, `application*.yml`, `application*.yaml` | `src/*/**/*.py` (package-scoped by construction); flat layout declares `<pkg>/**/*.py` |
| Test roots | `src/test/**` | `tests/**`, `test/**`, `**/test_*.py`, `**/*_test.py`, `**/conftest.py` |
| Kernel protected list (schema `contains`) | 28 entries: build files and wrapper (`pom.xml`, `.mvn/**`, `mvnw*`, `settings.xml`), Docker files, `src/test/**`, Semgrep ignores/config, `.github/**`, `.git/**`, `.gitattributes`, `.gitmodules`, test-classpath hooks (`junit-platform.properties`, `META-INF/services/**`, `spring.factories`, `META-INF/spring/**`), migrations, `logback*.xml`, scripts and binaries | 27 entries: packaging (`pyproject.toml`, `setup.py`, `setup.cfg`, requirements/constraints, `*.lock`, `Pipfile*`, `tox.ini`, `pytest.ini`, `noxfile.py`), `conftest.py`, tests, `sitecustomize.py`, `usercustomize.py`, `*.pth`, Semgrep files, CI/git, Docker, `*.sh`, `*.so`, `*.pyd` |
| PROPOSED additions (OD-ADP-03) | `toolchains.xml`, all of `src/main/resources/META-INF/**`, `application-test*.{properties,yml,yaml}` (test-profile config read by tests), `.env*`, keys/keystores, compose files, `Makefile`, other CI files | Windows scripts, bytecode and build outputs (`*.pyc`, `__pycache__/**`, `*.whl`, `*.egg-info/**`), `MANIFEST.in`, `.python-version`, `.env*`, keys, `migrations/**`, `alembic/**`, compose, `Makefile`, `.gitattributes`, `.gitmodules` |

The `java-maven` kernel list already closes the P00 D1 example: a candidate adding `app/.mvn/maven.config` with `-DskipTests` is inadmissible (`protected_path`) before anything runs. Even if admission were bypassed (contract test AT-D05 does this on purpose), V1/V2 could not pass with `no_tests_executed`.

### 6.2 Classification precedence (PROPOSED, ADP-04)

`ManifestFile.class` is single-valued, but a file can match several policies (`application.properties` is both a production root and sensitive). Proposed precedence: 1 evaluator pattern → refused; 2 protected and an adapter build-file glob → `build`; 3 test roots → `test`; 4 other protected → `protected`; 5 production roots → `production`; 6 sensitive outside production roots → `sensitive`; 7 adapter config globs → `config`; 8 → `other`.

Consequence: a sensitive file under a production root is class `production`, so it can be the `DiagnosedFile` (whose `path_class` is the constant `production`). Sensitivity is applied by the decision policy from `PathPolicy.sensitive`, so under B3 such a patch still ESCALATEs, exactly as `config/decision.yaml sensitive_paths` does today. Only `production` files are patchable (admission) and only they can become the diagnosed file (D3).

Registration also rejects a `ProjectSpec` whose production roots, resolved against the manifest, share a file with protected or test globs (kernel invariant). Checked on the real order-service tree in section 16: no overlap.

### 6.3 Namespace-scoped roots: classpath and import shadowing (PROPOSED, ADP-05)

A patch can make tests pass without fixing anything by **shadowing** test-library code. On the Surefire test classpath `target/classes` precedes dependency jars, so a production class declared in package `org.junit.jupiter.api` would replace JUnit's own class. In Python, a new top-level module such as `src/json.py` on `sys.path` shadows the standard library. In both cases the reports are genuine, so positive evidence alone does not catch it. Analysis only; not executed (EV-01 lists the checks to run).

Mitigations proposed for v1, inside the frozen kernel:

- **Rule P-10 at registration.** `java-maven` production roots under `src/main/java` must name a literal base package of at least two segments (order-service: `src/main/java/com/autoimmune/orders/**`). `python-pytest` roots must contain a literal package directory below the import root, so no top-level module is patchable. Python then gets `outside_production_roots` at admission (AT-P04).
- **Java V0 class-namespace check.** A path rule is not enough for Java, because `javac` does not tie a source file's directory to its `package` declaration. After compiling, every `target/classes/**/*.class` must lie under a package directory named by the production roots; otherwise V0 is not a pass. Kernel-v1 has no dedicated reason code, so it is proposed as `fail` / `compile_failed` with an explicit `reason` text: it is a candidate catch, and it happens before any test code runs. A v2 contract should add a dedicated `namespace_violation` code.

### 6.4 Admission flow

`scope-v1` runs in the trusted worker on each recorded candidate before any gate executes, using the adapter classes. Its rules are those of the kernel `ScopeViolation.rule` enum (`protected_path`, `outside_production_roots`, `test_path`, `path_traversal`, `absolute_path`, `symlink`, `binary_patch`, `mode_change`, `rename_or_copy`, `not_in_manifest`, `case_collision`, `too_many_files`, `too_large`, `evaluator_path`, `malformed_diff`). An inadmissible candidate gets `not_run` / `inadmissible_candidate` for every gate and a REJECT decision. It is never executed or deployed, and admission runs again on the exact diff bytes at release preflight (`ReleaseRecheck.admission_ok`, S-G5).

## 7. Required execution evidence per capability (D1, D4)

A capability is exercised only when the kernel recorded the evidence below. Field names are kernel fields; the JSON lists each one with its kind, and the scratch harness checked that every one exists in the schemas. For gates the pass conditions are the kernel's `GateResult` rules; this table adds which adapter input feeds each field.

| Capability | PASS / ok requires (kernel-recorded) | Adapter input | Non-pass mapping (kernel codes) |
|---|---|---|---|
| `source_acquire` | `SourceManifest` with `manifest_sha256`, regular files only, no evaluator path, no refused entry inside a root; `CapabilityCheck.evaluator_paths_absent` | `classify`, `check_layout` | `RejectedEntry` `symlink` / `evaluator_path` / `case_collision`; Run FAILED `source_acquisition` |
| `build` (V0) | `BuildEvidence`: `apply_exit_code` 0, `build_exit_code` 0, `build_files_unchanged` true (kernel hash), `compiled_files` ≥ 1; runner exit 0, not timed out, network none | compile argv, `compiled_output_globs`, class namespace (java) | `fail apply_failed` / `compile_failed` / `build_files_changed`; `error tool_error`; `timeout`; namespace violation → `fail compile_failed` (ADP-05); exit 0 with zero compiled files → `error tool_error` (ADP-06) |
| `test` (V2) | `TestEvidence`: ≥ 1 report from the globs, counts from report files, `executed` ≥ 1, `failed` = `errored` = 0, selector `suite_minus_reproducers` | test_suite argv, report globs, `junit_case_to_test_id` | `fail tests_failed`; `inconclusive report_missing` / `report_unparseable` / `no_tests_executed`; `error`; `timeout` |
| `test_selection` (V1) | selector `reproducers`, ≥ 1 `required_test_ids`, `required_missing` = `required_failed` = []; candidate: baseline V1 was `fail` / `tests_failed` | grammar, rendering, `reproducer_paths` | `inconclusive required_test_missing`; `fail required_test_failed` (failed, errored **or skipped**); Run FAILED `no_reproducer` / `non_reproducing_reproducer` |
| `test_inventory` | `executed_ids_sha256` + `executed_ids_ref` (role `test_inventory`); `BaselineComparison.missing_ids_count` = 0 and `skipped_increase` = 0, from the two inventories | stable id mapping | `inconclusive baseline_tests_missing` / `skipped_increase` / `baseline_missing`; Run FAILED `baseline_suite_failing` |
| `scan` (V3) | `ScanEvidence`: pinned version, `ruleset_sha256` = pinned `scanner_rules`, `rules_loaded` ≥ 1, `suppressions_disabled`, no scanner error of any level, findings list present, only low-severity new findings | `ScanSpec`, `images.scan` | `fail new_high_finding`; `inconclusive rules_not_loaded` / `ruleset_mismatch` / `suppression_not_disabled` / `findings_missing` / `baseline_missing`; `error scanner_error`; Run FAILED `baseline_scan_inconclusive` |
| `scan_coverage` | `files_scanned` = `files_expected`, `files_skipped` = [], `changed_files_unscanned` = [], `coverage_complete` | `scan_languages_by_extension` | `inconclusive scan_coverage_incomplete` |
| `package` | `CandidateBuild`: `build-isolated`, network none, `readonly_seed` or none, `adapter_template`, `build_input_sha256` (= approval binding), `recipe_sha256`, artifact hash, digest | package argv, `package_artifact`, `runtime_template` | Release ABORTED `build_failed` / `build_timeout` |
| `deploy` | `cutover_intent_at` before the switch; namespaced `ObservationTarget.container_name`; running digest = candidate digest; `Verification.verified` for PROMOTED | container port | `recheck_failed`, `smoke_failed` (ABORTED); `promotion_unverified` (UNVERIFIED, quarantine) |
| `health` | `ReadinessResult.ok`; every `ProbeResult.body_ok` and `latency_ok` on every check; `HealthWindow.verdict` passed (never from `incomplete`); `baseline_probes_ok` at registration | none | `Breach` `readiness_down`, `no_answer`, `probe_mismatch`, `probe_latency`, `observer_suspended`, `foreign_image`; rollback `breach` |
| `metrics` | `MetricsResult.available`, `requests` ≥ `min_requests` (null = unknown, never 0), p95 and 5xx share within `MetricsSpec` | `metrics_convention` | `metrics_p95`, `metrics_5xx`, `metrics_unavailable`; rollback `telemetry_missing` |
| `logs` | `IncidentSymptom.stack_trace` artifact (redacted, capped) and excerpt; null when absent | `stack_frames` | none (no frame → rule diagnosis `unknown`, never oracle) |
| `rollback` | `RollbackRecord.target_digest` = baseline digest; `Verification` verified with running digest = target, probes OK | none | Release UNVERIFIED `rollback_unverified`, environment quarantined |
| `canary` | `canary_steps_done` = configured steps; per-step `min_requests` and `min_duration_s` | none | rollback `breach` / `telemetry_missing` |

**Residual risk, stated plainly.** JUnit reports are written inside the untrusted runner, so production code that runs during the tests can forge them. The contract raises the bar from "exit code 0" to "a deliberately forged report that is consistent with the baseline inventory, with test sources and build files unchanged and no namespace shadowing". It does not make forgery impossible. Stronger separation, such as a report writer outside the tested process, belongs to P06 and is not promised here.

### 7.1 Scanner contract and config files (D4, OD-ADP-02)

`ScanSpec` fixes Semgrep, the pinned version (`1.100.0`, today's tag at `pipeline/sandbox.py:39`), `--disable-nosem` and a trusted ignore file. Today's `_semgrep` (`pipeline/sandbox.py:163`) has no `--disable-nosem`, counts only `level == "error"` entries and honours the candidate tree's ignore files (P00 ledger G3).

**Interaction to decide (OD-ADP-02).** Under the kernel coverage rule, any changed file the scanner did not scan makes V3 `inconclusive`. `config/semgrep.yml` has Java rules only, so a patch to `application.properties` (config faults of the F04 type) could never pass V3. Either the trusted ruleset gains at least one `generic`-language rule covering the configured extensions (`java-maven` maps `.properties`, `.yml`, `.yaml` to `generic`), or config files leave the production roots and such faults become unrepairable by the kernel. Both choices change outcomes relative to legacy B3 rows. They are `gs-2` behaviour and are never pooled with `gs-legacy-1`. `python-pytest` likewise needs Python rules in the ruleset before it can pass V3. Whether Semgrep 1.100.0's JSON output reports scanned and skipped paths precisely enough for `files_scanned` has not been verified (EV-01).

## 8. Isolation, dependencies and naming (D5, D6, D12, D13)

- **Dependency seed (ADP-07, PROPOSED).** Validation is offline (`AdapterCommand.network` is the constant `none`), and the runner gets a per-project read-only cache (`RunnerProfile.dependency_cache`, pattern `ai-<slug>-deps-<12hex>`). Nothing in kernel-v1 contracts the step that fills that cache. Proposal for P06: an onboarding-only seed step with egress limited to an allowlisted package host, run from the **baseline commit's protected build files** and never from candidate bytes. The volume is named by the build-files hash and recorded in the `CapabilityCheck` report. `java-maven` uses `mvn dependency:go-offline`; `python-pytest` uses `pip install --only-binary=:all: --target /deps/site-packages`, so installing runs no repository code. Build files are protected, so a candidate can never change the dependency set. This replaces the single global `autoimmune-m2` volume (`pipeline/sandbox.py:40`) and the BuildKit cache mount with network in `app/Dockerfile:5,7`.
- **Images by digest.** `AdapterImages` are `ImageRef`s with `@sha256:`. The JSON leaves digests `null` with "P03 pins"; none is invented here.
- **Naming (D6).** Adapters never name runtime resources. The kernel derives names from `RunContext.resource_namespace` (`ai-<slug>-<run12>`), proposed as `<namespace>-<b|c<ordinal>>-<gate>-<attempt>` for gate containers, plus labels `io.autoimmune.run_id`, `io.autoimmune.project` and `io.autoimmune.lease_token` (the last is a kernel name). Kernel inconsistency ADP-08: `Slug` allows 32 characters, but the namespace pattern allows 20 for the slug part.
- **Evaluator isolation (D12, D14).** No adapter input contains fault ids, `fault.json`, hidden tests, labels, oracle reports, reference fixes or injections. Runner profiles mount no evaluator store, and AT-D20 ban-list-scans every adapter output.
- **Provenance (D13).** `RunContext` pins the adapter (`AdapterRef`: id, version, manifest hash, implementation hash) and the `adapter_manifest` and `runner_profiles` config units. `implementation_sha256` is the LF-normalised module hash, so a Windows and a Linux checkout hash the same.

## 9. Contract tests: `adapter-contract-v1` (PROPOSED)

35 tests: 12 static (no Docker) and 23 Docker-backed on the reference service. Full definitions, including expected kernel codes, are in `adapter_capabilities.json#/contract_test_suite`. Proposed location: `tests/contracts/adapters/` (09 section 3).

| Group | Tests | What they prove |
|---|---|---|
| Manifest (static) | AT-M01 schema + hashes; AT-M02 protected list only grows; AT-M03 exec-form argv (P-5, P-6), report paths; AT-M04 capability consistency (CAP-1..CAP-6, P-1..P-4); AT-M05 TestId grammar and rendering | the manifest cannot carry a weaker rule than the kernel |
| Paths (static) | AT-P01 classification and DiagnosedFile eligibility; AT-P02 every protected entry inadmissible and never executed; AT-P03 every `ScopeViolation` rule; AT-P04 namespace-scoped roots | D2, D3 |
| Reports and logs (static) | AT-R01 Surefire and pytest fixtures → counts, ids, inventory hash; AT-R02 missing, empty, malformed, DOCTYPE and oversize reports; AT-S01 stack frames from plain, JSON and Python traces | D1, D14 |
| Execution (Docker) | AT-D01 acquisition runs no repository code; D02 baseline build evidence; D03 build failures; D04 reproducer fails on baseline and passes on fix; **D05 skip-tests attacks never pass**; D06 skipped or removed tests; D07 suite regression; D08 pre-seeded report discarded; D09 timeout and cleanup; D10 tool error; D13 fully offline | D1, D5, D6 |
| Scan (Docker) | AT-D11 clean baseline scan with full coverage; **D12 blinding attempts** (`nosemgrep`, candidate `.semgrepignore`, warn-level errors, unscanned changed file, ruleset mismatch) | D4 |
| Release (Docker, deploy adapters only) | AT-D14 isolated reproducible package; D15 baseline lab deploy and probes; D16 health breaches; D23 metrics windows and missing telemetry; D17 verified rollback and UNVERIFIED path; D18 bounded, redacted logs; D19 two concurrent runs do not collide; D22 canary (only if `canary`) | D5, D6, D8, D9 |
| Isolation and repeatability | AT-D20 no evaluator mounts and ban-list scan; AT-D21 baseline gates twice give identical statuses and id sets (flaky detection) | D12, D14, D1 |

Rules:

- **Supported** = every static test plus every Docker test whose capability is true, passing on the reference service at one engine commit, recorded in `ContractTests` (`suite_version` `adapter-contract-v1`, `passed`, `passed_at_commit`, `report` with role `capability_report`). Rule P-3 adds that `passed` requires the commit and the report.
- **Admission bypass** (AT-D05, AT-D06) exists only in the contract harness, to prove the evidence rule independently of admission (defence in depth). It is not importable by the worker, and its GateResults are `origin synthetic_fixture`.
- **Adapter tests and project checks are different things.** Adapter contract tests prove the adapter once per `adapter_version`. Each `ProjectSpec` version runs a `CapabilityCheck` on its own pinned commit (subset AT-D01, D02, D11, D15, D21, plus baseline probes and evaluator-path absence) before it becomes active.
- Any behaviour change gives a new `adapter_version`, which starts `experimental` and runs the suite again. `ProjectSpec` pins the exact version and manifest hash, so a project never silently picks up a new adapter.

## 10. Supported ecosystem matrix

| Ecosystem row | `adapter_id` | Status (v1) | Deployable | Reference service |
|---|---|---|---|---|
| Java 17, Maven 3.9, JUnit 5 (`temurin-17`) | `java-maven` | **First adapter.** `experimental` until `adapter-contract-v1` passes (P03) | Spring Boot 3 executable jars via the adapter template (`lab_container`); other single-module Maven projects are validate-only (`deploy_mode none`) | order-service (`app/`) |
| Python 3.12, pip, pytest (`cpython-3.12`) | `python-pytest` | **Second adapter.** `experimental` until the suite passes (P03) | **No (source-only, failed-test triggers).** Kernel-v1 has no field for runtime entrypoint, container port or metric convention (ADP-03) | new service chosen by P03 |
| JDK 8/11, Ant, Defects4J CLI | none | unsupported; a benchmark adapter needs a new `AdapterId` (contracts/v2) or a pinned subset that builds under `java-maven` with JDK 17 (ADP-02) | never (benchmark-only) | P11 decides |
| Maven multi-module | none | unsupported in `java-maven` 1.x | no | none |
| Gradle, Kotlin, Scala | none | unsupported | no | none |
| Python with poetry/uv/conda, non-pytest runners | none | unsupported in `python-pytest` 1.x (unittest suites only if pytest collects them) | no | none |
| Node, Go, .NET, Ruby, Rust | none | unsupported until an adapter passes `adapter-contract-v1` and a contracts/v2 `AdapterId` exists | no | none |

`support_level` semantics: `experimental` allows purposes `repair`, `demo` and `contract_test`, with release modes up to `approval_required`. `supported` allows every purpose and `auto_apply_lab` where the Environment says so. `benchmark_only` is source-only and never deployed; in kernel-v1 no adapter id exists for it, so source-only benchmark targets are expressed **at project level** (no Environment, `deploy_mode none`, `health` null) with `java-maven` or `python-pytest`. A benchmark-only target never becomes deployable by registering an Environment: kernel CAP-8 plus P-1/P-2 refuse it.

## 11. First targets (PROPOSED registrations; P03 performs them)

**order-service** (`java-maven`), from the JSON `targets[0]`:

- Source: `local_lab`, root id `order-service`, mapped by worker configuration to `<repository>/app`. It is **never** mapped to the repository root, because the root contains `faults/` and registration refuses evaluator paths (ADP-10: `ProjectSource` has no subdirectory field). Kernel paths are relative to `app/`, so legacy evidence paths `app/src/main/...` become `src/main/...`. The P04 importer records that prefix change.
- Paths: production `src/main/java/com/autoimmune/orders/**` and `src/main/resources/application.properties`; tests `src/test/**`; sensitive `**/application*.properties` and `**/security/**` (glob form of `config/decision.yaml sensitive_paths`, now case-insensitive, closing part of P00 ledger G4); admission limits 5 files / 16 KiB (OD-ADP-04; B3's `max_diff_lines: 20` stays in the decision policy).
- Health: readiness `/actuator/health` 200 `UP`; the four project-level probes of `config/probes.yaml`, re-recorded at registration with `recorded_from_digest`; metrics `/actuator/prometheus` with today's thresholds (window 15 s, 20 requests, 5xx share 0.05 = 500 bp, p95 2000 ms). `config/fault_probes.yaml` is not carried over.
- Environment `lab`, `lab_container`, `release_mode approval_required`, a two-port `port_block` replacing `host_port 18080` and `candidate_port`.

**Second service** (`python-pytest`): unrelated to order-service, with real failing and invariant tests, onboarded from clean source without engine changes (P03 acceptance). It is source-only under `python-pytest` 1.x. If a second **deployable** service is required, the v1 route is a second Spring Boot service through `java-maven` (OD-ADP-01).

**Benchmark faults** (P11): the evaluator-side harness applies `inject.diff` in a lab mirror, commits the faulty tree with a neutral message, and registers or reconciles that commit. Reproducers are supplied as neutral-named `test_source` artifacts. The runtime never sees fault ids, `fault.json`, `inject.diff`, hidden tests or labels. The legacy CLI (`python -m pipeline run --fault ...`) keeps working unchanged as the benchmark entry point until P05 rewires it.

## 12. What each decision replaces or wraps

The full list (29 entries, each checked against the current file and line) is `adapter_capabilities.json#/legacy_replacement`. Summary:

| Today | Kernel replacement | Owner |
|---|---|---|
| `pipeline/sandbox.py:38-41` image tags, global `autoimmune-m2` cache, order-service `TEST_DIR` | digest-pinned `AdapterImages`, per-project read-only seed, `reproducer_paths()` | P03, P06 |
| `pipeline/sandbox.py:115 classify` (exit code = pass) | `gate_verdict()` over positive evidence | P03 (kernel function) |
| `pipeline/sandbox.py:163 _semgrep` | `ScanSpec` + coverage evidence | P03, P06 |
| `pipeline/sandbox.py:203 prepare_patched_app`, `pipeline/providers.py:160 check_patches` (host copy + `inject.diff`) | workspace from `SourceManifest` bytes; injection only in the evaluator-side harness | P03, P11 |
| `pipeline/deploy.py:37-39` global container names and baseline tag; `:119 build_image` | namespaced Environment slots, `Environment.current.image_digest`, isolated package + adapter template | P08 (+P03 template) |
| `pipeline/deploy.py:157`, `pipeline/observe.py:126,140` hard-coded Actuator paths; `pipeline/observe.py:87` metric name | `ProjectSpec.health`, `MetricsSpec`, `metrics_convention` | P07, P08 |
| `pipeline/orchestrator.py:33 _fault_probes` + `config/fault_probes.yaml` | project-level probes only | P03 |
| `pipeline/providers.py:63-64, 388, 405` order-service package, Java-only frame regex, oracle localisation | manifest-resolved frames per adapter grammar; `unknown` without a frame | P07 |
| `pipeline/provenance.py:43 code_sha256` (`pipeline/*.py`, not recursive) | `EngineRef.code_sha256` over `pipeline/`, `contracts/`, `adapters/`, `worker/` | P04 |

The legacy pipeline stays runnable for regression and benchmark comparison. Nothing above deletes it; the new code paths are added beside it (09 section 4).

## 13. D1–D14 coverage of this contract

| D | Closed here by | Owned elsewhere |
|---|---|---|
| D1 | evidence per capability (section 7), report rules, env allowlist, namespace checks; AT-D05/D06/D08/D21 | `gate_verdict()` rules in the kernel schema |
| D2 | protected lists, production roots, classification, admission, P-10; AT-M02, AT-P02..P04 | admission implementation (P03), preflight (P08) |
| D3 | only class `production` files can resolve to a `DiagnosedFile` (AT-P01) | DecisionInput `din-1` (P05/P09) |
| D4 | `ScanSpec`, coverage, scan languages; AT-D11/D12 | ruleset content (P06/P09) |
| D5 | package via adapter template, network none, read-only seed, digests; AT-D13/D14 | release machine (P08) |
| D6 | adapters choose no names, ports or volumes; AT-D19 | leases and fencing (P05/P08) |
| D7 | not an adapter concern | Approval binding (P08/P16) |
| D8 | deploy, health, metrics and rollback evidence; AT-D16/D17/D23 | Release machine (P08) |
| D9 | verified rollback evidence | durable jobs and recovery (P05) |
| D10 | not an adapter concern | transactional store (P04) |
| D11 | not an adapter concern | snapshots and UI (P13–P17) |
| D12 | manifest refuses evaluator paths; no evaluator mounts; AT-D01/D20 | evaluator store (P04/P12) |
| D13 | manifest + implementation hash + recipe hash pinned in `RunContext`; AT-M01/D14 | config bundle (P05) |
| D14 | neutral TestIds, project-level probes, no fault data in adapter inputs; AT-M05/D20/S01 | prompt leak check (P07) |

## 14. Work handed to packages

| Package | Takes from this document |
|---|---|
| P03 (Agni) | interface, both adapters and manifests (pin digests), kernel acquisition/admission/JUnit/`gate_verdict()`, `adapter-contract-v1`, order-service and second-service registrations, rules P-1..P-6, P-10 |
| P04 (Nehal) | store manifests, `ContractTests` reports (role `capability_report`), import mapping of `app/` path prefix, recursive engine code hash |
| P05 (Nehal) | `CommandPlan` execution in stage handlers, rule P-7, namespace grammar, ADP-08 resolution |
| P06 (Agni) | runner profiles, dependency seed (ADP-07), report-forgery residual risk, EV-01 checks |
| P07 (Agni) | `stack_frames` use, metrics convention, failed-test trigger for source-only targets, rule-mode `unknown` |
| P08 (Nehal) | release adapter over `runtime_template`, rule P-8, AT-D14..D19/D22/D23 with P03 |
| P09 (Agni) | ruleset decisions for config files (OD-ADP-02), namespace Semgrep rule if adopted, V4 as a versioned gate |
| P11 (Agni / operator) | benchmark harness outside the runtime plane; ADP-02 decision on Defects4J-style sources |

## 15. Open items (not decided here)

Kernel issues (also returned to the integration owner). **Status after the 2026-11-19 integration review** (consolidated register: [KERNEL_ISSUES.md](KERNEL_ISSUES.md)):

| Id | Status |
|---|---|
| ADP-01 | OPEN (low, v2): code rules P-1..P-3 + AT-M04 |
| ADP-02 | CLOSED for ids: `AdapterId` is a pattern (data, M1), so a benchmark-only adapter (e.g. `java-defects4j`, JDK pinned by digest) is a new registered row; `AdapterEcosystem` enums stay closed (v2) |
| ADP-03 | OPEN (v2): python-pytest stays source-only (OD-ADP-01) |
| ADP-04 | OPEN (low): precedence in 6.2 |
| ADP-05 | CLOSED: java-maven production roots must be namespace-scoped (project_spec schema rule; P-10 is now schema-checked) and V0 pass requires `BuildEvidence.class_namespace_ok = true` with no `classes_outside_namespace` (gate_result schema rule; negatives `d01_gate_result_v0_pass_class_outside_namespace`, `d02_project_spec_java_root_not_namespace_scoped`) |
| ADP-06 | OPEN (low): mapped to error/tool_error |
| ADP-07 | DECIDED for v1: host-only admin CLI `deps-seed` writes the seed manifest as a `config` artifact (ADR-0005, sandbox_profiles.json); typed record in v2 |
| ADP-08 | CLOSED: `Slug` is 3-20 characters, equal to the namespace slug part |
| ADP-09 | OPEN (low): reserved (P-6) |
| ADP-10 | OPEN (low): local_lab root mapping |
| ADP-11 | CLOSED: event types `project.onboarding_requested`, `project.capability_checked`, `project.spec_registered` |
| ADP-12 | CLOSED for the leading-dash case: `TestId` is `^[A-Za-z0-9_][^\s]{0,299}$` (negative `d01_run_context_option_like_test_id`); per-adapter grammars stay in placeholder_rules |

The SYNTHETIC fixtures `target_adapter.java_maven.json` and `project_spec.ordersvc.json` are regenerated from `adapter_capabilities.json` (command ids `mvn.compile`, `mvn.test.selected` with `-Dtest={test_selector}` and the D1 flags, `mvn.test.all`, `mvn.package`; production roots `src/main/java/com/example/orders/**` + `src/main/resources/application.properties`; sensitive `**/application*.properties`; limits 16384 bytes / 5 files), and `tests/contracts/test_profiles_policies_adapters_v1.py::test_adapter_matrix_matches_kernel_grammar_and_fixture` keeps them aligned (m10).

Original list:

- **ADP-01** TargetAdapterManifest does not enforce `benchmark_only => deploy/canary false, runtime_base null`, `deploy false => runtime_base null`, or `passed => passed_at_commit/report set`. **Verified** on synthetic manifests (section 16).
- **ADP-02** `AdapterId` and `AdapterEcosystem` enums are closed. Defects4J-style benchmarks need contracts/v2 or a JDK 17 Maven subset.
- **ADP-03** No kernel field for in-container port, runtime entrypoint or metric family/labels. Deploy conventions must be adapter constants, and Python deployability cannot be declared in v1.
- **ADP-04** `ManifestFile.class` is single-valued while roots overlap with `sensitive` and config, and `DiagnosedFile.path_class` is constant `production`. Precedence proposed in 6.2.
- **ADP-05** No `scope-v1` rule or reason code for namespace/classpath shadowing. Mitigation proposed in 6.3.
- **ADP-06** No reason code for "build exited 0 but produced no compiled output". Proposed `error` / `tool_error`.
- **ADP-07** The network-enabled dependency seed step is not contracted. P06 must define it.
- **ADP-08** `Slug` (3–32 characters) vs `resource_namespace` slug part (1–20). **Verified**: a valid 30-character slug cannot form a namespace.
- **ADP-09** `AdapterCommand.phase` includes `scan` and `inventory`, but V3 has `command_id` null and `CommandBinding` has no inventory slot. Proposed: reserved (P-6).
- **ADP-10** `ProjectSource` has no subdirectory field. order-service can register only through a `local_lab` root mapping or a mirror repository.
- **ADP-11** No Event types for project registration, capability checks or adapter registration, so onboarding has no audit event in v1.
- **ADP-12** The kernel `TestId` pattern admits option-like ids (**verified**), and `{test_selector}` rendering is unspecified. Adapter grammars proposed in section 5.

Owner decisions: **OD-ADP-01** python-pytest source-only in v1; **OD-ADP-02** config files and the Semgrep ruleset; **OD-ADP-03** proposed protected additions; **OD-ADP-04** order-service admission limits.

Empirical checks not run (**EV-01**): Surefire `-DfailIfNoTests` / `-Dsurefire.failIfNoSpecifiedTests` behaviour with the pinned plugin, Semgrep 1.100.0 scanned/skipped path reporting, pytest `junit_family=xunit2` ids, classpath shadowing on order-service. All are Docker work for P03/P06 in AT-D04, D05, D11, D12 and AT-P04.

## 16. Validation (executed 2026-11-19)

Scratch harnesses outside the repository (not deliverables; P03 should commit equivalents under `tests/contracts/`). Python run from the repository root as `PYTHONPATH=.venv/Lib/site-packages "/c/Program Files/Python312/python.exe" -B <script> .` with jsonschema 4.26 (Draft 2020-12) and a local `referencing` registry built from `contracts/v1/*.schema.json`.

1. `probe_kernel.py`: probes `target_adapter.schema.json` with synthetic manifests (`origin synthetic_fixture`, placeholder digest `sha256:000…`, not real pins). Exit 0. Result: the kernel rules (protected `contains`, `supported => passed`, `deploy => rollback`, `scan => scan_coverage`) reject as expected. The gaps ADP-01 (benchmark_only with deploy, deploy false with runtime_base, passed without commit/report), ADP-09 (scan-phase command) and P-5 (`sh -c` argv) all **validate**, so they need code checks. A valid 30-character slug cannot form a `resource_namespace` (ADP-08), and `-p`, `--rootdir=/` are accepted by the kernel `TestId` pattern (ADP-12).
2. `check_capabilities.py`: checks `adapter_capabilities.json` against the kernel and the repository. It checks capability names and descriptions verbatim; every status/reason pair against the `GateResult` rules (read from the schema, not hand-copied); every enum value; every evidence `kind.field` against the schemas; and each adapter proposal as a synthetic `TargetAdapterManifest`. It also checks rules P-2, P-4..P-6 and P-10, the TestId grammars on accept/reject samples, the order-service registration classified on the real tracked tree (`git ls-tree -r HEAD app/`), and all 29 legacy file:line citations, resolved with `git show dc56b50:<path>`. Final output: `RESULT: 696/696 checks passed, 0 failed`. The first run found two defects in this package's own JSON (no `metrics` contract test; kernel java-maven list miscounted as 30, actually 28). A later run found 29 citation failures because P01 had started editing `pipeline/*.py` in the shared working tree. The citations were rebased onto `dc56b50`: five `pipeline/providers.py` lines had been read from P01's modified copy and were corrected. The harness now reads the base commit, and every fix was made before the final run. order-service classes: build 1 (`pom.xml`), production 10 (9 Java files + `application.properties`), protected 3 (`.dockerignore`, `Dockerfile`, `logback-spring.xml`), test 3; no production/protected overlap.
3. `mutate.py`: 8 deliberate mutants of the JSON (drop `**/pom.xml`, illegal status/reason pair, wrong citation line, `sh -c` argv, overlapping production root, permissive TestId grammar, non-existent evidence field, deploy without rollback). Result: 8/8 caught, exit 0.

Not exercised: anything requiring Docker, PostgreSQL, a real adapter module or a second service. No contract test in section 9 has been run. These checks validate the contract documents, not the system.
