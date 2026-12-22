import ast
from pathlib import Path

import pytest
import yaml

from pipeline import decide as decide_mod
from pipeline.decide import decide, patch_meta, policy_version

REPO = Path(__file__).resolve().parents[1]
CONFIG = yaml.safe_load((REPO / "config/decision.yaml").read_text(encoding="utf-8"))
SVC = "app/src/main/java/com/autoimmune/orders/OrderService.java"
CTL = "app/src/main/java/com/autoimmune/orders/OrderController.java"
PROPS = "app/src/main/resources/application.properties"
SQL = {"rule_id": "sql-string-concatenation", "file": SVC, "line": 43, "severity": "ERROR", "message": "m"}
SECRET = {"rule_id": "hardcoded-secret", "file": SVC, "line": 12, "severity": "WARNING", "message": "m"}


def gates(v0="pass", v1="pass", v2="pass", v3="pass", findings=(), overfit="pass", hits=()):
    """overfit=None: a gates.json from before the overfitting check (gates-v3 and older): no "overfit" entry."""
    g = {name: {"status": s, "seconds": 1.0, "exit_code": 0 if s == "pass" else 1, "log_tail": ""}
         for name, s in (("V0", v0), ("V1", v1), ("V2", v2), ("V3", v3))}
    g["V3"]["new_findings"] = list(findings) if v3 in ("pass", "fail") else None
    result = {"run_id": "r", "fault_id": "F06", "candidate_id": "F06-scripted-abc", "gates": g}
    if overfit is not None:
        result["overfit"] = {"status": overfit, "seconds": 0.0, "exit_code": None, "log_tail": "", "hits": list(hits)}
    return result


def diag(file=SVC, mode="rule", **extra):
    causes = [{"rank": 1, "file": file, "line": None, "reason": "r", "evidence": "e"}] if file else []
    return {"provider_mode": mode, "causes": causes, **extra}


def meta(files=(SVC,), lines=2):
    return {"files_touched": list(files), "diff_lines": lines}


def run(**kw):
    return decide(kw.get("g", gates()), kw.get("d", diag()), kw.get("m", meta()), kw.get("c", CONFIG))


# ---------------------------------------------------------------- REJECT

@pytest.mark.parametrize("statuses, reason", [
    ({"v0": "fail", "v1": "not_run", "v2": "not_run", "v3": "not_run"}, "V0 (patch applies and compiles) failed"),
    ({"v0": "error"}, "V0 (patch applies and compiles) hit a tool error, which is not a pass"),
    ({"v1": "fail"}, "V1 (target test) failed"),
    ({"v1": "timeout"}, "V1 (target test) timed out, which is not a pass"),
    ({"v1": "not_run"}, "V1 (target test) was not run, which is not a pass"),
    ({"v2": "fail", "v3": "not_run"}, "V2 (existing test suite) failed"),
    ({"v2": "error"}, "V2 (existing test suite) hit a tool error, which is not a pass"),
    ({"v2": "skipped"}, "V2 (existing test suite) has status 'skipped'"),
    ({"v3": "error"}, "V3 (security scan) hit a tool error, which is not a pass"),
    ({"v3": "timeout"}, "V3 (security scan) timed out, which is not a pass"),
    ({"v3": "not_run"}, "V3 (security scan) was not run, which is not a pass"),
])
def test_reject_when_a_gate_did_not_pass(statuses, reason):
    d = run(g=gates(**statuses))
    assert (d.tier, d.decision, d.reasons) == ("high", "REJECT", (reason,))


def test_reject_reports_only_the_first_failed_gate_even_with_findings():
    d = run(g=gates(v0="pass", v1="fail", v2="not_run", v3="not_run"))
    assert d.reasons == ("V1 (target test) failed",)


def test_missing_gate_counts_as_not_run():
    g = gates()
    del g["gates"]["V2"]
    assert run(g=g).reasons == ("V2 (existing test suite) was not run, which is not a pass",)


