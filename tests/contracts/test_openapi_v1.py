"""Contract tests for the PROPOSED control-plane API (P02 api task).

Checks contracts/v1/openapi.yaml and contracts/v1/event_catalog.json against the frozen kernel
(contracts/v1/*.schema.json, contracts/v1/state_machines.json). Nothing here starts a server: the API is
not implemented yet (P16). No new dependencies: PyYAML, jsonschema (Draft 2020-12) and referencing only;
no network access (all $refs resolve from the local contracts/v1 directory).
"""
from __future__ import annotations

import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote

import pytest
import yaml
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

REPO = Path(__file__).resolve().parents[2]
KERNEL = REPO / "contracts" / "v1"
OPENAPI_FILE = "openapi.yaml"
CATALOG_FILE = "event_catalog.json"
BASE_URI = "https://autoimmune.local/contracts/v1/"
OPENAPI_URI = BASE_URI + OPENAPI_FILE

HTTP_METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")
MUTATING = ("post", "put", "patch", "delete")
PUBLIC_OPERATIONS = {
    "getLiveness", "getReadiness", "getVersion", "listPublicResearchSnapshots", "getPublicResearchSnapshot",
}
VERDICT_OPERATIONS = {"approveCandidate", "rejectCandidate"}
# M7: the single unauthenticated POST (login has no session yet); rate-limited and audited (auth.login_*).
AUTH_ENTRY_OPERATIONS = {"login"}
# Request inputs that would let a caller run commands, steer the build, assert results or leak benchmark
# identity (D2, D3, D5, D14). Kernel sub-schemas have their own ban-list contract test; this covers the
# API-defined DTOs and parameters.
FORBIDDEN_INPUT_NAMES = {
    "cmd", "shell", "script", "argv", "args", "exec", "entrypoint", "dockerfile", "build_args", "image",
    "host_path", "mount", "env_vars", "fault", "fault_id", "candidate_kind", "oracle", "oracle_localisation",
    "hidden_tests", "expected_symptom", "labels", "label_set", "tier", "risk", "risk_score", "decision",
    "gate_status", "status_override", "reviewer", "approved_by", "auth_time", "created_at", "id",
}
# Request DTO properties that are legitimate although they sound close to the ban list.
ALLOWED_INPUT_NAMES = {"commands"}  # ProjectSpecDraft.commands = kernel CommandBinding (adapter command ids only)


# --------------------------------------------------------------------------- loading helpers

class _UniqueKeyLoader(yaml.SafeLoader):
    """SafeLoader that fails on duplicate mapping keys (PyYAML silently keeps the last one)."""


def _construct_unique_mapping(loader, node, deep=False):
    mapping = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=True)
        if key in mapping:
            raise yaml.constructor.ConstructorError(None, None, f"duplicate key {key!r}", key_node.start_mark)
        mapping[key] = loader.construct_object(value_node, deep=True)
    return mapping


_UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_unique_mapping)


@lru_cache(maxsize=None)
def openapi() -> dict:
    return yaml.load((KERNEL / OPENAPI_FILE).read_text(encoding="utf-8"), Loader=_UniqueKeyLoader)


