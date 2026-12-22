"""Provider interface: the only place a model may be used (diagnose and draft_patches).

Modes
-----
rule      diagnose only. Top application stack frame of the incident; for incidents without a stack
          trace (probe mismatch, health DOWN) the fault's diagnosed_file from faults/<id>/fault.json,
          i.e. oracle localisation (Diagnosis.oracle_localisation=True). The cause's reason says so but names
          neither the fault id nor its path. Never an LLM result.
scripted  draft_patches only. Patches read from faults/<id>/candidates/*.diff. Never an LLM result.
replay    diagnose and draft_patches from cache/, keyed by sha256(CACHE_KEY_VERSION, provider, model, prompt,
          temperature, sample index). No network. A missing entry is an error; an entry recorded under an older
          key scheme (version 1 had no version in the key and no cache_key_version field) is reported as a
          version mismatch, not as a bare miss. Old entries are never rewritten: re-record them with mode=live.
          Replay always uses the ORIGINAL entry <key>.json and records in the attempt any later versions
          (cache_later_versions). A truncated or otherwise unparseable entry is ProviderError("corrupt cache
          entry ..."), never a transport retry.
live      diagnose and draft_patches via an OpenAI-compatible /chat/completions endpoint configured by
          LLM_BASE_URL, LLM_MODEL, LLM_API_KEY (Ollama or a hosted API). Every non-empty response is saved to
          cache/ with a cache_key_version field, never over an existing entry: a temp file is linked into place
          only if <key>.json is absent; if it exists with a different response the new one is saved as
          <key>.<UTC-stamp>.json (cache_write 'new_version'), with the same response it is reused
          ('reused_identical'). Each attempt records the cache_file it used. A null (or non-text) reply is a
          failed attempt ("empty response"), counted against the retry budget and not cached; an empty string
          is, as before, cached and rejected as an invalid response.

Each result carries provider_mode, so diag_mode and patch_mode are recorded separately by the caller.
Every patch is checked with `git apply --check` against a temp copy of app/ with the fault injected.

Raw-output audit trail (live/replay only)
-----------------------------------------
Every attempt record holds cache_key and raw_sha256 (SHA-256 of the full, unmodified response text; None
when the transport failed). Each LLM Patch carries raw_output_sha256 (the response it came from) and a
format_status:
  raw_valid   the diff as drafted passes validate_diff_structure(); it is used unchanged.
  normalized  it failed, and normalize_diff() (NORMALIZER_VERSION) produced a diff that passes. Patch.diff is
              the normalized text, Patch.raw_diff keeps the original, normalizer_rules says which rules fired.
  invalid     it failed and normalization did not fix it. Patch.diff stays exactly as drafted.
raw_diff_sha256 and diff_sha256 (of the text actually apply-checked) let analysis report raw-valid and
normalized-valid rates separately. Normalization is deterministic and never calls the model; there is no
repair loop. Scripted patches are not LLM output and keep format_status None.

Candidate ids
-------------
scripted  f"{fault}-scripted-{sha8}", sha8 = sha256(candidate file)[:8] (unchanged; candidate_id_version None).
live/replay  CANDIDATE_ID_VERSION 2: f"{fault}-{mode}-{i}-{sha8}", i = position in the model's answer, sha8 =
          sha256(gated diff, i.e. Patch.diff after format check)[:8]. Version 1 (patches.json without
          candidate_id_version) was f"{fault}-{mode}-{i}" and named different patches in different runs.
          A patch whose gated diff equals an earlier one of the same draft is kept and gets duplicate_of.

Patch prompt (PATCH_PROMPT_VERSION 2)
-------------------------------------
Causes pass through scrub_causes() before they are serialised: fault ids, faults/ paths, hidden-test, label and
oracle words and fault.json field names become [redacted] (recorded per patch in prompt_scrubs), and a cause file
under faults/ is refused. Clean causes serialise exactly as in version 1, so recorded cache keys still replay.

Integrity: this module never reads faults/<id>/hidden_tests/ or labels.json, and refuses source files
from those paths. candidate_kind (scripted only) is for records and analysis, never for the decision engine.

Incident contract (produced by detector.py):
    {"kind": "exception" | "probe_mismatch" | "health_down" | ..., "fault_id": "F01",
     "stack_trace": "...", "endpoint": "...", "status": 500, "expected": ..., "actual": ..., ...}
fault_id is used for rule-mode fallback and is stripped before any prompt is built; the patch prompt also scrubs the
diagnosis causes (see above).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

import jsonschema
import requests

from pipeline.source_policy import FORBIDDEN_PARTS

log = logging.getLogger(__name__)

REPO = Path(__file__).resolve().parents[1]
APP_PACKAGE = "com.autoimmune."
JAVA_ROOT = "app/src/main/java/"
MAX_RETRIES = 2                      # retries after the first attempt
HTTP_TIMEOUT_S = 180
CACHE_KEY_VERSION = 2                # 1 = original scheme, without a version in the key material
CONTEXT = 3                          # context lines compute_hunk_ranges adds where a hunk has none
NORMALIZER_VERSION = 3               # bump whenever the normalize_diff() rules change
CANDIDATE_ID_VERSION = 2             # LLM ids. 1 = positional f"{fault}-{mode}-{i}" (patches.json without the field);
                                     # 2 = f"{fault}-{mode}-{i}-{sha8}", sha8 = sha256(gated diff)[:8]
PATCH_PROMPT_VERSION = 2             # 1 = causes serialised verbatim; 2 = causes passed through scrub_causes() first


class ProviderError(RuntimeError):
    """A provider could not produce a valid result. The message says why."""


class EmptyResponse(Exception):
    """The model's reply (live) or the cached reply (replay) is null or otherwise not text. It is a failed attempt
    that counts against the retry budget; record holds the attempt's cache fields.

    An empty or blank STRING is deliberately not this: as before, it is cached and rejected by _parse_json as an
    invalid response, whose error text goes into the corrective retry prompt and so into the next cache key.
    Changing that would change live retries and break replay of runs recorded with such a reply."""

    def __init__(self, message: str, record: dict):
        super().__init__(message)
        self.record = record


def _no_text(content) -> str | None:
    """Why content is not a usable reply text, or None if it is a string (possibly empty)."""
    if content is None:
        return "is null"
    if not isinstance(content, str):
        return f"is not text ({type(content).__name__})"
    return None


@dataclass
class Cause:
    rank: int
    file: str
    line: int | None
    reason: str
    evidence: str


@dataclass
class Diagnosis:
    causes: list[Cause]
    provider_mode: str
    model: str | None = None
    attempts: list[dict] = field(default_factory=list)
    oracle_localisation: bool = False   # rule mode from fault.json diagnosed_file (ground truth), not from evidence
    # H1 sampling fields (None when only one sample or mode is rule/scripted)
    samples: list[dict] = field(default_factory=list)  # [{"file": ..., "line": ...}, ...] per sample rank-1 cause
    samples_disagree: bool | None = None                # True iff rank-1 files differ across samples

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Patch:
    candidate_id: str
    diff: str
    explanation: str
    provider_mode: str
    candidate_kind: str | None = None   # scripted only: file name stem; never shown to the decision engine
    model: str | None = None
    applies: bool | None = None         # git apply --check on app/ + inject.diff
    apply_error: str | None = None
    attempts: list[dict] = field(default_factory=list)   # live/replay request attempts (bounded retries)
    # Raw-output audit trail (live/replay only; None/[] for scripted). See the module docstring.
    raw_output_sha256: str | None = None    # full model response that contained this patch
    format_status: str | None = None        # "raw_valid" | "normalized" | "invalid"
    format_problems: list[str] = field(default_factory=list)   # validate_diff_structure() of the raw diff
    raw_diff_sha256: str | None = None
    diff_sha256: str | None = None          # of .diff, the text actually apply-checked
    raw_diff: str | None = None             # original diff, kept only when format_status == "normalized"
    normalizer_version: int | None = None   # set when the normalizer was tried (status != raw_valid)
    normalizer_rules: list[str] = field(default_factory=list)  # rules that fired, in order
    # Identity and prompt provenance (live/replay only; None/[] for scripted, whose ids are unversioned).
    candidate_id_version: int | None = None  # CANDIDATE_ID_VERSION; absent in older patches.json means version 1
    duplicate_of: str | None = None          # id of an earlier patch of the same draft with the same gated diff
    patch_prompt_version: int | None = None  # PATCH_PROMPT_VERSION of the prompt this patch was drafted from
    prompt_scrubs: list[str] = field(default_factory=list)  # what scrub_causes() removed from that prompt

    def to_dict(self) -> dict:
        return asdict(self)


class Provider(Protocol):
    mode: str

    def diagnose(self, incident: dict, source_files: dict[str, str]) -> Diagnosis: ...

    def draft_patches(self, diagnosis: Diagnosis, source_files: dict[str, str], fault_id: str,
                      n: int | None = 3, incident: dict | None = None) -> list[Patch]: ...


def get_provider(mode: str, **kwargs) -> Provider:
    if mode == "rule":
        return RuleProvider(**kwargs)
    if mode == "scripted":
        return ScriptedProvider(**kwargs)
    if mode in ("live", "replay"):
        return LLMProvider(mode, **kwargs)
    raise ValueError(f"unknown provider mode {mode!r}; expected rule, scripted, replay or live")


# --------------------------------------------------------------------------- shared helpers

def _assert_allowed(path: str) -> None:
    norm = path.replace("\\", "/")
    if any(part in norm for part in FORBIDDEN_PARTS):
        raise ProviderError(f"refusing to use {path}: hidden tests and labels are never given to a provider")


def _load_fault(repo: Path, fault_id: str) -> dict:
    path = repo / "faults" / fault_id / "fault.json"
    if not path.is_file():
        raise ProviderError(f"unknown fault {fault_id!r}: {path} not found")
    return json.loads(path.read_text(encoding="utf-8"))


# Text that would tell a model which experiment it is in (PATCH_PROMPT_VERSION 2). Applied in this order, so a faults/
# path is removed whole before its parts (hidden_tests, F06) are matched on their own.
REDACTED = "[redacted]"
_SCRUB_RULES = (
    ("faults_path", re.compile(r"(?i)(?<![\w.-])faults[/\\][^\s\"'`,;()\[\]{}<>]*")),
    ("hidden_tests", re.compile(r"(?i)[\w./\\-]*hidden[\w./\\-]*")),
    ("labels", re.compile(r"(?i)[\w./\\-]*label[\w./\\-]*")),
    ("oracle", re.compile(r"(?i)[\w-]*oracle[\w-]*")),
    ("fault_definition", re.compile(r"(?i)\bfault[\s_-]*(?:definition|package|catalog(?:ue)?)s?\b")),
    ("fault_metadata", re.compile(r"\b(?:diagnosed_file|expected_symptom|target_test|candidate_kind)\b")),
    ("fault_id", re.compile(r"(?<![A-Za-z0-9])F\d{2,}(?!\d)")),
)
_FAULT_TREE = re.compile(r"(?i)(?:^|/)faults/f\d{2,}(?:/|$)")


def scrub_text(text: str) -> tuple[str, list[str]]:
    """Replace fault ids, faults/ paths, hidden-test, label and oracle words, and fault.json field names with
    REDACTED. Returns (text, names of the rules that fired). Clean text comes back unchanged."""
    fired = []
    for name, rx in _SCRUB_RULES:
        text, n = rx.subn(REDACTED, text)
        if n:
            fired.append(name)
    return text, fired


def scrub_causes(causes: list[Cause]) -> tuple[list[dict], list[str]]:
    """Causes as prompt dicts with reason and evidence scrubbed (scrub_text), plus what fired, as
    'causes[i].field: rule'. A cause file under faults/ or naming hidden tests or labels is refused outright:
    such a file is never a repair target and must never be shown to a model."""
    out, fired = [], []
    for i, cause in enumerate(causes):
        d = asdict(cause)
        norm = str(d["file"]).replace("\\", "/").lower()   # case-insensitive: Windows paths are (review R2)
        if (norm.lstrip("./").startswith("faults/") or _FAULT_TREE.search(norm)
                or any(p.lower() in norm for p in FORBIDDEN_PARTS)):
            raise ProviderError(f"refusing to put cause file {d['file']!r} in a patch prompt: fault definitions, "
                                f"hidden tests and labels are never given to a provider")
        for key in ("reason", "evidence"):
            if isinstance(d[key], str):
                d[key], rules = scrub_text(d[key])
                fired += [f"causes[{i}].{key}: {r}" for r in rules]
        out.append(d)
    return out, fired


def check_patches(patches: list[Patch], fault_id: str, repo: Path = REPO) -> list[Patch]:
    """Set applies/apply_error on each patch: git apply --check against app/ with inject.diff applied.

    git runs with the sandbox's isolated environment (sandbox._git_env): inside an enclosing work tree git would
    silently skip 'diff --git' patches and exit 0, so every candidate would "apply" (P00 finding G6). The inject is
    also checked to have changed the tree. This flag is advisory; gate V0 in the sandbox is the authority."""
    from pipeline import sandbox            # local import: providers stays importable without the sandbox's deps
    inject = repo / "faults" / fault_id / "inject.diff"
    with tempfile.TemporaryDirectory(prefix="autoimmune-apply-") as tmp:
        work = Path(tmp)
        shutil.copytree(repo / "app", work / "app", ignore=shutil.ignore_patterns("target"))
        env = sandbox._git_env(work)
        before = {f: f.read_bytes() for f in sorted((work / "app").rglob("*")) if f.is_file()}
        res = subprocess.run(["git", "apply", str(inject)], cwd=work, capture_output=True, text=True, env=env)
        if res.returncode != 0:
            raise ProviderError(f"{inject} does not apply to app/: {res.stderr.strip()}")
        after = {f: f.read_bytes() for f in sorted((work / "app").rglob("*")) if f.is_file()}
        if after == before:
            raise ProviderError(f"{inject} applied without changing app/ (git skipped it?); refusing to check "
                                f"candidates against an uninjected tree")
        for p in patches:
            if not p.diff.strip():
                p.applies, p.apply_error = False, "empty diff"
                continue
            diff = p.diff if p.diff.endswith("\n") else p.diff + "\n"
            # Bytes, not text mode: on Windows text-mode stdin turns \n into \r\n and git apply rejects hunks.
            check = subprocess.run(["git", "apply", "--check", "-"], cwd=work, input=diff.encode("utf-8"),
                                   capture_output=True, env=env)
            p.applies = check.returncode == 0
            stderr = check.stderr.decode("utf-8", "replace").strip()
            p.apply_error = None if p.applies else (stderr or f"git apply exited {check.returncode}")
            if not p.applies:
                log.info("patch %s does not apply: %s", p.candidate_id, p.apply_error)
    return patches


# --------------------------------------------------------------------------- diff format check / normalizer

HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


def _is_file_header(lines: list[str], i: int) -> bool:
    return lines[i].startswith("--- ") and i + 1 < len(lines) and lines[i + 1].startswith("+++ ")


def validate_diff_structure(diff: str) -> list[str]:
    """Structural problems of a unified diff; an empty list means structurally valid.

    Checks: LF line endings and a trailing newline; at least one `--- ` line directly followed by `+++ `;
    no hunk before a file header; every `@@` line well-formed; each hunk body has exactly the old/new
    line counts its header declares. It does not say whether the diff applies: git apply decides that."""
    if not diff.strip():
        return ["empty diff"]
    problems = []
    if "\r" in diff:
        problems.append("CRLF line endings")
    if not diff.endswith("\n"):
        problems.append("no trailing newline")
    lines = diff.replace("\r\n", "\n").split("\n")
    if lines[-1] == "":
        lines.pop()
    have_header, hunk_no, i = False, 0, 0
    while i < len(lines):
        if _is_file_header(lines, i):
            have_header, i = True, i + 2
            continue
        if not lines[i].startswith("@@"):
            i += 1
            continue
        hunk_no += 1
        m = HUNK_RE.match(lines[i])
        i += 1
        if not m:
            problems.append(f"hunk {hunk_no}: malformed header {lines[i - 1][:60]!r}")
            continue
        if not have_header:
            problems.append(f"hunk {hunk_no}: no ---/+++ file header before it")
        old = int(m.group(2)) if m.group(2) is not None else 1
        new = int(m.group(4)) if m.group(4) is not None else 1
        while i < len(lines) and (old > 0 or new > 0):
            tag = lines[i][:1]
            if tag in (" ", ""):                 # git also reads an empty line as empty context
                old, new = old - 1, new - 1
            elif tag == "-":
                old -= 1
            elif tag == "+":
                new -= 1
            elif tag != "\\":                    # "\ No newline at end of file"
                break
            i += 1
        while i < len(lines) and lines[i].startswith("\\"):
            i += 1
        if old != 0 or new != 0:
            problems.append(f"hunk {hunk_no}: body does not match header {m.group(0)!r}")
        elif i < len(lines) and lines[i][:1] in ("+", "-", " ") and not _is_file_header(lines, i):
            problems.append(f"hunk {hunk_no}: more body lines than header {m.group(0)!r} declares")
    if hunk_no == 0:
        problems.append("no hunks")
    if not have_header:
        problems.append("no ---/+++ file header")
    return problems


def _locate_block(block: list[str], source_lines: list[str]) -> int | None:
    """0-based start of the ONE place `block` occurs in source_lines (exact, else ignoring trailing spaces)."""
    if not block:
        return None
    for norm in (lambda s: s, lambda s: s.rstrip()):
        b = [norm(x) for x in block]
        src = [norm(x) for x in source_lines]
        hits = [i for i in range(len(src) - len(b) + 1) if src[i:i + len(b)] == b]
        if len(hits) == 1:
            return hits[0]
        if len(hits) > 1:
            return None                      # ambiguous: never guess
    return None


def _compute_hunk_ranges(text: str, sources: dict[str, str]) -> str | None:
    """Fill in missing @@ line ranges by locating each hunk's old lines (context + removed) in the ONE source file
    named by the diff's ---/+++ header. Returns the rewritten diff, or None if any hunk cannot be placed uniquely."""
    lines = text.split("\n")
    trailing = lines[-1] == ""
    if trailing:
        lines.pop()
    paths = [ln[6:] if ln.startswith("+++ b/") else ln[4:] for ln in lines if ln.startswith("+++ ")]
    if len(set(paths)) != 1 or paths[0] not in sources:
        return None
    source_lines = sources[paths[0]].replace("\r\n", "\n").split("\n")
    if source_lines and source_lines[-1] == "":
        source_lines.pop()                   # the final newline does not start another line
    out, i, offset = [], 0, 0
    while i < len(lines):
        if not lines[i].startswith("@@"):
            out.append(lines[i])
            i += 1
            continue
        header = lines[i]
        i += 1
        body = []
        while i < len(lines) and not lines[i].startswith("@@") and not lines[i].startswith("--- "):
            body.append(lines[i])
            i += 1
        if HUNK_RE.match(header):
            out += [header] + body
            continue
        old = [ln[1:] if ln[:1] in (" ", "-") else "" for ln in body if ln[:1] in (" ", "-", "")]
        new_count = sum(1 for ln in body if ln[:1] in (" ", "+", ""))
        start = _locate_block(old, source_lines)
        if start is None:
            return None
        # git apply refuses hunks without surrounding context; add up to CONTEXT real source lines on a side
        # that has none, so git can still verify the placement (the changed lines are untouched).
        before, after = [], []
        if not body or body[0][:1] not in (" ", ""):
            before = [" " + ln for ln in source_lines[max(0, start - CONTEXT):start]]
        if not body or body[-1][:1] not in (" ", ""):
            end = start + len(old)
            after = [" " + ln for ln in source_lines[end:end + CONTEXT]]
        start -= len(before)
        body = before + body + after
        old_n, new_n = len(old) + len(before) + len(after), new_count + len(before) + len(after)
        out.append(f"@@ -{start + 1},{old_n} +{start + 1 + offset},{new_n} @@")
        out += body
        offset += new_n - old_n
    return "\n".join(out) + ("\n" if trailing else "")


