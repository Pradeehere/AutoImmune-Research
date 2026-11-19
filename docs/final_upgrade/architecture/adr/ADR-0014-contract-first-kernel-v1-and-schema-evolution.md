# ADR-0014: Contract-first kernel-v1 (JSON Schema 2020-12) as the normative interface, with explicit schema evolution

| Field | Value |
|---|---|
| Status | Proposed — pending integration sign-off |
| Date | 2026-11-19 |
| Package | P02 |
| Deciders | Integration owner. **Not signed.** Drafted by an AI agent. |
| Implementation | The schema bundle EXISTS as untracked files: `contracts/v1/*.schema.json` (15 files) and `contracts/v1/state_machines.json`. Contract tests in the repository, the OpenAPI document and generated models are **PROPOSED**. Owner: integration owner (contracts); P04/P16 consume them. |
| Defects addressed | D10, D11, D13, D14 (closed objects, ban-list); every D1–D14 rule that the schemas enforce ([02 §5](../02_domain_model.md)) |
| Kernel references | [02 §1 conventions, §8 validation](../02_domain_model.md); [03 §9](../03_state_machines.md) |
| Wraps | Inline schemas: `pipeline/record.py` `EVIDENCE_SCHEMA` (line 44, `SCHEMA_VERSION = 2`), `pipeline/providers.py` `DIAGNOSIS_SCHEMA` / `PATCHES_SCHEMA` (lines 500/521); all lines at `dc56b50` |

## Context

Today each module defines its own JSON shape inline:

- the evidence row schema in `record.py`, version 2 (version 1 rows have no `schema_version`);
- provider response schemas in `providers.py`;
- ad-hoc dicts for `gates.json`, `decision.json`, `deploy.json`, `approval.json`.

P01 may add evidence schema 3. Downstream packages work in parallel on separate branches and need one frozen set of names: P03 adapters, P04 DB, P05 jobs, P08 release, P13–P15 analyses, P16 API, P17 UI. The kernel bundle in `contracts/v1/` defines:

- 34 kinds, addressable through `x-kinds` (OnboardingRequest added by the integration review);
- 4 state machines.

The scratch-harness figure reported earlier (562 checks, 43 valid / 113 invalid fixtures) is superseded on 2026-11-19: the checks are repository tests now. `pytest tests/contracts -q` runs over 76 valid and 235 invalid synthetic fixtures and reports 1175 passed, exit 0 ([02 §8](../02_domain_model.md)).

## Decision

1. **Normative source.**
   - `contracts/v1/*.schema.json` (JSON Schema Draft 2020-12) and `contracts/v1/state_machines.json` are **the** interface.
   - `02_domain_model.md` and `03_state_machines.md` are companions; 02 section 9 (every schema rule and invariant, nested `$defs` included) is generated from the schemas and kept current by `tests/contracts/test_architecture_docs_v1.py`.
   - Where prose and schema disagree, the schema wins, and the disagreement is a bug to report.
2. **Shape rules (kernel conventions).**
   - Every kind and named sub-object is closed (`additionalProperties: false`).
   - Every listed field is present: "optional" means nullable, never absent. Unknown values are `null`, never 0.
   - Ids are UUIDv7 (runtime and synthetic) or UUIDv5 (legacy).
   - Timestamps are UTC RFC 3339 with milliseconds and `Z`.
   - Insert-only kinds (as marked in 02 §2) carry `content_sha256` computed with canonical JSON v1, in Python only; `LlmCall` is "intent + one completion update" and its hash covers the completed row (m7).
   - The only open schema is the `Envelope` mixin.
3. **Validation at every boundary.**
   - Python validates every write with `jsonschema` plus `referencing`, using a local registry built from `contracts/v1` (no network fetches), as `record.validate_row()` does today.
   - The API validates request and response bodies against the same schemas in contract tests.
   - The evaluator validates snapshots before sealing.
4. **API and generated code.**
   - The OpenAPI document **references** the kernel component schemas rather than restating them. It is the sibling P02 draft [`contracts/v1/openapi.yaml`](../../../../contracts/v1/openapi.yaml): OpenAPI 3.1 with `jsonSchemaDialect` Draft 2020-12, PROPOSED. [02 §7a](../02_domain_model.md) had planned the name `contracts/v1/openapi.yaml`; the draft that now exists is the one to sign off.
   - FastAPI/Pydantic models are convenience types. A drift test round-trips every kernel fixture (positive and negative) through them, and checks that the served OpenAPI components equal the kernel schemas.
   - TypeScript types for P17 are generated from the same schemas (generator choice owned by P17).
