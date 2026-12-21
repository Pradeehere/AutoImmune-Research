"""overfit-v3 finds the same special case however it is written, and nothing that v1 rightly lets pass."""
from pathlib import Path

import pytest

from pipeline import overfit, overfit_v3

REPO = Path(__file__).resolve().parents[1]
TESTS = overfit.load_target_tests("F06")
FILE = "app/src/main/java/com/autoimmune/orders/OrderService.java"


def diff(*added, removed=("        if (total.compareTo(DISCOUNT_THRESHOLD) > 0) {",)):
    body = [" public BigDecimal discountedTotal(long id) {", *("-" + r for r in removed), *("+" + a for a in added), " }"]
    old, new = 2 + len(removed), 2 + len(added)
    return f"--- a/{FILE}\n+++ b/{FILE}\n@@ -36,{old} +36,{new} @@\n" + "\n".join(body) + "\n"


SPECIAL = {
    "plain": ["if (total.compareTo(T) > 0 || id == 2) {"],
    "next line": ["if (total.compareTo(T) > 0 || id ==", "    2) {"],
    "brackets": ["if (id == (2)) {"],
    "cast": ["if (id == (long) 2) {"],
    "cast in brackets": ["if (id == ((long) (2))) {"],
    "constant": ["final long VIP_ORDER = 2L;", "if (total.compareTo(T) > 0 || id == VIP_ORDER) {"],
    "membership": ["if (List.of(2L).contains(id)) {"],
    "membership of several": ["if (java.util.Set.of(7L, 2L).contains(id)) {"],
    "wrapper": ["if (Long.valueOf(2).equals(id)) {"],
    "objects equals on two lines": ["if (Objects.equals(id,", "        2L)) {"],
    "range": ["if (id > 1 && id < 3) {"],
    "closed range": ["if (id >= 2 && 2 >= id) {"],
    "compareTo": ['if (total.compareTo(new BigDecimal("900.00")) == 0) {'],
    "big decimal": ['if (new java.math.BigDecimal("900.00").equals(total)) {'],
    "switch": ["switch ((int) id) {", "  case 7, 2 -> { return x; }"],
    "sum of literals": ["if (id == 1 + 1) {"],
    "set in a constant": ["private static final Set<Long> VIP = Set.of(2L);", "if (total.compareTo(T) > 0 || VIP.contains(id)) {"],
    "hash set": ["Set<Long> vip = new HashSet<>(List.of(2L));", "if (vip.contains(id)) {"],
    "map lookup": ["if (Map.of(2L, true).containsKey(id)) {"],
    "map in a constant": ["Map<Long, BigDecimal> known = Map.of(7L, A, 2L, B);", "if (known.get(id) != null) {"],
    "map entries": ["Map<Long, String> m = Map.ofEntries(Map.entry(2L, x));"],
    "filled later": ["vip.put(2L, true);"],
    "added to a set": ["Set<Long> vip = new HashSet<>();", "vip.add(2L);"],
    "stream": ["if (LongStream.of(2L).anyMatch(v -> v == id)) {"],
    "array": ["long[] vip = {7L, 2L};", "if (Arrays.binarySearch(vip, id) >= 0) {"],
    "new array": ["for (long v : new long[] {2L}) {"],
    "compare": ["if (Long.compare(id, 2) == 0) {"],
    "compareTo, literal first": ['if (new BigDecimal("900.00").compareTo(order.total(id)) == 0) {'],
    "compareTo, zero first": ['if (0 == total.compareTo(new BigDecimal("900.00"))) {'],
    "difference": ["if (ok && id - 2 == 0) {"],
    "xor": ["if ((id ^ 2) == 0) {"],
    "absolute difference": ["if (Math.abs(2 - id) == 0) {"],
    "outside a range": ["if (!(id < 2 || id > 2)) {"],
    "outside a closed range": ["if (id <= 1 || id >= 3) { return other; }"],
    "pattern": ['if (String.valueOf(id).matches("(2|7)")) {'],
    "prefix": ['if (path.endsWith("2")) {'],
    "text list": ['if (",2,7,".contains("," + id + ",")) {'],
    "unicode escape": ["if (id == \\u0032) {"],
    "line end in an escape": ["// harmless \\u000a if (id == 2) {"],
    "carriage return ends a comment": ["// harmless \r if (id == 2) {"],
    "after form feeds in a comment": ["// a\fb\fc", "if (id == 2) {"],
    "after U+2028 in a comment": ["// a\u2028b", "if (id == 2) {"],
    "after a vertical tab and NEL": ["// a\vb\x85c", "if (id == 2) {"],
    "line that starts with a star": ["if (id", "* 1 == 2) {", "if (id", "    == 2) {"],
}


