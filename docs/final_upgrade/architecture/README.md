# P02 architecture, contracts and safety invariants: index

> **Status: PROPOSED, FROZEN-for-sign-off pending.** Every artifact below is a proposal written by AI agents for package P02 and integrated on 2026-11-19. Nothing is approved or frozen until humans fill [SIGNOFF.md](SIGNOFF.md) and the bundle is committed (it is untracked in git today). Status values: **PROPOSED** = draft, may still change; **FROZEN-for-sign-off** = the integration review is complete and the file is proposed for the FI-n freeze named in its row; it becomes frozen only with a signed SIGNOFF.md row and a commit hash.

Contract test result (repository root): `PYTHONPATH=.venv/Lib/site-packages "/c/Program Files/Python312/python.exe" -B -m pytest tests/contracts -q` -> 1175 passed, exit 0, over 76 valid and 235 invalid synthetic fixtures. Not verified by any test here: PostgreSQL behaviour, Docker isolation, authentication, a lab release, Mermaid rendering.

Repository fast suite, run once after the review (`PYTHONPATH=.venv/Lib/site-packages "/c/Program Files/Python312/python.exe" -B -m pytest -m "not docker" -q -p no:cacheprovider`): 2016 passed, 31 deselected, exit 0; no file under `results/` or `runs/` was created or modified (checked with `find results runs -newer <marker>`). The validation sections of 01, 04, 06 and 09 describe the original scratch checks of the first draft; the repository tests above supersede them.

## Artifact index

### Normative contracts (`contracts/v1/`)

| Artifact | Path | Status | Owner |
|---|---|---|---|
| Shared kernel types | `contracts/v1/common.schema.json` | FROZEN-for-sign-off (FI-1/FI-2) | integration owner |
| ProjectSpec, Environment, OnboardingRequest | `contracts/v1/project_spec.schema.json` | FROZEN-for-sign-off (FI-1) | integration owner |
| TargetAdapterManifest | `contracts/v1/target_adapter.schema.json` | FROZEN-for-sign-off (FI-1/FI-3) | integration owner |
| RunContext, Run, SourceManifest | `contracts/v1/run_context.schema.json` | FROZEN-for-sign-off (FI-1/FI-6) | integration owner |
| Incident | `contracts/v1/incident.schema.json` | FROZEN-for-sign-off (FI-1) | integration owner |
| Observation | `contracts/v1/observation.schema.json` | FROZEN-for-sign-off (FI-1) | integration owner |
| Diagnosis, LlmCall | `contracts/v1/diagnosis.schema.json` | FROZEN-for-sign-off (FI-1) | integration owner |
| PatchCandidate, CandidateSelection | `contracts/v1/patch_candidate.schema.json` | FROZEN-for-sign-off (FI-1) | integration owner |
| GateResult | `contracts/v1/gate_result.schema.json` | FROZEN-for-sign-off (FI-1) | integration owner |
| Decision, DecisionInput, PolicyVersion | `contracts/v1/decision.schema.json` | FROZEN-for-sign-off (FI-1) | integration owner |
| Approval | `contracts/v1/approval.schema.json` | FROZEN-for-sign-off (FI-1) | integration owner |
| Release | `contracts/v1/release.schema.json` | FROZEN-for-sign-off (FI-1) | integration owner |
| Job, EnvironmentLease | `contracts/v1/job.schema.json` | FROZEN-for-sign-off (FI-1) | integration owner |
| Event, EventStreamHead | `contracts/v1/event.schema.json` | FROZEN-for-sign-off (FI-1/FI-5) | integration owner |
| ResearchSnapshot, protocol and evaluator kinds | `contracts/v1/research_snapshot.schema.json` | FROZEN-for-sign-off (FI-1) | integration owner |
| State machines (run, job, release, approval) | `contracts/v1/state_machines.json` | FROZEN-for-sign-off (FI-1) | integration owner |
| Event catalogue | `contracts/v1/event_catalog.json` | FROZEN-for-sign-off (FI-5) | integration owner; P16 implements |
| REST/SSE API | `contracts/v1/openapi.yaml` | PROPOSED (FI-7, freeze before P16/P17 parallel work) | integration owner; P16 implements |
| Adapter capability matrix | `contracts/v1/adapter_capabilities.json` | PROPOSED (FI-3 names; argv/digests stay P03-owned) | P03 |
| Sandbox execution profiles | `contracts/v1/sandbox_profiles.json` | PROPOSED | P06 |
| Network policies | `contracts/v1/network_policies.json` | PROPOSED | P06/P18 |
| Research source allowlist | `contracts/v1/research_allowlist.json` | PROPOSED | P10/P15 |
| SYNTHETIC valid fixtures | `contracts/v1/fixtures/synthetic/` | PROPOSED | integration owner |
| SYNTHETIC negative fixtures | `contracts/v1/fixtures/synthetic/invalid/` | PROPOSED | integration owner |
| Schema-2 evidence-row snapshot (from `dc56b50`) | `contracts/v1/fixtures/legacy/` (`evidence_row_v2.schema.json`) | FROZEN-for-sign-off (FI-9) | integration owner |

