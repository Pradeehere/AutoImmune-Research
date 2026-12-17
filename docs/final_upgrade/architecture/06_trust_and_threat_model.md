# 06 Trust boundaries, threat model, sandbox profiles and network policy

> **Status: PROPOSED for P02 integration sign-off. Not frozen, not approved.** Written 2026-11-19 by an AI agent for package P02 (security task). Machine-readable companions: [`contracts/v1/sandbox_profiles.json`](../../../contracts/v1/sandbox_profiles.json) and [`contracts/v1/network_policies.json`](../../../contracts/v1/network_policies.json). The frozen kernel (`contracts/v1/*.schema.json`, `state_machines.json`, [02](02_domain_model.md), [03](03_state_machines.md)) is referenced, never changed; kernel observations are in section 16. Everything not marked VERIFIED or IMPLEMENTED is **PROPOSED** and owned by a downstream package (P03-P18).

Line numbers refer to commit `dc56b50` (HEAD). During this session the P01 package was editing several of the cited modules in the uncommitted working tree (`deploy.py`, `observe.py`, `orchestrator.py`, `providers.py`, `record.py`, ...). Observed P01 changes that touch this document (127.0.0.1 port binding in `deploy.py`, a lab lock, a `stdin_noninteractive` approval source) are unreviewed and are **not** counted as implemented here. `pipeline/sandbox.py` is unchanged from HEAD.

## 1. Scope, assumptions, non-goals

| Topic | Position |
|---|---|
| Deployment | One Windows 11 laptop with Docker Desktop 29.8.0 per developer; Docker Compose is the primary install; Kubernetes is optional and unverified (`deploy/kubernetes/` has no controller or cluster, P00 O4). |
| Targets | Team-owned, explicitly onboarded repositories (order-service first, a second Python service via P03). **Third-party or Internet-supplied repositories are not accepted in v1**: a container on Docker Desktop is not a hard isolation boundary (RR-01). Accepting them needs a dedicated Linux VM or a vetted sandbox runtime and an independent review (P06). |
| Execution exposure | Private lab only. No public endpoint can start a run, upload code or reach a runner. A public site, if any, is static (section 12). |
| Model boundary | Unchanged: a model is used only in `diagnose()` and `draft_patches()`, bounded logged retries, no tool calls, no agent loop (`LlmPolicy.stages`, `LlmPolicy.tool_calls`, `LlmCall.tools_offered`, `Job.model_egress`). |
| Integrity | Unchanged: hidden tests, labels, oracle data and reference fixes never reach the runtime; missing/timeout/error/not-run is never PASS (kernel `GateStatus`, `gate_verdict()`). |
| Candidate adversariality (v1 assumption, m8) | LLM and scripted candidates are treated as **non-adversarial for evidence integrity**: gs-2 gate PASS rests on JUnit XML written inside the untrusted container, and deliberate report forgery by code in the test JVM is out of scope for v1 (adversarial evaluation is a non-goal). Cheap cross-check that is in scope: `gate_verdict()` makes V1/V2 `inconclusive` unless the runner console summary (`TestEvidence.runner_summary`, Maven "Tests run/Failures/Errors/Skipped") equals the XML counts (reference check `test_counts`, negative `d01_gate_result_v2_pass_reactor_summary_disagrees`). Settled before the protocol freeze (RF1). |
| Non-goals (no measured purpose yet) | gVisor/Kata/Firecracker on Docker Desktop (not available), Vault or a KMS (env vars + Docker secrets suffice for 3 users), mTLS between containers on one host, a WAF, a service mesh, Kubernetes NetworkPolicy as the enforcement mechanism. Each can be added later as a versioned profile when a measured need appears. |

## 2. Evidence and status legend

Status markers used in this document and both JSON files:

| Marker | Meaning |
|---|---|
| VERIFIED | Present in the current code **and** observed by an executed probe on 2026-11-19 (E-xx below). |
| IMPLEMENTED | Present in the current code (file:line), not executed by this package. |
| PARTIAL | Exists but weaker than required; the "today" text says what. |
| PROPOSED | Not implemented. "compat" cites a probe showing the proposed value works with the current images. |
| NOT_AVAILABLE | The platform cannot provide it; a compensation is named. |

Probes executed by this package (throwaway containers and networks, all removed afterwards; no repository file was written; Git Bash needs `MSYS_NO_PATHCONV=1` for container paths):

| Id | Command (abridged) | Result |
|---|---|---|
| E-01 | `pipeline.sandbox.sandbox_args(name, [("autoimmune-m2","/m2","ro")], workdir="/tmp")` = `docker run --rm --name … --network none --memory 2g --cpus 2 --pids-limit 512 --cap-drop ALL --security-opt no-new-privileges --user 1000:1000 -e HOME=/tmp -v autoimmune-m2:/m2:ro -w /tmp`, entrypoint `sh -c` probe (id, `/proc/self/status`, cgroup files, `/sys/class/net`, `/proc/mounts`, write tests, socket test, env scan, `getent hosts`) in `maven:3.9-eclipse-temurin-17` | exit 0: uid 1000, CapEff = CapBnd = 0, NoNewPrivs 1, Seccomp 2, pids.max 512, memory.max 2147483648, cpu.max 200000/100000, interfaces `lo` only, rootfs **rw**, `/m2` ro and write denied, `/var/run/docker.sock` absent, no key/token/secret/pass variables, DNS failed |
| E-02 | `docker info --format '{{json .SecurityOptions}}'` | `["name=seccomp,profile=builtin","name=cgroupns"]`, cgroup v2, server 29.8.0 linux/amd64; no AppArmor, no userns entry |
| E-03 | `docker image inspect` (User, WorkingDir, RepoDigests) | `order-service:baseline` User '' (root); maven and semgrep images User '' ; semgrep WORKDIR `/src`; the code references tags only (`sandbox.py:38-39`, `app/Dockerfile:1,9`) |
| E-04 | proposed validate flags: `--pull never --network none --read-only --tmpfs /tmp:rw,nosuid,nodev,size=512m --memory 2g --memory-swap 2g --cpus 2 --pids-limit 512 --ulimit nofile=4096:4096 --ulimit core=0 --cap-drop ALL --security-opt no-new-privileges --init --user 1000:1000 -e HOME=/tmp -e LANG=C.UTF-8 -e TZ=UTC -v <copy of app/>:/work:rw -v autoimmune-m2:/m2:ro`, `mvn -o -B -Dmaven.repo.local=/m2/repository -Duser.home=/tmp test` | exit 0 in 36 s; `Tests run: 11, Failures: 0, Errors: 0, Skipped: 0`; 3 surefire XML reports; 0 "read-only file system" errors |
| E-05 | proposed scan flags (read-only root, tmpfs 256m, non-root, ruleset as a single read-only file) with `semgrep scan --config /rules/semgrep.yml --metrics=off --disable-version-check --disable-nosem --json /src/src/main` | exit 0 in 5 s; JSON `paths.scanned` = 9 files, **no `paths.skipped` key**; 0 results; 0 errors |
| E-06 | `order-service:baseline` with `--user 10001:10001 --read-only --tmpfs /tmp:…size=128m --cap-drop ALL --security-opt no-new-privileges --pids-limit 256 --memory 1g --memory-swap 1g --init` | Spring Boot started in 11.7 s; `/actuator/health` = UP |
| E-07 | same container on a `docker network create --internal` network with `-p 127.0.0.1:18990:8080`; probe from its network namespace | DNS failed; TCP 1.1.1.1:443 blocked; `host.docker.internal` unresolvable; 192.168.65.254:80 blocked. **The port was not published** (`NetworkSettings.Ports` empty; no answer on the host in ~120 s) |
| E-08 | same container on a normal bridge with `-p 127.0.0.1:18991:8080` | host `GET /actuator/health` = UP; `docker port` → `127.0.0.1:18991`; Windows `netstat`: `LISTENING 127.0.0.1:18991` only |
| E-09 | `command -v git patch` in the maven image | `/usr/bin/git` present, `patch` absent (Ubuntu 24.04.5) |

Existing regression tests that already cover parts of this (present, **not run** by this package because the Docker fixture writes into the live `runs/`, P00 W4): `tests/test_sandbox.py:65-81` (no hidden files in gate trees; network/memory/cpus/user/cap-drop flags), `:166-183` (network blocked, with a positive control), `:186` (timeout kills and removes the container).

## 3. Actors and assets

### 3.1 Actors

| Actor | Trust | Notes |
|---|---|---|
| Lab operator (student) | trusted, authenticated (`user:` principal, roles operator/admin) | starts runs, engages kill switch, onboards projects |
| Reviewer (student) | trusted, authenticated, role reviewer | approves/rejects ESCALATE and approval_required releases; never for a run they requested (SoD) |
| Viewer (guide, jury, teammate) | authenticated read-only | private console |
| Public visitor | untrusted, anonymous | static public site only |
| Human adjudicator (P12) | trusted for labels, **blind** | works from evaluator packets only (`BlindMapping`, `Adjudication.reviewer_pseudonym`) |
| Repository content and its authors | **untrusted** | source, build files, tests, comments (prompt injection), file names, symlinks, sizes |
| Model provider and model output | **untrusted** | diagnoses, diffs, explanations; may be steered by injected content |
| Candidate patch | **untrusted** | code that runs in V0-V3, in the release build and in the lab target |
| Lab target process | **untrusted** | candidate or injected (deliberately vulnerable) builds; its HTTP responses and logs feed incidents and prompts |
| Worker supervisor (incl. the release job kinds of the logical owner release worker, M4) | trusted code, high privilege | holds the Docker socket and the provider key (RR-06) |
| Runner container | untrusted execution environment | `validate`, `scan`, `build` kernel profiles |
| Offline evaluator | trusted, evaluator plane only | DB role `ai_evaluator`; runs `oracle-eval` |
| Scripts/CI holding API tokens | semi-trusted | may read and start runs; can **never** approve (`Authn.method` has no api_token) |
| LAN attacker | untrusted | same Wi-Fi/campus network as the laptop |

### 3.2 Assets

| Asset | Property at stake | Where it lives (proposed) | Today |
|---|---|---|---|
| Evaluator-only data: hidden tests, labels, oracle reports, reference fixes, fault injections, blind mappings, split manifests, `BenchmarkCase` facts (fault ids, expected symptoms, oracle localisation) | confidentiality towards runtime/model/UI; integrity | evaluator store + evaluator schema (`ArtifactRef.store = evaluator`, retention `evaluator_restricted`) | files in the same working tree as the runtime (`faults/*/hidden_tests`, `faults/*/candidates/labels.json`, `results/oracle_report.jsonl`); gitignored, not mounted in gates |
| Research integrity: GateResults, Decisions, DecisionInputs, LlmCalls, Releases, Events, sealed ResearchSnapshots | integrity, non-repudiation | PostgreSQL runtime schema (insert-only kinds, outbox) + write-once artifact store | append-only JSONL without a lock (`record.py:187-192`), reusable run ids (P00 C4) |
| Credentials: `LLM_API_KEY`, DB role passwords, session signing key, git `credentials_ref`, registry credentials, OIDC client secret (if used) | confidentiality | worker/api environment or Docker secret files outside the repository | `LLM_API_KEY` env var only (`providers.py:648-650, 746`) |
| Worker host and Docker daemon | integrity, availability | the laptop; the Docker socket is root on the Docker VM | the CLI process holds everything |
| Release privileges: EnvironmentLease, release writes of `ai_worker`, kill switch, `Environment.release_mode` | integrity | PostgreSQL + worker (release job kinds) | none (global container names, P00 C1) |
| Lab environment state (`Environment.current`, running images) | integrity, availability | Docker + PostgreSQL | global `autoimmune-app` |
| Dependency seed (Maven/PyPI cache) | integrity (poisoning) | per-project content-addressed read-only volume | global `autoimmune-m2`, seeded by hand |
| Scanner ruleset, probes, prompts, policy config | integrity (D4, D13, D14) | pinned in `RunContext.config_bundle` | files in `config/`, probes rewritten by `record_probes` |
| Prompts and raw model output | confidentiality (source code, possible secrets) | runtime store, `redaction = raw_restricted` (admin only) | `cache/*.json` with full messages |
| Target repository source | confidentiality towards the model provider (RR-12) | sent only from manifest production files | every `*.java`/`*.properties` under `src/main` (`orchestrator.py:101-108`) |
| Public research console | integrity of claims, no leakage | static `public_ok` publication snapshot | `frontend/public/data/evidence_snapshot.json` (team-private material, section 12) |
| Model budget | availability, money | `max_calls_per_run`, rate limits | bounded retries only |

