"""Rule-based decision: risk tier + REJECT / ESCALATE / AUTO_APPLY. Pure functions, no I/O.

    decide(gates, diagnosis, patch_meta, config, *, source_files=None) -> Decision

Inputs, and only these:
  gates         gates.json from sandbox.run_gates (the whole file or just its "gates" section); the overfitting
                check is its top-level "overfit" entry, so given only the "gates" section it counts as not run
  diagnosis     Diagnosis or dict: provider_mode, causes (rank 1 = diagnosed file), optional samples_disagree,
                optional oracle_localisation
  patch_meta    {"files_touched": [...], "diff_lines": n}, from patch_meta(diff)
  config        parsed config/decision.yaml (max_diff_lines, sensitive_paths, allowed_patch_roots)
  source_files  optional set of repo paths of the known production source files (the orchestrator passes the
                deployed build's src/main files); None = not checked
Rules (AGENTS.md):
  REJECT     (high)    V0, V1 or V2 not "pass"; or V3 not run / errored / timed out; or a new high-severity
                       finding (ERROR/HIGH/CRITICAL, and any severity that is missing or unknown)
  ESCALATE   (medium)  V0-V3 pass, but: the overfitting check failed, i.e. the patch special-cases a value of the
                       visible target test, or it did not pass for another reason (not run, missing from an older
                       gates.json, error, timeout: an unexecuted check is not a pass); a new lower-severity finding
                       (WARNING/INFO/MEDIUM/LOW), diff_lines > max_diff_lines or unknown (binary), a diagnosed file
                       outside allowed_patch_roots or not a known production source file, a touched file other than
                       the diagnosed file, a touched sensitive path, or diagnosis samples disagree (only considered
                       for live/replay diagnoses)
  AUTO_APPLY (low)     otherwise
The overfitting check is not a gate (the gate id V4 is reserved by contracts/v1) and never rejects: an equality
test on a test value may be a legitimate rule, so a human decides. Only its result (status, and hits on
visible-test literals) is read; the check never sees candidate kinds or hidden tests.
Paths are normalised (backslashes, leading ./ and /) before every comparison. sensitive_paths entries are
case-insensitive: "dir/" matches a directory component, a bare name is a glob on the file name, anything else a
path suffix. A diagnosis that used oracle localisation gets an informational reason; the outcome is unchanged.
The decision never depends on what a candidate is meant to be: no candidate kinds, labels, hidden tests or
candidate file names are read here. Only the fields named above are looked at.

decide-v1 -> decide-v2 (P01): path normalisation, allowed_patch_roots and source_files checks on the diagnosed
file, case-insensitive glob sensitive paths, unknown severity = high, binary diffs, the oracle-localisation note,
and a patch_meta that counts only lines inside hunks and lists every header name (git's whole header table,
including the legacy 'rename old'/'rename new' lines and ---/+++ lines anywhere in a git header).
patch_meta of a binary patch has diff_lines None plus "binary": True; record.EVIDENCE_SCHEMA (another package)
still requires an integer there (hand-off, see tests/test_decide.py::test_binary_candidate_evidence_row_contract).

decide-v2 -> decide-v3 (2026-12-17): the overfitting check (gates-v4 "overfit" entry, overfit-v1). AUTO_APPLY now
also needs it to pass; its fail, or a result that is not "pass" or is missing, escalates. Gate results without it
(gates-v3 and older, and the generic target path in targets.py, whose operator-staged releases already escalate for
lack of a diagnosis) can therefore no longer be auto-applied.
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import re
from dataclasses import asdict, dataclass

POLICY = "decide-v3"
DEFAULT_ALLOWED_PATCH_ROOTS = ("app/src/main/",)
HIGH_SEVERITIES = {"ERROR", "HIGH", "CRITICAL"}
LOW_SEVERITIES = {"WARNING", "INFO", "MEDIUM", "LOW"}
ORACLE_NOTE = "diagnosis used oracle localisation (benchmark-only; not a real diagnosis)"
GATE_NAMES = {
    "V0": "V0 (patch applies and compiles)",
    "V1": "V1 (target test)",
    "V2": "V2 (existing test suite)",
    "V3": "V3 (security scan)",
}
OVERFIT_NAME = "overfitting check"
MAX_LISTED_HITS = 5
STATUS_PHRASES = {
    "fail": "failed",
    "error": "hit a tool error, which is not a pass",
    "timeout": "timed out, which is not a pass",
    "not_run": "was not run, which is not a pass",
}


@dataclass(frozen=True)
class Decision:
    tier: str
    decision: str
    reasons: tuple[str, ...]
    policy_version: str

    def to_dict(self) -> dict:
        d = asdict(self)
        d["reasons"] = list(self.reasons)
        return d


# --------------------------------------------------------------------------- paths and severities

def normalise_path(path) -> str | None:
    """Repo-relative spelling for comparisons: '/' separators, no leading './' or '/', no empty or '.' parts.
    '..' is kept (so it can be refused, never silently resolved). None stays None."""
    if path is None:
        return None
    parts = str(path).strip().replace("\\", "/").split("/")
    return "/".join(p for p in parts if p not in ("", "."))


def allowed_roots(config: dict) -> list[str]:
    roots = config.get("allowed_patch_roots") or list(DEFAULT_ALLOWED_PATCH_ROOTS)
    return [_root(r) for r in roots]


def _root(root) -> str:
    """One allowed_patch_roots entry as a '/'-terminated prefix. A null entry raises TypeError, as None + '/' did."""
    path = normalise_path(root)
    if path is None:
        raise TypeError("an allowed_patch_roots entry is null")
    return path + "/"


def under_roots(path: str | None, roots: list[str]) -> bool:
    """path (normalised) lies under one of roots, with no '..' and no dot-file/dot-directory component."""
    if not path:
        return False
    if any(p == ".." or p.startswith(".") for p in path.split("/")):
        return False
    return any(path.startswith(r) for r in roots)


def is_high_severity(severity) -> bool:
    """High = ERROR/HIGH/CRITICAL or anything that is not a known lower severity (missing, empty, unknown)."""
    s = str(severity or "").strip().upper()
    return s in HIGH_SEVERITIES or s not in LOW_SEVERITIES


# --------------------------------------------------------------------------- diff parsing (as `git apply` reads it)

HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_C_ESCAPES = {"a": 7, "b": 8, "t": 9, "n": 10, "v": 11, "f": 12, "r": 13, '"': 34, "\\": 92}
_HUNK_CHARS = ("", " ", "+", "-", "\\")


def _unquote(s: str) -> tuple[str | None, str]:
    """Decode a C-quoted name at the start of s (git quotes unusual names). Returns (name, rest) or (None, s)."""
    out = bytearray()
    i = 1
    while i < len(s):
        ch = s[i]
        if ch == '"':
            return out.decode("utf-8", "replace"), s[i + 1:]
        if ch == "\\":
            nxt = s[i + 1:i + 2]
            if nxt in _C_ESCAPES:
                out.append(_C_ESCAPES[nxt])
                i += 2
                continue
            if re.fullmatch(r"[0-7]{3}", s[i + 1:i + 4]):
                out.append(int(s[i + 1:i + 4], 8) & 0xFF)
                i += 4
                continue
            return None, s
        out += ch.encode("utf-8")
        i += 1
    return None, s


def strip_component(name: str | None) -> str | None:
    """git apply's default -p1: drop the first path component ('a/x' -> 'x'). None if there is none to drop."""
    if name is None or "/" not in name:
        return None
    return name.split("/", 1)[1]


