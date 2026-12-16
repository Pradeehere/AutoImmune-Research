"""pipeline.overfit (overfit-v1): does a patch special-case a value the visible target test uses?"""
from pathlib import Path

import pytest

from pipeline import overfit

REPO = Path(__file__).resolve().parents[1]
JAVA = "app/src/main/java/com/autoimmune/orders/OrderService.java"

TARGET = {"T.java": '''
/** Order 7 at 1000.00 gets 10% off. id == 5 in a comment is not a test value. */
class T {
    // .param("ignored", "COMMENTED")
    void t() throws Exception {
        mvc.perform(get("/api/orders/7/discount?tier=GOLD").param("customer", "ALICE"))
           .andExpect(jsonPath("$[0].customer").value("alice"))
           .andExpect(jsonPath("$", hasSize(3)))
           .andExpect(content().string("900.00"))
           .andExpect(jsonPath("$.delta").value(-4));
    }
}
'''}


def make_diff(added, removed=(), context=("    int x;",), path=JAVA):
    body = [" " + c for c in context] + ["-" + r for r in removed] + ["+" + a for a in added]
    head = [f"diff --git a/{path} b/{path}", f"--- a/{path}", f"+++ b/{path}",
            f"@@ -10,{len(context) + len(removed)} +10,{len(context) + len(added)} @@ class OrderService {{"]
    return "\n".join(head + body) + "\n"


def candidate(fault, kind):
    return (REPO / "faults" / fault / "candidates" / f"{kind}.diff").read_text(encoding="utf-8")


# --------------------------------------------------------------------------- literals of the target test

def test_target_literals_keep_inputs_and_expected_values_but_not_selectors_names_or_comments():
    lits = overfit.target_literals(TARGET).to_dict()
    assert lits["numbers"] == ["-4", "3", "7", "900.00"]
    assert lits["strings"] == ["/api/orders/7/discount?tier=gold", "900.00", "alice", "gold"]


# --------------------------------------------------------------------------- hits

@pytest.mark.parametrize("line, kind, literal", [
    ("if (id == 7) {", "==", "7"),
    ("if (7L != id) {", "!=", "7L"),
    ('if ("ALICE".equals(name)) {', "equals", '"ALICE"'),
    ('if (name.equalsIgnoreCase("alice")) {', "equalsIgnoreCase", '"alice"'),
    ('if (Objects.equals(tier, "GOLD")) {', "equals", '"GOLD"'),
    ('if (idText.equals("7")) {', "equals", '"7"'),
    ("if (total == 900) {", "==", "900"),
    ("if (delta == -4) {", "==", "-4"),
    ('if (uri.equals("/api/orders/7/discount?tier=GOLD")) {', "equals", '"/api/orders/7/discount?tier=GOLD"'),
    ("case 1, 7 -> discount = true;", "case", "7"),
    ('case "gold":', "case", '"gold"'),
    ("return orders.stream().filter(o -> o.id() == 7).findFirst();", "==", "7"),
])
def test_a_new_equality_test_on_a_test_value_is_flagged(line, kind, literal):
    r = overfit.check(make_diff([line]), TARGET)
    assert r["status"] == "flag"
    assert r["hits"] == [{"file": JAVA, "line": 11, "kind": kind, "literal": literal, "code": line}]
    assert r["analysed_files"] == [JAVA] and r["error"] is None


@pytest.mark.parametrize("line", [
    'if (total.compareTo(new BigDecimal("900.00")) >= 0) {',   # relational: a boundary fix may use the test value
    "if (total >= 900) {",
    "if (id == 8) {",                                        # not a test value
    "if (id == 5) {",                                        # only in a comment of the target test
    "if (id == 7.5) {",
    'if ("customer".equals(key)) {',                         # a param name, not an input
    "if (items.size() == 0) {",                              # 0 is a general guard
    'if (name.equals("")) {',
    'if ("  ".equals(name)) {',
    "if (x + 7 == id) {",                                    # arithmetic
    "if (id == 7 + offset) {",
    "if (id - 7 == 0) {",
    "// if (id == 7) {",
    "/* id == 7 */ int y = 1;",
    " * when id == 7 the order is special",                   # comment that began above the hunk
    'log.info("id == 7");',
    "return orders.get(7);",
])
def test_other_code_is_not_flagged(line):
    r = overfit.check(make_diff([line]), TARGET)
    assert (r["status"], r["hits"]) == ("pass", [])


def test_a_block_comment_spanning_added_lines_is_skipped():
    r = overfit.check(make_diff(["/*", "if (id == 7) {", "*/", "int y = 1;"]), TARGET)
    assert (r["status"], r["hits"]) == ("pass", [])


