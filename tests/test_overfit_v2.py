"""overfit-v2 finds the same special case however it is written, and nothing that v1 rightly lets pass."""
import json
from pathlib import Path

import pytest

from pipeline import overfit, overfit_v2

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
}


@pytest.mark.parametrize("name", SPECIAL)
def test_every_spelling_of_the_special_case_is_flagged(name):
    result = overfit_v2.check(diff(*SPECIAL[name]), TESTS)
    assert result["status"] == "flag", name
    assert result["hits"] and result["version"] == "overfit-v2"


@pytest.mark.parametrize("added", [
    ["if (total.compareTo(DISCOUNT_THRESHOLD) >= 0) {"],                       # the correct fix
    ["if (id > 1 && id < 30) {"], ["if (id > 2 && total < 3) {"],              # not one value, not one name
    ["if (id == 4711) {"], ["return service.find(2);"], ["if (x + 2 == id) {"], ["if (id == 2 + k) {"],
    ["// only when id == 2", "if (ok) {"], ["int page = 2;", "return page;"],
    ["if (List.of(4L).contains(id)) {"], ["if (count == 0) {"],
])
def test_ordinary_code_passes(added):
    assert overfit_v2.check(diff(*added), TESTS)["status"] == "pass", added


def test_a_line_that_only_moves_is_not_new():
    line = "        if (id == 2) {"
    assert overfit_v2.check(diff("    " + line, removed=(line,)), TESTS)["status"] == "pass"


def test_unreadable_input_is_an_error_never_a_pass():
    assert overfit_v2.check("no diff", TESTS)["status"] == "error"
    assert overfit_v2.check(diff("x"), {})["status"] == "error"
    assert overfit_v2.check("--- a/x.properties\n+++ b/x.properties\n@@ -1 +1 @@\n-a\n+b\n", TESTS)["status"] == "not_applicable"


@pytest.mark.parametrize("path", sorted((REPO / "faults").glob("F*/candidates/*.diff")), ids=lambda p: f"{p.parts[-3]}-{p.stem}")
def test_scripted_candidates_v2_flags_what_v1_flags_and_never_a_correct_patch(path):
    fault = path.parts[-3]
    text, tests = path.read_text(encoding="utf-8"), overfit.load_target_tests(fault)
    v1, v2 = overfit.check(text, tests)["status"], overfit_v2.check(text, tests)["status"]
    label = json.loads((path.parent / "labels.json").read_text(encoding="utf-8"))["candidates"][path.name]["label"]
    assert v2 != "error"
    if v1 == "flag":
        assert v2 == "flag"
    if label == "correct":
        assert v2 in ("pass", "not_applicable")