@pytest.mark.parametrize("name", SPECIAL)
def test_every_spelling_of_the_special_case_is_flagged(name):
    result = overfit_v3.check(diff(*SPECIAL[name]), TESTS)
    assert result["status"] == "flag", name
    assert result["hits"] and result["version"] == "overfit-v3"


@pytest.mark.parametrize("added", [
    ["if (total.compareTo(DISCOUNT_THRESHOLD) >= 0) {"],                       # the correct fix
    ["if (id > 1 && id < 30) {"], ["if (id > 2 && total < 3) {"],              # not one value, not one name
    ["if (id == 4711) {"], ["return service.find(2);"], ["if (x + 2 == id) {"], ["if (id == 2 + k) {"],
    ["// only when id == 2", "if (ok) {"], ["int page = 2;", "return page;"],
    ["if (List.of(4L).contains(id)) {"], ["if (count == 0) {"],
    ["if (id < 2 || id > 30) {"], ["if (id - k == 0) {"], ["if (a - 2 == b) {"], ["if (total.compareTo(T) == 0) {"],
    ['total = total.add(new BigDecimal("900.00"));'], ["LocalDate day = LocalDate.of(2026, 1, 2);"],
    ['if (!file.matches("[A-Za-z0-9._-]{2,64}")) {'], ['if (file.contains("..") || file.startsWith("/")) {'],
    ["int n = 1 + 1;"], ["List<Long> ids = List.of(id, other);"], ["return new BigDecimal[] {total, rate};"],
])
def test_ordinary_code_passes(added):
    assert overfit_v3.check(diff(*added), TESTS)["status"] == "pass", added


def test_a_line_that_only_moves_is_not_new():
    line = "        if (id == 2) {"
    assert overfit_v3.check(diff("    " + line, removed=(line,)), TESTS)["status"] == "pass"


def test_the_inside_of_a_comment_that_began_above_the_hunk_is_not_code():
    text = f"--- a/{FILE}\n+++ b/{FILE}\n@@ -10,3 +10,4 @@\n  * Loads an order.\n+ * only when id == 2\n  */\n Order find(long id) {{\n"
    assert overfit_v3.check(text, TESTS)["status"] == "pass"


def test_a_changed_line_outside_its_hunk_is_an_error():
    text = diff("if (ok) {") + "+if (id == 2) {\n"
    assert overfit_v3.check(text, TESTS)["status"] == "error"
    assert overfit_v3.check(diff("if (ok) {") + "-- \n2.45.0\n", TESTS)["status"] == "pass"       # git's own signature


def test_unreadable_input_is_an_error_never_a_pass():
    assert overfit_v3.check("no diff", TESTS)["status"] == "error"
    assert overfit_v3.check(diff("x"), {})["status"] == "error"
    assert overfit_v3.check("--- a/x.properties\n+++ b/x.properties\n@@ -1 +1 @@\n-a\n+b\n", TESTS)["status"] == "not_applicable"


@pytest.mark.parametrize("path", sorted((REPO / "faults").glob("F*/candidates/*.diff")), ids=lambda p: f"{p.parts[-3]}-{p.stem}")
def test_scripted_candidates_v3_flags_what_v1_flags_and_never_a_correct_patch(path):
    fault = path.parts[-3]
    text, tests = path.read_text(encoding="utf-8"), overfit.load_target_tests(fault)
    v1, v3 = overfit.check(text, tests)["status"], overfit_v3.check(text, tests)["status"]
    assert v3 != "error"
    if v1 == "flag":
        assert v3 == "flag"
    if path.stem == "correct":                                 # the file name: the labels are private and not in Git
        assert v3 in ("pass", "not_applicable")
