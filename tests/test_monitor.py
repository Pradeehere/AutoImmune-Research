"""The active monitor (pipeline/monitor.py) against a simulated service: what fires, what must not, and that a
measurement that could not be made is reported instead of being taken for a good one."""
import json
import re
from pathlib import Path

import pytest
import requests

from pipeline import detector, experiments
from pipeline.monitor import Monitor, MonitorError
from pipeline.sandbox import Exec

CFG = {"host_port": 18080, "latency_limit_ms": 2000, "poll_interval_s": 5, "consecutive_failures": 2}
EXP = experiments.load("faults-v3")
TOTAL, SEARCH = "/api/orders/{id}/total", "/api/orders/search"


class Resp:
    def __init__(self, status, text=""):
        self.status_code, self.text = status, text


class Service:
    """Answers like order-service and keeps the two metrics the monitor reads. Times are per request in ms."""

    def __init__(self, total_ms=5.0, search_ms=4.0, leak=0.0, wrong_every=0, metrics=True, factor=1.0):
        self.ms = {TOTAL: total_ms, SEARCH: search_ms}
        self.leak, self.wrong_every, self.metrics, self.factor = leak, wrong_every, metrics, factor
        self.sum, self.count = {TOTAL: 0.0, SEARCH: 0.0}, {TOTAL: 0, SEARCH: 0}
        self.files, self.asked = 30.0, []

    def get(self, url, timeout=None):
        path = url.split("18080", 1)[1]
        self.asked.append(path)
        if path == "/actuator/prometheus":
            if not self.metrics:
                return Resp(503)
            lines = [f"process_files_open_files {self.files}"]
            for uri in self.sum:
                label = f'{{method="GET",status="200",uri="{uri}"}}'
                lines += [f"http_server_requests_seconds_sum{label} {self.sum[uri]}",
                          f"http_server_requests_seconds_count{label} {self.count[uri]}"]
            return Resp(200, "\n".join(lines) + "\n")
        if path.endswith("/receipt"):
            self.files += self.leak
            return Resp(200 if self.leak else 404, "receipt")
        uri = SEARCH if path.startswith(SEARCH) else TOTAL
        self.sum[uri] += self.ms[uri] * self.factor / 1000
        self.count[uri] += 1
        wrong = self.wrong_every and uri == TOTAL and self.count[uri] % self.wrong_every == 0
        return Resp(200, "949.00" if wrong else "950.00")


class Containers:
    """Stands in for sandbox.run_container: the compiler, then the probe."""

    def __init__(self, answer=None, build=0, probe=0, timed_out=False):
        self.answer = {"calls": 60000, "wrong_answers": 0, "wrong_rounds": 0, "rounds": 20000} if answer is None else answer
        self.build, self.probe, self.timed_out, self.calls = build, probe, timed_out, []

    def __call__(self, name, args, timeout):
        self.calls.append(args)
        if "javac" in args:
            return Exec(self.build, 0.1, "", "error: cannot find symbol" if self.build else "")
        text = self.answer if isinstance(self.answer, str) else json.dumps(self.answer)
        return Exec(self.probe, 0.1, text, "boom" if self.probe else "", self.timed_out)


def monitor(service=None, containers=None):
    service, containers = service or Service(), containers or Containers()
    m = Monitor(EXP, CFG, http_get=lambda url, timeout=None: m.service.get(url, timeout), run=containers)
    m.service, m.containers = service, containers
    return m


def after_reference(service, containers=None):
    m = monitor(containers=containers)
    m.measure_reference()
    m.service = service
    return m.exercise("sha256:image")


def test_a_healthy_service_fires_nothing():
    out = after_reference(Service())
    assert out["findings"] == [] and out["unmeasured"] == []
    assert out["loads"][0]["slowdown"] == 1.0 and out["leaks"][0]["growth"] == [0.0, 0.0]


@pytest.mark.parametrize("factor", [0.3, 3.0, 20.0])
def test_a_slower_or_faster_computer_is_not_a_slower_service(factor):
    assert after_reference(Service(factor=factor))["findings"] == []


def test_a_slow_route_is_found_although_every_answer_is_right():
    out = after_reference(Service(total_ms=60))
    [f] = out["findings"]
    assert f["rule"] == "load_slowdown" and f["target"] == "/api/orders/1/total"
    assert "60.0 ms per request" in f["actual"] and out["loads"][0]["slowdown"] == 12.0


