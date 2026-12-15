"""tools/claim_ledger.py (RESEARCH-TOOLS-16): no "corrected" without evidence; explicit output path. No network."""
import csv
import json
import shutil
import subprocess

import pytest

from tools import claim_ledger as cl


def item(cid, verdict="imprecise", status="confirmed", quote="The pilot has 100 units", doc="README"):
    return [doc, {"_id": cid, "location": "l1", "quote": quote, "verdict": verdict, "_status": status,
                  "evidence": "results/units.csv"}]


def test_flagged_claim_without_resolution_note_is_not_corrected():
    res, note = cl.resolution(item("C001")[1], {})
    assert res != "corrected" and res == "unresolved"


def test_correction_needs_the_quote_to_be_gone_from_the_document():
    it = item("C001")[1]
    notes = {"C001": "document corrected after the audit"}
    audited = "Intro. The pilot has 100 units. More."
    res, _ = cl.resolution(it, notes, doc_text="Intro. The pilot has 100 units. More.", base_text=audited)
    assert res == "correction_not_evident"
    # RT-REV-4: "corrected" now also needs the audited version (base_text) to have contained the quote; without it
    # the same call is correction_not_evident (audit_base_unavailable), so the audited text is passed here.
    res, _ = cl.resolution(it, notes, doc_text="Intro. The pilot has 99 units. More.", base_text=audited)
    assert res == "corrected"
    assert cl.resolution(it, notes, doc_text="Intro. The pilot has 99 units. More.")[0] == "correction_not_evident"
    assert cl.resolution(it, {"C001": "kept: wording is fine"}, doc_text="")[0] == "kept"
    assert cl.resolution(item("C002", verdict="supported", status=None)[1], {})[0] == "supported"
    assert cl.resolution(item("C003", status="refuted")[1], {})[0] == "flag_refuted"
    assert cl.resolution(item("C004", status="pending")[1], {})[0] == "pending"


def test_main_writes_to_the_given_output_and_checks_documents(tmp_path):
    root = tmp_path / "repo"
    (root / "docs" / "audit").mkdir(parents=True)
    (root / "results").mkdir()
    (root / "results" / "units.csv").write_text("a,b\n", encoding="utf-8")
    (root / "README.md").write_text("The pilot has 100 units.\n", encoding="utf-8")
    audit = root / "docs" / "audit" / "claim_audit.json"
    audit.write_text(json.dumps({"claims": [item("C001"), item("C002", quote="gone"),
                                            item("C003", verdict="supported", status=None)],
                                 "resolutions": {"C001": "document corrected", "C002": "document corrected"}}))
    out = tmp_path / "scratch" / "ledger.csv"
    # RT-REV-4: the audited version of README (both quotes present) is given with --base-dir; C002's quote "gone" is
    # in it and absent now, so it is corrected. Without an audited base it would be audit_base_unavailable.
    audited = tmp_path / "audited"
    audited.mkdir()
    (audited / "README.md").write_text("The pilot has 100 units. This sentence is gone.\n", encoding="utf-8")
    assert cl.main(["--root", str(root), "--audit", str(audit), "--out", str(out), "--base-dir", str(audited)]) == 0
    rows = list(csv.DictReader(out.open(encoding="utf-8", newline="")))
    assert [r["resolution"] for r in rows] == ["correction_not_evident", "corrected", "supported"]
    assert rows[0]["evidence_files"] == "results/units.csv"
    assert not (root / "docs" / "claim_ledger.csv").exists()


# RT-REV-4: the audit quotes are not always verbatim. A quote that was already absent from the audited version of the
# document is absent "now" too, which is no evidence of an edit. "corrected" needs the quote present at the audit's
# base and absent now.
NOTE = {"C001": "document corrected after the audit (commit after 57b422b)"}