def _header_name(rest: str) -> tuple[str | None, bool]:
    """File name of a '--- ' / '+++ ' line (text after the marker). Returns (name, parsed); /dev/null is kept."""
    rest = rest.rstrip("\r")
    if rest.startswith('"'):
        name, _ = _unquote(rest)
        return name, bool(name)
    name = rest.split("\t", 1)[0]
    return name, name != ""


def _git_names(rest: str) -> tuple[str, str] | None:
    """The two names of a 'diff --git <a> <b>' line, or None when they cannot be told apart."""
    rest = rest.rstrip("\r")
    if rest.startswith('"'):
        a, tail = _unquote(rest)
        if a is None or not tail.startswith(" "):
            return None
        tail = tail[1:]
        if tail.startswith('"'):
            b, end = _unquote(tail)
            return (a, b) if b is not None and not end.strip() else None
        return (a, tail) if tail else None
    if ' "' in rest:
        a, tail = rest.split(' "', 1)
        b, end = _unquote('"' + tail)
        return (a, b) if b is not None and not end.strip() else None
    spaces = [i for i, ch in enumerate(rest) if ch == " "]
    if len(spaces) == 1:
        return rest[:spaces[0]], rest[spaces[0] + 1:]
    for i in spaces:                       # like git: the names are equal once the a/ b/ prefixes are dropped
        a, b = rest[:i], rest[i + 1:]
        if strip_component(a) is not None and strip_component(a) == strip_component(b):
            return a, b
    return None