def normalize_diff(diff: str, target_files: set[str], sources: dict[str, str] | None = None) -> tuple[str, list[str]]:
    """Deterministic rewrite of a structurally invalid diff (NORMALIZER_VERSION). Returns (text, rules fired).

    Rules, in order: crlf_to_lf; apply_patch_file_headers ('*** Update File: <path>' becomes '--- a/<path>' +
    '+++ b/<path>', only when the diff has no ---/+++ header of its own); drop_patch_markers (remaining lines
    starting with '*** ', e.g. '*** Begin Patch', '*** End of File'); trailing_newline; add_file_headers (only when there are @@ hunks, no `--- `, `+++ ` or
    `diff --git` line at all, and exactly one target file); compute_hunk_ranges (an '@@' with no line numbers: the
    hunk's old lines are located in the source file the model was shown and must match exactly once). Content
    lines are never changed. The caller re-validates the result and keeps the raw diff if it is still invalid."""
    text, rules = diff, []
    if "\r" in text:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        rules.append("crlf_to_lf")
    if not any(ln.startswith(("--- ", "+++ ")) for ln in text.split("\n")) and "*** Update File: " in text:
        out = []
        for ln in text.split("\n"):
            if ln.startswith("*** Update File: "):
                path = ln[len("*** Update File: "):].strip().replace("\\", "/")
                out += [f"--- a/{path}", f"+++ b/{path}"]
            else:
                out.append(ln)
        text = "\n".join(out)
        rules.append("apply_patch_file_headers")
    kept = [ln for ln in text.split("\n") if not ln.startswith("*** ")]
    if len(kept) != len(text.split("\n")):
        text = "\n".join(kept)
        rules.append("drop_patch_markers")
    if text.strip() and not text.endswith("\n"):
        text += "\n"
        rules.append("trailing_newline")
    lines = text.split("\n")
    has_hunks = any(line.startswith("@@") for line in lines)
    has_headers = any(line.startswith(("--- ", "+++ ", "diff --git")) for line in lines)
    if has_hunks and not has_headers and len(target_files) == 1:
        target = next(iter(target_files)).replace("\\", "/")
        text = f"--- a/{target}\n+++ b/{target}\n" + text.lstrip("\n")
        rules.append("add_file_headers")
    if sources and any(ln.startswith("@@") and not HUNK_RE.match(ln) for ln in text.split("\n")):
        fixed = _compute_hunk_ranges(text, sources)
        if fixed is not None:
            text = fixed
            rules.append("compute_hunk_ranges")
    return text, rules