### Contract tests (`tests/contracts/`)

| Artifact | Path | Status | Owner |
|---|---|---|---|
| Kernel schemas, state machines, fixtures, reference checks, legacy mapping, x-invariant ownership | `tests/contracts/test_contracts_v1.py` | PROPOSED | integration owner |
| OpenAPI and event catalogue | `tests/contracts/test_openapi_v1.py` | PROPOSED | integration owner; P16 |
| Sandbox profiles, network policies, adapter matrix, research allowlist | `tests/contracts/test_profiles_policies_adapters_v1.py` | PROPOSED | integration owner |
| Architecture docs (links, Mermaid, stale ids, generated index, RBAC table, this index) | `tests/contracts/test_architecture_docs_v1.py` | PROPOSED | integration owner |
| B3 reference implementation (decide-v1 verbatim from `dc56b50`, hash-pinned) | `tests/contracts/reference_decide_v1.py` | FROZEN-for-sign-off (FI-8) | integration owner |
| Owner of every x-invariant | `tests/contracts/x_invariant_owners.json` | PROPOSED | integration owner |
| Package marker (see XP-2: should be deleted by the owner) | `tests/contracts/__init__.py` | PROPOSED | integration owner |

### Architecture documents (`docs/final_upgrade/architecture/`)

| Artifact | Path | Status | Owner |
|---|---|---|---|
| This index | `docs/final_upgrade/architecture/README.md` | PROPOSED | integration owner |
| Consolidated kernel issue register | `docs/final_upgrade/architecture/KERNEL_ISSUES.md` | PROPOSED | integration owner |
| Sign-off record (ADRs, freezes, scope) | `docs/final_upgrade/architecture/SIGNOFF.md` | NOT SIGNED | integration owner |
| System context, containers, trust boundaries | `docs/final_upgrade/architecture/01_system_context.md` | PROPOSED | integration owner |
| Domain model (+ generated rule index, section 9) | `docs/final_upgrade/architecture/02_domain_model.md` | FROZEN-for-sign-off (companion of FI-1) | integration owner |
| State machines and failure semantics | `docs/final_upgrade/architecture/03_state_machines.md` | FROZEN-for-sign-off (companion of FI-1) | integration owner |
| Target adapters | `docs/final_upgrade/architecture/04_target_adapters.md` | PROPOSED | P03 |
| API and events | `docs/final_upgrade/architecture/05_api_and_events.md` | PROPOSED | P16 |
| Trust and threat model | `docs/final_upgrade/architecture/06_trust_and_threat_model.md` | PROPOSED | P06 |
| Research protocol versioning | `docs/final_upgrade/architecture/07_research_protocol_versioning.md` | PROPOSED | P10 |
| Migration plan | `docs/final_upgrade/architecture/08_migration_plan.md` | PROPOSED | P04 |
| Ownership and integration | `docs/final_upgrade/architecture/09_ownership_and_integration.md` | PROPOSED | integration owner |
| ADR-0001 modular monolith | `docs/final_upgrade/architecture/adr/ADR-0001-modular-monolith-control-plane-and-worker-supervisor.md` | PROPOSED | integration owner |
| ADR-0002 PostgreSQL state and jobs | `docs/final_upgrade/architecture/adr/ADR-0002-postgresql-authoritative-state-and-job-queue.md` | PROPOSED | P04 |
| ADR-0003 artifact store | `docs/final_upgrade/architecture/adr/ADR-0003-content-addressed-append-only-artifact-store.md` | PROPOSED | P04 |
| ADR-0004 adapters and ProjectSpec | `docs/final_upgrade/architecture/adr/ADR-0004-target-adapter-plugin-model-and-declarative-projectspec.md` | PROPOSED | P03 |
| ADR-0005 execution profiles | `docs/final_upgrade/architecture/adr/ADR-0005-isolated-execution-profiles-and-isolated-image-builds.md` | PROPOSED | P06 |
| ADR-0006 Compose primary | `docs/final_upgrade/architecture/adr/ADR-0006-docker-compose-primary-kubernetes-optional.md` | PROPOSED | P18 |
| ADR-0007 LLM boundary | `docs/final_upgrade/architecture/adr/ADR-0007-fixed-llm-boundary-provider-modes-and-provider-cache.md` | PROPOSED | P07 |
| ADR-0008 release | `docs/final_upgrade/architecture/adr/ADR-0008-release-adapter-canary-health-window-verified-rollback.md` | PROPOSED | P08 |
| ADR-0009 idempotency and concurrency | `docs/final_upgrade/architecture/adr/ADR-0009-idempotency-concurrency-and-failure-semantics.md` | PROPOSED | P05 |
| ADR-0010 protocol and evaluator | `docs/final_upgrade/architecture/adr/ADR-0010-research-protocol-versioning-and-offline-evaluator.md` | PROPOSED | P10 |
| ADR-0011 authentication and RBAC | `docs/final_upgrade/architecture/adr/ADR-0011-authentication-authorization-rbac-and-approvals.md` | PROPOSED | P16 |
| ADR-0012 observability | `docs/final_upgrade/architecture/adr/ADR-0012-observability-opentelemetry-and-prometheus.md` | PROPOSED | P07 |
| ADR-0013 UI and snapshot fallback | `docs/final_upgrade/architecture/adr/ADR-0013-ui-live-console-with-static-snapshot-fallback.md` | PROPOSED | P17 |
| ADR-0014 contract-first kernel | `docs/final_upgrade/architecture/adr/ADR-0014-contract-first-kernel-v1-and-schema-evolution.md` | PROPOSED | integration owner |
| ADR-0015 migration and ownership | `docs/final_upgrade/architecture/adr/ADR-0015-incremental-migration-file-ownership-and-integration-sequence.md` | PROPOSED | integration owner |

