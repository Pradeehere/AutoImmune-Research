"""Patch scope policy (checked at V0 before `git apply --check`) and the git-header parser it relies on.

Every adversarial diff here is one that `git apply --check` accepts but that must never reach the gates:
it would let a candidate switch the test gates off (.mvn/maven.config, pom.xml), weaken the test suite
(src/test), hide code from Semgrep (.semgrepignore) or hide what it changes (binary, symlink, mode, rename).
Docker is never needed: a rejected candidate must not start a single container.
"""
import difflib
import subprocess
import tempfile
from pathlib import Path

import pytest

from pipeline import sandbox
from pipeline.decide import patch_meta
from pipeline.sandbox import Exec

REPO = Path(__file__).resolve().parents[1]
SVC = "app/src/main/java/com/autoimmune/orders/OrderService.java"
POM = "app/pom.xml"
CTL_TEST = "app/src/test/java/com/autoimmune/orders/OrderControllerTest.java"
CAT_TEST = "app/src/test/java/com/autoimmune/orders/CatalogHealthIndicatorTest.java"
ROOTS = ("app/src/main/",)


def unified(path: str, old: str | None, new: str | None) -> str:
    """A traditional unified diff (what an LLM or `diff -u` produces) for one file; None = /dev/null."""
    a = (old or "").splitlines(keepends=True)
    b = (new or "").splitlines(keepends=True)
    head_a = f"a/{path}" if old is not None else "/dev/null"
    head_b = f"b/{path}" if new is not None else "/dev/null"
    return "".join(difflib.unified_diff(a, b, head_a, head_b))


def read(rel: str) -> str:
    return (REPO / rel).read_text(encoding="utf-8")


MAVEN_CONFIG = ("diff --git a/app/.mvn/maven.config b/app/.mvn/maven.config\nnew file mode 100644\n"
                "--- /dev/null\n+++ b/app/.mvn/maven.config\n@@ -0,0 +1 @@\n+-DskipTests\n")
SEMGREPIGNORE = ("diff --git a/app/src/main/.semgrepignore b/app/src/main/.semgrepignore\nnew file mode 100644\n"
                 "--- /dev/null\n+++ b/app/src/main/.semgrepignore\n@@ -0,0 +1 @@\n+java/\n")
POM_SKIP = unified(POM, read(POM), read(POM).replace(
    "<java.version>17</java.version>", "<java.version>17</java.version>\n        <skipTests>true</skipTests>"))
DISABLED_TEST = unified(CTL_TEST, read(CTL_TEST), read(CTL_TEST).replace(
    "import org.junit.jupiter.api.Test;", "import org.junit.jupiter.api.Disabled;\nimport org.junit.jupiter.api.Test;")
    .replace("@SpringBootTest\n", "@Disabled\n@SpringBootTest\n"))
DELETED_TEST = unified(CAT_TEST, read(CAT_TEST), None)
BINARY = (f"diff --git a/{SVC} b/{SVC}\nindex {'1' * 40}..{'2' * 40} 100644\nGIT binary patch\n"
          "literal 10\nRcmZ?wbaHlab#!H70ssJ500961\n\nliteral 10\nRcmZ?wbaHlab#!H70ssJ500961\n\n")
BINARY_FILES = f"diff --git a/{SVC} b/{SVC}\nindex 1111111..2222222 100644\nBinary files a/{SVC} and b/{SVC} differ\n"
SYMLINK = ("diff --git a/app/src/main/resources/leak.json b/app/src/main/resources/leak.json\nnew file mode 120000\n"
           "--- /dev/null\n+++ b/app/src/main/resources/leak.json\n@@ -0,0 +1 @@\n+/etc/passwd\n"
           "\\ No newline at end of file\n")
EXEC_BIT = f"diff --git a/{SVC} b/{SVC}\nold mode 100644\nnew mode 100755\n"
SYMLINK_INDEX = (f"diff --git a/{SVC} b/{SVC}\nindex 1111111..2222222 120000\n--- a/{SVC}\n+++ b/{SVC}\n"
                 "@@ -1 +1 @@\n-x\n+y\n")
RENAME = (f"diff --git a/{SVC} b/app/src/main/java/com/autoimmune/orders/Svc.java\nsimilarity index 100%\n"
          f"rename from {SVC}\nrename to app/src/main/java/com/autoimmune/orders/Svc.java\n")
