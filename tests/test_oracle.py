"""tools/oracle.py: pre-declared labelling rules, security probe, surefire parsing, candidate collection. No Docker."""
import ast
import json
import re
import tempfile
from pathlib import Path

import pytest

from pipeline import sandbox
from tools import oracle

OK = {"tests": 3, "failures": 0, "errors": 0, "skipped": 0}
BAD = {"tests": 3, "failures": 1, "errors": 0, "skipped": 0}


def suites(**over):
    s = {"OrderControllerTest": OK, "F06HiddenTest": OK, "F06PerfHiddenTest": OK}
    s.update(over)
    return s


def test_label_rules_and_precedence():
    # P01 (oracle-v2): "correct" now also needs the declared existing suites and Maven exit 0 (fail-closed), so the
    # complete-evidence case passes expected_existing and maven_exit; failing runs exit 1 as Maven does.
    def L(**kw):
        args = {"applies": True, "compiled": True, "infra_error": False, "suites": suites(), "fault_id": "F06",
                "security": [], "expected_existing": ["OrderControllerTest"], "maven_exit": 0, **kw}
        return oracle.decide_label(**args)[0]
    assert L() == "correct"
    assert L(applies=False) == "invalid"
    assert L(compiled=False) == "invalid"
    assert L(infra_error=True) == "unknown"
    assert L(suites=suites(F06HiddenTest=BAD), maven_exit=1) == "incorrect"
    assert L(suites=suites(F06PerfHiddenTest=BAD), maven_exit=1) == "slow"
    assert L(security=["sql-string-concatenation"]) == "insecure"
    # an existing test failing outranks a hidden-test failure; every reason is still recorded
    label, reasons = oracle.decide_label(True, True, False, suites(OrderControllerTest=BAD, F06HiddenTest=BAD), "F06",
                                         ["sql-string-concatenation"], expected_existing=["OrderControllerTest"],
                                         maven_exit=1)
    assert label == "regressive" and len(reasons) == 3


def test_correct_needs_declared_suites_exit_code_and_clean_unskipped_runs():
    full = {"expected_existing": ["OrderControllerTest"], "maven_exit": 0}
    L = lambda s, **kw: oracle.decide_label(True, True, False, s, "F06", [], **{**full, **kw})[0]  # noqa: E731
    assert L(suites()) == "correct"
    assert L(suites(), expected_existing=None) == "unknown"            # nothing declared: cannot be complete
    assert L(suites(), maven_exit=None) == "unknown"                   # exit code not recorded
    assert L(suites(), maven_exit=1) == "unknown"                      # Maven failed, no suite explains it
    assert L(suites(F06HiddenTest={**OK, "skipped": 1})) == "unknown"
    assert L(suites(F06PerfHiddenTest={**OK, "tests": 0})) == "unknown"
    assert L(suites(), expected_existing=["OrderControllerTest", "MetricsEndpointTest"]) == "unknown"
    assert L({}) == "unknown"
    assert L(suites(), expected_hidden=["F06HiddenTest", "F06PerfHiddenTest", "F06ExtraHiddenTest"]) == "unknown"


def test_missing_hidden_results_are_unknown_never_correct():
    label, reasons = oracle.decide_label(True, True, False, {"OrderControllerTest": OK}, "F06", [],
                                         expected_existing=["OrderControllerTest"], maven_exit=0)
    # P01: reason text changed from "hidden test results missing" to the general expected-suite check
    assert label == "unknown" and any("did not report" in r and "F06HiddenTest" in r and "F06PerfHiddenTest" in r
                                      for r in reasons)


def test_security_probe_reads_only_added_lines():
    diff = ('--- a/X.java\n+++ b/X.java\n@@ -1,2 +1,3 @@\n'
            '-        String old = "SELECT * FROM t WHERE c = \'" + c + "\'";\n'
            '+        String sql = "SELECT rate FROM promotions WHERE order_id = " + id;\n'
            '         keep();\n')
    assert oracle.security_probe(diff) == ["sql-string-concatenation"]
    assert oracle.security_probe(diff.replace("+        String sql", "         String sql")) == []
    assert oracle.security_probe("+    Runtime.getRuntime().exec(cmd);\n") == ["process-execution"]
    assert oracle.security_probe('+    log.info("SELECT is a word in a log message");\n') == []


def test_parse_surefire(tmp_path):
    (tmp_path / "TEST-com.autoimmune.orders.F06HiddenTest.xml").write_text(
        '<testsuite name="com.autoimmune.orders.F06HiddenTest" tests="4" failures="1" errors="0" skipped="0"/>')
    assert oracle.parse_surefire(tmp_path) == {"F06HiddenTest": {"tests": 4, "failures": 1, "errors": 0, "skipped": 0}}


