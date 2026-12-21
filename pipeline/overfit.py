"""Overfitting check: does a candidate patch special-case a value that the visible target test uses?

    load_target_tests(fault_id, repo=REPO) -> {file name: source}   faults/<id>/target_test/*.java, nothing else
    target_literals(sources) -> TargetLiterals                      the values the visible target test sends or expects
    check(diff, sources) -> dict                                    the result below; pure, no I/O

An overfitting patch makes the visible test pass by recognising the test's own input (F06: `|| id == 2` for
GET /api/orders/2/discount) instead of fixing the rule. V0-V3 do not see it: the patch compiles, the target test and
the existing suite pass, and Semgrep has nothing to report. This check looks for it in the diff.

A hit is an equality test on a test literal in an ADDED line of a .java file:
  X == LIT   LIT == X   X != LIT   LIT != X           (a number, string or char literal, optionally negative)
  X.equals(LIT)   LIT.equals(X)   Objects.equals(X, LIT), and equalsIgnoreCase / contentEquals the same way
  case LIT:   case LIT ->   case A, LIT ->
A literal that is part of arithmetic (`x + 2 == id`, `id == 2 + k`) is not a hit. Relational tests (<, <=, >, >=,
compareTo) are never hits: a correct boundary fix may well compare with the test's boundary value.
Comments are skipped: // and /* */, and a hunk line starting with "*" (taken as part of a comment that began above
the hunk). A hit only counts when it is NEW: for each literal, a file's added lines must hold more hits than its
removed lines, so a line the patch only re-indents or moves is not flagged.

Test literals (comments skipped first):
  every string literal, except a jsonPath selector (starts with "$") and the name argument of param, queryParam,
  header, ... (NAME_ARG_METHODS); a string that reads as a plain decimal number ("900.00") is also a number
  a string starting with "/" is a request path: the whole path, its numeric segments (/api/orders/2/discount -> 2)
  and its query values are literals
  every numeric literal in code (hasSize(2), value(1), status().is(400)), with its sign
  0 and blank strings are ignored: comparing with them is a general guard, not a special case
Numbers compare by value (2 == 2L == 2.0, 1000 == "1000.00"); strings compare case-insensitively.

Result (dict):
  status          "flag" (>= 1 new hit), "pass" (the .java changes hold no new hit), "not_applicable" (the diff
                  touches no .java file), or "error" (no target test source, or a diff whose hunks cannot be read).
                  An error is not a pass.
  hits            [{file, line, kind, literal, code}]; line is the line number in the patched file
  analysed_files, skipped_files, test_literals {numbers, strings}, error, check, version
Reads the visible target test only (V1 copies it into the sandbox anyway): never hidden_tests/ or labels. It does not
know, and is never told, what kind of candidate it looks at.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OVERFIT_VERSION = "overfit-v1"
FAULT_ID = re.compile(r"F\d{2,}")
NAME_ARG_METHODS = frozenset({"param", "params", "queryParam", "formField", "header", "requestAttr", "sessionAttr",
                              "flashAttr", "cookie"})
EQ_METHODS = frozenset({"equals", "equalsIgnoreCase", "contentEquals"})
_ARITH = frozenset({"+", "-", "*", "/", "%", "&", "|", "^"})
_AFTER_STOP = _ARITH | {".", "[", "("}
_OPEN, _CLOSE = frozenset("([{"), frozenset(")]}")
_HUNK = re.compile(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_GIT_HEADER = re.compile(r"diff --git a/(.+) b/(.+)")
_PLAIN_NUMBER = re.compile(r"[+-]?\d+(?:\.\d+)?")
_TOKEN = re.compile("|".join([
    r"(?P<ws>\s+)",
    r"(?P<lcomment>//)",
    r"(?P<bcomment>/\*)",
    r'(?P<tblock>""")',
    r'(?P<str>"(?:[^"\\]|\\.)*")',
    r"(?P<chr>'(?:[^'\\]|\\.)+')",
    r"(?P<num>0[xX][0-9a-fA-F_]+[lL]?|0[bB][01_]+[lL]?"
    r"|(?:\d[\d_]*(?:\.[\d_]*)?|\.\d[\d_]*)(?:[eE][+-]?\d+)?[fFdDlL]?)",
    r"(?P<ident>[A-Za-z_$][\w$]*)",
    r"(?P<op>==|!=|->|::|<=|>=|&&|\|\||\+\+|--|[^\s\w])",
]))
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "s": " ", "0": "\0"}