Fixture count: 76 valid and 235 invalid synthetic fixtures (68 in the shared fixture world plus 8 lifecycle snapshots marked `snapshot_of`), all wrapper-marked SYNTHETIC.

## Applied review fixes (integration review 2026-11-19)

Review ids below refer to this review; milestone ids M0-M6/M4a/M4b belong to 08. Every changed schema has updated fixtures, docs and tests.

### Consistency critic

| Id | Done |
|---|---|
| C1 network topology | `network_policies.json`: endpoint `env_proxy`; `ai-lab-{slug}` = {env_proxy, lab_target}; new `ai-probe-{slug}` = {env_proxy, worker}; edge_proxy on no lab/probe network; N-10 now worker -> env_proxy probe listener; deny X-14 + NT-13. `sandbox_profiles.json` `{lab_network}`/runtime-lab updated. One vocabulary (ai-edge/ai-control/ai-egress/ai-seed/ai-evaluator, edge_proxy, postgres) in 01 §4/§8, ADR-0006, ADR-0008; 06 §8.1 regenerated from the JSON. Test `test_lab_networks_hold_no_trusted_process`. |
| C2 RBAC | openapi is the source. 06 §10.2 rewritten with an Operations column (viewer: no diffs; reviewer: no kill switch; release_mode: no v1 operation; cancelRun: no own-run rule); ADR-0011 onboarding: operator -> no. Test `test_rbac_table_matches_openapi_roles`. |
| C3 DB-role matrix | 03 §8.9 rewritten (ai_api and ai_worker cells as proposed; with M4 there is no ai_release, its grants merge into ai_worker); artifact write-once rows; ADR-0006 api mount "read + write-once for upload roles"; ADR-KI-2 closed. |
| C4 unfenced release write | The explicit exception (abort_requested_at only, no version/status change, not a transition, not lease-fenced) stated identically in `state_machines.json` (general_rules, owners.release_worker, release notes), 03 §1/§4/§8.3, ADR-0009 §3, ADR-0002 §4 and `release.schema.json` `abort_requested_at`. |
| C5 event key collision | `release.state_changed` key = `<release_id>:<release version after the change>`; test `test_idempotency_keys_of_repeatable_transitions_are_monotonic` (self-loops and cyclic edges need version/attempt/token). |
| C6 identifier namespaces | Renamed per file: API-n, ADP-nn, ADR-KI-n, SEC-KI-n, CAP-n, OD-ADP-nn, OD-SEC-n, FI-n, RF1..RF5; 01 §7 maps TB ids to 06 B ids; K16 defined in 02 §6; consolidated register `KERNEL_ISSUES.md` with duplicates cross-linked. Test `test_no_stale_paths_or_colliding_issue_ids`. |
| C7 stale paths | `contracts/v1/openapi.yaml`, `tests/contracts/`, `tests/contracts/adapters/` everywhere; 09 §2 row lists all contract files and fixture folders; FI-7 "draft written"; API-8 closed. |
| C8 retention | (a) Jobs row "30 days after terminal"; (b) kernel change: role `legacy_source` => retention `permanent` (ArtifactRef rules), 02 §3, RetentionClass, 08 §4.2; API-13 closed; (c) ADR-0003 "no deletion in v1", openapi upload + 05 "eligible for purge after 24 h once P04 defines it"; (d) environment/project/tenant stream Events permanent in 02 §3. |
| C9 evidence snapshot | 05 lines 23/370 now "legacy_unsealed_export (team build only)"; new row for `frontend/public/data/research/`. |
| m1 R18 incident | R18 effects + "; Incident -> UNRESOLVED" in JSON and 03 §2 (also new R25). |
| m2 self-fenced producers | `job.lease_lost` producers = [reaper]; self-fence = metric/log; API-5 wording narrowed (API writes binding_mismatch; lease holder/reconciler writes stale_write_rejected). |
| m3 event payload | `integrity.violation` wildcard subject (`kind "*"`, schema_ref null; test accepts it); `artifact.integrity_failed` "subject null; sha256 in detail"; `EventData.candidate_digest` description widened. |
| m4 server URL | Two servers (edge proxy `https://127.0.0.1:8443/api`, dev `http://127.0.0.1:8000`); edge_proxy description maps `/api/*` to api `/`. |
| m5 transport/cookie | ADR-0011 adopted: TLS via edge proxy always (Compose), Secure `__Host-` cookie always; 06 §10.1 rewritten; dev mode loopback only. |
| m6 403 row | ADR-0009: "Role, CSRF, verdict channel or separation of duties". |
| m7 insert-only vs LlmCall | ADR-0002 and ADR-0014 reworded; LlmCall hash coverage defined in 02 §7a. |
| m8 telemetry term | ADR-0012 reworded (Breach.code metrics_unavailable -> reason_code telemetry_missing). |
| m9 API-6 numbers | API-6 rewritten: max_attempts 5, ~150 s backoff vs a 3600 s window. |
| m10 adapter fixtures | Both fixtures regenerated from `adapter_capabilities.json` (mvn.* ids, `-Dtest={test_selector}` and D1 flags, package command, namespace-scoped roots, `**/application*.properties`, 16384/5); test `test_adapter_matrix_matches_kernel_grammar_and_fixture`. |
| m11 generated docs | 02 §9 is generated from the schemas (nested $defs included) and checked by a test; 02 §8, 03 §9, ADR-0014 show the repository command and the real result; old harness numbers labelled superseded. |
| m12 legacy run mapping | gates_only -> `release_mode_disabled` (02 §7, 08 §5.7); 02 §7 states the reference importer covers only non-deployed rows and unverified auto_apply releases and quarantines the rest. |
| m13 namespace grammar | Slug reserved segments (`not` pattern: no `lab-`/`probe-` prefix, no `-deps` suffix) and ownership-by-labels statement in 03 §8.3 and ADR-0009. |
| m14 05 vs openapi | rejectCandidate events include `approval.binding_mismatch`; scripted drafting = every purpose except repair in 05 §1 and the upload description. |
| m15 deps-seed launcher | One launcher everywhere: host-only admin CLI `deps-seed` (ADR-0005, sandbox_profiles.json); v2 proposal job_kind `project.deps_seed`. |