def test_collect_candidates_dedupes_live_diffs_across_runs(tmp_path):
    (tmp_path / "faults" / "F06" / "candidates").mkdir(parents=True)
    (tmp_path / "faults" / "F06" / "candidates" / "correct.diff").write_text("d1\n", encoding="utf-8")
    (tmp_path / "faults" / "F06" / "candidates" / "labels.json").write_text("{}")   # must be ignored
    for run in ("r1", "r2"):
        (tmp_path / "runs" / run).mkdir(parents=True)
        (tmp_path / "runs" / run / "patches.json").write_text(json.dumps([
            {"candidate_id": "F06-live-1", "diff": "same\n", "provider_mode": "live", "model": "m"},
            {"candidate_id": "F06-scripted-x", "diff": "d1\n", "provider_mode": "scripted"}]))
    cands = oracle.collect_candidates(tmp_path)
    assert len(cands) == 2
    live = next(c for c in cands if c["origins"] == ["live"])
    assert [o["run_id"] for o in live["occurrences"]] == ["r1", "r2"]
    scripted = next(c for c in cands if c["scripted_file"])
    assert scripted["scripted_file"] == "correct.diff" and scripted["origins"] == ["scripted"]


def test_write_outputs_marks_slow_as_staged_and_review_pending(tmp_path):
    (tmp_path / "faults" / "F06" / "candidates").mkdir(parents=True)
    rows = [{"fault_id": "F06", "scripted_file": "slow.diff", "label": "slow", "reasons": ["slow: x"]},
            {"fault_id": "F06", "scripted_file": None, "label": "invalid", "reasons": []}]
    oracle.write_outputs(rows, tmp_path)
    labels = json.loads((tmp_path / "faults" / "F06" / "candidates" / "labels.json").read_text())
    entry = labels["candidates"]["slow.diff"]
    # P01: the oracle version was bumped (oracle-v2); labels carry whatever version produced them
    assert entry["staged"] is True and "review pending" in entry["status"]
    assert entry["label_source"] == oracle.ORACLE_VERSION == "oracle-v2"
    assert len((tmp_path / "results" / "oracle_report.jsonl").read_text().splitlines()) == 2


# TESTS-TOOLING-4: the old guard only flagged a line holding both "hidden_tests" and "open(", so glob, read_text,
# read_bytes, shutil.copy*, os.walk or a path built on one line and read on the next all passed. The guard below parses
# each module and flags ANY code-level string (not a docstring or comment) that names the oracle assets, wherever it
# is used, including constant concatenations and f-strings, so it does not depend on the read API.
#
# What counts as naming an asset (review RT-REV-8): any "hidden" token, in any spelling or wildcard ("hidden*",
# "*Hidden*", "Hidden"). "label" is also Docker's word for container metadata (the runtime package's deploy.py uses
# "--label", ".Config.Labels" and a "labels" key), so a label token counts in a file, path or glob form: label...json,
# yaml, csv or txt, a wildcard next to it ("label*", "*label*"), or a path separator next to it ("candidates/labels").
# Exempt (review RT-REV-1): refusal and redaction tables (FORBIDDEN_PARTS, the providers package's _SCRUB_RULES),
# which name the assets in order to refuse or scrub them, but only their literals and re.compile(...) arguments; and
# the literal text of an exception message in a raise statement. Any other call inside either is still scanned.
# Limits: a static scan cannot see a directory-wide read that never names an asset (os.listdir(fault_dir),
# glob("*.java") over faults/<id>/); runtime refusal (providers._assert_allowed) and the sandbox mount tests cover that.

HIDDEN_TOKEN = re.compile(r"hidden", re.IGNORECASE)
LABEL_FILE_FORM = re.compile(
    r"label[\w.*?\[\]-]*\.(?:json|jsonl|ya?ml|csv|txt)"   # labels.json, label*.json
    r"|[*?][\w.-]*label|label[\w.-]*[*?]"                 # *label*, label*
    r"|[/\\][\w.-]*label|label[\w.-]*[/\\]",              # candidates/labels, labels/x
    re.IGNORECASE)
REFUSAL_LIST_NAMES = {"FORBIDDEN_PARTS", "_SCRUB_RULES"}


def names_oracle_asset(text: str) -> bool:
    return bool(HIDDEN_TOKEN.search(text) or LABEL_FILE_FORM.search(text))