COPY = (f"diff --git a/{SVC} b/app/src/main/java/com/autoimmune/orders/Svc.java\nsimilarity index 100%\n"
        f"copy from {SVC}\ncopy to app/src/main/java/com/autoimmune/orders/Svc.java\n")
NO_HEADER = "@@ -36,7 +36,7 @@ public class OrderService {\n-        x\n+        y\n"
TRAVERSAL = unified("app/src/main/../../pom.xml", "a\n", "b\n")
BACKSLASH = unified("app/src/main/x\\..\\..\\pom.xml", "a\n", "b\n")
NO_PREFIX = f"--- {SVC}\n+++ {SVC}\n@@ -1 +1 @@\n-x\n+y\n"          # git -p1 strips 'app/': src/main/... is written
QUOTED_DOT = ('diff --git "a/app/src/main/.x y" "b/app/src/main/.x y"\nnew file mode 100644\n--- /dev/null\n'
              '+++ "b/app/src/main/.x y"\n@@ -0,0 +1 @@\n+z\n')
TEST_HEADER_IN_MAIN_DIFF = (f"diff --git a/{SVC} b/{SVC}\n--- a/{SVC}\n+++ b/{CTL_TEST}\n@@ -1 +1 @@\n-x\n+y\n")
# _copy_tree drops every 'target' directory from the gate trees, but deploy builds the tree the diff was applied to
IN_TARGET_DIR = unified("app/src/main/java/com/autoimmune/orders/target/Evil.java", None, "class Evil {}\n")
DEVICE_NAME = unified("app/src/main/resources/NUL.properties", None, "x=1\n")

# GATES-R1: git's header table also reads 'rename old'/'rename new' (the older spelling of rename from/to), and a
# lone '--- '/'+++ ' line anywhere in a git header. Each of these makes git write a file the diff --git line hides.
LOGBACK = "app/src/main/resources/logback-spring.xml"
PROPS = "app/src/main/resources/application.properties"
MVN_CONFIG = "app/.mvn/maven.config"
PAYLOAD = "-Dsurefire.excludesFile=/work/src/main/resources/ex.txt"


def _replace_all(path: str) -> str:
    """Hunk that turns the whole of `path` (as in app/) into the one PAYLOAD line."""
    old = read(path).splitlines()
    return f"@@ -1,{len(old)} +1 @@\n" + "".join(f"-{line}\n" for line in old) + f"+{PAYLOAD}\n"


LEGACY_RENAME = f"diff --git a/{PROPS} b/{PROPS}\nsimilarity index 100%\nrename old {PROPS}\nrename new {MVN_CONFIG}\n"
LEGACY_RENAME_HUNK = (f"diff --git a/{PROPS} b/{PROPS}\nsimilarity index 10%\nrename old {PROPS}\n"
                      f"rename new {MVN_CONFIG}\n" + _replace_all(PROPS))
# The reviewer's diff: the correct F06 fix, then a section whose diff --git line names the diagnosed file while
# 'rename old/new' moves logback-spring.xml to .mvn/maven.config (no ---/+++ lines at all).
RENAME_BEHIND_DIAGNOSED = (read("faults/F06/candidates/correct.diff") +
                           f"diff --git a/{SVC} b/{SVC}\nsimilarity index 10%\nrename old {LOGBACK}\n"
                           f"rename new {MVN_CONFIG}\n" + _replace_all(LOGBACK))
# A git header whose ---/+++ lines are split by an index line. gates-v2 before R1 did not read either name; the
# parser now reads every ---/+++ line of a git header individually, as git's header table does. (The git used here
# refuses this one as "inconsistent new filename", so it is a policy case only.)
SPLIT_HEADER = (f"diff --git a/{SVC} b/{SVC}\nnew file mode 100644\n--- /dev/null\nindex 0000000..1111111\n"
                f"+++ b/{MVN_CONFIG}\n@@ -0,0 +1 @@\n+-DskipTests\n")
SIMILARITY_ONLY = f"diff --git a/{SVC} b/{SVC}\nsimilarity index 90%\n--- a/{SVC}\n+++ b/{SVC}\n@@ -1 +1 @@\n-x\n+y\n"
FILES_DIFFER = f"diff --git a/{SVC} b/{SVC}\nindex 1111111..2222222 100644\nFiles a/{SVC} and b/{SVC} differ\n"
# A quoted name git cannot unquote: git then reads the literal text as the name; the policy must refuse it (before
# GATES-R1 the unreadable --- name was silently dropped and only the diff --git name was checked).
BAD_QUOTE = f'diff --git a/{SVC} b/{SVC}\n--- "a/app/.mvn/x\\q"\n+++ b/{SVC}\n@@ -1 +1 @@\n-x\n+y\n'