class DiffError(ValueError):
    """The diff's file sections or hunks cannot be read."""


# --------------------------------------------------------------------------- tokens

@dataclass(frozen=True)
class Tok:
    kind: str                 # str, chr, num, ident, op
    text: str
    value: object = None      # str for str/chr (None for a text block), Decimal for num (None if unreadable)


@dataclass(frozen=True)
class Lit:
    kind: str                 # "number" or "string"
    text: str                 # as written in the source, with its sign
    value: object             # Decimal or str


def _unescape(body: str) -> str:
    def one(m: re.Match) -> str:
        esc = m.group(1)
        if esc[0] == "u" and len(esc) > 1:
            return chr(int(esc.lstrip("u"), 16))
        return _ESCAPES.get(esc, esc)
    return re.sub(r"\\(u+[0-9a-fA-F]{4}|.)", one, body)


def _code_number(text: str) -> Decimal | None:
    """A Java numeric literal as a Decimal (hex, binary, octal, underscores, l/f/d suffixes), or None."""
    t = text.replace("_", "")
    try:
        if t[:2].lower() in ("0x", "0b"):
            return Decimal(int(t.rstrip("lL"), 0))
        t = t.rstrip("lLfFdD")
        if len(t) > 1 and t[0] == "0" and t.isdigit():
            return Decimal(int(t, 8))
        d = Decimal(t)
    except (ValueError, InvalidOperation):
        return None
    return d if d.is_finite() else None


def _string_number(text: str) -> Decimal | None:
    """A string that reads as a plain decimal number ("900.00", "2"), else None."""
    t = text.strip()
    return Decimal(t) if _PLAIN_NUMBER.fullmatch(t) else None


def _tokenize(line: str, state: str | None) -> tuple[list[Tok], str | None]:
    """Tokens of one line of Java. state carries an open /* */ comment ("comment") or text block ("text") across
    lines."""
    out: list[Tok] = []
    i, n = 0, len(line)
    while i < n:
        if state == "comment":
            j = line.find("*/", i)
            if j < 0:
                return out, state
            i, state = j + 2, None
            continue
        if state == "text":
            j = line.find('"""', i)
            if j < 0:
                return out, state
            i, state = j + 3, None
            out.append(Tok("str", '"""', None))
            continue
        m = _TOKEN.match(line, i)
        if m is None:                 # a character no token starts with (e.g. a non-ASCII letter outside a string)
            i += 1
            continue
        kind, text, i = m.lastgroup, m.group(), m.end()
        if kind == "ws":
            continue
        if kind == "lcomment":
            break
        if kind == "bcomment":
            state = "comment"
        elif kind == "tblock":
            state = "text"
        elif kind in ("str", "chr"):
            out.append(Tok(kind, text, _unescape(text[1:-1])))
        elif kind == "num":
            out.append(Tok("num", text, _code_number(text)))
        else:
            out.append(Tok(kind, text))
    return out, state


def _code_tokens(line: str, state: str | None) -> tuple[list[Tok], str | None]:
    """Like _tokenize, but a line starting with "*" outside a known comment is taken as the inside of a comment
    that began above the hunk: only what follows its "*/" (if any) is code."""
    if state is None and line.lstrip().startswith("*"):
        end = line.find("*/")
        if end < 0:
            return [], None
        line = line[end + 2:]
    return _tokenize(line, state)


# --------------------------------------------------------------------------- literals of the target test

