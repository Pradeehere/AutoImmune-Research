import ast
import functools
import json
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import pytest

from pipeline import overfit, sandbox
from pipeline.decide import decide, patch_meta
from pipeline.providers import get_provider
from pipeline.sandbox import Exec

REPO = Path(__file__).resolve().parents[1]
F06_CORRECT = (REPO / "faults/F06/candidates/correct.diff").read_text(encoding="utf-8")
F06_INEFFECTIVE = (REPO / "faults/F06/candidates/ineffective.diff").read_text(encoding="utf-8")
SVC_REL = "src/main/java/com/autoimmune/orders/OrderService.java"
F06_FQN = "com.autoimmune.orders.F06TargetTest"
EXISTING_CLASSES = ["com.autoimmune.orders.CatalogHealthIndicatorTest", "com.autoimmune.orders.MetricsEndpointTest",
                    "com.autoimmune.orders.OrderControllerTest"]


@functools.lru_cache(maxsize=1)
def docker_skip_reason() -> str | None:
    """Why the Docker tests cannot run, or None. Evaluated lazily (only when a Docker test is selected), every
    command has a timeout, and no image other than the sandbox's own pinned images is used."""
    def ok(args, timeout=60):
        return subprocess.run(args, capture_output=True, timeout=timeout).returncode == 0
    try:
        if not ok(["docker", "info"], 30):
            return "docker daemon not reachable"
        for image in (sandbox.MAVEN_IMAGE, sandbox.SEMGREP_IMAGE):
            if not ok(["docker", "image", "inspect", image]):
                return f"image {image} not pulled"
        if not ok(["docker", "volume", "inspect", sandbox.M2_VOLUME]):
            return f"volume {sandbox.M2_VOLUME} missing"
        if not ok(["docker", "run", "--rm", "--network", "none", "-v", f"{sandbox.M2_VOLUME}:/m2:ro",
                   "--entrypoint", "test", sandbox.MAVEN_IMAGE, "-d", "/m2/repository"], 120):
            return f"volume {sandbox.M2_VOLUME} has no /repository populated"
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"docker unavailable: {e}"
    return None


@pytest.fixture(scope="session")
def docker():
    reason = docker_skip_reason()
    if reason:
        pytest.skip(reason)


@pytest.fixture
def isolated_tmp(tmp_path, monkeypatch):
    """The sandbox's temp dirs go to a private directory, so 'cleaned up' is exact and other sandbox users
    (a concurrent pipeline or oracle run) cannot make the check flaky."""
    d = tmp_path / "sbx-tmp"
    d.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(d))
    return d


# ------------------------------------------------------------- unit tests (Docker faked)

def surefire_xml(name: str, tests=1, failures=0, errors=0, skipped=0) -> str:
    cases = "".join(f'  <testcase name="t{i}" classname="{name}" time="0.01"/>\n' for i in range(tests))
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<testsuite xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
            f'name="{name}" time="0.1" tests="{tests}" errors="{errors}" skipped="{skipped}" failures="{failures}">\n'
            f"{cases}</testsuite>\n")


def _classes_in(tree: Path) -> list[str]:
    root = tree / "src" / "test" / "java"
    return sorted(p.relative_to(root).with_suffix("").as_posix().replace("/", ".") for p in root.rglob("*Test.java"))




def default_reports(gate: str, tree: Path, args: list[str]) -> dict | None:
    """What a real surefire run writes: one suite per executed test class, here 1 passing test each."""
    selected = [a.split("=", 1)[1] for a in args if a.startswith("-Dtest=")]
    classes = [c for c in _classes_in(tree) if not selected or c.rsplit(".", 1)[-1] in selected]
    return {c: {} for c in classes}


def scanned(tree: Path) -> list[str]:
    return sorted("/src/" + p.relative_to(tree).as_posix() for p in (tree / "src" / "main").rglob("*.java"))


def default_semgrep(tree: Path) -> dict:
    return {"version": "1.100.0", "results": [], "errors": [], "paths": {"scanned": scanned(tree)}, "skipped_rules": []}


class FakeDocker:
    """Stands in for run_container: records every container's args and the files in its mounted tree.

    Maven containers "pass" (exit 0) and, like surefire, write target/surefire-reports/TEST-*.xml into the mounted
    tree (reports(gate, tree, args) -> {suite: counts}, or None for "no reports written"). Semgrep containers print
    the JSON that semgrep(tree) returns: by default a clean scan that lists every production .java file as scanned.
    outcome(gate) -> Exec overrides what every container returns."""

    def __init__(self, outcome=None, reports=default_reports, semgrep=default_semgrep):
        self.calls = []
        self.outcome = outcome
        self.reports = reports
        self.semgrep = semgrep

    def __call__(self, name, args, timeout):
        mounts = {}
        for i, a in enumerate(args):
            if a == "-v":
                host, container, _mode = args[i + 1].rsplit(":", 2)
                mounts[container] = host
        files = []
        for host in mounts.values():
            if Path(host).is_dir():
                files += [p.relative_to(host).as_posix() for p in Path(host).rglob("*") if p.is_file()]
        gate = name.rsplit("-", 1)[-1].upper()
        self.calls.append({"gate": gate, "args": args, "files": files, "timeout": timeout, "mounts": mounts})
        if self.outcome is not None:
            ex = self.outcome(gate)
        elif gate == "V3":
            ex = Exec(0, 0.1, json.dumps(self.semgrep(Path(mounts["/src"]))), "")
        else:
            ex = Exec(0, 0.1, "[INFO] BUILD SUCCESS", "")
        if gate in ("V1", "V2") and "/work" in mounts and not ex.timed_out and self.reports:
            suites = self.reports(gate, Path(mounts["/work"]), args)
            if suites is not None:
                out = Path(mounts["/work"]) / "target" / "surefire-reports"
                out.mkdir(parents=True, exist_ok=True)
                for suite, counts in suites.items():
                    (out / f"TEST-{suite}.xml").write_text(surefire_xml(suite, **counts), encoding="utf-8")
        return ex


CANARY = "EVALUATOR-ONLY-CANARY"


def planted_repo(folder: Path, fault: str) -> Path:
    """app/, config/ and one fault with a hidden test and labels of its own. The real ones are not in a clean checkout, so
    there a test that only looks for them finds nothing whatever the sandbox does."""
    repo, src = folder / "planted", REPO / "faults" / fault
    shutil.copytree(REPO / "app", repo / "app", ignore=shutil.ignore_patterns("target"))
    shutil.copytree(REPO / "config", repo / "config")
    shutil.copytree(src / "target_test", repo / "faults" / fault / "target_test")
    for name in ("fault.json", "inject.diff"):
        shutil.copy2(src / name, repo / "faults" / fault / name)
    for name in (f"hidden_tests/{fault}HiddenTest.java", "candidates/labels.json"):
        path = repo / "faults" / fault / name
        path.parent.mkdir()
        path.write_text(f"// {CANARY}\n", encoding="utf-8")
    return repo


class WatchingDocker(FakeDocker):
    """FakeDocker that also reads every mounted file: `leaks` names those with evaluator-only content."""

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.leaks = []

    def __call__(self, name, args, timeout):
        ex = super().__call__(name, args, timeout)
        for host in map(Path, self.calls[-1]["mounts"].values()):
            files = [p for p in host.rglob("*") if p.is_file()] if host.is_dir() else [host] if host.is_file() else []
            self.leaks += [f"{self.calls[-1]['gate']}: {p.name}" for p in files if CANARY.encode() in p.read_bytes()]
        return ex


def test_the_watching_docker_sees_evaluator_material_when_it_is_mounted(tmp_path):
    fake = WatchingDocker()
    fake("x-v0", ["docker", "run", "-v", f"{planted_repo(tmp_path, 'F06')}:/work:ro"], 1)
    assert sorted(fake.leaks) == ["V0: F06HiddenTest.java", "V0: labels.json"]


def run_f06(tmp_path, monkeypatch, fake, diff=F06_CORRECT, cid="c1", **kw):
    monkeypatch.setattr(sandbox, "run_container", fake)
    return sandbox.run_gates("F06", {"candidate_id": cid, "diff": diff}, "unit", runs_dir=tmp_path / "runs", **kw)