## 4. Trust zones and boundaries

```text
 Z0 outside (Internet, LAN, anonymous)                      EXT: model provider | git host | registries
   |  B1 static GET            |  B2 HTTPS + session (127.0.0.1 by default)        ^ B4 model egress (2 jobs)
   v                           v                                                   | B7 clone (run.prepare)
 Z1 public static site     Z2 edge proxy -> FastAPI (ai_api) --B3--> Z6 PostgreSQL + runtime artifact store
   ^                           |  commands only, no socket, no egress                ^
   | B11 public_ok snapshot    v                                                     | B3 (ai_worker)
   |                       Z3 worker supervisor (ai_worker) incl. release job kinds (M4)
   |                           |  Docker socket, provider key; never runs repo code in-process
   |                 B6 docker run (profile)        B8 build-isolated assemble, lab containers
   |                           v                         v
   |                       Z4 runners (network none)   Z5 lab targets (lab network, no egress)
   |                           ^  B12 deps-seed            |  B9 HTTP responses/logs back to observers
   |                                                       v
 Z7 evaluator plane (ai_evaluator, evaluator store, oracle-eval) <--B10 one-way pinned export-- runtime
```

| Boundary | Crossing | Direction of trust |
|---|---|---|
| B1 | public visitor → public static site | untrusted → read-only static |
| B2 | team browser → edge proxy/API (REST, SSE, approvals) | authenticated human → control plane |
| B3 | control plane/workers → PostgreSQL and runtime artifact store | trusted components → durable state |
| B4 | worker → model provider / local model | trusted → external, data leaves the lab |
| B5 | model output → worker | **untrusted data enters** |
| B6 | worker → runner (repository/candidate code execution) | trusted → untrusted execution |
| B7 | git host / registered source → worker (acquisition, SourceManifest) | **untrusted data enters** |
| B8 | release worker → Docker daemon → lab target (build, cutover, rollback) | trusted → untrusted long-running process |
| B9 | lab target → detector/observer (responses, metrics, logs) → incidents/prompts | **untrusted data enters** |
| B10 | runtime plane ↔ evaluator plane | runtime must never read evaluator data |
| B11 | research snapshot → UI (private console and public site) | sealed data → display |
| B12 | package registries → dependency seed volume | external supply chain → cache used by every runner |

## 5. STRIDE per boundary

Columns: **Mitigation** names the contract mechanism (kernel schema rule or code-checked invariant from 02/03, a profile in `sandbox_profiles.json`, a rule in `network_policies.json`, or a security invariant SEC-xx from section 13). **D** = P00 defect class prevented or made detectable. **Today** = status at HEAD.

### 5.1 B1 public visitor → public static site

| Id | S/T/R/I/D/E | Threat | Mitigation | D | Today |
|---|---|---|---|---|---|
| T-B1-1 | I | Public bundle leaks per-candidate labels, diffs, gate logs, OS user names or fault ids. The bundled `frontend/public/data/evidence_snapshot.json` (4.9 MB) holds 100 `oracle_label`, 60 `label`, 321 `candidate_kind`, 257 `diff`, 1928 `log_tail`, 3 `user` and 727 `fault_id` keys. *Note, 2026-12-17: the replacement export (5.7 MB, `export-v4`) holds 99 `oracle_label`, 59 `label`, 805 `candidate_kind`, 257 `diff`, 1928 `log_tail`, 6 `user` (the same 2 login names) and 726 `fault_id` keys. The GitHub repository is public, so the file is readable there; on 2026-12-17 the owner decided to keep the labels in it (TESTS-TOOLING-22).* | Only a `ResearchSnapshot` with `layer = publication`, `visibility = public_ok` (schema: public_ok ⇒ publication and no tables; invariant: never labels, diffs, logs, reviewer ids, hidden-test data); export allowlist + CI ban-list scan (SEC-20); N-13 | D11, D12 | PROPOSED (file is team-private; not deployed publicly) |
| T-B1-2 | T | Stale or hand-edited numbers presented as results. | UI renders metrics only from a sealed snapshot with `snapshot_sha256`, `sealed_at`, stale flag; unknown rendered as "unavailable", never 0 (kernel Metric rules) | D11 | PROPOSED |
| T-B1-3 | S | Look-alike page collects team credentials. | The public site has no login form and no API (X-06); the private console lives on loopback or a separate authenticated origin | - | PROPOSED |
| T-B1-4 | E | Public page triggers runs, approvals or downloads. | Static hosting only; no `/api`, SSE or artifact routes (NT-06); CSP `default-src 'self'; object-src 'none'; frame-ancestors 'none'` | - | PROPOSED |
| T-B1-5 | D | Traffic spike. | Static files only, no compute behind them | - | n/a |

### 5.2 B2 team browser → control plane API

| Id | S/T/R/I/D/E | Threat | Mitigation | D | Today |
|---|---|---|---|---|---|
| T-B2-1 | S | Approval forged by a script or piped stdin recorded as `human_cli` (P00 E4). | Verdicts only from the authenticated API: `Reviewer.principal` is a `UserPrincipal`, roles contain reviewer, `Authn.method ∈ {oidc, local_password}`, `channel ∈ {web_ui, cli_authenticated}`, `auth_time` within `ReleasePolicy.auth_freshness_s`; no api_token (A2/A3); SEC-17 | D7 | PROPOSED (HEAD: `approve_cli` reads `input()`, `user = getpass.getuser()`, `deploy.py:482-517`) |
| T-B2-2 | T | Reviewer approves diff X, release builds diff Y or a drifted baseline (TOCTOU). | `ApprovalBinding` (candidate PinnedRef, `candidate_diff_sha256`, decision + `decision_input_sha256`, `policy_label`/`policy_version_id`, `run_context_sha256`, `source_manifest_sha256`, environment, `expected_baseline_digest`, `build_input_sha256`, `approval_nonce`); `binding_sha256_seen` echo (else 409 + `approval.binding_mismatch` security Event); `ReleaseRecheck` at L1; single use A8 | D7 | PROPOSED |
| T-B2-3 | E | Operator approves their own run. | SoD invariant `reviewer.principal != run_requested_by` (approval schema, code-checked) | D7 | PROPOSED |
| T-B2-4 | R | Reviewer denies a verdict; admin denies a config change. | `approval.decided` Event (insert-only, same transaction), `Authn.session_ref_sha256`; config/privilege changes need audit Events that the kernel lacks (SEC-KI-2, SEC-21) | D7, D10 | PARTIAL (kernel gap SEC-KI-2) |
| T-B2-5 | I | Viewer downloads prompts, raw model output or full logs. | Artifact download allowlist by role; `redaction = raw_restricted` ⇒ admin only, never public (02 §3); RBAC matrix (section 10) | D12 | PROPOSED |
| T-B2-6 | T/E | XSS from model explanation, diff, log or repository text rendered in the console. | `BoundedText` = plain text only; React escaping; no `dangerouslySetInnerHTML` with data (the one existing use renders a constant stylesheet, `frontend/src/components/ui/liquid-glass-navbar.tsx:539`); CSP; SEC-15 | - | PARTIAL |
| T-B2-7 | T | CSRF on cookie-authenticated mutations; wildcard CORS. | `SameSite=Strict`, CSRF token on every state-changing request, exact `Origin` check, same-origin only (SEC-18) | - | PROPOSED |
| T-B2-8 | E | API caller injects commands, paths or unknown keys. | `ProjectSpec.commands` are adapter command ids (`AdapterCommand.argv` allowlist, exec form); `ProjectSource.local_root_id` is a name, never a path; every object closed (`additionalProperties: false`) | D2, D13 | PROPOSED |
| T-B2-9 | D | Run flooding burns model budget or the laptop. | `Idempotency-Key` (03 §8.2), `max_concurrent_validations` ≤ 4, per-principal rate limits (429), `max_calls_per_run` ≤ 18 | D10 | PROPOSED |
| T-B2-10 | S | Password guessing, default admin. | No default credentials; first admin bootstrapped by a host-only CLI; argon2id hashes; login rate limit and lockout (SEC-18) | - | PROPOSED |

### 5.3 B3 components → PostgreSQL and artifact store

| Id | S/T/R/I/D/E | Threat | Mitigation | D | Today |
|---|---|---|---|---|---|
| T-B3-1 | T | Evidence rewritten after the fact. | Insert-only kinds with `content_sha256`; DB trigger rejects UPDATE/DELETE; runtime roles INSERT+SELECT on events; `PinnedRef` recomputed before use (S-G9 → `integrity_violation`, never retried) | D10 | PROPOSED |
| T-B3-2 | T | Duplicate or half-written evidence, reused run ids (P00 C4). | One transaction per transition with its Event (outbox), natural unique keys, UUIDv7 ids generated before insert, `Idempotency-Key` | D10 | PROPOSED |
| T-B3-3 | T | Artifact bytes swapped. | Artifact key = SHA-256 of exact bytes, verified on every read; write-once; `artifact.integrity_failed` security Event | D10, D12 | PROPOSED |
| T-B3-4 | I | Runtime role reads the evaluator schema. | `ai_evaluator` schema; runtime roles have no `USAGE` (03 §8.9); SEC-23; N-14 | D12 | PROPOSED |
| T-B3-5 | T | SQL injection through model or repository text. | Parameterised queries only; model text stored as `BoundedText`/artifacts, never interpolated | - | n/a (no DB) |
| T-B3-6 | D | Disk filled by logs/artifacts. | Runner output caps (`output_cap`), retention classes, workspace `disk_mb` | - | PROPOSED |

### 5.4 B4/B5 worker ↔ model provider