def _section(git_line: str | None = None) -> dict:
    return {"git_line": git_line, "git": None, "old": None, "new": None, "has_header": False, "hunks": 0,
            "changed_hunks": 0, "added": 0, "removed": 0, "binary": False, "new_file_mode": None,
            "deleted_file_mode": None, "old_mode": None, "new_mode": None, "index_mode": None, "rename_from": None,
            "rename_to": None, "copy_from": None, "copy_to": None, "ops": [], "header_names": [],
            "unreadable_names": []}


# git apply's extended-header table (apply.c parse_git_diff_header), in git's matching order: (prefix, section key).
# "rename old"/"rename new" are git's older spelling of "rename from"/"rename to" and do exactly the same.
GIT_HEADER_OPS = (("--- ", "old"), ("+++ ", "new"), ("old mode ", "old_mode"), ("new mode ", "new_mode"),
                  ("deleted file mode ", "deleted_file_mode"), ("new file mode ", "new_file_mode"),
                  ("copy from ", "copy_from"), ("copy to ", "copy_to"), ("rename old ", "rename_from"),
                  ("rename new ", "rename_to"), ("rename from ", "rename_from"), ("rename to ", "rename_to"),
                  ("similarity index ", "similarity_index"), ("dissimilarity index ", "dissimilarity_index"),
                  ("index ", "index_mode"))


def _header_op(line: str) -> tuple[str, str] | None:
    """(prefix, key) of the git extended-header operation line starts with, or None."""
    for prefix, key in GIT_HEADER_OPS:
        if line.startswith(prefix):
            return prefix, key
    return None


def _is_binary_marker(line: str) -> bool:
    """git apply's binary markers (apply.c parse_chunk): 'GIT binary patch', 'Binary files ... differ' and
    'Files ... differ'."""
    return line == "GIT binary patch" or (line.startswith(("Binary files ", "Files ")) and line.endswith(" differ"))


