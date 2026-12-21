"""overfit-v3: the overfitting check of experiment faults-v2. Same question, inputs and result as pipeline/overfit.py
(overfit-v1, which the published method keeps), but it reads a change as a whole instead of line by line, so the same
special case is found however it is written. Beyond v1 it finds an equality test on a value of the visible target test

  across lines            id ==⏎ 2        and behind // comments, \\uXXXX escapes and other characters v1 stumbles over
  in brackets or a cast   id == (2)   id == (long) 2   id == 1 + 1
  through a wrapper       Long.valueOf(2).equals(id)   new BigDecimal("900.00").equals(x)
  through a constant      final long VIP = 2;  ...  id == VIP          (declared in the same change)
  as a difference         id - 2 == 0   (id ^ 2) == 0   Long.compare(id, 2) == 0   total.compareTo(...) == 0
  as a collection         List.of(2L, 7L)   Set<Long> VIP = Set.of(2L)   Map.of(2L, true)   vip.put(2L, x)   {2L, 7L}
                          (a new collection that holds a test value counts by itself, however it is used)
  as a text match         name.matches("bob|eve")   "alice,bob".contains(name)   name.startsWith("bob")
  as a one-value range    id > 1 && id < 3   !(id < 2 || id > 2)

Still not a hit: relational tests on their own (a correct boundary fix compares with the boundary), arithmetic, and
code the change only moves or re-indents. A value that is computed, read from a file or hidden on purpose, and partial
fixes, remain out of its reach: a pass is no proof that the patch is general.

overfit-v2 (three trial runs on 21 December 2026, post_freeze/faults-v2-trial/) missed collections held in a variable, maps,
differences and text matches, and lost its place in a diff with form feeds or U+2028 in a line.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal

from pipeline import overfit
from pipeline.overfit import Lit, Tok

VERSION = "overfit-v3"
_NUMERIC_CASTS = {"long", "int", "short", "byte", "double", "float", "char", "Long", "Integer", "Object", "String",
                  "BigDecimal", "Number"}
_WRAPPERS = {"valueOf", "BigDecimal", "BigInteger", "parseLong", "parseInt", "parseDouble", "String"}
_COLLECTORS = {"of", "ofEntries", "entry", "asList", "copyOf", "singleton", "singletonList", "singletonMap"}
_COLLECTIONS = {"List", "Set", "Map", "SortedSet", "EnumSet", "Arrays", "Collections", "Entry", "Stream", "IntStream", "LongStream",
                "DoubleStream", "ImmutableList", "ImmutableSet", "ImmutableMap"}
_TEXT_MATCH = {"matches", "startsWith", "endsWith", "contains", "indexOf", "compile", "compareToIgnoreCase"}
_COMPARE = {"compareTo", "compare", "compareToIgnoreCase"}
_FOLD = {"+": lambda a, b: a + b, "-": lambda a, b: a - b, "*": lambda a, b: a * b}
_FLIP = {"<": ">", ">": "<", "<=": ">=", ">=": "<="}
_NOT = {"<": ">=", ">": "<=", "<=": ">", ">=": "<"}
_BEFORE = {"", "(", ",", "=", "==", "!=", "<", ">", "<=", ">=", "&&", "||", "?", ":", "{", "[", "return", "case"}
_AFTER = {"", ")", ",", ";", "==", "!=", "<", ">", "<=", ">=", "&&", "||", "?", ":", "}", "]"}


@dataclass(frozen=True)
class _T:
    tok: Tok
    line: int
    code: str
    changed: bool


def _java_lines(text: str) -> list[str]:
    """One line of the diff as Java reads it: \\uXXXX first (also inside comments), then CR and LF end a line."""
    text = re.sub(r"(?<!\\)((?:\\\\)*)\\u+([0-9a-fA-F]{4})", lambda m: m.group(1) + chr(int(m.group(2), 16)), text)
    return re.split(r"\r\n|\r|\n", text)


def _comment_lines(hunk: list[tuple[bool, int, str]]) -> int:
    """How many lines at the start of a hunk are the inside of a comment that began above it: lines starting with "*",
    up to the one that closes the comment, or the whole hunk. A single "* 1 == 2)" further down is code."""
    for i, (_, _, text) in enumerate(hunk):
        if not text.lstrip().startswith("*"):
            return 0
        if "*/" in text:
            return i + 1
    return len(hunk)


def _stream(entries: list) -> list[list[_T]]:
    """One token list per hunk, comments removed, each token with its line and whether the change wrote it."""
    hunks: list[list[tuple[bool, int, str]]] = []
    for entry in entries:
        if entry is None:
            hunks.append([])
        else:
            hunks[-1].append(entry)
    out: list[list[_T]] = []
    for hunk in hunks:
        out.append([])
        state = "comment" if _comment_lines(hunk) else None
        for changed, line, text in hunk:
            for part in _java_lines(text):
                tokens, state = overfit._tokenize(part, state)
                out[-1] += [_T(t, line, text.strip()[:200], changed) for t in tokens]
    return out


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
            if text(i) in _FOLD and literal(i - 1) and literal(i + 1) and text(i - 2) in _BEFORE and text(i + 2) in _AFTER:
                a, b = out[i - 1].tok, out[i + 1].tok
                if isinstance(a.value, Decimal) and isinstance(b.value, Decimal):
                    value = _FOLD[text(i)](a.value, b.value)
                    out[i - 1:i + 2] = [_T(Tok("num", str(value), value), out[i].line, out[i].code,
                                           any(t.changed for t in out[i - 1:i + 2]))]
                    again = True
                    break
    return out


def _range_hits(tokens: list[_T]) -> list[tuple[int, Lit]]:
    """NAME REL n && NAME REL m that leaves exactly one whole number, or NAME REL n || NAME REL m that leaves one out."""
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
        if t.tok.text not in ("&&", "||") or i < 3:
            continue
        left, right = relation(i - 3), relation(i + 1)
        if not left or not right or left[0] != right[0]:
            continue
        if t.tok.text == "||":                                         # what is left out: not (a or b)
            left, right = ((name, _NOT[op], value) for name, op, value in (left, right))
        low = high = None
        for _, op, value in (left, right):
            if op in (">", ">="):
                low = value + 1 if op == ">" else value
            else:
                high = value - 1 if op == "<" else value
        if low is not None and low == high and low == low.to_integral_value():
            hits.append((i, Lit("number", str(Decimal(low)), low)))
    return hits


def _close(tokens: list[Tok], start: int) -> int:
    """The index of the bracket that closes the one at start (or the last token)."""
    depth = 0
    for k in range(start, len(tokens)):
        depth += {"(": 1, "{": 1, "[": 1, ")": -1, "}": -1, "]": -1}.get(tokens[k].text, 0)
        if not depth:
            return k
    return len(tokens) - 1


def _elements(tokens: list[Tok], first: int, start: int, stop: str, kind: str) -> list[tuple[int, int, str, Lit]]:
    """A spot for every argument or element from start up to the closing bracket that is one literal."""
    end = _close(tokens, start - 1)
    return [(first, end, kind, lit) for lit in map(overfit._single_literal,
                                                   overfit._split_args(tokens, start, frozenset({stop}))) if lit]


def _pieces(kind: str, lit: Lit) -> list[Lit]:
    """The words and numbers inside a text that is searched or used as a pattern, without classes and repetitions."""
    text = re.sub(r"\[[^\]]*\]|\{[^}]*\}", " ", str(lit.value)) if kind in ("matches", "compile") else str(lit.value)
    return [lit, *(Lit("string", lit.text, piece) for piece in re.split(r"[^\w.]+", text) if piece.strip("."))]


def _call_hits(tokens: list[Tok], i: int) -> list[tuple[int, int, str, Lit]]:
    """tokens[i] is the name of a call: a new collection, an entry put into one, or a text match."""
    name, owner = tokens[i].text, tokens[i - 2].text if i >= 2 and tokens[i - 1].text == "." else None
    end = _close(tokens, i + 1)
    if name in _COLLECTORS and (owner is None or owner in _COLLECTIONS):
        return _elements(tokens, i, i + 2, ")", "collection")
    if name == "put" or (name == "add" and i >= 3 and tokens[i - 3].text in (";", "{", "}")       # a statement: not the
                         and tokens[end + 1:end + 2] and tokens[end + 1].text == ";"):            # add of a BigDecimal
        return _elements(tokens, i, i + 2, ")", "collection")
    if name in _TEXT_MATCH:
        spots = [s for s in _elements(tokens, i, i + 2, ")", name) if s[3].kind == "string"]
        if i >= 2 and tokens[i - 1].text == "." and tokens[i - 2].kind == "str" and tokens[i - 2].value is not None:
            spots.append((i - 2, end, name, Lit("string", tokens[i - 2].text, tokens[i - 2].value)))
        return [(a, b, kind, piece) for a, b, kind, lit in spots for piece in _pieces(name, lit)]
    return []


def _zero_hits(tokens: list[Tok], i: int) -> list[tuple[int, int, str, Lit]]:
    """tokens[i] is == or !=: does one side ask whether the difference to a literal is 0?"""
    def zero(k: int) -> bool:
        return 0 <= k < len(tokens) and tokens[k].kind == "num" and tokens[k].value == 0

    if zero(i + 1):
        first, last = 0, i - 1
        depth = 0
        for k in range(i - 1, -1, -1):                                 # back to where this side of the test begins
            depth += {")": 1, "]": 1, "(": -1, "[": -1}.get(tokens[k].text, 0)
            if depth < 0 or (not depth and tokens[k].text in ("&&", "||", "=", ";", "{", "}", "?", ":", ",", "return")):
                first = k + 1
                break
    elif zero(i - 1):
        first, last = i + 1, len(tokens) - 1
        depth = 0
        for k in range(i + 1, len(tokens)):
            depth += {"(": 1, "[": 1, ")": -1, "]": -1}.get(tokens[k].text, 0)
            if depth < 0 or (not depth and tokens[k].text in ("&&", "||", ";", "{", "}", "?", ":", ",")):
                last = k - 1
                break
    else:
        return []
    side = tokens[first:last + 1]
    found: list[tuple[int, int, str, Lit]] = []
    for k, t in enumerate(side):
        if t.text in ("-", "^") and not (t.text == "-" and overfit._unary_minus(side, k)):
            found += [(first, max(i, last), "difference", lit) for lit in
                      (overfit._literal(side[n]) for n in (k - 1, k + 1) if 0 <= n < len(side) and overfit._is_lit(side[n])) if lit]
        elif t.text in _COMPARE and side[k + 1:k + 2] and side[k + 1].text == "(":
            args = overfit._split_args(side, k + 2, frozenset({")"}))
            if k >= 2 and side[k - 1].text == ".":
                args.append([side[k - 2]])
            found += [(first, max(i, last), t.text, lit) for lit in map(overfit._single_literal, args) if lit]
    return found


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
                spots += _zero_hits(plain, i)
            elif t.kind == "ident" and (t.text in overfit.EQ_METHODS or t.text == "case"):
                end = next((k for k in range(i, len(plain)) if plain[k].text in (";", "{", ":", "->")), len(plain))
                line_like = plain[max(0, i - 2):end + 1]
                for kind, lit in overfit.equality_literals(line_like):
                    if kind == t.text:
                        spots.append((max(0, i - 2), min(end, len(plain) - 1), kind, lit))
            elif t.kind == "ident" and plain[i + 1:i + 2] and plain[i + 1].text == "(":
                spots += _call_hits(plain, i)
            elif t.text == "{" and i and plain[i - 1].text in ("]", "="):                             # new long[] {2L, 7L}
                spots += _elements(plain, i, i + 1, "}", "array")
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
        files = overfit.parse_diff(diff, strict=True)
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