| Id | S/T/R/I/D/E | Threat | Mitigation | D | Today |
|---|---|---|---|---|---|
| T-B4-1 | I | Fault ids, hidden-test names, oracle text or labels reach the prompt (P00 E1). | Request bytes contain only allowlisted `IncidentSymptom` fields, manifest production sources and (draft) Diagnosis causes; `LlmCall.prompt_leak_check = passed` before sending, a hit blocks the send (R-G7); rule mode never `oracle_legacy` at runtime | D14 | PARTIAL (HEAD: `_assert_allowed` refuses hidden-test/label paths, `providers.py:147-150`; rule-mode causes still carry oracle localisation into the patch prompt, P00 E1; the uncommitted working tree adds `scrub_text`/`scrub_causes`, unreviewed) |
| T-B4-2 | I | Provider key leaks via cache entries, logs or artifacts. | Key only in the `Authorization` header (`providers.py:744-747`); cache entry fields are key, version, provider URL, model, temperature, messages, response (`providers.py:753`); base URL with userinfo/query rejected; exact-value redaction (SEC-14) | - | PARTIAL |
| T-B4-3 | I | Repository secrets (passwords in `*.properties`, keys) sent to an external provider. | Secret-bearing files never included; secret-looking values redacted before sending; redaction rules versioned in the `prompts`/`provider` config units (section 9) | - | PROPOSED (HEAD sends every `*.properties` under `src/main`) |
| T-B4-4 | S/T | Endpoint spoofing or MITM; requests to an unintended host. | Exactly one `endpoint_host` per run (`RunContext.provider`); https with certificate verification except allowlisted loopback (N-06, N-07); SSRF guard | D13 | PROPOSED |
| T-B5-1 | T | Prompt injection in source comments, response bodies, stack traces or logs steers the diagnosis/patch. | Contain, do not trust: no tools, output is data, schema-validated, path-checked against the SourceManifest (`DiagnosedFile`), scope-v1 admission, positive-evidence gates, deterministic policy, approval binding. Delimited untrusted data (SEC-16). Section 11 | D2, D3 | PARTIAL |
| T-B5-2 | T | Model output widens the AUTO_APPLY envelope by naming `pom.xml`, `Dockerfile`, a test or a non-existent file (P00 G2). | `Diagnosis.diagnosed_file` non-null only when `causes[0].path_check == valid` and the file is a production-class manifest entry with the same sha256; decision reads `DecisionInput` din-1 | D3 | PROPOSED |
| T-B5-3 | T/E | Malicious diff: traversal, absolute path, symlink, binary, mode change, rename, protected/test path, evaluator path, oversize. | scope-v1 admission before any execution (`ScopeViolation` rules), `RelPath` pattern, adapter `default_protected` (contains-rules for java-maven/python-pytest), inadmissible ⇒ REJECT and gates `not_run` | D2 | PROPOSED |
| T-B5-4 | T | Control or bidirectional characters in a diff deceive the reviewer or the terminal (P00 D9; "Trojan Source"). | Diffs containing C0/C1 controls other than tab/newline or U+202A-U+202E, U+2066-U+2069 are inadmissible (`malformed_diff`, detail `control_or_bidi_character`); every display escapes them (SEC-15, SEC-24) | D7 | PROPOSED |
| T-B5-5 | E | Excessive agency. | No tool definitions are ever sent (`LlmCall.tools_offered` const false); stages const `[diagnose, draft]`; model egress only in `run.diagnose`/`run.draft` jobs (X-08) | - | IMPLEMENTED (no tools in `providers.py` request body, line 747) |
| T-B5-6 | D | Unbounded consumption (retries, huge responses, slow provider). | `max_retries` ≤ 2, `max_calls_per_run` ≤ 18 across job retries, `request_timeout_s`, response size cap, `lost_in_flight` intent rows | D10 | PARTIAL (`MAX_RETRIES = 2`, timeout 180 s, `providers.py:65-66`) |
| T-B5-7 | T | Poisoned replay cache entry presented as a model answer. | Replay never counts as a live attempt and must link the original call or cache entry (`LlmCall.mode`, `replay_of_*`); cache is write-once, versioned, tenant-scoped, never a label store | D10 | PARTIAL |
| T-B5-8 | R | Which model produced which patch is unclear. | `LlmCall` ledger with request/response artifacts (`raw_restricted`), `prompt_sha256`, `CandidateOrigin` | D10 | PARTIAL (attempt records in run files) |

### 5.5 B6 worker → runner (untrusted code execution)

| Id | S/T/R/I/D/E | Threat | Mitigation | D | Today |
|---|---|---|---|---|---|
| T-B6-1 | E | Container escape or host compromise from build/test code. | Profiles `validate-compile`, `validate-test`, `scan`, `build-isolated`: non-root, `--cap-drop ALL`, `no-new-privileges`, seccomp default, read-only root, no devices, no socket, pids/memory/cpu limits (SEC-02); third-party repos blocked (RR-01) | D6 | PARTIAL (E-01 VERIFIED except read-only root) |
| T-B6-2 | T | Tests silently skipped (`.mvn/maven.config -DskipTests`, `<skipTests>`, `@Disabled`, deleted tests; P00 G1). | Build files and tests protected (admission); V1/V2 pass needs JUnit reports, executed ≥ 1, required tests passed, executed-id inventory, no baseline test missing, skipped not increased (GateResult rules, `BaselineComparison`) | D1, D2 | PROPOSED |
| T-B6-3 | T | Code under test forges JUnit XML or the inventory (writes `target/surefire-reports` itself). | Raises the bar only: forged reports must reproduce the exact baseline executed-id set; candidates cannot change test config; reports read only from declared globs; independent oracle in the evaluator plane. Residual RR-02 | D1 | PROPOSED |
| T-B6-4 | T | Dependency cache poisoned by one run for later runs or projects (P00 G4, D5). | Per-project content-addressed seed volume `ai-<slug>-deps-<hash12>`, written only by `deps-seed`, mounted read-only everywhere else (SEC-06) | D5, D6 | PARTIAL (global `autoimmune-m2` ro, E-01) |
| T-B6-5 | I | Hidden tests or labels read by candidate code. | Workspace materialised from the SourceManifest only; `RunnerProfile.evaluator_mounts` const false; SEC-05; X-07 | D12, D14 | IMPLEMENTED (gate trees from `app/` + inject + visible target test, `sandbox.py:255-290`) |
| T-B6-6 | I | Exfiltration over the network. | `--network none` (X-01, NT-01) | - | VERIFIED (E-01) |
| T-B6-7 | I | Host secrets visible in the container. | Env allowlist; no secret mounts; secret canary test (SEC-04) | - | VERIFIED (E-01: only `HOME=/tmp` passed) |
| T-B6-8 | D | Fork bomb, memory blow-up, disk fill, infinite loop, huge output. | pids 512, memory = memory-swap 2 GiB, tmpfs size caps, workspace `disk_mb` check, `GatePlanItem.timeout_s` with forced removal, output caps (16 MiB streams, 64 MiB reports) | - | PARTIAL (pids/memory/timeouts VERIFIED/IMPLEMENTED; output held in memory, `sandbox.py:105`) |
| T-B6-9 | T | Scanner blinded: `// nosemgrep`, warn-level errors, skipped or oversized files, candidate `.semgrepignore` (P00 G3). | `scan` profile: `--disable-nosem`, pinned ruleset as a single read-only file, worker-written ignore file, `.semgrep*` protected, V3 pass needs zero scanner errors of any level, full coverage, rules loaded (ScanEvidence rules) | D4 | PROPOSED (E-05 compat) |
| T-B6-10 | E/T | Untrusted diff applied by `git` on the Windows host: symlink patches followed, patches skipped inside a git work tree (P00 G5, G6). | Admission first; apply inside the `validate-compile` runner with an environment-cleared git (`core.symlinks=false`, no system/global config) (SEC-08) | D2 | PROPOSED (HEAD: host `git apply`, `sandbox.py:141-147, 266-272`) |
| T-B6-11 | I/T | Runner leaves symlinks in a bind-mounted workspace; the worker follows them while collecting outputs. | Output collection never follows links; regular files under declared globs only; tar-stream parsing rejects links/devices/`..` (SEC-07); prefer named-volume workspaces | D1 | PROPOSED |
| T-B6-12 | T | Concurrent runs share containers or workspaces (D6). | `resource_namespace` names `ai-<slug>-<run12>-…`, per-job workspaces, labels, reaper by label | D6 | PARTIAL (unique `autoimmune-<uuid12>-<gate>` names, `sandbox.py:137-138`) |
| T-B6-13 | R | It is unclear which isolation was really applied. | Single launcher; exact argv stored in the gate_log artifact; `GateRunner` records image digest, container name, network (SEC-01; SEC-KI-5) | D13 | PARTIAL |
| T-B6-14 | T | Floating image tags change the toolchain between runs. | Digest-pinned `AdapterImages`, `--pull never`, operator pre-pull (SEC-09) | D5, D13 | PROPOSED |

### 5.6 B7 source acquisition

| Id | S/T/R/I/D/E | Threat | Mitigation | D | Today |
|---|---|---|---|---|---|
| T-B7-1 | S | Wrong repository or a moving branch. | `ProjectSource.pinned_commit`, https only, host on the operator allowlist | D13 | n/a (bundled `app/`) |
| T-B7-2 | T/E | Repository tricks: escaping symlinks, huge files, zip bombs, case collisions, `.gitattributes` filters, submodules, LFS, hooks. | SourceManifest produced without executing repository code; `rejected_entries` (any inside a root fails acquisition); `core.symlinks=false`, no submodules/LFS/filters; size and file-count limits (≤ 20000 files) | D2 | PROPOSED |
| T-B7-3 | I | SSRF via `repo_url` (metadata service, local PostgreSQL). | `ssrf_guard` (resolve once, deny private/loopback/link-local, no cross-host redirects), X-09, NT-09 | - | PROPOSED |
| T-B7-4 | I | Private-repo credentials leak into URLs, logs, runners. | `credentials_ref = secret:<name>` resolved inside the worker for one git process; never in `repo_url`, DB, logs, prompts or runner env | - | PROPOSED |
| T-B7-5 | I | Evaluator assets inside the registered tree. | Registration refuses `faults/`, `hidden_tests/`, `labels.json` (`CapabilityCheck.evaluator_paths_absent`); manifest invariant | D12, D14 | PROPOSED |

### 5.7 B8 release worker → Docker → lab target

| Id | S/T/R/I/D/E | Threat | Mitigation | D | Today |
|---|---|---|---|---|---|
| T-B8-1 | E | Release build runs the candidate's Dockerfile/pom on the host daemon with network and a writable shared cache (P00 G4). | `build-isolated`: package in a runner (network none, read-only seed), image from the adapter template (COPY only, no RUN); `CandidateBuild` profile/network/cache/dockerfile_source consts; `build_input_sha256` bound to the approval (S-G7) | D5 | PROPOSED (HEAD `deploy.py:119-125`) |
| T-B8-2 | T | Wrong image runs (tag moved, pruned tag pulled, foreign container on the port). | Digests only (`ImageDigest`), `--pull never`, `Verification.running_digest`, Observation breach `foreign_image` | D5, D6, D8 | PARTIAL (image IDs recorded and checked after promote/rollback, `deploy.py:357, 374-376`) |
| T-B8-3 | T | Concurrent runs clobber global container names (contaminated results, P00 C1). | EnvironmentLease + fencing token on every Release write and before each Docker mutation; `io.autoimmune.lease_token` labels; namespaced names | D6 | PROPOSED |
| T-B8-4 | I | Injected vulnerable build reachable from the LAN (P00 C2). | `-p 127.0.0.1:…` only (SEC-10, X-05, NT-05); Compose lab networks publish nothing (E-07) | D6 | PROPOSED (HEAD all interfaces; P01 working tree binds 127.0.0.1, unreviewed) |
| T-B8-5 | E | Lab target runs as root with default capabilities and Internet egress. | `runtime-lab` profile: uid 10001, cap-drop ALL, no-new-privileges, read-only root, pids 256, internal lab network (X-02) | D6 | PROPOSED (E-06, E-07 compat) |
| T-B8-6 | R | Unverified promotion/rollback recorded as success (D8). | Release machine: PROMOTED only via L11/L18 with Verification; ROLLED_BACK only verified; UNVERIFIED quarantines the environment | D8 | PROPOSED |
| T-B8-7 | D | Crash after cutover leaves the faulty image serving (D9). | `cutover_intent_at` committed before the switch; RECONCILING on lease takeover; compensation in `try/except BaseException`; kill switch | D8, D9 | PROPOSED |
| T-B8-8 | S | A stale worker (laptop sleep) acts after losing its lease. | Token re-check with 20 s margin before Docker calls; idempotent ensure operations; residual RR-07 | D6, D9 | PROPOSED |