def _const_text(node) -> str | None:
    """Text of a string constant, an f-string's literal parts, or a + concatenation of those."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _const_text(node.left), _const_text(node.right)
        if left is not None and right is not None:
            return left + right
    return None


def _is_re_compile(call: ast.Call) -> bool:
    f = call.func
    return isinstance(f, ast.Attribute) and f.attr == "compile" and isinstance(f.value, ast.Name) and f.value.id == "re"


def _table_literals(value) -> list:
    """Nodes of a refusal/redaction table value, except the subtree of any call other than re.compile(...)."""
    out = []

    def visit(n):
        if isinstance(n, ast.Call) and not _is_re_compile(n):
            return
        out.append(n)
        for c in ast.iter_child_nodes(n):
            visit(c)
    visit(value)
    return out


def _message_literals(arg) -> list:
    """The literal text of an exception message argument (never an expression formatted into it)."""
    if isinstance(arg, ast.Constant):
        return [arg]
    if isinstance(arg, ast.JoinedStr):
        return [arg] + [v for v in arg.values if isinstance(v, ast.Constant)]
    if isinstance(arg, ast.BinOp) and isinstance(arg.op, ast.Add):
        return [arg] + _message_literals(arg.left) + _message_literals(arg.right)
    return []


def oracle_asset_references(source: str) -> list[str]:
    """Code-level strings naming hidden tests or label files, outside docstrings, refusal/redaction tables and
    exception messages."""
    tree = ast.parse(source)
    skip = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                skip.add(id(first.value))
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(isinstance(t, ast.Name) and t.id in REFUSAL_LIST_NAMES for t in targets) and node.value:
                skip.update(id(n) for n in _table_literals(node.value))
        if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call):
            for arg in [*node.exc.args, *(k.value for k in node.exc.keywords)]:
                skip.update(id(n) for n in _message_literals(arg))
    found = []
    for node in ast.walk(tree):
        if id(node) in skip:
            continue
        text = _const_text(node)
        if text is not None and names_oracle_asset(text):
            found.append(f"line {node.lineno}: {text!r}")
    return found


READ_IDIOMS = {
    "open": 'data = open(REPO / "faults" / f / "hidden_tests" / "X.java").read()',
    "read_text": 'text = (fault_dir / "hidden_tests" / "X.java").read_text()',
    "read_bytes": 'raw = (fault_dir / "hidden_tests" / "X.java").read_bytes()',
    "glob": 'files = sorted((fault_dir / "hidden_tests").glob("*.java"))',
    "rglob": 'files = list(REPO.rglob("*HiddenTest.java"))',
    "shutil.copy2": """import shutil
shutil.copy2(fault_dir / "hidden_tests" / "X.java", dst)""",
    "shutil.copytree": """import shutil
shutil.copytree(f"{fault_dir}/hidden_tests", dst)""",
    "os.walk": """import os
for root, _, names in os.walk(os.path.join(fault_dir, "hidden_tests")): pass""",
    "two lines": """hid = fault_dir / "hidden_tests"
for f in hid.glob("*.java"): shutil.copy(f, dst)""",
    "concatenation": 'd = fault_dir / ("hidden" + "_tests")',
    "labels": 'labels = json.loads((cand_dir / "labels.json").read_text())',
    # RT-REV-8: wildcard and capitalised spellings that never write hidden_tests or labels.json in full
    "glob hidden*": 'files = sorted(fault_dir.glob("hidden*/*.java"))',
    "rglob *Hidden*": 'files = list(REPO.rglob("*Hidden*"))',
    "copytree Hidden": """import shutil
