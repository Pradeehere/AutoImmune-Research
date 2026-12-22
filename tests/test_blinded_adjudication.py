import csv
import tempfile
from pathlib import Path
import pytest

from tools.blinded_adjudication import (
    generate_blinded_packages,
    evaluate_human_adjudication,
)


REPO_ROOT = Path(__file__).resolve().parents[1]


def test_generate_blinded_packages(tmp_path):
    # P01 (TESTS-TOOLING-5): the old version passed only handoff_dir, so generate_blinded_packages also rewrote the
    # tracked docs/research/BLINDED_REVIEW_PACK.csv of the live repository on every test run, and it asserted a
    # hard-coded 61 that depends on the live faults/ tree. The repository is now only read: the expected count is
    # computed from it, every output goes to tmp_path, and the tracked pack is checked to be untouched.
    pack = REPO_ROOT / "docs" / "research" / "BLINDED_REVIEW_PACK.csv"
    before = (pack.read_bytes(), pack.stat().st_mtime_ns) if pack.is_file() else None
    expected = len(list((REPO_ROOT / "faults").glob("F*/candidates/*.diff")))
    res = generate_blinded_packages(repo=REPO_ROOT, handoff_dir=tmp_path)
    assert res["candidate_count"] == expected
    assert res["reviewer_a_sheet"].exists()
    assert res["reviewer_b_sheet"].exists()
    assert res["master_pack"] == tmp_path / "BLINDED_REVIEW_PACK.csv" and res["master_pack"].exists()
    assert (tmp_path / "REVIEWER_INSTRUCTIONS.md").exists()
    ctx_files = list(res["context_dir"].glob("*.md"))
    assert len(ctx_files) == expected
    assert ((pack.read_bytes(), pack.stat().st_mtime_ns) if pack.is_file() else None) == before


def test_evaluate_adjudication_perfect_agreement():
    with tempfile.TemporaryDirectory() as tmp:
        path_a = Path(tmp) / "sheet_a.csv"
        path_b = Path(tmp) / "sheet_b.csv"

        rows = [
            {"blind_id": f"BLIND-{i:03d}", "deployment_verdict": "ACCEPT", "fixes_defect": "YES", "introduces_regression": "NO", "introduces_security_issue": "NO"}
            for i in range(10)
        ]

        def write(p, data):
            with open(p, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=["blind_id", "deployment_verdict", "fixes_defect", "introduces_regression", "introduces_security_issue"])
                w.writeheader()
                w.writerows(data)

        write(path_a, rows)
        write(path_b, rows)

        kappa_res, raw_agree, disagreements = evaluate_human_adjudication(path_a, path_b)
        assert raw_agree == 1.0
        assert len(disagreements) == 0


def test_evaluate_adjudication_with_disagreements():
    with tempfile.TemporaryDirectory() as tmp:
        path_a = Path(tmp) / "sheet_a.csv"
        path_b = Path(tmp) / "sheet_b.csv"

        rows_a = [
            {"blind_id": "BLIND-001", "deployment_verdict": "ACCEPT"},
            {"blind_id": "BLIND-002", "deployment_verdict": "REJECT"},
            {"blind_id": "BLIND-003", "deployment_verdict": "ESCALATE"},
            {"blind_id": "BLIND-004", "deployment_verdict": "ACCEPT"},
        ]
        rows_b = [
            {"blind_id": "BLIND-001", "deployment_verdict": "ACCEPT"},
            {"blind_id": "BLIND-002", "deployment_verdict": "ACCEPT"},  # disagreement
            {"blind_id": "BLIND-003", "deployment_verdict": "ESCALATE"},
            {"blind_id": "BLIND-004", "deployment_verdict": "REJECT"},  # disagreement
        ]

        def write(p, data):
            with open(p, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=["blind_id", "deployment_verdict"])
                w.writeheader()
                w.writerows(data)

        write(path_a, rows_a)
        write(path_b, rows_b)

        kappa_res, raw_agree, disagreements = evaluate_human_adjudication(path_a, path_b)
        assert raw_agree == 0.5
        assert len(disagreements) == 2
        assert {d["blind_id"] for d in disagreements} == {"BLIND-002", "BLIND-004"}