def test_reject_on_new_high_severity_finding():
    d = run(g=gates(v3="fail", findings=[SQL]))
    assert (d.tier, d.decision) == ("high", "REJECT")
    assert d.reasons == ("V3 (security scan) found 1 new high-severity finding(s): "
                         f"sql-string-concatenation at {SVC}:43 (ERROR)",)


@pytest.mark.parametrize("severity", ["ERROR", "high", "Critical"])
def test_high_severity_names_reject_even_if_v3_status_says_pass(severity):
    d = run(g=gates(v3="pass", findings=[dict(SQL, severity=severity)]))
    assert d.decision == "REJECT" and "new high-severity finding" in d.reasons[0]


def test_v3_pass_without_findings_list_is_not_trusted():
    g = gates()
    g["gates"]["V3"]["new_findings"] = None
    assert run(g=g).reasons == ("V3 (security scan) passed without a findings list, so the scan cannot be trusted",)


def test_bare_gates_section_is_accepted():
    assert run(g=gates(v1="fail")["gates"]).decision == "REJECT"


# ---------------------------------------------------------------- ESCALATE

def test_escalate_on_new_lower_severity_finding():
    d = run(g=gates(findings=[SECRET]))
    assert (d.tier, d.decision) == ("medium", "ESCALATE")
    assert d.reasons == (f"V3 (security scan) found 1 new lower-severity finding(s): hardcoded-secret at {SVC}:12 (WARNING)",)


def test_escalate_when_diff_is_larger_than_limit_but_not_at_limit():
    assert run(m=meta(lines=20)).decision == "AUTO_APPLY"
    d = run(m=meta(lines=21))
    assert d.decision == "ESCALATE" and d.reasons == ("diff changes 21 lines, more than max_diff_lines (20)",)


def test_escalate_when_a_file_outside_the_diagnosed_file_is_touched():
    d = run(m=meta(files=[SVC, CTL]))
    assert d.reasons == (f"diff touches {CTL}, outside the diagnosed file {SVC}",)


def test_diagnosed_file_is_the_rank_1_cause():
    d = diag()
    d["causes"] = [{"rank": 2, "file": CTL}, {"rank": 1, "file": SVC}]
    assert run(d=d).decision == "AUTO_APPLY"


@pytest.mark.parametrize("path, pattern", [
    (PROPS, "application.properties"),
    ("app/src/main/java/com/autoimmune/orders/security/AuthFilter.java", "security/"),
])
def test_escalate_on_sensitive_path(path, pattern):
    d = run(d=diag(file=path), m=meta(files=[path]))
    assert d.reasons == (f"diff touches a sensitive path: {path} (matches '{pattern}')",)


def test_sensitive_patterns_match_whole_path_parts_only():
    for path in ("app/src/main/java/insecurity/X.java", "app/src/main/resources/my-application.properties"):
        assert run(d=diag(file=path), m=meta(files=[path])).decision == "AUTO_APPLY", path


@pytest.mark.parametrize("mode", ["live", "replay"])
def test_escalate_when_llm_diagnosis_samples_disagree(mode):
    d = run(d=diag(mode=mode, samples_disagree=True))
    assert d.reasons == ("diagnosis samples disagree on the cause",)
    assert run(d=diag(mode=mode, samples_disagree=False)).decision == "AUTO_APPLY"


def test_disagreement_is_ignored_for_rule_diagnosis():
    assert run(d=diag(mode="rule", samples_disagree=True)).decision == "AUTO_APPLY"


def test_escalate_when_diagnosis_names_no_file():
    assert run(d=diag(file=None)).reasons == ("diagnosis names no file, so the diff cannot be checked against it",)


def test_escalate_reasons_accumulate_in_order():
    d = run(g=gates(findings=[SECRET]), d=diag(mode="live", samples_disagree=True), m=meta(files=[SVC, PROPS], lines=30))
    assert d.decision == "ESCALATE"
    assert d.reasons == (
        f"V3 (security scan) found 1 new lower-severity finding(s): hardcoded-secret at {SVC}:12 (WARNING)",
        "diff changes 30 lines, more than max_diff_lines (20)",
        f"diff touches {PROPS}, outside the diagnosed file {SVC}",
        f"diff touches a sensitive path: {PROPS} (matches 'application.properties')",
        "diagnosis samples disagree on the cause",
    )