def test_a_few_milliseconds_more_are_not_a_finding():
    assert after_reference(Service(total_ms=7.5, search_ms=4.0))["findings"] == []
    quick = monitor(Service(total_ms=0.5, search_ms=0.5))
    quick.measure_reference()
    quick.service = Service(total_ms=2.5, search_ms=0.5)               # five times, but only 2 ms more
    assert quick.exercise("sha256:image")["findings"] == []


def test_when_everything_is_much_slower_one_route_is_not_judged():
    out = after_reference(Service(total_ms=1505, search_ms=1504))                    # the ratio alone would say 1.0
    assert out["findings"] == [] and "slowdown" not in out["loads"][0]
    [why] = out["unmeasured"]
    assert "everything is slower" in why and "1504.0 ms instead of 4.0 ms" in why


def test_wrong_answers_under_load_are_a_finding():
    [f] = after_reference(Service(wrong_every=30))["findings"]
    assert f["rule"] == "load_mismatch" and "949.00" in f["actual"]


def test_files_that_stay_open_are_a_finding():
    [f] = after_reference(Service(leak=1.0))["findings"]
    assert f["rule"] == "resource_growth" and "40 more open files after 40 requests" in f["actual"]


def test_a_missing_leak_metric_is_unmeasured_not_zero_growth():
    class NoFiles(Service):
        def get(self, url, timeout=None):
            answer = super().get(url, timeout)
            answer.text = answer.text.replace("process_files_open_files", "something_else")
            return answer

    out = after_reference(NoFiles(leak=1.0))
    assert out["findings"] == [] and len(out["unmeasured"]) == 1
    assert "does not report process_files_open_files" in out["unmeasured"][0]


def test_an_unfinished_probe_is_tried_again_and_never_remembered():
    race = {"calls": 60000, "wrong_answers": 9, "wrong_rounds": 9, "rounds": 20000, "example": "findById(1) -> order 2"}

    class Late(Containers):
        """The first `late` probes time out."""
        def __init__(self, late):
            super().__init__(race)
            self.late = late

        def __call__(self, name, args, timeout):
            done = super().__call__(name, args, timeout)
            if "javac" in args or not self.late:
                return done
            self.late -= 1
            return Exec(137, 90.0, "", "", True)

    [f] = after_reference(Service(), Late(1))["findings"]                            # the second try finds it
    assert f["rule"] == "concurrency_mismatch"
    m = monitor(containers=Late(2))
    m.measure_reference()
    first = m.exercise("sha256:a")
    assert first["findings"] == [] and "timeout" in first["unmeasured"][0]
    assert len(m.containers.calls) == 4                                              # two tries, not more
    assert m.exercise("sha256:a")["findings"][0]["rule"] == "concurrency_mismatch"   # and the next check asks again


def test_a_race_is_found_in_a_copy_without_a_network_and_judged_once_per_image():
    race = {"calls": 60000, "wrong_answers": 1900, "wrong_rounds": 1829, "rounds": 20000, "example": "findById(1) -> order 2"}
    m = monitor(containers=Containers(race))
    m.measure_reference()
    [f] = m.exercise("sha256:a")["findings"]
    assert f["rule"] == "concurrency_mismatch" and f["target"] == "OrderRepository.findById"
    assert "1829 of 20000 rounds" in f["actual"]
    probe = m.containers.calls[1]
    assert probe[probe.index("--network") + 1] == "none" and "sha256:a" in probe and "--pull=never" in probe
    m.exercise("sha256:a")
    assert len(m.containers.calls) == 2                                 # the same image is not run again
    m.exercise("sha256:b")
    assert len(m.containers.calls) == 4


@pytest.mark.parametrize("containers, why", [
    (Containers(probe=1), "exit 1"), (Containers(timed_out=True, probe=137), "timeout"),
    (Containers(answer="no json"), "did not finish"), (Containers(answer="{}"), "did not finish"),
])
def test_a_probe_that_did_not_finish_is_unmeasured_not_good(containers, why):
    out = after_reference(Service(), containers)
    assert out["findings"] == [] and why in out["unmeasured"][0]


def test_a_probe_that_does_not_compile_is_an_error_of_the_monitor():
    with pytest.raises(MonitorError, match="did not compile"):
        after_reference(Service(), Containers(build=1))


def test_missing_metrics_are_unmeasured_and_no_answer_is_not_hidden():
    assert len(after_reference(Service(metrics=False))["unmeasured"]) == 2

    class Silent(Service):
        def get(self, url, timeout=None):
            raise requests.ConnectionError("refused")
    out = after_reference(Silent())
    assert out["findings"] == [] and len(out["unmeasured"]) == 2