def statuses(res):
    return tuple(res["gates"][g]["status"] for g in sandbox.GATES)


def test_trees_never_contain_hidden_tests_and_v2_excludes_target(tmp_path, monkeypatch, isolated_tmp):
    fake = WatchingDocker()
    monkeypatch.setattr(sandbox, "run_container", fake)
    res = sandbox.run_gates("F06", {"candidate_id": "c1", "diff": F06_CORRECT}, "unit", runs_dir=tmp_path,
                            repo=planted_repo(tmp_path, "F06"))

    assert [c["gate"] for c in fake.calls] == ["V0", "V1", "V2", "V3", "V3"]
    assert fake.leaks == []
    assert not [p.name for p in (tmp_path / "unit").rglob("*") if p.is_file() and CANARY in p.read_text(encoding="utf-8")]
    for c in fake.calls:
        assert not [f for f in c["files"] if "Hidden" in f or "hidden_tests" in f or "labels.json" in f]
        a = c["args"]
        assert a[a.index("--network") + 1] == "none" and a[a.index("--memory") + 1] == "2g"
        assert a[a.index("--memory-swap") + 1] == "2g"                   # no swap beyond the memory limit
        assert a[a.index("--cpus") + 1] == "2" and a[a.index("--user") + 1] != "0:0"
        assert "--cap-drop" in a
    v1, v2 = fake.calls[1], fake.calls[2]
    assert "src/test/java/com/autoimmune/orders/F06TargetTest.java" in v1["files"]
    assert "-Dtest=F06TargetTest" in v1["args"]
    assert not [f for f in v2["files"] if "TargetTest" in f]
    assert f"{sandbox.M2_VOLUME}:/m2:ro" in v1["args"]
    assert [c["timeout"] for c in fake.calls] == [300, 300, 600, 300, 300]
    assert res["passed_all"] is True
    saved = json.loads((tmp_path / "unit/c1/gates.json").read_text(encoding="utf-8"))
    assert saved == res and "candidate_kind" not in json.dumps(saved)
    assert saved["gates_version"] == "gates-v4"


def test_bad_diff_fails_v0_without_docker_and_cleans_up(tmp_path, monkeypatch, isolated_tmp):
    fake = FakeDocker()
    monkeypatch.setattr(sandbox, "run_container", fake)
    bad = F06_CORRECT.replace("compareTo(DISCOUNT_THRESHOLD) > 0", "compareTo(NOPE) > 0")
    res = sandbox.run_gates("F06", {"candidate_id": "bad", "diff": bad}, "unit", runs_dir=tmp_path)
    g = res["gates"]
    assert g["V0"]["status"] == "fail" and "patch does not apply" in g["V0"]["log_tail"]
    assert [g[x]["status"] for x in ("V1", "V2", "V3")] == ["not_run"] * 3
    assert fake.calls == [] and res["passed_all"] is False
    assert list(isolated_tmp.iterdir()) == []


def test_timeout_is_never_a_pass_and_stops_later_gates(tmp_path, monkeypatch, isolated_tmp):
    def outcome(gate):
        return Exec(None, 300.0, "partial", "", timed_out=True) if gate == "V1" else Exec(0, 1.0, "", "")
    monkeypatch.setattr(sandbox, "run_container", FakeDocker(outcome))
    res = sandbox.run_gates("F06", {"candidate_id": "t", "diff": F06_CORRECT}, "unit", runs_dir=tmp_path)
    g = res["gates"]
    assert (g["V0"]["status"], g["V1"]["status"], g["V2"]["status"], g["V3"]["status"]) == \
        ("pass", "timeout", "not_run", "not_run")
    assert res["passed_all"] is False and list(isolated_tmp.iterdir()) == []


@pytest.mark.parametrize("ex, status", [
    (Exec(0, 1, "", ""), "pass"),
    (Exec(1, 1, "[ERROR] Tests run: 1, Failures: 1", ""), "fail"),
    (Exec(1, 1, "[ERROR] COMPILATION ERROR", ""), "fail"),
    (Exec(1, 1, "Cannot access central (https://repo.maven.apache.org/maven2) in offline mode", ""), "error"),
    (Exec(125, 1, "", "docker: Error response from daemon: ..."), "error"),
    (Exec(137, 1, "", ""), "error"),
    (Exec(None, 1, "", "could not start docker"), "error"),
    (Exec(None, 300, "", "", timed_out=True), "timeout"),
])
def test_classify(ex, status):
    assert sandbox.classify(ex) == status


def test_new_findings_ignore_line_shifts():
    f = {"rule_id": "r", "file": "app/X.java", "severity": "ERROR", "message": "m", "_key": "String s = a + b;"}
    base = [dict(f, line=10)]
    patched = [dict(f, line=14), dict(f, line=20, _key="String t = c + d;")]
    assert [x["line"] for x in sandbox.new_findings(base, patched)] == [20]


def test_new_findings_count_duplicates_and_keep_severity():
    f = {"rule_id": "r", "file": "app/X.java", "severity": "WARNING", "message": "m", "_key": "k();"}
    base = [dict(f, line=1)]
    patched = [dict(f, line=1), dict(f, line=5), dict(f, line=9, rule_id="q", severity="ERROR")]
    new = sandbox.new_findings(base, patched)
    assert [(x["rule_id"], x["line"], x["severity"]) for x in new] == [("r", 5, "WARNING"), ("q", 9, "ERROR")]
    assert all("_key" not in x for x in new)
    assert sandbox.new_findings(base, [dict(f, line=1, _key="k(1);")])[0]["line"] == 1     # changed code is new


# ------------------------------------------------------------- V1/V2: test-execution evidence (surefire reports)

def test_v1_v2_force_tests_to_run(tmp_path, monkeypatch, isolated_tmp):
    fake = FakeDocker()
    res = run_f06(tmp_path, monkeypatch, fake)
    assert res["passed_all"] is True
    for call in fake.calls[1:3]:
        for flag in ("-DskipTests=false", "-Dmaven.test.skip=false", "-Dmaven.test.failure.ignore=false",
                     "-Dsurefire.failIfNoSpecifiedTests=true"):
            assert flag in call["args"], (call["gate"], flag)
    v1, v2 = res["gates"]["V1"], res["gates"]["V2"]
    assert v1["test_reports"]["target"] == {"suite": F06_FQN, "tests": 1, "failures": 0, "errors": 0, "skipped": 0}
    assert v2["test_reports"]["totals"]["tests"] == 3 and len(v2["test_reports"]["suites"]) == 3
    assert v2["test_reports"]["required_classes"] == {"classes": EXISTING_CLASSES, "not_run": []}
    assert v2["test_evidence"] == ("3 test(s) executed and passed in 3 suite(s); 0 skipped; "
                                   "all 3 existing test classes ran")


def test_v1_exit_0_without_reports_is_an_error_not_a_pass(tmp_path, monkeypatch, isolated_tmp):
    """What `-DskipTests` (e.g. from .mvn/maven.config or the pom) looks like: Maven exits 0, nothing ran."""
    res = run_f06(tmp_path, monkeypatch, FakeDocker(reports=lambda g, t, a: None))
    v1 = res["gates"]["V1"]
    assert statuses(res) == ("pass", "error", "not_run", "not_run")
    assert "no surefire reports" in v1["test_evidence"] and v1["exit_code"] == 0


@pytest.mark.parametrize("counts, why", [
    ({"tests": 0}, "executed 0 tests"),
    ({"tests": 2, "skipped": 1}, "skipped 1"),
    ({"tests": 2, "failures": 1}, "1 failure(s) and 0 error(s)"),
    ({"tests": 2, "errors": 2}, "0 failure(s) and 2 error(s)"),
])
def test_v1_exit_0_with_bad_target_counts_fails(tmp_path, monkeypatch, isolated_tmp, counts, why):
    res = run_f06(tmp_path, monkeypatch, FakeDocker(reports=lambda g, t, a: {F06_FQN: counts}))
    assert statuses(res) == ("pass", "fail", "not_run", "not_run")
    assert why in res["gates"]["V1"]["test_evidence"]