def apply_format_check(patch: Patch, target_files: set[str], sources: dict[str, str] | None = None) -> Patch:
    """Set the format/sha/normalizer fields of an LLM patch. .diff changes only when normalization yields a
    structurally valid diff; otherwise the drafted text is left exactly as it was."""
    raw = patch.diff
    patch.raw_diff_sha256 = _sha256(raw)
    patch.format_problems = validate_diff_structure(raw)
    if not patch.format_problems:
        patch.format_status = "raw_valid"
    else:
        patch.normalizer_version = NORMALIZER_VERSION
        fixed, rules = normalize_diff(raw, target_files, sources)
        if rules and not validate_diff_structure(fixed):
            patch.format_status, patch.diff, patch.raw_diff = "normalized", fixed, raw
            patch.normalizer_rules = rules
        else:
            patch.format_status = "invalid"
    patch.diff_sha256 = _sha256(patch.diff)
    return patch


# --------------------------------------------------------------------------- rule mode

FRAME_RE = re.compile(r"at\s+(?:[\w.$-]+/)*([\w$.]+)\.([\w$<>]+)\(([^:()]+\.java):(\d+)\)")
EXC_RE = re.compile(r"^\s*(?:Caused by:\s*)?([\w$.]+(?:Exception|Error)\b.*)$")