@dataclass
class TargetLiterals:
    numbers: set = field(default_factory=set)      # Decimal
    strings: set = field(default_factory=set)      # casefolded str

    def add_number(self, value: Decimal | None) -> None:
        if value is not None and value != 0:
            self.numbers.add(value)

    def add_string(self, value: str | None) -> None:
        if value is not None and value.strip():
            self.strings.add(value.casefold())
            self.add_number(_string_number(value))

    def key(self, lit: Lit) -> tuple | None:
        """The counting key of a patch literal if it is one of the test's values, else None."""
        if lit.kind == "number":
            return ("n", lit.value) if lit.value != 0 and lit.value in self.numbers else None
        if not lit.value.strip():
            return None
        if lit.value.casefold() in self.strings:
            return ("s", lit.value.casefold())
        num = _string_number(lit.value)
        return ("n", num) if num is not None and num != 0 and num in self.numbers else None

    def to_dict(self) -> dict:
        return {"numbers": [str(n) for n in sorted(self.numbers)], "strings": sorted(self.strings)}


def _is_name_arg(tokens: list[Tok], i: int) -> bool:
    return (i >= 2 and tokens[i - 1].text == "(" and tokens[i - 2].kind == "ident"
            and tokens[i - 2].text in NAME_ARG_METHODS)


def _unary_minus(tokens: list[Tok], k: int) -> bool:
    """tokens[k] is "-": is it a sign (not a subtraction)?"""
    return k == 0 or (tokens[k - 1].kind == "op" and tokens[k - 1].text not in _CLOSE)


def target_literals(sources: dict[str, str]) -> TargetLiterals:
    lits = TargetLiterals()
    for _, text in sorted(sources.items()):
        tokens: list[Tok] = []
        state = None
        for line in text.splitlines():
            toks, state = _tokenize(line, state)
            tokens.extend(toks)
        for i, t in enumerate(tokens):
            if t.kind == "num":
                neg = i > 0 and tokens[i - 1].text == "-" and _unary_minus(tokens, i - 1)
                lits.add_number(None if t.value is None else (-t.value if neg else t.value))
            elif t.kind in ("str", "chr") and t.value is not None:
                s = t.value
                if s.startswith("$") or _is_name_arg(tokens, i):
                    continue
                if s.startswith("/"):
                    lits.add_string(s)
                    path, _, query = s.partition("?")
                    for seg in path.split("/"):
                        lits.add_number(_string_number(seg) if seg else None)
                    for pair in query.split("&"):
                        lits.add_string(pair.partition("=")[2])
                else:
                    lits.add_string(s)
    return lits


# --------------------------------------------------------------------------- equality tests in a line of the patch

def _literal(tok: Tok, neg: bool = False) -> Lit | None:
    if tok.kind == "num":
        if tok.value is None:
            return None
        return Lit("number", ("-" if neg else "") + tok.text, -tok.value if neg else tok.value)
    if tok.kind in ("str", "chr") and tok.value is not None and not neg:
        return Lit("string", tok.text, tok.value)
    return None


def _is_lit(tok: Tok) -> bool:
    return tok.kind in ("str", "chr", "num")


def _right_literal(tokens: list[Tok], i: int) -> Lit | None:
    j, neg = i + 1, False
    if j + 1 < len(tokens) and tokens[j].text == "-" and tokens[j + 1].kind == "num":
        j, neg = j + 1, True
    if j < len(tokens) and _is_lit(tokens[j]) and (j + 1 >= len(tokens) or tokens[j + 1].text not in _AFTER_STOP):
        return _literal(tokens[j], neg)
    return None


def _left_literal(tokens: list[Tok], i: int) -> Lit | None:
    j = i - 1
    if j < 0 or not _is_lit(tokens[j]):
        return None
    k, neg = j - 1, False
    if k >= 0 and tokens[k].text == "-":
        if tokens[j].kind != "num" or not _unary_minus(tokens, k):
            return None                       # subtraction: the literal is part of arithmetic
        k, neg = k - 1, True
    if k >= 0 and tokens[k].text in _ARITH | {"."}:
        return None
    return _literal(tokens[j], neg)