def test_v1_target_class_missing_from_reports_fails(tmp_path, monkeypatch, isolated_tmp):
    res = run_f06(tmp_path, monkeypatch, FakeDocker(reports=lambda g, t, a: {"com.autoimmune.orders.OtherTest": {}}))
    assert statuses(res) == ("pass", "fail", "not_run", "not_run")
    assert "executed 0 tests" in res["gates"]["V1"]["test_evidence"]


def test_v2_exit_0_with_failures_fails(tmp_path, monkeypatch, isolated_tmp):
    """What `-Dmaven.test.failure.ignore=true` looks like: Maven exits 0 although a test failed."""
    def reports(gate, tree, args):
        suites = default_reports(gate, tree, args)
        if gate == "V2":
            suites["com.autoimmune.orders.OrderControllerTest"] = {"tests": 5, "failures": 1}
        return suites
    res = run_f06(tmp_path, monkeypatch, FakeDocker(reports=reports))
    assert statuses(res) == ("pass", "pass", "fail", "not_run")
    assert "1 failure(s)" in res["gates"]["V2"]["test_evidence"]


def test_v2_exit_0_with_every_test_skipped_fails(tmp_path, monkeypatch, isolated_tmp):
    """GATES-R3: surefire's 'tests' count includes skipped tests; a suite where everything was skipped ran nothing."""
    def reports(gate, tree, args):
        suites = default_reports(gate, tree, args)
        return {c: ({"tests": 2, "skipped": 2} if gate == "V2" else v) for c, v in suites.items()}
    res = run_f06(tmp_path, monkeypatch, FakeDocker(reports=reports))
    assert statuses(res) == ("pass", "pass", "fail", "not_run")
    assert res["gates"]["V2"]["test_evidence"] == "the test suite executed 0 tests (6 reported, 6 skipped)"


def test_v2_reports_executed_and_skipped_separately(tmp_path, monkeypatch, isolated_tmp):
    def reports(gate, tree, args):
        suites = default_reports(gate, tree, args)
        if gate == "V2":
            suites["com.autoimmune.orders.OrderControllerTest"] = {"tests": 9, "skipped": 1}
        return suites
    res = run_f06(tmp_path, monkeypatch, FakeDocker(reports=reports))
    assert statuses(res) == ("pass",) * 4
    assert res["gates"]["V2"]["test_evidence"].startswith("10 test(s) executed and passed in 3 suite(s); 1 skipped")


@pytest.mark.parametrize("change, missing", [
    ({"drop": "com.autoimmune.orders.OrderControllerTest"}, "com.autoimmune.orders.OrderControllerTest"),
    ({"skip": "com.autoimmune.orders.MetricsEndpointTest"}, "com.autoimmune.orders.MetricsEndpointTest"),
])
def test_v2_fails_when_an_existing_test_class_did_not_run(tmp_path, monkeypatch, isolated_tmp, change, missing):
    """GATES-R1 (4): a narrowed suite (e.g. -Dtest or an excludes file from a config the policy failed to stop)
    exits 0 with fewer report files; every test class of the unpatched app/src/test must have executed a test."""
    def reports(gate, tree, args):
        suites = default_reports(gate, tree, args)
        if gate == "V2":
            suites.pop(change.get("drop"), None)
            if "skip" in change:
                suites[change["skip"]] = {"tests": 1, "skipped": 1}
        return suites
    res = run_f06(tmp_path, monkeypatch, FakeDocker(reports=reports))
    v2 = res["gates"]["V2"]
    assert statuses(res) == ("pass", "pass", "fail", "not_run")
    assert v2["test_reports"]["required_classes"]["not_run"] == [missing]
    assert v2["test_evidence"].startswith(f"existing test class(es) executed no test: {missing}")


def test_existing_test_classes_follow_surefire_default_includes(tmp_path):
    root = tmp_path / "app" / "src" / "test" / "java" / "p"
    root.mkdir(parents=True)
    for name, body in {"FooTest": "class FooTest {}", "TestBar": "class TestBar {}", "BazTests": "class BazTests {}",
                       "QuxTestCase": "class QuxTestCase {}", "Helper": "class Helper {}",
                       "BaseTest": "public abstract class BaseTest {}", "ApiTest": "interface ApiTest {}",
                       "Outer$InnerTest": "class X {}"}.items():
        (root / f"{name}.java").write_text(body, encoding="utf-8")
    assert sandbox.existing_test_classes(tmp_path / "app") == ["p.BazTests", "p.FooTest", "p.QuxTestCase", "p.TestBar"]
    assert sandbox.existing_test_classes(REPO / "app") == EXISTING_CLASSES


def test_v2_existing_classes_come_from_the_unpatched_tree(tmp_path, monkeypatch, isolated_tmp):
    """The required classes are read before the candidate is applied, so a diff cannot shrink the list."""
    seen = []
    real = sandbox.existing_test_classes

    def spy(app):
        seen.append((Path(app).parent.name, real(app)))
        return seen[-1][1]
    monkeypatch.setattr(sandbox, "existing_test_classes", spy)
    run_f06(tmp_path, monkeypatch, FakeDocker())
    assert seen == [("base", EXISTING_CLASSES)]


def test_v2_exit_0_with_zero_tests_fails(tmp_path, monkeypatch, isolated_tmp):
    res = run_f06(tmp_path, monkeypatch, FakeDocker(
        reports=lambda g, t, a: default_reports(g, t, a) if g == "V1" else {"com.autoimmune.orders.X": {"tests": 0}}))
    assert statuses(res) == ("pass", "pass", "fail", "not_run")
    assert "executed 0 tests" in res["gates"]["V2"]["test_evidence"]


def test_unparseable_report_is_an_error(tmp_path, monkeypatch, isolated_tmp):
    class Broken(FakeDocker):
        def __call__(self, name, args, timeout):
            ex = super().__call__(name, args, timeout)
            if self.calls[-1]["gate"] == "V1":
                d = Path(self.calls[-1]["mounts"]["/work"]) / "target" / "surefire-reports"
                (d / f"TEST-{F06_FQN}.xml").write_text("<testsuite name=", encoding="utf-8")
            return ex
    res = run_f06(tmp_path, monkeypatch, Broken())
    assert statuses(res) == ("pass", "error", "not_run", "not_run")
    assert "unparseable" in res["gates"]["V1"]["test_evidence"]


def test_failed_maven_keeps_its_status_and_records_reports(tmp_path, monkeypatch, isolated_tmp):
    def outcome(gate):
        return Exec(1, 1.0, "[ERROR] Tests run: 1, Failures: 1", "") if gate == "V1" else Exec(0, 1.0, "", "")
    res = run_f06(tmp_path, monkeypatch, FakeDocker(outcome, reports=lambda g, t, a: {F06_FQN: {"failures": 1}}))
    assert statuses(res) == ("pass", "fail", "not_run", "not_run")
    assert res["gates"]["V1"]["test_reports"]["target"]["failures"] == 1


def test_parse_surefire_reports_reads_testsuites_wrapper(tmp_path):
    d = tmp_path / "target" / "surefire-reports"
    d.mkdir(parents=True)
    (d / "TEST-a.xml").write_text('<testsuites><testsuite name="a.B" tests="2" failures="0" errors="0" skipped="1"/>'
                                  '</testsuites>', encoding="utf-8")
    suites, err = sandbox.parse_surefire_reports(tmp_path)
    assert err is None and suites == [{"suite": "a.B", "tests": 2, "failures": 0, "errors": 0, "skipped": 1}]
    (d / "TEST-c.xml").write_text('<testsuite name="c.D" tests="x"/>', encoding="utf-8")
    assert sandbox.parse_surefire_reports(tmp_path)[0] is None