### Defects critic

| Id | Done |
|---|---|
| I-01 D2 scope | Schema rule: admissible => >= 1 file, RelPath paths, change in {modify, add, delete} (ParsedFile.path stays raw so an inadmissible attempt is recorded verbatim; the RelPath requirement sits in the admissible rule). Admission hash formulas defined and recomputed (`derived_hashes`); reference check `admission_recomputed` (one violation per file, precedence in 02 §7a; inadmissible => only not_run GateResults). Negatives: admissible_modifies_pom, _adds_mvn_maven_config (reference check), _symlink, _rename, _absolute_path (schema); all in REQUIRED_NEGATIVES. |
| I-02 D1 evidence substitution | Reference check `gate_bindings` (DinGate pins = own latest candidate result; baseline comparison pins same-run baseline and copies equal it; V2 executed >= baseline; skipped_increase derived; V1 tests = plan; Run.baseline reproduces). V2-pass rule requires integer baseline_executed/skipped. Negatives E6, E7, E10, E11, E12, SG1, UNK2. |
| I-03 D3 basis | Reference check `decision_recomputes` (decide-v1 recomputation of every din-1 B3 decision; basis = derived facts; DinPatch/DinDiagnosis = pinned objects; manifest = RunContext; policy = RunContext.policy); D3a in `diagnosed_file_in_source_manifest`. Negatives E5, D3a, D3b. |
| I-04 D8 release | HealthWindow rule (passed => >= 1 check and observation); reference check `release_consistency` (digest equalities, complete window of ok observations of this release, window = RunContext, acting decision of the right kind, deploy_allowed). Fixture window 6 s / 3 s with 2 observations. Negatives D8a-D8e. |
| I-05 D7 binding | `build_input_sha256` formula defined (02 §7a, CandidateBuild description) and recomputed; recipe_sha256 required on kernel releases; `approval_binding` extended (diff, decision input, policy, run context, Run.requested_by SoD, expiry and auth freshness, approvable decision, single consuming release with the bound inputs). Negatives D7a-D7f. |
| I-06 D13 bundle | `contains` rule per config unit (with maxItems 11 forces each once); strict sort and probes hash checked in `derived_hashes`. Negative `d13_run_context_config_bundle_duplicate_unit_probes_missing`. |
| I-07 D6 fencing | GateRunner.container_name pattern tightened; reference check `lease_fencing` (namespace prefix, release job of own run, token <= lease and = cutover events, holder_kind, benchmark lease); EnvironmentLease.holder_kind; BenchmarkExecution environment_id/lease_token/released_at + schema rule; R1/R2 study guard. Negatives D6b, stale token, validate-job lease, holder mismatch, benchmark without lease. |
| I-08 D4 scan | ScanEvidence expected/scanned path-set hashes; V3-pass rule requires finding counts and path hashes; reference check `scan_consistency`. Negatives E3, E4, UNK1. |
| I-09 observations | ReadinessResult/ProbeResult rules; verdict ok requires expected digest; reference check `observation_consistency`. Negatives OBS1-OBS4 (OBS2 as a RunContext with telemetry_required). |
| I-10 D9 recovery | job_kind `release.reconcile`; J1e (reaper enqueues, `reconcile:<release_id>:<n>`, n <= 3); L20 guard names the new holder; L22.* (reaper, bound exhausted -> UNVERIFIED + quarantine); R25. Tests for every non-terminal Release and Run state. |
| I-11 D10 natural keys | Lifecycle snapshots carry wrapper field `snapshot_of` and stay out of the shared world (local checks only); reference check `natural_keys_unique` (all listed keys). Negatives: duplicate GateResult natural key, duplicate acting decision. |
| I-12 B3 unchanged | Normative B3 statement in 02 §7a, 07 §3.3 and PathPolicy.sensitive; DinConfig.sensitive_paths (literal list) with hash/label checks; decide-v1 recomputation. Negatives: glob-escalating decision, glob sensitive_paths under the decide-v1 label. |
| I-13 shadowing | BuildEvidence.class_namespace_ok / classes_outside_namespace; V0-pass rule; java-maven namespace-scoped roots rule; fixtures use `src/main/java/com/example/orders/**`. Negatives as named in the review. |
| I-14 fault identity | (a) ProtocolVersion.config_pins + check `protocol_config_pins`; (b) scripted ordinal rule + check `scripted_ordinals`; (c) scripted => empty explanation (schema). Negatives for each. |
| I-15 snapshot numbers | Metric rule (rate/probability in [0,1]); check `snapshot_metrics`. Negatives D11a-D11d. |
| I-16 | (a) GateResult V4 => not_run/gate_disabled; GatePlanItem V4 => disabled (negatives). (b) approve/reject accept only sessionCookie + csrfHeader (asserted in test_openapi_v1.py). |
| I-17 prose invariants | `tests/contracts/x_invariant_owners.json` maps all 101 x-invariants (63 reference checks, 11 DB constraints, 25 planned package checks, 2 contract tests); `test_every_x_invariant_is_owned` fails on unmapped or stale strings and requires a negative fixture for every reference-check owner; module docstring corrected. |