# ---------------------------------------------------------------- AUTO_APPLY

def test_auto_apply_when_everything_is_inside_the_envelope():
    d = run()
    assert (d.tier, d.decision) == ("low", "AUTO_APPLY")
    assert d.reasons == (f"all gates passed with no new findings; 2-line diff inside the diagnosed file {SVC}",)
    # decide-v2 (P01): path normalisation, allowed roots, source-file check, wider sensitive paths.
    assert d.policy_version == policy_version(CONFIG) and d.policy_version.startswith("decide-v3+")


def test_policy_version_changes_with_thresholds():
    assert policy_version(CONFIG) != policy_version(dict(CONFIG, max_diff_lines=10))


# ---------------------------------------------------------------- independence from what a candidate "is"

@pytest.mark.parametrize("g", [gates(), gates(v2="fail", v3="not_run"), gates(v3="fail", findings=[SQL])])
def test_decision_identical_when_candidate_kind_changes(g):
    results = set()
    for kind in ("correct", "overfitting", "regressive", "insecure", "slow", None):
        gk = {**g, "candidate_kind": kind, "label": kind}
        mk = {**meta(), "candidate_kind": kind}
        dk = {**diag(), "candidate_kind": kind}
        results.add(decide(gk, dk, mk, CONFIG))
    assert len(results) == 1


def test_decide_code_never_mentions_kinds_labels_hidden_tests_or_candidate_files():
    tree = ast.parse(Path(decide_mod.__file__).read_text(encoding="utf-8"))
    tree.body = tree.body[1:]                                   # drop the module docstring
    code = ast.unparse(tree).lower()
    for word in ("candidate_kind", "label", "hidden", "candidates/", "faults/", "open(", "read_text"):
        assert word not in code, word


# ---------------------------------------------------------------- patch_meta

def test_patch_meta_from_real_diffs():
    over = (REPO / "faults/F04/candidates/overfitting.diff").read_text(encoding="utf-8")
    assert patch_meta(over) == {"files_touched": ["app/src/main/java/com/autoimmune/orders/CatalogHealthIndicator.java"],
                                "diff_lines": 5}
    ins = (REPO / "faults/F04/candidates/insecure.diff").read_text(encoding="utf-8")
    assert patch_meta(ins)["files_touched"] == [CTL, PROPS]


def test_patch_meta_ignores_blank_lines_and_counts_new_files():
    diff = ("diff --git a/app/New.java b/app/New.java\nnew file mode 100644\n--- /dev/null\n+++ b/app/New.java\n"
            "@@ -0,0 +1,2 @@\n+class New {\n+}\n\n")
    assert patch_meta(diff) == {"files_touched": ["app/New.java"], "diff_lines": 2}


def test_patch_meta_counts_hunk_lines_that_look_like_headers():
    """A removed '-- x' content line reads '--- x'; an added '++ y' reads '+++ y'. Only hunk counts separate them
    from file headers, so neither may become a touched file and both must be counted."""
    diff = ("--- a/app/src/main/resources/schema.sql\n+++ b/app/src/main/resources/schema.sql\n"
            "@@ -1,2 +1,2 @@\n--- legacy comment\n+++ new comment\n select 1;\n")
    assert patch_meta(diff) == {"files_touched": ["app/src/main/resources/schema.sql"], "diff_lines": 2}


def test_patch_meta_marks_binary_patches_as_unknown_size():
    diff = (f"diff --git a/{SVC} b/{SVC}\nindex {'1' * 40}..{'2' * 40} 100644\nGIT binary patch\n"
            "literal 10\nRcmZ?wbaHlab#!H70ssJ500961\n\nliteral 10\nRcmZ?wbaHlab#!H70ssJ500961\n\n")
    assert patch_meta(diff) == {"files_touched": [SVC], "diff_lines": None, "binary": True}
    d = run(m=patch_meta(diff))
    assert d.decision == "ESCALATE"
    assert d.reasons == ("diff line count is unknown (binary patch), so its size cannot be checked",)