def test_evaluate_adjudication_incomplete_raises():
    with tempfile.TemporaryDirectory() as tmp:
        path_a = Path(tmp) / "sheet_a.csv"
        path_b = Path(tmp) / "sheet_b.csv"

        rows_a = [{"blind_id": "BLIND-001", "deployment_verdict": ""}]
        rows_b = [{"blind_id": "BLIND-001", "deployment_verdict": "ACCEPT"}]

        def write(p, data):
            with open(p, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=["blind_id", "deployment_verdict"])
                w.writeheader()
                w.writerows(data)

        write(path_a, rows_a)
        write(path_b, rows_b)

        with pytest.raises(ValueError, match="Incomplete reviews"):
            evaluate_human_adjudication(path_a, path_b)


# --------------------------------------------------------------------------- P01 regressions
# RESEARCH-TOOLS-10 / TESTS-TOOLING-5: generation must never write into the repository it reads; every test uses a
# fabricated repository in tmp_path (no dependency on the live faults/ tree, no write into docs/research/).
# RESEARCH-TOOLS-11: kappa only on complete matched pairs; explicit errors; undefined kappa reported as undefined.
import json  # noqa: E402

from tools import blinded_adjudication as ba  # noqa: E402


def fake_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    for fault, files in (("F01", ("correct.diff", "regressive.diff")), ("F06", ("correct.diff",))):
        cand = repo / "faults" / fault / "candidates"
        cand.mkdir(parents=True)
        (repo / "faults" / fault / "fault.json").write_text(json.dumps({"description": f"{fault} desc"}))
        for name in files:
            (cand / name).write_text(f"--- a/X.java\n+++ b/X.java\n@@ -1 +1 @@\n-{fault}{name}\n+fixed\n")
    (repo / "docs" / "research").mkdir(parents=True)
    return repo


def snapshot(root: Path) -> dict:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def test_generation_writes_only_into_the_given_output_dir(tmp_path):
    repo = fake_repo(tmp_path)
    before = snapshot(repo)
    out = tmp_path / "handoff"
    res = ba.generate_blinded_packages(repo=repo, handoff_dir=out)
    assert res["candidate_count"] == 3
    assert snapshot(repo) == before, "generate_blinded_packages wrote into the repository"
    assert (out / "BLINDED_REVIEW_PACK.csv").is_file()
    assert len(list((out / "candidates_context").glob("*.md"))) == 3


def test_generation_requires_an_explicit_output_dir(tmp_path):
    with pytest.raises((TypeError, ValueError)):
        ba.generate_blinded_packages(repo=fake_repo(tmp_path))


def test_generation_refuses_to_blank_filled_reviewer_sheets(tmp_path):
    repo, out = fake_repo(tmp_path), tmp_path / "handoff"
    ba.generate_blinded_packages(repo=repo, handoff_dir=out)
    sheet = out / "REVIEWER_A_SCORING_SHEET.csv"
    rows = list(csv.DictReader(sheet.open(encoding="utf-8", newline="")))
    rows[0]["deployment_verdict"] = "ACCEPT"
    with sheet.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    filled = sheet.read_bytes()
    with pytest.raises(FileExistsError):
        ba.generate_blinded_packages(repo=repo, handoff_dir=out)
    assert sheet.read_bytes() == filled


def write_sheet(path: Path, rows: list[dict]) -> Path:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["blind_id", "deployment_verdict"])
        w.writeheader()
        w.writerows(rows)
    return path


def sheet(tmp_path: Path, name: str, verdicts: dict) -> Path:
    return write_sheet(tmp_path / name, [{"blind_id": b, "deployment_verdict": v} for b, v in verdicts.items()])