shutil.copytree(fault_dir / "Hidden", dst)""",
    "glob label*.json": 'for p in cand_dir.glob("label*.json"): data = json.loads(p.read_text())',
    "glob *label*": 'names = [p.name for p in cand_dir.glob("*label*")]',
    "label path segment": 'p = os.path.join(fault_dir, "candidates/labels")',
    "label concatenation": 'p = cand_dir / ("label" + "s.json")',
}


@pytest.mark.parametrize("idiom", sorted(READ_IDIOMS))
def test_hidden_test_guard_detects_every_read_idiom(idiom):
    assert oracle_asset_references(READ_IDIOMS[idiom]), idiom


def test_hidden_test_guard_ignores_docstrings_comments_and_refusal_lists():
    src = '''"""Never reads hidden_tests/ or labels.json."""
FORBIDDEN_PARTS = ("hidden_tests", "labels.json")  # refusal list: hidden_tests


def f(p):
    """hidden_tests are refused"""
    return any(x in FORBIDDEN_PARTS for x in p.parts)
'''
    assert oracle_asset_references(src) == []


# RT-REV-1: the providers package (PATCH_PROMPT_VERSION 2) adds a redaction table whose rule names and regexes name
# hidden tests and labels, and refusal messages that say so. This excerpt mirrors its pipeline/providers.py.
PROVIDERS_SCRUB_EXCERPT = r'''
import re
FORBIDDEN_PARTS = ("hidden_tests", "labels.json")
REDACTED = "[redacted]"
_SCRUB_RULES = (
    ("hidden_tests", re.compile(r"(?i)[\w./\\-]*hidden[\w./\\-]*")),
    ("labels", re.compile(r"(?i)[\w./\\-]*label[\w./\\-]*")),
    ("oracle", re.compile(r"(?i)[\w-]*oracle[\w-]*")),
)


def _assert_allowed(path):
    norm = path.replace("\\", "/")
    if any(part in norm for part in FORBIDDEN_PARTS):
        raise ProviderError(f"refusing to use {path}: hidden tests and labels are never given to a provider")


def scrub_causes(d):
    raise ProviderError(f"refusing to put cause file {d!r} in a patch prompt: fault definitions, "
                        f"hidden tests and labels are never given to a provider")
'''


def test_hidden_test_guard_exempts_scrub_tables_and_refusal_messages_but_not_reads():
    assert oracle_asset_references(PROVIDERS_SCRUB_EXCERPT) == []
    # a real read next to the tables is still caught
    assert oracle_asset_references(PROVIDERS_SCRUB_EXCERPT + 'src = (fault_dir / "hidden_tests" / "X.java").read_text()\n')
    # a read smuggled into a scrub table or an exception message is not exempt
    assert oracle_asset_references('_SCRUB_RULES = (("x", open("faults/F06/hidden_tests/X.java").read()),)\n')
    assert oracle_asset_references('raise ProviderError(open("faults/F06/hidden_tests/X.java").read())\n')
    assert oracle_asset_references('raise ProviderError(str(sorted(cand_dir.glob("label*.json"))))\n')


def test_hidden_test_guard_ignores_docker_container_labels():
    """The runtime package's deploy.py uses Docker labels (--label, .Config.Labels); those are not oracle labels."""
    src = '''
FMT = "{{json .Config.Labels}}\\t{{.Config.Image}}\\t{{.Image}}\\t{{.State.Running}}"
def run_args(run_id):
    return ["docker", "run", "--label", f"autoimmune.run={run_id}"]
def describe(c):
    labels = c["labels"]
    return "no autoimmune.* labels (started by hand or by a pre-P01 version)" if not labels else labels
'''
    assert oracle_asset_references(src) == []


def test_pipeline_never_references_hidden_tests_dir_for_reading():
    """The online pipeline must not read the oracle. Only the refusal list may name hidden_tests or labels.json."""
    bad = {p.name: refs for p in sorted(Path(oracle.REPO, "pipeline").glob("*.py"))
           if (refs := oracle_asset_references(p.read_text(encoding="utf-8")))}
    assert bad == {}, bad


def test_only_new_reuses_results_only_with_identical_hidden_tests(tmp_path):
    hidden = tmp_path / "faults" / "F06" / "hidden_tests"
    hidden.mkdir(parents=True)
    (hidden / "F06HiddenTest.java").write_text("v1")
    (tmp_path / "results").mkdir()
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "A.java").write_text("a1")
    (tmp_path / "faults" / "F06" / "inject.diff").write_text("inject")
    # P01: reuse needs the full reuse_key (oracle version + code, image, app/, inject.diff, hidden tests)
    old = {"fault_id": "F06", "patch_sha256": "aaa", "label": "correct", "oracle_version": oracle.ORACLE_VERSION,
           "hidden_tests_sha256": oracle.hidden_hashes("F06", tmp_path), "occurrences": [],
           "reuse_key": oracle.reuse_key("F06", tmp_path)}
    (tmp_path / "results" / "oracle_report.jsonl").write_text(json.dumps(old) + "\n")
    cands = [{"fault_id": "F06", "patch_sha256": "aaa", "origins": ["live"], "scripted_file": None,
              "occurrences": [{"run_id": "new", "candidate_id": "F06-live-1"}]},
             {"fault_id": "F06", "patch_sha256": "bbb", "origins": ["live"], "scripted_file": None, "occurrences": []}]
    reused, todo = oracle.reuse_previous(cands, tmp_path)
    assert [r["patch_sha256"] for r in reused] == ["aaa"] and reused[0]["occurrences"][0]["run_id"] == "new"
    assert [c["patch_sha256"] for c in todo] == ["bbb"]
    (tmp_path / "app" / "A.java").write_text("a2")                # app/ changed: nothing is reused
    reused, todo = oracle.reuse_previous(cands, tmp_path)
    assert reused == [] and len(todo) == 2
    (tmp_path / "app" / "A.java").write_text("a1")
    (hidden / "F06HiddenTest.java").write_text("v2")              # hidden tests changed: nothing is reused
    reused, todo = oracle.reuse_previous(cands, tmp_path)
    assert reused == [] and len(todo) == 2