def _trace_sections(trace: str) -> list[tuple[str, list[str]]]:
    """Split a stack trace into (exception line, frame lines) sections; later sections are deeper causes."""
    sections: list[tuple[str, list[str]]] = []
    for line in trace.splitlines():
        if FRAME_RE.search(line):
            if not sections:
                sections.append(("", []))
            sections[-1][1].append(line.strip())
        elif (exc := EXC_RE.match(line)) and "\tat " not in line:
            sections.append((exc.group(1).strip(), []))
    return sections


class RuleProvider:
    mode = "rule"

    def __init__(self, repo: Path = REPO):
        self.repo = Path(repo)

    def diagnose(self, incident: dict, source_files: dict[str, str]) -> Diagnosis:
        for path in source_files:
            _assert_allowed(path)
        causes = self._from_stack_trace(incident.get("stack_trace") or "", source_files)
        if causes:
            return Diagnosis(causes=causes, provider_mode=self.mode)
        return Diagnosis(causes=self._from_fault(incident), provider_mode=self.mode, oracle_localisation=True)

    def _from_stack_trace(self, trace: str, source_files: dict[str, str]) -> list[Cause]:
        # Deepest section (root cause) that has application frames.
        for exc_line, frames in reversed(_trace_sections(trace)):
            # every frame line matched FRAME_RE in _trace_sections (stripping cannot remove the match), so m is set
            app = [(f, m) for f in frames if (m := FRAME_RE.search(f)) and m.group(1).startswith(APP_PACKAGE)]
            if not app:
                continue
            causes: list[Cause] = []
            seen: set[tuple[str, int]] = set()
            for frame, m in app:
                cls, method, filename, line = m.group(1), m.group(2), m.group(3), int(m.group(4))
                path = self._source_path(cls, filename, source_files)
                if (path, line) in seen:
                    continue
                seen.add((path, line))
                rank = len(causes) + 1
                where = "top application frame" if rank == 1 else f"application frame #{rank} in the stack"
                causes.append(Cause(rank=rank, file=path, line=line,
                                    reason=f"{where}: {cls.rsplit('.', 1)[-1]}.{method}",
                                    evidence=f"{exc_line} | {frame}".strip(" |")))
                if len(causes) == 3:
                    break
            return causes
        return []

    @staticmethod
    def _source_path(cls: str, filename: str, source_files: dict[str, str]) -> str:
        package = cls.split("$")[0].rsplit(".", 1)[0].replace(".", "/")
        suffix = f"{package}/{filename}"
        for path in source_files:
            if path.replace("\\", "/").endswith(suffix):
                return path.replace("\\", "/")
        return JAVA_ROOT + suffix

    def _from_fault(self, incident: dict) -> list[Cause]:
        fault_id = incident.get("fault_id")
        if not fault_id:
            raise ProviderError("rule mode: incident has no stack trace with application frames and no fault_id")
        fault = _load_fault(self.repo, fault_id)
        detail = {k: incident[k] for k in ("kind", "endpoint", "status", "expected", "actual") if k in incident}
        # The reason names neither the fault nor its path (E1): it can reach a patch prompt when an LLM drafts
        # patches for a rule diagnosis. Diagnosis.oracle_localisation records where the file came from.
        kind, _ = scrub_text(str(incident.get("kind", "unknown")))
        return [Cause(rank=1, file=fault["diagnosed_file"], line=None,
                      reason=f"no stack trace for a {kind} incident; oracle localisation: file copied from the "
                             f"fault definition, not derived from incident evidence",
                      evidence=json.dumps(detail, sort_keys=True))]

    def draft_patches(self, diagnosis, source_files, fault_id, n=3, incident=None):
        raise ProviderError("rule mode only diagnoses; use scripted, replay or live for draft_patches")