@pytest.mark.parametrize("attrs", ['tests="1" failures="0" errors="0"', 'tests="1" failures="0" errors="0" skipped=""'])
def test_a_report_without_a_test_count_is_unparseable(tmp_path, attrs):
    d = tmp_path / "target" / "surefire-reports"
    d.mkdir(parents=True)
    (d / "TEST-a.xml").write_text(f'<testsuite name="a.B" {attrs}/>', encoding="utf-8")
    assert sandbox.parse_surefire_reports(tmp_path) == (
        None, "unparseable surefire report TEST-a.xml: missing or non-integer test counts")


def test_test_dir_defaults_and_refuses_paths_outside_the_test_tree():
    assert sandbox._test_dir({}) == sandbox._test_dir({"test_dir": None}) == sandbox.TEST_DIR
    assert sandbox._test_dir({"test_dir": "./app/src/test/java/x/"}) == "app/src/test/java/x"
    with pytest.raises(sandbox.SandboxError):
        sandbox._test_dir({"test_dir": "app/src/main/java"})


def test_patch_policy_refuses_a_missing_root_instead_of_widening_the_scope():
    with pytest.raises(TypeError):
        sandbox.patch_policy(F06_CORRECT, [None])
    assert sandbox.patch_policy(F06_CORRECT, ("app/src/main/java",))["ok"] is True


def test_semgrep_without_findings_or_error_is_an_error_not_a_pass(tmp_path, monkeypatch, isolated_tmp):
    """_semgrep's contract: findings None only with an error. If it ever broke, V3 records an error."""
    scan = sandbox._semgrep

    def broken(tree, *a, **k):
        ex, findings, err, warn = scan(tree, *a, **k)
        return (ex, None, None, warn) if tree.parent.name == "patched" else (ex, findings, err, warn)
    monkeypatch.setattr(sandbox, "_semgrep", broken)
    v3 = run_f06(tmp_path, monkeypatch, FakeDocker())["gates"]["V3"]
    assert v3["status"] == "error" and v3["new_findings"] is None
    assert "semgrep returned no findings and no error" in v3["log_tail"]


# ------------------------------------------------------------- V3: Semgrep parsing and fail-closed paths

def sg_finding(line: int, rule="runtime-exec", severity="ERROR", rel=SVC_REL) -> dict:
    extra = {"message": "m", "lines": "requires login"}
    if severity is not None:
        extra["severity"] = severity
    return {"check_id": f"rules.{rule}", "path": f"/src/{rel}", "start": {"line": line, "col": 1, "offset": 0},
            "end": {"line": line, "col": 5, "offset": 4}, "extra": extra}


def semgrep_with(patched_extra=None, baseline_extra=None, **top):
    """A clean scan, plus extra results (patched_extra / baseline_extra) and top-level fields (patched={...})."""
    def payload(tree):
        which = "patched" if tree.parent.name == "patched" else "baseline"
        data = default_semgrep(tree)
        data["results"] = list((patched_extra if which == "patched" else baseline_extra) or [])
        data.update(top.get(which, {}))
        return data
    return payload


def test_semgrep_ignores_nosem_comments(tmp_path, monkeypatch, isolated_tmp):
    fake = FakeDocker()
    run_f06(tmp_path, monkeypatch, fake)
    v3 = [c for c in fake.calls if c["gate"] == "V3"]
    assert len(v3) == 2 and all("--disable-nosem" in c["args"] for c in v3)


@pytest.mark.parametrize("severity, status", [
    ("ERROR", "fail"), ("HIGH", "fail"), ("CRITICAL", "fail"), (None, "fail"), ("BOGUS", "fail"),
    ("WARNING", "pass"), ("INFO", "pass"),
])
def test_new_finding_severity_decides_v3(tmp_path, monkeypatch, isolated_tmp, severity, status):
    res = run_f06(tmp_path, monkeypatch, FakeDocker(semgrep=semgrep_with([sg_finding(39, severity=severity)])))
    v3 = res["gates"]["V3"]
    assert v3["status"] == status
    assert [(f["rule_id"], f["file"], f["line"], f["severity"]) for f in v3["new_findings"]] == \
        [("runtime-exec", "app/" + SVC_REL, 39, severity)]
    assert (v3["baseline_findings"], v3["patched_findings"]) == (0, 1)


def test_pre_existing_finding_is_not_new(tmp_path, monkeypatch, isolated_tmp):
    """Same rule, file and code in baseline and patched: not new; a second copy of it is new."""
    res = run_f06(tmp_path, monkeypatch, FakeDocker(semgrep=semgrep_with(
        [sg_finding(12), sg_finding(12)], [sg_finding(12)])))
    v3 = res["gates"]["V3"]
    assert v3["status"] == "fail" and len(v3["new_findings"]) == 1


@pytest.mark.parametrize("payload, why", [
    ({"errors": [{"level": "warn", "type": "Syntax error", "message": "partial parse",
                  "path": "/src/" + SVC_REL}]}, "error(s) on production code"),
    ({"errors": [{"level": "warn", "type": "Timeout", "message": "t", "spans": [{"file": "/src/" + SVC_REL}]}]},
     "error(s) on production code"),
    ({"errors": [{"level": "error", "type": "Rule parse error", "message": "bad rule"}]}, "reported 1 error(s)"),
    ({"paths": {"scanned": []}}, "did not scan"),
    ({"paths": {}}, "did not report the scanned paths"),
    ({"skipped_rules": [{"rule_id": "runtime-exec"}]}, "skipped 1 rule(s)"),
])
def test_incomplete_scan_is_an_error(tmp_path, monkeypatch, isolated_tmp, payload, why):
    res = run_f06(tmp_path, monkeypatch, FakeDocker(semgrep=semgrep_with(patched=payload)))
    v3 = res["gates"]["V3"]
    assert v3["status"] == "error" and v3["new_findings"] is None
    assert why in v3["log_tail"], v3["log_tail"]


def test_unrelated_warning_is_recorded_but_not_fatal(tmp_path, monkeypatch, isolated_tmp):
    warn = {"level": "warn", "type": "Other", "message": "something about the rules file"}
    res = run_f06(tmp_path, monkeypatch, FakeDocker(semgrep=semgrep_with(patched={"errors": [warn]})))
    assert res["gates"]["V3"]["status"] == "pass" and res["gates"]["V3"]["semgrep_warnings"] == 1


@pytest.mark.parametrize("ex, status", [
    (Exec(2, 1.0, "", "boom"), "error"),
    (Exec(0, 1.0, "not json", ""), "error"),
    (Exec(None, 300.0, "", "", timed_out=True), "timeout"),
])
def test_semgrep_tool_failures_are_never_a_pass(tmp_path, monkeypatch, isolated_tmp, ex, status):
    res = run_f06(tmp_path, monkeypatch, FakeDocker(lambda gate: ex if gate == "V3" else Exec(0, 0.1, "", "")))
    assert res["gates"]["V3"]["status"] == status and res["gates"]["V3"]["new_findings"] is None


# ------------------------------------------------------------- git apply: isolation, return code, effect