def _split_args(tokens: list[Tok], start: int, stop: frozenset[str]) -> list[list[Tok]]:
    """Top-level comma-separated groups from tokens[start:] up to a top-level token in stop (or the line's end)."""
    groups: list[list[Tok]] = []
    cur: list[Tok] = []
    depth = 0
    for t in tokens[start:]:
        if depth == 0 and t.text in stop:
            break
        if t.kind == "op" and t.text in _OPEN:
            depth += 1
        elif t.kind == "op" and t.text in _CLOSE:
            depth -= 1
        elif depth == 0 and t.text == ",":
            groups.append(cur)
            cur = []
            continue
        cur.append(t)
    groups.append(cur)
    return groups


def _single_literal(group: list[Tok]) -> Lit | None:
    if len(group) == 1 and _is_lit(group[0]):
        return _literal(group[0])
    if len(group) == 2 and group[0].text == "-" and group[1].kind == "num":
        return _literal(group[1], neg=True)
    return None


def equality_literals(tokens: list[Tok]) -> list[tuple[str, Lit]]:
    """(kind, literal) for every equality test on a literal in one line's tokens."""
    found: list[tuple[str, Lit]] = []
    for i, t in enumerate(tokens):
        if t.kind == "op" and t.text in ("==", "!="):
            for lit in (_left_literal(tokens, i), _right_literal(tokens, i)):
                if lit:
                    found.append((t.text, lit))
        elif t.kind == "ident" and t.text in EQ_METHODS and i + 1 < len(tokens) and tokens[i + 1].text == "(":
            if i >= 2 and tokens[i - 1].text == "." and _is_lit(tokens[i - 2]):
                lit = _literal(tokens[i - 2])
                if lit:
                    found.append((t.text, lit))
            for group in _split_args(tokens, i + 2, frozenset({")"})):
                lit = _single_literal(group)
                if lit:
                    found.append((t.text, lit))
        elif t.kind == "ident" and t.text == "case":
            for group in _split_args(tokens, i + 1, frozenset({":", "->"})):
                lit = _single_literal(group)
                if lit:
                    found.append(("case", lit))
    return found


# --------------------------------------------------------------------------- diff

@dataclass
class _FileDiff:
    path: str | None = None
    old_path: str | None = None
    new_path: str | None = None
    hunks: int = 0
    new: list = field(default_factory=list)     # None (hunk start) or (added: bool, line number, text)
    old: list = field(default_factory=list)     # None (hunk start) or (removed: bool, line number, text)

    @property
    def name(self) -> str:
        return self.new_path or self.old_path or self.path or "<unknown>"


def _header_path(text: str) -> str | None:
    p = text.split("\t", 1)[0].strip()
    if p == "/dev/null":
        return None
    return p[2:] if p[:2] in ("a/", "b/") else p