def test_binary_candidate_evidence_row_contract():
    """patch_meta gives diff_lines None for a binary patch, decide REJECTs it (the V0 policy refuses binary patches), and
    the evidence row must still be writable: a refused row would stop the run after its candidates were tested."""
    from pipeline import record
    diff = (f"diff --git a/{SVC} b/{SVC}\nindex {'1' * 40}..{'2' * 40} 100644\nGIT binary patch\n"
            "literal 10\nRcmZ?wbaHlab#!H70ssJ500961\n\nliteral 10\nRcmZ?wbaHlab#!H70ssJ500961\n\n")
    m = patch_meta(diff)
    g = gates(v0="fail", v1="not_run", v2="not_run", v3="not_run")
    d = diag(mode="live", oracle_localisation=False)
    dec = decide(g, d, m, CONFIG)
    assert (m["diff_lines"], m.get("binary"), dec.decision) == (None, True, "REJECT")
    row = record.build_row(run_id="r", fault_id="F06", gates=g, diagnosis=d,
                           patch={"candidate_id": "c", "provider_mode": "live", "diff": diff}, patch_meta=m,
                           decision=dec)
    record.validate_row(row)
    assert row["diff_lines"] is None and row["decision"] == "REJECT"


def _patch_meta_v1(diff: str) -> dict:
    """decide-v1's patch_meta, kept here only to show v2 gives the same answer on every well-formed diff."""
    files, changed = [], 0
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            for p in line.split()[2:4]:
                path = p[2:] if p[:2] in ("a/", "b/") else p
                if path not in files:
                    files.append(path)
        elif line.startswith(("+++ ", "--- ")):
            p = line[4:].split("\t")[0]
            path = p[2:] if p[:2] in ("a/", "b/") else p
            if path != "/dev/null" and path not in files:
                files.append(path)
        elif line[:1] in ("+", "-"):
            changed += 1
    return {"files_touched": files, "diff_lines": changed}


def test_patch_meta_counts_a_corrupt_hunk_like_v1():
    """A hunk longer than its @@ counts is refused by git; its lines are still counted, as decide-v1 did."""
    diff = "@@ -1,2 +1,2 @@\n context\n-a\n-b\n-c\n+d\n+e\n+f\n"
    assert patch_meta(diff) == _patch_meta_v1(diff) == {"files_touched": [], "diff_lines": 6}


def test_patch_meta_v2_matches_v1_on_every_scripted_diff():
    diffs = sorted(REPO.glob("faults/*/candidates/*.diff")) + sorted(REPO.glob("faults/*/inject.diff"))
    assert diffs
    for path in diffs:
        text = path.read_text(encoding="utf-8")
        assert patch_meta(text) == _patch_meta_v1(text), path


# ---------------------------------------------------------------- decide-v2: what the diagnosis may name

@pytest.mark.parametrize("path", [
    "app/.mvn/maven.config",
    "app/pom.xml",
    "app/Dockerfile",
    "app/src/test/java/com/autoimmune/orders/OrderControllerTest.java",
    "src/main/java/com/autoimmune/orders/OrderService.java",
    "app/src/main/../pom.xml",
    "app/src/main/.semgrepignore",
])
def test_diagnosed_file_outside_allowed_roots_escalates(path):
    d = run(d=diag(file=path, mode="live"), m=meta(files=[path], lines=1))
    assert d.decision == "ESCALATE"
    assert f"diagnosed file {path} is outside the allowed patch roots (app/src/main/)" in d.reasons


def test_diagnosed_file_must_be_a_known_production_source_when_given():
    new = "app/src/main/java/com/autoimmune/orders/Helper.java"
    d = decide(gates(), diag(file=new, mode="live"), meta(files=[new]), CONFIG, source_files={SVC, CTL})
    assert d.decision == "ESCALATE"
    assert d.reasons == (f"diagnosis names a file that is not a known production source file: {new}",)
    ok = decide(gates(), diag(file=SVC, mode="live"), meta(), CONFIG, source_files={SVC.replace("/", "\\"), CTL})
    assert ok.decision == "AUTO_APPLY"
    assert decide(gates(), diag(file=new), meta(files=[new]), CONFIG).decision == "AUTO_APPLY"   # not given: no check


