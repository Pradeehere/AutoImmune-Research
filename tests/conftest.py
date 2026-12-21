"""For every test: the records of real runs are read-only. A test that forgets to redirect a folder fails here instead of
adding its made-up events to the evidence (this happened once, on 21 December 2026)."""
from pathlib import Path

import pytest

from pipeline import record, recovery

REAL = [p.resolve() for p in (record.REPO / "runs", record.REPO / record.LAB, record.REPO / "post_freeze")]


@pytest.fixture(autouse=True)
def real_run_records_are_read_only(monkeypatch):
    write = recovery._write_atomic

    def guarded(path: Path, value: dict) -> None:
        if any(Path(path).resolve().is_relative_to(folder) for folder in REAL):
            pytest.fail(f"a test tried to write {path}, the record of a real run")
        write(path, value)

    monkeypatch.setattr(recovery, "_write_atomic", guarded)