@lru_cache(maxsize=None)
def kernel_doc(name: str) -> dict:
    return json.loads((KERNEL / name).read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def kernel_schema_files() -> tuple[str, ...]:
    return tuple(sorted(p.name for p in KERNEL.glob("*.schema.json")))


@lru_cache(maxsize=None)
def state_machines() -> dict:
    return kernel_doc("state_machines.json")


@lru_cache(maxsize=None)
def catalog() -> dict:
    return kernel_doc(CATALOG_FILE)


@lru_cache(maxsize=None)
def event_types() -> tuple[str, ...]:
    return tuple(kernel_doc("event.schema.json")["properties"]["event_type"]["enum"])


@lru_cache(maxsize=None)
def transitions() -> dict:
    out = {}
    for name, machine in state_machines()["machines"].items():
        for t in machine.get("creation", []) + machine["transitions"]:
            out[t["id"]] = dict(t, machine=name)
    return out


@lru_cache(maxsize=None)
def registry() -> Registry:
    resources = []
    for name in kernel_schema_files():
        doc = kernel_doc(name)
        assert doc["$id"] == BASE_URI + name, f"{name}: unexpected $id {doc['$id']}"
        resources.append((doc["$id"], Resource.from_contents(doc)))
    resources.append((OPENAPI_URI, Resource(contents=openapi(), specification=DRAFT202012)))
    return Registry().with_resources(resources)


def doc_for(file_name: str):
    return openapi() if file_name == OPENAPI_FILE else kernel_doc(file_name)


def escape(segment: str) -> str:
    return str(segment).replace("~", "~0").replace("/", "~1")


def resolve_pointer(doc, pointer: str):
    if pointer in ("", "/"):
        return doc
    node = doc
    for raw in unquote(pointer).lstrip("/").split("/"):
        seg = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(node, list):
            node = node[int(seg)]
        else:
            node = node[seg]
    return node


def split_ref(ref: str, base_file: str) -> tuple[str, str]:
    """Return (file name inside contracts/v1, JSON pointer) for a $ref written in base_file."""
    assert "://" not in ref, f"absolute/remote $ref not allowed: {ref}"
    file_part, _, fragment = ref.partition("#")
    target = file_part or base_file
    assert "/" not in target and "\\" not in target, f"$ref leaves contracts/v1: {ref}"
    return target, fragment


def resolve_ref(ref: str, base_file: str):
    target, fragment = split_ref(ref, base_file)
    assert (KERNEL / target).is_file(), f"$ref to missing file {target} (from {base_file}: {ref})"
    return target, resolve_pointer(doc_for(target), fragment)


def walk(node, pointer=""):
    yield pointer, node
    if isinstance(node, dict):
        for k, v in node.items():
            yield from walk(v, f"{pointer}/{escape(k)}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from walk(v, f"{pointer}/{i}")


def local(node):
    """Follow local '#/components/...' $refs of the OpenAPI document (parameters, responses, schemas)."""
    seen = 0
    while isinstance(node, dict) and "$ref" in node and node["$ref"].startswith("#/"):
        node = resolve_pointer(openapi(), node["$ref"][1:])
        seen += 1
        assert seen < 20, "local $ref cycle"
    return node


def operations():
    for path, item in openapi()["paths"].items():
        for method in HTTP_METHODS:
            if method in item:
                yield path, method, item[method], item


def effective_security(op):
    return op["security"] if "security" in op else openapi().get("security", [])


def op_parameters(op, item):
    params = [local(p) for p in item.get("parameters", [])] + [local(p) for p in op.get("parameters", [])]
    return params


def validator_at(pointer: str) -> Draft202012Validator:
    return Draft202012Validator({"$ref": f"{OPENAPI_URI}#{pointer}"}, registry=registry(),
                                format_checker=Draft202012Validator.FORMAT_CHECKER)


def canonical_sha256(obj: dict) -> str:
    body = {k: v for k, v in obj.items() if k != "content_sha256"}
    text = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def collect_examples():
    """(schema pointer, example value, where) for every example in the document."""
    found = []
    for ptr, node in walk(openapi()):
        if not isinstance(node, dict) or not isinstance(node.get("schema"), dict):
            continue  # media type, parameter and header objects carry 'schema'
        if "example" in node:
            found.append((f"{ptr}/schema", node["example"], f"{ptr}/example"))
        for name, ex in (node.get("examples") or {}).items():
            ex = local(ex)
            assert "value" in ex, f"{ptr}/examples/{name}: externalValue/empty examples are not allowed"
            found.append((f"{ptr}/schema", ex["value"], f"{ptr}/examples/{escape(name)}"))
    for name, schema in openapi()["components"]["schemas"].items():
        for i, value in enumerate(schema.get("examples", []) if isinstance(schema, dict) else []):
            found.append((f"/components/schemas/{escape(name)}", value, f"/components/schemas/{name}/examples/{i}"))
    return found


# --------------------------------------------------------------------------- document shape

def test_yaml_parses_without_duplicate_keys_and_is_json_compatible():
    doc = openapi()
    assert isinstance(doc, dict) and doc["paths"]
    # Unquoted timestamps/dates would become datetime objects; integer response codes would not be strings.
    json.dumps(doc, allow_nan=False)
    for _, _, op, _ in operations():
        assert all(isinstance(code, str) for code in op["responses"]), op["operationId"]


def test_openapi_version_is_3_1_and_dialect_is_2020_12():
    doc = openapi()
    assert re.fullmatch(r"3\.1\.\d+", str(doc["openapi"])), doc["openapi"]
    assert doc["jsonSchemaDialect"] == "https://json-schema.org/draft/2020-12/schema"
    assert doc["info"]["x-autoimmune-status"] == "PROPOSED"
    assert doc["info"]["x-autoimmune-contract-bundle"] == "kernel-v1"


def test_operation_ids_present_and_unique():
    ids = [op.get("operationId") for _, _, op, _ in operations()]
    assert all(ids), "every operation needs an operationId"
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    assert not dupes, f"duplicate operationIds: {dupes}"
    assert all(re.fullmatch(r"[a-z][A-Za-z0-9]+", i) for i in ids)


def test_no_put_patch_delete_in_v1():
    # State changes go through state-machine commands (POST); immutable kinds are never updated or deleted.
    bad = [(p, m) for p, m, _, _ in operations() if m in ("put", "patch", "delete")]
    assert not bad, bad


# --------------------------------------------------------------------------- $ref resolution

def test_every_ref_resolves_locally_and_into_kernel_files():
    pending = [OPENAPI_FILE]
    checked_files, n_refs = set(), 0
    while pending:
        current = pending.pop()
        if current in checked_files:
            continue
        checked_files.add(current)
        for ptr, node in walk(doc_for(current)):
            if isinstance(node, dict) and isinstance(node.get("$ref"), str):
                n_refs += 1
                target, _ = resolve_ref(node["$ref"], current)  # raises KeyError/IndexError if unresolved
                if target not in checked_files:
                    pending.append(target)
    assert n_refs > 100, f"suspiciously few $refs checked: {n_refs}"
    used_kernel = checked_files - {OPENAPI_FILE}
    # The contract must reuse the kernel schemas, not restate them.
    for required in ("run_context.schema.json", "gate_result.schema.json", "decision.schema.json",
                     "approval.schema.json", "release.schema.json", "observation.schema.json",
                     "incident.schema.json", "job.schema.json", "event.schema.json",
                     "research_snapshot.schema.json", "project_spec.schema.json", "patch_candidate.schema.json",
                     "diagnosis.schema.json", "target_adapter.schema.json", "common.schema.json"):
        assert required in used_kernel, f"{required} is not referenced"


def test_schema_refs_resolve_with_jsonschema_registry():
    # Same resolution path the example validation uses (referencing + local registry, no network).
    resolver = registry().resolver()
    for name in openapi()["components"]["schemas"]:
        resolver.lookup(f"{OPENAPI_URI}#/components/schemas/{escape(name)}")
    for _, node in walk(openapi()):
        if isinstance(node, dict) and isinstance(node.get("$ref"), str) and not node["$ref"].startswith("#"):
            resolver.lookup(BASE_URI + node["$ref"])


# --------------------------------------------------------------------------- parameters, security, idempotency

def test_path_parameters_are_declared():
    for path, method, op, item in operations():
        declared = {p["name"] for p in op_parameters(op, item) if p["in"] == "path"}
        templated = set(re.findall(r"{([^}]+)}", path))
        assert declared == templated, f"{method.upper()} {path}: path params {declared} != {templated}"
        for p in op_parameters(op, item):
            if p["in"] == "path":
                assert p.get("required") is True, f"{path}: path param {p['name']} must be required"


def test_mutating_operations_require_idempotency_key_and_security():
    mutating = [(p, m, op, item) for p, m, op, item in operations() if m in MUTATING]
    assert len(mutating) >= 10
    for path, method, op, item in mutating:
        name = op["operationId"]
        keys = [p for p in op_parameters(op, item) if p["in"] == "header" and p["name"] == "Idempotency-Key"]
        assert len(keys) == 1 and keys[0].get("required") is True, f"{name}: Idempotency-Key header required"
        sec = effective_security(op)
        if name in AUTH_ENTRY_OPERATIONS:
            assert sec == [] and "429" in op["responses"] and op["x-autoimmune-events"], name
            assert "requestBody" in op and op["requestBody"].get("required") is True, name
            continue
        assert sec, f"{name}: mutating operation without security"
        for alternative in sec:
            assert alternative, f"{name}: anonymous security alternative {{}} on a mutating operation"
            if "sessionCookie" in alternative:
                assert "csrfHeader" in alternative, f"{name}: cookie mutations need the CSRF header"
        assert "requestBody" in op and op["requestBody"].get("required") is True, f"{name}: explicit body"
        assert any(code in op["responses"] for code in ("400", "422")), f"{name}: no validation error response"


def test_verdicts_only_through_interactive_human_channels():
    verdicts = {op["operationId"]: op for _, _, op, _ in operations() if op.get("x-autoimmune-verdict")}
    assert set(verdicts) == VERDICT_OPERATIONS
    for name, op in verdicts.items():
        schemes = {s for alternative in effective_security(op) for s in alternative}
        assert "serviceToken" not in schemes, f"{name}: service tokens are not a verdict channel (S-G12)"
        # I-16b: v1 verdicts only through the browser session with CSRF (channel web_ui); no bearer of any kind,
        # so a script holding a token can never echo the binding hash and approve (P00 D7 piped-stdin class)
        assert effective_security(op) == [{"sessionCookie": [], "csrfHeader": []}], name
        assert op["x-autoimmune-roles"] == ["reviewer"]
        body = local(op["requestBody"]["content"]["application/json"]["schema"])
        assert "binding_sha256_seen" in body["required"], f"{name}: must echo the binding hash (D7)"
        assert set(body["properties"]) == {"binding_sha256_seen", "comment"}, "verdict body must not carry decision/risk"


def test_public_operations_are_an_explicit_read_only_allowlist():
    roles = set(kernel_doc("approval.schema.json")["$defs"]["Reviewer"]["properties"]["roles"]["items"]["enum"])
    for path, method, op, _ in operations():
        name = op["operationId"]
        declared = op.get("x-autoimmune-roles")
        assert declared, f"{name}: x-autoimmune-roles missing"
        if effective_security(op) == []:
            assert (name in PUBLIC_OPERATIONS and method == "get") or (name in AUTH_ENTRY_OPERATIONS and method == "post"),                 f"{name}: unexpected public operation"
            assert declared == ["public"]
        else:
            assert name not in PUBLIC_OPERATIONS
            assert set(declared) <= roles, f"{name}: unknown roles {declared}"
            assert "401" in op["responses"], f"{name}: authenticated operation without 401"
    assert "oidcBearer" not in local_doc_schemes(), "M7: OIDC/device flow are contracts/v2, not v1"
    public_paths = [p for p, _, op, _ in operations() if op["operationId"] in PUBLIC_OPERATIONS]
    assert all(p.startswith(("/v1/health/", "/v1/version", "/v1/public/")) for p in public_paths)


def local_doc_schemes() -> set:
    return set(openapi()["components"]["securitySchemes"])


def test_request_inputs_carry_no_commands_results_or_benchmark_identity():
    def names_in(schema, seen):
        schema = local(schema)
        if not isinstance(schema, dict) or id(schema) in seen:
            return
        seen.add(id(schema))
        if "$ref" in schema and not schema["$ref"].startswith("#"):
            return  # kernel sub-schema: closed and ban-listed by the kernel's own contract tests
        for prop, sub in (schema.get("properties") or {}).items():
            yield prop
            yield from names_in(sub, seen)
        for key in ("items", "additionalProperties", "if", "then", "else", "not"):
            if isinstance(schema.get(key), dict):
                yield from names_in(schema[key], seen)
        for key in ("allOf", "anyOf", "oneOf"):
            for sub in schema.get(key, []):
                yield from names_in(sub, seen)

    for path, method, op, item in operations():
        name = op["operationId"]
        inputs = {p["name"] for p in op_parameters(op, item)}
        for media in (op.get("requestBody") or {}).get("content", {}).values():
            inputs |= set(names_in(media["schema"], set()))
        bad = (inputs & FORBIDDEN_INPUT_NAMES) - ALLOWED_INPUT_NAMES
        assert not bad, f"{name}: forbidden caller inputs {sorted(bad)}"
        for media in (op.get("requestBody") or {}).get("content", {}).values():
            schema = local(media["schema"])
            if schema.get("type") == "object":
                assert schema.get("additionalProperties") is False, f"{name}: request DTO must be closed"


# --------------------------------------------------------------------------- responses

def test_every_response_has_a_schema():
    n = 0
    for _, _, op, _ in operations():
        assert any(code.startswith("2") for code in op["responses"]), f"{op['operationId']}: no 2xx response"
        for code, resp in op["responses"].items():
            resp = local(resp)
            content = resp.get("content")
            assert content, f"{op['operationId']} {code}: response without content/schema"
            for media_type, media in content.items():
                assert isinstance(media.get("schema"), dict) and media["schema"], \
                    f"{op['operationId']} {code} {media_type}: no schema"
                n += 1
    assert n > 150


def test_error_responses_use_the_single_problem_schema():
    for _, _, op, _ in operations():
        for code, resp in op["responses"].items():
            if code[0] in "45":
                content = local(resp)["content"]
                assert set(content) == {"application/problem+json"}, f"{op['operationId']} {code}"
                assert content["application/problem+json"]["schema"] == {"$ref": "#/components/schemas/Problem"}
    problem = openapi()["components"]["schemas"]["Problem"]
    assert problem["additionalProperties"] is False
    assert {"code", "correlation_id", "status", "type", "title"} <= set(problem["required"])


def test_list_operations_are_cursor_paginated():
    lists = [(op, item) for _, m, op, item in operations() if op["operationId"].startswith("list")]
    assert len(lists) >= 15
    for op, item in lists:
        name = op["operationId"]
        params = {p["name"]: p for p in op_parameters(op, item)}
        assert "limit" in params and "cursor" in params, f"{name}: needs limit and cursor"
        assert params["limit"]["schema"]["maximum"] <= 200
        page = local(op["responses"]["200"]["content"]["application/json"]["schema"])
        assert page["required"] == ["items", "next_cursor"], name
        assert page["properties"]["items"]["type"] == "array" and page["properties"]["items"]["maxItems"] <= 200
        assert page["additionalProperties"] is False


def test_sse_stream_is_documented():
    ops = {op["operationId"]: (path, op, item) for path, _, op, item in operations()}
    path, op, item = ops["streamEvents"]
    assert path == "/v1/streams/{stream_type}/{stream_id}/sse"
    assert "text/event-stream" in op["responses"]["200"]["content"]
    assert {"Last-Event-ID", "after_seq"} <= {p["name"] for p in op_parameters(op, item)}
    assert op["x-autoimmune-sse-data-schema"] == {"$ref": "event.schema.json"}
    for word in ("Last-Event-ID", "heartbeat", "at least once", "stream_seq"):
        assert word.lower() in op["description"].lower(), word
    stream_types = kernel_doc("event.schema.json")["$defs"]["EventStream"]["properties"]["type"]["enum"]
    pattern = local({"$ref": "#/components/parameters/LastEventId"})["schema"]["pattern"]
    for t in stream_types:
        assert re.fullmatch(pattern, f"{t}:01a1ee56-5e02-7002-8ccc-cccccccccccc:42")


# --------------------------------------------------------------------------- examples

def test_examples_validate_against_their_schemas():
    examples = collect_examples()
    assert len(examples) >= 10, f"only {len(examples)} examples found"
    failures = []
    for schema_ptr, value, where in examples:
        errors = sorted(validator_at(schema_ptr).iter_errors(value), key=lambda e: list(e.absolute_path))
        failures += [f"{where}: {'/'.join(map(str, e.absolute_path))}: {e.message}" for e in errors]
    assert not failures, "\n".join(failures)


def test_kernel_object_examples_carry_their_true_content_hash():
    checked = 0
    for _, value, where in collect_examples():
        for _, node in walk(value):
            if isinstance(node, dict) and "kind" in node and "schema_version" in node and node.get("content_sha256"):
                assert node["content_sha256"] == canonical_sha256(node), f"{where}: content_sha256 mismatch (S-G9)"
                assert node["origin"] == "synthetic_fixture", f"{where}: examples must be labelled synthetic"
                checked += 1
    assert checked >= 1


def test_example_validation_is_not_vacuous():
    run_request = validator_at("/components/schemas/RunRequest")
    good = {"purpose": "repair", "display_label": None, "research_tag": None,
            "provider": {"diag_mode": "live", "patch_mode": "live", "scripted_candidate_sha256": []}}
    assert run_request.is_valid(good)
    assert not run_request.is_valid(dict(good, provider=dict(good["provider"], patch_mode="scripted",
                                                               scripted_candidate_sha256=["0" * 64])))
    assert not run_request.is_valid(dict(good, purpose="study"))  # study needs a research tag
    assert not run_request.is_valid(dict(good, fault_id="F06"))  # closed DTO (D14)
    verdict = validator_at("/components/schemas/VerdictRequest")
    assert verdict.is_valid({"binding_sha256_seen": "a" * 64, "comment": None})
    assert not verdict.is_valid({"binding_sha256_seen": "a" * 64, "comment": None, "decision": "AUTO_APPLY"})
    events = validator_at("/components/schemas/EventPage")
    assert not events.is_valid({"items": [{"kind": "Event"}], "next_cursor": None})  # kernel schema reached


# --------------------------------------------------------------------------- traceability to the kernel

def test_api_transitions_exist_and_are_owned_by_the_control_plane():
    seen = set()
    for _, method, op, _ in operations():
        for tid in op.get("x-autoimmune-transitions", []):
            assert tid in transitions(), f"{op['operationId']}: unknown transition {tid}"
            assert transitions()[tid]["owner"] == "control_plane_api", \
                f"{op['operationId']}: {tid} is owned by {transitions()[tid]['owner']}"
            seen.add(tid)
        if method in MUTATING:
            assert "x-autoimmune-transitions" in op and "x-autoimmune-events" in op, op["operationId"]
    api_owned = {tid for tid, t in transitions().items() if t["owner"] == "control_plane_api"}
    assert api_owned <= seen, f"API-owned transitions without an endpoint: {sorted(api_owned - seen)}"


def test_api_events_exist_and_the_control_plane_produces_them():
    entries = {e["event_type"]: e for e in catalog()["events"]}
    for _, _, op, _ in operations():
        for ev in op.get("x-autoimmune-events", []):
            assert ev in event_types(), f"{op['operationId']}: {ev} is not a kernel-v1 event type"
            assert "control_plane_api" in entries[ev]["producers"], f"{op['operationId']}: API does not produce {ev}"


# --------------------------------------------------------------------------- event catalog

def test_event_catalog_covers_every_kernel_event_type_once():
    listed = [e["event_type"] for e in catalog()["events"]]
    assert listed == list(event_types()), "catalog must list exactly the kernel enum, in enum order"
    assert catalog()["event_schema"] == "event.schema.json"
    for key in ("write", "read", "dedupe_key", "ordering", "commands"):
        assert catalog()["delivery"][key]
    assert "at-least-once" in catalog()["delivery"]["read"]


def test_event_catalog_entries_match_the_kernel():
    ev_schema = kernel_doc("event.schema.json")
    stream_types = set(ev_schema["$defs"]["EventStream"]["properties"]["type"]["enum"])
    categories = set(ev_schema["properties"]["category"]["enum"])
    visibilities = set(ev_schema["properties"]["visibility"]["enum"])
    data_fields = set(ev_schema["$defs"]["EventData"]["properties"])
    security_types = set()
    for rule in ev_schema["allOf"]:
        then_cat = rule.get("then", {}).get("properties", {}).get("category", {})
        if then_cat.get("const") == "security":
            security_types |= set(rule["if"]["properties"]["event_type"]["enum"])
    owners = set(state_machines()["owners"])
    producers = set(catalog()["producers"])
    consumers = set(catalog()["consumers"])
    assert owners <= producers and producers - owners == {"offline_evaluator"}

    for e in catalog()["events"]:
        t = e["event_type"]
        assert e["category"] in categories, t
        assert (e["category"] == "security") == (t in security_types), f"{t}: category vs kernel security rule"
        assert e["stream_types"] and set(e["stream_types"]) <= stream_types, t
        assert e["producers"] and set(e["producers"]) <= producers, t
        assert e["consumers"] and set(e["consumers"]) <= consumers, t
        assert e["visibility"] in visibilities, t
        assert set(e["data_fields"]) <= data_fields, t
        assert e["payload_schema_ref"] == "event.schema.json#/$defs/EventData"
        resolve_ref(e["payload_schema_ref"], CATALOG_FILE)
        assert e["producer_idempotency_key"].startswith(t + ":"), t
        assert e["retention"] in ("follows_stream", "permanent"), t
        for subject in e["subject"]:
            if subject["kind"] == "*":      # m3: wildcard subject = any insert-only kind (integrity.violation)
                assert subject["schema_ref"] is None, t
                continue
            _, target = resolve_ref(subject["schema_ref"], CATALOG_FILE)
            assert target["properties"]["kind"]["const"] == subject["kind"], f"{t}: subject kind/schema mismatch"
        for tid in e["transitions"]:
            assert tid in transitions(), f"{t}: unknown transition {tid}"
            assert transitions()[tid]["owner"] in e["producers"], f"{t}: owner of {tid} is not a producer"
        if e["category"] == "security":
            assert e["visibility"] == "private" and e["retention"] == "permanent", t
            assert "security_audit" in e["consumers"], t
        for ki in e["kernel_issues"]:
            assert re.fullmatch(r"API-\d+", ki), ki   # C6: 05 section 10 issues carry the API- prefix


def test_event_catalog_transition_coverage():
    covered = {tid for e in catalog()["events"] for tid in e["transitions"]}
    every = set(transitions())
    assert every <= covered, f"transitions without an event: {sorted(every - covered)}"
    by_type = {e["event_type"]: e for e in catalog()["events"]}
    run_ids = {tid for tid, t in transitions().items() if t["machine"] == "run" and tid not in ("R1", "R2")}
    assert set(by_type["run.state_changed"]["transitions"]) == run_ids
    release_ids = {tid for tid, t in transitions().items() if t["machine"] == "release"}
    assert set(by_type["release.state_changed"]["transitions"]) == release_ids
    intent = by_type["release.cutover_intent"]
    assert {"candidate_digest", "baseline_digest"} <= set(intent["data_fields"])  # S-G4 schema rule


def _repeatable_transitions() -> set[str]:
    """Self-loops and edges on a cycle: they can fire more than once for the same object."""
    out = set()
    for name, machine in state_machines()["machines"].items():
        adj: dict[str, set[str]] = {}
        for t in machine["transitions"]:
            adj.setdefault(t["from"], set()).add(t["to"])
        for t in machine["transitions"]:
            seen, stack = set(), [t["to"]]
            while stack:
                s = stack.pop()
                if s == t["from"]:
                    out.add(t["id"])
                    break
                if s not in seen:
                    seen.add(s)
                    stack.extend(adj.get(s, ()))
    return out


def test_idempotency_keys_of_repeatable_transitions_are_monotonic():
    """C5: an event fired by a self-loop or a cyclic edge needs a monotonic key component, otherwise the UNIQUE
    producer key rolls back the second firing (e.g. the RECONCILING self-loop on every lease takeover)."""
    repeatable = _repeatable_transitions()
    assert "L20.RECONCILING" in repeatable and "J5" in repeatable
    for e in catalog()["events"]:
        if set(e["transitions"]) & repeatable:
            key = e["producer_idempotency_key"]
            assert re.search(r"<[^>]*(version|attempt|token)[^>]*>", key), f"{e['event_type']}: {key}"


def test_event_streams_used_by_the_api_match_the_catalog():
    stream_param = local({"$ref": "#/components/parameters/StreamType"})
    _, enum_holder = resolve_ref(stream_param["schema"]["$ref"], OPENAPI_FILE)
    used = {s for e in catalog()["events"] for s in e["stream_types"]}
    assert used <= set(enum_holder["enum"])
    assert set(catalog()["ordering_key"]) == set(enum_holder["enum"])


@pytest.mark.parametrize("kernel_file", ["openapi.yaml", "event_catalog.json"])
def test_new_contract_files_are_marked_proposed(kernel_file):
    text = (KERNEL / kernel_file).read_text(encoding="utf-8")
    assert "PROPOSED" in text