@pytest.mark.parametrize("spelling", [
    SVC.replace("/", "\\"),
    "./" + SVC,
    "/" + SVC,
    ".\\" + SVC.replace("/", "\\"),
])
def test_paths_are_normalised_before_comparison(spelling):
    d = run(d=diag(file=spelling, mode="live"), m=meta(files=[SVC]))
    assert d.decision == "AUTO_APPLY", d.reasons
    d = run(d=diag(file=SVC), m=meta(files=[spelling]))
    assert d.decision == "AUTO_APPLY", d.reasons


@pytest.mark.parametrize("path, pattern", [
    ("app/src/main/resources/application-prod.properties", "application*.properties"),
    ("app/src/main/resources/Application.properties", "application.properties"),
    ("app/src/main/resources/application.yml", "application*.yml"),
    ("app/src/main/resources/application-dev.yaml", "application*.yaml"),
    ("app/src/main/resources/bootstrap.properties", "bootstrap*.properties"),
    ("app/src/main/resources/logback-spring.xml", "logback*.xml"),
    ("app/src/main/java/com/autoimmune/orders/Security/Auth.java", "security/"),
])
def test_sensitive_paths_are_case_insensitive_globs(path, pattern):
    d = run(d=diag(file=path), m=meta(files=[path]))
    assert d.decision == "ESCALATE"
    assert d.reasons == (f"diff touches a sensitive path: {path} (matches '{pattern}')",)


def test_build_and_container_files_are_sensitive():
    for path, pattern in (("app/Dockerfile", "Dockerfile"), ("app/pom.xml", "pom.xml")):
        d = run(d=diag(file=path), m=meta(files=[path]))
        assert f"diff touches a sensitive path: {path} (matches '{pattern}')" in d.reasons


@pytest.mark.parametrize("severity", [None, "", "UNKNOWN", "blocker"])
def test_unknown_finding_severity_is_treated_as_high(severity):
    d = run(g=gates(v3="fail", findings=[dict(SECRET, severity=severity)]))
    assert d.decision == "REJECT" and "new high-severity finding" in d.reasons[0]


@pytest.mark.parametrize("severity", ["WARNING", "INFO", "medium", "Low"])
def test_known_lower_severities_still_escalate(severity):
    assert run(g=gates(findings=[dict(SECRET, severity=severity)])).decision == "ESCALATE"


ORACLE_NOTE = "diagnosis used oracle localisation (benchmark-only; not a real diagnosis)"


@pytest.mark.parametrize("g, outcome", [(gates(), "AUTO_APPLY"), (gates(v1="fail"), "REJECT")])
def test_oracle_localisation_is_noted_without_changing_the_outcome(g, outcome):
    plain = run(g=g)
    noted = run(g=g, d=diag(oracle_localisation=True))
    assert plain.decision == noted.decision == outcome and plain.tier == noted.tier
    assert noted.reasons == plain.reasons + (ORACLE_NOTE,)


def test_policy_version_covers_allowed_roots():
    assert policy_version(CONFIG) != policy_version(dict(CONFIG, allowed_patch_roots=["app/"]))
    assert policy_version({k: v for k, v in CONFIG.items() if k != "allowed_patch_roots"}) == policy_version(CONFIG)


# ---------------------------------------------------------------- decide-v3: the overfitting check (not a gate)

HIT = {"file": SVC, "line": 28, "kind": "==", "literal": "2", "code": "if (total.compareTo(T) > 0 || id == 2) {"}
FOUND = "overfitting check found the patch special-casing value(s) of the visible target test: "


def test_an_overfitting_flag_escalates_and_names_the_special_cased_value():
    d = run(g=gates(overfit="fail", hits=[HIT]))
    assert (d.tier, d.decision) == ("medium", "ESCALATE")
    assert d.reasons == (FOUND + f"2 at {SVC}:28",)


