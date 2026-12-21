"""The worker loop survives a database error: it logs it, waits and claims again. --once and other errors still end it."""

import logging
import sys
from types import SimpleNamespace
from uuid import uuid4

import pytest
from psycopg import OperationalError

from pipeline import jobs, worker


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


def test_the_pause_doubles_up_to_the_limit_and_resets_once_the_database_answers(monkeypatch, tmp_path, caplog):
    outage = [OperationalError(f"connection timeout expired {n}") for n in range(1, 7)]
    outcomes = [*outage, True, OperationalError("connection timeout expired again"), KeyboardInterrupt()]
    main, calls, sleeps = run_main(monkeypatch, tmp_path, outcomes)
    with caplog.at_level(logging.WARNING, logger="pipeline.worker"):
        assert main() == 130
    assert len(calls) == 9
    assert sleeps == [5, 10, 20, 40, 60, 60, 5]            # doubling, capped at 60 s, back to 5 s after a success
    messages = [r.getMessage() for r in caplog.records]
    tracebacks = [r for r in caplog.records if r.exc_info is not None]
    assert len(tracebacks) == 2                            # one per outage: the first error of each run of errors
    assert "connection timeout expired 1" in str(tracebacks[0].exc_info[1])
    assert "connection timeout expired again" in str(tracebacks[1].exc_info[1])
    assert [m for m in messages if "in a row in the worker loop" in m] == [
        f"database error {n} in a row in the worker loop: connection timeout expired {n}; retrying in {s} s"
        for n, s in [(2, 10), (3, 20), (4, 40), (5, 60), (6, 60)]]
    assert [m for m in messages if "reached the database again" in m] == [
        "worker loop reached the database again after 6 errors in a row"]
    assert (worker.DATABASE_RETRY_S, worker.DATABASE_RETRY_MAX_S) == (5, 60)  # the values the schedule above assumes


def test_a_database_error_while_saving_a_result_does_not_end_the_worker(monkeypatch, tmp_path, caplog):
    """The real work_once: the handler ran, then finish() fails. The worker keeps going; the job's lease expires."""
    handled, finishes = [], []
    claim = SimpleNamespace(id=uuid4(), fence=uuid4(), kind="target.validate", payload={"p": 1})

    class FakeQueue:
        lease_seconds = 30                                 # heartbeat every 10 s: never reached in this test

        def __init__(self):
            self.claims = [claim, KeyboardInterrupt()]

        def claim(self, tenant):
            outcome = self.claims.pop(0)
            if isinstance(outcome, BaseException):
                raise outcome
            return outcome

        def heartbeat(self, tenant, claim):
            raise AssertionError("no heartbeat expected")

        def finish(self, tenant, claim, report, failure=None):
            finishes.append((claim.id, report, failure))
            raise OperationalError("server closed the connection unexpectedly")

    def fake_validation_handler(registry, store):
        def validate(payload):
            handled.append(payload)
            return {"verdict": "pass"}
        return validate

    main, calls, sleeps = run_main(monkeypatch, tmp_path, [])
    monkeypatch.setattr(worker, "work_once", jobs.work_once)  # undo the fake: run the real claim/handler/finish path
    monkeypatch.setattr(worker, "Queue", lambda database: FakeQueue())
    monkeypatch.setattr(worker, "validation_handler", fake_validation_handler)
    with caplog.at_level(logging.ERROR, logger="pipeline.worker"):
        assert main() == 130                               # ended by the second claim's KeyboardInterrupt
    assert handled == [{"p": 1}]                           # the handler ran once
    assert finishes == [(claim.id, {"verdict": "pass"}, None)]  # the result save was tried once and failed
    assert sleeps == [worker.DATABASE_RETRY_S]
    record = next(r for r in caplog.records if "database error in the worker loop" in r.getMessage())
    assert "server closed the connection unexpectedly" in str(record.exc_info[1])


def test_every_job_sees_the_registry_as_its_tenant_may_use_it(monkeypatch, tmp_path):
    seen = []
    main, calls, sleeps = run_main(monkeypatch, tmp_path, [True], "--once")
    monkeypatch.setattr(worker, "read_registry", lambda path: {"stock-lab": SimpleNamespace(release="lab")})
    monkeypatch.setattr(worker, "sweep_orphaned", lambda *a: [])
    monkeypatch.setattr(worker, "validation_handler", lambda registry, store: seen.append(registry))
    monkeypatch.setattr(worker, "release_handler", lambda database, tenant, registry, *a: seen.append(registry))
    assert main() == 0
    assert len(seen) == 2 and all(isinstance(registry, worker.TenantRegistry) for registry in seen)
    assert {registry.tenant for registry in seen} == set(calls)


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