### 5.8 B9 lab target → observers → incidents and prompts

| Id | S/T/R/I/D/E | Threat | Mitigation | D | Today |
|---|---|---|---|---|---|
| T-B9-1 | T | Target returns crafted bodies/logs to inject the prompt or to fake health. | Only allowlisted `IncidentSymptom` fields reach prompts, bounded and delimited (SEC-16); health needs exact probe matches; missing telemetry is a breach (`telemetry_required`) | D8 | PARTIAL (incident field allowlist `kind, endpoint, status, expected, actual`, `providers.py:659`) |
| T-B9-2 | D | Slow-drip responses stall the observer (P00 D8). | Request timeouts; suspended observer ⇒ Observation `invalid`, never ok | D8 | PARTIAL |
| T-B9-3 | I | Fault-specific probes reveal fault identity (P00 PR2). | Probes are project-level (ProjectSpec health contract), `CapabilityCheck.baseline_probes_ok` rejects probes failing on the healthy baseline | D14 | PROPOSED (HEAD `orchestrator.py:33-45` selects probes by fault id) |
| T-B9-4 | E | Compromised target reaches the control plane or another environment. | Separate internal networks (X-03, X-11) | D6 | PROPOSED |
| T-B9-5 | T | Runtime overwrites behaviour config (probes). | Probes pinned in `config_bundle[probes]`; the runtime never writes config (HEAD `record_probes` rewrites `config/probes.yaml`, `deploy.py:324-340`) | D13 | PROPOSED |

### 5.9 B10 runtime ↔ evaluator

| Id | S/T/R/I/D/E | Threat | Mitigation | D | Today |
|---|---|---|---|---|---|
| T-B10-1 | I | Hidden tests, labels, oracle reports or reference fixes reach the runtime, the model or a gate. | Evaluator store and schema separate; evaluator roles forced into the evaluator store (`ArtifactRef` rules); `RuntimeArtifactRef` excludes evaluator roles; physically absent from workspaces/prompts; X-07/NT-07 | D12, D14 | PARTIAL (convention + tests; same working tree) |
| T-B10-2 | I | `oracle-eval` candidate code copies hidden tests into logs that flow back. | Oracle outputs are `evaluator_restricted`, never imported into the runtime; RR-08 | D12 | PROPOSED |
| T-B10-3 | T | Labels influenced by having seen outcomes. | labels-after-inputs invariant (`label_set.labels_frozen_at > inputs_sealed_at`); B4/B5 artifacts frozen before labels | D11 | PROPOSED |
| T-B10-4 | I | Blind reviewers learn candidate identity or policy outcome. | `BlindMapping` most restricted; `OpaqueToken` review tokens; packets without decisions, gate results, model identity (P12) | D14 | PROPOSED |
| T-B10-5 | R | Who labelled what, when. | `Adjudication.reviewer_pseudonym`, `rubric_version`, `frozen_at`; insert-only | D10 | PROPOSED |

### 5.10 B11 snapshot → UI and B12 dependency seed

| Id | S/T/R/I/D/E | Threat | Mitigation | D | Today |
|---|---|---|---|---|---|
| T-B11-1 | T | UI hard-codes claims or fake fallbacks (P00 F2-F6, X1-X6). | UI shows snapshot metrics only, with `snapshot_sha256`, generator, denominators and stale flag; static snapshot kept only as a provenance-labelled fallback | D11 | PROPOSED |
| T-B12-1 | T | Malicious or substituted dependency. | Versions come from the owner's protected build files; `--strict-checksums` (Maven) / `--require-hashes`, wheels only (pip); seed manifest with every file's sha256; allowlisted registries through the egress proxy (N-08) | D5 | PROPOSED |
| T-B12-2 | E | A candidate influences what is seeded. | Seed inputs are the pinned baseline's build files only; candidates cannot touch them (protected); the seed never runs for a candidate tree | D5 | PROPOSED |
| T-B12-3 | T | Seed volume modified after sealing. | Content-addressed name; read-only mount in every other profile (E-01 write denied) | D5, D13 | PARTIAL |

## 6. D1-D14: what makes each defect class impossible or detectable

| D | Structural prevention (contract) | Security controls here | Detection / negative test |
|---|---|---|---|
| D1 exit-code-only PASS | GateResult V1/V2/V0/V3 pass rules (positive evidence, baseline comparison, `inconclusive`) | `validate-test` collects JUnit XML and the inventory from declared globs (SEC-07); protected build/test files | T-B6-2/3; kernel D1 negatives (17) |
| D2 patch scope | scope-v1 admission, `default_protected` contains-rules, inadmissible ⇒ REJECT, re-admission at preflight (S-G5) | apply inside the runner after admission (SEC-08); bidi/control characters inadmissible | T-B5-3, T-B6-10 |
| D3 model-supplied envelope | `DiagnosedFile` from the SourceManifest; DecisionInput din-1 | prompt-injection containment (section 11) | T-B5-2 |
| D4 blindable scan | V3 pass rule (`--disable-nosem`, zero errors of any level, coverage, rules loaded) | `scan` profile: single read-only ruleset mount, worker ignore file, read-only scan root | T-B6-9; E-05 |
| D5 host build with network and shared cache | `CandidateBuild` consts (build-isolated, network none, readonly_seed, adapter_template), `ImageDigest` | `build-isolated`, `deps-seed`, SEC-06, SEC-09 | T-B8-1, T-B6-4, T-B12-* |
| D6 global names/ports, no locks | EnvironmentLease + fencing, `resource_namespace`, `foreign_image` breach | namespaced names and labels, 127.0.0.1 binding, per-environment lab networks (SEC-10, SEC-11) | T-B8-3/4, NT-05, NT-11 |
| D7 unbound/spoofable approvals | `ApprovalBinding`, `Authn` (no api_token, interactive channel), SoD, single use | SEC-17, RBAC (section 10), escaped diff display | T-B2-1/2/3 |
| D8 unverified release success | Release machine verified terminals, UNVERIFIED + quarantine, compensation | lab target cannot fake the running digest (observer reads it from Docker) | T-B8-6/7 |
| D9 interrupted runs | durable Job/Run/Release state, leases, reaper, RECONCILING | labelled resources so the reaper finds them | T-B8-7 |
| D10 non-atomic evidence | insert-only kinds, outbox, unique keys, idempotency | append-only artifact store; DB roles | T-B3-1/2 |
| D11 stale/hard-coded UI | ResearchSnapshot layers, sealed, digests; Metric availability | public_ok export allowlist (SEC-20); provenance in UI | T-B1-1/2, T-B11-1 |
| D12 tools write protected evidence / evaluator data mixed | runtime vs evaluator stores and roles | X-07, SEC-05, SEC-23, `oracle-eval` profile in the evaluator plane | NT-07 |
| D13 unhashed behaviour config | `config_bundle` (11 units) | `runner_profiles` unit carries these two contract files and the seed manifest digest (section 7.4) | T-B6-13, T-B9-5 |
| D14 fault identity leaks | closed objects, ban-list, `prompt_leak_check`, evaluator catalogue | runtime never sees evaluator mounts or probes chosen by fault id | T-B4-1, T-B9-3 |

## 7. Sandbox execution profiles

Normative values: [`contracts/v1/sandbox_profiles.json`](../../../contracts/v1/sandbox_profiles.json). The task's profile names map to kernel names as follows; `validate-compile` and `validate-test` share one kernel `RunnerProfile` object (`profile: validate`).

| Task name | Profile | Kernel projection | Gates / phases | Launched by |
|---|---|---|---|---|
| build | `validate-compile` | RunnerProfile/GateRunner `validate` | V0: apply + `compile` | worker (`run.baseline`, `candidate.validate`) |
| test | `validate-test` | RunnerProfile/GateRunner `validate` | V1 `test_reproducers`, V2 `test_suite`, `inventory` | worker |
| scan | `scan` | RunnerProfile/GateRunner `scan` | V3 | worker |
| deploy-build | `build-isolated` | RunnerProfile `build`; CandidateBuild `build-isolated` | `package` + template assemble | release_worker (L3/L4) |
| runtime | `runtime-lab` | none (Release, Observation, EnvironmentLease) | smoke, cutover, window, rollback | release_worker |
| (seed) | `deps-seed` | none (names `RunnerProfile.dependency_cache`) | dependency acquisition | worker, operator-initiated |
| (oracle) | `oracle-eval` | none (evaluator plane) | hidden-test labelling | offline evaluator |

### 7.1 Constraint matrix (resolved values; status at HEAD)