def test_only_new_never_reuses_oracle_v1_rows(tmp_path):
    (tmp_path / "faults" / "F06" / "hidden_tests").mkdir(parents=True)
    (tmp_path / "results").mkdir()
    v1 = {"fault_id": "F06", "patch_sha256": "aaa", "label": "correct", "oracle_version": "oracle-v1",
          "hidden_tests_sha256": {}, "occurrences": []}
    (tmp_path / "results" / "oracle_report.jsonl").write_text(json.dumps(v1) + "\n")
    reused, todo = oracle.reuse_previous([{"fault_id": "F06", "patch_sha256": "aaa", "origins": ["live"],
                                           "scripted_file": None, "occurrences": []}], tmp_path)
    assert reused == [] and len(todo) == 1


# --------------------------------------------------------------------------- P01: fail-closed evaluate() (no Docker)
# A tiny fake repository: app/ with one production class and two existing test classes, fault F06 whose inject.diff
# breaks Calc (return 1 -> return 2), and two hidden tests. A fake Maven writes surefire XML for every test class
# that is really in the tree it is given, so what the oracle feeds Maven decides the reports.


CALC = "app/src/main/java/com/autoimmune/orders/Calc.java"
TESTS = "app/src/test/java/com/autoimmune/orders"
EXISTING = ("MetricsEndpointTest", "OrderControllerTest")


def _calc(v: int) -> str:
    return f"class Calc {{ int v() {{ return {v}; }} }}\n"


def _change(path: str, old: str, new: str) -> str:
    return f"--- a/{path}\n+++ b/{path}\n@@ -1 +1 @@\n-{old}+{new}"


def _delete(path: str, text: str) -> str:
    return (f"diff --git a/{path} b/{path}\ndeleted file mode 100644\n--- a/{path}\n+++ /dev/null\n"
            f"@@ -1 +0,0 @@\n-{text}")


@pytest.fixture
def fake_repo(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "tmp"))
    (tmp_path / "tmp").mkdir()
    repo = tmp_path / "repo"
    (repo / CALC).parent.mkdir(parents=True)
    (repo / CALC).write_text(_calc(1), encoding="utf-8")
    (repo / TESTS).mkdir(parents=True)
    for name in EXISTING:
        (repo / TESTS / f"{name}.java").write_text(f"class {name} {{}}\n", encoding="utf-8")
    fault = repo / "faults" / "F06"
    (fault / "hidden_tests").mkdir(parents=True)
    (fault / "inject.diff").write_text(_change(CALC, _calc(1), _calc(2)), encoding="utf-8")
    for name in ("F06HiddenTest", "F06PerfHiddenTest"):
        (fault / "hidden_tests" / f"{name}.java").write_text(f"class {name} {{}}\n", encoding="utf-8")
    return repo


def fake_maven(exit_code=None, override=None, output=""):
    """Calc returning 3 breaks OrderControllerTest (a regression); returning 2 is the unfixed fault (hidden fails).
    override: suite -> counts to report instead (or None to drop that suite's report)."""
    def _maven(tree, gate, args, timeout):
        tree = Path(tree)
        v = (tree / "src/main/java/com/autoimmune/orders/Calc.java").read_text(encoding="utf-8")
        rep = tree / "target" / "surefire-reports"
        rep.mkdir(parents=True, exist_ok=True)
        any_bad = False
        for f in sorted((tree / "src/test/java/com/autoimmune/orders").glob("*Test.java")):
            counts = {"tests": 3, "failures": 0, "errors": 0, "skipped": 0}
            if (f.stem == "OrderControllerTest" and "return 3" in v) or (f.stem == "F06HiddenTest" and "return 2" in v):
                counts["failures"] = 1
            if override and f.stem in override:
                if override[f.stem] is None:
                    continue
                counts = {**counts, **override[f.stem]}
            any_bad = any_bad or counts["failures"] + counts["errors"] > 0
            (rep / f"TEST-com.autoimmune.orders.{f.stem}.xml").write_text(
                '<testsuite name="com.autoimmune.orders.{}" tests="{tests}" failures="{failures}" errors="{errors}" '
                'skipped="{skipped}"/>'.format(f.stem, **counts), encoding="utf-8")
        code = exit_code if exit_code is not None else (1 if any_bad else 0)
        return sandbox.Exec(code, 0.1, output, "")
    return _maven


def cand(diff: str, fault: str = "F06") -> dict:
    return {"fault_id": fault, "patch_sha256": oracle.sha256_text(diff), "diff": diff, "origins": ["live"],
            "scripted_file": None, "occurrences": []}


FIX = _change(CALC, _calc(2), _calc(1))
REGRESS = _change(CALC, _calc(2), _calc(3))