def test_quote_absent_before_and_after_is_never_verbatim_not_corrected():
    it = item("C001", quote="Our key finding: overfitting patches pass every gate.")[1]
    base = "Our key finding: wrong patches can pass every gate."
    now = "Our key finding: wrong patches can pass every gate, in the scripted cohort."
    res, _, check = cl.resolve(it, NOTE, doc_text=now, base_text=base)
    assert (res, check) == ("correction_not_evident", "quote_never_verbatim")


def test_quote_present_at_audit_base_and_gone_now_is_corrected():
    it = item("C001")[1]
    res, _, check = cl.resolve(it, NOTE, doc_text="The pilot has 99 units.", base_text="The pilot has 100 units.")
    assert (res, check) == ("corrected", "quote_removed_since_audit")
    res, _, check = cl.resolve(it, NOTE, doc_text="The pilot has 100 units.", base_text="The pilot has 100 units.")
    assert (res, check) == ("correction_not_evident", "quote_still_present")
    res, _, check = cl.resolve(it, NOTE, doc_text="The pilot has 99 units.", base_text=None)
    assert (res, check) == ("correction_not_evident", "audit_base_unavailable")


def test_audit_base_commit_is_taken_from_the_resolution_note():
    assert cl.audit_base_ref("document corrected after the audit (commit after 57b422b); a few were") == "57b422b"
    assert cl.audit_base_ref("document corrected") is None


def test_main_reads_the_audited_documents_from_base_dir(tmp_path):
    root, base = tmp_path / "repo", tmp_path / "audited"
    (root / "docs" / "audit").mkdir(parents=True)
    base.mkdir()
    (root / "README.md").write_text("The pilot has 99 units. Wrong patches can pass every gate.\n", encoding="utf-8")
    (base / "README.md").write_text("The pilot has 100 units. Wrong patches can pass every gate.\n", encoding="utf-8")
    audit = root / "docs" / "audit" / "claim_audit.json"
    audit.write_text(json.dumps({"claims": [item("C001"), item("C002", quote="Overfitting patches pass every gate")],
                                 "resolutions": {"C001": "document corrected", "C002": "document corrected"}}))
    out = tmp_path / "scratch" / "ledger.csv"
    assert cl.main(["--root", str(root), "--audit", str(audit), "--out", str(out), "--base-dir", str(base)]) == 0
    rows = list(csv.DictReader(out.open(encoding="utf-8", newline="")))
    assert [(r["resolution"], r["resolution_check"]) for r in rows] == [
        ("corrected", "quote_removed_since_audit"), ("correction_not_evident", "quote_never_verbatim")]
    assert all(r["audit_base"] == f"dir:{base}" for r in rows)


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_main_reads_the_audited_documents_from_the_git_commit_in_the_note(tmp_path):
    root = tmp_path / "repo"
    (root / "docs" / "audit").mkdir(parents=True)
    git = ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
    subprocess.run([*git, "init", "-q"], check=True)
    (root / "README.md").write_text("The pilot has 100 units.\n", encoding="utf-8")
    subprocess.run([*git, "add", "README.md"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "audited"], check=True)
    sha = subprocess.run([*git, "rev-parse", "--short=7", "HEAD"], check=True, capture_output=True,
                         text=True).stdout.strip()
    (root / "README.md").write_text("The pilot has 99 units.\n", encoding="utf-8")
    audit = root / "docs" / "audit" / "claim_audit.json"
    audit.write_text(json.dumps({"claims": [item("C001"), item("C002", quote="never there")],
                                 "resolutions": {"C001": f"document corrected (commit after {sha})",
                                                 "C002": f"document corrected (commit after {sha})"}}))
    out = tmp_path / "ledger.csv"
    assert cl.main(["--root", str(root), "--audit", str(audit), "--out", str(out)]) == 0
    rows = list(csv.DictReader(out.open(encoding="utf-8", newline="")))
    assert [r["resolution_check"] for r in rows] == ["quote_removed_since_audit", "quote_never_verbatim"]
    assert rows[0]["audit_base"] == f"git:{sha}"