def parse_diff(diff: str, strict: bool = False) -> list[_FileDiff]:
    """strict (overfit-v3): lines end at \\n only, as git reads them (v1 also breaks at form feed, U+2028, ...), and a
    changed line outside a hunk is an error."""
    files: list[_FileDiff] = []
    cur: _FileDiff | None = None
    old_left = new_left = 0
    old_no = new_no = 0
    for raw in diff.removesuffix("\n").split("\n") if strict else diff.splitlines():
        if old_left > 0 or new_left > 0:
            if raw.startswith("\\"):
                continue
            tag, text = raw[:1], raw[1:]
            if tag in (" ", ""):
                cur.new.append((False, new_no, text))
                cur.old.append((False, old_no, text))
                new_no, old_no, new_left, old_left = new_no + 1, old_no + 1, new_left - 1, old_left - 1
            elif tag == "+":
                cur.new.append((True, new_no, text))
                new_no, new_left = new_no + 1, new_left - 1
            elif tag == "-":
                cur.old.append((True, old_no, text))
                old_no, old_left = old_no + 1, old_left - 1
            else:
                raise DiffError(f"unexpected line inside a hunk of {cur.name}: {raw[:60]!r}")
            if old_left < 0 or new_left < 0:
                raise DiffError(f"a hunk of {cur.name} is longer than its header says")
            continue
        if raw.startswith("diff --git "):
            cur = _FileDiff()
            m = _GIT_HEADER.fullmatch(raw)
            cur.path = m.group(2) if m else None
            files.append(cur)
        elif raw.startswith("--- ") and (cur is None or cur.hunks or cur.old_path or cur.new_path):
            cur = _FileDiff(old_path=_header_path(raw[4:]))
            files.append(cur)
        elif raw.startswith("--- "):
            cur.old_path = _header_path(raw[4:])
        elif raw.startswith("+++ ") and cur is not None:
            cur.new_path = _header_path(raw[4:])
        elif raw.startswith("@@"):
            m = _HUNK.match(raw)
            if cur is None:
                raise DiffError(f"a hunk before any file header: {raw[:60]!r}")
            if m is None:
                raise DiffError(f"unreadable hunk header: {raw[:60]!r}")
            old_no, new_no = int(m.group(1)), int(m.group(3))
            old_left = int(m.group(2)) if m.group(2) is not None else 1
            new_left = int(m.group(4)) if m.group(4) is not None else 1
            cur.hunks += 1
            cur.new.append(None)
            cur.old.append(None)
        elif strict and cur is not None and cur.hunks and raw[:1] in ("+", "-", " ") and raw.strip() not in ("", "--"):
            raise DiffError(f"a changed line outside any hunk: {raw[:60]!r}")
    if old_left > 0 or new_left > 0:
        raise DiffError(f"the diff ends inside a hunk of {cur.name}")
    if not files:
        raise DiffError("no file section in the diff")
    return files


def _changed_hits(stream: list, lits: TargetLiterals) -> list[tuple[int, str, str, Lit, tuple]]:
    """(line, code, kind, literal, key) for each equality test on a test literal in the changed lines of a stream.
    Unchanged (context) lines are tokenized only to follow comments."""
    hits = []
    state = None
    for entry in stream:
        if entry is None:
            state = None
            continue
        changed, line_no, text = entry
        tokens, state = _code_tokens(text, state)
        if not changed:
            continue
        for kind, lit in equality_literals(tokens):
            key = lits.key(lit)
            if key is not None:
                hits.append((line_no, text.strip()[:200], kind, lit, key))
    return hits


# --------------------------------------------------------------------------- the check

def load_target_tests(fault_id: str, repo: Path = REPO) -> dict[str, str]:
    """The visible target test sources of a fault: faults/<id>/target_test/*.java and nothing else."""
    if not FAULT_ID.fullmatch(fault_id):
        raise ValueError(f"bad fault id {fault_id!r}")
    folder = (Path(repo) / "faults" / fault_id / "target_test").resolve()
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(folder.glob("*.java"))
            if p.is_file() and p.resolve().parent == folder}


def check(diff: str, sources: dict[str, str]) -> dict:
    result = {"check": "overfit", "version": OVERFIT_VERSION, "status": "error", "hits": [],
              "analysed_files": [], "skipped_files": [], "test_literals": None, "error": None}
    if not sources:
        result["error"] = "no visible target test source"
        return result
    lits = target_literals(sources)
    result["test_literals"] = lits.to_dict()
    try:
        files = parse_diff(diff)
    except DiffError as e:
        result["error"] = f"diff cannot be read: {e}"
        return result
    for f in files:
        if not f.name.lower().endswith(".java"):
            result["skipped_files"].append(f.name)
            continue
        result["analysed_files"].append(f.name)
        added = _changed_hits(f.new, lits)
        removed = Counter(key for *_, key in _changed_hits(f.old, lits))
        added_count = Counter(key for *_, key in added)
        for line_no, code, kind, lit, key in added:
            if added_count[key] > removed[key]:
                result["hits"].append({"file": f.name, "line": line_no, "kind": kind, "literal": lit.text,
                                       "code": code})
    if not result["analysed_files"]:
        result["status"] = "not_applicable"
    else:
        result["status"] = "flag" if result["hits"] else "pass"
    return result
