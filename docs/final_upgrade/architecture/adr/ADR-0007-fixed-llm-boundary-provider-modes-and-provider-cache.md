# ADR-0007: Fixed LLM boundary, provider modes and a tenant-scoped, versioned provider cache that is never a label store

| Field | Value |
|---|---|
| Status | Proposed — pending integration sign-off |
| Date | 2026-11-19 |
| Package | P02 |
| Deciders | Integration owner and team. **Not signed.** Drafted by an AI agent. |
| Implementation | Partly **EXISTS** (modes, bounded retries, versioned cache key in `pipeline/providers.py` at `dc56b50`; write-once cache versions and prompt scrubbing in P01's uncommitted working tree). Ledger, scoping and runtime-mode changes are **PROPOSED**. Owner package: P07 (provider, cache, context builder). P04 handles the legacy cache import, P06 the egress allowlist. |
| Defects addressed | D13 (prompts and provider are config units), D14 |
| Kernel references | `diagnosis.schema.json` (`Diagnosis`, `LlmCall`); `common.schema.json` (`ProviderMode`, `DiagMode`, `PatchMode`, `DiagProducerKind`, `PatchProducerKind`, `LocalisationSource`); `project_spec.schema.json#/$defs/LlmPolicy`; `run_context.schema.json#/$defs/ProviderConfig`; [03 §8.7](../03_state_machines.md) |
| Wraps | `pipeline/providers.py` at `dc56b50`: `Provider` protocol (line 126), `get_provider()` (135), `RuleProvider` (405), `ScriptedProvider` (470), `LLMProvider` (629); `cache/` |

## Context

What exists at the committed base `dc56b50` (`pipeline/providers.py`):

- **Modes.** Four provider modes: `rule` (diagnose only), `scripted` (draft only, reads `faults/<id>/candidates/*.diff`), `replay` and `live`.
- **Live calls.** `live` calls an OpenAI-compatible `/chat/completions` endpoint configured by `LLM_BASE_URL`, `LLM_MODEL` and `LLM_API_KEY`.
- **Retries.** At most 2 after the first attempt (`MAX_RETRIES = 2`, line 65).
- **Cache.**
  - Responses are cached in the repository's `cache/` directory.
  - The key is `sha256(CACHE_KEY_VERSION, provider, model, prompt, temperature, sample index)`, with `CACHE_KEY_VERSION = 2` (line 68).
  - Replay of a missing entry is an error; a version mismatch is reported as such.
- **Path refusal.** `FORBIDDEN_PARTS` (line 67) refuses `hidden_tests` / `labels.json` paths, and `fault_id` is stripped before any prompt is built.

P01's **uncommitted** working tree (2026-11-19) adds:
- write-once cache entries with timestamped sibling versions;
- `EmptyResponse` handling;
- `scrub_text()` / `scrub_causes()`, which remove fault ids and oracle words from the draft prompt (`PATCH_PROMPT_VERSION = 2`);
- `CANDIDATE_ID_VERSION = 2`.

This ADR assumes those additions only once P01 is reviewed and merged.

Integrity gaps:

- **D14.** `RuleProvider.diagnose()` falls back to the fault's `diagnosed_file` from `faults/<id>/fault.json` when there is no stack trace (`oracle_localisation=True`, line 417 at `dc56b50`). The incident dict carries `fault_id` (`pipeline/detector.py:226`), which providers must strip.
- **Global cache.** The cache is not scoped to a project or tenant, and it lives in the source tree.
- **No ledger.** There is no durable ledger of attempts, so a crash mid-call loses the accounting. A replayed answer could be mistaken for a fresh live sample.

The research question requires a **fixed** pipeline: a model in `diagnose()` and `draft_patches()` only, with bounded, logged retries, no tools and no agent loop.

## Decision

1. **Exactly two model stages.**
   - `LlmCall.stage` is `diagnose` or `draft`.
   - Model egress is allowed only in jobs `run.diagnose` and `run.draft` (`Job.model_egress`; the schema forbids it elsewhere).
   - No tool definitions are sent (`LlmCall.tools_offered = false`, `LlmPolicy.tool_calls = false`). There is no agent loop and no model-driven repair loop.
   - Model output is parsed as bounded data (a JSON schema for the diagnosis, unified-diff text for patches) and never executed or rendered as HTML.
   - The deterministic normalizer (`normalize_diff`, `NORMALIZER_VERSION = 3`) stays. It never calls the model.
2. **Bounded, durable attempt accounting (R-G2).**
   - Each attempt inserts an `LlmCall` intent row **before** sending, with `outcome = lost_in_flight`. The issuing worker then updates it exactly once.
   - `attempt_no <= max_retries + 1 <= 3` per `(run, stage, sample_index)`, counted **across job retries**.
   - Live rows per run `<= max_calls_per_run <= 18`. Exceeding the budget fails the stage with `budget_exhausted`.
   - A crash leaves `lost_in_flight`, which still counts as an attempt.
3. **Modes stay as they are, with separate recording.**

   | Recorded field | Values |
   |---|---|
   | `ProviderMode` | `live`, `replay`, `scripted`, `rule` |
   | `diag_mode` (`DiagMode`) | `rule`, `replay`, `live` |
   | `patch_mode` (`PatchMode`) | `scripted`, `replay`, `live` |
   | cohort-v2 `producer_kind` | `llm_live`, `llm_replay`, `rule_engine`, `scripted_fixture` |

   - Scripted and rule results are never reported as LLM results.
   - Replay results are never pooled with live results (cohort-v2).
4. **Runtime rule mode never uses oracle localisation (D14).**
   - Without an application stack frame, the rule engine returns `Diagnosis.status = unknown` with no `diagnosed_file`. Under B3 this can at best ESCALATE (`no_diagnosed_file`).
   - `localisation_source = oracle_legacy` is allowed only on legacy imports; the kernel schema enforces this.
   - This is a deliberate behaviour change from the pilot. Rule-mode kernel runs are a new condition.
5. **Scripted candidates at runtime.**
   - Scripted candidates come only from fixtures that the benchmark harness stages (evaluator plane, `FixtureRecord`). The run sees them by content hash (`ProviderConfig.scripted_candidate_refs`).
   - The runtime never reads `faults/<id>/candidates/` and never sees a candidate kind.
6. **Prompt construction and leak check.**
   - Request bytes contain only allowlisted `IncidentSymptom` fields, manifest production sources and, for `draft`, the `Diagnosis` causes.
   - They never contain ids, legacy objects or evaluator data.
   - Before sending, `prompt_leak_check` must pass: a scan of the exact request bytes for fault ids, `hidden_test`, `labels.json` and oracle markers. A hit blocks the send.
   - Prompts are a hashed config unit (`prompts`) in `RunContext` and stored `raw_restricted`.

### Provider cache (PROPOSED; implementation owned by P07)

| Aspect | Decision |
|---|---|
| Purpose | Reproducible replay and cost control. **Never** a source of labels, correctness verdicts, oracle results or "fresh" study attempts. |
| Scope | Lookup key = `(tenant_id, project_id, cache_key_version, cache_key)`. `cache_key` keeps today's content address (provider, model, exact request bytes, temperature, sample index); tenant and project scope come from the index columns. A lookup never crosses tenant or project, even when the request bytes are identical. |
| Storage | Response bytes are immutable artifacts in the runtime store (role `raw_model_output`, `raw_restricted`). A runtime-schema index table (PROPOSED `provider_cache_entries`: `tenant_id`, `project_id`, `cache_key_version`, `cache_key`, `response_sha256`, `origin_llm_call_id`, `model`, `endpoint_host`, `created_at`) is insert-only. A different response for an existing key becomes a new version row; the original is kept and replay uses the original, as P01's working tree already does for files. |
| Versioning | `cache_key_version` bumps whenever key material changes. Replay under a different version reports `version mismatch`, never a silent miss. It is pinned in `ProviderConfig.cache_key_version`. |
| Replay semantics | Mode `replay` never touches the network. A miss is an error, never a fallback live call. Each replay attempt is an `LlmCall` with `mode = replay`, `counts_as_live_attempt = false`, linked by `replay_of_call_id` or `replay_of_cache_entry_sha256`. |
| Live semantics | Mode `live` always calls the model. It writes to the cache and never answers from it. |
| Not a label store | The index has no column for labels, correctness, candidate kind, fault id or oracle output. The evaluator never writes to it. The kernel ban-list test covers the table. Studies count replay as cohort `llm_replay`. |
| Legacy cache | The existing `cache/` files are imported read-only into the single lab tenant's order-service project scope as legacy entries, so pilot runs can be replayed. The files are not modified (ADR-0015). |
| Retention | Follows the runs that reference an entry (`operational` / `study`). An admin may invalidate entries for cost reasons; invalidation writes an Event and never deletes entries referenced by a sealed snapshot. |

### Credentials and egress

- Provider keys exist only in the `worker` environment (environment variable or Compose secret file). They are never stored in the DB, logs, artifacts or `RunContext`; only `endpoint_host` is recorded.
- The HTTP client refuses any host other than `ProjectSpec.llm.endpoint_host` (in-app egress allowlist, ADR-0006).

## Alternatives considered

| Option | Pros | Cons | Verdict |
|---|---|---|---|
| Agentic loop with tools (code search, run tests, iterate) | Likely higher repair rates | Breaks the fixed boundary that the research question depends on; unbounded cost; prompt-injection surface | Rejected |
| LLM-as-judge for correctness or risk | Cheap labels | Not independent (ESEM 2026 reliability concerns, 00_READ_FIRST); P12 requires human adjudication | Rejected |
| Global shared cache (status quo) | Simple | Cross-project and cross-tenant answer reuse; provenance confusion; cache inside the source tree | Rejected |
| No cache | No reuse risk | Loses replayability of pilot runs and cost control | Rejected |
| Semantic / fuzzy cache | Higher hit rate | Returns answers to different prompts, which breaks provenance | Rejected |
| LLM proxy service (e.g. LiteLLM) | Unified provider API | One more service and credential holder; no measured need | Deferred |
| **Fixed two-stage boundary, ledgered attempts, scoped write-once cache** | Auditable budget; D14 closed; cohorts separable | Rule mode yields more `unknown` diagnoses | **Chosen** |

## Consequences

**Positive**
- Every model attempt, including crashed ones, is countable. RQ data can separate live, replay, rule and scripted results exactly.

**Negative**
- Rule-mode runs on stack-trace-free incidents (like the pilot's F04/F06) no longer get oracle help. They escalate or produce no patch target. This must be labelled as a new condition in studies.
- The import of legacy `cache/` needs care with key versions 1 and 2.

**Residual risk**
- Prompt injection through repository code or logs can still steer the model's text. It cannot call tools or run anything, and every output still passes admission, gates and the deterministic policy (ADR-0004, ADR-0005).

## AGENTS.md impact (needs owner approval)

*LLM boundary* is unchanged in substance. Add: "runtime rule mode never reads `fault.json`; scripted candidates reach runs only as evaluator-staged fixtures by hash; the provider cache is scoped per tenant and project".

## Verification (planned; not executed)

| Check | Owner |
|---|---|
| Replay with no network: every replay `LlmCall` links to its origin; a miss is an error | P07 |
| Budget: kill a worker mid-call; the retry continues `attempt_no`; total live rows <= `max_calls_per_run` | P05/P07 |
| A prompt containing `F06` or `hidden_tests` is blocked before sending | P07 |
| A cache lookup from project B cannot see project A's entry | P07 |
| Runtime rule mode on an incident without a stack trace gives `status unknown`, `diagnosed_file null` | P07 |