| Constraint | validate-compile / validate-test | scan | build-isolated (package) | runtime-lab | deps-seed | oracle-eval |
|---|---|---|---|---|---|---|
| network | none — VERIFIED | none — VERIFIED | none — PROPOSED (today host build with Internet) | lab network, no egress — PROPOSED | `ai-seed` → egress proxy allowlist — PROPOSED | none — VERIFIED |
| read-only root | yes — PROPOSED (E-04) | yes — PROPOSED (E-05) | yes — PROPOSED | yes — PROPOSED (E-06) | yes — PROPOSED | yes — PROPOSED |
| writable paths | `/work` (job workspace), `/tmp` tmpfs 512 MiB | `/tmp` tmpfs 256 MiB only | `/work`, `/tmp` 512 MiB | `/tmp` tmpfs 128 MiB | `/m2` (fresh seed volume), `/tmp` | `/work`, `/tmp` |
| user | 1000:1000 — VERIFIED | 1000:1000 — VERIFIED | 1000:1000 — PROPOSED (root today) | 10001:10001 — PROPOSED (root today, E-03) | 1000:1000 | 1000:1000 |
| capabilities | drop ALL, add none — VERIFIED | VERIFIED | PROPOSED | PROPOSED | PROPOSED | VERIFIED |
| no-new-privileges | VERIFIED | VERIFIED | PROPOSED | PROPOSED | PROPOSED | VERIFIED |
| seccomp / AppArmor / userns | default — VERIFIED / NOT_AVAILABLE / NOT_AVAILABLE | same | same | same | same | same |
| pids / memory (= swap) / cpus | 512 / 2048 MiB / 2 — VERIFIED (swap cap PROPOSED) | same | same — PROPOSED | 256 / 1024 MiB / 1-2 — memory and cpus IMPLEMENTED | 512 / 2048 / 2 | 512 / 2048 / 2 |
| ulimits, `--init`, `--ipc private` | PROPOSED (E-04) | PROPOSED | PROPOSED | PROPOSED | PROPOSED | PROPOSED |
| Docker socket | none — VERIFIED | VERIFIED | none (assemble is done by the release worker) | none — IMPLEMENTED | none | none |
| secrets / env | none; HOME, LANG, TZ (+ adapter vars) — VERIFIED / PARTIAL | same | same | TZ only | + `HTTPS_PROXY` | same |
| evaluator mounts | none — IMPLEMENTED | none | none | none | none | **hidden tests read-only** (only here) |
| mounts | workspace rw, seed ro | scan root ro, ruleset file ro | workspace rw, seed ro | none | build files ro, seed rw | workspace rw, seed ro, hidden tests ro |
| dependency cache | per-project, content-addressed, ro — PARTIAL (global `autoimmune-m2`) | none | ro seed — PROPOSED (BuildKit cache today) | none | writes it, then sealed | ro seed |
| image | digest, `--pull never` — PROPOSED (tags today) | same | build image + template base by digest | candidate/baseline digest | digest | digest |
| timeout | V0 300 s, V1 300 s, V2 600 s (`GatePlanItem.timeout_s`) — IMPLEMENTED; apply 30 s | V3 300 s per scan — IMPLEMENTED | package 900 s, assemble 120 s | startup 120 s — IMPLEMENTED | 1800 s | evaluator config |
| outputs | JUnit XML + inventory from declared globs; streams ≤ 16 MiB — PROPOSED | JSON stdout, bounded | one artifact file, sha256 | HTTP responses, bounded logs | seed manifest | evaluator store only |
| ports | none — IMPLEMENTED | none | none | `127.0.0.1:{env_port}` only (host_legacy) — PROPOSED | none | none |
| names / labels | `{resource_namespace}-{subject}-{gate}-a{attempt}` + `io.autoimmune.*` — PARTIAL | same | same + `build_input_sha256`, `lease_token` | `ai-{env}-{slot}` + `lease_token` | `ai-{slug}-deps-{hash12}` | evaluator namespace |

### 7.2 Profile notes

- **validate-compile (build).** The diff is applied *inside* the runner, after scope-v1 admission, with `git -c core.symlinks=false -c core.hooksPath=/dev/null apply` and `GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_CEILING_DIRECTORIES=/` (git is in the image, E-09). This removes the host-side `git apply` of untrusted diffs (`sandbox.py:141-147, 266-272`) and the P00 G5/G6 behaviours. `BuildEvidence.build_files_unchanged` compares the adapter build-file hash with the baseline.
- **validate-test (test).** Test reports are written by the same untrusted process tree that runs the candidate code; they are evidence, not proof (RR-02). The kernel's baseline comparison (same executed-id set, no extra skips) and protected test configuration make a forged pass expensive; the oracle in the evaluator plane is independent of runtime evidence.
- **scan.** The scan root is a worker-prepared read-only copy that contains the SourceManifest production files of the subject tree and the worker's own `.semgrepignore`; only the pinned ruleset file is mounted (today the whole `config/` directory is mounted, `sandbox.py:166`). E-05 showed that Semgrep 1.100.0's default JSON has `paths.scanned` but no `paths.skipped`, so coverage relies on the kernel rule `files_scanned == files_expected`. Exact flag names beyond today's and `--disable-nosem` must be checked against the pinned image's `--help` before freezing.
- **build-isolated (deploy-build).** Two steps. (1) `package` runs the adapter command in a runner (network none, read-only seed). (2) The release worker assembles the image with `docker build --network none --pull=false` from the adapter-owned template (FROM `runtime_base@digest`, COPY the artifact, `USER 10001:10001`, fixed ENTRYPOINT, **no RUN**), with a context that contains only the artifact. No repository Dockerfile, script or plugin runs outside a runner; `app/Dockerfile` is a protected path (`**/Dockerfile*`). `build_input_sha256` must equal the approved binding.
- **runtime-lab (runtime).** Treated as untrusted (candidate code; in benchmark mode deliberately vulnerable injected builds). Compose: internal lab network, observers join it, nothing published (E-07: an internal network does not publish ports on Docker Desktop). Host-legacy CLI: per-environment bridge publishing on `127.0.0.1` (E-08); egress then stays open (RR-04).
- **deps-seed.** The only networked execution of repository-controlled build configuration (Maven plugin/extension resolution, pip). Inputs: the pinned baseline's build files only. Output: a fresh volume plus a seed manifest (every file + sha256); sealed afterwards. Until the egress proxy exists, seeding is allowed only for team-owned `local_lab` sources, operator-initiated, on a dedicated bridge with nothing else attached (RR-05).
- **oracle-eval.** Same isolation as `validate-test`, evaluator plane only, the single profile with an evaluator mount; nothing it produces flows back to the runtime (RR-08).

### 7.3 Workspace and output handling (SEC-07)

