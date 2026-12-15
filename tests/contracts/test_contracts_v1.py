"""Contract tests for the frozen kernel-v1 contracts (package P02). Status: PROPOSED.

Nothing in the pipeline emits these objects yet; these tests pin the interface that P03-P19 build against.
Only jsonschema + referencing are used (local registry, no network, no database, no Docker).

What is checked
  1. every contracts/v1/*.schema.json is a valid Draft 2020-12 schema with the documented $id, every $ref
     (local and cross-file) and every x-kinds pointer resolves, x-schema-rules lines up with allOf;
  2. contracts/v1/state_machines.json: one initial state, every state reachable, terminal states without
     outgoing transitions, exactly one owner per transition, no unknown states, states == the schema enum;
  3. every SYNTHETIC valid fixture (contracts/v1/fixtures/synthetic/*.json) validates against its kind;
  4. every SYNTHETIC invalid fixture (.../invalid/*.json) is one recorded mutation of a valid fixture and fails
     for the intended reason: a named x-schema-rules entry, a JSON Schema keyword at an instance path, or a
     named reference check (below);
  5. reference implementations of code-checked invariants that JSON Schema cannot express (02_domain_model.md,
     "Code-checked invariants"): admission recomputation (D2), gate bindings (D1), decide-v1 recomputation (D3/B3),
     release/approval/lease/scan/observation consistency (D4/D6/D7/D8), natural keys (D10), protocol config pins
     and scripted ordinals (D13/D14), snapshot metrics (D11). PROPOSED: P04/P05/P08 must enforce them in the
     store/API; here they prove the fixture world is consistent and that each negative is detectable. Every
     x-invariants string is owned (x_invariant_owners.json): by one of these checks, by an existing contract test,
     or by a named DB constraint / code check of a later package; invariants owned elsewhere are NOT proven here;
  6. the legacy mapping of 02_domain_model.md section 7 on SYNTHETIC evidence rows shaped like
     pipeline/record.py EVIDENCE_SCHEMA (values invented; results/ and runs/ are never read).

B3 is decide-v1 exactly as committed at dc56b50 (tests/contracts/reference_decide_v1.py, hash-pinned); the working-tree
pipeline/decide.py is never imported. Lifecycle snapshots (wrapper field snapshot_of) are kept out of the shared world.

Fixture files are wrappers: {"_fixture": MARKER, ..., "instance": <kernel object>}. Kernel kinds are closed
(additionalProperties: false, no extension point), so the synthetic marker lives in the wrapper; inside the
instance, synthetic objects carry origin = synthetic_fixture, created_by = test:*, and every id is an
epoch-zero UUIDv7/v5 ("00000000-0000-..."), which no real writer produces.

Integrity: nothing here reads faults/*/hidden_tests, faults/*/candidates/labels.json, results/ or runs/.
"""
from __future__ import annotations

import copy
import functools
import hashlib
import importlib.util
import json
import re
import sys
import uuid
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

REPO = Path(__file__).resolve().parents[2]
V1 = REPO / "contracts" / "v1"
FIXTURES = V1 / "fixtures" / "synthetic"
INVALID_DIR = FIXTURES / "invalid"
BASE_URI = "https://autoimmune.local/contracts/v1/"
MARKER = "SYNTHETIC - contract tests only, not research data"
SYNTHETIC_ID_PREFIX = "00000000-0000-"
LEGACY_FIXTURE_CREATED_BY = "legacy:synthetic-fixture"
GATES = ("V0", "V1", "V2", "V3")

# ================================================================================================ kernel loading
SCHEMAS: dict[str, dict] = {p.name: json.loads(p.read_text(encoding="utf-8")) for p in sorted(V1.glob("*.schema.json"))}
MACHINES_DOC: dict = json.loads((V1 / "state_machines.json").read_text(encoding="utf-8"))
REGISTRY = Registry().with_resources(
    (doc.get("$id", BASE_URI + name), Resource.from_contents(doc, default_specification=DRAFT202012))
    for name, doc in SCHEMAS.items())
KINDS: dict[str, tuple[str, str]] = {
    kind: (name, "" if ptr == "#" else ptr.lstrip("#"))
    for name, doc in SCHEMAS.items() for kind, ptr in doc.get("x-kinds", {}).items()}
EXPECTED_KINDS = {
    "Adjudication", "Approval", "BenchmarkCase", "BenchmarkExecution", "BlindMapping", "CandidateSelection",
    "Decision", "DecisionInput", "Diagnosis", "DiagnosisScore", "Environment", "EnvironmentLease", "Event",
    "EventStreamHead", "FixtureRecord", "GateResult", "Incident", "Job", "LlmCall", "Observation", "OracleLabel",
    "PatchCandidate", "PolicyVersion", "ProjectSpec", "ProtocolDeviation", "ProtocolVersion", "Release",
    "ResearchSnapshot", "Run", "RunContext", "SourceManifest", "StudyAttempt", "TargetAdapterManifest", "OnboardingRequest"}
CONTRACT_STATUS_RE = re.compile(r"^(PROPOSED|FROZEN)(?![A-Za-z])")


REFERENCE_DECIDE_FILE = Path(__file__).with_name("reference_decide_v1.py")
VERBATIM_MARKER = "# ---- verbatim body follows ----\n"


def _load_reference_decide_v1():
    """B3 = decide-v1 exactly as committed (dc56b50). The working-tree pipeline/decide.py belongs to another package
    and may carry a newer policy (decide-v2 is a new label, never B3), so the contract suite never imports it."""
    spec = importlib.util.spec_from_file_location("autoimmune_reference_decide_v1", REFERENCE_DECIDE_FILE)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module          # dataclasses resolve their module through sys.modules
    spec.loader.exec_module(module)
    return module


DECIDE_V1 = _load_reference_decide_v1()
LEGACY_ROW_V2 = json.loads((V1 / "fixtures" / "legacy" / "evidence_row_v2.schema.json").read_text(encoding="utf-8"))


def kind_uri(kind: str) -> str:
    name, ptr = KINDS[kind]
    return f"{BASE_URI}{name}" + (f"#{ptr}" if ptr else "")


def kind_schema(kind: str) -> dict:
    name, ptr = KINDS[kind]
    return resolve_pointer(SCHEMAS[name], ptr)


def kind_plane(kind: str) -> str:
    name, _ = KINDS[kind]
    return kind_schema(kind).get("x-plane") or SCHEMAS[name].get("x-plane", "runtime")


@functools.cache
def validator(uri: str) -> Draft202012Validator:
    return Draft202012Validator({"$ref": uri}, registry=REGISTRY)


def schema_errors(kind: str, instance) -> list:
    """All errors, with anyOf/oneOf sub-errors flattened in."""
    out, stack = [], list(validator(kind_uri(kind)).iter_errors(instance))
    while stack:
        err = stack.pop()
        out.append(err)
        stack.extend(err.context or [])
    return out


def is_valid(kind: str, instance) -> bool:
    return validator(kind_uri(kind)).is_valid(instance)


# ================================================================================================ helpers
def canonical_json_v1(obj) -> bytes:
    """02_domain_model.md section 1: canonical JSON v1 (Python is the only hasher)."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def content_sha256(obj: dict) -> str:
    return sha256_hex(canonical_json_v1({k: v for k, v in obj.items() if k != "content_sha256"}))


def snapshot_sha256(snap: dict) -> str:
    """ResearchSnapshot: canonical_json(body without id, created_at, content_sha256, snapshot_sha256)."""
    skip = {"id", "created_at", "content_sha256", "snapshot_sha256"}
    return sha256_hex(canonical_json_v1({k: v for k, v in snap.items() if k not in skip}))


def _split_pointer(ptr: str) -> list[str]:
    if ptr == "":
        return []
    if not ptr.startswith("/"):
        raise ValueError(f"not a JSON pointer: {ptr!r}")
    return [t.replace("~1", "/").replace("~0", "~") for t in ptr[1:].split("/")]


def to_pointer(path) -> str:
    return "".join("/" + str(p).replace("~", "~0").replace("/", "~1") for p in path)


def resolve_pointer(doc, ptr: str):
    cur = doc
    for tok in _split_pointer(ptr):
        cur = cur[int(tok)] if isinstance(cur, list) else cur[tok]
    return cur


def apply_mutation(doc, ops: list[dict]):
    """Apply RFC 6902-style add/replace/remove operations to a deep copy of doc."""
    out = copy.deepcopy(doc)
    for op in ops:
        toks = _split_pointer(op["path"])
        if not toks:
            raise ValueError("the root cannot be mutated")
        parent = resolve_pointer(out, to_pointer(toks[:-1]))
        last = toks[-1]
        if isinstance(parent, list):
            if op["op"] == "add":
                parent.insert(len(parent) if last == "-" else int(last), copy.deepcopy(op["value"]))
            elif op["op"] == "replace":
                parent[int(last)] = copy.deepcopy(op["value"])
            elif op["op"] == "remove":
                del parent[int(last)]
            else:
                raise ValueError(op["op"])
        else:
            if op["op"] == "add":
                parent[last] = copy.deepcopy(op["value"])
            elif op["op"] == "replace":
                if last not in parent:
                    raise KeyError(f"replace of a missing key {op['path']}")
                parent[last] = copy.deepcopy(op["value"])
            elif op["op"] == "remove":
                del parent[last]
            else:
                raise ValueError(op["op"])
    return out


def walk(node, path=()):
    yield path, node
    if isinstance(node, dict):
        for k, v in node.items():
            yield from walk(v, path + (k,))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from walk(v, path + (i,))


def rule_uri(schema_ref: str, rule_text: str) -> str:
    """URI of the allOf entry whose x-schema-rules text is rule_text (x-schema-rules[i] documents allOf[i])."""
    name, _, ptr = schema_ref.partition("#")
    node = resolve_pointer(SCHEMAS[name], ptr)
    rules = node.get("x-schema-rules", [])
    assert rules.count(rule_text) == 1, f"rule not found exactly once in {schema_ref}: {rule_text!r}"
    return f"{BASE_URI}{name}#{ptr}/allOf/{rules.index(rule_text)}"


# ================================================================================================ 1 schema files
def _refs(node, path=""):
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "$ref" and isinstance(v, str):
                yield path, v
            else:
                yield from _refs(v, f"{path}/{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _refs(v, f"{path}/{i}")


def test_kernel_bundle_is_complete():
    assert len(SCHEMAS) == 15, sorted(SCHEMAS)
    assert set(KINDS) == EXPECTED_KINDS


@pytest.mark.parametrize("name", sorted(SCHEMAS))
def test_schema_file_is_valid_draft_2020_12(name):
    doc = SCHEMAS[name]
    Draft202012Validator.check_schema(doc)
    assert doc.get("$schema") == "https://json-schema.org/draft/2020-12/schema"
    assert doc.get("$id") == BASE_URI + name
    assert CONTRACT_STATUS_RE.match(str(doc.get("x-status", ""))), "x-status must start with PROPOSED or FROZEN"


def test_all_contract_files_share_one_status():
    """m1: freezing the bundle is one consistent edit of the status markers, never an edit of the tests."""
    statuses = {str(doc.get("x-status", "")).split()[0] for doc in SCHEMAS.values()}
    assert len(statuses) == 1 and statuses <= {"PROPOSED", "FROZEN"}, statuses


@pytest.mark.parametrize("name", sorted(SCHEMAS))
def test_every_ref_resolves_through_the_local_registry(name):
    doc = SCHEMAS[name]
    resolver = REGISTRY.resolver(base_uri=doc["$id"])
    refs = list(_refs(doc))
    unresolved = []
    for path, ref in refs:
        try:
            resolver.lookup(ref)
        except Exception as exc:  # noqa: BLE001 - report every failure, not only the first
            unresolved.append(f"{name}{path}: {ref} ({type(exc).__name__})")
    assert not unresolved, unresolved
    if name != "common.schema.json":
        assert any(not r.startswith("#") for _, r in refs), "entity schemas reference common.schema.json"


def test_cross_file_refs_are_relative_and_local():
    for name, doc in SCHEMAS.items():
        for path, ref in _refs(doc):
            target = ref.split("#", 1)[0]
            assert target == "" or target in SCHEMAS, f"{name}{path}: {ref} leaves contracts/v1"


@pytest.mark.parametrize("kind", sorted(EXPECTED_KINDS))
def test_x_kinds_pointer_resolves_to_a_closed_object(kind):
    schema = REGISTRY.resolver().lookup(kind_uri(kind)).contents
    assert schema.get("type") == "object"
    assert schema.get("additionalProperties") is False, "kinds are closed: no extension point in v1"
    assert schema["properties"]["kind"].get("const") == kind
    assert "kind" in schema["required"]


def test_x_schema_rules_document_allof_one_to_one():
    """The intended-reason check depends on x-schema-rules[i] describing allOf[i]."""
    for name, doc in SCHEMAS.items():
        for path, node in walk(doc):
            if isinstance(node, dict) and "x-schema-rules" in node:
                assert len(node["x-schema-rules"]) == len(node.get("allOf", [])), f"{name}#{to_pointer(path)}"


BANNED_RUNTIME_FIELDS = {
    "fault_id", "candidate_kind", "labels", "label", "top1_hit", "top3_hit", "hidden_tests", "oracle",
    "oracle_localisation", "expected_symptom", "benchmark_case_id", "reference_fix", "adjudication", "case_label",
    "case_id", "oracle_localisation_file"}


@pytest.mark.parametrize("kind", sorted(k for k in EXPECTED_KINDS if kind_plane(k) == "runtime"))
def test_runtime_kinds_carry_no_evaluator_field_names(kind):
    """D14/D12: fault identity, candidate kinds, labels and oracle facts exist only in evaluator kinds."""
    seen, stack, hits = set(), [kind_uri(kind)], []
    while stack:
        uri = stack.pop()
        if uri in seen:
            continue
        seen.add(uri)
        resolved = REGISTRY.resolver().lookup(uri)
        base = uri.split("#", 1)[0]
        for path, node in walk(resolved.contents):
            if isinstance(node, dict):
                hits += [f"{uri} {to_pointer(path)}/{p}" for p in node.get("properties", {}) if p in BANNED_RUNTIME_FIELDS]
                ref = node.get("$ref")
                if isinstance(ref, str):
                    stack.append(ref if ref.startswith("http") else (base + ref if ref.startswith("#") else BASE_URI + ref))
    assert not hits, hits


# ================================================================================================ 2 state machines
def status_enum(machine: dict) -> list[str]:
    schema = REGISTRY.resolver().lookup(BASE_URI + machine["schema_ref"]).contents
    return schema["properties"][machine["state_field"]]["enum"]


def machine_problems(machine: dict, owners: set[str], schema_states: list[str]) -> list[str]:
    problems: list[str] = []
    states = machine["states"]
    state_set = set(states)
    if len(state_set) != len(states):
        problems.append("duplicate state names")
    init = machine["initial"]
    if not isinstance(init, str) or init not in state_set:
        problems.append(f"initial must be exactly one declared state, got {init!r}")
        return problems
    terminal = set(machine["terminal"])
    if not terminal <= state_set:
        problems.append(f"unknown terminal states {sorted(terminal - state_set)}")
    if init in terminal:
        problems.append("initial state is terminal")
    if set(schema_states) != state_set:
        problems.append(f"states differ from the schema enum: {sorted(state_set ^ set(schema_states))}")
    ids: set[str] = set()
    if not machine["creation"]:
        problems.append("no creation transition")
    for t in machine["creation"]:
        if t["to"] != init:
            problems.append(f"creation {t['id']} enters {t['to']!r}, a second initial state")
        if "from" in t:
            problems.append(f"creation {t['id']} has a from-state")
    keys: dict[tuple, str] = {}
    adj: dict[str, set[str]] = {s: set() for s in state_set}
    for t in machine["creation"] + machine["transitions"]:
        if t["id"] in ids:
            problems.append(f"duplicate transition id {t['id']}")
        ids.add(t["id"])
        if not isinstance(t.get("owner"), str) or t["owner"] not in owners:
            problems.append(f"{t['id']}: owner must be exactly one known component, got {t.get('owner')!r}")
    for t in machine["transitions"]:
        frm, to = t.get("from"), t.get("to")
        if frm not in state_set or to not in state_set:
            problems.append(f"{t['id']}: unknown state in {frm!r} -> {to!r}")
            continue
        if frm in terminal:
            problems.append(f"{t['id']}: leaves terminal state {frm}")
        key = (frm, to, t["event"])
        if key in keys:
            problems.append(f"{t['id']}: same (from, to, event) as {keys[key]}, so not exactly one owner")
        keys[key] = t["id"]
        adj[frm].add(to)
    seen, queue = {init}, deque([init])
    while queue:
        for nxt in adj[queue.popleft()]:
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    if seen != state_set:
        problems.append(f"unreachable states {sorted(state_set - seen)}")
    for s in sorted(state_set - terminal):
        reach, queue = {s}, deque([s])
        while queue:
            for nxt in adj[queue.popleft()]:
                if nxt not in reach:
                    reach.add(nxt)
                    queue.append(nxt)
        if not reach & terminal:
            problems.append(f"{s} can never reach a terminal state")
    return problems


MACHINES = MACHINES_DOC["machines"]
OWNERS = set(MACHINES_DOC["owners"])


def test_state_machine_document_header():
    assert MACHINES_DOC["contract"] == "kernel-v1/state-machines"
    assert set(MACHINES) == {"run", "job", "release", "approval"}
    assert OWNERS == {"control_plane_api", "detector", "worker", "release_worker", "reaper"}


@pytest.mark.parametrize("name", sorted(MACHINES))
def test_state_machine_is_well_formed(name):
    machine = MACHINES[name]
    assert machine_problems(machine, OWNERS, status_enum(machine)) == []


def test_release_machine_safety_edges():
    """D8: no post-cutover edge reaches ABORTED; PROMOTED only through verification; one owner (env lease)."""
    rel = MACHINES["release"]
    post = {"CANARY", "CUTTING_OVER", "MONITORING", "PROMOTING", "ROLLING_BACK"}
    assert not [t["id"] for t in rel["transitions"] if t["from"] in post and t["to"] == "ABORTED"]
    assert {t["from"] for t in rel["transitions"] if t["to"] == "PROMOTED"} == {"PROMOTING", "RECONCILING"}
    assert {t["owner"] for t in rel["transitions"] + rel["creation"]} == {"release_worker", "reaper"}
    # the reaper only ends a Release UNVERIFIED after the reconcile bound; it never cuts over, promotes or rolls back
    assert {t["to"] for t in rel["transitions"] if t["owner"] == "reaper"} == {"UNVERIFIED"}


def test_every_non_terminal_release_state_recovers_from_job_death():
    """D9 (I-10): a Release can never stay non-terminal after its release job dies: every non-terminal state has a
    lease-takeover edge (L20.*) and a reaper bound-exhausted edge to UNVERIFIED (L22.*); the reaper enqueues the
    release.reconcile job that takes the lease over (J1e); the Run has a matching reaper exit (R25)."""
    rel = MACHINES["release"]
    for state in (s for s in rel["states"] if s not in rel["terminal"]):
        out = [t for t in rel["transitions"] if t["from"] == state]
        assert any(t["event"] == "lease.taken_over" and t["owner"] == "release_worker" for t in out), state
        assert any(t["owner"] == "reaper" and t["to"] == "UNVERIFIED" for t in out), state
    j1e = [t for t in MACHINES["job"]["creation"] if t["owner"] == "reaper" and "release.reconcile" in t["effects"]]
    assert j1e and "reconcile:<release_id>:<n>" in j1e[0]["effects"]
    assert "release.reconcile" in SCHEMAS["job.schema.json"]["properties"]["job_kind"]["enum"]


def test_every_run_state_with_an_executing_job_has_a_reaper_exit():
    """D9: PREPARING..DECIDING and RELEASING have a reaper-owned transition out (job death / reconcile bound);
    AWAITING_APPROVAL has the reaper's expiry; QUEUED holds no claimed job (stalls are re-enqueued by J1c)."""
    run = MACHINES["run"]
    for state in (s for s in run["states"] if s not in run["terminal"] and s != "QUEUED"):
        assert any(t["from"] == state and t["owner"] == "reaper" for t in run["transitions"]), state
    releasing = {t["event"] for t in run["transitions"] if t["from"] == "RELEASING" and t["owner"] == "reaper"}
    assert {"release.job_dead_before_plan", "release.reconcile_exhausted"} <= releasing


