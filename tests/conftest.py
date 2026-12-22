"""For every test: the records of real runs are read-only. A test that forgets to redirect a folder fails here instead of
adding its made-up events to the evidence (this happened once, on 21 December 2026).

With AUTOIMMUNE_REQUIRE_ALL=1 a Docker test that skips because something is missing (Docker, an image, the Maven volume,
the database) fails: a job that promises to have them must not turn green without having tested anything."""
import os
import sys

import pytest

from pipeline import record

REAL = tuple(os.path.normcase(os.path.abspath(record.REPO / name)) for name in ("results", "runs", record.LAB, "post_freeze"))
WRITING = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
blocked: list[str] = []                   # what the running test tried; also from a thread or behind a broad except


def _real(path) -> bool:
    if not isinstance(path, (str, bytes, os.PathLike)):                       # an open file, by number
        return False
    full = os.path.normcase(os.path.abspath(os.fsdecode(path)))
    return any(full == folder or full.startswith(folder + os.sep) for folder in REAL)


def _written(event: str, args: tuple) -> tuple:
    """The paths that an audit event of Python is about to change."""
    if event == "open":
        return args[:1] if isinstance(args[2], int) and args[2] & WRITING else ()
    if event in ("os.rename", "os.link", "os.symlink"):                       # os.replace reports os.rename
        return args[:2]
    if event in ("os.remove", "os.rmdir", "os.truncate"):
        return args[:1]
    if event == "os.mkdir" and not os.path.isdir(args[0]):                    # mkdir(exist_ok=True) changes nothing
        return args[:1]
    return ()


def _guard(event: str, args: tuple) -> None:
    for path in _written(event, args):
        if _real(path):
            blocked.append(os.fsdecode(path))
            pytest.fail(f"a test tried to write {os.fsdecode(path)}, the record of a real run")


sys.addaudithook(_guard)                  # every way to write in this process, not only the pipeline's own functions


@pytest.fixture(autouse=True)
def real_run_records_are_read_only():
    blocked.clear()
    yield blocked
    if blocked:
        pytest.fail(f"a test tried to write {', '.join(blocked)}, the record of a real run")


# The one skip of a Docker test that says something about the network of the host and not about a missing requirement.
DELIBERATE = ("host has no internet access; control not possible",)


def missing_requirement(item, report) -> str | None:
    """Why a skipped Docker test counts as a failure, or None: a condition written on the test itself (skipif) is meant."""
    if not report.skipped or hasattr(report, "wasxfail") or item.get_closest_marker("docker") is None:
        return None
    reason = str(report.longrepr[2] if isinstance(report.longrepr, tuple) else report.longrepr).removeprefix("Skipped: ")
    meant = {mark.kwargs.get("reason") for name in ("skip", "skipif") for mark in item.iter_markers(name)}
    return None if reason in meant or reason in DELIBERATE else reason


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    report = (yield).get_result()
    if os.environ.get("AUTOIMMUNE_REQUIRE_ALL") == "1" and (reason := missing_requirement(item, report)):
        report.outcome = "failed"
        report.longrepr = f"AUTOIMMUNE_REQUIRE_ALL=1, but this test could not run: {reason}"