# --------------------------------------------------------------------------- scripted mode

class ScriptedProvider:
    mode = "scripted"

    def __init__(self, repo: Path = REPO):
        self.repo = Path(repo)

    def diagnose(self, incident, source_files):
        raise ProviderError("scripted mode only drafts patches; use rule, replay or live for diagnose")

    def draft_patches(self, diagnosis: Diagnosis, source_files: dict[str, str], fault_id: str,
                      n: int | None = 3, incident: dict | None = None) -> list[Patch]:
        """All of faults/<id>/candidates/*.diff in file-name order; n caps the count (None = all)."""
        cand_dir = self.repo / "faults" / fault_id / "candidates"
        files = sorted(cand_dir.glob("*.diff"))      # *.diff only: labels.json is never opened
        if not files:
            raise ProviderError(f"scripted mode: no candidates in {cand_dir}")
        if n is not None:
            files = files[:n]
        patches = []
        for f in files:
            diff = f.read_text(encoding="utf-8")
            digest = hashlib.sha256(diff.encode("utf-8")).hexdigest()[:8]
            patches.append(Patch(candidate_id=f"{fault_id}-scripted-{digest}", diff=diff,
                                 explanation=f"scripted candidate {f.name}", provider_mode=self.mode,
                                 candidate_kind=f.stem))
        return check_patches(patches, fault_id, self.repo)


# --------------------------------------------------------------------------- live / replay

DIAGNOSIS_SCHEMA = {
    "type": "object",
    "required": ["causes"],
    "properties": {
        "causes": {
            "type": "array", "minItems": 1, "maxItems": 3,
            "items": {
                "type": "object",
                "required": ["rank", "file", "line", "reason", "evidence"],
                "properties": {
                    "rank": {"type": "integer", "minimum": 1, "maximum": 3},
                    "file": {"type": "string", "minLength": 1},
                    "line": {"type": ["integer", "null"], "minimum": 1},
                    "reason": {"type": "string", "minLength": 1},
                    "evidence": {"type": "string"},
                },
            },
        }
    },
}

CAUSE_FIELDS = ("rank", "file", "line", "reason", "evidence")     # the Cause fields; all required by the schema

PATCHES_SCHEMA = {
    "type": "object",
    "required": ["patches"],
    "properties": {
        "patches": {
            "type": "array", "minItems": 1,
            "items": {
                "type": "object",
                "required": ["diff", "explanation"],
                "properties": {"diff": {"type": "string", "minLength": 1}, "explanation": {"type": "string"}},
            },
        }
    },
}

DIAGNOSE_SYSTEM = (
    "You diagnose faults in order-service, a Java 17 Spring Boot service. "
    "Answer with JSON only, no prose and no code fences, in exactly this shape:\n"
    '{"causes": [{"rank": 1, "file": "<repository-relative path, e.g. app/src/main/java/...>", '
    '"line": <integer or null>, "reason": "<why this is the cause>", '
    '"evidence": "<incident detail or code that supports it>"}]}\n'
    "Give 1 to 3 causes, most likely first, with ranks 1..n."
)

PATCH_SYSTEM = (
    "You fix faults in order-service, a Java 17 Spring Boot service. "
    "Answer with JSON only, no prose and no code fences, in exactly this shape:\n"
    '{"patches": [{"diff": "<unified diff>", "explanation": "<one or two sentences>"}]}\n'
    "Generate between 1 and {n} candidate patches. Correctness is more important than quantity. "
    "Never invent unrelated alternatives just to reach the requested count.\n"
    "PATCH FORMAT REQUIREMENTS:\n"
    "1. Every diff MUST include complete Git-style file headers:\n"
    "--- a/app/path/File.java\n"
    "+++ b/app/path/File.java\n"
    "2. Every hunk must have valid unified-diff line numbers and context.\n"
    "3. Paths must be relative to the repository root and match the supplied source files exactly.\n"
    "4. Never return a hunk without its file headers.\n"
    "5. Never modify files that were not supplied in the source context.\n"
    "IMPORTANT REPAIR INSTRUCTIONS:\n"
    "1. Compare the incident's observed behaviour with its expected behaviour.\n"
    "2. Trace the failure to the actual faulty condition or logic in the supplied source code.\n"
    "3. Prioritise the highest-ranked diagnosed cause. Modify another diagnosed file only "
    "when the source evidence supports doing so.\n"
    "4. Do not change constants, calculations, or unrelated logic unless the evidence "
    "shows they are faulty.\n"
    "5. Pay particular attention to comparison operators and boundary conditions when "
    "the incident involves a threshold or exact input value.\n"
    "6. Preserve existing business rules and reuse existing constants where appropriate.\n"
    "7. Each additional candidate must be a genuinely different, evidence-based repair. "
    "Do not repeat the same diff with different explanations or line numbers.\n"
    "8. Never assume a proposed change is correct merely because it looks plausible.\n"
)


def _sources_block(source_files: dict[str, str]) -> str:
    parts = []
    for path in sorted(source_files):
        _assert_allowed(path)
        parts.append(f"--- {path}\n{source_files[path]}")
    return "\n".join(parts)


def _parse_json(text: str) -> tuple[object, list[str]]:
    """Parse a model reply as JSON. Returns (data, repairs). Deterministic repairs, each RECORDED in the attempt:
    code_fence_removed, leading_text_ignored (text before the first '{'), trailing_text_ignored:<what> (a complete
    JSON value followed by anything else, e.g. a stray ']'). Anything else raises ValueError, also a reply that JSON
    allows but nothing can store (half a surrogate pair) or read (nested too deeply)."""
    if not isinstance(text, str):
        raise ValueError(f"reply is not text ({type(text).__name__})")
    try:
        data, repairs = _parse_reply(text)
        json.dumps(data, ensure_ascii=False).encode("utf-8")
    except RecursionError:
        raise ValueError("the reply is nested too deeply") from None
    except UnicodeEncodeError:
        raise ValueError("the reply holds half of a surrogate pair, which is no character") from None
    return data, repairs


def _parse_reply(text: str) -> tuple[object, list[str]]:
    repairs: list[str] = []
    stripped = text.strip()
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", stripped, re.DOTALL)
    if fence:
        stripped = fence.group(1)
        repairs.append("code_fence_removed")
    try:
        return json.loads(stripped), repairs
    except json.JSONDecodeError:
        pass
    start = stripped.find("{")
    if start < 0:
        raise ValueError("no JSON object in the reply")
    if start > 0:
        repairs.append("leading_text_ignored")
    data, end = json.JSONDecoder().raw_decode(stripped[start:])     # raises ValueError if no complete value
    rest = stripped[start + end:].strip()
    if rest:
        repairs.append(f"trailing_text_ignored:{rest[:40]!r}")
    return data, repairs