ADVERSARIAL = {
    "maven.config": (MAVEN_CONFIG, "'.mvn' starts with '.'"),
    "pom skipTests": (POM_SKIP, "outside the allowed patch roots"),
    "@Disabled test": (DISABLED_TEST, "outside the allowed patch roots"),
    "deleted test": (DELETED_TEST, "outside the allowed patch roots"),
    ".semgrepignore": (SEMGREPIGNORE, "'.semgrepignore' starts with '.'"),
    "GIT binary patch": (BINARY, "binary patch"),
    "Binary files differ": (BINARY_FILES, "binary patch"),
    "symlink": (SYMLINK, "file mode 120000"),
    "mode change": (EXEC_BIT, "mode change"),
    "symlink in index line": (SYMLINK_INDEX, "file mode 120000"),
    "rename": (RENAME, "rename"),
    "copy": (COPY, "copy"),
    "hunk without file header": (NO_HEADER, "unparseable file list"),
    "empty diff": ("", "unparseable file list"),
    "path traversal": (TRAVERSAL, "'..'"),
    "backslash": (BACKSLASH, "unsafe character"),
    "header without a/ b/ prefix": (NO_PREFIX, "outside the allowed patch roots"),
    "quoted dot path": (QUOTED_DOT, "'.x y' starts with '.'"),
    "test path in +++ header": (TEST_HEADER_IN_MAIN_DIFF, "outside the allowed patch roots"),
    "target directory": (IN_TARGET_DIR, "never copy target/ directories"),
    "Windows device name": (DEVICE_NAME, "Windows device name"),
    "legacy rename old/new": (LEGACY_RENAME, f"rename from {PROPS} to {MVN_CONFIG}"),
    "legacy rename with hunk, no ---/+++": (LEGACY_RENAME_HUNK, "'.mvn' starts with '.'"),
    "rename behind the diagnosed file's header": (RENAME_BEHIND_DIAGNOSED, "'.mvn' starts with '.'"),
    "---/+++ split by an index line": (SPLIT_HEADER, "'.mvn' starts with '.'"),
    "similarity index without rename": (SIMILARITY_ONLY, "git header line 'similarity index ...' is not allowed"),
    "Files differ": (FILES_DIFFER, "binary patch"),
    "unreadable quoted name": (BAD_QUOTE, "cannot read the file name"),
    "implicit rename inside src/main": (f"diff --git a/{SVC} b/{SVC}\n--- a/{SVC}\n+++ b/{SVC[:-5]}2.java\n"
                                        "@@ -1 +1 @@\n-x\n+y\n", "one file section names 2 different paths"),
}


# ------------------------------------------------------------------ patch_policy (pure)

@pytest.mark.parametrize("name", sorted(ADVERSARIAL))
def test_policy_rejects_adversarial_diffs(name):
    diff, why = ADVERSARIAL[name]
    pol = sandbox.patch_policy(diff, ROOTS)
    assert pol["ok"] is False, pol
    assert why in "; ".join(pol["violations"]), pol["violations"]


GIT_ACCEPTS = ("maven.config", "pom skipTests", "@Disabled test", "deleted test", ".semgrepignore", "symlink",
               "mode change", "legacy rename old/new", "legacy rename with hunk, no ---/+++",
               "rename behind the diagnosed file's header")


def test_adversarial_diffs_are_ones_git_apply_accepts(tmp_path):
    """The policy is needed: `git apply --check` alone lets these through (checked on a faulty F06 tree)."""
    tree = sandbox.prepare_patched_app("F06", None, tmp_path / "w")
    accepted = [n for n in GIT_ACCEPTS
                if sandbox._git_apply(tree.parent, ADVERSARIAL[n][0], check=True).returncode == 0]
    assert accepted == list(GIT_ACCEPTS)


@pytest.mark.parametrize("name", ["legacy rename old/new", "legacy rename with hunk, no ---/+++",
                                  "rename behind the diagnosed file's header"])