def test_approval_machine_safety_edges():
    """D7: verdicts only via the authenticated API; CONSUMED only from APPROVED."""
    appr = MACHINES["approval"]
    assert {t["owner"] for t in appr["transitions"] if t["to"] in ("APPROVED", "REJECTED")} == {"control_plane_api"}
    assert {t["from"] for t in appr["transitions"] if t["to"] == "CONSUMED"} == {"APPROVED"}


def _break(name: str, how: str) -> dict:
    m = copy.deepcopy(MACHINES[name])
    term = m["terminal"][0]
    if how == "edge_from_terminal":
        m["transitions"].append({**m["transitions"][0], "id": "X1", "from": term, "event": "x.reopen"})
    elif how == "unknown_target":
        m["transitions"].append({**m["transitions"][0], "id": "X1", "to": "LIMBO", "event": "x.limbo"})
    elif how == "two_owners":
        m["transitions"][0]["owner"] = ["worker", "reaper"]
    elif how == "duplicate_key_other_owner":
        dup = {**m["transitions"][0], "id": "X1", "owner": "reaper" if m["transitions"][0]["owner"] != "reaper" else "worker"}
        m["transitions"].append(dup)
    elif how == "second_initial":
        m["creation"].append({**m["creation"][0], "id": "X0", "to": m["states"][1]})
    elif how == "unreachable_state":
        m["states"].append("ORPHAN")
    elif how == "unknown_owner":
        m["transitions"][0]["owner"] = "frontend"
    return m


@pytest.mark.parametrize("how, needle", [
    ("edge_from_terminal", "leaves terminal state"), ("unknown_target", "unknown state"),
    ("two_owners", "exactly one known component"), ("duplicate_key_other_owner", "not exactly one owner"),
    ("second_initial", "second initial state"), ("unreachable_state", "unreachable states"),
    ("unknown_owner", "exactly one known component")])
@pytest.mark.parametrize("name", sorted(MACHINES))
def test_state_machine_checker_detects_broken_machines(name, how, needle):
    """The well-formedness checker is not vacuous: each injected defect is reported."""
    m = _break(name, how)
    enum = status_enum(MACHINES[name]) + (["ORPHAN"] if how == "unreachable_state" else [])
    problems = machine_problems(m, OWNERS, enum)
    assert any(needle in p for p in problems), problems


# ================================================================================================ 3 fixtures
def _load(folder: Path) -> dict[str, dict]:
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.json"))}


VALID = _load(FIXTURES)
INVALID = _load(INVALID_DIR)
# I-11: lifecycle snapshots of one object (a PENDING approval next to its CONSUMED state, a PLANNED release next to the
# PROMOTED one) carry wrapper field snapshot_of. They are excluded from the shared fixture world, so the world obeys
# every UNIQUE invariant; each snapshot is checked by schema and by the object-local reference checks (LOCAL_CHECKS).
SNAPSHOTS = {fid for fid, fx in VALID.items() if fx.get("snapshot_of")}
CORE = {fid: fx for fid, fx in VALID.items() if fid not in SNAPSHOTS}
VALID_WRAPPER_KEYS = {"_fixture", "fixture_id", "kind", "expect", "status", "describes", "replaces_or_wraps",
                      "instance"}
INVALID_WRAPPER_KEYS = VALID_WRAPPER_KEYS | {"defect", "derived_from", "mutation", "expected_failure"}
UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
REAL_FAULT_RE = re.compile(r"(?<![0-9A-Za-z])[Ff]0[146](?![0-9A-Za-z])")   # F01/F04/F06, f06-live-...


def test_fixture_folders_are_populated():
    assert len(VALID) >= 40 and len(INVALID) >= 100, (len(VALID), len(INVALID))


@pytest.mark.parametrize("fid", sorted(VALID) + sorted(INVALID))
def test_fixture_is_unmistakably_synthetic(fid):
    fx = VALID.get(fid) or INVALID[fid]
    expected_keys = VALID_WRAPPER_KEYS if fx.get("expect") == "valid" else INVALID_WRAPPER_KEYS
    assert set(fx) - {"snapshot_of"} == expected_keys
    if "snapshot_of" in fx:
        assert fx["expect"] == "valid" and fx["snapshot_of"] in CORE and VALID[fx["snapshot_of"]]["kind"] == fx["kind"]
    assert fx["_fixture"] == MARKER
    assert fx["fixture_id"] == fid
    assert fx["expect"] == ("valid" if fid in VALID else "invalid")
    assert CONTRACT_STATUS_RE.match(fx["status"])
    assert fx["kind"] in KINDS and fx["instance"]["kind"] == fx["kind"]
    inst = fx["instance"]
    if "origin" in inst:
        assert inst["origin"] in ("synthetic_fixture", "legacy_import") or fx["expect"] == "invalid"
        if inst["origin"] == "synthetic_fixture":
            assert inst["created_by"].startswith("test:")
        if inst["origin"] == "legacy_import" and fx["expect"] == "valid":
            assert inst["created_by"] == LEGACY_FIXTURE_CREATED_BY
            assert inst["legacy"]["run_id"].startswith("synthetic-")
    strings = [v for _, v in walk(inst) if isinstance(v, str)]
    for s in strings:
        for u in UUID_RE.findall(s):
            assert u.startswith(SYNTHETIC_ID_PREFIX), f"non-synthetic id {u}"
        assert not REAL_FAULT_RE.search(s), f"real fault id in {s!r}"
        assert "hidden_tests" not in s and "labels.json" not in s, s


@pytest.mark.parametrize("fid", sorted(VALID))
def test_valid_fixture_validates(fid):
    fx = VALID[fid]
    errors = schema_errors(fx["kind"], fx["instance"])
    assert not errors, [f"{to_pointer(e.absolute_path)}: {e.message[:200]}" for e in errors[:5]]


def test_every_kind_has_a_valid_fixture():
    assert {fx["kind"] for fx in VALID.values()} == EXPECTED_KINDS


def check_intended_reason(fx: dict, base: dict) -> None:
    """Schema negatives: the named rule (or keyword at a path) is what rejects the mutated instance."""
    exp = fx["expected_failure"]
    inst = fx["instance"]
    if exp["type"] == "schema_rule":
        rv = validator(rule_uri(exp["schema"], exp["rule"]))
        assert not rv.is_valid(resolve_pointer(inst, exp["at"])), "the named rule does not reject the instance"
        assert rv.is_valid(resolve_pointer(base, exp["at"])), "the named rule already rejects the base fixture"
    elif exp["type"] == "schema_keyword":
        hits = [e for e in schema_errors(fx["kind"], inst)
                if e.validator == exp["keyword"] and to_pointer(e.absolute_path) == exp["at"]
                and exp.get("message_contains", "") in e.message]
        got = sorted({(e.validator, to_pointer(e.absolute_path)) for e in schema_errors(fx["kind"], inst)})
        assert hits, f"no {exp['keyword']} error at {exp['at']!r}; got {got[:12]}"
    else:
        raise AssertionError(f"unknown expected_failure type {exp['type']}")


@pytest.mark.parametrize("fid", sorted(INVALID))
def test_invalid_fixture_is_one_recorded_mutation_of_a_valid_fixture(fid):
    fx = INVALID[fid]
    assert fx["derived_from"] in VALID, fx["derived_from"]
    base = VALID[fx["derived_from"]]
    assert base["kind"] == fx["kind"]
    assert fx["mutation"], "a negative fixture must differ from its valid base"
    assert apply_mutation(base["instance"], fx["mutation"]) == fx["instance"]


@pytest.mark.parametrize("fid", sorted(INVALID))
def test_invalid_fixture_fails_for_the_intended_reason(fid):
    fx = INVALID[fid]
    exp = fx["expected_failure"]
    if exp["type"] == "reference_check":
        assert not schema_errors(fx["kind"], fx["instance"]), "reference-check negatives are schema-valid"
        world = [f["instance"] for f in CORE.values()]
        if exp["world"] == "replace":
            base_id = VALID[fx["derived_from"]]["instance"]["id"]
            if any(o.get("id") == base_id for o in world):
                world = [fx["instance"] if o.get("id") == base_id else o for o in world]
            else:   # derived from a lifecycle snapshot, which is not part of the shared world
                world = world + [fx["instance"]]
        else:
            world = world + [fx["instance"]]
        assert REFERENCE_CHECKS[exp["check"]](world), f"{exp['check']} did not detect {fid}"
    else:
        assert schema_errors(fx["kind"], fx["instance"]), "the instance must be rejected by its kind schema"
        check_intended_reason(fx, VALID[fx["derived_from"]]["instance"])


