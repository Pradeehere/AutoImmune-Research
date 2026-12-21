import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from pipeline import sandbox, targets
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


def test_a_report_with_absurd_counts_or_names_is_an_error_that_can_be_stored(tmp_path):
    """A number of 4300 digits parses, but its sum with another one cannot be written as JSON any more."""
    huge = "9" * 4300
    (tmp_path / "reports.xml").write_text(f'<testsuite tests="{huge}" errors="0" failures="0" skipped="0"/>')
    record = targets._tests(tmp_path, "reports.xml", sandbox.Exec(0, 1, "", ""))
    assert record["status"] == "error" and record["tests"] is None and "claims more than" in record["error"]
    assert targets._storable("TEST-\udcff\0.xml\n") == "TEST-.xml\n"      # a file name that is not UTF-8


# --------------------------------------------------------------------------- the container runner (no Docker)

@pytest.fixture
def runner(monkeypatch, tmp_path):
    """run_container with a Python child in the place of `docker run`; `docker kill` ends it through a file."""
    real, commands, stop = subprocess.run, [], tmp_path / "stop"

    def run(args, **options):
        if args[0] != "docker":
            return real(args, **options)
        commands.append(args[1])
        if args[1] == "kill":
            stop.touch()
        return subprocess.CompletedProcess(args, 0, b"", b"")
    monkeypatch.setattr(sandbox.subprocess, "run", run)

    def start(code, *options, timeout=60):
        return sandbox.run_container("fixture", [sys.executable, "-c", code, str(stop), *options], timeout)
    start.commands = commands
    return start


def test_output_is_kept_as_it_is_while_it_is_small(runner):
    ran = runner("import sys; sys.stdout.buffer.write('grün\\r\\nzwei'.encode()); sys.stderr.write('warn'); sys.exit(3)")
    assert (ran.exit_code, ran.stdout, ran.stderr) == (3, "grün\nzwei", "warn") and sandbox.classify(ran) == "fail"
    assert runner.commands == ["rm"]


def test_long_output_keeps_its_start_and_its_end_and_says_so(runner, monkeypatch):
    monkeypatch.setattr(sandbox, "OUTPUT_KEEP", 200_000)
    ran = runner("import sys; print('START' + 'x' * 5_000_000 + 'END'); sys.exit(1)")
    assert ran.stdout.startswith("START") and ran.stdout.rstrip().endswith("END") and len(ran.stdout) < 700_000
    assert "bytes of output were cut here" in ran.stdout
    assert ran.exit_code == 1 and sandbox.classify(ran) == "fail"           # cutting never changes the result


def test_a_container_that_floods_its_output_is_stopped_and_is_never_a_pass(runner, monkeypatch):
    monkeypatch.setattr(sandbox, "OUTPUT_CAP", 3_000_000)
    ran = runner("import os, sys\nwhile not os.path.exists(sys.argv[1]): sys.stdout.write('x' * 65536)")
    assert runner.commands == ["kill", "rm"]
    assert ran.exit_code is None and "more than" in ran.stderr and sandbox.classify(ran) == "error"


def test_a_container_that_fills_its_workspace_is_stopped(runner, monkeypatch, tmp_path):
    monkeypatch.setattr(sandbox, "WORKSPACE_CAP", 100_000)
    monkeypatch.setattr(sandbox, "WORKSPACE_CHECK_S", 0.05)
    work = tmp_path / "work"
    work.mkdir()
    ran = runner("import os, sys, time\nopen(sys.argv[4], 'wb').write(b'x' * 200_000)\n"
                 "while not os.path.exists(sys.argv[1]): time.sleep(0.05)", "-v", f"{work}:/work:rw", str(work / "big"))
    assert runner.commands == ["kill", "rm"]
    assert "workspace" in ran.stderr and sandbox.classify(ran) == "error"


@pytest.mark.parametrize("output, status", [
    ("[ERROR] Failed to execute goal ...: Cannot create resource output directory: /work/target/classes -> [Help 1]", "error"),
    ("java.nio.file.AccessDeniedException: /work/target/surefire-reports", "error"),
    ("PermissionError: [Errno 13] Permission denied: '/work/reports.xml'", "error"),
    ("error while writing Order: /work/target/classes/Order.class (Permission denied)", "error"),
    ("OrderTest: expected 403 Permission denied but was 200", "fail"),
    ("[ERROR] COMPILATION ERROR : /work/src/main/java/A.java:[3,1] ';' expected", "fail"),
])
def test_a_workspace_the_container_may_not_write_to_is_an_error_of_the_tool(output, status):
    assert sandbox.classify(sandbox.Exec(1, 1, output, "")) == status


def test_root_gives_the_throwaway_tree_to_the_sandbox_user_and_nothing_else(runner, monkeypatch, tmp_path):
    changed = []
    monkeypatch.setattr(os, "getuid", lambda: 0, raising=False)
    monkeypatch.setattr(os, "chown", lambda path, uid, gid, follow_symlinks=True:
                        changed.append((Path(path), uid, gid, follow_symlinks)), raising=False)
    monkeypatch.setattr(sandbox.tempfile, "gettempdir", lambda: str(tmp_path / "temp"))
    work, rules = tmp_path / "temp" / "copy", tmp_path / "repository"
    (work / "src").mkdir(parents=True)
    (work / "src" / "A.java").write_text("class A {}")
    rules.mkdir()
    assert sandbox.sandbox_user() == "1000:1000"
    runner("pass", "-v", f"{work}:/work:rw", "-v", f"{rules}:/rules:ro", "-v", "autoimmune-m2:/m2:ro")
    assert {path for path, *_ in changed} == {work, work / "src", work / "src" / "A.java"}
    assert {(uid, gid) for _, uid, gid, _ in changed} == {(1000, 1000)}
    assert all(follow is False for path, _, _, follow in changed if path != work)