def parse_diff(diff: str) -> dict:
    """Split a unified / git diff into per-file sections the way `git apply` reads it: a hunk is exactly as long
    as its @@ header says, so a removed '-- x' line ('--- x') or an added '++ y' line ('+++ y') stays content.
    After a 'diff --git' line, every line git's header table recognises (GIT_HEADER_OPS, including a lone '--- '
    or '+++ ' name line and the legacy 'rename old'/'rename new') belongs to that file's header, up to the first
    @@ or unrecognised line. Recognised header operations are also recorded when they appear outside a header
    (git ignores them there; recording them only makes the policy stricter); section["ops"] lists them all.
    Returns {"files": [section, ...], "problems": [str, ...]}; names are kept as written (a/ b/ prefixes,
    '/dev/null'). Other lines outside any hunk or header are ignored, as git ignores them. A hunk that runs past
    its counts is corrupt (git refuses it); its remaining +/-/context lines are still counted, as decide-v1 did.
    section["changed_hunks"] counts hunks whose old side differs from their new side (0 = a textual no-op)."""
    lines = diff.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    files: list[dict] = []
    problems: list[str] = []
    cur: dict | None = None
    old_left = new_left = 0
    in_hunk = loose = in_git_header = False
    old_side: list[str] = []
    new_side: list[str] = []

    def section() -> dict:
        """The current file section. record_op, close_hunk and hunk lines only run once one exists (a 'diff --git'
        line or an @@ line made it, and cur is never reset to None); a None would raise TypeError, as indexing None
        did."""
        if cur is None:
            raise TypeError("no current diff section")
        return cur

    def record_op(prefix: str, key: str, value: str, lineno: int) -> None:
        sec = section()
        sec["ops"].append(prefix.strip())
        if key in ("old", "new"):
            name, ok = _header_name(value)
            sec[key], sec["has_header"] = name, True
            sec["header_names"].append(name)
            if not ok:
                sec["unreadable_names"].append(value)
                problems.append(f"line {lineno}: cannot read the file name of a '{prefix.strip()}' header line")
        elif key == "index_mode":
            parts = value.split()
            sec[key] = parts[1] if len(parts) >= 2 else None
        else:
            sec[key] = (_unquote(value)[0] or value) if value.startswith('"') else value

    def close_hunk() -> None:
        nonlocal in_hunk, loose
        if old_side != new_side:
            section()["changed_hunks"] += 1
        old_side.clear()
        new_side.clear()
        in_hunk = loose = False

    i = 0
    while i < len(lines):
        raw = lines[i]
        line = raw.rstrip("\r")
        if in_hunk:
            c = raw[:1]
            if loose and (c not in _HUNK_CHARS or line.startswith("diff --git ") or (
                    line.startswith("--- ") and i + 1 < len(lines) and lines[i + 1].startswith("+++ "))):
                close_hunk()
                continue
            if not loose and c not in _HUNK_CHARS:
                problems.append(f"line {i + 1}: hunk ends before the line counts in its @@ header")
                close_hunk()
                continue
            if c in ("", " "):
                old_left, new_left = old_left - 1, new_left - 1
                old_side.append(raw[1:])
                new_side.append(raw[1:])
            elif c == "-":
                old_left -= 1
                section()["removed"] += 1
                old_side.append(raw[1:])
            elif c == "+":
                new_left -= 1
                section()["added"] += 1
                new_side.append(raw[1:])
            else:                                    # "\ No newline at end of file" belongs to the line before
                prev = lines[i - 1][:1]
                for side, kinds in ((old_side, ("", " ", "-")), (new_side, ("", " ", "+"))):
                    if prev in kinds:
                        side.append("\\")
            if not loose:
                if old_left < 0 or new_left < 0:
                    problems.append(f"line {i + 1}: hunk is longer than the line counts in its @@ header")
                    loose = True
                elif old_left == 0 and new_left == 0 and not (i + 1 < len(lines) and lines[i + 1][:1] == "\\"):
                    close_hunk()
            i += 1
            continue
        if line.startswith("diff --git "):
            cur = _section(line)
            cur["git"] = _git_names(line[len("diff --git "):])
            files.append(cur)
            in_git_header = True
            i += 1
            continue
        if in_git_header:
            op = None if line.startswith("@@ -") else _header_op(line)
            if op is not None:
                record_op(*op, line[len(op[0]):], i + 1)
                i += 1
                continue
            in_git_header = False                    # git: the header ends at @@ or at an unrecognised line
        if line.startswith("--- ") and i + 1 < len(lines) and lines[i + 1].startswith("+++ "):
            if cur is None or cur["hunks"] or cur["has_header"] or cur["binary"]:
                cur = _section()
                files.append(cur)
            (old, ok_old), (new, ok_new) = _header_name(line[4:]), _header_name(lines[i + 1][4:])
            cur["old"], cur["new"], cur["has_header"] = old, new, True
            cur["header_names"] += [old, new]
            cur["unreadable_names"] += [raw for raw, ok in ((line[4:], ok_old), (lines[i + 1][4:], ok_new)) if not ok]
            if not (ok_old and ok_new):
                problems.append(f"line {i + 1}: cannot read the file names of a ---/+++ header")
            i += 2
            continue
        elif line.startswith("@@"):
            if cur is None or (cur["git"] is None and not cur["has_header"]):
                problems.append(f"line {i + 1}: hunk without a file header")
                if cur is None or cur["git_line"] is None:
                    cur = _section()
                    files.append(cur)
            m = HUNK_RE.match(line)
            cur["hunks"] += 1
            if m:
                old_left = int(m.group(2)) if m.group(2) is not None else 1
                new_left = int(m.group(4)) if m.group(4) is not None else 1
                in_hunk, loose = (old_left > 0 or new_left > 0), False
            else:
                problems.append(f"line {i + 1}: malformed @@ header")
                in_hunk, loose = True, True
        elif cur is not None and _is_binary_marker(line):
            cur["binary"] = True
        elif cur is not None:
            op = _header_op(line)
            if op is not None and op[1] not in ("old", "new"):    # a lone ---/+++ outside a header is just text
                record_op(*op, line[len(op[0]):], i + 1)
        i += 1
    if in_hunk:
        if not loose and (old_left > 0 or new_left > 0):
            problems.append("end of diff: last hunk is shorter than the line counts in its @@ header")
        close_hunk()
    return {"files": files, "problems": problems}