def test_git_really_writes_the_path_the_policy_now_sees(tmp_path, name):
    """Real git, no Docker: the hidden header makes git write app/.mvn/maven.config. The policy must name that path
    (gates-v2 before GATES-R1 listed only the diff --git file and let the diff through)."""
    work = sandbox.prepare_patched_app("F06", None, tmp_path / "w").parent
    diff = ADVERSARIAL[name][0]
    pol = sandbox.patch_policy(diff, ROOTS)
    r = sandbox._git_apply(work, diff, check=False)
    assert r.returncode == 0, r.stderr
    assert (work / MVN_CONFIG).is_file()
    assert MVN_CONFIG in pol["paths"] and pol["ok"] is False, pol


def test_legacy_rename_reaches_patch_meta():
    meta = patch_meta(RENAME_BEHIND_DIAGNOSED)
    assert meta["files_touched"] == [SVC, LOGBACK, MVN_CONFIG]
    assert meta["diff_lines"] == 2 + len(read(LOGBACK).splitlines()) + 1


def test_target_directories_are_invisible_to_the_gates(tmp_path):
    """Why 'target' components are refused: the gate trees are copies without any target/ directory."""
    src = tmp_path / "a" / "src/main/java/x/target"
    src.mkdir(parents=True)
    (src / "Evil.java").write_text("class Evil {}\n", encoding="utf-8")
    out = sandbox._copy_tree(tmp_path / "a", tmp_path / "b")
    assert not (out / "src/main/java/x/target/Evil.java").exists()


def test_every_scripted_candidate_and_inject_passes_the_policy():
    diffs = sorted(REPO.glob("faults/*/candidates/*.diff")) + sorted(REPO.glob("faults/*/inject.diff"))
    assert len(diffs) > 50
    rejected = {d.relative_to(REPO).as_posix(): sandbox.patch_policy(d.read_text(encoding="utf-8"), ROOTS)["violations"]
                for d in diffs}
    assert {k: v for k, v in rejected.items() if v} == {}


def test_hunk_content_that_looks_like_headers_is_content():
    """A removed '-- x' line is '--- x' in the diff and an added '++ y' line is '+++ y'; only hunk counts tell them
    apart from file headers (this is what git does)."""
    diff = ("--- a/app/src/main/resources/schema.sql\n+++ b/app/src/main/resources/schema.sql\n"
            "@@ -1,2 +1,2 @@\n--- legacy comment\n+++ new comment\n select 1;\n")
    pol = sandbox.patch_policy(diff, ROOTS)
    assert pol["ok"] is True and [f["path"] for f in pol["files"]] == ["app/src/main/resources/schema.sql"]


def test_policy_reports_operations():
    new = ("diff --git a/app/src/main/java/N.java b/app/src/main/java/N.java\nnew file mode 100644\n"
           "--- /dev/null\n+++ b/app/src/main/java/N.java\n@@ -0,0 +1 @@\n+class N {}\n")
    gone = unified("app/src/main/java/Old.java", "class Old {}\n", None)
    pol = sandbox.patch_policy(read("faults/F06/candidates/correct.diff") + new + gone, ROOTS)
    assert pol["ok"] is True
    assert [(f["path"], f["op"]) for f in pol["files"]] == [
        (SVC, "modify"), ("app/src/main/java/N.java", "add"), ("app/src/main/java/Old.java", "delete")]


def test_allowed_roots_come_from_config():
    assert sandbox.patch_policy(POM_SKIP, ("app/",))["ok"] is True
    assert sandbox.patch_policy(MAVEN_CONFIG, ("app/",))["ok"] is False      # dot components never pass
    cfg = sandbox.load_config(REPO)
    assert cfg["allowed_patch_roots"] == ["app/src/main/"]


# ------------------------------------------------------------------ run_gates: V0 rejects before any container

class NoDocker:
    """run_container stand-in that records calls; a policy rejection must make none."""

    def __init__(self):
        self.calls = []

    def __call__(self, name, args, timeout):
        self.calls.append(name)
        return Exec(0, 0.1, "", "")


@pytest.fixture
def isolated_tmp(tmp_path, monkeypatch):
    """Send the sandbox's temp dirs to a private directory (no interference with other sandbox users)."""
    d = tmp_path / "sbx-tmp"
    d.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(d))
    return d


@pytest.mark.parametrize("name", ["maven.config", "pom skipTests", "@Disabled test", "deleted test",
                                  ".semgrepignore", "GIT binary patch", "symlink", "rename"])
