"""work_once keeps renewing a lease through a transient database error and reports a result it could not record."""

import logging
import time
from types import SimpleNamespace
from uuid import uuid4

from pipeline.jobs import work_once


class FakeQueue:
    lease_seconds = 0.15                                   # renewals every 0.05 s

    def __init__(self, heartbeats, recorded=True):
        self.heartbeats = list(heartbeats)                 # per call: True, False, or an exception to raise
        self.recorded = recorded
        self.calls = 0
        self.finished = []

    def claim(self, tenant):
        return SimpleNamespace(id=uuid4(), kind="example", payload={"input": 1}, fence=1)

    def heartbeat(self, tenant, claim):
        self.calls += 1
        outcome = self.heartbeats.pop(0) if self.heartbeats else True
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    def finish(self, tenant, claim, report, failure=None):
        self.finished.append((report, failure))
        return self.recorded


def job_until(queue, renewals, then=0.0):
    """A job that runs until its lease was renewed that often: a fixed time is too short on a busy computer."""
    def run(data):
        deadline = time.monotonic() + 30
        while queue.calls < renewals and time.monotonic() < deadline:
            time.sleep(0.01)
        time.sleep(then)
        return {"output": data["input"]}
    return run


def test_a_failed_heartbeat_is_retried_and_logged(caplog):
    queue = FakeQueue([OSError("connection timed out")])
    with caplog.at_level(logging.WARNING, logger="pipeline.jobs"):
        assert work_once(queue, uuid4(), {"example": job_until(queue, 3)})
    assert queue.calls >= 3                                 # the renewals went on after the error
    assert queue.finished == [({"output": 1}, None)]
    failure = [r for r in caplog.records if "heartbeat failed" in r.getMessage()]
    assert failure and failure[0].exc_info and "connection timed out" in str(failure[0].exc_info[1])


def test_a_lost_lease_stops_renewals_and_an_unrecorded_result_is_reported(caplog):
    queue = FakeQueue([False], recorded=False)
    with caplog.at_level(logging.WARNING, logger="pipeline.jobs"):
        assert work_once(queue, uuid4(), {"example": job_until(queue, 1, then=0.3)})
    assert queue.calls == 1
    messages = [r.getMessage() for r in caplog.records]
    assert any("lease lost" in m for m in messages)
    assert any("result not recorded" in m for m in messages)


def test_a_report_that_cannot_be_stored_fails_the_job_and_the_worker_goes_on(caplog):
    class Strict(FakeQueue):
        def finish(self, tenant, claim, report, failure=None):
            super().finish(tenant, claim, report, failure)
            if report is not None:
                raise ValueError("Exceeds the limit (4300 digits) for integer string conversion")
            return True
    queue = Strict([])
    with caplog.at_level(logging.ERROR, logger="pipeline.jobs"):
        assert work_once(queue, uuid4(), {"example": lambda data: {"tests": 1}})
    assert queue.finished == [({"tests": 1}, None), (None, "ReportNotStorable")]
    assert "cannot be stored" in caplog.text
