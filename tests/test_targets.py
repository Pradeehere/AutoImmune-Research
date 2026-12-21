import json
import subprocess
from pathlib import Path

import pytest

from pipeline import targets
from pipeline.__main__ import main


def manifest(pinned_revision, **updates):
    return {
        "schema_version": 1,
        "slug": "stock-service",
        "adapter": "python-pytest",
        "revision": pinned_revision,
        "runner": "sha256:" + "b" * 64,
        "license": "MIT",
        "consent_ref": "synthetic-test",
        "source_dir": "service",
        "production_roots": ["src/stock/"],
        "test": "tests/test_stock.py::test_stock",
        **updates,
    }


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


@pytest.fixture
def checkout(tmp_path):
    root = tmp_path / "repository"
    root.mkdir()
    git(root, "init", "-q")
    for name, body in {
        "service/pyproject.toml": "[tool.pytest.ini_options]\npythonpath = ['src']\n",
        "service/src/stock/service.py": "def remaining():\n    return 0\n",
        "service/tests/test_stock.py": "from stock.service import remaining\ndef test_stock():\n    assert remaining() == 1\n",
        "faults/labels.json": "protected",
    }.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body.encode())
    git(root, "add", ".")
    git(root, "-c", "user.name=Tests", "-c", "user.email=tests@example.invalid", "commit", "-qm", "Synthetic fixture")
    return root, git(root, "rev-parse", "HEAD")


def test_target_check_pins_bytes_and_excludes_sibling_projects(checkout, tmp_path, capsys):
    root, revision = checkout
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest(revision)))
    args = ["target-check", "--manifest", str(path), "--approved-root", str(root)]
    assert main(args) == 0
    first = json.loads(capsys.readouterr().out)
    assert first["files"] == 3 and first["revision"] == revision and not first["capabilities"]["deploy"]
    (root / "service/src/stock/service.py").write_text("uncommitted content")
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["source_sha256"] == first["source_sha256"]


@pytest.mark.parametrize("changes", [
    {"argv": ["anything"]}, {"adapter": "unknown"}, {"test": "-p elsewhere"},
    {"production_roots": ["src/stock/../tests/"]}, {"source_dir": "../outside"},
    {"revision": "HEAD"}, {"runner": "example:latest"},
])
def test_invalid_manifests_fail_closed(changes):
    with pytest.raises(targets.TargetError):
        targets.Target.from_json(json.dumps(manifest("a" * 40, **changes)).encode())


def test_refuses_protected_checkout(checkout):
    root, revision = checkout
    spec = targets.Target.from_json(json.dumps(manifest(revision, source_dir=".")).encode())
    with pytest.raises(targets.TargetError, match="protected source path"):
        targets.check_target(spec, root)


def test_pipeline_uses_one_scope_and_fresh_workspaces(checkout, monkeypatch):
    root, revision = checkout
    spec = targets.Target.from_json(json.dumps(manifest(revision)).encode())
    diff = """diff --git a/src/stock/service.py b/src/stock/service.py
--- a/src/stock/service.py
+++ b/src/stock/service.py
@@ -1,2 +1,2 @@
 def remaining():
-    return 0
+    return 1
"""
    observed = []

    def execute(target, workspace, command):
        patched = "return 1" in (workspace / "src/stock/service.py").read_text()
        observed.append((workspace.name, patched))
        if "pytest" in command:
            (workspace / "reports.xml").write_text(
                f'<testsuite tests="1" errors="0" skipped="0" failures="{int(not patched)}"/>'
            )
        return targets.sandbox.Exec(int(not patched), 1, "", "")

    monkeypatch.setattr(targets, "_execute", execute)
    monkeypatch.setattr(targets.sandbox, "_semgrep", lambda *a, **kw: (
        targets.sandbox.Exec(0, 1, "", ""), [], None, 0))
    result = targets.validate_target(spec, root, diff)
    assert result["baseline_target"]["tests"]["failures"] == 1
    assert {gate["status"] for gate in result["gates"].values()} == {"pass"}
    assert observed == [("baseline-test", False), ("compile", True), ("V1", True), ("V2", True)]
    assert not result["deployed"]
    assert "not_run_reason" not in result