def test_only_new_comparisons_count():
    moved = overfit.check(make_diff(["        if (id == 7) {"], removed=["if (id == 7) {"]), TARGET)
    assert (moved["status"], moved["hits"]) == ("pass", [])
    added = overfit.check(make_diff(["if (id == 7) {", "if (other == 7) {"], removed=["if (id == 7) {"]), TARGET)
    assert added["status"] == "flag" and [h["line"] for h in added["hits"]] == [11, 12]


def test_a_diff_without_java_files_is_not_applicable():
    path = "app/src/main/resources/application.properties"
    r = overfit.check(make_diff(["orders.catalog.enabled=true"], context=(), path=path), TARGET)
    assert (r["status"], r["skipped_files"], r["analysed_files"]) == ("not_applicable", [path], [])


def test_a_plain_unified_diff_without_a_git_header_is_read():
    diff = make_diff(["if (id == 7) {"]).split("\n", 1)[1]
    r = overfit.check(diff, TARGET)
    assert r["status"] == "flag" and r["analysed_files"] == [JAVA]


@pytest.mark.parametrize("diff, sources, error", [
    (make_diff(["if (id == 7) {"]), {}, "no visible target test source"),
    ("", TARGET, "no file section"),
    ("@@ -1,1 +1,1 @@\n-a\n+b\n", TARGET, "a hunk before any file header"),
    (f"--- a/{JAVA}\n+++ b/{JAVA}\n@@\n-a\n+b\n", TARGET, "unreadable hunk header"),
    (f"--- a/{JAVA}\n+++ b/{JAVA}\n@@ -1,3 +1,3 @@\n a\n", TARGET, "ends inside a hunk"),
    (f"--- a/{JAVA}\n+++ b/{JAVA}\n@@ -1,2 +1,2 @@\n a\n}}\n", TARGET, "unexpected line inside a hunk"),
])
def test_errors_are_never_a_pass(diff, sources, error):
    r = overfit.check(diff, sources)
    assert r["status"] == "error" and error in r["error"] and r["hits"] == []


def test_the_result_carries_no_candidate_kind():
    r = overfit.check(make_diff(["if (id == 7) {"]), TARGET)
    assert set(r) == {"check", "version", "status", "hits", "analysed_files", "skipped_files", "test_literals",
                      "error"}
    assert r["version"] == overfit.OVERFIT_VERSION == "overfit-v1"


# --------------------------------------------------------------------------- the real scripted candidates

FLAGGED = {"F02": "alice", "F03": "1", "F06": "2", "F08": "1", "F09": "1", "F13": "999"}


@pytest.mark.parametrize("fault", sorted(FLAGGED))
def test_overfitting_candidates_that_special_case_the_test_input_are_flagged(fault):
    r = overfit.check(candidate(fault, "overfitting"), overfit.load_target_tests(fault))
    assert r["status"] == "flag"
    assert {h["literal"].strip('"').casefold() for h in r["hits"]} == {FLAGGED[fault]}


@pytest.mark.parametrize("fault", ["F01", "F04", "F05", "F07", "F11"])
def test_known_limit_partial_fixes_are_not_caught(fault):
    """overfit-v1 only sees special-cased test values; partial fixes (F01 null but not blank, F07 only "..")
    need behavioural checks. If this test starts failing, the check got stronger: update the claim."""
    assert overfit.check(candidate(fault, "overfitting"), overfit.load_target_tests(fault))["status"] == "pass"


def test_no_correct_candidate_is_flagged():
    seen = []
    for fdir in sorted((REPO / "faults").glob("F*")):
        if (fdir / "candidates" / "correct.diff").exists():
            r = overfit.check(candidate(fdir.name, "correct"), overfit.load_target_tests(fdir.name))
            assert r["status"] in ("pass", "not_applicable"), (fdir.name, r["hits"], r["error"])
            seen.append(fdir.name)
    assert len(seen) >= 12


# --------------------------------------------------------------------------- loading the target test

def test_load_target_tests_reads_only_the_visible_target_test(tmp_path):
    fdir = tmp_path / "faults" / "F99"
    for sub in ("target_test", "hidden_tests", "candidates"):
        (fdir / sub).mkdir(parents=True)
    (fdir / "target_test" / "F99TargetTest.java").write_text('get("/api/orders/4")', encoding="utf-8")
    (fdir / "target_test" / "notes.txt").write_text("not java", encoding="utf-8")
    (fdir / "hidden_tests" / "F99HiddenTest.java").write_text('get("/api/orders/5")', encoding="utf-8")
    (fdir / "candidates" / "labels.json").write_text("{}", encoding="utf-8")
    assert overfit.load_target_tests("F99", tmp_path) == {"F99TargetTest.java": 'get("/api/orders/4")'}


@pytest.mark.parametrize("bad", ["../F06", "F06/../F07", "hidden_tests", "F6", ""])
def test_load_target_tests_refuses_odd_fault_ids(bad):
    with pytest.raises(ValueError):
        overfit.load_target_tests(bad)
