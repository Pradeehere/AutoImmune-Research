"""tools/gen_diffs.py: the published diffs of F01, F04 and F06 can be rebuilt, and nothing is lost when they can't."""
import shutil
from pathlib import Path

import pytest

from tools import gen_diffs

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def repo(tmp_path, monkeypatch):
    shutil.copytree(ROOT / "app" / "src", tmp_path / "app" / "src")
    for fault in gen_diffs.FAULTS:
        shutil.copytree(ROOT / "faults" / fault, tmp_path / "faults" / fault, ignore=shutil.ignore_patterns("hidden_tests"))
    monkeypatch.setattr(gen_diffs, "REPO", tmp_path)
    return tmp_path


def content(repo):
    return {p.relative_to(repo).as_posix(): p.read_bytes() for p in (repo / "faults").rglob("*") if p.is_file()}


def test_the_published_diffs_are_what_the_tool_builds_and_comparing_writes_nothing(repo, capsys):
    before = content(repo)
    assert gen_diffs.main([]) == 0 and "DIFFERENT" not in capsys.readouterr().out
    assert content(repo) == before


def test_a_file_that_differs_is_named_and_replaced_only_when_asked(repo, capsys):
    path = repo / "faults" / "F06" / "candidates" / "correct.diff"
    before = path.read_bytes()
    path.write_bytes(b"something else\n")
    assert gen_diffs.main([]) == 1 and path.read_bytes() == b"something else\n"
    assert "faults/F06/candidates/correct.diff: 2 changed lines, DIFFERENT" in capsys.readouterr().out
    assert gen_diffs.main(["--write"]) == 0
    assert path.read_bytes().replace(b"\r\n", b"\n") == before.replace(b"\r\n", b"\n")


def test_an_edit_that_no_longer_fits_the_service_leaves_every_file_in_place(repo):
    service = repo / gen_diffs.SVC
    service.write_text(service.read_text(encoding="utf-8").replace("RoundingMode.HALF_UP)", "RoundingMode.HALF_DOWN)"),
                       encoding="utf-8", newline="\n")
    before = content(repo)
    with pytest.raises(SystemExit, match="expected exactly 1 match"):
        gen_diffs.main(["--write"])
    assert content(repo) == before