### Feasibility critic

| Id | Done / declined |
|---|---|
| B1 open high gaps | (a) Run.request (RunRequestRecord) + check `run_request_bound` + negative; (b) job_kind `project.check`, kind `OnboardingRequest` (+ fixture, negative), events project.*/environment.created/environment.release_mode_changed/policy.status_changed; (c) Slug `^[a-z][a-z0-9-]{1,18}[a-z0-9]$`; (d) ADR-KI-2 closed via M4. FI-1 now requires every "close before FI-1" register item closed. |
| B2 research collection | K-R7 decided (07 §13): gs-2 = how gates execute; study-runner mode; 08 splits M4a (P11 prerequisite) / M4b (product); 09 graph adds M4a -> P11, no P05/P08 -> P11. |
| B3 scope cut | MUST/SHOULD/DEFER table and rebalancing proposal in 09 §5.2a, sign-off rows in SIGNOFF.md. **Declined in part:** editing `docs/final_upgrade/STATUS.md` (outside P02's allowed files); recorded as XP-4 for the integration owner. |
| M1 closed version enums | GateSuite, CandidateSelection.rule, AdapterId are patterns; positive-grade rule accepts any numbered gate suite; LegacyOrigin accepts schema-3 values (approval_source stdin_noninteractive, evidence_schema_version 3); importer still quarantines schema 3. |
| M2 untested contract files | `test_profiles_policies_adapters_v1.py` (projections validate after substitution, isolation, forbidden args, policy ids, lab networks, adapter matrix, allowlist) and `test_architecture_docs_v1.py` (links, Mermaid, stale ids, generated index, counts, RBAC, README). |
| M3 report and sign-off | `SIGNOFF.md` created (15 ADRs, FI-1..FI-7, scope decisions). **Declined in part:** the P02 section of `docs/final_upgrade/reports/PHASE_01_REPORT.md` is outside P02's allowed files; this README carries the acceptance evidence and XP-4 hands the copy to the integration owner. |
| M4 release worker / canary | Release job kinds run inside the worker (ai_worker), logical owner release_worker and lease fencing kept; 01/03/06/ADR-0001/0002/0003/0006/0011/0012/network_policies updated. Canary kept as states but blocked in v1 by the Environment rule (negative `d08_environment_compose_canary_in_v1`); ADR-0008 marks canary as v2. |
| M5 legacy import | 08: file-level archive import is the v1 plan (V-09, V-10, V-14); kernel-object import is a stretch goal; `import_legacy_rows` labelled as its specification. |
| M6 benchmark staging | job_kind `benchmark.stage`, holder_kind, BenchmarkExecution lease fields + rule + negative, env_kind `benchmark` (never released); evaluator as socket holder only in its own Compose profile (01 TB9, 06 N-17/RR-06, ADR-0006). |
| M7 auth surface | openapi: login (only unauthenticated POST, test exception documented), logout, reauth, createUser, setUserRoles, disableUser; events auth.*; oidcBearer removed (Authn.method oidc reserved for v2); TLS rule harmonised with m5. |
| M8 inconsistencies / register | Paths fixed (C7), ids renamed (C6), `KERNEL_ISSUES.md` with severity, blocks, must-close-before-FI-1, decision and decided-by columns. |
| m1 PROPOSED hard-coded | Tests accept PROPOSED or FROZEN and require one consistent marker (`test_all_contract_files_share_one_status`, `test_contract_files_share_the_bundle_status`). |
| m2 shared helpers | **Declined:** `pipeline/kernel/canonical.py` / `contracts.py` are outside P02's allowed files (09 assigns canonical.py to P04). Recorded as XP-3. |
| m3 TestId | Pattern `^[A-Za-z0-9_][^\s]{0,299}$`; negative `d01_run_context_option_like_test_id`. |
| m4 RQ3 admission | 07 RQ3-S adds stage A0 admission with its wall time; ADR-0008 restricts health-window catches to non-study demonstrations. |
| m5 protocol freeze | 09 graph/phase table: P09 by a dated cutoff (proposed Nov 28), else protocol-v2 freezes with V4/B5 excluded. |
| m6 test package name | **Declined:** deleting `tests/contracts/__init__.py` is forbidden for this task (no deletions). Recorded as XP-2 for the owner. |
| m7 P01 coupling | Schema-2 row shape snapshotted from `git show dc56b50:pipeline/record.py` into `contracts/v1/fixtures/legacy/evidence_row_v2.schema.json`; decide-v1 snapshotted verbatim into `tests/contracts/reference_decide_v1.py` (hash-pinned). This was necessary: the working-tree `pipeline/decide.py` now reports `decide-v2` (XP-1). |
| m8 report forgery | 06 §1 v1 assumption (candidates non-adversarial for evidence integrity); `TestEvidence.runner_summary` required on V1/V2 pass and cross-checked in `test_counts`; negative `d01_gate_result_v2_pass_reactor_summary_disagrees`; 01 open question 10 settled. |
| m9 memory budget | ADR-0006 table of memory limits per service/profile, `max_concurrent_validations = 1` below 8 GB, minimum `.wslconfig`. |

### Author-reported kernel issues

The 01 author list (now ADR-KI-1..6), the sibling lists of 04 and 05 (now ADP-nn / API-n), K-R1..K-R12, SEC-KI-1..5, the P01 schema-3 note, the RuntimeArtifactRef/legacy-store note, the legacy patch_key note, the new-findings note and the LlmCall hash note are all triaged in [KERNEL_ISSUES.md](KERNEL_ISSUES.md) (status and decision per id). Notable: ADR-KI-2, ADR-KI-6, API-1/2/3/8/9/12/13, ADP-02/05/08/11/12, SEC-KI-2, K-R1, K-R7 closed or decided; patch_candidate apply_check is no longer forced for inadmissible candidates (new rule "non-legacy admissible => apply_check computed"); legacy artifact bytes live in the evaluator store as `legacy_source` (permanent); the legacy patch_key surrogate and LlmCall hash coverage are defined in 02 §7a.