def _strip_ab(name: str | None) -> str | None:
    if name is None or name == "/dev/null":
        return None
    return name[2:] if name[:2] in ("a/", "b/") else name


def patch_meta(diff: str) -> dict:
    """files_touched and diff_lines (added + removed lines inside hunks) from a unified diff. A binary patch has
    no countable lines: diff_lines is None and "binary": True is added."""
    parsed = parse_diff(diff)
    files: list[str] = []
    for sec in parsed["files"]:
        names = [_strip_ab(n) for n in (*(sec["git"] or ()), *sec["header_names"])]
        names += [sec[k] for k in ("rename_from", "rename_to", "copy_from", "copy_to")]
        for path in names:
            if path and path not in files:
                files.append(path)
    if any(sec["binary"] for sec in parsed["files"]):
        return {"files_touched": files, "diff_lines": None, "binary": True}
    return {"files_touched": files, "diff_lines": sum(s["added"] + s["removed"] for s in parsed["files"])}


# --------------------------------------------------------------------------- decision

def policy_version(config: dict) -> str:
    material = json.dumps({"max_diff_lines": config["max_diff_lines"],
                           "sensitive_paths": sorted(config["sensitive_paths"]),
                           "allowed_patch_roots": sorted(allowed_roots(config))}, sort_keys=True)
    return f"{POLICY}+{hashlib.sha256(material.encode()).hexdigest()[:8]}"


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _diagnosed_file(diagnosis) -> str | None:
    causes = _get(diagnosis, "causes") or []
    ranked = sorted(causes, key=lambda c: _get(c, "rank", 99))
    return _get(ranked[0], "file") if ranked else None


def _sensitive_match(path: str | None, patterns: list[str]) -> str | None:
    """The first pattern that path matches (case-insensitive), or None. 'dir/' = a directory component
    (glob allowed), a bare name = a glob on the file name, a pattern with '/' = a path suffix (glob allowed)."""
    p = (normalise_path(path) or "").lower()
    parts = p.split("/")
    for pat in patterns:
        q = str(pat).replace("\\", "/").lower()
        if q.endswith("/"):
            d = q.strip("/")
            if "/" in d:
                if f"/{d}/" in "/" + p:
                    return pat
            elif any(fnmatch.fnmatchcase(part, d) for part in parts[:-1]):
                return pat
        elif "/" in q:
            q = q.lstrip("/")
            if fnmatch.fnmatchcase(p, q) or fnmatch.fnmatchcase(p, "*/" + q):
                return pat
        elif fnmatch.fnmatchcase(parts[-1], q):
            return pat
    return None


def _describe(findings: list[dict]) -> str:
    return ", ".join(f"{f.get('rule_id')} at {f.get('file')}:{f.get('line')} ({f.get('severity')})" for f in findings)


def _describe_hits(hits: list[dict]) -> str:
    shown = ", ".join(f"{h.get('literal')} at {h.get('file')}:{h.get('line')}" for h in hits[:MAX_LISTED_HITS])
    more = len(hits) - MAX_LISTED_HITS
    return shown + (f" and {more} more" if more > 0 else "") if hits else "no hit list recorded"