def test_kappa_needs_the_same_ids_in_both_sheets(tmp_path):
    a = sheet(tmp_path, "a.csv", {"B1": "ACCEPT", "B2": "REJECT", "B3": "REJECT"})
    b = sheet(tmp_path, "b.csv", {"B1": "ACCEPT", "B2": "REJECT"})
    with pytest.raises(ValueError, match="B3"):
        ba.evaluate_human_adjudication(a, b)


def test_duplicate_blind_id_is_an_error(tmp_path):
    a = write_sheet(tmp_path / "a.csv", [{"blind_id": "B1", "deployment_verdict": "ACCEPT"},
                                         {"blind_id": "B1", "deployment_verdict": "REJECT"}])
    b = sheet(tmp_path, "b.csv", {"B1": "ACCEPT"})
    with pytest.raises(ValueError, match="duplicate"):
        ba.evaluate_human_adjudication(a, b)


def test_invalid_verdict_is_an_error(tmp_path):
    a = sheet(tmp_path, "a.csv", {"B1": "ACCEPT", "B2": "LGTM"})
    b = sheet(tmp_path, "b.csv", {"B1": "ACCEPT", "B2": "REJECT"})
    with pytest.raises(ValueError, match="LGTM"):
        ba.evaluate_human_adjudication(a, b)


def test_single_shared_category_reports_undefined_kappa(tmp_path):
    a = sheet(tmp_path, "a.csv", {f"B{i}": "ACCEPT" for i in range(5)})
    b = sheet(tmp_path, "b.csv", {f"B{i}": "ACCEPT" for i in range(5)})
    kappa, raw, dis = ba.evaluate_human_adjudication(a, b)
    assert raw == 1.0 and dis == [] and kappa.kappa is None and kappa.ci_lower is None


def test_master_pack_ids_must_all_be_rated(tmp_path):
    master = sheet(tmp_path, "master.csv", {"B1": "", "B2": "", "B3": ""})
    a = sheet(tmp_path, "a.csv", {"B1": "ACCEPT", "B2": "REJECT"})
    b = sheet(tmp_path, "b.csv", {"B1": "ACCEPT", "B2": "REJECT"})
    with pytest.raises(ValueError, match="B3"):
        ba.evaluate_human_adjudication(a, b, master_csv=master)


def test_instructions_state_the_computed_candidate_and_fault_counts(tmp_path):
    out = tmp_path / "handoff"
    ba.generate_blinded_packages(repo=fake_repo(tmp_path), handoff_dir=out)
    text = (out / "REVIEWER_INSTRUCTIONS.md").read_text(encoding="utf-8")
    assert "3 candidate patches for 2 fault scenarios" in text and "12 fault scenarios" not in text


def test_sheets_saved_by_excel_with_a_byte_order_mark_are_read(tmp_path):
    # Excel's "CSV UTF-8" adds a byte order mark. Read as plain utf-8 it became part of the first column name, so a
    # master pack whose first column is blind_id was refused ("no blind_id column"), and a filled sheet whose first
    # column is a reviewer field did not count as filled and could be blanked by a new generation.
    def with_bom(path: Path) -> Path:
        path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
        return path

    master = with_bom(sheet(tmp_path, "master.csv", {"B1": "", "B2": ""}))
    a = with_bom(sheet(tmp_path, "a.csv", {"B1": "ACCEPT", "B2": "REJECT"}))
    b = with_bom(sheet(tmp_path, "b.csv", {"B1": "ACCEPT", "B2": "ESCALATE"}))
    kappa, raw, dis = ba.evaluate_human_adjudication(a, b, master_csv=master)
    assert raw == 0.5 and [d["blind_id"] for d in dis] == ["B2"]

    filled = tmp_path / "filled.csv"
    with open(filled, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["deployment_verdict", "blind_id"])
        w.writeheader()
        w.writerow({"deployment_verdict": "ACCEPT", "blind_id": "B1"})
    assert ba._has_reviewer_input(filled)