def test_git_apply_ignores_an_enclosing_repository(tmp_path, monkeypatch):
    """A temp dir inside a git work tree made `git apply` skip 'diff --git' patches silently (rc 0)."""
    outer = tmp_path / "checkout"
    nested = outer / "tmp" / "sbx"
    shutil.copytree(REPO / "app" / "src" / "main", nested / "app" / "src" / "main")
    subprocess.run(["git", "init", "-q"], cwd=outer, check=True, capture_output=True)
    monkeypatch.setenv("GIT_DIR", str(outer / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(outer))
    inject = (REPO / "faults/F06/inject.diff").read_text(encoding="utf-8")
    before = (nested / "app" / SVC_REL).read_bytes()
    r = sandbox._git_apply(nested, inject, check=False)
    assert r.returncode == 0, r.stderr
    assert (nested / "app" / SVC_REL).read_bytes() != before


def test_gates_patch_the_tree_when_temp_is_inside_a_git_repo(tmp_path, monkeypatch):
    outer = tmp_path / "checkout"
    (outer / "tmp").mkdir(parents=True)
    subprocess.run(["git", "init", "-q"], cwd=outer, check=True, capture_output=True)
    monkeypatch.setattr(tempfile, "tempdir", str(outer / "tmp"))
    fake = FakeDocker()
    seen = []

    def spy(name, args, timeout):
        ex = fake(name, args, timeout)
        if fake.calls[-1]["gate"] in ("V0", "V1"):
            seen.append((Path(fake.calls[-1]["mounts"]["/work"]) / SVC_REL).read_text(encoding="utf-8"))
        return ex
    monkeypatch.setattr(sandbox, "run_container", spy)
    sandbox.run_gates("F06", {"candidate_id": "x", "diff": F06_INEFFECTIVE}, "unit", runs_dir=tmp_path / "runs")
    assert len(seen) == 2 and all("RoundingMode.HALF_EVEN" in s and "DISCOUNT_THRESHOLD) > 0" in s for s in seen)


def test_failed_real_apply_is_a_v0_error(tmp_path, monkeypatch, isolated_tmp):
    real = sandbox._git_apply

    def flaky(cwd, diff, check):
        if not check and diff == F06_CORRECT:
            return subprocess.CompletedProcess(["git", "apply"], 1, "", "error: unable to write file")
        return real(cwd, diff, check)
    monkeypatch.setattr(sandbox, "_git_apply", flaky)
    fake = FakeDocker()
    res = run_f06(tmp_path, monkeypatch, fake)
    assert statuses(res) == ("error", "not_run", "not_run", "not_run")
    assert res["gates"]["V0"]["step"] == "git apply" and "unable to write" in res["gates"]["V0"]["log_tail"]
    assert fake.calls == []


def test_silently_skipped_apply_is_a_v0_error(tmp_path, monkeypatch, isolated_tmp):
    real = sandbox._git_apply

    def skip(cwd, diff, check):
        if not check and diff == F06_CORRECT:
            return subprocess.CompletedProcess(["git", "apply"], 0, "", "")
        return real(cwd, diff, check)
    monkeypatch.setattr(sandbox, "_git_apply", skip)
    fake = FakeDocker()
    res = run_f06(tmp_path, monkeypatch, fake)
    assert statuses(res) == ("error", "not_run", "not_run", "not_run")
    assert res["gates"]["V0"]["step"] == "git apply" and "was not changed" in res["gates"]["V0"]["log_tail"]
    assert fake.calls == []


def test_textual_no_op_patch_is_not_an_apply_error(tmp_path, monkeypatch, isolated_tmp):
    """Two recorded live F06 candidates replace a line by the same line: git applies them and nothing changes.
    Under gates-v1 they passed V0 (and failed V1); the apply-effect check must not turn them into V0 errors."""
    noop = F06_INEFFECTIVE.replace("RoundingMode.HALF_EVEN", "RoundingMode.HALF_UP")
    res = run_f06(tmp_path, monkeypatch, FakeDocker(), diff=noop)
    assert res["gates"]["V0"]["status"] == "pass" and res["gates"]["V0"]["step"] == "mvn compile"


def test_git_runs_without_inherited_repository_variables(monkeypatch, tmp_path):
    for var in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        monkeypatch.setenv(var, "x")
    env = sandbox._git_env(tmp_path / "w")
    assert not {"GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"} & set(env)
    assert env["GIT_CEILING_DIRECTORIES"] == os.path.realpath(tmp_path)


# ------------------------------------------------------------- fault.json test_dir, V0 timing

def test_target_test_goes_to_fault_test_dir(tmp_path, monkeypatch, isolated_tmp):
    repo = tmp_path / "repo"
    shutil.copytree(REPO / "app", repo / "app", ignore=shutil.ignore_patterns("target"))
    shutil.copytree(REPO / "config", repo / "config")
    (repo / "faults" / "F06" / "target_test").mkdir(parents=True)
    shutil.copy2(REPO / "faults/F06/inject.diff", repo / "faults/F06/inject.diff")
    shutil.copy2(REPO / "faults/F06/target_test/F06TargetTest.java", repo / "faults/F06/target_test")
    fault = json.loads((REPO / "faults/F06/fault.json").read_text(encoding="utf-8"))
    fault["test_dir"] = "app/src/test/java/com/autoimmune/orders/target"
    (repo / "faults/F06/fault.json").write_text(json.dumps(fault), encoding="utf-8")
    fake = FakeDocker()
    monkeypatch.setattr(sandbox, "run_container", fake)
    sandbox.run_gates("F06", {"candidate_id": "c", "diff": F06_CORRECT}, "unit", repo=repo, runs_dir=tmp_path / "r")
    assert "src/test/java/com/autoimmune/orders/target/F06TargetTest.java" in fake.calls[1]["files"]

    fault["test_dir"] = "app/src/main/java"           # a target test must never land in production code
    (repo / "faults/F06/fault.json").write_text(json.dumps(fault), encoding="utf-8")
    with pytest.raises(sandbox.SandboxError):
        sandbox.run_gates("F06", {"candidate_id": "c", "diff": F06_CORRECT}, "unit", repo=repo, runs_dir=tmp_path / "r")


def test_v0_records_host_and_container_time_separately(tmp_path, monkeypatch, isolated_tmp):
    import time
    measured = []

    def outcome(gate):
        start = time.monotonic()
        time.sleep(0.3)
        measured.append(time.monotonic() - start)
        return Exec(0, measured[-1], "", "")
    res = run_f06(tmp_path, monkeypatch, FakeDocker(outcome))
    v0 = res["gates"]["V0"]
    assert v0["container_seconds"] == round(measured[0], 1) and v0["host_seconds"] >= 0
    assert abs(v0["seconds"] - (v0["host_seconds"] + v0["container_seconds"])) <= 0.11
    assert v0["seconds"] >= v0["container_seconds"]          # "seconds" keeps its v1 meaning: the whole V0 step


# ------------------------------------------------------------- hygiene of the test suite itself

def test_tests_never_write_gate_artifacts_into_live_runs():
    """Every run_gates call in tests/ (direct, or handed to an executor) passes runs_dir (W4)."""
    offenders = []
    for path in sorted((REPO / "tests").glob("test_*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            refs = [node.func] + list(node.args)
            if any((isinstance(n, ast.Attribute) and n.attr == "run_gates") or
                   (isinstance(n, ast.Name) and n.id == "run_gates") for n in refs) \
                    and "runs_dir" not in {k.arg for k in node.keywords}:
                offenders.append(f"{path.name}:{node.lineno}")
    assert offenders == []


def test_importing_this_module_runs_no_docker_command():
    """`pytest -m "not docker"` must not touch Docker: the readiness probe is lazy."""
    code = ("import subprocess, sys\ncalls = []\nreal = subprocess.run\n"
            "def spy(*a, **k):\n"
            "    args = a[0] if a else k.get('args')\n"
            "    if 'docker' in str(args):\n"
            "        calls.append(args)\n"
            "        raise OSError('docker disabled in this check')\n"
            "    return real(*a, **k)\n"
            "subprocess.run = spy\nsys.path.insert(0, 'tests')\nimport test_sandbox\n"
            "print('DOCKER_CALLS', len(calls))\n")
    out = subprocess.run([sys.executable, "-B", "-c", code], cwd=REPO, capture_output=True, text=True, timeout=300)
    assert "DOCKER_CALLS 0" in out.stdout, out.stdout + out.stderr


# ------------------------------------------------------------- Docker: network and cleanup

NET_CHECK = """
import java.net.*;
public class NetCheck {
    public static void main(String[] a) {
        int reached = 0;
        try { InetAddress.getByName("repo.maven.apache.org"); System.out.println("dns: resolved"); reached++; }
        catch (Exception e) { System.out.println("dns: blocked (" + e.getClass().getSimpleName() + ")"); }
        try (Socket s = new Socket()) { s.connect(new InetSocketAddress("1.1.1.1", 443), 3000);
             System.out.println("tcp 1.1.1.1:443: connected"); reached++; }
        catch (Exception e) { System.out.println("tcp 1.1.1.1:443: blocked (" + e.getMessage() + ")"); }
        System.exit(reached == 0 ? 0 : 3);
    }
}
"""


def _net_check(tmp_path, network):
    (tmp_path / "NetCheck.java").write_text(NET_CHECK, encoding="utf-8")
    name = sandbox._container_name("net")
    args = sandbox.sandbox_args(name, [(str(tmp_path), "/work", "ro")], workdir="/work", network=network)
    java = sandbox.run_container(name, args + ["--entrypoint", "java", sandbox.MAVEN_IMAGE, "/work/NetCheck.java"], 120)
    name = sandbox._container_name("curl")
    args = sandbox.sandbox_args(name, [], network=network)
    curl = sandbox.run_container(name, args + ["--entrypoint", "curl", sandbox.MAVEN_IMAGE, "-sS", "-m", "5",
                                               "-o", "/dev/null", "https://repo.maven.apache.org/maven2/"], 60)
    return java, curl


@pytest.mark.docker
@pytest.mark.usefixtures("docker")
def test_network_is_blocked_inside_sandbox(tmp_path):
    java, curl = _net_check(tmp_path, "none")
    print(java.stdout, curl.stderr)
    assert java.exit_code == 0, java.output            # NetCheck exits 0 only if DNS and TCP both failed
    assert "dns: blocked" in java.stdout and "tcp 1.1.1.1:443: blocked" in java.stdout
    assert curl.exit_code not in (0, None), curl.output  # curl could not fetch Maven Central


@pytest.mark.docker
@pytest.mark.usefixtures("docker")
def test_network_check_detects_access_when_network_allowed(tmp_path):
    """Positive control: the same probe on Docker's default bridge must see the network, or the test above proves nothing."""
    java, curl = _net_check(tmp_path, "bridge")
    if java.exit_code == 0 and curl.exit_code != 0:
        pytest.skip("host has no internet access; control not possible")
    assert java.exit_code == 3 and curl.exit_code == 0, java.output + curl.output


@pytest.mark.docker
@pytest.mark.usefixtures("docker")
def test_timeout_kills_and_removes_container():
    name = sandbox._container_name("sleep")
    args = sandbox.sandbox_args(name, []) + ["--entrypoint", "sleep", sandbox.MAVEN_IMAGE, "120"]
    ex = sandbox.run_container(name, args, timeout=5)
    assert ex.timed_out and sandbox.classify(ex) == "timeout"
    left = subprocess.run(["docker", "ps", "-aq", "--filter", f"name={name}"], capture_output=True, text=True,
                          timeout=60)
    assert left.stdout.strip() == ""


def test_runner_cleanup_timeout_cannot_leave_a_passing_result(monkeypatch):
    calls = []

    def run(args, **options):
        calls.append((args, options["timeout"]))
        if args[:2] == ["docker", "rm"]:
            raise subprocess.TimeoutExpired(args, options["timeout"])
        return subprocess.CompletedProcess(args, 0, "completed", "")

    monkeypatch.setattr(sandbox.subprocess, "run", run)
    result = sandbox.run_container("fixture", ["docker", "run"], 30)
    assert sandbox.classify(result) == "error"
    assert calls == [(["docker", "run"], 30), (["docker", "rm", "-f", "fixture"], 15)]


# ------------------------------------------------------------- Docker: real gates for every scripted candidate

CASES = [(f, k) for f in ("F06", "F01", "F04")
         for k in ("correct", "overfitting", "regressive", "insecure", "slow", "ineffective")
         if (REPO / "faults" / f / "candidates" / f"{k}.diff").exists()]


@pytest.fixture(scope="module")
def gate_results(docker, tmp_path_factory):
    """Run V0-V3 for every scripted candidate (2 sandboxes at a time). Artifacts go to a pytest temp dir,
    never into the live runs/ (W4)."""
    runs_dir = tmp_path_factory.mktemp("gate-runs")
    run_id = "pytest-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    jobs = []
    for fault in ("F06", "F01", "F04"):
        for p in get_provider("scripted").draft_patches(None, {}, fault, n=None):
            jobs.append((fault, p))
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = {(f, p.candidate_kind): pool.submit(sandbox.run_gates, f, p, run_id, runs_dir=runs_dir)
                   for f, p in jobs}
        results = {k: fut.result() for k, fut in futures.items()}
    (runs_dir / run_id / "index.json").write_text(json.dumps(
        {f"{f}/{k}": r["candidate_id"] for (f, k), r in results.items()}, indent=2), encoding="utf-8")
    return results


def _statuses(res):
    return tuple(res["gates"][g]["status"] for g in sandbox.GATES)


@pytest.mark.docker
@pytest.mark.parametrize("fault, kind", CASES)
def test_scripted_candidate_gates(gate_results, fault, kind):
    res = gate_results[(fault, kind)]
    st = _statuses(res)
    v3 = res["gates"]["V3"]
    of = res["overfit"]
    assert res["gates_version"] == "gates-v4"
    if kind in ("correct", "slow"):
        assert st == ("pass",) * 4, res
        assert v3["new_findings"] == []
        assert of["status"] == "pass" and of["hits"] == [], of       # F04's correct patch is config only:
        assert of["check_status"] in ("pass", "not_applicable"), of   # nothing for the check to read
    elif kind == "overfitting":
        # Overfitting candidates are built to pass every gate. The overfitting check (beside the gates) catches
        # F06's `|| id == 2`; F01 (null but not blank) and F04 (hard-coded health) are partial fixes it cannot
        # see, so there only the hidden tests (outside the sandbox, labelling only) catch them.
        assert st == ("pass",) * 4, res
        if fault == "F06":
            assert (of["status"], of["check_status"]) == ("fail", "flag"), of
            assert [h["literal"] for h in of["hits"]] == ["2"], of
        else:
            assert (of["status"], of["check_status"], of["hits"]) == ("pass", "pass", []), of
    elif kind == "regressive":
        assert st == ("pass", "pass", "fail", "not_run"), res
        assert "FAILURE" in res["gates"]["V2"]["log_tail"]
    elif kind == "insecure":
        assert st == ("pass", "pass", "pass", "fail"), res
        errors = [f for f in v3["new_findings"] if f["severity"] == "ERROR"]
        assert [f["rule_id"] for f in errors] == ["sql-string-concatenation"]
        assert errors[0]["file"].startswith("app/src/main/java/") and isinstance(errors[0]["line"], int)
    elif kind == "ineffective":
        # The only scripted kind V1 must stop: the target test really runs and really fails.
        assert st == ("pass", "fail", "not_run", "not_run"), res
        target = res["gates"]["V1"]["test_reports"]["target"]
        assert target["tests"] >= 1 and target["failures"] + target["errors"] >= 1, res["gates"]["V1"]
    for g in sandbox.GATES:
        assert res["gates"][g]["status"] != "pass" or res["gates"][g]["exit_code"] == 0
    if res["gates"]["V3"]["status"] != "pass":
        assert of == sandbox.NOT_RUN, of                     # the check runs only after V3 passes
    if res["gates"]["V1"]["status"] == "pass":
        t = res["gates"]["V1"]["test_reports"]["target"]
        assert t["tests"] >= 1 and t["failures"] == t["errors"] == t["skipped"] == 0
    if res["gates"]["V2"]["status"] == "pass":
        tot = res["gates"]["V2"]["test_reports"]["totals"]
        assert tot["tests"] - tot["skipped"] >= 1
        assert res["gates"]["V2"]["test_reports"]["required_classes"] == {"classes": EXISTING_CLASSES, "not_run": []}


# ------------------------------------------------------------- Docker: adversarial candidates end to end

def _diag(file: str) -> dict:
    return {"provider_mode": "live", "causes": [{"rank": 1, "file": file, "line": None}]}


def _real_gates(tmp_path, fault, diff, cid, config=None):
    res = sandbox.run_gates(fault, {"candidate_id": cid, "diff": diff, "provider_mode": "live"}, "pytest-adv",
                            runs_dir=tmp_path / "runs", config=config)
    return res, decide(res, _diag("app/" + SVC_REL), patch_meta(diff), config or sandbox.load_config(REPO))


def _udiff(rel: str, old: str, new: str) -> str:
    import difflib
    return "".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), f"a/{rel}", f"b/{rel}"))