def decide(gates: dict, diagnosis, patch_meta: dict, config: dict, *, source_files=None) -> Decision:
    g = gates.get("gates", gates)
    version = policy_version(config)
    notes = [ORACLE_NOTE] if _get(diagnosis, "oracle_localisation") is True else []

    # ---- REJECT: V0-V2 must pass; report the first gate that did not (later ones simply did not run)
    reject: list[str] = []
    for name in ("V0", "V1", "V2"):
        status = (g.get(name) or {}).get("status", "not_run")
        if status != "pass":
            reject.append(f"{GATE_NAMES[name]} {STATUS_PHRASES.get(status, f'has status {status!r}')}")
            break

    v3 = g.get("V3") or {}
    v3_status = v3.get("status", "not_run")
    new = v3.get("new_findings") or []
    high = [f for f in new if is_high_severity(f.get("severity"))]
    low = [f for f in new if f not in high]
    if not reject:
        if high:
            reject.append(f"{GATE_NAMES['V3']} found {len(high)} new high-severity finding(s): {_describe(high)}")
        elif v3_status != "pass":
            reject.append(f"{GATE_NAMES['V3']} {STATUS_PHRASES.get(v3_status, f'has status {v3_status!r}')}")
        elif v3.get("new_findings") is None:
            reject.append(f"{GATE_NAMES['V3']} passed without a findings list, so the scan cannot be trusted")
    if reject:
        return Decision("high", "REJECT", tuple(reject + notes), version)

    # ---- ESCALATE: everything passed, but the patch is outside the safe envelope
    escalate: list[str] = []
    overfit = (gates.get("overfit") if "gates" in gates else None) or {}
    of_status = overfit.get("status", "not_run")
    of_hits = overfit.get("hits") or []
    if of_status == "fail" or (of_status == "pass" and of_hits):
        escalate.append(f"{OVERFIT_NAME} found the patch special-casing value(s) of the visible target test: "
                        f"{_describe_hits(of_hits)}")
    elif of_status != "pass":
        escalate.append(f"{OVERFIT_NAME} {STATUS_PHRASES.get(of_status, f'has status {of_status!r}')}")
    if low:
        escalate.append(f"{GATE_NAMES['V3']} found {len(low)} new lower-severity finding(s): {_describe(low)}")
    max_lines = config["max_diff_lines"]
    lines = patch_meta.get("diff_lines")
    if lines is None:
        escalate.append("diff line count is unknown (binary patch), so its size cannot be checked")
    elif lines > max_lines:
        escalate.append(f"diff changes {lines} lines, more than max_diff_lines ({max_lines})")
    diagnosed = normalise_path(_diagnosed_file(diagnosis))
    files = [normalise_path(f) for f in patch_meta["files_touched"]]
    roots = allowed_roots(config)
    if not diagnosed:
        escalate.append("diagnosis names no file, so the diff cannot be checked against it")
    else:
        if not under_roots(diagnosed, roots):
            escalate.append(f"diagnosed file {diagnosed} is outside the allowed patch roots ({', '.join(roots)})")
        if source_files is not None and diagnosed not in {normalise_path(s) for s in source_files}:
            escalate.append(f"diagnosis names a file that is not a known production source file: {diagnosed}")
        for f in files:
            if f != diagnosed:
                escalate.append(f"diff touches {f}, outside the diagnosed file {diagnosed}")
    for f in files:
        pat = _sensitive_match(f, config["sensitive_paths"])
        if pat:
            escalate.append(f"diff touches a sensitive path: {f} (matches '{pat}')")
    if _get(diagnosis, "provider_mode") in ("live", "replay") and _get(diagnosis, "samples_disagree") is True:
        escalate.append("diagnosis samples disagree on the cause")
    if escalate:
        return Decision("medium", "ESCALATE", tuple(escalate + notes), version)

    return Decision("low", "AUTO_APPLY",
                    (f"all gates passed with no new findings; {lines}-line diff inside the diagnosed file {diagnosed}",
                     *notes),
                    version)