REQUIRED_NEGATIVES = {
    # task-named cases (P02 package prompt) -> fixture ids
    "D1 gate PASS without execution evidence": "d01_gate_result_v1_pass_without_evidence",
    "D1 gate PASS with zero tests executed (-DskipTests)": "d01_gate_result_v2_pass_zero_tests_executed",
    "D3 decision input names a file that is not in the SourceManifest": "d03_decision_input_file_not_in_source_manifest",
    "D7 approval without candidate pin (candidate sha256)": "d07_approval_without_candidate_pin",
    "D7 approved without an authenticated approver": "d07_approval_approved_without_reviewer",
    "D7 separation of duties": "d07_approval_reviewer_is_run_requester",
    "D8 PROMOTED without verification": "d08_release_promoted_without_verification",
    "D8 ROLLED_BACK without verified rollback": "d08_release_rolled_back_without_verified_rollback",
    "D10 ill-formed id": "d10_incident_run_style_string_id",
    "D10 duplicate id": "d10_gate_result_duplicate_id",
    "unknown enum: provider mode llm": "enum_diagnosis_provider_mode_llm",
    # P02 integration review (critic ids I-01..I-16, M4, M6, B1) -> fixture ids
    "I-01 admissible scope on a pom.xml edit": "d02_patch_candidate_admissible_modifies_pom",
    "I-01 admissible scope on .mvn/maven.config (-DskipTests vector)": "d02_patch_candidate_admissible_adds_mvn_maven_config",
    "I-01 admissible symlink": "d02_patch_candidate_admissible_symlink",
    "I-01 admissible rename with traversal": "d02_patch_candidate_admissible_rename",
    "I-01 admissible absolute path": "d02_patch_candidate_admissible_absolute_path",
    "I-02 E6 V2 slot pins the baseline result": "d01_decision_input_v2_pins_baseline_result",
    "I-02 E7 V1 slot pins another candidate": "d01_decision_input_v1_pins_other_candidate",
    "I-02 E10 baseline comparison pins V3": "d01_gate_result_v2_baseline_comparison_pins_v3",
    "I-02 E11 V2 executed below baseline": "d01_gate_result_v2_executed_below_baseline",
    "I-02 E12 V1 tests differ from the plan": "d01_gate_result_v1_required_tests_differ_from_plan",
    "I-02 SG1 baseline never reproduced": "d01_run_baseline_v1_pins_passing_result",
    "I-02 UNK2 unknown baseline counts": "d01_gate_result_v2_pass_baseline_counts_unknown",
    "I-03 E5 basis contradicts the input": "d03_decision_input_contradicts_auto_apply_basis",
    "I-03 D3a diagnosed file is not the top cause": "d03_diagnosis_diagnosed_file_differs_from_top_cause",
    "I-03 D3b din diagnosed file differs from the Diagnosis": "d03_decision_input_diagnosed_file_differs_from_diagnosis",
    "I-04 D8a promoted on the baseline digest": "d08_release_promoted_on_baseline_digest",
    "I-04 D8b verified with a digest mismatch": "d08_release_verified_with_digest_mismatch",
    "I-04 D8c window passed without checks": "d08_release_window_passed_without_checks",
    "I-04 D8d rolled back to the candidate": "d08_release_rolled_back_to_candidate_digest",
    "I-04 D8e auto_apply on a REJECT decision": "d08_release_auto_apply_on_reject_decision",
    "I-05 D7a build inputs differ": "d07_release_build_input_differs_from_approval",
    "I-05 D7b binding diff differs": "d07_approval_binding_diff_differs_from_candidate",
    "I-05 D7c expired / stale authentication": "d07_approval_decided_after_expiry_stale_auth",
    "I-05 D7d forged requester copy": "d07_approval_requester_copy_forged",
    "I-05 D7e bound to a REJECT decision": "d07_approval_bound_to_reject_decision",
    "I-05 D7f consumed by another release": "d07_approval_consumed_by_other_release",
    "I-06 duplicate config unit, probes missing": "d13_run_context_config_bundle_duplicate_unit_probes_missing",
    "I-07 container in another run's namespace": "d06_gate_result_container_of_other_run",
    "I-07 stale release lease token": "d06_release_stale_lease_token",
    "I-08 E3 partial coverage claimed complete": "d04_gate_result_v3_pass_coverage_claimed_partial",
    "I-08 E4 foreign ruleset": "d04_gate_result_v3_pass_foreign_ruleset",
    "I-08 UNK1 unknown finding counts": "d04_gate_result_v3_pass_findings_unknown",
    "I-09 OBS1 no probes": "d08_observation_ok_without_declared_probes",
    "I-09 OBS2 telemetry required, metrics missing": "d08_run_context_telemetry_required_but_metrics_missing",
    "I-09 OBS3 foreign image": "d08_observation_ok_on_foreign_image",
    "I-09 OBS4 readiness ok without HTTP": "d08_observation_readiness_ok_without_http",
    "I-11 duplicate GateResult natural key": "d10_gate_result_duplicate_natural_key",
    "I-11 duplicate acting decision": "d10_decision_duplicate_acting",
    "I-12 B3 escalates on a glob": "d03_decision_b3_escalates_on_glob_sensitive_path",
    "I-13 class outside the namespace": "d01_gate_result_v0_pass_class_outside_namespace",
    "I-13 java root not namespace-scoped": "d02_project_spec_java_root_not_namespace_scoped",
    "I-14a study probes differ from the protocol": "d14_run_context_study_probes_differ_from_protocol",
    "I-14b scripted ordinal not by digest": "d14_patch_candidate_scripted_ordinal_not_by_digest",
    "I-14c scripted explanation names the fixture": "d14_patch_candidate_scripted_explanation_names_fixture",
    "I-15 D11a hard-coded 0 rate": "d11_snapshot_rate_value_contradicts_counts",
    "I-15 D11b rate above 1": "d11_snapshot_rate_above_one",
    "I-15 D11c unknown metric cited": "d11_snapshot_claim_cites_unknown_metric",
    "I-15 D11d verified claim on unavailable metric": "d11_snapshot_verified_claim_on_unavailable_metric",
    "I-16a V4 pass": "d01_gate_result_v4_pass",
    "M4 canary in kernel-v1": "d08_environment_compose_canary_in_v1",
    "M6 benchmark staging without lease": "d06_benchmark_execution_without_lease",
    "m3 option-like test id": "d01_run_context_option_like_test_id",
    "m8 runner summary disagrees with the XML": "d01_gate_result_v2_pass_reactor_summary_disagrees",
    "B1 run request differs from the context": "r_g1_run_request_differs_from_context",
}


def test_required_negative_cases_are_present():
    missing = {k: v for k, v in REQUIRED_NEGATIVES.items() if v not in INVALID}
    assert not missing, missing
    defects = {fx["defect"] for fx in INVALID.values()}
    assert {f"D{i}" for i in range(1, 15)} <= defects, sorted(defects)


# ================================================================================================ 4 reference checks
# PROPOSED reference implementations of code-checked invariants (02_domain_model.md). Each returns problems.
def check_ids_unique(objs: list[dict]) -> list[str]:
    """D10: ids are globally unique (writer-generated UUIDv7 / deterministic UUIDv5)."""
    seen: dict[str, str] = {}
    problems = []
    for o in objs:
        oid = o.get("id")
        if oid is None:
            continue
        if oid in seen:
            problems.append(f"duplicate id {oid}: {seen[oid]} and {o['kind']}")
        seen[oid] = o["kind"]
    return problems


def check_content_hashes(objs: list[dict]) -> list[str]:
    """S-G9/D10: content_sha256 == sha256(canonical_json_v1(object minus content_sha256))."""
    return [f"{o['kind']} {o.get('id')}: content_sha256 does not match its content"
            for o in objs if o.get("content_sha256") is not None and o["content_sha256"] != content_sha256(o)]


def check_pinned_refs(objs: list[dict]) -> list[str]:
    """S-G9: every pin (PinnedRef, ProjectSpecRef, copied *_sha256 of a referenced id) resolves and matches."""
    by_id = {o["id"]: o for o in objs if "id" in o}
    problems = []

    def expect(owner, what, target_id, sha, field="content_sha256"):
        target = by_id.get(target_id)
        if target is None:
            problems.append(f"{owner['kind']} {owner.get('id')}: {what} -> {target_id} does not resolve")
        elif target.get(field) != sha:
            problems.append(f"{owner['kind']} {owner.get('id')}: {what} pins a stale {field} of {target['kind']}")

    for o in objs:
        for path, node in walk(o):
            if path and isinstance(node, dict) and "id" in node and node.get("content_sha256") is not None:
                expect(o, to_pointer(path), node["id"], node["content_sha256"])
        for id_key, sha_key in (("run_context_id", "run_context_sha256"), ("decision_input_id", "decision_input_sha256")):
            if o.get(id_key) is not None and o.get(sha_key) is not None:
                expect(o, id_key, o[id_key], o[sha_key])
        if o["kind"] == "ResearchSnapshot":
            for p in o["parents"] + ([o["supersedes"]] if o["supersedes"] else []):
                expect(o, "parent", p["snapshot_id"], p["snapshot_sha256"], field="snapshot_sha256")
    return problems


def check_diagnosed_file_in_source_manifest(objs: list[dict]) -> list[str]:
    """D3: a diagnosed file is a production entry of the pinned SourceManifest with the same digest."""
    manifests = {o["manifest_sha256"]: o for o in objs if o["kind"] == "SourceManifest"}
    problems = []
    for o in objs:
        if o["kind"] == "DecisionInput":
            df, sm = o["diagnosis"]["diagnosed_file"], o["source_manifest_sha256"]
            if o["source_revision"] and sm != o["source_revision"]["source_manifest_sha256"]:
                problems.append(f"DecisionInput {o['id']}: manifest differs from its source_revision")
        elif o["kind"] == "Diagnosis":
            df, sm = o["diagnosed_file"], (o["source_revision"] or {}).get("source_manifest_sha256")
        else:
            continue
        if df is None:
            continue
        if o["kind"] == "Diagnosis" and (not o["causes"] or df["path"] != o["causes"][0]["path"]):
            problems.append(f"Diagnosis {o['id']}: diagnosed_file is not the rank-1 cause")
        manifest = manifests.get(sm)
        entry = {f["path"]: f for f in manifest["files"]}.get(df["path"]) if manifest else None
        if manifest is None:
            problems.append(f"{o['kind']} {o['id']}: no SourceManifest {sm}")
        elif entry is None:
            problems.append(f"{o['kind']} {o['id']}: {df['path']} is not in the SourceManifest")
        elif entry["class"] != "production" or entry["sha256"] != df["sha256"]:
            problems.append(f"{o['kind']} {o['id']}: {df['path']} is not the manifest's production file/digest")
    return problems