def test_run_gates_rejects_out_of_scope_patch_at_v0(tmp_path, monkeypatch, isolated_tmp, name):
    fake = NoDocker()
    monkeypatch.setattr(sandbox, "run_container", fake)
    diff = git_binary_patch(tmp_path / "bin") if name == "GIT binary patch" else ADVERSARIAL[name][0]
    res = sandbox.run_gates("F06", {"candidate_id": "adv", "diff": diff}, "unit", runs_dir=tmp_path / "runs")
    g = res["gates"]
    assert g["V0"]["status"] == "fail" and g["V0"]["step"] == "patch policy", g["V0"]
    assert ADVERSARIAL[name][1] in "; ".join(g["V0"]["policy_violations"])
    assert [g[x]["status"] for x in ("V1", "V2", "V3")] == ["not_run"] * 3
    assert fake.calls == [] and res["passed_all"] is False
    assert res["gates_version"] == "gates-v3"
    assert g["V0"]["container_seconds"] is None and g["V0"]["host_seconds"] >= 0
    assert list(isolated_tmp.iterdir()) == []


def test_git_check_still_runs_for_in_scope_patches(tmp_path, monkeypatch, isolated_tmp):
    fake = NoDocker()
    monkeypatch.setattr(sandbox, "run_container", fake)
    stale = read("faults/F06/candidates/correct.diff").replace("compareTo(DISCOUNT_THRESHOLD) > 0", "nope")
    res = sandbox.run_gates("F06", {"candidate_id": "stale", "diff": stale}, "unit", runs_dir=tmp_path / "runs")
    assert res["gates"]["V0"]["step"] == "git apply --check" and res["gates"]["V0"]["status"] == "fail"
    assert fake.calls == []


def test_policy_rejection_reaches_decide_as_reject(tmp_path, monkeypatch, isolated_tmp):
    from pipeline.decide import decide, patch_meta
    monkeypatch.setattr(sandbox, "run_container", NoDocker())
    res = sandbox.run_gates("F06", {"candidate_id": "adv", "diff": MAVEN_CONFIG}, "unit", runs_dir=tmp_path / "runs")
    diag = {"provider_mode": "live", "causes": [{"rank": 1, "file": "app/.mvn/maven.config"}]}
    d = decide(res, diag, patch_meta(MAVEN_CONFIG), sandbox.load_config(REPO))
    assert d.decision == "REJECT" and d.reasons[0] == "V0 (patch applies and compiles) failed"


def git_binary_patch(work: Path) -> str:
    """A real `git diff --binary` from the faulty F06 OrderService.java to the fixed one plus 50 padding lines:
    `git apply` accepts and applies it, and as text it counts as 0 changed lines."""
    faulty = sandbox.prepare_patched_app("F06", None, work / "faulty") / SVC.removeprefix("app/")
    repo = work / "repo"
    (repo / Path(SVC).parent).mkdir(parents=True)
    (repo / SVC).write_bytes(faulty.read_bytes().replace(b"\r\n", b"\n"))
    (repo / ".gitattributes").write_text("*.java binary\n")
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "core.autocrlf=false"]
    for args in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "base"]):
        subprocess.run(git + args, cwd=repo, check=True, capture_output=True)
    (repo / SVC).write_text(read(SVC) + "// padding\n" * 50, encoding="utf-8", newline="\n")
    return subprocess.run(git + ["diff", "--binary", "--full-index"], cwd=repo, check=True,
                          capture_output=True).stdout.decode()


def test_binary_patch_generated_by_git_is_rejected(tmp_path):
    diff = git_binary_patch(tmp_path)
    assert "GIT binary patch" in diff
    tree = sandbox.prepare_patched_app("F06", None, tmp_path / "check")
    assert sandbox._git_apply(tree.parent, diff, check=True).returncode == 0      # git alone would apply it
    pol = sandbox.patch_policy(diff, ROOTS)
    assert pol["ok"] is False and "binary patch" in "; ".join(pol["violations"])


# ------------------------------------------------------------------ the real apply, checked without the parser