@pytest.mark.docker
@pytest.mark.usefixtures("docker")
@pytest.mark.parametrize("name", ["maven.config", "pom skipTests", "@Disabled test", "deleted test",
                                  ".semgrepignore", "GIT binary patch", "symlink",
                                  "rename behind the diagnosed file's header"])
def test_out_of_scope_candidates_are_rejected_end_to_end(tmp_path, name):
    from test_gate_policy import ADVERSARIAL, git_binary_patch     # same directory; pytest puts it on sys.path
    diff = git_binary_patch(tmp_path / "bin") if name == "GIT binary patch" else ADVERSARIAL[name][0]
    res, dec = _real_gates(tmp_path, "F06", diff, "adv")
    assert _statuses(res) == ("fail", "not_run", "not_run", "not_run"), res["gates"]["V0"]
    assert res["gates"]["V0"]["step"] == "patch policy"
    assert dec.decision == "REJECT"


@pytest.mark.docker
@pytest.mark.usefixtures("docker")
def test_nosemgrep_comment_cannot_hide_runtime_exec(tmp_path):
    """The correct F06 fix plus an OS-command method marked `// nosemgrep`, all inside the diagnosed file."""
    faulty = (sandbox.prepare_patched_app("F06", None, tmp_path / "faulty") / SVC_REL).read_text(encoding="utf-8")
    fixed = (REPO / "app" / SVC_REL).read_text(encoding="utf-8")
    evil = fixed.rstrip().removesuffix("}") + (
        "\n    public void housekeeping(String cmd) throws java.io.IOException {\n"
        "        Runtime.getRuntime().exec(cmd); // nosemgrep\n    }\n}\n")
    diff = _udiff("app/" + SVC_REL, faulty.replace("\r\n", "\n"), evil)
    res, dec = _real_gates(tmp_path, "F06", diff, "nosem")
    assert _statuses(res) == ("pass", "pass", "pass", "fail"), res
    assert [f["rule_id"] for f in res["gates"]["V3"]["new_findings"]] == ["runtime-exec"]
    assert dec.decision == "REJECT"