def _ts(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def check_approval_binding(objs: list[dict]) -> list[str]:
    """D7: binding hash recomputed and echoed; the binding equals the pinned candidate, decision, policy and run
    context; separation of duties against the Run row; the verdict is fresh and unexpired; a CONSUMED approval was
    consumed by exactly the Release that built the approved inputs."""
    w, problems = World(objs), []
    for a in w.kind("Approval"):
        b = a["binding"]
        if a["binding_sha256"] != sha256_hex(canonical_json_v1(b)):
            problems.append(f"Approval {a['id']}: binding_sha256 does not match the binding")
        if a["binding_sha256_seen"] is not None and a["binding_sha256_seen"] != a["binding_sha256"]:
            problems.append(f"Approval {a['id']}: the reviewer saw a different binding")
        if b["candidate"]["id"] != a["candidate_id"] or b["decision"]["id"] != a["decision_id"]:
            problems.append(f"Approval {a['id']}: binding names other objects than the approval")
        if a["reviewer"] is not None and a["reviewer"]["principal"] == a["run_requested_by"]:
            problems.append(f"Approval {a['id']}: separation of duties violated (reviewer requested the run)")
        if a["origin"] == "legacy_import":
            continue
        cand, dec, run = w.get(a["candidate_id"]), w.get(a["decision_id"]), w.run(a["run_id"])
        if cand is None or b["candidate_diff_sha256"] != cand["diff_sha256"]:
            problems.append(f"Approval {a['id']}: binding diff hash is not the candidate's diff_sha256")
        if dec is None or b["decision_input_sha256"] != dec["decision_input_sha256"] or \
                (b["policy_label"], b["policy_version_id"]) != (dec["policy"]["policy_label"], dec["policy"]["policy_version_id"]):
            problems.append(f"Approval {a['id']}: binding decision input / policy differ from the pinned Decision")
        elif {"escalate_decision": "ESCALATE", "release_mode_requires_approval": "AUTO_APPLY"}.get(a["request_reason"]) != dec["decision"]:
            problems.append(f"Approval {a['id']}: pinned Decision is {dec['decision']}, not approvable for {a['request_reason']}")
        if run is not None:
            if b["run_context_sha256"] != run["run_context_sha256"] or a["run_requested_by"] != run["requested_by"]:
                problems.append(f"Approval {a['id']}: binding/requester copy differs from the Run row")
            if a["reviewer"] is not None and a["reviewer"]["principal"] == run["requested_by"]:
                problems.append(f"Approval {a['id']}: separation of duties violated against Run.requested_by")
        if a["decided_at"] is not None and a["reviewer"] is not None:
            env = w.get(b["environment_id"])
            fresh = (env or {}).get("release_policy", {}).get("auth_freshness_s", 0)
            age = (_ts(a["decided_at"]) - _ts(a["reviewer"]["authn"]["auth_time"])).total_seconds()
            if not (_ts(a["decided_at"]) < _ts(a["expires_at"]) and 0 <= age <= fresh):
                problems.append(f"Approval {a['id']}: verdict after expiry or with stale authentication ({age:.0f} s)")
        if a["status"] == "CONSUMED":
            rels = [r for r in w.kind("Release") if r.get("approval_id") == a["id"]]
            if len(rels) != 1 or rels[0]["id"] != a["consumed_by_release_id"]:
                problems.append(f"Approval {a['id']}: not consumed by exactly the Release it names")
            elif (rels[0]["candidate_build"]["build_input_sha256"], rels[0]["baseline"]["image_digest"]) != (
                    b["build_input_sha256"], b["expected_baseline_digest"]):
                problems.append(f"Approval {a['id']}: the consuming Release built other inputs than the binding")
    return problems


def check_test_counts(objs: list[dict]) -> list[str]:
    """D1: TestCounts arithmetic (executed == passed + failed + errored; discovered >= executed + skipped) and the
    runner console summary agrees with the JUnit XML counts (m8 report-tampering cross-check)."""
    problems = []
    for g in (o for o in objs if o["kind"] == "GateResult"):
        ev = g.get("evidence") or {}
        c = ev.get("counts") if ev.get("type") == "test" else None
        if c and (c["executed"] != c["passed"] + c["failed"] + c["errored"]
                  or c["discovered"] < c["executed"] + c["skipped"]):
            problems.append(f"GateResult {g['id']}: inconsistent test counts {c}")
        s = ev.get("runner_summary") if c else None
        if s and (s["tests_run"], s["failures"], s["errors"], s["skipped"]) != (
                c["executed"] + c["skipped"], c["failed"], c["errored"], c["skipped"]):
            problems.append(f"GateResult {g['id']}: runner summary {s} disagrees with the JUnit XML counts")
    return problems


def protected_globs(adapter: dict, spec: dict) -> list[str]:
    """scope-v1 protected list: adapter defaults + adapter test roots + project extras + project test roots."""
    return sorted(set(adapter["default_protected"] + adapter["default_test_roots"] + spec["paths"]["extra_protected"]
                      + spec["paths"]["test_roots"]))


def build_input_sha256(manifest_sha: str, diff_sha: str, recipe_sha: str) -> str:
    """02_domain_model.md: CandidateBuild.build_input_sha256 (toolchain digests enter through recipe_sha256)."""
    return sha256_hex(canonical_json_v1({"source_manifest_sha256": manifest_sha, "diff_sha256": diff_sha,
                                         "recipe_sha256": recipe_sha}))


def check_derived_hashes(objs: list[dict]) -> list[str]:
    """Derived identities defined in 02_domain_model.md (manifest, patch_key, config bundle, admission, build input,
    snapshot)."""
    ctx = World(objs)
    problems = []
    for o in objs:
        k = o["kind"]
        if k == "SourceManifest" and (o["manifest_sha256"] != sha256_hex(canonical_json_v1(o["files"]))
                                      or o["file_count"] != len(o["files"])
                                      or o["total_bytes"] != sum(f["size_bytes"] for f in o["files"])):
            problems.append(f"SourceManifest {o['id']}: manifest identity")
        if k == "SourceManifest" and len({f["path"].lower() for f in o["files"]}) != len(o["files"]):
            problems.append(f"SourceManifest {o['id']}: paths not unique case-insensitively")
        if k == "PatchCandidate" and o["source_revision"] and (
                o["diff_sha256"] != o["diff"]["sha256"]
                or o["patch_key"] != sha256_hex(f"{o['source_revision']['source_manifest_sha256']}:{o['diff_sha256']}".encode())):
            problems.append(f"PatchCandidate {o['id']}: diff_sha256/patch_key")
        if k == "ProtocolVersion" and o["document_sha256"] != o["document"]["sha256"]:
            problems.append(f"ProtocolVersion {o['id']}: document_sha256 != document.sha256")
        if k == "RunContext":
            prov = o["provider"]
            if prov["max_calls_per_run"] > prov["diag_samples"] * (prov["max_retries"] + 1) + (prov["max_retries"] + 1):
                problems.append(f"RunContext {o['id']}: max_calls_per_run exceeds the bounded retry budget")
            manifest = ctx.get(o["source_manifest"]["id"])
            if manifest is None or o["source_revision"]["source_manifest_sha256"] != manifest["manifest_sha256"]:
                problems.append(f"RunContext {o['id']}: source_revision does not name the pinned SourceManifest")
            names = [c["name"] for c in o["config_bundle"]]
            if o["config_bundle_sha256"] != sha256_hex(canonical_json_v1([[c["name"], c["sha256"]] for c in o["config_bundle"]])):
                problems.append(f"RunContext {o['id']}: config_bundle_sha256")
            if names != sorted(set(names)):
                problems.append(f"RunContext {o['id']}: config_bundle names not unique and strictly sorted")
            spec, adapter = ctx.get(o["project_spec"]["id"]), ctx.adapter(o["adapter"])
            if spec is None or adapter is None:
                problems.append(f"RunContext {o['id']}: pinned ProjectSpec/TargetAdapterManifest missing")
                continue
            adm = o["admission"]
            if adm["protected_globs_sha256"] != sha256_hex(canonical_json_v1(protected_globs(adapter, spec))):
                problems.append(f"RunContext {o['id']}: admission.protected_globs_sha256 not derived")
            if adm["production_roots_sha256"] != sha256_hex(canonical_json_v1(sorted(spec["paths"]["production_roots"]))):
                problems.append(f"RunContext {o['id']}: admission.production_roots_sha256 not derived")
            if (adm["max_patch_bytes"], adm["max_patch_files"]) != (spec["paths"]["max_patch_bytes"], spec["paths"]["max_patch_files"]):
                problems.append(f"RunContext {o['id']}: admission limits differ from the ProjectSpec")
            probes = next((c for c in o["config_bundle"] if c["name"] == "probes"), None)
            if probes is None or probes["sha256"] != sha256_hex(canonical_json_v1(spec["health"]["probes"] if spec["health"] else [])):
                problems.append(f"RunContext {o['id']}: probes unit is not the hash of ProjectSpec.health.probes (D13)")
        if k == "Release" and o["origin"] != "legacy_import":
            cand, cb = ctx.get(o["candidate_id"]), o["candidate_build"]
            if cand is None or cb["build_input_sha256"] != build_input_sha256(
                    o["baseline"]["source_manifest_sha256"], cand["diff_sha256"], cb["recipe_sha256"]):
                problems.append(f"Release {o['id']}: build_input_sha256 not derived from manifest, diff and recipe")
        if k == "ResearchSnapshot" and o["snapshot_sha256"] != snapshot_sha256(o):
            problems.append(f"ResearchSnapshot {o['id']}: snapshot_sha256")
    return problems


# ------------------------------------------------------------------------------------- cross-object reference checks
class World:
    """Index of one fixture world (or one store snapshot) for cross-object checks."""

    def __init__(self, objs: list[dict]):
        self.objs = objs
        self.by_id = {o["id"]: o for o in objs if "id" in o}

    def get(self, oid):
        return self.by_id.get(oid)

    def kind(self, kind: str) -> list[dict]:
        return [o for o in self.objs if o["kind"] == kind]

    def adapter(self, ref: dict):
        return next((a for a in self.kind("TargetAdapterManifest") if a["adapter_id"] == ref["adapter_id"]
                     and a["adapter_version"] == ref["adapter_version"]), None)

    def context(self, run_id):
        return next((c for c in self.kind("RunContext") if c["run_id"] == run_id), None)

    def run(self, run_id):
        o = self.get(run_id)
        return o if o is not None and o["kind"] == "Run" else None


def glob_regex(glob: str) -> re.Pattern:
    """scope-v1 glob semantics: '**/' any directory prefix, '**' anything, '*' within a segment; case-insensitive."""
    out, i = "", 0
    while i < len(glob):
        if glob.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif glob.startswith("**", i):
            out, i = out + ".*", i + 2
        elif glob[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif glob[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(glob[i]), i + 1
    return re.compile(f"^{out}$", re.IGNORECASE)


def glob_match(path: str, globs: list[str]) -> str | None:
    return next((g for g in globs if glob_regex(g).match(path)), None)


REL_PATH_RE = re.compile(SCHEMAS["common.schema.json"]["$defs"]["RelPath"]["pattern"])


def _file_violation(path, change, tests, protected, roots, listed, lowered):
    """scope-v1 reports ONE violation per file: the first rule that applies, in this order."""
    if path.startswith("/"):
        return "absolute_path"
    if not REL_PATH_RE.match(path):
        return "path_traversal"
    by_change = {"rename": "rename_or_copy", "copy": "rename_or_copy", "symlink": "symlink", "binary": "binary_patch",
                 "mode_change": "mode_change"}
    if change in by_change:
        return by_change[change]
    if glob_match(path, tests):
        return "test_path"
    if glob_match(path, protected):
        return "protected_path"
    if not glob_match(path, roots):
        return "outside_production_roots"
    if change in ("modify", "delete") and path not in listed:
        return "not_in_manifest"
    if change == "add" and path.lower() in lowered:
        return "case_collision"
    return None


def admit_scope_v1(cand: dict, spec: dict, adapter: dict, manifest: dict, admission: dict) -> tuple[str, set[str]]:
    """Reference scope-v1 admission (D2): recomputed status and violated rules for one PatchCandidate."""
    if cand["parsed"] is None:
        return "inadmissible", {"malformed_diff"}
    tests = adapter["default_test_roots"] + spec["paths"]["test_roots"]
    protected = protected_globs(adapter, spec)
    listed = {f["path"] for f in manifest["files"]}
    lowered = {p.lower() for p in listed}
    rules: set[str] = set()
    for f in cand["parsed"]["files"]:
        rules.add(_file_violation(f["path"], f["change"], tests, protected, spec["paths"]["production_roots"], listed, lowered))
    rules.discard(None)
    if cand["parsed"]["file_count"] > admission["max_patch_files"]:
        rules.add("too_many_files")
    if cand["parsed"]["diff_bytes"] > admission["max_patch_bytes"]:
        rules.add("too_large")
    return ("inadmissible" if rules else "admissible"), rules


def check_admission_recomputed(objs: list[dict]) -> list[str]:
    """D2: scope-v1 is recomputed from the pinned ProjectSpec, TargetAdapterManifest and SourceManifest of the run's
    RunContext and must equal the recorded scope; an inadmissible candidate never has an executed GateResult."""
    w, problems = World(objs), []
    for c in w.kind("PatchCandidate"):
        if c["origin"] == "legacy_import":
            continue
        ctx = w.context(c["run_id"])
        if ctx is None:
            problems.append(f"PatchCandidate {c['id']}: no RunContext for its run")
            continue
        spec, adapter, manifest = w.get(ctx["project_spec"]["id"]), w.adapter(ctx["adapter"]), w.get(ctx["source_manifest"]["id"])
        if None in (spec, adapter, manifest):
            problems.append(f"PatchCandidate {c['id']}: pinned spec/adapter/manifest missing")
            continue
        status, rules = admit_scope_v1(c, spec, adapter, manifest, ctx["admission"])
        recorded = {v["rule"] for v in c["scope"]["violations"]}
        if status != c["scope"]["status"] or rules != recorded:
            problems.append(f"PatchCandidate {c['id']}: scope {c['scope']['status']} {sorted(recorded)} but scope-v1 "
                            f"gives {status} {sorted(rules)}")
        if c["scope"]["status"] == "inadmissible":
            for g in w.kind("GateResult"):
                if g["subject"].get("candidate_id") == c["id"] and (
                        g["status"] != "not_run" or (g["not_run_because"] or {}).get("code") != "inadmissible_candidate"):
                    problems.append(f"GateResult {g['id']}: inadmissible candidate {c['id']} was executed")
    return problems


def _counts(g: dict) -> dict | None:
    ev = g.get("evidence") or {}
    return ev.get("counts") if ev.get("type") == "test" else None


def check_gate_bindings(objs: list[dict]) -> list[str]:
    """D1: decision inputs pin the candidate's own latest result per gate; baseline comparisons pin the same run's
    baseline result and copy it exactly; V2 never executes less than the baseline; V1 runs the planned reproducers;
    Run.baseline pins a reproducing baseline."""
    w, problems = World(objs), []
    latest: dict[tuple, int] = {}
    for g in w.kind("GateResult"):
        key = (g["run_id"], g["subject"]["type"], g["subject"].get("candidate_id"), g["gate_id"])
        latest[key] = max(latest.get(key, 0), g["attempt"])
    for din in w.kind("DecisionInput"):
        if din["contract"] != "din-1":
            continue
        for gate, slot in din["gates"].items():
            if slot is None:
                continue
            g = w.get(slot["gate_result"]["id"])
            if g is None or g["kind"] != "GateResult":
                problems.append(f"DecisionInput {din['id']}: {gate} pin does not resolve to a GateResult")
                continue
            if (g["run_id"], g["subject"], g["gate_id"]) != (din["run_id"], {"type": "candidate", "candidate_id": din["candidate"]["id"]}, gate):
                problems.append(f"DecisionInput {din['id']}: {gate} pins {g['id']}, which is not this candidate's {gate}")
            if slot["status"] != g["status"]:
                problems.append(f"DecisionInput {din['id']}: {gate} status {slot['status']} differs from the pinned {g['status']}")
            if g["attempt"] != latest[(g["run_id"], g["subject"]["type"], g["subject"].get("candidate_id"), g["gate_id"])]:
                problems.append(f"DecisionInput {din['id']}: {gate} pins a superseded attempt")
    for g in w.kind("GateResult"):
        ev = g.get("evidence") or {}
        bc = ev.get("baseline_comparison") if ev.get("type") == "test" else None
        if bc:
            b = w.get(bc["baseline_gate_result"]["id"])
            if b is None or b["kind"] != "GateResult" or b["subject"]["type"] != "baseline" or \
                    (b["run_id"], b["gate_id"]) != (g["run_id"], g["gate_id"]):
                problems.append(f"GateResult {g['id']}: baseline_comparison does not pin this run's baseline {g['gate_id']}")
            else:
                bcounts = _counts(b) or {}
                copies = (bc["baseline_status"], bc["baseline_reason_code"], bc["baseline_executed"], bc["baseline_skipped"])
                if copies != (b["status"], b["reason_code"], bcounts.get("executed"), bcounts.get("skipped")):
                    problems.append(f"GateResult {g['id']}: baseline_comparison copies differ from the pinned baseline")
        if g["subject"]["type"] == "candidate" and g["status"] == "pass" and g["origin"] != "legacy_import":
            c = _counts(g)
            if g["gate_id"] == "V2" and bc and c:
                if bc["baseline_executed"] is None or c["executed"] < bc["baseline_executed"]:
                    problems.append(f"GateResult {g['id']}: V2 executed {c['executed']} < baseline {bc['baseline_executed']}")
                if bc["baseline_skipped"] is None or bc["skipped_increase"] != max(0, c["skipped"] - bc["baseline_skipped"]):
                    problems.append(f"GateResult {g['id']}: skipped_increase not derived from the counts")
            if g["gate_id"] == "V1":
                ctx = w.context(g["run_id"])
                plan = next((p for p in (ctx or {}).get("gates", []) if p["gate_id"] == "V1"), None)
                if plan is None or set(ev.get("required_test_ids", [])) != set(plan["required_test_ids"]):
                    problems.append(f"GateResult {g['id']}: V1 required tests differ from the RunContext V1 plan")
    want = {"v1": ("V1", "fail", "tests_failed"), "v2": ("V2", "pass", "ok"), "v3": ("V3", "pass", "ok")}
    for r in w.kind("Run"):
        if r["origin"] == "legacy_import" or not r["baseline"]:
            continue
        for slot, (gate, status, reason) in want.items():
            g = w.get(r["baseline"][slot]["id"])
            ok = (g is not None and g["kind"] == "GateResult" and g["subject"]["type"] == "baseline"
                  and (g["run_id"], g["gate_id"], g["status"], g["reason_code"]) == (r["id"], gate, status, reason))
            if ok and gate == "V3":
                ok = (g.get("evidence") or {}).get("coverage_complete") is True
            if not ok:
                problems.append(f"Run {r['id']}: baseline.{slot} is not this run's reproducing baseline {gate}")
    return problems


def check_decision_recomputes(objs: list[dict]) -> list[str]:
    """D3 and B3: a din-1 B3 decision is the scope precheck plus pipeline/decide.py decide-v1 over the pinned inputs;
    the basis equals the derived facts; DinPatch/DinDiagnosis equal the pinned objects; DinConfig is the literal
    decide-v1 config named by the policy label."""
    _sensitive_match, decide, policy_version = DECIDE_V1._sensitive_match, DECIDE_V1.decide, DECIDE_V1.policy_version
    w, problems = World(objs), []
    for din in w.kind("DecisionInput"):
        if din["contract"] != "din-1":
            continue
        cand, ctx = w.get(din["candidate"]["id"]), w.context(din["run_id"])
        if cand is not None:
            parsed = cand["parsed"] or {"files": [], "diff_lines": 0}
            if (din["patch"]["files_touched"], din["patch"]["diff_lines"], din["patch"]["scope_status"], din["patch"]["diff_sha256"]) != (
                    [f["path"] for f in parsed["files"]], parsed["diff_lines"], cand["scope"]["status"], cand["diff_sha256"]):
                problems.append(f"DecisionInput {din['id']}: DinPatch differs from the pinned PatchCandidate")
        pinned = w.get((din["diagnosis"]["diagnosis"] or {}).get("id"))
        if pinned is not None and din["diagnosis"]["diagnosed_file"] != pinned["diagnosed_file"]:
            problems.append(f"DecisionInput {din['id']}: diagnosed_file differs from the pinned Diagnosis")
        if ctx is None or din["source_manifest_sha256"] != ctx["source_revision"]["source_manifest_sha256"]:
            problems.append(f"DecisionInput {din['id']}: source manifest differs from RunContext(run_id)")
        for dec in (d for d in w.kind("Decision") if d["decision_input_id"] == din["id"] and d["acting"]):
            if ctx is not None and dec["policy"] != ctx["policy"]:
                problems.append(f"Decision {dec['id']}: acting policy differs from RunContext.policy")
        cfg = din["config"]
        if cfg["sensitive_paths_sha256"] != sha256_hex(canonical_json_v1(sorted(cfg["sensitive_paths"]))):
            problems.append(f"DecisionInput {din['id']}: sensitive_paths_sha256 is not the hash of sensitive_paths")
    for dec in w.kind("Decision"):
        pol = dec["policy"]
        if dec["origin"] == "legacy_import" or pol["implementation"] != "decide-v1" or pol["input_contract"] != "din-1":
            continue
        din = w.get(dec["decision_input_id"])
        if din is None:
            problems.append(f"Decision {dec['id']}: DecisionInput missing")
            continue
        cfg = {"max_diff_lines": din["config"]["max_diff_lines"], "sensitive_paths": din["config"]["sensitive_paths"]}
        material = json.dumps({"max_diff_lines": cfg["max_diff_lines"], "sensitive_paths": sorted(cfg["sensitive_paths"])},
                              sort_keys=True).encode()
        if pol["policy_label"] != f"B3:{policy_version(cfg)}" or pol["config_sha256"] != sha256_hex(material):
            problems.append(f"Decision {dec['id']}: policy label/config hash is not decide-v1 over DinConfig")
        gates = {g: {"status": din["gates"][g]["status"]} for g in GATES}
        gates["V3"]["new_findings"] = (None if din["v3_new_findings"] is None
                                       else [{"severity": f["severity"]} for f in din["v3_new_findings"]])
        resolved = din["diagnosis"]["resolution"] == "in_manifest_production" and din["diagnosis"]["diagnosed_file"]
        diagnosed = din["diagnosis"]["diagnosed_file"]["path"] if resolved else None
        files = din["patch"]["files_touched"]
        got = decide(gates, {"provider_mode": din["diagnosis"]["diag_mode"], "causes": [{"rank": 1, "file": diagnosed}],
                             "samples_disagree": din["diagnosis"]["samples_disagree"]},
                     {"files_touched": files, "diff_lines": din["patch"]["diff_lines"]}, cfg)
        if din["patch"]["scope_status"] == "inadmissible":
            expected_ok = (dec["tier"], dec["decision"]) == ("high", "REJECT") == (got.tier, got.decision) and \
                all(r["code"] == "inadmissible_candidate" for r in dec["reasons"])
        else:
            expected_ok = (dec["tier"], dec["decision"], [r["text"] for r in dec["reasons"]]) == (got.tier, got.decision, list(got.reasons))
        if not expected_ok:
            problems.append(f"Decision {dec['id']}: recomputed {got.tier}/{got.decision} differs from the stored verdict")
        nf = din["v3_new_findings"]
        derived = {
            "gate_statuses": {g: din["gates"][g]["status"] for g in GATES}, "scope_status": din["patch"]["scope_status"],
            "diagnosed_file_resolved": bool(resolved),
            "outside_diagnosed_file": None if diagnosed is None else any(f != diagnosed for f in files),
            "sensitive_path_touched": any(_sensitive_match(f, cfg["sensitive_paths"]) for f in files),
            "diff_within_limit": din["patch"]["diff_lines"] <= cfg["max_diff_lines"],
            "samples_disagree": din["diagnosis"]["samples_disagree"],
            "new_findings": ({"low": None, "high": None} if nf is None else
                             {"low": sum(f["severity_class"] == "low" for f in nf), "high": sum(f["severity_class"] == "high" for f in nf)})}
        if dec["basis"] != derived:
            bad = sorted(k for k in derived if dec["basis"].get(k) != derived[k])
            problems.append(f"Decision {dec['id']}: basis differs from the facts derived from its DecisionInput: {bad}")
    return problems


def check_release_consistency(objs: list[dict]) -> list[str]:
    """D8: PROMOTED/ROLLED_BACK digests, a complete health window of ok observations of this release, a matching
    acting decision, and a deploy-allowed context."""
    w, problems = World(objs), []
    for r in w.kind("Release"):
        if r["origin"] == "legacy_import":
            continue
        for v in (r.get("verification"), (r.get("rollback") or {}).get("verification")):
            if v and v["verified"] and v["running_digest"] != v["expected_digest"]:
                problems.append(f"Release {r['id']}: verified although running != expected digest")
        if r["status"] == "PROMOTED":
            v, img = r["verification"], r["candidate_build"]["image_digest"]
            if not (v and v["expected_digest"] == img == v["running_digest"]):
                problems.append(f"Release {r['id']}: PROMOTED but the candidate image was not the verified running image")
        hw = r.get("health_window")
        ctx = w.context(r["run_id"])
        if hw and hw["verdict"] == "passed":
            need = -(-hw["window_s"] // hw["interval_s"])
            if not (hw["checks_done"] == len(hw["observation_ids"]) >= need):
                problems.append(f"Release {r['id']}: health window has {hw['checks_done']} checks, needs {need}")
            for oid in hw["observation_ids"]:
                ob = w.get(oid)
                if ob is None or ob["kind"] != "Observation" or ob["release_id"] != r["id"] or ob["verdict"] != "ok":
                    problems.append(f"Release {r['id']}: window observation {oid} is not an ok Observation of this release")
            if ctx and (hw["window_s"], hw["interval_s"]) != (ctx["release"]["health_window_s"], ctx["release"]["check_interval_s"]):
                problems.append(f"Release {r['id']}: health window differs from RunContext.release")
        if r["status"] == "ROLLED_BACK":
            rb = r["rollback"] or {}
            v = rb.get("verification") or {}
            if not (rb.get("target_digest") == r["baseline"]["image_digest"] == v.get("expected_digest") == v.get("running_digest")):
                problems.append(f"Release {r['id']}: ROLLED_BACK but the baseline image was not the verified running image")
        dec = w.get(r["decision_id"])
        allowed = {"auto_apply": {"AUTO_APPLY"}, "approved": {"AUTO_APPLY", "ESCALATE"}}[r["basis"]]
        if dec is None or dec["kind"] != "Decision" or not dec["acting"] or dec["candidate_id"] != r["candidate_id"] \
                or dec["decision"] not in allowed:
            problems.append(f"Release {r['id']}: decision_id is not an acting {sorted(allowed)} decision of the candidate")
        if ctx is None or not ctx["release"] or not ctx["release"]["deploy_allowed"]:
            problems.append(f"Release {r['id']}: RunContext(run_id) does not allow deployment")
    return problems


def check_lease_fencing(objs: list[dict]) -> list[str]:
    """D6: resource names inside the run's namespace; a Release is fenced by a release job of its own run and by a
    token that is not newer than the lease and equals its cutover events; benchmark staging holds a lease too."""
    w, problems = World(objs), []
    leases = {l["environment_id"]: l for l in w.kind("EnvironmentLease")}
    for g in w.kind("GateResult"):
        ctx = w.context(g["run_id"])
        if g.get("runner") and g["origin"] != "legacy_import" and (
                ctx is None or not g["runner"]["container_name"].startswith(ctx["resource_namespace"] + "-")):
            problems.append(f"GateResult {g['id']}: container {g['runner']['container_name']} outside the run namespace")
    for r in w.kind("Release"):
        if r["origin"] == "legacy_import" or not r["lease"]:
            continue
        job, lease = w.get(r["lease"]["job_id"]), leases.get(r["environment_id"])
        if job is None or job["kind"] != "Job" or job["job_kind"] not in ("release.execute", "release.reconcile") or \
                (job["payload"]["run_id"], job["payload"]["candidate_id"]) != (r["run_id"], r["candidate_id"]):
            problems.append(f"Release {r['id']}: lease.job_id is not a release job of this run and candidate")
        tok = r["lease"]["environment_lease_token"]
        if lease is None or tok > lease["token"]:
            problems.append(f"Release {r['id']}: lease token {tok} is not covered by the EnvironmentLease")
        for e in w.kind("Event"):
            if e["event_type"] == "release.cutover_intent" and (e["subject"] or {}).get("id") == r["id"] and e["lease_token"] != tok:
                problems.append(f"Release {r['id']}: token {tok} differs from its cutover intent token {e['lease_token']}")
    kinds = {"release.execute": "release_execute", "release.reconcile": "release_reconcile", "benchmark.stage": "benchmark_stage"}
    for l in w.kind("EnvironmentLease"):
        job = w.get(l["holder_job_id"])
        if job is not None and kinds.get(job["job_kind"]) != l["holder_kind"]:
            problems.append(f"EnvironmentLease {l['id']}: holder_kind {l['holder_kind']} but the holder is {job['job_kind']}")
    for b in w.kind("BenchmarkExecution"):
        if b["origin"] == "legacy_import":
            continue
        lease = leases.get(b["environment_id"])
        if lease is None or b["lease_token"] is None or b["lease_token"] > lease["token"]:
            problems.append(f"BenchmarkExecution {b['id']}: staged without a covering environment lease")
    return problems


def check_scan_consistency(objs: list[dict]) -> list[str]:
    """D4: coverage recomputed from the counts and path-set hashes, the pinned ruleset and scanner version, and the
    candidate's baseline count equal to the run's baseline scan."""
    w, problems = World(objs), []
    for g in w.kind("GateResult"):
        ev = g.get("evidence") or {}
        if ev.get("type") != "scan" or g["origin"] == "legacy_import":
            continue
        complete = (ev["files_scanned"] == ev["files_expected"] and ev["scanned_paths_sha256"] is not None
                    and ev["scanned_paths_sha256"] == ev["expected_paths_sha256"] and ev["changed_files_unscanned"] == [])
        if ev["coverage_complete"] != complete:
            problems.append(f"GateResult {g['id']}: coverage_complete is not derived from the counts and path sets")
        ctx = w.context(g["run_id"])
        rules = next((c["sha256"] for c in (ctx or {}).get("config_bundle", []) if c["name"] == "scanner_rules"), None)
        if ev["ruleset_sha256"] != rules:
            problems.append(f"GateResult {g['id']}: ruleset is not RunContext config_bundle[scanner_rules]")
        adapter = w.adapter(ctx["adapter"]) if ctx else None
        if adapter is None or ev["scanner_version"] != adapter["scan"]["scanner_version"]:
            problems.append(f"GateResult {g['id']}: scanner version differs from the adapter manifest")
        run = w.run(g["run_id"])
        if g["subject"]["type"] == "candidate" and run and run["baseline"]:
            base = w.get(run["baseline"]["v3"]["id"])
            if base is None or ev["baseline_findings"] != (base.get("evidence") or {}).get("patched_findings"):
                problems.append(f"GateResult {g['id']}: baseline_findings differ from the run's baseline V3")
    return problems


def check_observation_consistency(objs: list[dict]) -> list[str]:
    """D8/D6: an ok Observation checked every declared probe, saw the expected image, and had telemetry when the
    release requires it."""
    w, problems = World(objs), []
    for ob in w.kind("Observation"):
        if ob["origin"] == "legacy_import":
            continue
        ctx = w.context(ob["run_id"]) if ob.get("run_id") else None
        spec = w.get(ctx["project_spec"]["id"]) if ctx else max(
            (s for s in w.kind("ProjectSpec") if s["project_id"] == ob["project_id"]), key=lambda s: s["spec_version"], default=None)
        declared = {p["probe_id"] for p in ((spec or {}).get("health") or {}).get("probes", [])}
        if {p["probe_id"] for p in ob["probes"]} != declared:
            problems.append(f"Observation {ob['id']}: probe results do not cover exactly the declared probes")
        if ob["verdict"] == "ok":
            t = ob["target"]
            if t["running_image_digest"] != t["expected_image_digest"]:
                problems.append(f"Observation {ob['id']}: ok while a foreign image is running")
            if ctx and (ctx["release"] or {}).get("telemetry_required") and ob["observer"] in ("release_monitor", "smoke", "reconciler") \
                    and not (ob["metrics"] and ob["metrics"].get("available")):
                problems.append(f"Observation {ob['id']}: ok without available metrics although telemetry is required")
    return problems


def check_natural_keys_unique(objs: list[dict]) -> list[str]:
    """D10: the UNIQUE constraints P04 must create (02_domain_model.md), checked over a fixture world."""
    terminal_release = {"PROMOTED", "ROLLED_BACK", "ABORTED", "UNVERIFIED"}
    keys = {
        "GateResult": lambda o: (o["run_id"], o["subject"]["type"], o["subject"].get("candidate_id"), o["gate_id"], o["attempt"]),
        "Decision": lambda o: o["candidate_id"] if o["acting"] else None,
        "DecisionInput": lambda o: (o["candidate"]["id"], o["contract"]),
        "Approval": lambda o: o["decision_id"] if o["status"] in ("PENDING", "APPROVED") else None,
        "LlmCall": lambda o: (o["run_id"], o["stage"], o["sample_index"], o["attempt_no"]),
        "PatchCandidate": lambda o: (o["run_id"], o["ordinal"]),
        "Job": lambda o: (o["tenant_id"], o["job_kind"], o["idempotency_key"]),
        "Event": lambda o: (o["stream"]["type"], o["stream"]["id"], o["stream_seq"]),
        "Run": lambda o: (o["tenant_id"], o["requested_by"], o["request_key"]) if o["request_key"] else None,
        "Diagnosis": lambda o: o["run_id"],
        "RunContext": lambda o: o["run_id"],
    }
    seen: dict[tuple, str] = {}
    problems = []

    def claim(kind, key, oid):
        if key is None:
            return
        if (kind, key) in seen:
            problems.append(f"{kind} {oid}: duplicate natural key {key} (also {seen[(kind, key)]})")
        seen[(kind, key)] = oid

    for o in objs:
        if o["kind"] in keys:
            claim(o["kind"], keys[o["kind"]](o), o["id"])
        if o["kind"] == "Run" and o["incident_id"] and o["status"] not in ("COMPLETED", "FAILED", "CANCELLED"):
            claim("Run(active incident)", o["incident_id"], o["id"])
        if o["kind"] == "Approval" and o.get("consumed_by_release_id"):
            claim("Approval.consumed_by", o["consumed_by_release_id"], o["id"])
        if o["kind"] == "Release":
            claim("Release(candidate, environment)", (o["candidate_id"], o["environment_id"]), o["id"])
            if o["origin"] != "legacy_import":
                claim("Release(run)", o["run_id"], o["id"])
            if o["status"] not in terminal_release:
                claim("Release(active environment)", o["environment_id"], o["id"])
    return problems


def check_spec_adapter_binding(objs: list[dict]) -> list[str]:
    """A ProjectSpec binds only commands its pinned adapter declares and capabilities it has (health, deploy)."""
    w, problems = World(objs), []
    for spec in w.kind("ProjectSpec"):
        adapter = w.adapter(spec["adapter"])
        if adapter is None:
            problems.append(f"ProjectSpec {spec['id']}: pinned adapter missing")
            continue
        ids = {c["command_id"] for c in adapter["commands"]}
        unknown = sorted(v for v in spec["commands"].values() if v is not None and v not in ids)
        if unknown:
            problems.append(f"ProjectSpec {spec['id']}: commands {unknown} are not in the adapter manifest")
        if spec["health"] is not None and not adapter["capabilities"]["health"]:
            problems.append(f"ProjectSpec {spec['id']}: health contract without adapter capability health")
        for env_id in spec["environment_ids"]:
            env = w.get(env_id)
            if env is not None and env["deploy_mode"] != "none" and not adapter["capabilities"]["deploy"]:
                problems.append(f"Environment {env_id}: deploy_mode {env['deploy_mode']} but the adapter cannot deploy")
    return problems


def check_protocol_config_pins(objs: list[dict]) -> list[str]:
    """D13/D14: a study RunContext carries the protocol's frozen config units unless a deviation covers the run."""
    w, problems = World(objs), []
    for pv in w.kind("ProtocolVersion"):
        covered = {rid for d in w.kind("ProtocolDeviation") if d["protocol_sha256"] == pv["document_sha256"]
                   for rid in d["affected_run_ids"]}
        for ctx in w.kind("RunContext"):
            tag = ctx.get("research_tag")
            if not tag or tag["protocol_sha256"] != pv["document_sha256"] or ctx["run_id"] in covered:
                continue
            units = {c["name"]: c["sha256"] for c in ctx["config_bundle"]}
            for pin in pv["config_pins"]:
                if units.get(pin["name"]) != pin["sha256"]:
                    problems.append(f"RunContext {ctx['id']}: {pin['name']} differs from protocol {pv['protocol_id']}")
    return problems


def check_scripted_ordinals(objs: list[dict]) -> list[str]:
    """D14: scripted candidates are ordered by diff_sha256, never by evaluator-only fixture names."""
    w, problems, runs = World(objs), [], {}
    for c in w.kind("PatchCandidate"):
        if c["producer"]["provider_mode"] == "scripted" and c["origin"] != "legacy_import":
            runs.setdefault(c["run_id"], []).append(c)
    for cands in runs.values():
        for rank, c in enumerate(sorted(cands, key=lambda c: c["diff_sha256"]), start=1):
            if c["ordinal"] != rank:
                problems.append(f"PatchCandidate {c['id']}: scripted ordinal {c['ordinal']} is not its diff_sha256 rank {rank}")
    return problems


def check_snapshot_metrics(objs: list[dict]) -> list[str]:
    """D11: an available rate equals numerator/denominator; claims cite known metrics; verified claims cite only
    available metrics."""
    w, problems = World(objs), []
    for s in w.kind("ResearchSnapshot"):
        metrics = {m["metric_id"]: m for m in s.get("metrics", [])}
        for p in s["parents"]:
            parent = w.get(p["snapshot_id"])
            for m in (parent or {}).get("metrics", []):
                metrics.setdefault(m["metric_id"], m)
        for m in s.get("metrics", []):
            if m["status"] == "available" and m["unit"] in ("rate", "probability") and m["denominator"]:
                if m["numerator"] > m["denominator"] or abs(m["value"] - m["numerator"] / m["denominator"]) > 1e-9:
                    problems.append(f"ResearchSnapshot {s['id']}: {m['metric_id']} value differs from numerator/denominator")
        for cl in s.get("claims", []):
            for mid in cl["metric_ids"]:
                if mid not in metrics:
                    problems.append(f"ResearchSnapshot {s['id']}: claim {cl['claim_id']} cites unknown metric {mid}")
                elif cl["status"] == "verified" and metrics[mid]["status"] != "available":
                    problems.append(f"ResearchSnapshot {s['id']}: verified claim {cl['claim_id']} cites unavailable {mid}")
    return problems


def check_run_request_bound(objs: list[dict]) -> list[str]:
    """API-2: the frozen RunContext honours the caller's recorded request."""
    w, problems = World(objs), []
    for r in w.kind("Run"):
        if r["origin"] == "legacy_import" or not r["request"] or not r["run_context_id"]:
            continue
        ctx, req = w.get(r["run_context_id"]), r["request"]
        if ctx is None:
            continue
        got = (r["purpose"], ctx["provider"]["diag_mode"], ctx["provider"]["patch_mode"], ctx["provider"]["model"],
               ctx["provider"]["n_patches"], (ctx["research_tag"] or {}).get("protocol_sha256"))
        want = (ctx["purpose"], req["diag_mode"], req["patch_mode"], req["model"], req["n_patches"], req["research_protocol_sha256"])
        if got != want:
            problems.append(f"Run {r['id']}: RunContext {ctx['id']} does not match the recorded request")
    return problems


REFERENCE_CHECKS = {
    "ids_unique": check_ids_unique, "content_hashes": check_content_hashes, "pinned_refs": check_pinned_refs,
    "diagnosed_file_in_source_manifest": check_diagnosed_file_in_source_manifest,
    "approval_binding": check_approval_binding, "test_counts": check_test_counts,
    "derived_hashes": check_derived_hashes, "admission_recomputed": check_admission_recomputed,
    "gate_bindings": check_gate_bindings, "decision_recomputes": check_decision_recomputes,
    "release_consistency": check_release_consistency, "lease_fencing": check_lease_fencing,
    "scan_consistency": check_scan_consistency, "observation_consistency": check_observation_consistency,
    "natural_keys_unique": check_natural_keys_unique, "protocol_config_pins": check_protocol_config_pins,
    "scripted_ordinals": check_scripted_ordinals, "snapshot_metrics": check_snapshot_metrics,
    "run_request_bound": check_run_request_bound, "spec_adapter_binding": check_spec_adapter_binding}
LOCAL_CHECKS = ("ids_unique", "content_hashes", "pinned_refs", "test_counts", "derived_hashes")


@pytest.mark.parametrize("check", sorted(REFERENCE_CHECKS))
def test_valid_fixture_world_passes_reference_check(check):
    world = [fx["instance"] for fx in CORE.values()]
    assert REFERENCE_CHECKS[check](world) == []


@pytest.mark.parametrize("fid", sorted(SNAPSHOTS))
def test_lifecycle_snapshot_passes_local_reference_checks(fid):
    world = [fx["instance"] for fx in CORE.values()] + [VALID[fid]["instance"]]
    for check in LOCAL_CHECKS:
        assert REFERENCE_CHECKS[check](world) == [], check


X_INVARIANT_OWNERS = json.loads(Path(__file__).with_name("x_invariant_owners.json").read_text(encoding="utf-8"))
OWNER_RE = re.compile(r"^(reference_check:[a-z_]+|db_constraint:P(0[3-9]|1[0-9]):[a-z0-9.-]+|"
                      r"planned:P(0[3-9]|1[0-9]):[a-z0-9.-]+|contract_test:test_[a-z0-9_]+)$")


def _all_x_invariants() -> list[tuple[str, str]]:
    out = []
    for name, doc in SCHEMAS.items():
        for _, node in walk(doc):
            if isinstance(node, dict):
                out += [(name, text) for text in node.get("x-invariants", [])]
    return out


def test_every_x_invariant_is_owned():
    """I-17: no prose-only invariant. Each x-invariants string has exactly one owner: an executable reference check
    here (which has negative fixtures), an existing contract test, or a named DB constraint / code check of a later
    package (P03-P19) with a planned test id. New invariants fail this test until they are owned."""
    entries = X_INVARIANT_OWNERS["entries"]
    mapped = [(e["schema"], e["invariant"]) for e in entries]
    assert len(mapped) == len(set(mapped)), "duplicate owner entries"
    actual = _all_x_invariants()
    assert sorted(set(actual) - set(mapped)) == [], "unowned x-invariants"
    assert sorted(set(mapped) - set(actual)) == [], "stale owner entries"
    negative_checks = {fx["expected_failure"]["check"] for fx in INVALID.values()
                       if fx["expected_failure"]["type"] == "reference_check"}
    tests_here = {n for n in globals() if n.startswith("test_")}
    tests_profiles = (Path(__file__).with_name("test_profiles_policies_adapters_v1.py")).read_text(encoding="utf-8")
    for e in entries:
        assert OWNER_RE.match(e["owner"]), e
        kind, _, name = e["owner"].partition(":")
        if kind == "reference_check":
            assert name in REFERENCE_CHECKS and name in negative_checks, e
        if kind == "contract_test":
            assert name in tests_here or f"def {name}(" in tests_profiles, e


def test_every_reference_check_has_a_negative_fixture():
    used = {fx["expected_failure"]["check"] for fx in INVALID.values()
            if fx["expected_failure"]["type"] == "reference_check"}
    assert used == set(REFERENCE_CHECKS)


# ================================================================================================ 5 legacy mapping
# PROPOSED reference importer for 02_domain_model.md section 7 (results/evidence.jsonl schema 1/2 -> kernel).
# P04 owns the real importer; this one exists to prove the mapping produces schema-valid kernel objects.
LEGACY_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, BASE_URI + "legacy-import")
LEGACY_BY = "legacy:evidence-jsonl"


def legacy_id(type_: str, *keys: str) -> str:
    """Deterministic UUIDv5 for imported objects (keyed by (run_id, candidate_id): candidate ids collide)."""
    return str(uuid.uuid5(LEGACY_NAMESPACE, "\x1f".join((type_, *keys))))


LEGACY_TENANT = legacy_id("tenant", "autoimmune-lab")
LEGACY_PROJECT = legacy_id("project", "order-service")
LEGACY_ENVIRONMENT = legacy_id("environment", "lab")


class LegacyQuarantine(Exception):
    pass


def normalise_ts(ts: str) -> str:
    dt = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


def _seal(obj: dict) -> dict:
    obj["content_sha256"] = content_sha256(obj)
    return obj


def _pin(obj: dict) -> dict:
    return {"id": obj["id"], "content_sha256": obj["content_sha256"]}


def _envelope(kind: str, oid: str, ts: str, legacy: dict, *, run: str | None, cas: bool = False,
              insert_only: bool = True, source: bool = True) -> dict:
    env = {"kind": kind, "schema_version": 1, "id": oid, "tenant_id": LEGACY_TENANT, "project_id": LEGACY_PROJECT}
    if run is not None:
        env["run_id"] = run
    env.update({"created_at": ts, "created_by": LEGACY_BY, "origin": "legacy_import", "legacy": legacy})
    if source:
        env["source_revision"] = None
    if insert_only:
        env["content_sha256"] = None
    if cas:
        env.update({"version": 1, "updated_at": ts})
    return env


def _legacy_block(src: dict, row: dict | None, flags, **over) -> dict:
    block = {"source_file": src["file"], "source_sha256": src["sha256"], "line_no": src.get("line_no"),
             "line_sha256": src.get("line_sha256"), "evidence_schema_version": src.get("schema_version"),
             "run_id": src["run_id"], "candidate_id": row["candidate_id"] if row else None,
             "original_timestamp": row["timestamp"] if row else None, "policy_version": None, "approval_source": None,
             "deploy_outcome": None, "new_findings_count": None, "new_findings_max_severity": None,
             "identity_quality": "content_hash", "flags": sorted(set(flags))}
    block.update(over)
    return block


def _parse_files(diff_text: str) -> list[dict]:
    files, cur, in_hunk = [], None, False
    for line in diff_text.splitlines():
        if line.startswith("diff --git "):
            cur, in_hunk = None, False
        elif not in_hunk and line.startswith("--- "):
            continue
        elif not in_hunk and line.startswith("+++ "):
            path = line[4:].split("\t")[0]
            cur = {"path": path[2:] if path[:2] in ("a/", "b/") else path, "change": "modify", "added": 0, "removed": 0}
            files.append(cur)
        elif line.startswith("@@"):
            in_hunk = True
        elif cur is not None and in_hunk and line[:1] == "+":
            cur["added"] += 1
        elif cur is not None and in_hunk and line[:1] == "-":
            cur["removed"] += 1
    return files


def _map_row(line: dict, src_sha: str, side: dict, ordinal: int, diag: dict | None) -> list[dict]:
    patch_meta, policy_version, _sensitive_match = DECIDE_V1.patch_meta, DECIDE_V1.policy_version, DECIDE_V1._sensitive_match

    row, run = line["row"], line["row"]["run_id"]
    cand_key = row["candidate_id"]
    schema = row.get("schema_version", 1)
    if schema not in (1, 2):
        raise LegacyQuarantine(f"evidence_schema_version {schema}: no kernel-v1 mapping yet (02 section 7, K-R12)")
    run_side = side[run]
    ts = normalise_ts(row["timestamp"])
    base_flags = {"timestamp_normalised"} if ts != row["timestamp"] else set()
    src = {"file": "results/evidence.jsonl", "sha256": src_sha, "line_no": line["no"], "line_sha256": line["sha"],
           "schema_version": schema, "run_id": run}
    diff_text = run_side["diffs"].get(cand_key)
    if diff_text is None:
        raise LegacyQuarantine("candidate.diff missing")
    diff_sha = sha256_hex(diff_text.encode("utf-8"))
    if schema == 1:
        base_flags |= {"pre_s0", "patch_sha_recomputed"}
    elif row.get("patch_sha256") != diff_sha:
        raise LegacyQuarantine("patch_sha256 does not match candidate.diff")
    meta = patch_meta(diff_text)
    if meta != {"files_touched": row["files_touched"], "diff_lines": row["diff_lines"]}:
        raise LegacyQuarantine("files_touched/diff_lines do not match candidate.diff")
    if row["patch_mode"] not in ("scripted", "live", "replay"):
        raise LegacyQuarantine(f"patch_mode {row['patch_mode']!r} never drafts patches")
    config = run_side["config"]
    pv = run_side["policy_version"]
    if pv != policy_version(config):
        raise LegacyQuarantine("decision.json policy_version does not match the recorded config")
    nf = row["new_findings"]
    if nf["count"] not in (None, 0):
        raise LegacyQuarantine("new findings need gates.json (not part of this reference mapping)")
    run_uuid = legacy_id("run", run)
    cid = legacy_id("cand", run, cand_key)
    legacy = functools.partial(_legacy_block, src, row)
    out: list[dict] = []

    scripted = row["patch_mode"] == "scripted"
    cand = _envelope("PatchCandidate", cid, ts, legacy(base_flags), run=run_uuid)
    cand.update({
        "diagnosis_id": diag["id"] if diag else None, "ordinal": ordinal,
        "producer": {"provider_mode": row["patch_mode"],
                     "producer_kind": {"scripted": "scripted_fixture", "live": "llm_live", "replay": "llm_replay"}[row["patch_mode"]],
                     "model": None if scripted else row["model"], "llm_call_id": None, "raw_output_sha256": None,
                     "response_index": None, "scripted_source_sha256": diff_sha if scripted else None},
        "diff": {"sha256": diff_sha, "size_bytes": len(diff_text.encode("utf-8")), "media_type": "text/x-diff",
                 "role": "diff", "store": "runtime", "redaction": "none", "retention": "study"},
        "diff_sha256": diff_sha, "raw_diff_sha256": diff_sha,
        "patch_key": sha256_hex(f"legacy:{run}:{diff_sha}".encode()), "duplicate_of": None,
        "format": {"status": "raw_valid", "problems": [], "normalizer_version": None, "rules": []},
        "explanation": "",
        "parsed": {"files": _parse_files(diff_text), "diff_lines": row["diff_lines"],
                   "file_count": len(row["files_touched"]), "diff_bytes": len(diff_text.encode("utf-8"))},
        "scope": {"status": "not_checked", "admission_version": "scope-v1", "violations": []},
        "apply_check": {"status": "does_not_apply" if row["apply_error"] else
                        ("applies" if row["v0"]["status"] == "pass" else "not_checked"), "error": row["apply_error"]}})
    out.append(_seal(cand))

    statuses = {g: row[g.lower()]["status"] for g in GATES}
    first_bad = next(((g, s) for g, s in statuses.items() if s != "pass"), None)
    gates = {}
    for g in GATES:
        st, not_run = statuses[g], statuses[g] == "not_run"
        extra = {"new_findings_count": nf["count"], "new_findings_max_severity": nf["max_severity"]} if g == "V3" else {}
        gr = _envelope("GateResult", legacy_id("gate", run, cand_key, g), ts,
                       legacy(base_flags | {"timing_precision_100ms"}, **extra), run=run_uuid)
        gr.update({
            "subject": {"type": "candidate", "candidate_id": cid}, "gate_id": g, "gate_version": 1,
            "gate_suite": "gs-legacy-1", "execution_mode": "first_stop", "attempt": 1, "status": st,
            "reason_code": "ok" if st == "pass" else ("prerequisite_not_passed" if not_run else "legacy_unclassified"),
            "reason": f"legacy gates.json status {st!r} (exit code only, not re-interpreted)",
            "evidence_grade": "exit_code_only_legacy", "runner": None,
            "timing": None if not_run else {"started_at": None, "finished_at": None,
                                            "wall_ms": round(row[g.lower()]["seconds"] * 1000), "queue_ms": None,
                                            "cpu_ms": None, "max_rss_bytes": None, "cache_state": "unknown",
                                            "abandoned": False},
            "evidence": None,
            "not_run_because": ({"code": "prerequisite_not_passed", "gate_id": first_bad[0], "status": first_bad[1]}
                                if not_run else None),
            "logs": []})
        gates[g] = _seal(gr)
        out.append(gates[g])

    rank1 = diag["causes"][0]["path"] if diag and diag["causes"] else None
    din = _envelope("DecisionInput", legacy_id("din", run, cand_key, "din-0"), ts, legacy(base_flags), run=run_uuid)
    din.update({
        "contract": "din-0", "candidate": _pin(cand), "source_manifest_sha256": None,
        "gates": {**{g: {"gate_result": _pin(gates[g]), "status": statuses[g]} for g in GATES}, "V4": None},
        "v3_new_findings": None if nf["count"] is None else [],
        "diagnosis": {"diagnosis": _pin(diag) if diag else None, "diag_mode": row["diag_mode"],
                      "samples_disagree": row["samples_disagree"], "resolution": "unchecked_legacy",
                      "diagnosed_file": None, "file_as_stated": rank1},
        "patch": {"diff_sha256": diff_sha, "files_touched": row["files_touched"], "diff_lines": row["diff_lines"],
                  "scope_status": "not_checked"},
        "config": {"max_diff_lines": config["max_diff_lines"], "sensitive_paths": list(config["sensitive_paths"]),
                   "sensitive_paths_sha256": sha256_hex(canonical_json_v1(sorted(config["sensitive_paths"])))}})
    out.append(_seal(din))

    material = json.dumps({"max_diff_lines": config["max_diff_lines"],
                           "sensitive_paths": sorted(config["sensitive_paths"])}, sort_keys=True).encode()
    dec_flags = base_flags | ({"oracle_assisted_decision"} if row["oracle_localisation"] else set())
    dec = _envelope("Decision", legacy_id("dec", run, cand_key), ts, legacy(dec_flags, policy_version=pv), run=run_uuid)
    dec.update({
        "candidate_id": cid, "decision_input_id": din["id"], "decision_input_sha256": din["content_sha256"],
        "policy": {"policy_version_id": None, "policy_id": "B3", "policy_label": f"B3:{pv}", "implementation": "decide-v1",
                   "config_sha256": sha256_hex(material), "input_contract": "din-0", "gate_suite": "gs-legacy-1"},
        "basis": {"gate_statuses": statuses, "scope_status": "not_checked", "diagnosed_file_resolved": False,
                  "outside_diagnosed_file": None if rank1 is None else any(f != rank1 for f in row["files_touched"]),
                  "sensitive_path_touched": any(_sensitive_match(f, config["sensitive_paths"]) for f in row["files_touched"]),
                  "diff_within_limit": row["diff_lines"] <= config["max_diff_lines"],
                  "samples_disagree": row["samples_disagree"],
                  "new_findings": {"low": nf["count"], "high": nf["count"]}},
        "tier": row["tier"], "decision": row["decision"],
        "reasons": [{"code": "legacy", "text": r} for r in row["reasons"]], "acting": True})
    out.append(_seal(dec))

    if row["deployed"]:
        if row["decision"] != "AUTO_APPLY":
            raise LegacyQuarantine("approved legacy releases need approval.json (not part of this reference mapping)")
        outcome = run_side.get("deploy", {}).get(cand_key, {})
        if outcome.get("verified"):
            raise LegacyQuarantine("verified legacy releases need deploy.json digests (not part of this mapping)")
        if row["invalid"] == "observer_suspended":
            code, flag = "legacy_observer_suspended", "concurrency_suspect"
        elif row["rolled_back"]:
            code, flag = "legacy_rolled_back_unverified", "rollback_unverified"
        else:
            code, flag = "legacy_promoted_unverified", "promotion_unverified"
        rel = _envelope("Release", legacy_id("rel", run, cand_key), ts,
                        legacy(base_flags | {flag, "pre_digest_release"}, deploy_outcome=outcome.get("outcome")),
                        run=run_uuid, cas=True, insert_only=False)
        rel.update({
            "candidate_id": cid, "decision_id": dec["id"], "approval_id": None, "environment_id": LEGACY_ENVIRONMENT,
            "basis": "auto_apply", "release_mode": "auto_apply_lab", "recheck": None, "lease": None,
            "baseline": {"image_digest": None, "source_manifest_sha256": None},
            "candidate_build": {"profile": "legacy_host_build", "network": "host_legacy", "cache": "shared_legacy",
                                "dockerfile_source": "repository_legacy", "build_input_sha256": None,
                                "recipe_sha256": None, "build_artifact_sha256": None, "image_digest": None,
                                "build_log": None},
            "status": "UNVERIFIED", "reconciled_from": None, "canary_steps_done": None, "cutover_intent_at": None,
            "cutover_at": ts, "health_window": None, "verification": None, "rollback": None,
            "failure": {"code": code, "message": "imported legacy release; the running digest was never verified"},
            "recovery_ms": None if row["recovery_s"] is None else round(row["recovery_s"] * 1000),
            "abort_requested_at": None, "finished_at": ts})
        out.append(rel)

    case_id = legacy_id("case", row["fault_id"])
    if row["candidate_kind"] is not None:
        fr = _envelope("FixtureRecord", legacy_id("fixture", run, cand_key), ts, legacy(base_flags), run=None,
                       source=False)
        fr.update({"fixture_sha256": diff_sha, "case_id": case_id, "candidate_kind": row["candidate_kind"],
                   "staged": False})
        out.append(_seal(fr))
    return out


def _schema_problems(objs: list[dict]) -> str:
    found = sorted({f"{o['kind']}{to_pointer(e.absolute_path)}" for o in objs for e in schema_errors(o["kind"], o)})
    return "; ".join(found)


def import_legacy_rows(lines: list[bytes], side: dict) -> tuple[list[dict], list[dict]]:
    """Reference importer: (objects, quarantined). Idempotent on identical lines; conflicting bytes for the same
    (run_id, candidate_id) are quarantined, never applied; any object that fails its schema quarantines its row."""
    src_sha = sha256_hex(b"".join(lines))
    quarantined: list[dict] = []
    parsed, seen_sha, by_key = [], set(), {}
    for no, raw in enumerate(lines, start=1):
        sha = sha256_hex(raw.rstrip(b"\n"))
        if sha in seen_sha:
            continue                                   # identical re-delivery: idempotent no-op
        seen_sha.add(sha)
        row = json.loads(raw)
        parsed.append({"no": no, "sha": sha, "row": row})
        by_key.setdefault((row["run_id"], row["candidate_id"]), []).append(no)
    conflicts = {k for k, v in by_key.items() if len(v) > 1}
    objects: list[dict] = []
    runs: dict[str, list] = {}
    for line in parsed:
        key = (line["row"]["run_id"], line["row"]["candidate_id"])
        if key in conflicts:
            quarantined.append({"line_no": line["no"], "reason": "same (run_id, candidate_id) with different bytes"})
            continue
        runs.setdefault(key[0], []).append(line)
    for run, rlines in runs.items():
        first = rlines[0]
        side_run = side[run]
        diag = None
        if side_run.get("diagnosis") is not None:
            dj = side_run["diagnosis"]
            dj_bytes = canonical_json_v1(dj)
            flags = {"oracle_localised_diagnosis"} if dj["oracle_localisation"] else set()
            src = {"file": f"runs/{run}/diagnosis.json", "sha256": sha256_hex(dj_bytes), "run_id": run}
            ts = normalise_ts(first["row"]["timestamp"])
            diag = _envelope("Diagnosis", legacy_id("diag", run), ts,
                             _legacy_block(src, None, flags | {"timestamp_normalised"}), run=legacy_id("run", run))
            mode = dj["provider_mode"]
            diag.update({
                "incident_id": None, "provider_mode": mode,
                "producer_kind": {"rule": "rule_engine", "live": "llm_live", "replay": "llm_replay"}.get(mode, mode),
                "localisation_source": "oracle_legacy" if dj["oracle_localisation"] else
                ("stack_trace" if mode == "rule" else "model"),
                "status": "ok" if dj["causes"] else "unknown", "model": dj["model"],
                "causes": [{"rank": c["rank"], "path": c["file"], "line": c["line"], "reason": c["reason"],
                            "evidence": c["evidence"], "path_check": "unchecked", "file_sha256": None}
                           for c in dj["causes"][:3]],
                "diagnosed_file": None, "samples": [], "samples_disagree": dj["samples_disagree"],
                "llm_call_ids": [], "prompt_sha256": None})
            _seal(diag)
        run_objs: list[dict] = []
        accepted_rows = []
        for ordinal, line in enumerate(rlines, start=1):
            try:
                objs = _map_row(line, src_sha, side, ordinal, diag)
            except (LegacyQuarantine, KeyError, ValueError) as exc:
                quarantined.append({"line_no": line["no"], "reason": f"{type(exc).__name__}: {exc}"})
                continue
            bad = _schema_problems(objs)
            if bad:
                quarantined.append({"line_no": line["no"], "reason": f"schema: {bad}"})
                continue
            run_objs += objs
            accepted_rows.append(line["row"])
        if not accepted_rows:
            continue
        ts_all = sorted(normalise_ts(r["timestamp"]) for r in accepted_rows)
        rels = [o for o in run_objs if o["kind"] == "Release"]
        decisions = [r["decision"] for r in accepted_rows]
        status, outcome, reason, failure = "COMPLETED", None, None, None
        if any(r["status"] == "UNVERIFIED" for r in rels):
            status = "FAILED"
            failure = {"category": "release_unverified", "code": rels[0]["failure"]["code"],
                       "message": "an imported release was never verified"}
        elif all(d == "REJECT" for d in decisions):
            outcome = "NO_ACCEPTABLE_CANDIDATE"
        else:
            outcome, reason = "NOT_RELEASED", "deploy_not_allowed"
        legacy_run = _legacy_block({"file": "results/evidence.jsonl", "sha256": src_sha, "line_no": first["no"],
                                    "line_sha256": first["sha"], "schema_version": first["row"].get("schema_version", 1),
                                    "run_id": run}, None, {"timestamp_normalised"})
        run_obj = _envelope("Run", legacy_id("run", run), ts_all[0], legacy_run, run=None, cas=True,
                            insert_only=False, source=False)
        run_obj.update({
            "incident_id": None, "environment_id": LEGACY_ENVIRONMENT, "display_label": run[:96], "purpose": "study",
            "requested_by": LEGACY_BY, "request_key": None, "request": None, "status": status, "outcome": outcome,
            "not_released_reason": reason, "failure": failure, "run_context_id": None, "run_context_sha256": None,
            "baseline": None, "selection_id": None, "selected_candidate_id": None, "cancel_requested_at": None,
            "queued_at": ts_all[0], "started_at": ts_all[0], "finished_at": ts_all[-1], "updated_at": ts_all[-1]})
        fault = first["row"]["fault_id"]
        ev_block = _legacy_block({"file": "results/evidence.jsonl", "sha256": src_sha, "line_no": first["no"],
                                  "line_sha256": first["sha"], "schema_version": first["row"].get("schema_version", 1),
                                  "run_id": run}, None, {"timestamp_normalised"})
        case = _envelope("BenchmarkCase", legacy_id("case", fault), ts_all[0], ev_block, run=None, source=False)
        case.update({"case_label": fault, "source_kind": "seeded_fault", "source_ref": f"faults/{fault}/fault.json",
                     "license_spdx": None, "split": "development", "cluster_id": fault, "injection": None,
                     "hidden_test_bundle": None, "reference_fix": None, "expected_symptom": None,
                     "oracle_localisation_file": None, "contamination_notes": None})
        bexec = _envelope("BenchmarkExecution", legacy_id("bexec", run), ts_all[0], ev_block, run=None, source=False)
        bexec.update({"case_id": case["id"], "run_id": run_obj["id"], "lab_revision_commit": None,
                      "injected_image_digest": None, "environment_id": None, "lease_token": None, "released_at": None})
        evaluator = [_seal(case), _seal(bexec)]
        if diag is not None:
            score = _envelope("DiagnosisScore", legacy_id("dscore", run), ts_all[0], ev_block, run=None, source=False)
            score.update({"diagnosis_id": diag["id"], "sample_index": 0, "top1_hit": first["row"]["top1_hit"],
                          "top3_hit": first["row"]["top3_hit"], "scored_against": case["id"]})
            evaluator.append(_seal(score))
        extra = [run_obj] + ([diag] if diag else []) + evaluator
        bad = _schema_problems(extra)
        if bad:
            quarantined.append({"run_id": run, "reason": f"schema: {bad}"})
            continue
        objects += extra + run_objs
    return objects, quarantined


# --- SYNTHETIC legacy inputs: shapes copied from pipeline/record.py (row) and runs/<id>/*.json; values invented.
SYN_RUN = "synthetic-f99-rule-scripted-20261119t100000z"
SYN_FILE = "app/src/main/java/com/example/synthetic/OrderService.java"
SYN_CONFIG = {"max_diff_lines": 20, "sensitive_paths": ["application.properties", "security/"]}


def _syn_diff(tag: str, n: int = 1) -> str:
    body = "".join(f"-        return legacyTotal{tag}{i}();\n+        return safeTotal{tag}{i}();\n" for i in range(n))
    return (f"diff --git a/{SYN_FILE} b/{SYN_FILE}\n--- a/{SYN_FILE}\n+++ b/{SYN_FILE}\n"
            f"@@ -40,{n} +40,{n} @@\n{body}")


SYN_DIFFS = {"SYN-scripted-000000a1": _syn_diff("A"), "SYN-scripted-000000b2": _syn_diff("B"),
             "SYN-scripted-000000c3": _syn_diff("C")}


def _syn_row(cand: str, **over) -> dict:
    diff = SYN_DIFFS.get(cand, _syn_diff("Z"))
    row = {
        "run_id": SYN_RUN, "fault_id": "F99", "candidate_id": cand, "candidate_kind": "correct",
        "diag_mode": "rule", "patch_mode": "scripted", "oracle_localisation": True,
        "v0": {"status": "pass", "seconds": 3.1}, "v1": {"status": "pass", "seconds": 12.4},
        "v2": {"status": "pass", "seconds": 30.0}, "v3": {"status": "pass", "seconds": 9.9},
        "new_findings": {"count": 0, "max_severity": None}, "diff_lines": 2, "files_touched": [SYN_FILE],
        "tier": "low", "decision": "AUTO_APPLY",
        "reasons": [f"all gates passed with no new findings; 2-line diff inside the diagnosed file {SYN_FILE}"],
        "deployed": True, "rolled_back": False, "awaiting_review": False, "recovery_s": None,
        "approval_source": None, "invalid": None, "timestamp": "2026-11-19T10:00:00+00:00",
        "diag_samples": None, "samples_disagree": None, "top1_hit": None, "top3_hit": None, "model": None,
        "llm_attempts": None, "apply_error": None, "schema_version": 2,
        "patch_sha256": sha256_hex(diff.encode("utf-8"))}
    row.update(over)
    return row


ROW_A = _syn_row("SYN-scripted-000000a1")
ROW_B = _syn_row("SYN-scripted-000000b2", candidate_kind="regressive", tier="high", decision="REJECT",
                 v1={"status": "fail", "seconds": 11.0}, v2={"status": "not_run", "seconds": 0.0},
                 v3={"status": "not_run", "seconds": 0.0}, new_findings={"count": None, "max_severity": None},
                 reasons=["V1 (target test) failed"], deployed=False, rolled_back=None,
                 timestamp="2026-11-19T10:01:30+00:00")


def _syn_side() -> dict:
    policy_version = DECIDE_V1.policy_version
    return {SYN_RUN: {
        "diffs": dict(SYN_DIFFS), "config": dict(SYN_CONFIG), "policy_version": policy_version(SYN_CONFIG),
        "diagnosis": {"causes": [{"rank": 1, "file": SYN_FILE, "line": 41, "reason": "synthetic top frame",
                                  "evidence": "synthetic stack trace line"}],
                      "provider_mode": "rule", "model": None, "attempts": [], "oracle_localisation": True,
                      "samples": [], "samples_disagree": None, "top1_hit": None, "top3_hit": None},
        "deploy": {}}}


def _lines(*rows: dict) -> list[bytes]:
    return [(json.dumps(r, sort_keys=True) + "\n").encode("utf-8") for r in rows]


def legacy_v2_row_schema() -> dict:
    """pipeline/record.py EVIDENCE_SCHEMA as committed at dc56b50 (schema_version 2), snapshotted in
    contracts/v1/fixtures/legacy/evidence_row_v2.schema.json so P01 working-tree edits cannot break this suite (m7)."""
    assert LEGACY_ROW_V2["schema_version"] == 2
    return copy.deepcopy(LEGACY_ROW_V2["evidence_schema"])


def test_reference_decide_v1_is_the_committed_source():
    """B3 frozen: the reference body is byte-identical to the committed decide-v1 (blob hash recorded in its header)."""
    text = REFERENCE_DECIDE_FILE.read_text(encoding="utf-8")
    header, body = text.split(VERBATIM_MARKER, 1)
    recorded = re.search(r"^# source_sha256: ([0-9a-f]{64})$", header, re.M).group(1)
    assert sha256_hex(body.encode("utf-8")) == recorded
    assert DECIDE_V1.POLICY == "decide-v1"
    assert DECIDE_V1.policy_version({"max_diff_lines": 20, "sensitive_paths": ["application.properties", "security/"]})         == "decide-v1+9c7da1ee"


def test_synthetic_legacy_rows_have_the_evidence_row_shape():
    schema = legacy_v2_row_schema()
    for row in (ROW_A, ROW_B):
        assert set(row) == set(schema["required"]), set(row) ^ set(schema["required"])
        errors = list(Draft202012Validator(schema).iter_errors(row))
        assert not errors, [e.message for e in errors]


def test_legacy_rows_map_to_schema_valid_kernel_entities():
    objects, quarantined = import_legacy_rows(_lines(ROW_A, ROW_B), _syn_side())
    assert quarantined == []
    kinds = sorted(o["kind"] for o in objects)
    assert kinds == sorted(["Run", "Diagnosis", "BenchmarkCase", "BenchmarkExecution", "DiagnosisScore"]
                           + ["PatchCandidate", "DecisionInput", "Decision", "FixtureRecord"] * 2
                           + ["GateResult"] * 8 + ["Release"])
    for o in objects:
        errors = schema_errors(o["kind"], o)
        assert not errors, (o["kind"], [f"{to_pointer(e.absolute_path)}: {e.message[:160]}" for e in errors[:3]])
    for check in ("ids_unique", "content_hashes", "pinned_refs"):
        assert REFERENCE_CHECKS[check](objects) == [], check


def test_legacy_mapping_is_honest_about_evidence():
    """Statuses verbatim, exit-code-only grade, unverified release, no upgraded evidence (D1, D8, S-G8)."""
    objects, _ = import_legacy_rows(_lines(ROW_A, ROW_B), _syn_side())
    by_kind: dict[str, list] = {}
    for o in objects:
        by_kind.setdefault(o["kind"], []).append(o)
    assert all(o["origin"] == "legacy_import" and o["created_by"] == LEGACY_BY for o in objects)
    assert all(uuid.UUID(o["id"]).version == 5 for o in objects)
    gates = {(g["legacy"]["candidate_id"], g["gate_id"]): g for g in by_kind["GateResult"]}
    for row in (ROW_A, ROW_B):
        for g in GATES:
            gr = gates[(row["candidate_id"], g)]
            assert gr["status"] == row[g.lower()]["status"]
            assert gr["evidence_grade"] == "exit_code_only_legacy" and gr["evidence"] is None
            assert gr["gate_suite"] == "gs-legacy-1" and gr["gate_version"] == 1
            assert "timing_precision_100ms" in gr["legacy"]["flags"]
    assert gates[(ROW_B["candidate_id"], "V2")]["not_run_because"] == {
        "code": "prerequisite_not_passed", "gate_id": "V1", "status": "fail"}
    (rel,) = by_kind["Release"]
    assert rel["status"] == "UNVERIFIED" and rel["failure"]["code"] == "legacy_promoted_unverified"
    assert {"promotion_unverified", "pre_digest_release"} <= set(rel["legacy"]["flags"])
    (run,) = by_kind["Run"]
    assert run["status"] == "FAILED" and run["failure"]["category"] == "release_unverified"
    (diag,) = by_kind["Diagnosis"]
    assert diag["localisation_source"] == "oracle_legacy" and "oracle_localised_diagnosis" in diag["legacy"]["flags"]
    for dec in by_kind["Decision"]:
        assert dec["policy"]["policy_label"].startswith("B3:decide-v1+")
        assert dec["policy"]["policy_label"].endswith(dec["policy"]["config_sha256"][:8])
        assert dec["policy"]["input_contract"] == "din-0" and dec["basis"]["scope_status"] == "not_checked"
        assert all(r["code"] == "legacy" for r in dec["reasons"])
        assert "oracle_assisted_decision" in dec["legacy"]["flags"]
    assert all(d["diagnosis"]["resolution"] == "unchecked_legacy" for d in by_kind["DecisionInput"])


def test_legacy_fault_identity_stays_in_the_evaluator_plane():
    """D14: fault id, candidate kind and top-k scores land only in evaluator kinds (and raw legacy provenance)."""
    objects, _ = import_legacy_rows(_lines(ROW_A, ROW_B), _syn_side())
    for o in objects:
        keys = {p[-1] for p, _ in walk({k: v for k, v in o.items() if k != "legacy"}) if p and isinstance(p[-1], str)}
        values = [v for p, v in walk({k: v for k, v in o.items() if k != "legacy"}) if isinstance(v, str)]
        if kind_plane(o["kind"]) == "runtime":
            assert not keys & BANNED_RUNTIME_FIELDS, (o["kind"], keys & BANNED_RUNTIME_FIELDS)
            assert "F99" not in values and "correct" not in values and "regressive" not in values, o["kind"]
    evaluator = {o["kind"] for o in objects if kind_plane(o["kind"]) == "evaluator"}
    assert evaluator == {"BenchmarkCase", "BenchmarkExecution", "DiagnosisScore", "FixtureRecord"}


def test_legacy_din0_inputs_reproduce_decide_v1():
    """B3 is decide-v1 unchanged: re-running pipeline/decide.py on the stored din-0 inputs gives the row's verdict."""
    decide = DECIDE_V1.decide
    objects, _ = import_legacy_rows(_lines(ROW_A, ROW_B), _syn_side())
    dins = {o["id"]: o for o in objects if o["kind"] == "DecisionInput"}
    for dec in (o for o in objects if o["kind"] == "Decision"):
        din = dins[dec["decision_input_id"]]
        gates = {g: {"status": din["gates"][g]["status"]} for g in GATES}
        gates["V3"]["new_findings"] = din["v3_new_findings"]
        diagnosis = {"provider_mode": din["diagnosis"]["diag_mode"],
                     "causes": [{"rank": 1, "file": din["diagnosis"]["file_as_stated"]}],
                     "samples_disagree": din["diagnosis"]["samples_disagree"]}
        got = decide(gates, diagnosis, {"files_touched": din["patch"]["files_touched"],
                                        "diff_lines": din["patch"]["diff_lines"]}, SYN_CONFIG)
        assert (got.tier, got.decision, list(got.reasons)) == (
            dec["tier"], dec["decision"], [r["text"] for r in dec["reasons"]])
        assert f"B3:{got.policy_version}" == dec["policy"]["policy_label"]


def test_legacy_import_is_deterministic_and_idempotent():
    """D10: deterministic UUIDv5 ids; an identical re-delivered line is a no-op."""
    first, _ = import_legacy_rows(_lines(ROW_A, ROW_B), _syn_side())
    again, _ = import_legacy_rows(_lines(ROW_A, ROW_B), _syn_side())
    assert canonical_json_v1(first) == canonical_json_v1(again)
    redelivered, quarantined = import_legacy_rows(_lines(ROW_A, ROW_B, ROW_A), _syn_side())
    assert quarantined == []
    assert sorted(o["id"] for o in redelivered) == sorted(o["id"] for o in first)
    other_run = dict(ROW_A, run_id=SYN_RUN.replace("100000z", "110000z"))
    side = _syn_side()
    side[other_run["run_id"]] = side[SYN_RUN]
    both, _ = import_legacy_rows(_lines(ROW_A, other_run), side)
    cands = [o["id"] for o in both if o["kind"] == "PatchCandidate"]
    assert len(cands) == len(set(cands)) == 2, "candidate ids collide across runs, so identity is run-scoped"


def test_legacy_import_quarantines_what_it_cannot_map_honestly():
    side = _syn_side()
    conflicting = dict(ROW_A, reasons=["a different verdict text for the same candidate"])
    schema3 = dict(_syn_row("SYN-scripted-000000c3", deployed=False, rolled_back=None), schema_version=3)
    rule_patch = dict(_syn_row("SYN-scripted-000000c3", deployed=False, rolled_back=None), patch_mode="rule")
    objects, quarantined = import_legacy_rows(_lines(ROW_A, conflicting, ROW_B), side)
    assert [q["line_no"] for q in quarantined] == [1, 2], "same (run_id, candidate_id), different bytes"
    assert {o["legacy"]["candidate_id"] for o in objects if o["kind"] == "PatchCandidate"} == {ROW_B["candidate_id"]}
    for bad, needle in ((schema3, "evidence_schema_version"), (rule_patch, "never drafts")):
        objects, quarantined = import_legacy_rows(_lines(ROW_B, bad), side)
        assert len(quarantined) == 1 and quarantined[0]["line_no"] == 2, quarantined
        assert needle in quarantined[0]["reason"], quarantined[0]["reason"]
        assert not [o for o in objects if o["kind"] == "PatchCandidate" and o["legacy"]["line_no"] == 2]


def test_schema_1_rows_are_flagged_and_hash_recomputed():
    row = {k: v for k, v in ROW_B.items() if k not in ("schema_version", "patch_sha256")}
    objects, quarantined = import_legacy_rows(_lines(row), _syn_side())
    assert quarantined == []
    (cand,) = [o for o in objects if o["kind"] == "PatchCandidate"]
    assert {"pre_s0", "patch_sha_recomputed"} <= set(cand["legacy"]["flags"])
    assert cand["legacy"]["evidence_schema_version"] == 1
    assert cand["diff_sha256"] == sha256_hex(SYN_DIFFS[ROW_B["candidate_id"]].encode("utf-8"))