def test_the_overfitting_check_never_rejects_and_comes_first_among_escalation_reasons():
    d = run(g=gates(overfit="fail", hits=[HIT], findings=[SECRET]), m=meta(lines=30))
    assert d.decision == "ESCALATE"
    assert d.reasons[0].startswith(FOUND) and len(d.reasons) == 3


def test_a_rejected_patch_is_rejected_for_its_gate_not_for_the_overfitting_check():
    d = run(g=gates(v2="fail", v3="not_run", overfit="not_run"))
    assert d.decision == "REJECT" and d.reasons == ("V2 (existing test suite) failed",)


@pytest.mark.parametrize("overfit, phrase", [
    ("not_run", "was not run, which is not a pass"),
    ("error", "hit a tool error, which is not a pass"),
    ("timeout", "timed out, which is not a pass"),
    ("skipped", "has status 'skipped'"),
    (None, "was not run, which is not a pass"),       # gates.json from before the check (gates-v3 and older)
])
def test_an_overfitting_check_that_did_not_pass_is_never_auto_applied(overfit, phrase):
    d = run(g=gates(overfit=overfit))
    assert d.decision == "ESCALATE" and d.reasons == (f"overfitting check {phrase}",)


def test_given_only_the_gates_section_the_overfitting_check_counts_as_not_run():
    d = run(g=gates()["gates"])
    assert d.decision == "ESCALATE" and d.reasons == ("overfitting check was not run, which is not a pass",)


def test_the_check_is_not_a_gate():
    assert "V4" not in decide_mod.GATE_NAMES and "V4" not in gates()["gates"]


def test_an_overfitting_pass_that_carries_hits_is_treated_as_a_fail():
    assert run(g=gates(overfit="pass", hits=[HIT])).decision == "ESCALATE"


def test_long_hit_lists_are_shortened():
    hits = [dict(HIT, line=n) for n in range(1, 8)]
    reason = run(g=gates(overfit="fail", hits=hits)).reasons[0]
    assert reason.endswith(f"2 at {SVC}:5 and 2 more") and f"{SVC}:6" not in reason
    assert run(g=gates(overfit="fail")).reasons[0] == FOUND + "no hit list recorded"


def test_an_overfitting_pass_keeps_auto_apply():
    d = run(g=gates(overfit="pass"))
    assert (d.tier, d.decision) == ("low", "AUTO_APPLY") and d.policy_version.startswith("decide-v3+")


def test_a_null_allowed_root_still_raises_type_error():
    """mypy --strict-optional: allowed_roots narrows normalise_path's None explicitly; a null entry in the config
    raises TypeError as `None + "/"` did, and real entries are unchanged."""
    with pytest.raises(TypeError):
        decide_mod.allowed_roots(dict(CONFIG, allowed_patch_roots=["app/src/main", None]))
    assert decide_mod.allowed_roots(dict(CONFIG, allowed_patch_roots=["./app\\src/main/"])) == ["app/src/main/"]


def test_a_touched_file_without_a_name_is_not_a_sensitive_path():
    """_sensitive_match is typed for the None that normalise_path can give; it was always treated as ''."""
    assert decide_mod._sensitive_match(None, ["*.yaml", "config/"]) is None


def test_hunk_lines_count_against_the_section_they_belong_to():
    diff = ("diff --git a/app/A.java b/app/A.java\n--- a/app/A.java\n+++ b/app/A.java\n@@ -1,2 +1,2 @@\n-x\n+y\n z\n"
            "diff --git a/app/B.java b/app/B.java\n--- a/app/B.java\n+++ b/app/B.java\n@@ -1 +1,2 @@\n a\n+b\n")
    a, b = decide_mod.parse_diff(diff)["files"]
    assert (a["added"], a["removed"], a["changed_hunks"]) == (1, 1, 1)
    assert (b["added"], b["removed"], b["changed_hunks"]) == (1, 0, 1)
    assert patch_meta(diff) == {"files_touched": ["app/A.java", "app/B.java"], "diff_lines": 3}