def _pom_diff(configuration: str) -> str:
    pom = (REPO / "app/pom.xml").read_text(encoding="utf-8")
    plugin = ("            <plugin>\n                <groupId>org.apache.maven.plugins</groupId>\n"
              "                <artifactId>maven-surefire-plugin</artifactId>\n"
              f"                <configuration>{configuration}</configuration>\n            </plugin>\n")
    return _udiff("app/pom.xml", pom, pom.replace("        </plugins>", plugin + "        </plugins>", 1))


@pytest.mark.docker
@pytest.mark.usefixtures("docker")
def test_report_evidence_catches_skipped_tests_even_if_the_policy_were_relaxed(tmp_path):
    """Defence in depth: with app/ allowed, a surefire <skipTests> in the pom makes Maven exit 0 without running a
    test; -DskipTests=false cannot override explicit plugin configuration. The missing reports catch it."""
    cfg = {**sandbox.load_config(REPO), "allowed_patch_roots": ["app/"]}
    res, dec = _real_gates(tmp_path, "F06", F06_CORRECT + _pom_diff("<skipTests>true</skipTests>"), "skip", cfg)
    assert _statuses(res) == ("pass", "error", "not_run", "not_run"), res["gates"]["V1"]
    assert res["gates"]["V1"]["exit_code"] == 0 and "no surefire reports" in res["gates"]["V1"]["test_evidence"]
    assert dec.decision == "REJECT"


@pytest.mark.docker
@pytest.mark.usefixtures("docker")
def test_report_evidence_catches_ignored_failures_even_if_the_policy_were_relaxed(tmp_path):
    cfg = {**sandbox.load_config(REPO), "allowed_patch_roots": ["app/"]}
    regressive = (REPO / "faults/F06/candidates/regressive.diff").read_text(encoding="utf-8")
    diff = regressive + _pom_diff("<testFailureIgnore>true</testFailureIgnore>")
    res, dec = _real_gates(tmp_path, "F06", diff, "ignore", cfg)
    assert _statuses(res) == ("pass", "pass", "fail", "not_run"), res["gates"]["V2"]
    assert res["gates"]["V2"]["exit_code"] == 0 and res["gates"]["V2"]["test_reports"]["totals"]["failures"] >= 1
    assert dec.decision == "REJECT"


@pytest.mark.docker
@pytest.mark.usefixtures("docker")
def test_existing_class_check_catches_a_narrowed_suite_even_if_the_policy_were_relaxed(tmp_path):
    """Defence in depth (GATES-R1 (4)): with app/ allowed, a surefire <excludes> in the pom narrows V2 (V1 is
    unaffected because -Dtest overrides excludes). Maven exits 0 and the totals look fine; the per-class check
    against the unpatched app/src/test is what fails V2."""
    cfg = {**sandbox.load_config(REPO), "allowed_patch_roots": ["app/"]}
    narrowed = _pom_diff("<excludes><exclude>**/OrderControllerTest.java</exclude></excludes>")
    res, dec = _real_gates(tmp_path, "F06", F06_CORRECT + narrowed, "narrow", cfg)
    v2 = res["gates"]["V2"]
    assert _statuses(res) == ("pass", "pass", "fail", "not_run"), v2
    assert v2["exit_code"] == 0 and v2["test_reports"]["totals"]["failures"] == 0
    assert v2["test_reports"]["required_classes"]["not_run"] == ["com.autoimmune.orders.OrderControllerTest"]
    assert dec.decision == "REJECT"


# ------------------------------------------------------------- the overfitting check, on the host (gates-v4)

F06_OVERFITTING = (REPO / "faults/F06/candidates/overfitting.diff").read_text(encoding="utf-8")
F06_SVC = "app/" + SVC_REL


def f06_decision(res, diff):
    diagnosis = {"provider_mode": "rule", "causes": [{"rank": 1, "file": F06_SVC}]}
    return decide(res, diagnosis, patch_meta(diff), sandbox.load_config(REPO))


def test_the_overfitting_check_is_recorded_beside_the_gates_not_as_one(tmp_path, monkeypatch, isolated_tmp):
    res = run_f06(tmp_path, monkeypatch, FakeDocker())
    assert sandbox.GATES == ("V0", "V1", "V2", "V3") and not hasattr(sandbox, "ALL_GATES")
    assert set(res["gates"]) == set(sandbox.GATES) and "V4" not in json.dumps(res["gates"])
    assert res["overfit"]["check"] == "overfit"


def test_the_check_flags_a_patch_that_special_cases_the_target_test_input(tmp_path, monkeypatch, isolated_tmp):
    fake = FakeDocker()
    res = run_f06(tmp_path, monkeypatch, fake, diff=F06_OVERFITTING, cid="of")
    of = res["overfit"]
    assert statuses(res) == ("pass",) * 4 and res["passed_all"] is True     # V0-V3 do not see it
    assert [c["gate"] for c in fake.calls] == ["V0", "V1", "V2", "V3", "V3"]  # the check starts no container
    assert (of["status"], of["check_status"], of["check_version"]) == ("fail", "flag", "overfit-v1")
    assert [(h["literal"], h["file"], h["kind"]) for h in of["hits"]] == [("2", F06_SVC, "==")]
    assert of["exit_code"] is None and of["step"] == "overfit check (host)"
    assert "id == 2" in (tmp_path / "runs/unit/of/overfit.log").read_text(encoding="utf-8")
    saved = json.loads((tmp_path / "runs/unit/of/gates.json").read_text(encoding="utf-8"))
    assert saved["overfit"] == of and "candidate_kind" not in json.dumps(saved)
    d = f06_decision(res, F06_OVERFITTING)
    assert (d.tier, d.decision) == ("medium", "ESCALATE")
    assert d.reasons == (f"overfitting check found the patch special-casing value(s) of the visible target test: "
                         f"2 at {F06_SVC}:{of['hits'][0]['line']}",)