Preferred: each job gets a Docker named volume `{resource_namespace}-ws-…`, filled by the worker with a tar stream built from the SourceManifest (regular files only), and outputs are read back as a tar stream that the worker parses (regular files under declared globs only; links, devices, absolute and `..` names rejected; size caps). The untrusted container then never writes to the Windows file system. Fallback (today's shape): a worker-owned temp directory bind mount, with collection using `lstat`/no-follow. P06 measures the overhead on Docker Desktop and records the choice (OD-SEC-3).

### 7.4 Pinning (D13)

`RunContext.config_bundle[runner_profiles]` is the canonical JSON of the profiles a run uses (with image digests and timeouts resolved), the network rules they reference, both contract versions and `dependency_seed {volume, manifest_sha256}`; `ConfigItem.version = sandbox-profiles-v1+network-policies-v1`. Any change to either file is a new contract version and, for study runs, a ProtocolDeviation or a new protocol pin. Effective limits are `min(profile, ProjectSpec.limits)`: a project can lower limits, never raise them.

## 8. Network policies

Normative values: [`contracts/v1/network_policies.json`](../../../contracts/v1/network_policies.json). Default **deny**. Every published host port binds **127.0.0.1**; exposure beyond loopback is a recorded P18 decision for the edge proxy (TLS + authentication) and the static public site only, never for lab targets, runners, PostgreSQL or the API process.

### 8.1 Docker networks (Compose, proposed; generated from `contracts/v1/network_policies.json` docker_networks)

| Network | Internal | Members | Purpose |
|---|---|---|---|
| `ai-edge` | no | edge_proxy, api | only network with a host-published port (edge proxy, 127.0.0.1:8443 by default) |
| `ai-control` | yes | api, worker, postgres, otel_collector | database and telemetry traffic; no route to the Internet |
| `ai-egress` | no | worker, egress_proxy | worker egress to the model endpoint and git host (application allowlist, SEC-12/SEC-13); egress proxy upstream |
| `ai-lab-{environment_slug}` | yes | env_proxy, lab_target | one per Environment: the only network candidate code is on; no trusted process, no edge_proxy, no egress, no host-published port (C1/TB7) |
| `ai-probe-{environment_slug}` | yes | env_proxy, worker (detector, release monitor) | one per Environment: trusted observers reach the active slot only through the env_proxy probe listener; no lab_target is a member |
| `ai-seed` | yes | deps_seed, egress_proxy | dependency seed traffic only through the allowlisting proxy |
| `ai-evaluator` | yes | evaluator, postgres (evaluator schema) or a separate evaluator database | evaluator plane; no member of ai-control except through the database role boundary |
| `none` | yes | runner, oracle_runner | --network none: loopback only |

TB7 invariant (C1): a lab target is a member of `ai-lab-{environment_slug}` only, whose other member is the per-environment `env_proxy`; every trusted process (worker incl. the release job kinds, api, edge_proxy, postgres, evaluator) is unreachable from candidate code (deny rule X-14, negative test NT-13, contract test `test_lab_networks_hold_no_trusted_process`).

### 8.2 Allowed flows

| Id | From → to | Conditions | Status |
|---|---|---|---|
| N-01 | team browser → edge proxy (HTTPS, 127.0.0.1:8443) | login; non-loopback exposure needs TLS + auth + P18 decision | PROPOSED |
| N-02 | edge proxy → api:8000 | api publishes nothing | PROPOSED |
| N-03 | api → postgres (ai_api) | no USAGE on the evaluator schema | PROPOSED |
| N-04 | worker (incl. release job kinds) → postgres (ai_worker; no ai_release role in v1, M4) | lease self-fence per transaction | PROPOSED |
| N-05 | worker → Docker socket | argv only from `sandbox_profiles.json` (SEC-01) | PARTIAL |
| N-06 | worker → model provider (HTTPS) | jobs `run.diagnose`/`run.draft` only; pinned `endpoint_host`; TLS verify; no userinfo; budget; leak check | PARTIAL |
| N-07 | worker → local model (HTTP, loopback) | loopback names on the operator allowlist only | PARTIAL |
| N-08 | deps-seed → package registries via egress proxy | operator-initiated, baseline build files only | PROPOSED |
| N-09 | worker → git host (HTTPS) | allowlist, SSRF guard, no cross-host redirects, credentials inside the worker | PROPOSED |
| N-10 | worker (release monitor, detector) → env_proxy probe listener (HTTP) | Compose: on `ai-probe-{slug}` only, never on the lab network; host_legacy: `127.0.0.1:{env_port}` | PARTIAL |
| N-11 | worker (release job kinds) → Docker socket | lease token re-check before each mutation | PARTIAL |
| N-12 | team browser → lab target (demo) | 127.0.0.1 only, through the env_proxy loopback demo listener; edge_proxy never joins a lab network | PARTIAL |
| N-13 | public visitor → public static site (HTTPS) | static files of a public_ok snapshot only; CSP | PROPOSED |
| N-14 | evaluator → postgres (ai_evaluator) | read runtime, read/write evaluator; runtime cannot read evaluator | PROPOSED |
| N-15 | api/worker → otel collector | no prompts, diffs, logs or secrets in attributes | PROPOSED |
| N-16 | operator → container registry | install-time pre-pull by digest; runners `--pull never` | PROPOSED |
| N-17 | evaluator → Docker socket (oracle-eval runners) | only in the separate `evaluator` Compose profile, never while a runtime job or release holds an EnvironmentLease on the host (M6) | PROPOSED |

### 8.3 Denied flows (each has a negative test)

| Id | Denied | Test | Status |
|---|---|---|---|
| X-01 | runner → anything | NT-01 | VERIFIED (E-01) |
| X-02 | lab target → Internet, LAN, metadata | NT-02 | PROPOSED (E-07 compat; host_legacy gap RR-04) |
| X-03 | lab target → control network, postgres, api, Docker, other environments | NT-03 | PROPOSED |
| X-04 | api → model, git, Docker | NT-04 | PROPOSED |
| X-05 | LAN → lab target, api, postgres, runner | NT-05 | PROPOSED (E-08 compat) |
| X-06 | public visitor → api, edge, artifacts | NT-06 | PROPOSED |
| X-07 | runtime zones → evaluator store/schema/oracle | NT-07 | PARTIAL |
| X-08 | non-model jobs → model endpoints | NT-08 | PROPOSED |
| X-09 | worker/deps-seed → private, loopback, link-local, multicast addresses | NT-09 | PROPOSED |
| X-10 | outside → postgres | NT-10 | PROPOSED |
| X-11 | lab target of run A → run B / runners | NT-11 | PROPOSED |
| X-12 | runner/lab target → Docker socket | NT-12 | VERIFIED (E-01) |
| X-13 | runner → host services (`host.docker.internal`) | NT-01 | VERIFIED (E-01, E-07) |

### 8.4 Deployment variants

- **compose** (primary): as above. Only the edge proxy publishes (loopback by default).
- **host_legacy** (today's `python -m pipeline` on Windows): runners `--network none`; lab targets on `ai-lab-{environment}` (normal bridge) publishing `127.0.0.1:{env_port}`. Because an internal network cannot publish to the host on Docker Desktop (E-07), lab-target egress remains open in this variant (RR-04). Use it only for team-owned targets.
- **kubernetes_optional**: `deploy/kubernetes/networkpolicy.yaml` is not part of v1 enforcement until P18 proves it on a disposable cluster.

## 9. Secrets handling

| Secret | Holder (only) | Storage | Never in |
|---|---|---|---|
| `LLM_API_KEY` (provider key) | worker process, used by `run.diagnose`/`run.draft` jobs | environment variable or Docker secret file `/run/secrets/llm_api_key` | DB, artifacts, cache entries, Events, RunContext (host only), prompts, runner env, UI, error messages |
| DB role passwords (`ai_api`, `ai_worker`, `ai_evaluator`, migration owner; no `ai_release` in v1, M4) | the matching service | Docker secrets / env file outside the repository | logs, artifacts, frontend |
| Session signing key | api | Docker secret | anywhere else |
| Git credentials (`ProjectSource.credentials_ref = secret:<name>`) | worker, one git process at a time | worker-side secret store | `repo_url`, DB, logs, prompts, runner |
| Registry credentials (none in v1) | worker (release job kinds) | Docker credential store | runners |
| OIDC client secret (if OIDC is used) | api | Docker secret | frontend bundle |
| Approval nonces, review tokens (`OpaqueToken`) | API / evaluator | DB | review tokens and `BlindMapping` never leave the evaluator plane |

Rules:

1. **Source**: environment variables or Docker secret files only (AGENTS.md "keys only from environment variables"). `.env` and `.env.*` stay gitignored (`.gitignore`, IMPLEMENTED). No secret file under the repository folder: the working folder on the development laptop is cloud-synced (OneDrive), so secrets go under a local, non-synced path (for example `%LOCALAPPDATA%\AutoImmune\secrets`) or Docker secrets (SEC-22).
2. **Runners and lab targets get no secrets** (`RunnerProfile.secrets` const false; VERIFIED for runners by E-01). A lab target that needs secrets is unsupported in v1.
3. **Exact-value redaction**: at start-up each service loads the secret values it holds into a redactor; every log line, artifact, Event `data.detail`, `RunFailure.message`, `ReleaseFailure.message`, `JobError` and API error passes through it before it is written (`[REDACTED:<name>]`) (SEC-14).
4. **Pattern redaction** (versioned rule set, part of the `provider`/`prompts` config units): `Authorization:` headers, `Bearer <token>`, `sk-…`, `gsk_…`, `AKIA[0-9A-Z]{16}`, PEM private-key blocks, `password=`/`secret=`/`token=` values in properties/YAML, JDBC/URL userinfo. Artifacts that were redacted carry `redaction = redacted`; unredacted prompts and model output are `raw_restricted` (admin only).
5. **Prompt hygiene**: files that look secret-bearing (`*.pem`, `*.key`, `*.p12`, `*.jks`, `.env*`, `*secret*`, `*credential*`) are never put in a prompt; secret-looking values in included files are redacted before sending, and the redaction is recorded with the LlmCall request artifact. HEAD sends every `*.properties` file under `src/main` (`orchestrator.py:101-108`).
6. **Base URL**: `LLM_BASE_URL` with userinfo or a query string is rejected (HEAD stores the base URL in cache entries and key material, `providers.py:648, 753`).
7. **Detection**: a secret-canary test runs the pipeline in replay mode with a fake secret in the worker environment and in a test repository file, then scans PostgreSQL rows, the artifact store, logs and the UI payloads; any hit fails (SEC-14). The existing scan in `tests/test_providers.py` checks only `Bearer `, `sk-` and `api_key` and misses `gsk_` (P00 TESTS-TOOLING-14).

## 10. Authentication, RBAC and separation of duties

### 10.1 Authentication

| Item | Rule |
|---|---|
| Principals | kernel `Principal`: `user:<uuid>` (humans), `service:<component>` (api, worker incl. release job kinds, reaper), `test:` (synthetic fixtures only), `legacy:` (imports only). Only a `UserPrincipal` can approve, reject, freeze a policy or seal a confirmatory snapshot. |
| Methods | v1: `local_password` only (argon2id, minimum 12 characters, rate-limited login, lockout after repeated failures) through `POST /v1/auth/login`, `/v1/auth/logout`, `/v1/auth/reauth` (contracts/v1/openapi.yaml). OIDC and the device flow are a contracts/v2 proposal (M7). No default or embedded credentials; the first admin is created by a host-only CLI bootstrap with a single-use token (`auth.bootstrap_used`). Login, failures, role changes and disabling are security Events (`auth.*`). |
| Sessions | opaque server-side session id in the cookie `__Host-ai_session`: always `HttpOnly`, `SameSite=Strict`, `Secure`, `__Host-` prefix (adopting ADR-0011, m5); idle timeout 30 min, absolute 8 h (proposed). `Authn.session_ref_sha256` stores a hash, never the id. |
| Verdict freshness | `decided_at - auth_time <= ReleasePolicy.auth_freshness_s`, else the console asks for re-authentication. |
| Channels | v1 verdicts only via `web_ui`: `approveCandidate`/`rejectCandidate` accept only the session cookie plus CSRF header (I-16b), so a script holding any bearer token cannot echo the binding hash and approve. `cli_authenticated` is reserved for v2. Piped stdin and API tokens can never produce a verdict (SEC-17). The legacy `approve_cli` stays a legacy path; its records import as `approval_unauthenticated`. |
| API tokens | allowed for scripts/CI with viewer or operator scope (read, start run, cancel); never for verdicts, admin actions or evaluator data. |
| Transport | The Compose install always serves the console and API over TLS through the edge proxy with a local certificate (`https://127.0.0.1:8443`, ADR-0011). Development mode may use loopback HTTP (`http://127.0.0.1:8000`; browsers treat loopback as a secure context, so the Secure cookie still works); any non-loopback bind without TLS is refused at startup. CORS: same origin only. CSRF token on every state-changing request (SEC-18). |

### 10.2 RBAC matrix

Roles are the kernel `Reviewer.roles` enum. "public" is the anonymous static site, not an API role. A user may hold several roles; checks are server-side and deny by default (SEC-19).

| Action | Operations | public | viewer | operator | reviewer | admin |
|---|---|---|---|---|---|---|
| Health and version | `getLiveness`, `getReadiness`, `getVersion` | yes | - | - | - | - |
| Read public_ok publication snapshots (authenticated users read team snapshots through `listResearchSnapshots`) | `listPublicResearchSnapshots`, `getPublicResearchSnapshot` | yes | - | - | - | - |
| Log in (local_password; rate-limited, audited) | `login` | yes | - | - | - | - |
| Session, logout, re-authenticate (refreshes auth_time) | `getSession`, `logout`, `reauthenticate` | - | yes | yes | yes | yes |
| List/read projects, specs, environments, adapters, policies, incidents, runs, gates, decisions, releases, observations, events, team snapshots | `listProjects`, `getProject`, `listProjectSpecVersions`, `getProjectSpecVersion`, `listEnvironments`, `getEnvironment`, `listEnvironmentObservations`, `getObservation`, `listAdapters`, `getAdapter`, `listPolicyVersions`, `listIncidents`, `getIncident`, `listRuns`, `getRun`, `getRunContext`, `getRunDiagnosis`, `listRunCandidates`, `getCandidate`, `listRunGateResults`, `getGateResult`, `listRunDecisions`, `getDecision`, `getDecisionInput`, `getRunSelection`, `listRunJobs`, `listReleases`, `getRelease`, `getRunRelease`, `listReleaseObservations`, `listStreamEvents`, `streamEvents`, `listResearchSnapshots`, `getResearchSnapshot` | - | yes | yes | yes | yes |
| View diffs and download redacted run artifacts (viewer: no; `raw_restricted` prompts/model output only for admin, a server-side redaction check inside the download operation) | `getCandidateDiff`, `downloadRunArtifact` | - | - | yes | yes | yes |
| List/read approvals | `listApprovals`, `getApproval` | - | - | yes | yes | yes |
| Jobs, environment lease, onboarding requests (read) | `listJobs`, `getJob`, `getEnvironmentLease`, `listOnboardingRequests`, `getOnboardingRequest` | - | - | yes | - | yes |
| Start a run (Idempotency-Key), cancel a run (any run of the project; no own-run rule in v1), create or dismiss an incident, upload a bounded run input | `createRun`, `cancelRun`, `createIncident`, `dismissIncident`, `uploadInputArtifact` | - | - | yes | - | yes |
| Approve / reject (not own run; fresh auth via reauthenticate; echoed binding hash; browser session + CSRF only). An admin may decide only while also holding the reviewer role | `approveCandidate`, `rejectCandidate` | - | - | - | yes | - |
| Engage the kill switch (disengage is admin-only, server-side check) | `setKillSwitch` | - | - | yes | - | yes |
| Clear quarantine (recorded manual reconcile) | `recordEnvironmentReconcile` | - | - | - | - | yes |
| Create an environment (release_mode and release_policy are set here only) | `createEnvironment` | - | - | - | - | yes |
| Change `Environment.release_mode` / `release_policy` | no v1 operation (05 section 2, API-3); event type `environment.release_mode_changed` is reserved so a v2 change is audited | - | - | - | - | - |
| Request onboarding of a project (a new ProjectSpec version follows the same path) | `createOnboardingRequest` | - | - | - | - | yes |
| Register, freeze, activate a PolicyVersion (B4/B5 need `runtime_signoff`) | no v1 API operation: host CLI by a human admin, audited as `policy.status_changed` | - | - | - | - | - |
| Manage users and roles (first admin: host-only CLI bootstrap with a single-use token, `auth.bootstrap_used`) | `createUser`, `setUserRoles`, `disableUser` | - | - | - | - | yes |
| Read evaluator data (labels, hidden tests, oracle reports, blind mappings) | **no API route**; offline evaluator only (`ai_evaluator`) | - | - | - | - | - |
| Seal a confirmatory dataset or publication snapshot | human principal via the offline evaluator (kernel `sealed_by`) | - | - | - | - | - |

The table is checked against `contracts/v1/openapi.yaml` `x-autoimmune-roles` by `tests/contracts/test_architecture_docs_v1.py::test_rbac_table_matches_openapi_roles`; the OpenAPI roles are the enforceable source (C2).

### 10.3 Separation of duties

| Id | Rule | Enforcement |
|---|---|---|
| SOD-1 | A reviewer never decides an approval for a run they requested. | kernel invariant `reviewer.principal != run_requested_by` (A2/A3) |
| SOD-2 | Only authenticated humans with role reviewer decide approvals; service, test and legacy principals never. | `Reviewer.principal` is a `UserPrincipal`, roles contain reviewer |
| SOD-3 | Activating a B4/B5 policy at runtime needs a `runtime_signoff` by a human other than the person who froze it (`frozen_by`). | code-checked (proposed); kernel requires the signoff object |
| SOD-4 | Changing `release_mode` to `auto_apply_lab` is an admin action that is audited; a run inherits the mode at start and may only tighten later (`ReleaseConfig.release_mode`). | RunContext snapshot; audit needs SEC-KI-2 |
| SOD-5 | Blind adjudicators (P12) label from evaluator packets only and do not use the runtime console for those candidates. | process rule + `BlindMapping` restriction |
| SOD-6 | Confirmatory datasets and publications are sealed by a human. | kernel `sealed_by` rule |
| SOD-7 | Anyone who can start runs can stop them (kill switch); only an admin can restart releases after a quarantine. | RBAC matrix |

With three students the team cannot afford two-person approval in v1 (02 §6 removed it); SOD-1 still guarantees that every human-approved release involved two people.

## 11. Model input and output handling (prompt injection)

Reference: OWASP *LLM Prompt Injection Prevention Cheat Sheet* (linked from `00_READ_FIRST.md`) and the OWASP Top 10 for LLM Applications (2025 list). The mapping below is ours.

**Stance.** Injection cannot be prevented reliably, so AutoImmune limits what model output can do. The model has no tools and no network-side effects; its output is two kinds of data (a Diagnosis JSON and diff text) that pass deterministic validation, execute only in a no-network runner, are judged by positive-evidence gates and a deterministic policy, and reach a lab release only with an authenticated approval or the lab-only `auto_apply_lab` mode. A steered but plausible patch that passes every gate is exactly the escape the research measures (RQ1); it is a residual risk (RR-09), not a solved problem.

| OWASP item | AutoImmune exposure | Controls | Status |
|---|---|---|---|
| LLM01 Prompt injection (direct/indirect) | repository comments and strings, incident `actual` bodies, stack traces and logs from the lab target, earlier model output (Diagnosis causes in the draft prompt) | (a) allowlisted inputs only: `IncidentSymptom` fields, manifest production files, Diagnosis causes (HEAD allowlist `kind, endpoint, status, expected, actual`, `providers.py:659`); (b) bounded sizes per file and in total, truncation recorded; (c) untrusted content wrapped in data blocks delimited by a per-call random boundary (`OpaqueToken`) with a system instruction that block content is data, boundary collisions rejected (SEC-16); (d) no decision ever reads model prose | PARTIAL |
| LLM02 Sensitive information disclosure | source code and secrets sent to an external provider; evaluator facts in prompts | secret-file exclusion and redaction (section 9); `prompt_leak_check` (R-G7); runtime has no evaluator data to leak; local model option; RR-12 | PARTIAL |
| LLM05 Improper output handling | diff applied with git; explanation shown in the UI and terminal; file names used as paths | JSON parse with a response size cap (proposed 256 KiB) + jsonschema; paths only as `RelPath` resolved against the SourceManifest; diff only through the admission parser and the runner apply step; never passed to a shell, SQL, HTML or Markdown renderer; control/bidi characters inadmissible and escaped on display (SEC-15, SEC-24) | PARTIAL (schema validation exists, `providers.py` `_request_json`) |
| LLM06 Excessive agency | none by design | no tool definitions (`tools_offered` const false), fixed stages, `model_egress` only for two job kinds, deterministic control | IMPLEMENTED (no tools in the request body) |
| LLM07 System prompt leakage | prompts are not secret | prompts are versioned and hashed (`prompts_sha256`); no secrets or evaluator text in them | IMPLEMENTED |
| LLM10 Unbounded consumption | retries, samples, long generations | `max_retries` ≤ 2, `max_calls_per_run` ≤ 18, `request_timeout_s`, rate-limit waits capped (`RATE_LIMIT_MAX_WAIT_S`) | PARTIAL |
| LLM03/LLM04 Supply chain, poisoning | provider/model changes; replay cache tampering | model pins in the protocol (`ProtocolVersion.model_pins`), replay linked to original calls, write-once cache | PARTIAL |

Research note: SEC-16 changes the prompt bytes. It must ship as a new prompt-set version (new `prompts_sha256`, new cache keys) and be adopted for protocol-v2 data only (P10 decision, OD-SEC-4); prompt sets already used for protocol-v1 data keep their exact bytes, so recorded cache keys still replay.

## 12. Public read-only console

| Constraint | Rule |
|---|---|
| Content source | exactly one sealed `ResearchSnapshot` with `layer = publication`, `visibility = public_ok`; its `snapshot_sha256`, `sealed_at`, protocol id and generator are displayed |
| Allowed content | aggregate metrics with denominators and uncertainty, policy labels (B0-B3 original semantics; B4/B5 separately labelled), allowlisted prose (claims with evidence references) |
| Forbidden content | labels per candidate, diffs, logs, prompts, raw model output, reviewer ids, OS user names, hidden-test names or contents, fault ids with oracle text, evaluator metadata, personal identifiers without consent |
| Mechanism | an export allowlist (field-level) builds the public bundle; CI runs a ban-list scan over the built bundle (field names and patterns such as `oracle_label`, `candidate_kind`, `diff`, `log_tail`, `user`, `HiddenTest`, `--- a/`, `@@ -`) and fails the build on a hit (SEC-20) |
| Hosting | static files only; no API, SSE, login or artifact routes (X-06, NT-06); headers: CSP `default-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`; no third-party scripts or analytics |
| Unknown values | rendered as "unavailable" with the reason, never 0 (D11) |
| Fallback | snapshot (static JSON) mode stays as the fallback; the fallback file is itself a publication snapshot with provenance |
| Today | `frontend/public/data/evidence_snapshot.json` is **team-private** material (counts in T-B1-1; the 3 `user` fields sit at `runs[].deploy_artifact.approval.user` (since the 2026-12-17 export, 6 fields with the same 2 names, also at `runs[].deployments[].deploy.approval.user`), where approval records store `getpass.getuser()`, i.e. an OS login name). It must not be deployed to a public host; the private console may keep using it locally until P16/P17 replace it. *Note, 2026-12-17: the GitHub repository is public, so the file can be read there; the owner decided to keep its labels (TESTS-TOOLING-22), and no public console is deployed.* |

## 13. Security invariants (code-checked; owners and tests)

| Id | Invariant | Negative test (proposed) | Owner | Status |
|---|---|---|---|---|
| SEC-01 | Every container that runs repository/candidate code or a lab target is started by one launcher that renders argv only from a pinned profile; the exact argv is stored in the gate/build log artifact. | contract test renders every profile; repository grep finds no other `docker run`/`docker build` call site | P06 | PARTIAL (`sandbox_args` is a single function for gates, `sandbox.py:68-79`; deploy builds its own args) |
| SEC-02 | No forbidden Docker argument (`sandbox_profiles.json forbidden_docker_arguments`) in any runner or lab argv. | argv scan per profile; `docker inspect` of running ai-* containers | P06, P08 | PARTIAL |
| SEC-03 | Runners have no network. | NT-01 (extends `tests/test_sandbox.py:166-183`) | P06 | VERIFIED (E-01) |
| SEC-04 | Runner and lab environments contain only allowlisted variables; no secrets. | secret canary inside the container env | P06 | VERIFIED for runners (E-01) |
| SEC-05 | Evaluator assets are physically absent from runtime workspaces, mounts and prompt context. | NT-07; manifest scan for evaluator paths | P06, P12 | IMPLEMENTED (convention + `tests/test_sandbox.py:65-81`) |
| SEC-06 | The dependency seed is content-addressed, written only by `deps-seed` from baseline build files, read-only everywhere else. | write attempt from a runner fails (E-01 `m2_write=denied`); seed manifest hash recomputed | P06 | PARTIAL |
| SEC-07 | Output collection never follows links; only regular files under declared globs, size-capped. | runner creates symlinks/devices/huge files in `/work`; worker ignores or rejects them | P06 | PROPOSED |
| SEC-08 | Untrusted diffs are applied only after scope-v1 admission and only inside the `validate-compile` runner with an environment-cleared git. | symlink, binary, rename, mode-change and in-git-worktree diffs (P00 G5/G6 reproductions) | P06 | PROPOSED |
| SEC-09 | Images by digest only; runners and lab containers use `--pull never`. | remove a local image: the gate fails with `tool_error`, nothing is pulled | P06, P18 | PROPOSED |
| SEC-10 | Every host-published port binds 127.0.0.1. | NT-05 | P08, P18 | PROPOSED (P01 working tree in progress) |
| SEC-11 | Lab targets have no egress (Compose lab networks are internal; observers join them). | NT-02, NT-03 | P08, P18 | PROPOSED |
| SEC-12 | Model egress only from `run.diagnose`/`run.draft` jobs to the pinned endpoint host over https (loopback exception). | NT-08; http to a non-loopback host refused | P06, P07 | PROPOSED |
| SEC-13 | SSRF guard for `repo_url`, endpoints, mirrors and webhooks. | NT-09 | P03, P06 | PROPOSED |
| SEC-14 | Redaction (exact values + versioned patterns) before anything is persisted, logged, emitted or sent to a model. | secret canary across DB, artifacts, logs, telemetry and UI payloads | P06, P07 | PROPOSED |
| SEC-15 | Model output is bounded data: size cap, JSON schema, `RelPath`/manifest paths, admission parser; never shell/SQL/HTML/Markdown; control/bidi characters inadmissible. | malicious diff and explanation fixtures (script tags, ANSI, bidi, `../`, absolute paths) | P06, P17 | PARTIAL |
| SEC-16 | Untrusted prompt content is delimited by a per-call random boundary; a new prompt-set version. | injection fixtures in source comments and response bodies; boundary collision rejected | P06, P10 | PROPOSED |
| SEC-17 | Verdicts only via an authenticated interactive channel; non-TTY stdin and API tokens refused. | piped `approve`, token-authenticated verdict, stale auth | P16 | PROPOSED |
| SEC-18 | Session, CSRF, CORS, login rate limit, no default credentials. | cross-origin POST, missing CSRF token, brute force, fresh install login | P16 | PROPOSED |
| SEC-19 | Server-side RBAC per endpoint, deny by default, tenant/project scoping. | role × endpoint matrix test; cross-project access | P16 | PROPOSED |
| SEC-20 | The public site serves only a public_ok publication snapshot built through the export allowlist; CI ban-list scan. | inject a forbidden field into a snapshot: build fails | P17, P18 | PROPOSED |
| SEC-21 | Security-relevant configuration and privilege changes are audited append-only. | change release_mode/roles/policy status: an audit record exists | P04, P16 | PROPOSED (kernel gap SEC-KI-2) |
| SEC-22 | Secrets never in the repository or a cloud-synced folder; CI secret scan. | secret scanner on the repository and the built bundles | P18 | PARTIAL (`.env*` gitignored) |
| SEC-23 | Runtime DB roles cannot read the evaluator schema; runtime services hold no evaluator credentials or mounts. | NT-07 | P04 | PROPOSED |
| SEC-24 | Every terminal or UI display of a diff escapes control characters and shows the binding hash. | ANSI/bidi diff fixture rendered in CLI and UI | P06, P08, P17 | PROPOSED (HEAD prints diffs byte-for-byte, P00 D9) |

## 14. Residual risks (accepted for v1 unless the owner decides otherwise)

| Id | Risk | Why accepted / limit |
|---|---|---|
| RR-01 | Containers on Docker Desktop share one VM kernel; no AppArmor, no user-namespace remapping (E-02). A kernel or runtime escape compromises the VM and the Docker socket. | Only team-owned targets in v1; non-root, cap-drop, no-new-privileges, seccomp, read-only root, no network. Third-party code requires a VM or vetted sandbox runtime first. |
| RR-02 | Test reports and the executed-test inventory are produced inside the untrusted container and can be forged by code under test. | Forgery must match the baseline executed-id set; tests and build config are protected; the oracle is independent. A deliberately adversarial candidate is out of the gate's guarantee. |
| RR-03 | Visible tests are the only runtime test oracle; all gates passing does not mean correct. | This is the research question (escapes measured offline with hidden tests and human adjudication). |
| RR-04 | In the host_legacy variant lab targets keep Internet/LAN egress (E-07). | Team-owned targets only; Compose variant removes it. |
| RR-05 | Dependency seeding executes repository-declared build plugins/extensions with network; without the egress proxy, egress is unrestricted. | Operator-initiated, baseline build files only, team-owned `local_lab` sources only until the proxy exists. |
| RR-06 | The worker (including the release job kinds) and, in its own Compose profile only, the evaluator hold the Docker socket (root on the Docker VM); the worker also holds the provider key. On one laptop a role split would be for audit, not security, so v1 runs the release job kinds inside the worker with `ai_worker` (M4; 03 §8.3, §8.9). | They never execute repository code in-process; all untrusted execution goes through profiles. |
| RR-07 | A frozen worker can perform one stale Docker action between its fence check and the call (03 §8.3). | 20 s margin, idempotent ensure operations, label reconciliation; P05/P08 test it. |
| RR-08 | `oracle-eval` runs candidate code next to the hidden tests; the candidate can read them inside its container. | Outputs never leave the evaluator plane; no network. |
| RR-09 | Prompt injection can steer a plausible but wrong patch through all gates. | Contained by design; measured by RQ1. |
| RR-10 | V3 covers few rules (5 Java rules, P00 APP-FAULTS-8); a pass is not a security guarantee. | Reported as such; P09 may add rules as a new ruleset version. |
| RR-11 | Single laptop, local password authentication, cloud-synced working folder that also holds evaluator data. | Lab scope; move secrets (and ideally the evaluator store) out of the synced folder (OD-SEC-7). |
| RR-12 | The model provider sees the target's production source. | Acceptable for team-owned code; other code needs owner consent and acceptable provider terms, or a local model. |

## 15. What each decision replaces or wraps (HEAD `dc56b50`)

| Current code | Replaced / wrapped by | Package |
|---|---|---|
| `pipeline/sandbox.py:68-79` `sandbox_args()` | profile renderer from `sandbox_profiles.json` (SEC-01, SEC-02) | P06 |
| `sandbox.py:101-112, 155-158` `run_container`, `_maven` | launcher with output caps, labels, namespaced names, `--pull never`, read-only root | P06 |
| `sandbox.py:141-147, 266-272` host `git apply` | scope-v1 admission + apply inside `validate-compile` (SEC-08) | P06 |
| `sandbox.py:150-152, 255-262` `_copy_tree` host temp workspace | SourceManifest materialiser, named-volume workspace, no-follow collection (SEC-07) | P06 |
| `sandbox.py:163-187` `_semgrep` | `scan` profile (`--disable-nosem`, single ruleset mount, worker ignore file, coverage) | P06 |
| `sandbox.py:40` global `autoimmune-m2` | per-project seed volume from `deps-seed` (SEC-06) | P06 |
| `providers.py:160` (HEAD) `check_patches` host `git apply --check` | admission + runner apply step | P06 |
| `providers.py:658-717` prompt assembly | delimited, bounded, redacted prompt builder (SEC-14, SEC-16); new prompt-set version | P06, P07 |
| `providers.py:718-760` `_fetch` live HTTP | egress client: job flag, pinned host, https, size cap, LlmCall ledger (SEC-12) | P06, P07 |
| `orchestrator.py:101-108` `_source_files` | bounded context builder from manifest production files, secret-file exclusion | P07 |
| `orchestrator.py:33-45` `_fault_probes` | project-level probes (D14) | P03, P07 |
| `deploy.py:119-125` `build_image` | `build-isolated` (package in runner + template assemble) | P08, P06 |
| `deploy.py:96-117, 138-152` `smoke_test`, `_run_app` | `runtime-lab` profile, lease-fenced, namespaced, loopback-only | P08 |
| `deploy.py:324-340` `record_probes` writing `config/probes.yaml` | versioned ProjectSpec health contract; runtime never writes config | P03 |
| `deploy.py:482-517` `approve_cli` | authenticated verdict endpoint; `approve_cli` legacy only | P16 |
| `record.py:187-192` `append_row` | transactional writes, outbox (P04) | P04 |
| `frontend/public/data/evidence_snapshot.json` | private fallback only; public site from a public_ok snapshot (SEC-20) | P17, P18 |
| `tools/oracle.py:141-156` | `oracle-eval` profile in the evaluator plane | P12 |
| `deploy/kubernetes/networkpolicy.yaml` | optional, unverified; not v1 enforcement | P18 |

## 16. Kernel observations (reported, not edited)

| Id | Observation | v1 workaround | Proposed kernel v2 change |
|---|---|---|---|
| SEC-KI-1 | Dependency-seed provenance has no kernel home: `RunnerProfile.profile` has no seed profile and `RunnerProfile.network` is const none (correct for runs), `dependency_cache` carries only a 12-hex name hash, and `ArtifactRole` has no role for a seed manifest/lock. | Store the seed manifest with role `config`; put `{volume, manifest_sha256}` into the `runner_profiles` config-unit bytes (section 7.4). | `ArtifactRole` `dependency_manifest`; `RunnerConfig.dependency_seed_sha256`. |
| SEC-KI-2 | `Event.event_type` has no types for security-relevant configuration and privilege changes: ProjectSpec registration/new version, `Environment.release_mode`/`release_policy` changes, PolicyVersion status changes (freeze, `active_runtime` with signoff), role grants/revocations, authentication failures/lockouts, egress or sandbox denials. 02 §4.2 says Environment history lives in Events, which cannot hold release_mode changes. | Denials map to `integrity.violation` (category security) with a reason code; configuration/privilege changes have no kernel record, so P16 would need a non-kernel audit table. | Add e.g. `project.spec_registered`, `environment.release_mode_changed`, `policy.status_changed`, `principal.roles_changed`, `auth.failed`, `security.denied` (category security/audit). Decide before P04/P16 build the outbox. |
| SEC-KI-3 | `LlmPolicy.endpoint_host`, `ProviderConfig.endpoint_host` and `LlmCall.endpoint_host` are host[:port] only, so "https except loopback" cannot be expressed or audited in the contract. | Egress client enforces the scheme; the scheme is part of the `provider` config-unit bytes. | `endpoint_scheme` enum (https, http_loopback). |
| SEC-KI-4 | `CandidateBuild` records no runner facts for the package step (container name, toolchain digest actually used, exit code, timed-out flag), unlike `GateRunner`. | `build_log` artifact carries the exact argv and exit status; `recipe_sha256` covers toolchain digests. | Optional `package_runner` object shaped like `GateRunner`. |
| SEC-KI-5 | Nothing in a GateResult evidences that the pinned profile's isolation flags (read-only root, user, capability drop, limits) were actually applied; `GateRunner` records profile, image, container, network, exit code and timeout only. | SEC-01 single launcher + exact argv in the gate_log artifact + contract test. | Optional `applied_argv_sha256` on `GateRunner`. |

**Integration review status (2026-11-19, see KERNEL_ISSUES.md):** SEC-KI-2 is **closed for v1** by the new event types `project.onboarding_requested`, `project.capability_checked`, `project.spec_registered`, `environment.created`, `environment.release_mode_changed` (reserved; no v1 operation changes release_mode), `policy.status_changed` and `auth.login_succeeded`/`auth.login_failed`/`auth.role_changed`/`auth.user_disabled`/`auth.bootstrap_used`; egress/sandbox denials stay mapped to `integrity.violation`. SEC-KI-1 (= ADP-07 = ADR-KI-4): the v1 launcher is the host-only admin CLI `deps-seed`, which writes the seed manifest as a `config` artifact; a typed seed record stays a v2 proposal. SEC-KI-3..5 remain open (v2, low).

None of these blocks the frozen kernel's own guarantees; SEC-KI-2 was the only one that affected an acceptance criterion (non-repudiation of configuration changes).

## 17. Open decisions for integration sign-off

| Id | Decision needed | Recommendation |
|---|---|---|
| OD-SEC-1 | Demo topology: Compose (lab targets without egress) or host_legacy (egress open, RR-04). | Compose for the release candidate; host_legacy only until P18. |
| OD-SEC-2 | Build the deps-seed egress proxy, or restrict seeding to team-owned `local_lab` sources in v1. | Restrict in v1; build the proxy only if a non-team source is onboarded. |
| OD-SEC-3 | Workspace transport: named volume + tar streams vs bind mount + no-follow. | Measure both in P06 on Docker Desktop; prefer named volumes if overhead < 10 % of gate time. |
| OD-SEC-4 | Adopt SEC-16 prompt delimiting for protocol-v2 only. | Yes, as a new prompt-set version frozen by P10. |
| OD-SEC-5 | Public deployment of the research console at all, and where. | Only from a public_ok snapshot; the current bundled file stays private. |
| OD-SEC-6 | Authentication method. | `local_password` with argon2id unless campus OIDC is available. |
| OD-SEC-7 | Location of secrets and of the evaluator store on Windows. | Outside the cloud-synced folder. |
| OD-SEC-8 | `noexec` on runner `/tmp`. | Try per adapter in P06; keep off where native-library extraction breaks. |
| OD-SEC-9 | Third-party repositories. | Not accepted in v1. |

## 18. Validation (executed 2026-11-19)

1. Docker probes E-01 to E-09 (section 2); all probe containers and networks removed afterwards (`docker ps -a` / `docker network ls` filtered on the probe label: 0 left).
2. Contract check of the two JSON files and this document with a scratch script outside the repository (`jsonschema` 4.26 with a local `referencing` registry of `contracts/v1/*.schema.json`): JSON parse without duplicate keys; kernel projections validated against `RunnerProfile`, `GateRunner` and `CandidateBuild`; profiles that share a kernel name have identical projections; every resolved constraint has a status and the required `today`/`evidence`/`compensation` text; `docker_run_args` agree with the resolved constraints and contain no forbidden argument; every placeholder is defined; every rule, test, invariant, risk and profile id is defined and cross-referenced between the three files; every D1-D14 appears in section 6 and in at least one STRIDE row. Result: `1605/1605 checks passed, 0 failed` (7 profiles, 252 resolved constraints, 16 allow and 13 deny rules, 12 negative tests, 74 STRIDE rows over B1-B12). Six injected faults (runner on `--network host`, lab port without 127.0.0.1, PROPOSED value without "today", D5 removed from section 6, kernel projection with user `0:0`, deny rule pointing at an unknown test) were each detected. The script itself is scratch material handed to the integration owner for the P02 report; turning it into `tests/contracts/` is open (02 §7a).

Nothing here was run against PostgreSQL, a Compose stack, an API, a model provider or a public host; those checks belong to P04, P06, P08, P16 and P18.
