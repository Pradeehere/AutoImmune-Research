"""The worker loop survives a database error: it logs it, waits and claims again. --once and other errors still end it."""

import logging
import sys
from uuid import uuid4

import pytest
from psycopg import OperationalError

from pipeline import worker


def run_main(monkeypatch, tmp_path, outcomes, *extra_args):
    """Run worker.main() with every collaborator faked; work_once yields `outcomes` in order (values or exceptions)."""
    calls, sleeps = [], []

    def fake_work_once(queue, tenant, handlers):
        calls.append(tenant)
        outcome = outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    monkeypatch.setattr(worker.Persistence, "from_environment", staticmethod(lambda: object()))
    monkeypatch.setattr(worker, "Queue", lambda database: object())
    monkeypatch.setattr(worker, "read_registry", lambda path: {})        # no release target: no sweep
    monkeypatch.setattr(worker, "ArtifactStore", lambda path: object())
    monkeypatch.setattr(worker, "work_once", fake_work_once)
    monkeypatch.setattr(worker.time, "sleep", sleeps.append)
    monkeypatch.setattr(sys, "argv", ["worker", "--tenant", str(uuid4()), "--registry", str(tmp_path / "targets.json"),
                                      "--artifact-root", str(tmp_path), *extra_args])
    return worker.main, calls, sleeps


def test_a_database_error_is_logged_and_the_loop_claims_again(monkeypatch, tmp_path, caplog):
    outcomes = [OperationalError("connection timeout expired"), True, KeyboardInterrupt()]
    main, calls, sleeps = run_main(monkeypatch, tmp_path, outcomes)
    with caplog.at_level(logging.ERROR, logger="pipeline.worker"):
        assert main() == 130                               # stopped by the KeyboardInterrupt, not by the error
    assert len(calls) == 3
    assert sleeps == [worker.DATABASE_RETRY_S]             # one pause, after the error only
    record = next(r for r in caplog.records if "database error in the worker loop" in r.getMessage())
    assert record.exc_info is not None and "connection timeout expired" in str(record.exc_info[1])


def test_with_once_a_database_error_still_ends_the_worker(monkeypatch, tmp_path):
    main, calls, sleeps = run_main(monkeypatch, tmp_path, [OperationalError("connection timeout expired")], "--once")
    with pytest.raises(OperationalError):
        main()
    assert len(calls) == 1 and sleeps == []


def test_an_error_that_is_not_from_the_database_is_not_swallowed(monkeypatch, tmp_path):
    main, calls, sleeps = run_main(monkeypatch, tmp_path, [RuntimeError("handler bug"), True])
    with pytest.raises(RuntimeError, match="handler bug"):
        main()
    assert len(calls) == 1 and sleeps == []
