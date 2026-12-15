"""Build docs/claim_ledger.csv from the saved claim-audit results.

Input:  docs/audit/claim_audit.json  (every factual claim extracted from the submission documents, each checked
        against raw evidence by an independent checker; every flagged claim re-checked by two more checkers).
Output: docs/claim_ledger.csv (or --out PATH) with one row per claim: document, location, claim, audit verdict,
        resolution, the document check behind it, evidence files named by the checker that exist in the repository,
        and their SHA-256 (first 16 hex).

Resolutions:
  supported               the checker found the claim supported by the cited evidence
  flag_refuted            flagged, but both re-checkers found the claim correct
  corrected               flagged and confirmed (or disputed and accepted), a resolution note records a correction,
                          the quoted claim text WAS in the audited version of the document (the audit's base) AND is
                          no longer in the current document (resolution_check quote_removed_since_audit)
  correction_not_evident  a note says corrected, but there is no evidence of the edit; resolution_check says why:
                          quote_still_present, quote_never_verbatim (the audit quote was a paraphrase: absent before
                          and after, so its absence proves nothing), audit_base_unavailable, document_unreadable,
                          no_quote_to_check
  kept                    flagged but kept after review (reason in the resolution note)
  unresolved              flagged and confirmed/disputed, but no resolution note was recorded
  pending                 not re-checked
The audited version of each document (the audit's base) is read from --base-dir DIR (same relative paths), else with
`git show <ref>:<path>` where ref is --base-ref, else the audit JSON's "base_commit", else the commit a claim's
resolution note names ("... commit after 57b422b"). The column audit_base records which one was used.

LEDGER_VERSION 3 (P01 review RT-REV-4): version 1 recorded every flagged claim without a "kept" note as "corrected",
with a default note when none existed, and never looked at the document; version 2 checked only that the quote was
absent now, so a paraphrased quote (never verbatim) counted as corrected.

Usage: python tools/claim_ledger.py [--out PATH] [--audit PATH] [--root DIR] [--base-dir DIR | --base-ref REF]
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AUDIT = ROOT / "docs" / "audit" / "claim_audit.json"
OUT = ROOT / "docs" / "claim_ledger.csv"
LEDGER_VERSION = 3
BASE_REF_RE = re.compile(r"\bafter ([0-9a-f]{7,40})\b")
DOCS = {"README": "README.md", "REPORT": "docs/PROJECT_REPORT.md", "DEMO": "docs/DEMO.md",
        "SUBMISSION": "SUBMISSION.md", "ACCEPTANCE": "docs/audit/acceptance.json", "PROTOCOL": "docs/protocol_v1.md"}
PATH_RE = re.compile(r"(?:runs|results|pipeline|tools|tests|faults|config|docs|app|cache)/[A-Za-z0-9_.\-/<>*]+")


def evidence_files(text: str, limit: int = 4, root: Path = ROOT) -> list[str]:
    found: list[str] = []
    for m in PATH_RE.findall(text or ""):
        m = m.rstrip(".,;:)'\"")
        if any(ch in m for ch in "<>*"):
            continue
        p = Path(root) / m
        if p.is_file() and m not in found:
            found.append(m)
        if len(found) >= limit:
            break
    return found


def sha16(rel: str, root: Path = ROOT) -> str:
    return hashlib.sha256((Path(root) / rel).read_bytes()).hexdigest()[:16]


def _normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def audit_base_ref(note: str | None) -> str | None:
    """The commit a resolution note names as the audited state ("... commit after 57b422b ..."), or None."""
    m = BASE_REF_RE.search(note or "")
    return m.group(1) if m else None


def resolution(item: dict, resolutions: dict, doc_text: str | None = None,
               base_text: str | None = None) -> tuple[str, str]:
    """(resolution, note). doc_text: the current document text; base_text: the audited version (None: could not be
    read). A flagged claim is "corrected" only with a recorded resolution note AND evidence of the edit: the quote was
    in the audited version and is gone now."""
    res, note, _check = resolve(item, resolutions, doc_text, base_text)
    return res, note


def resolve(item: dict, resolutions: dict, doc_text: str | None = None,
            base_text: str | None = None) -> tuple[str, str, str]:
    """(resolution, note, resolution_check)."""
    if item.get("verdict") == "supported":
        return "supported", "", "not_needed"
    st = item.get("_status")
    note = resolutions.get(item.get("_id"), "")
    if st == "refuted":
        return "flag_refuted", "both re-checkers found the claim correct", "not_needed"
    if st == "pending":
        return "pending", "", "not_needed"
    if note.startswith("kept"):
        return "kept", note, "not_needed"
    if not note:
        return "unresolved", "flagged and confirmed or disputed; no resolution recorded", "no_note"
    quote = _normalise(item.get("quote", ""))
    if not quote:
        return "correction_not_evident", note, "no_quote_to_check"
    if doc_text is None:
        return "correction_not_evident", note, "document_unreadable"
    if quote in _normalise(doc_text):
        return "correction_not_evident", note, "quote_still_present"
    if base_text is None:
        return "correction_not_evident", note, "audit_base_unavailable"
    if quote not in _normalise(base_text):
        return "correction_not_evident", note, "quote_never_verbatim"
    return "corrected", note, "quote_removed_since_audit"


def _read_doc(root: Path, doc: str, cache: dict) -> str | None:
    if doc not in cache:
        path = Path(root) / DOCS.get(doc, doc)
        try:
            cache[doc] = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            cache[doc] = None
    return cache[doc]


def _git_show(root: Path, ref: str, rel: str) -> str | None:
    """File content at a commit, or None when git, the commit or the path is unavailable (never guessed)."""
    try:
        r = subprocess.run(["git", "-C", str(root), "show", f"{ref}:{rel}"], capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0:
        return None
    try:
        return r.stdout.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _read_base(root: Path, doc: str, note: str, cache: dict, base_dir: Path | None = None,
               base_ref: str | None = None) -> tuple[str, str | None]:
    """(audit_base label, audited document text or None)."""
    rel = DOCS.get(doc, doc)
    if base_dir is not None:
        key = f"dir:{base_dir}"
        if (key, rel) not in cache:
            try:
                cache[(key, rel)] = (Path(base_dir) / rel).read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                cache[(key, rel)] = None
        return key, cache[(key, rel)]
    ref = base_ref or audit_base_ref(note)
    if not ref:
        return "", None
    key = f"git:{ref}"
    if (key, rel) not in cache:
        cache[(key, rel)] = _git_show(root, ref, rel)
    return key, cache[(key, rel)]


def build_rows(data: dict, root: Path = ROOT, base_dir: Path | None = None,
               base_ref: str | None = None) -> list[dict]:
    resolutions = data.get("resolutions", {})
    base_ref = base_ref or data.get("base_commit")
    docs: dict[str, str | None] = {}
    bases: dict = {}
    rows = []
    for i, (doc, item) in enumerate(data["claims"], 1):
        note = resolutions.get(item.get("_id"), "")
        base_label, base_text = _read_base(root, doc, note, bases, base_dir, base_ref)
        res, note, check = resolve(item, resolutions, _read_doc(root, doc, docs), base_text)
        files = evidence_files(item.get("evidence", ""), root=root)
        rows.append({
            "claim_id": f"C{i:03d}", "document": DOCS.get(doc, doc), "location": item.get("location", ""),
            "claim": item.get("quote", ""), "audit_verdict": item.get("verdict", ""),
            "recheck": item.get("_status", "") if item.get("verdict") != "supported" else "",
            "resolution": res, "resolution_note": note, "resolution_check": check,
            "audit_base": base_label if check not in ("not_needed", "no_note") else "",
            "evidence_files": ";".join(files), "evidence_sha256_16": ";".join(sha16(f, root) for f in files),
            "ledger_version": LEDGER_VERSION,
        })
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build the claim ledger CSV from docs/audit/claim_audit.json.")
    ap.add_argument("--root", type=Path, default=ROOT, help="repository root (documents and evidence files)")
    ap.add_argument("--audit", type=Path, default=None, help="claim audit JSON (default: <root>/docs/audit/...)")
    ap.add_argument("--out", type=Path, default=None, help="output CSV (default: <root>/docs/claim_ledger.csv)")
    base = ap.add_mutually_exclusive_group()
    base.add_argument("--base-dir", type=Path, default=None,
                      help="directory holding the audited versions of the documents (same relative paths)")
    base.add_argument("--base-ref", default=None,
                      help="git commit of the audited documents (default: the audit's base_commit, else the commit "
                           "named in each resolution note)")
    a = ap.parse_args(argv)
    root = a.root.resolve()
    audit = a.audit or root / "docs" / "audit" / "claim_audit.json"
    out = a.out or root / "docs" / "claim_ledger.csv"
    data = json.loads(Path(audit).read_text(encoding="utf-8"))
    rows = build_rows(data, root, base_dir=a.base_dir, base_ref=a.base_ref)
    if not rows:
        print(f"no claims in {audit}", file=sys.stderr)
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    counts: dict[str, int] = {}
    for r in rows:
        counts[r["resolution"]] = counts.get(r["resolution"], 0) + 1
    checks: dict[str, int] = {}
    for r in rows:
        if r["resolution"] == "correction_not_evident":
            checks[r["resolution_check"]] = checks.get(r["resolution_check"], 0) + 1
    print(f"{len(rows)} claims -> {out}: {counts}; correction_not_evident by check: {checks}; "
          f"audit bases: {sorted({r['audit_base'] for r in rows if r['audit_base']})}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