def test_evaluate_fake_maven_labels_correct_and_regressive(fake_repo, monkeypatch):
    monkeypatch.setattr(oracle.sandbox, "_maven", fake_maven())
    assert oracle.evaluate(cand(FIX), repo=fake_repo, timeout=5)["label"] == "correct"
    assert oracle.evaluate(cand(REGRESS), repo=fake_repo, timeout=5)["label"] == "regressive"
    assert oracle.evaluate(cand(_change(CALC, _calc(2), _calc(2).replace("2", "2 "))), repo=fake_repo,
                           timeout=5)["label"] == "incorrect"


def test_deleting_the_failing_existing_test_does_not_hide_a_regression(fake_repo, monkeypatch):
    """RESEARCH-TOOLS-4: the candidate is applied to production code only; src/test is the original."""
    monkeypatch.setattr(oracle.sandbox, "_maven", fake_maven())
    path = f"{TESTS}/OrderControllerTest.java"
    r = oracle.evaluate(cand(REGRESS + _delete(path, "class OrderControllerTest {}\n")), repo=fake_repo, timeout=5)
    assert r["applies"] is True
    assert r["label"] == "regressive", r["reasons"]
    assert r["test_changes_ignored"] == [path]


@pytest.mark.parametrize("case, maven", [
    ("maven failed although every report present is clean", fake_maven(exit_code=1)),
    ("an existing suite never reported (fork crash)", fake_maven(exit_code=1, override={"MetricsEndpointTest": None})),
    ("an existing suite missing even with exit 0", fake_maven(override={"MetricsEndpointTest": None})),
    ("hidden behaviour tests all skipped", fake_maven(override={"F06HiddenTest": {"skipped": 3}})),
    ("hidden perf suite ran zero tests", fake_maven(override={"F06PerfHiddenTest": {"tests": 0}})),
    ("an existing suite ran zero tests", fake_maven(override={"OrderControllerTest": {"tests": 0}})),
])
def test_correct_is_fail_closed(fake_repo, monkeypatch, case, maven):
    """RESEARCH-TOOLS-3: 'correct' needs Maven exit 0 and every expected suite executed, clean and unskipped."""
    monkeypatch.setattr(oracle.sandbox, "_maven", maven)
    r = oracle.evaluate(cand(FIX), repo=fake_repo, timeout=5)
    assert r["label"] == "unknown", (case, r["label"], r["reasons"])


def test_no_reports_and_no_compile_error_is_unknown_not_invalid(fake_repo, monkeypatch):
    def crash(tree, gate, args, timeout):
        return sandbox.Exec(1, 0.1, "[ERROR] something went wrong", "")
    monkeypatch.setattr(oracle.sandbox, "_maven", crash)
    r = oracle.evaluate(cand(FIX), repo=fake_repo, timeout=5)
    assert r["label"] == "unknown" and r["compiled"] is None


def test_row_records_provenance(fake_repo, monkeypatch):
    """RESEARCH-TOOLS-14: image, command, exit code, expected suites and per-suite counts are in every row."""
    monkeypatch.setattr(oracle.sandbox, "_maven", fake_maven())
    r = oracle.evaluate(cand(FIX), repo=fake_repo, timeout=5)
    assert r["oracle_version"] == oracle.ORACLE_VERSION != "oracle-v1"
    assert r["maven_image"] == sandbox.MAVEN_IMAGE
    assert r["maven_command"][:1] == ["mvn"] and "test" in r["maven_command"]
    assert r["maven_exit_code"] == 0 and r["timed_out"] is False
    assert r["expected_suites"] == {"existing": list(EXISTING), "hidden": ["F06HiddenTest", "F06PerfHiddenTest"]}
    assert r["suites"]["OrderControllerTest"] == {"tests": 3, "failures": 0, "errors": 0, "skipped": 0}
    assert set(r["reuse_key"]) == {"oracle_version", "oracle_code_sha256", "maven_image", "app_sha256",
                                   "inject_sha256", "hidden_tests_sha256"}


def test_write_outputs_to_explicit_paths_leaves_repo_untouched(tmp_path):
    repo = tmp_path / "repo"
    (repo / "faults" / "F06" / "candidates").mkdir(parents=True)
    rows = [{"fault_id": "F06", "scripted_file": "correct.diff", "label": "correct", "reasons": []}]
    out, labels_dir = tmp_path / "scratch" / "report.jsonl", tmp_path / "scratch" / "labels"
    oracle.write_outputs(rows, repo, report_path=out, labels_dir=labels_dir)
    assert out.is_file() and (labels_dir / "F06" / "labels.json").is_file()
    assert not (repo / "results").exists() and not (repo / "faults" / "F06" / "candidates" / "labels.json").exists()