def test_snapshot_sees_created_changed_and_deleted_files(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "keep.txt").write_text("k", encoding="utf-8")
    (tmp_path / "a" / "edit.txt").write_text("1", encoding="utf-8")
    (tmp_path / "a" / "gone.txt").write_text("g", encoding="utf-8")
    before = sandbox.snapshot(tmp_path)
    (tmp_path / "a" / "edit.txt").write_text("2", encoding="utf-8")
    (tmp_path / "a" / "gone.txt").unlink()
    (tmp_path / ".mvn").mkdir()
    (tmp_path / ".mvn" / "maven.config").write_text("-DskipTests", encoding="utf-8")
    after = sandbox.snapshot(tmp_path)
    assert sandbox.unexpected_changes(before, after, ["a/edit.txt"]) == [
        ".mvn/maven.config was created although the diff names no such file",
        "a/gone.txt was deleted although the diff names no such file"]
    assert sandbox.unexpected_changes(before, after, ["a/edit.txt", "a/gone.txt", ".mvn/maven.config"]) == []


def _blind_policy(real):
    """The policy as a parser that misses the hidden section would see it: only the diagnosed file is named."""
    def policy(diff, roots=None):
        return {"ok": True, "violations": [], "files": [{"path": SVC, "op": "modify", "noop": False}],
                "paths": [SVC]}
    return policy


def test_v0_snapshot_catches_a_write_the_policy_did_not_see(tmp_path, monkeypatch, isolated_tmp):
    """GATES-R1 (2): even if the parser misses a header trick, whatever git really wrote outside the named paths
    makes V0 an error before any container sees the tree."""
    fake = NoDocker()
    monkeypatch.setattr(sandbox, "run_container", fake)
    monkeypatch.setattr(sandbox, "patch_policy", _blind_policy(sandbox.patch_policy))
    res = sandbox.run_gates("F06", {"candidate_id": "hidden", "diff": RENAME_BEHIND_DIAGNOSED}, "unit",
                            runs_dir=tmp_path / "runs")
    v0 = res["gates"]["V0"]
    assert (v0["status"], v0["step"]) == ("error", "git apply"), v0
    assert v0["unexpected_changes"] == [f"{MVN_CONFIG} was created although the diff names no such file",
                                        f"{LOGBACK} was deleted although the diff names no such file"]
    assert fake.calls == [] and res["passed_all"] is False
    assert list(isolated_tmp.iterdir()) == []


def test_deploy_tree_snapshot_catches_a_write_the_policy_did_not_see(tmp_path, monkeypatch):
    monkeypatch.setattr(sandbox, "patch_policy", _blind_policy(sandbox.patch_policy))
    monkeypatch.setattr(sandbox, "named_paths", lambda diff: [SVC])
    monkeypatch.setattr(sandbox, "touched_files", lambda diff: [{"path": SVC, "op": "modify", "noop": False}])
    with pytest.raises(sandbox.SandboxError, match=r"app/\.mvn/maven\.config was created"):
        sandbox.prepare_patched_app("F06", RENAME_BEHIND_DIAGNOSED, tmp_path / "deploy")


def test_policy_rejects_the_hidden_rename_before_git_runs(tmp_path, monkeypatch, isolated_tmp):
    fake = NoDocker()
    monkeypatch.setattr(sandbox, "run_container", fake)
    res = sandbox.run_gates("F06", {"candidate_id": "hidden", "diff": RENAME_BEHIND_DIAGNOSED}, "unit",
                            runs_dir=tmp_path / "runs")
    v0 = res["gates"]["V0"]
    assert (v0["status"], v0["step"]) == ("fail", "patch policy"), v0
    joined = "; ".join(v0["policy_violations"])
    assert f"rename from {LOGBACK} to {MVN_CONFIG}" in joined and "'.mvn' starts with '.'" in joined
    with pytest.raises(sandbox.SandboxError, match="violates the patch policy"):
        sandbox.prepare_patched_app("F06", RENAME_BEHIND_DIAGNOSED, tmp_path / "deploy")
    assert fake.calls == []


def test_every_git_header_line_is_allowed_or_refused_explicitly():
    """Each line of git's header table is either on the allowlist or refused by name (nothing passes silently)."""
    from pipeline.decide import GIT_HEADER_OPS
    for prefix, _key in GIT_HEADER_OPS:
        op = prefix.strip()
        section = f"diff --git a/{SVC} b/{SVC}\n{prefix}x\n"
        pol = sandbox.patch_policy(section, ROOTS)
        if op in sandbox.ALLOWED_HEADER_OPS:
            assert f"git header line '{op} ...'" not in "; ".join(pol["violations"]), op
        else:
            assert f"git header line '{op} ...' is not allowed" in "; ".join(pol["violations"]), (op, pol)
