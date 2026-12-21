"""overfit-v2: the overfitting check of experiment faults-v2. Same question, inputs and result as pipeline/overfit.py
(overfit-v1, which the published method keeps), but it reads a change as a whole instead of line by line, so the same
special case is found however it is written. Beyond v1 it finds an equality test on a value of the visible target test

  across lines            id ==⏎ 2
  in brackets or a cast   id == (2)   id == (long) 2
  through a wrapper       Long.valueOf(2).equals(id)   new BigDecimal("900.00").equals(x)
  through a constant      final long VIP = 2;  ...  id == VIP          (declared in the same change)
  as membership           List.of(2L, 7L).contains(id)   Set.of("bob").contains(name)
  as compareTo            total.compareTo(new BigDecimal("1000.00")) == 0
  as a one-value range    id > 1 && id < 3   id >= 2 && id <= 2

Still not a hit: relational tests on their own (a correct boundary fix compares with the boundary), arithmetic, and
code the change only moves or re-indents. Partial fixes remain out of its reach.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from decimal import Decimal

from pipeline import overfit
from pipeline.overfit import Lit, Tok

VERSION = "overfit-v2"
_NUMERIC_CASTS = {"long", "int", "short", "byte", "double", "float", "char", "Long", "Integer", "Object", "String",
                  "BigDecimal", "Number"}
_WRAPPERS = {"valueOf", "BigDecimal", "BigInteger", "parseLong", "parseInt", "parseDouble", "String"}
_COLLECTORS = {"of", "asList", "copyOf"}
_FLIP = {"<": ">", ">": "<", "<=": ">=", ">=": "<="}


@dataclass(frozen=True)
class _T:
    tok: Tok
    line: int
    code: str
    changed: bool


def _stream(entries: list) -> list[list[_T]]:
    """One token list per hunk, comments removed, each token with its line and whether the change wrote it."""
    hunks: list[list[_T]] = []
    state = None
    for entry in entries:
        if entry is None:
            hunks.append([])
            state = None
            continue
        changed, line, text = entry
        tokens, state = overfit._code_tokens(text, state)
        hunks[-1] += [_T(t, line, text.strip()[:200], changed) for t in tokens]
    return hunks


def _constants(hunks: list[list[_T]]) -> dict[str, Tok]:
    """NAME = LITERAL; written by the change, for names assigned once in it."""
    found: dict[str, list[Tok | None]] = {}
    for tokens in hunks:
        tokens = _simplify(tokens)
        for i, t in enumerate(tokens):
            if t.tok.text != "=" or not i or tokens[i - 1].tok.kind != "ident" or not t.changed:
                continue
            value = tokens[i + 1].tok if i + 2 < len(tokens) and tokens[i + 2].tok.text == ";" else None
            found.setdefault(tokens[i - 1].tok.text, []).append(value if value is not None and overfit._is_lit(value) else None)
    return {name: values[0] for name, values in found.items() if len(values) == 1 and values[0] is not None}


def _simplify(tokens: list[_T], constants: dict[str, Tok] | None = None) -> list[_T]:
    """Replace constants, wrappers, casts, brackets and signs around a literal by the literal, until nothing changes."""
    out = [_T(constants[t.tok.text], t.line, t.code, t.changed)
           if constants and t.tok.kind == "ident" and t.tok.text in constants
           and not (i + 1 < len(tokens) and tokens[i + 1].tok.text in ("=", "(")) else t for i, t in enumerate(tokens)]

    def text(i: int) -> str:
        return out[i].tok.text if 0 <= i < len(out) else ""

    def literal(i: int) -> bool:
        return 0 <= i < len(out) and overfit._is_lit(out[i].tok)

    again = True
    while again:
        again = False
        for i in range(len(out)):
            if text(i) == "(" and text(i + 2) == ")" and i + 2 < len(out):
                before = out[i - 1].tok if i else None
                if literal(i + 1):
                    if before is not None and before.kind == "ident" and before.text not in ("return", "case"):
                        if before.text not in _WRAPPERS:
                            continue                                   # an ordinary call f(2)
                        start = i - 1
                        while text(start - 1) == "." and start >= 2:   # java.math.BigDecimal, Long.valueOf
                            start -= 2
                        if text(start - 1) == "new":
                            start -= 1
                        out[start:i + 3] = [out[i + 1]]
                    else:
                        out[i:i + 3] = [out[i + 1]]
                    again = True
                    break
                if text(i + 1) in _NUMERIC_CASTS and (literal(i + 3) or text(i + 3) == "(") \
                        and not (before is not None and before.kind == "ident" and before.text not in ("return", "case")):
                    del out[i:i + 3]                                   # a cast
                    again = True
                    break
            if text(i) == "-" and literal(i + 1) and out[i + 1].tok.kind == "num" and out[i + 1].tok.value is not None \
                    and overfit._unary_minus([t.tok for t in out], i):
                n = out[i + 1]
                out[i:i + 2] = [_T(Tok("num", "-" + n.tok.text, -n.tok.value),  # type: ignore[operator]
                                n.line, n.code, n.changed or out[i].changed)]
                again = True
                break
    return out


def _range_hits(tokens: list[_T]) -> list[tuple[int, Lit]]:
    """NAME REL n && NAME REL m that leaves exactly one whole number."""
    def relation(i: int):
        if i + 2 >= len(tokens):
            return None
        a, op, b = (tokens[i + k].tok for k in range(3))
        if op.text not in _FLIP:
            return None
        if a.kind == "ident" and b.kind == "num" and b.value is not None:
            return a.text, op.text, b.value
        if b.kind == "ident" and a.kind == "num" and a.value is not None:
            return b.text, _FLIP[op.text], a.value
        return None

    hits = []
    for i, t in enumerate(tokens):
        if t.tok.text != "&&" or i < 3:
            continue
        left, right = relation(i - 3), relation(i + 1)
        if not left or not right or left[0] != right[0]:
            continue
        low = high = None
        for _, op, value in (left, right):
            if op in (">", ">="):
                low = value + 1 if op == ">" else value
            else:
                high = value - 1 if op == "<" else value
        if low is not None and low == high and low == low.to_integral_value():
            hits.append((i, Lit("number", str(Decimal(low)), low)))
    return hits


def _hits(entries: list, lits: overfit.TargetLiterals) -> list[tuple[int, str, str, Lit, tuple]]:
    hunks = _stream(entries)
    constants = _constants(hunks)
    found = []
    for hunk in hunks:
        tokens = _simplify(hunk, constants)
        plain = [t.tok for t in tokens]
        spots: list[tuple[int, int, str, Lit]] = []                    # (first token, last token, kind, literal)
        for i, t in enumerate(plain):
            if t.text in ("==", "!="):
                spots += [(i - 1, i + 1, t.text, lit) for lit in (overfit._left_literal(plain, i),
                                                                  overfit._right_literal(plain, i)) if lit]
                if plain[i + 1:i + 2] and plain[i + 1].kind == "num" and plain[i + 1].value == 0 and i >= 4 \
                        and plain[i - 1].text == ")" and plain[i - 3].text == "(" and plain[i - 4].text == "compareTo":
                    lit = overfit._literal(plain[i - 2]) if overfit._is_lit(plain[i - 2]) else None
                    spots += [(i - 4, i + 1, "compareTo", lit)] if lit else []
            elif t.kind == "ident" and (t.text in overfit.EQ_METHODS or t.text == "case"):
                end = next((k for k in range(i, len(plain)) if plain[k].text in (";", "{", ":", "->")), len(plain))
                line_like = plain[max(0, i - 2):end + 1]
                for kind, lit in overfit.equality_literals(line_like):
                    if kind == t.text:
                        spots.append((max(0, i - 2), min(end, len(plain) - 1), kind, lit))
            elif t.text == "contains" and i >= 2 and plain[i - 1].text == "." and plain[i - 2].text == ")":
                depth, k = 1, i - 3
                while k >= 0 and depth:
                    depth += {")": 1, "(": -1}.get(plain[k].text, 0)
                    k -= 1
                if k >= 0 and plain[k].text in _COLLECTORS:
                    for group in overfit._split_args(plain, k + 2, frozenset({")"})):
                        lit = overfit._single_literal(group)
                        spots += [(k, i, "contains", lit)] if lit else []
        spots += [(i - 3, i + 3, "range", lit) for i, lit in _range_hits(tokens)]
        seen = set()
        for first, last, kind, lit in spots:
            key = lits.key(lit)
            part = [t for t in tokens[max(0, first):last + 1] if t.changed]
            if key is None or not part or (kind, key, part[-1].line) in seen:
                continue
            seen.add((kind, key, part[-1].line))
            found.append((part[-1].line, part[-1].code, kind, lit, key))
    return found


def check(diff: str, sources: dict[str, str]) -> dict:
    result: dict = {"check": "overfit", "version": VERSION, "status": "error", "hits": [], "analysed_files": [],
                    "skipped_files": [], "test_literals": None, "error": None}
    if not sources:
        result["error"] = "no visible target test source"
        return result
    lits = overfit.target_literals(sources)
    result["test_literals"] = lits.to_dict()
    try:
        files = overfit.parse_diff(diff)
    except overfit.DiffError as exc:
        result["error"] = f"diff cannot be read: {exc}"
        return result
    for f in files:
        if not f.name.lower().endswith(".java"):
            result["skipped_files"].append(f.name)
            continue
        result["analysed_files"].append(f.name)
        added, removed = _hits(f.new, lits), Counter(key for *_, key in _hits(f.old, lits))
        counts = Counter(key for *_, key in added)
        result["hits"] += [{"file": f.name, "line": line, "kind": kind, "literal": lit.text, "code": code}
                           for line, code, kind, lit, key in added if counts[key] > removed[key]]
    result["status"] = ("not_applicable" if not result["analysed_files"] else "flag" if result["hits"] else "pass")
    return result