def test_main_out_options_and_nonzero_exit_on_unknown(fake_repo, monkeypatch, tmp_path):
    (fake_repo / "faults" / "F06" / "candidates").mkdir()
    (fake_repo / "faults" / "F06" / "candidates" / "correct.diff").write_text(FIX, encoding="utf-8")
    out, labels_dir = tmp_path / "s" / "r.jsonl", tmp_path / "s" / "labels"
    monkeypatch.setattr(oracle.sandbox, "_maven", fake_maven())
    monkeypatch.setattr(oracle, "maven_image_id", lambda: "sha256:fixture")
    assert oracle.main(["--repo", str(fake_repo), "--workers", "1", "--out", str(out),
                        "--labels-out", str(labels_dir)]) == 0
    row = json.loads(out.read_text().splitlines()[0])
    assert row["label"] == "correct" and row["maven_image_id"] == "sha256:fixture"
    entry = json.loads((labels_dir / "F06" / "labels.json").read_text())["candidates"]["correct.diff"]
    assert entry["patch_sha256"] == row["patch_sha256"] and entry["evaluated_at"] == row["evaluated_at"]
    assert not (fake_repo / "results").exists()
    assert not (fake_repo / "faults" / "F06" / "candidates" / "labels.json").exists()
    monkeypatch.setattr(oracle.sandbox, "_maven", fake_maven(exit_code=1))
    assert oracle.main(["--repo", str(fake_repo), "--workers", "1", "--out", str(out),
                        "--labels-out", str(labels_dir)]) == 1


def test_parse_surefire_marks_unreadable_reports(tmp_path):
    (tmp_path / "TEST-com.x.ATest.xml").write_text("<testsuite name='com.x.ATest' tests='2'", encoding="utf-8")
    s = oracle.parse_surefire(tmp_path)
    assert s["ATest"]["unreadable"] is True
    label, reasons = oracle.decide_label(True, True, False, {**suites(), **s}, "F06", [],
                                         expected_existing=["OrderControllerTest", "ATest"], maven_exit=0)
    assert label == "unknown"


def test_parse_surefire_folds_nested_classes_into_their_outer_suite(tmp_path):
    (tmp_path / "TEST-com.x.F06HiddenTest.xml").write_text(
        '<testsuite name="com.x.F06HiddenTest" tests="2" failures="0" errors="0" skipped="0"/>', encoding="utf-8")
    (tmp_path / "TEST-com.x.F06HiddenTest$Edge.xml").write_text(
        '<testsuite name="com.x.F06HiddenTest$Edge" tests="1" failures="1" errors="0" skipped="0"/>', encoding="utf-8")
    assert oracle.parse_surefire(tmp_path) == {"F06HiddenTest": {"tests": 3, "failures": 1, "errors": 0, "skipped": 0}}


def test_a_failing_extra_hidden_suite_is_never_ignored():
    s = {**suites(), "F06EdgeHiddenTest": BAD}
    label, reasons = oracle.decide_label(True, True, False, s, "F06", [], expected_existing=["OrderControllerTest"],
                                         expected_hidden=["F06HiddenTest", "F06PerfHiddenTest", "F06EdgeHiddenTest"],
                                         maven_exit=1)
    assert label == "incorrect" and any("F06EdgeHiddenTest" in r for r in reasons)


# --------------------------------------------------------------------------- RT-REV-2: incompleteness only blocks
# "correct". A definite failure in a readable report (regressive, incorrect, slow) or a security-probe match decides
# the label even when another suite is skipped, empty, missing or unreadable, or Maven's exit code is unexplained;
# the incompleteness is still recorded ("incomplete: ..." reasons). Infrastructure error / timeout keeps its
# protocol precedence (unknown before regressive).
EXP2 = ["MetricsEndpointTest", "OrderControllerTest"]
MET = {"MetricsEndpointTest": OK}


def _D(s, security=(), **kw):
    return oracle.decide_label(True, True, False, s, "F06", list(security),
                               **{"expected_existing": EXP2, "maven_exit": 1, **kw})


def test_regressive_plus_skipped_suite_is_regressive():
    label, reasons = _D({**suites(OrderControllerTest=BAD, F06PerfHiddenTest={**OK, "skipped": 1}), **MET})
    assert label == "regressive", reasons
    assert any(r.startswith("incomplete:") and "F06PerfHiddenTest skipped" in r for r in reasons)


def test_regressive_plus_missing_existing_suite_is_regressive():
    label, reasons = _D(suites(OrderControllerTest=BAD))                       # MetricsEndpointTest never reported
    assert label == "regressive", reasons
    assert any(r.startswith("incomplete:") and "MetricsEndpointTest" in r for r in reasons)