@pytest.mark.parametrize("failures,errors,status", [
    (0, 1, "fail"),   # an uncaught exception, as F01's NullPointerException produces
    (0, 0, "pass"),   # the target test already passes on the unpatched source
    (1, 1, "fail"),   # an assertion failure next to an error
])
def test_baseline_that_does_not_fail_by_assertion_stops_with_a_reason(checkout, monkeypatch, failures, errors, status):
    root, revision = checkout
    spec = targets.Target.from_json(json.dumps(manifest(revision)).encode())
    diff = """diff --git a/src/stock/service.py b/src/stock/service.py
--- a/src/stock/service.py
+++ b/src/stock/service.py
@@ -1,2 +1,2 @@
 def remaining():
-    return 0
+    return 1
"""
    observed = []

    def execute(target, workspace, command):
        observed.append(workspace.name)
        (workspace / "reports.xml").write_text(f'<testsuite tests="{max(1, failures + errors)}" errors="{errors}" '
                                               f'skipped="0" failures="{failures}"/>')
        return targets.sandbox.Exec(int(bool(failures or errors)), 1, "", "")

    monkeypatch.setattr(targets, "_execute", execute)
    result = targets.validate_target(spec, root, diff)
    assert observed == ["baseline-test"]
    assert {gate["status"] for gate in result["gates"].values()} == {"not_run"}
    assert result["baseline_target"]["status"] == status
    assert result["not_run_reason"] == ("baseline target test must fail by assertion on the unpatched source "
                                        f"(status {status}, failures {failures}, errors {errors})")
    assert not result["deployed"]


def test_a_record_keeps_the_end_of_the_log_and_every_stage_reports_its_end(checkout, monkeypatch):
    root, revision = checkout
    spec = targets.Target.from_json(json.dumps(manifest(revision)).encode())
    diff = """diff --git a/src/stock/service.py b/src/stock/service.py
--- a/src/stock/service.py
+++ b/src/stock/service.py
@@ -1,2 +1,2 @@
 def remaining():
-    return 0
+    return 1
"""

    def execute(target, workspace, command):
        patched = "return 1" in (workspace / "src/stock/service.py").read_text()
        if "pytest" in command:
            (workspace / "reports.xml").write_text(
                f'<testsuite tests="1" errors="0" skipped="0" failures="{int(not patched)}"/>')
        return targets.sandbox.Exec(int(not patched), 1, "start" + "x" * 9000 + "\x00\x1b[31mred\tend", "")

    monkeypatch.setattr(targets, "_execute", execute)
    monkeypatch.setattr(targets.sandbox, "_semgrep", lambda *a, **kw: (
        targets.sandbox.Exec(2, 1, "", ""), None, "semgrep could not read the rules", 0))
    seen = []
    result = targets.validate_target(spec, root, diff, lambda step, status: seen.append((step, status)))
    for record in (result["baseline_target"], *(result["gates"][name] for name in ("V0", "V1", "V2"))):
        assert record["log_tail"].endswith("[31mred\tend") and len(record["log_tail"]) <= targets.LOG_TAIL
        assert not any(ch < " " and ch not in "\n\t" for ch in record["log_tail"])      # jsonb refuses NUL
        assert "start" not in record["log_tail"]
    assert result["gates"]["V3"]["status"] == "error"
    assert seen[-2:] == [("V3", "running"), ("V3", "error")]       # a failed scan does not leave the stage running


def test_maven_commands_are_fixed():
    compile_command, target_command, suite_command = targets.Maven().commands("a.b.OrderTest#rejectBlank")
    assert compile_command[-1] == "compile"
    assert target_command[-2:] == ("-Dtest=a.b.OrderTest#rejectBlank", "test")
    assert suite_command[-1] == "test"


def test_report_parser_rejects_dtd(tmp_path: Path):
    (tmp_path / "reports.xml").write_text(
        '<!DOCTYPE testsuite [<!ENTITY value "1">]><testsuite tests="&value;" />'
    )
    suites, error = targets.sandbox.parse_surefire_reports(tmp_path, report_glob="reports.xml")
    assert suites is None and "DTD" in error