RATE_LIMIT_MAX_WAIT_S = 30
_sleep = time.sleep          # patched in tests


def _rate_limit_wait(exc: Exception, attempt: int) -> float | None:
    """On HTTP 429 wait before the next bounded retry: Retry-After if given, else 5 s x attempt, capped. Returns the
    seconds waited (recorded in the attempt), or None if this was not a rate limit."""
    resp = getattr(exc, "response", None)
    if not isinstance(exc, requests.HTTPError) or resp is None or resp.status_code != 429:
        return None
    try:
        wait = float(resp.headers.get("Retry-After", ""))
    except (TypeError, ValueError):
        wait = 5.0 * attempt
    wait = max(0.0, min(wait, RATE_LIMIT_MAX_WAIT_S))
    log.warning("rate limited (HTTP 429); waiting %.0f s before retrying", wait)
    _sleep(wait)
    return wait


class LLMProvider:
    def __init__(self, mode: str, repo: Path = REPO, cache_dir: Path | None = None,
                 temperature: float = 0.2, env: dict | None = None,
                 n_samples: int = 1, sample_temperature: float = 0.7):
        """n_samples: number of diagnosis samples (1 = no agreement check; >1 enables H1).
        sample_temperature: temperature used for sample index >= 1 (first sample uses self.temperature).
        Each sample has its own cache key (base key material includes the sample index).
        Agreement is defined as: the rank-1 cause.file is identical across all samples.
        samples_disagree is set on the returned Diagnosis (True/False for >1 samples; None for 1 sample).
        For n_samples>1 with replay mode every sample must have a pre-recorded cache entry."""
        if mode not in ("live", "replay"):
            raise ValueError(f"LLMProvider mode must be live or replay, not {mode!r}")
        env = dict(os.environ) if env is None else env
        self.mode = mode
        self.repo = Path(repo)
        self.cache_dir = Path(cache_dir) if cache_dir else self.repo / "cache"
        self.temperature = temperature
        self.n_samples = max(1, int(n_samples))
        self.sample_temperature = sample_temperature
        self.base_url = (env.get("LLM_BASE_URL") or "").rstrip("/")
        self.model = env.get("LLM_MODEL") or ""
        self._api_key = env.get("LLM_API_KEY") or ""
        missing = [k for k, v in (("LLM_BASE_URL", self.base_url), ("LLM_MODEL", self.model)) if not v]
        if missing:
            raise ProviderError(f"{mode} mode needs environment variable(s) {', '.join(missing)} "
                                f"(they also form the {'cache' if mode == 'replay' else 'request'} key)")

    # ---- prompts

    def diagnosis_messages(self, incident: dict, source_files: dict[str, str]) -> list[dict]:
        allowed_incident_fields = ("kind", "endpoint", "status", "expected", "actual")
        shown = {
            k: incident[k]
            for k in allowed_incident_fields
            if k in incident
        }
        user = ("Incident:\n" + json.dumps(shown, indent=2, sort_keys=True, default=str)
                + "\n\nSource files:\n" + _sources_block(source_files))
        return [{"role": "system", "content": DIAGNOSE_SYSTEM}, {"role": "user", "content": user}]

    def patch_messages(
        self,
        diagnosis: Diagnosis,
        source_files: dict[str, str],
        n: int,
        incident: dict | None = None,
    ) -> list[dict]:
        return self._patch_prompt(diagnosis, source_files, n, incident)[0]

    def _patch_prompt(self, diagnosis: Diagnosis, source_files: dict[str, str], n: int,
                      incident: dict | None = None) -> tuple[list[dict], list[str]]:
        """(messages, scrubs). Causes are scrubbed before serialising (PATCH_PROMPT_VERSION 2); clean causes give
        exactly the version-1 text, so cache keys recorded by earlier runs still replay."""
        causes, scrubs = scrub_causes(diagnosis.causes)
        if scrubs:
            log.warning("patch prompt: removed identifying text from the diagnosis (%s)", "; ".join(scrubs))
        # Only operational incident information is exposed.
        # Never send fault IDs or evaluator/oracle metadata.
        allowed_incident_fields = (
            "kind", "endpoint", "status", "expected", "actual"
        )
        shown = {
            k: incident[k]
            for k in allowed_incident_fields
            if incident is not None and k in incident
        }
        user = (
            "Incident:\n"
            + json.dumps(shown, indent=2, sort_keys=True, default=str)
            + "\n\nDiagnosis:\n"
            + json.dumps({"causes": causes}, indent=2, sort_keys=True)
            + "\n\nSource files:\n"
            + _sources_block(source_files)
        )
        return [
            {"role": "system", "content": PATCH_SYSTEM.replace("{n}", str(n))},
            {"role": "user", "content": user},
        ], scrubs

    # ---- cache

    def cache_key(self, messages: list[dict], sample_index: int = 0,
                  override_temperature: float | None = None, version: int = CACHE_KEY_VERSION) -> str:
        """Stable SHA256 key. sample_index and temperature are part of the key so each sample has a distinct
        entry and replay is deterministic per (version, provider, model, messages, temp, sample).
        version=1 reproduces the original unversioned scheme; it is used only to diagnose old entries."""
        temp = override_temperature if override_temperature is not None else self.temperature
        prompt = json.dumps(messages, sort_keys=True, ensure_ascii=False)
        parts = [self.base_url, self.model, prompt, temp, sample_index]
        if version != 1:
            parts = [version] + parts
        material = json.dumps(parts, ensure_ascii=False)
        return hashlib.sha256(material.encode("utf-8")).hexdigest()

    def _cache_path(self, key: str) -> Path:
        return self.cache_dir / f"{key}.json"

    def _later_versions(self, key: str) -> list[str]:
        """Names of the <key>.<UTC-stamp>.json entries live mode wrote because <key>.json already held a different
        response, oldest first."""
        if not self.cache_dir.is_dir():
            return []
        pattern = re.compile(re.escape(key) + r"\.\d{8}T\d{12}Z\.json")
        return sorted(p.name for p in self.cache_dir.glob(f"{key}.*.json") if pattern.fullmatch(p.name))

    @staticmethod
    def _read_entry(path: Path) -> dict:
        """A cache entry as a dict. Unparseable content is a ProviderError naming the file, never a retry."""
        try:
            text = path.read_text(encoding="utf-8")
            entry = json.loads(text)
        except ValueError as e:                          # JSONDecodeError and UnicodeDecodeError
            raise ProviderError(f"corrupt cache entry {path.name}: {type(e).__name__}: {e} (truncated or "
                                f"not JSON). It is left as it is; re-record with mode=live.") from e
        except OSError as e:
            raise ProviderError(f"cannot read cache entry {path.name}: {e}") from e
        if not isinstance(entry, dict):
            raise ProviderError(f"corrupt cache entry {path.name}: a JSON {type(entry).__name__}, not an object")
        return entry

    def _same_response(self, path: Path, response: str) -> bool:
        try:
            return self._read_entry(path).get("response") == response
        except ProviderError as e:
            log.warning("cache: cannot compare with %s (%s); keeping it and writing a new version", path.name, e)
            return False

    def _publish(self, dest: Path, text: str) -> bool:
        """Write text to dest only if dest does not exist: write a temp file, then link it into place, which fails
        rather than replace an existing file (NTFS and POSIX alike). Returns False when dest already existed."""
        fd, tmp_name = tempfile.mkstemp(dir=self.cache_dir, prefix=f".{dest.stem}.", suffix=".tmp")
        tmp = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
                f.flush()
                os.fsync(f.fileno())
            try:
                os.link(tmp, dest)
            except FileExistsError:
                return False
            except OSError:                              # no hard links here: exclusive create still never replaces
                try:
                    with open(dest, "xb") as f:
                        f.write(tmp.read_bytes())
                except FileExistsError:
                    return False
            return True
        finally:
            tmp.unlink(missing_ok=True)

    def _store(self, key: str, entry: dict) -> tuple[str, str]:
        """Save a live response. An existing entry is never overwritten (E7). Returns (file name, status):
        'created' (<key>.json was absent), 'reused_identical' (an existing version of this key already holds the
        same response) or 'new_version' (<key>.<UTC-stamp>.json, because <key>.json holds a different one)."""
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        original = self._cache_path(key)
        if self._publish(original, json.dumps(entry, indent=2, ensure_ascii=False)):
            return original.name, "created"
        for path in [original] + [self.cache_dir / name for name in self._later_versions(key)]:
            if self._same_response(path, entry["response"]):
                return path.name, "reused_identical"
        versioned = {**entry, "version_of": original.name}
        while True:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            path = self.cache_dir / f"{key}.{stamp}.json"
            if self._publish(path, json.dumps(versioned, indent=2, ensure_ascii=False)):
                log.warning("cache: %s already holds a different response; this one is saved as %s (replay "
                            "keeps using the original)", original.name, path.name)
                return path.name, "new_version"

    def _fetch(self, messages: list[dict], key: str, temperature: float | None = None,
               sample_index: int = 0) -> tuple[str, dict]:
        """Returns (response text, cache record for the attempt). temperature overrides self.temperature for the
        HTTP request (and is recorded in the cache entry). sample_index is only used to look up an entry recorded
        under the version-1 key scheme. A null or non-text reply raises EmptyResponse; nothing is cached for it."""
        eff_temp = temperature if temperature is not None else self.temperature
        if self.mode == "replay":
            path = self._cache_path(key)
            later = self._later_versions(key)
            if not path.is_file():
                if later:
                    raise ProviderError(
                        f"replay cache: the original entry {path.name} is missing but later version(s) {later} "
                        f"exist. Replay uses only the original entry; it does not guess which version a run used.")
                legacy = self._cache_path(self.cache_key(messages, sample_index, temperature, version=1))
                if legacy.is_file():
                    raise ProviderError(
                        f"replay cache version mismatch: this request was recorded as {legacy.name} under "
                        f"cache key version 1, but this code uses cache key version {CACHE_KEY_VERSION}. "
                        f"Old entries are not migrated; re-record with mode=live.")
                raise ProviderError(
                    f"replay cache miss: {path} not found (provider={self.base_url}, model={self.model}, "
                    f"temperature={eff_temp}, cache_key_version={CACHE_KEY_VERSION}). "
                    f"Record it first with mode=live.")
            entry = self._read_entry(path)
            if entry.get("cache_key_version") != CACHE_KEY_VERSION:
                raise ProviderError(
                    f"replay cache version mismatch: {path.name} has cache_key_version="
                    f"{entry.get('cache_key_version')!r}, but this code uses {CACHE_KEY_VERSION}. "
                    f"Re-record with mode=live.")
            if "response" not in entry:
                raise ProviderError(f"corrupt cache entry {path.name}: no 'response' field")
            record = {"cache_file": path.name, "cache_later_versions": later}
            if later:
                log.warning("replay: using the original entry %s; later version(s) %s exist", path.name, later)
            text = entry["response"]
            if _no_text(text):
                raise EmptyResponse(f"cached response in {path.name} {_no_text(text)}", record)
            return text, record

        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        body = {"model": self.model, "messages": messages, "temperature": eff_temp}
        resp = requests.post(f"{self.base_url}/chat/completions", json=body, headers=headers,
                             timeout=HTTP_TIMEOUT_S)
        resp.raise_for_status()
        try:
            text = resp.json()["choices"][0]["message"]["content"]
        except TypeError as e:                           # e.g. "choices": null; KeyError/IndexError pass through
            raise ValueError(f"unexpected response shape: {e}") from e
        if _no_text(text):
            raise EmptyResponse(f"message content {_no_text(text)}", {"cache_file": None, "cache_write": None})
        entry = {"key": key, "cache_key_version": CACHE_KEY_VERSION, "provider": self.base_url, "model": self.model, "temperature": eff_temp,
                 "messages": messages, "response": text,
                 "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        name, status = self._store(key, entry)
        return text, {"cache_file": name, "cache_write": status}

    # ---- bounded retry loop

    def _request_json(self, messages: list[dict], schema: dict, what: str, extra_check=None,
                      sample_index: int = 0, sample_temp: float | None = None):
        """sample_index and sample_temp are included in the cache key so each sample is stored separately."""
        attempts: list[dict] = []
        for attempt in range(1, MAX_RETRIES + 2):
            key = self.cache_key(messages, sample_index=sample_index, override_temperature=sample_temp)
            try:
                text, cache_record = self._fetch(messages, key, temperature=sample_temp, sample_index=sample_index)
            except ProviderError:
                raise                                    # incl. corrupt cache entries: never retried as transport
            except EmptyResponse as e:
                # Same prompt again, like a transport error; the empty reply is not cached (live).
                err = f"empty response: {e}"
                attempts.append({"attempt": attempt, "cache_key": key, "raw_sha256": None, "ok": False,
                                 "error": err, **e.record})
                log.warning("%s attempt %d/%d failed: %s", what, attempt, MAX_RETRIES + 1, err)
                continue
            except (requests.RequestException, KeyError, IndexError, ValueError) as e:
                err = f"transport error: {type(e).__name__}: {e}"
                waited = _rate_limit_wait(e, attempt) if attempt <= MAX_RETRIES else None
                attempts.append({"attempt": attempt, "cache_key": key, "raw_sha256": None, "ok": False,
                                 "error": err, "waited_s": waited, "cache_file": None})
                log.warning("%s attempt %d/%d failed: %s", what, attempt, MAX_RETRIES + 1, err)
                continue
            try:
                data, repairs = _parse_json(text)
                jsonschema.validate(data, schema)
                if extra_check:
                    extra_check(data)
            except (ValueError, jsonschema.ValidationError) as e:
                err = f"invalid response: {e.message if isinstance(e, jsonschema.ValidationError) else e}"
                attempts.append({"attempt": attempt, "cache_key": key, "raw_sha256": _sha256(text), "ok": False,
                                 "error": err, **cache_record})
                log.warning("%s attempt %d/%d failed: %s", what, attempt, MAX_RETRIES + 1, err)
                messages = messages + [
                    {"role": "assistant", "content": text},
                    {"role": "user", "content": f"That answer was invalid ({err}). "
                                                "Reply again with JSON only, in exactly the requested shape."}]
                continue
            attempts.append({"attempt": attempt, "cache_key": key, "raw_sha256": _sha256(text), "ok": True,
                             "error": None, "parse_repairs": repairs, **cache_record})
            if repairs:
                log.info("%s accepted with recorded parse repairs %s", what, repairs)
            return data, attempts          # attempts[-1] is the accepted response
        summary = "; ".join(f"#{a['attempt']}: {a['error']}" for a in attempts)
        raise ProviderError(f"{what}: no valid response after {MAX_RETRIES + 1} attempts ({summary})")

    # ---- interface

    def _diagnose_one(self, incident: dict, source_files: dict[str, str],
                      sample_index: int = 0) -> tuple[list[Cause], list[dict]]:
        """Run one diagnosis sample. Returns (causes_sorted_by_rank, attempts)."""
        def ranks_are_sequential(data):
            ranks = sorted(c["rank"] for c in data["causes"])
            if ranks != list(range(1, len(ranks) + 1)):
                raise ValueError(f"ranks must be 1..{len(ranks)}, got {ranks}")

        temp = self.sample_temperature if sample_index > 0 else None  # None → uses self.temperature in _fetch
        data, attempts = self._request_json(
            self.diagnosis_messages(incident, source_files), DIAGNOSIS_SCHEMA,
            f"diagnose[sample={sample_index}]", ranks_are_sequential,
            sample_index=sample_index, sample_temp=temp)
        # Only the five schema fields are read. Anything else a reply puts in a cause (a "confidence", or an injected
        # "approved": true) is ignored, as for patches, instead of crashing the run with TypeError (P06 test).
        causes = [Cause(**{k: c[k] for k in CAUSE_FIELDS}) for c in sorted(data["causes"], key=lambda c: c["rank"])]
        return causes, attempts

    def diagnose(self, incident: dict, source_files: dict[str, str]) -> Diagnosis:
        """Run self.n_samples diagnosis calls. For n_samples>1 the first sample uses self.temperature;
        subsequent samples use self.sample_temperature (configurable, default 0.7) to introduce variation.
        Agreement is defined as: the rank-1 cause.file is identical across all samples.
        samples_disagree is True when any sample's rank-1 file differs from the first sample's rank-1 file.
        When n_samples==1, samples_disagree is None (no comparison possible).
        All samples' rank-1 {file, line} are recorded in Diagnosis.samples for audit; the full per-sample
        causes list is in diagnosis.json but NOT in the evidence row (keep the row compact)."""
        all_causes, all_attempts, sample_records = [], [], []
        for i in range(self.n_samples):
            causes, attempts = self._diagnose_one(incident, source_files, sample_index=i)
            all_causes.append(causes)
            all_attempts.extend(attempts)
            rank1 = causes[0] if causes else None
            sample_records.append({"sample": i, "file": rank1.file if rank1 else None,
                                   "line": rank1.line if rank1 else None})
            log.info("diagnosis sample %d/%d: rank-1 file=%s", i + 1, self.n_samples,
                     rank1.file if rank1 else None)

        # primary result: first sample's causes (consistent, deterministic)
        primary_causes = all_causes[0]
        # agreement check: all rank-1 files must be the same
        if self.n_samples > 1:
            rank1_files = [s["file"] for s in sample_records]
            samples_disagree = len(set(rank1_files)) > 1
            if samples_disagree:
                log.warning("diagnosis samples disagree: rank-1 files = %s", rank1_files)
            else:
                log.info("diagnosis samples agree: rank-1 file = %s", rank1_files[0])
        else:
            samples_disagree = None

        return Diagnosis(causes=primary_causes, provider_mode=self.mode, model=self.model,
                         attempts=all_attempts, samples=sample_records,
                         samples_disagree=samples_disagree)

    def draft_patches(
        self,
        diagnosis: Diagnosis,
        source_files: dict[str, str],
        fault_id: str,
        n: int | None = 3,
        incident: dict | None = None,
    ) -> list[Patch]:
        n = 3 if n is None else n

        def at_most_n(data):
            if len(data["patches"]) > n:
                raise ValueError(f"asked for {n} patches, got {len(data['patches'])}")

        messages, scrubs = self._patch_prompt(diagnosis, source_files, n, incident)
        data, attempts = self._request_json(messages, PATCHES_SCHEMA, "draft_patches", at_most_n)
        if len(data["patches"]) < n:
            log.warning("draft_patches: asked for %d patches, model returned %d", n, len(data["patches"]))
        raw_sha = attempts[-1]["raw_sha256"]
        targets = {c.file for c in diagnosis.causes}
        patches = []
        first_with_diff: dict[str, str] = {}
        for i, p in enumerate(data["patches"], start=1):
            patch = apply_format_check(
                Patch(candidate_id="", diff=p["diff"], explanation=p["explanation"],
                      provider_mode=self.mode, model=self.model, attempts=attempts, raw_output_sha256=raw_sha,
                      candidate_id_version=CANDIDATE_ID_VERSION, patch_prompt_version=PATCH_PROMPT_VERSION,
                      prompt_scrubs=list(scrubs)),
                targets, source_files)
            # Content-addressed id (E8): the position keeps ids unique within the draft, sha8 of the gated diff
            # (the text the gates will see) ties the id to the content across runs.
            gated_sha = patch.diff_sha256
            if gated_sha is None:       # apply_format_check always sets it; same exception type as indexing None
                raise TypeError(f"patch {i}: apply_format_check left diff_sha256 unset")
            patch.candidate_id = f"{fault_id}-{self.mode}-{i}-{gated_sha[:8]}"
            first = first_with_diff.setdefault(gated_sha, patch.candidate_id)
            if first != patch.candidate_id:
                patch.duplicate_of = first
                log.warning("patch %s has the same gated diff as %s: kept, marked duplicate_of",
                            patch.candidate_id, first)
            if patch.format_status != "raw_valid":
                log.info("patch %s format %s (%s; rules %s)", patch.candidate_id, patch.format_status,
                         "; ".join(patch.format_problems), patch.normalizer_rules)
            patches.append(patch)
        return check_patches(patches, fault_id, self.repo)