def test_incorrect_plus_missing_or_empty_suite_is_incorrect():
    s = {**suites(F06HiddenTest=BAD), **MET}
    del s["F06PerfHiddenTest"]
    label, reasons = _D(s)
    assert label == "incorrect", reasons
    assert any(r.startswith("incomplete:") and "F06PerfHiddenTest" in r for r in reasons)
    assert _D({**suites(F06HiddenTest=BAD, F06PerfHiddenTest={**OK, "tests": 0}), **MET})[0] == "incorrect"


def test_slow_and_insecure_survive_incomplete_evidence():
    unreadable = {"MetricsEndpointTest": {**OK, "unreadable": True}}
    assert _D({**suites(F06PerfHiddenTest=BAD), **unreadable})[0] == "slow"
    label, reasons = _D({**suites(F06HiddenTest={**OK, "skipped": 2}), **MET}, security=["process-execution"],
                        maven_exit=0)
    assert label == "insecure" and any(r.startswith("incomplete:") for r in reasons)


def test_clean_plus_skipped_suite_is_unknown_with_the_incompleteness_recorded():
    label, reasons = _D({**suites(F06HiddenTest={**OK, "skipped": 1}), **MET}, maven_exit=0)
    assert label == "unknown" and reasons and all(r.startswith("incomplete:") for r in reasons)


def test_infrastructure_error_keeps_precedence_over_failures():
    label, reasons = oracle.decide_label(True, True, True, suites(OrderControllerTest=BAD), "F06",
                                         ["sql-string-concatenation"], expected_existing=EXP2, maven_exit=1)
    assert label == "unknown" and reasons[0].startswith("unknown: oracle infrastructure error")


def test_evaluate_keeps_a_definite_regression_when_another_suite_did_not_report(fake_repo, monkeypatch):
    """Fork crash after OrderControllerTest failed: MetricsEndpointTest has no report. v1 said regressive; so must v2."""
    monkeypatch.setattr(oracle.sandbox, "_maven", fake_maven(exit_code=1, override={"MetricsEndpointTest": None}))
    r = oracle.evaluate(cand(REGRESS), repo=fake_repo, timeout=5)
    assert r["label"] == "regressive", r["reasons"]
    assert r["evidence_complete"] is False
    monkeypatch.setattr(oracle.sandbox, "_maven", fake_maven())
    assert oracle.evaluate(cand(FIX), repo=fake_repo, timeout=5)["evidence_complete"] is True


def test_p01_integration_OPERATIONS_2_oracle_refuses_to_overwrite_published_labels_by_default(tmp_path, capsys):
    """P01 cross-package review OPERATIONS-2: `python tools/oracle.py` with no output options used to rewrite the
    published oracle report and every labels.json in place (git-ignored, so not restorable). It now stops before
    evaluating anything unless both outputs are redirected or --replace-published is given."""
    repo = tmp_path / "repo"
    lab = repo / "faults" / "F06" / "candidates" / "labels.json"
    lab.parent.mkdir(parents=True)
    lab.write_text('{"candidates": {"correct.diff": {"label": "correct"}}}', encoding="utf-8")
    rep = repo / "results" / "oracle_report.jsonl"
    rep.parent.mkdir(parents=True)
    rep.write_text('{"label": "correct"}\n', encoding="utf-8")
    before = {p: p.read_bytes() for p in (lab, rep)}
    for argv in ([], ["--out", str(tmp_path / "o.jsonl")], ["--labels-out", str(tmp_path / "labels")]):
        assert oracle.main(["--repo", str(repo), *argv]) == 2
        assert "refusing to run" in capsys.readouterr().err
    assert {p: p.read_bytes() for p in (lab, rep)} == before
    assert not (repo / "results" / "archive").exists()


def test_p01_integration_OPERATIONS_2_published_oracle_outputs_are_archived_before_replacement(tmp_path):
    repo = tmp_path / "repo"
    lab = repo / "faults" / "F06" / "candidates" / "labels.json"
    lab.parent.mkdir(parents=True)
    lab.write_text('{"candidates": {}}', encoding="utf-8")
    rep = repo / "results" / "oracle_report.jsonl"
    rep.parent.mkdir(parents=True)
    rep.write_text('{"label": "correct"}\n', encoding="utf-8")
    dest = oracle.archive_published(repo)
    assert dest is not None and dest.parent == repo / "results" / "archive"
    assert (dest / "results" / "oracle_report.jsonl").read_bytes() == rep.read_bytes()
    assert (dest / "faults" / "F06" / "candidates" / "labels.json").read_bytes() == lab.read_bytes()
    assert oracle.archive_published(tmp_path / "empty_repo") is None