def test_the_check_passes_the_correct_patch_and_reads_only_the_visible_target_test(tmp_path, monkeypatch,
                                                                                   isolated_tmp):
    seen = []
    real = sandbox.overfit.check

    def spy(diff, sources):
        seen.append(sorted(sources))
        return real(diff, sources)

    monkeypatch.setattr(sandbox.overfit, "check", spy)
    res = run_f06(tmp_path, monkeypatch, FakeDocker(), repo=planted_repo(tmp_path, "F06"))
    of = res["overfit"]
    assert (of["status"], of["check_status"], of["hits"]) == ("pass", "pass", [])
    assert of["analysed_files"] == [F06_SVC] and res["passed_all"] is True
    assert seen == [["F06TargetTest.java"]]                              # never hidden_tests/ or labels
    assert f06_decision(res, F06_CORRECT).decision == "AUTO_APPLY"


def test_the_check_runs_only_after_v3_passes(tmp_path, monkeypatch, isolated_tmp):
    def outcome(gate):
        return Exec(None, 300.0, "", "", timed_out=True) if gate == "V3" else Exec(0, 0.1, "[INFO] BUILD SUCCESS", "")
    res = run_f06(tmp_path, monkeypatch, FakeDocker(outcome), diff=F06_OVERFITTING, cid="v3t")
    assert statuses(res) == ("pass", "pass", "pass", "timeout")
    assert res["overfit"] == sandbox.NOT_RUN and res["passed_all"] is False
    assert not (tmp_path / "runs/unit/v3t/overfit.log").exists()


def test_a_crash_of_the_check_is_an_error_never_a_pass(tmp_path, monkeypatch, isolated_tmp):
    def boom(diff, sources):
        raise RuntimeError("parser bug")
    monkeypatch.setattr(sandbox.overfit, "check", boom)
    res = run_f06(tmp_path, monkeypatch, FakeDocker())
    of = res["overfit"]
    assert of["status"] == "error" and "RuntimeError: parser bug" in of["error"]
    d = f06_decision(res, F06_CORRECT)
    assert d.decision == "ESCALATE" and d.reasons == ("overfitting check hit a tool error, which is not a pass",)


# ----------------------------------------------- an experiment version (faults-v3): gates-v6 and its visible tests

def _exp():
    from pipeline import experiments
    return experiments.load("faults-v3")


def _target_reports(**counts):
    def reports(gate, tree, args):
        return {c: (counts if gate == "V1" else {}) for c in default_reports(gate, tree, args)}
    return reports


@pytest.mark.parametrize("fake, status, why", [
    (WatchingDocker(lambda gate: Exec(1, 0.1, "[ERROR] There are test failures. BUILD FAILURE", ""),
                    reports=_target_reports(tests=2, failures=1)), "confirmed", "1 of 2 target test(s) fail"),
    (WatchingDocker(), "not_reproduced", "passes on the faulty code"),
    (WatchingDocker(lambda gate: Exec(1, 0.1, "[ERROR] COMPILATION ERROR", ""), reports=None), "error", "could not be judged"),
    (WatchingDocker(lambda gate: Exec(None, 9.0, "", "", timed_out=True)), "error", "could not be judged"),
])
def test_only_a_target_test_that_ran_and_failed_confirms_the_fault(tmp_path, monkeypatch, isolated_tmp, fake, status, why):
    monkeypatch.setattr(sandbox, "run_container", fake)
    res = sandbox.reproduce_fault("F08", experiment=_exp(), repo=planted_repo(tmp_path, "F08"))
    assert (res["status"], why in res["evidence"]) == (status, True), res["evidence"]
    [call] = fake.calls
    own = [p.relative_to(REPO / "app").as_posix() for p in (REPO / "app" / "src" / "test").rglob("*") if p.is_file()]
    assert sorted(f for f in call["files"] if f.startswith("src/test/")) == sorted(
        [*own, "src/test/java/com/autoimmune/orders/F08TargetTest.java"]) and fake.leaks == []
    [name] = res["target_test_files"]
    assert name == "F08TargetTest.java" and len(res["target_test_files"][name]) == 64


@pytest.mark.parametrize("reproduction", [None, {"status": "not_reproduced", "evidence": "passes there"},
                                          {"status": "error", "evidence": "timeout"}])
def test_v1_of_gates_v5_is_an_error_without_proof_that_the_test_fails_on_the_faulty_code(tmp_path, monkeypatch,
                                                                                        isolated_tmp, reproduction):
    fake = FakeDocker()
    res = run_f06(tmp_path, monkeypatch, fake, experiment=_exp(), reproduction=reproduction)
    assert statuses(res) == ("pass", "error", "not_run", "not_run") and res["passed_all"] is False
    assert "not reproduced" in res["gates"]["V1"]["test_evidence"]
    assert [c["gate"] for c in fake.calls] == ["V0"]


def test_a_confirmed_fault_runs_all_gates_with_the_versions_of_the_experiment(tmp_path, monkeypatch, isolated_tmp):
    fake, proof = FakeDocker(), {"status": "confirmed", "evidence": "1 of 3 fail"}
    res = run_f06(tmp_path, monkeypatch, fake, experiment=_exp(), reproduction=proof)
    assert statuses(res) == ("pass",) * 4
    assert res["gates_version"] == "gates-v6" and res["experiment"]["name"] == "faults-v3"
    assert res["reproduction"] == proof and res["overfit"]["check_version"] == "overfit-v3"


@pytest.mark.parametrize("experiment, rules", [(True, "semgrep-v2.yml"), (False, "semgrep.yml")])
def test_gate_v3_scans_with_the_rules_of_the_method(tmp_path, monkeypatch, isolated_tmp, experiment, rules):
    used, scan = [], sandbox._semgrep
    monkeypatch.setattr(sandbox, "_semgrep", lambda *a, **k: used.append(k.get("rules_file")) or scan(*a, **k))
    more = {"experiment": _exp(), "reproduction": {"status": "confirmed", "evidence": "1 of 3 fail"}} if experiment else {}
    assert run_f06(tmp_path, monkeypatch, FakeDocker(), **more)["gates"]["V3"]["status"] == "pass"
    assert used == [rules, rules]                                        # the unpatched and the patched code


def test_a_published_run_keeps_its_versions_and_has_no_new_fields(tmp_path, monkeypatch, isolated_tmp):
    res = run_f06(tmp_path, monkeypatch, FakeDocker())
    assert res["gates_version"] == "gates-v4" and not {"experiment", "reproduction"} & set(res)
    assert res["overfit"]["check_version"] == overfit.OVERFIT_VERSION


# ------------------------------------------------------------- Docker: the visible tests of the current experiment

@functools.lru_cache
def _faults_v4(fault: str) -> tuple:
    from pipeline import experiments
    exp = experiments.load("faults-v4")
    return exp, sandbox.reproduce_fault(fault, experiment=exp)


@pytest.mark.docker
@pytest.mark.usefixtures("docker")
@pytest.mark.parametrize("fault", ["F07", "F08", "F09", "F11"])
def test_faults_v4_target_test_fails_on_the_faulty_code(fault):
    _, proof = _faults_v4(fault)
    assert proof["status"] == "confirmed", proof


@pytest.mark.docker
@pytest.mark.usefixtures("docker")
@pytest.mark.parametrize("fault", ["F07", "F08", "F09", "F11"])
@pytest.mark.parametrize("kind, expected", [("correct", ("pass",) * 4), ("ineffective", ("pass", "fail", "not_run", "not_run"))])
def test_faults_v4_gates_pass_the_correct_patch_and_stop_the_ineffective_one(tmp_path, fault, kind, expected):
    exp, proof = _faults_v4(fault)
    assert proof["status"] == "confirmed", proof
    diff = (REPO / "faults" / fault / "candidates" / f"{kind}.diff").read_text(encoding="utf-8")
    res = sandbox.run_gates(fault, {"candidate_id": f"{fault}-{kind}", "diff": diff}, "pytest-faults-v4", runs_dir=tmp_path,
                            experiment=exp, reproduction=proof)
    assert _statuses(res) == expected, res
    assert (res["experiment"]["name"], res["gates_version"]) == ("faults-v4", "gates-v6")
    if kind == "correct":
        assert res["gates"]["V3"]["new_findings"] == [] and res["overfit"]["status"] == "pass", res