5. **Schema evolution.**
   - `schema_version` is a per-kind integer.
   - **Any** change to a closed enum or a field is a new version in a new bundle (`contracts/v2/`). **Version labels are data, not schema (M1):** `GateSuite` (`^gs-(legacy-1|[1-9][0-9]*)$`), `CandidateSelection.rule` (`select-v<N>[.<M>]`), `AdapterId` (`^[a-z][a-z0-9-]{2,30}$`, must name a registered TargetAdapterManifest row) are patterns, so a new gate suite, selection rule (B5's select-v2) or adapter (e.g. a benchmark-only `java-defects4j`) is a new label, not a v2 bundle. "Never pooled across labels" and "B0-B3 frozen" stay code-checked invariants (offline evaluator; `tests/contracts/reference_decide_v1.py` pins decide-v1).
   - Stored rows are never rewritten.
   - Readers declare the explicit list of versions they accept and refuse others with an error naming the version.
   - Writers emit exactly one version.
   - A migration between versions is an explicit, tested mapping. The legacy evidence mapping in [02 §7](../02_domain_model.md) is the model.
6. **Legacy formats are import formats only.**
   - Evidence rows of schema 1 and 2, and `runs/*` JSON, are read by the importer (P04) and never produced by kernel code.
   - P01 schema-3 rows are quarantined by the importer until the mapping in 02 §7 covers them; `LegacyOrigin.evidence_schema_version` and `approval_source` already accept the schema-3 values so quarantine records can name them (M1, K-R12).
7. **Fixtures.**
   - Synthetic contract fixtures carry `origin = synthetic_fixture` and `created_by = test:*`.
   - They are used only in tests and throwaway databases, never in datasets, snapshots or the UI release build.
   - Each negative fixture names the defect or graft it guards (D1–D14, S-G*, R-G*).
8. **Change control.**
   - The integration owner owns `contracts/`.
   - Packages propose changes through the consolidated register [KERNEL_ISSUES.md](../KERNEL_ISSUES.md); they do not edit kernel files.
   - A freeze is anchored to a commit hash recorded in `docs/final_upgrade/STATUS.md`.

## Alternatives considered

| Option | Pros | Cons | Verdict |
|---|---|---|---|
| Pydantic-first (Python models are the source; export JSON Schema) | Less duplication in Python | Ties the contract to one language and library version; weaker conditional rules; UI and evaluator depend on Python output | Rejected |
| Protobuf / Avro | Compact, codegen | Binary; poor fit for if/then rules and JSON artifacts; extra toolchain | Rejected |
| OpenAPI-only contract | Natural for REST | Does not cover events, state machines, evaluator kinds or stored artifacts | Rejected (OpenAPI references the kernel) |
| Open objects with extension fields | Flexible | Lets `fault_id`, labels or hints leak into runtime payloads (D14) | Rejected |
| **Closed JSON Schema 2020-12 bundle, versioned per kind, validated everywhere** | One source for Python, API, UI and evaluator; leak-resistant; testable | Every change costs a version bump and review | **Chosen** |

## Consequences

**Positive**
- Parallel packages integrate against fixed names.
- An unknown or banned field fails validation instead of silently flowing into prompts or decisions.

**Negative**
- Small changes (a new enum value) need a v2 bundle and owner review. Packages must batch their kernel requests.
- The bundle is currently **untracked in git** (`git status` shows `?? contracts/`). Until it is committed and the commit is recorded, "frozen" has no immutable anchor (reported as a kernel issue).

## Verification (planned; partly executed by the kernel author, not by this ADR)

| Check | Owner | State |
|---|---|---|
| Meta-schema validity, `$ref` resolution, closed objects, ban-list, fixtures, reference checks, x-invariant ownership | `tests/contracts/` (repository) | Executed 2026-11-19: 1175 passed, exit 0 |
| Repository contract suite `tests/contracts/` (test_contracts_v1, test_openapi_v1, test_profiles_policies_adapters_v1, test_architecture_docs_v1) | integration owner | files present (untracked), results not checked here |
| OpenAPI drift test against FastAPI models | P16 | not started |