def test_the_baseline_must_be_good_itself():
    with pytest.raises(MonitorError, match="on the healthy baseline"):
        monitor(Service(wrong_every=30)).measure_reference()
    with pytest.raises(MonitorError, match="could not be measured on the baseline"):
        monitor(Service(metrics=False)).measure_reference()


def test_without_a_reference_the_time_is_unmeasured():
    out = monitor(Service(total_ms=500)).exercise("sha256:image")
    assert out["findings"] == [] and "no reference" in out["unmeasured"][0]


def test_the_probe_source_and_the_monitor_agree_on_the_answer():
    source = (EXP.folder / "probe" / "ConcurrencyProbe.java").read_text(encoding="utf-8")
    for key in ("wrong_answers", "wrong_rounds", "rounds", "calls", "example"):
        assert re.search(rf'\\?"{key}\\?"', source), key


# ------------------------------------------------------------------ the detector with the active monitor

class Clock:
    t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += max(s, 0.0)


FINDING = {"rule": "resource_growth", "target": "/api/orders/1/receipt", "expected": "no more open files",
           "actual": "40 more open files", "evidence": "/api/orders/1/receipt: open files grew by 40"}


def watch(tmp_path, exercise, timeout=60, probes=None, get=None):
    clock = Clock()
    ok = lambda url, timeout=None: Resp(200, '{"status":"UP"}')                                           # noqa: E731
    seen = []
    got = detector.watch(timeout, run_id="t", fault_id=None, cfg=CFG, probes=probes or [], http_get=get or ok, clock=clock,
                         sleep=clock.sleep, logs_fn=lambda *a, **k: "", runs_dir=Path(tmp_path),
                         exercise=lambda: exercise(clock), observer_version="observer-v4",
                         on_check=lambda obs, fired: seen.append((obs, fired)))
    return got, seen


def active(*findings, seconds=0.0):
    def run(clock):
        clock.t += seconds
        return {"findings": list(findings), "unmeasured": [], "loads": [], "leaks": [], "concurrency": []}
    return run


def test_an_active_finding_becomes_an_incident_after_two_bad_checks(tmp_path):
    incident, seen = watch(tmp_path, active(FINDING))
    assert incident["rule"] == "resource_growth" and incident["kind"] == "resource_leak" and len(seen) == 2
    assert (incident["endpoint"], incident["expected"], incident["actual"]) == (
        "/api/orders/1/receipt", "no more open files", "40 more open files")
    assert incident["observer_version"] == "observer-v4" and "status" in incident


def test_no_finding_is_no_incident_and_a_long_exercise_is_not_a_frozen_observer(tmp_path):
    assert watch(tmp_path, active(seconds=50), timeout=200)[0] is None
    assert not (tmp_path / "t" / "incident.json").exists()


def test_an_exercise_that_took_longer_than_it_can_is_an_error(tmp_path):
    with pytest.raises(RuntimeError, match="suspended"):
        watch(tmp_path, active(seconds=5000))


def test_a_failed_plain_check_is_judged_without_the_active_monitor(tmp_path):
    def down(url, timeout=None):
        raise requests.ConnectionError("refused")
    ran = []
    incident, _ = watch(tmp_path, lambda clock: ran.append(1), get=down)
    assert incident["rule"] == "health_down" and ran == []


def test_an_open_endpoint_is_reported_without_what_it_showed(tmp_path):
    probe = {"name": "closed-actuator-env", "path": "/actuator/env", "expect_status": 404, "record_body": False}

    def opened(url, timeout=None):
        return Resp(200, '{"status":"UP"}' if url.endswith("/health") else '{"db.password":"hunter2"}')
    incident, _ = watch(tmp_path, active(), probes=[probe], get=opened)
    assert incident["rule"] == "probe_mismatch" and incident["actual"] == "an answer whose text is not recorded"
    assert "hunter2" not in json.dumps(incident) and "hunter2" not in (tmp_path / "t" / "incident.json").read_text()


def test_a_listed_5xx_is_a_right_answer():
    p = {"path": "/x", "expect_status": [403, 500], "expect_body": None, "value": None, "ms": 5}
    up = {"ok": True, "http": 200, "status": "UP", "ms": 1}
    assert detector.evaluate({"health": up, "probes": [{**p, "http": 500}]}, CFG) == []
    assert [f["rule"] for f in detector.evaluate({"health": up, "probes": [{**p, "http": 502}]}, CFG)] == ["probe_5xx"]


def test_without_an_image_no_concurrency_probe_runs_but_the_loads_are_still_judged():
    m = monitor()
    m.measure_reference()
    out = m.exercise(None)
    assert out["concurrency"] == [] and m.containers.calls == []
    assert out["loads"] and out["findings"] == []
