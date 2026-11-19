"""Contract tests for the non-schema P02 contract files (review item M2). Status: PROPOSED.

contracts/v1/sandbox_profiles.json, network_policies.json, adapter_capabilities.json and research_allowlist.json were
previously validated only by scratch scripts. These tests pin what downstream packages rely on:
  * every kernel projection in sandbox_profiles.json validates against its kernel $def after placeholder substitution;
  * runner profiles are isolated (network none, no socket, no secrets, no evaluator mounts) and no profile uses a
    forbidden docker argument;
  * every network-policy id a profile cites exists; lab networks hold no trusted process (C1/TB7);
  * the adapter capability matrix agrees with the kernel AdapterId grammar and the SYNTHETIC adapter fixture;
  * the research allowlist never lets evaluator-only data reach the runtime or the public build (D12/D14).
Nothing here reads faults/*/hidden_tests, labels.json, results/ or runs/.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

REPO = Path(__file__).resolve().parents[2]
V1 = REPO / "contracts" / "v1"
BASE_URI = "https://autoimmune.local/contracts/v1/"
SCHEMAS = {p.name: json.loads(p.read_text(encoding="utf-8")) for p in V1.glob("*.schema.json")}
REGISTRY = Registry().with_resources(
    (doc["$id"], Resource.from_contents(doc, default_specification=DRAFT202012)) for doc in SCHEMAS.values())
PROFILES = json.loads((V1 / "sandbox_profiles.json").read_text(encoding="utf-8"))
NETWORK = json.loads((V1 / "network_policies.json").read_text(encoding="utf-8"))
ADAPTERS = json.loads((V1 / "adapter_capabilities.json").read_text(encoding="utf-8"))
ALLOWLIST = json.loads((V1 / "research_allowlist.json").read_text(encoding="utf-8"))
ADAPTER_FIXTURE = json.loads((V1 / "fixtures" / "synthetic" / "target_adapter.java_maven.json").read_text(encoding="utf-8"))["instance"]
SPEC_FIXTURE = json.loads((V1 / "fixtures" / "synthetic" / "project_spec.ordersvc.json").read_text(encoding="utf-8"))["instance"]

SYNTHETIC_PLACEHOLDERS = {"{dependency_cache}": "ai-ordersvc-deps-000000000002"}
SHA = "0" * 63 + "1"


def validator(ref: str) -> Draft202012Validator:
    return Draft202012Validator({"$ref": BASE_URI + ref}, registry=REGISTRY)


def substitute(obj):
    text = json.dumps(obj)
    for k, v in SYNTHETIC_PLACEHOLDERS.items():
        text = text.replace(k, v)
    return json.loads(text)


RUNNER_PROFILES = [p for p in PROFILES["profiles"] if p.get("kernel_runner_profile")]


def test_profile_ids_are_the_documented_set():
    assert [p["profile_id"] for p in PROFILES["profiles"]] == [
        "validate-compile", "validate-test", "scan", "build-isolated", "runtime-lab", "deps-seed", "oracle-eval"]


@pytest.mark.parametrize("profile", RUNNER_PROFILES, ids=lambda p: p["profile_id"])
def test_kernel_runner_profile_projection_validates(profile):
    """sandbox_profiles.json says each projection must validate against the kernel $def: prove it."""
    errors = list(validator("run_context.schema.json#/$defs/RunnerProfile").iter_errors(substitute(profile["kernel_runner_profile"])))
    assert not errors, [e.message for e in errors]


@pytest.mark.parametrize("profile", RUNNER_PROFILES, ids=lambda p: p["profile_id"])
def test_runner_profiles_are_isolated(profile):
    rp = profile["kernel_runner_profile"]
    assert rp["network"] == "none"
    assert rp["docker_socket"] is False and rp["secrets"] is False and rp["evaluator_mounts"] is False
    assert rp["read_only_root"] is True and rp["cap_drop_all"] is True and rp["no_new_privileges"] is True


def test_kernel_candidate_build_projection_validates():
    """KA-3: 'build-isolated' (CandidateBuild) is the same profile RunnerProfile/AdapterCommand call 'build'."""
    build = next(p for p in PROFILES["profiles"] if p["profile_id"] == "build-isolated")
    assert build["kernel_runner_profile"]["profile"] == "build"
    cb = dict(build["kernel_candidate_build"], build_input_sha256=SHA, recipe_sha256=SHA, build_artifact_sha256=SHA,
              image_digest="sha256:" + SHA,
              build_log={"sha256": SHA, "size_bytes": 1, "media_type": "text/plain", "role": "build_log",
                         "store": "runtime", "redaction": "none", "retention": "operational"})
    errors = list(validator("release.schema.json#/$defs/CandidateBuild").iter_errors(cb))
    assert not errors, [e.message for e in errors]


@pytest.mark.parametrize("profile", PROFILES["profiles"], ids=lambda p: p["profile_id"])
def test_no_forbidden_docker_argument(profile):
    args = profile["docker_run_args"] or []
    joined = " " + " ".join(args) + " "
    hits = [f for f in PROFILES["forbidden_docker_arguments"] if f" {f}" in joined or (f in joined and not f.startswith("--"))]
    assert not hits, hits


ALLOW_IDS = {r["id"] for r in NETWORK["allow_rules"]}
DENY_IDS = {r["id"] for r in NETWORK["deny_rules"]}


@pytest.mark.parametrize("profile", PROFILES["profiles"], ids=lambda p: p["profile_id"])
def test_profile_network_policy_ids_exist(profile):
    assert set(profile["network_policy"]) <= ALLOW_IDS | DENY_IDS, set(profile["network_policy"]) - ALLOW_IDS - DENY_IDS


def test_every_deny_rule_has_a_negative_test():
    nts = {n["id"]: n for n in NETWORK["negative_tests"]}
    for rule in NETWORK["deny_rules"]:
        assert rule["negative_test"] in nts, rule["id"]
        assert rule["id"] in nts[rule["negative_test"]]["rule"], rule["id"]


def _members(name_prefix: str) -> list[tuple[str, list[str]]]:
    return [(n["name"], [m.split(" ")[0] for m in n["members"]]) for n in NETWORK["docker_networks"] if n["name"].startswith(name_prefix)]


def test_lab_networks_hold_no_trusted_process():
    """C1/TB7: candidate code never shares a network with a trusted process; observers go through env_proxy."""
    endpoints = {e["id"] for e in NETWORK["endpoints"]}
    assert {"env_proxy", "lab_target", "worker", "edge_proxy"} <= endpoints
    (lab_name, lab), = _members("ai-lab-")
    (probe_name, probe), = _members("ai-probe-")
    assert set(lab) == {"env_proxy", "lab_target"}, lab
    assert "lab_target" not in probe and "env_proxy" in probe and "worker" in probe
    for name, members in _members("ai-"):
        if name not in (lab_name,):
            assert "lab_target" not in members, name
        if name in (lab_name, probe_name):
            assert "edge_proxy" not in members and "api" not in members and "postgres" not in members, name
    x14 = next(r for r in NETWORK["deny_rules"] if r["id"] == "X-14")
    assert "lab_target" == x14["from"] and "edge_proxy" in x14["to"]


def test_release_worker_is_a_logical_owner_inside_the_worker():
    """M4: no separate release container/endpoint or DB role in v1; state_machines.json keeps the logical owner."""
    assert "release_worker" not in {e["id"] for e in NETWORK["endpoints"]}
    machines = json.loads((V1 / "state_machines.json").read_text(encoding="utf-8"))
    assert "release_worker" in machines["owners"] and "worker process" in machines["owners"]["release_worker"]


def test_adapter_matrix_matches_kernel_grammar_and_fixture():
    pattern = re.compile(SCHEMAS["common.schema.json"]["$defs"]["AdapterId"]["pattern"])
    for adapter_id, adapter in ADAPTERS["adapters"].items():
        assert pattern.match(adapter_id) and adapter["adapter_id"] == adapter_id
    jm = ADAPTERS["adapters"]["java-maven"]
    assert jm["default_protected"] == ADAPTER_FIXTURE["default_protected"]
    assert [c["command_id"] for c in jm["commands"]] == [c["command_id"] for c in ADAPTER_FIXTURE["commands"]]
    cmd = validator("target_adapter.schema.json#/$defs/AdapterCommand")
    for c in jm["commands"]:
        errors = list(cmd.iter_errors({k: v for k, v in c.items() if k != "note"}))
        assert not errors, (c["command_id"], [e.message for e in errors])
    target = ADAPTERS["targets"][0]
    synthetic_roots = [r.replace("com/autoimmune/", "com/example/") for r in target["paths"]["production_roots"]]
    assert synthetic_roots == SPEC_FIXTURE["paths"]["production_roots"]
    for key in ("sensitive", "max_patch_bytes", "max_patch_files", "test_roots", "extra_protected"):
        assert target["paths"][key] == SPEC_FIXTURE["paths"][key], key
    assert target["commands"] == SPEC_FIXTURE["commands"]
    selected = next(c for c in jm["commands"] if c["command_id"] == "mvn.test.selected")
    assert "-Dtest={test_selector}" in selected["argv"] and "-DskipTests=false" in selected["argv"]


EVALUATOR_NEEDLES = ("hidden_tests", "labels.json", "oracle", "blind")


def test_research_allowlist_keeps_evaluator_data_out_of_runtime_and_public():
    """D12/D14: hidden tests, labels, oracle reports and blind mappings are denied to runtime and public consumers."""
    denied = " ".join(d.get("glob", "") + " " + d.get("kind", "") for d in ALLOWLIST["denied"])
    for needle in ("hidden_tests", "labels.json", "fault.json", "BlindMapping"):
        assert needle in denied, needle
    for src in ALLOWLIST["sources"]:
        text = json.dumps(src["locator"])
        if any(n in text for n in EVALUATOR_NEEDLES) or src.get("artifact_role") in (
                "label_set", "oracle_report", "blind_mapping", "hidden_test_bundle", "adjudication_record"):
            assert src["plane"] != "runtime", src["id"]
            assert src["row_level_max_visibility"] != "public_ok", src["id"]
            assert src["ui_direct"] in (None, "none", "evaluator_only", "never") or "public" not in str(src["ui_direct"]), src["id"]
    legacy = ALLOWLIST["static_fallback"]["legacy_file"]
    assert legacy["public_build"] == "exclude"


def test_placeholder_container_name_example_matches_the_kernel_pattern():
    pattern = re.compile(SCHEMAS["gate_result.schema.json"]["$defs"]["GateRunner"]["properties"]["container_name"]["pattern"])
    example = re.search(r"e\.g\. (ai-[a-z0-9-]+)", PROFILES["placeholders"]["{container_name}"]).group(1)
    assert pattern.match(example), example
    assert not pattern.match("ai-sandbox") and not pattern.match("autoimmune-candidate")


def test_contract_files_share_the_bundle_status():
    """m1: every P02 contract file is PROPOSED (or, after sign-off, FROZEN) - one consistent marker."""
    values = {PROFILES["status"], NETWORK["status"], ADAPTERS["status"].split()[0].rstrip(";"),
              ALLOWLIST["status"].split()[0].rstrip(";")}
    assert values <= {"PROPOSED", "FROZEN"} and len(values) == 1, values
