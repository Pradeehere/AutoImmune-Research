"""The active half of an experiment's monitor: signals that one request per check cannot show.

    mon = Monitor(exp, cfg)
    mon.measure_reference()          on the healthy baseline, before the fault: how slow is each load here and now?
    mon.exercise(image_id) -> {"findings": [...], "loads": [...], "leaks": [...], "concurrency": [...], "seconds"}

  load         parallel requests with a known answer. A wrong answer is a finding (load_mismatch). The time is what the
               service itself measured (http.server.requests); it is compared, as a ratio to an unrelated control request
               of the same service, with the same ratio on the healthy baseline of the same run (load_slowdown). So the
               speed of the computer, other programs and a cold JVM cancel out. When the control request itself became
               much slower than on the baseline, the ratio says nothing and the time counts as not measured.
  leak         a series of requests that must leave no more open files behind than there were before (resource_growth)
  concurrency  a method of a shared object called from many threads (concurrency_mismatch), in a copy of the running
               image with no network and the lab's limits: tests what the service would do, without touching the service.
               It depends on the image only, so a finished probe is not repeated for it; an unfinished one is.

The detector and the health window call exercise() only while every plain check is good, and treat its findings like
their own rules. A measurement that could not be made is listed under "unmeasured": the detector raises no incident on
it, and the health window does not pass with it.
"""
from __future__ import annotations

import json
import shutil
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

from pipeline import observe, sandbox

LAUNCHER = "org.springframework.boot.loader.launch.PropertiesLauncher"
PROBE_CLASS = "ConcurrencyProbe"
CONTROL_SLOWDOWN, CONTROL_EXTRA_MS = 10, 50     # both exceeded: the whole service is slower, not one route


class MonitorError(RuntimeError):
    """The monitor itself could not work; says nothing about the service."""


def _mean_ms(before: dict, after: dict) -> float | None:
    count = after["count"] - before["count"]
    return (after["sum"] - before["sum"]) / count * 1000 if count > 0 else None


class Monitor:
    def __init__(self, exp, cfg: dict, *, http_get=None, run=None, clock=time.monotonic):
        self.exp, self.cfg, self.clock = exp, cfg, clock
        self.http_get, self.run = http_get or observe.bounded_get, run or sandbox.run_container
        self.reference: dict[str, dict] | None = None
        self._by_image: dict[tuple[str, str], tuple[dict, list[dict]]] = {}      # (image, probe) -> result

    # ----------------------------------------------------------------- requests and the service's own numbers

    def _ask(self, spec: dict, path: str | None = None) -> str | None:
        """None when the answer is right, else what came back."""
        try:
            r = self.http_get(observe.base_url(self.cfg) + (path or spec["path"]), timeout=observe.request_timeout_s(self.cfg))
        except requests.RequestException as exc:
            return f"no answer ({type(exc).__name__})"
        if path is None and not observe.status_ok(spec, r.status_code):
            return f"http={r.status_code}"
        if path is None and spec.get("expect_body") is not None and not observe.same_value(spec["expect_body"], r.text):
            return f"http={r.status_code} value={r.text[:80]!r}"
        return None

    def _numbers(self) -> list[tuple[str, dict, float]]:
        r = self.http_get(observe.base_url(self.cfg) + "/actuator/prometheus", timeout=observe.HEALTH_TIMEOUT_S)
        if r.status_code != 200:
            raise requests.RequestException(f"/actuator/prometheus answered {r.status_code}")
        return observe.parse_prometheus(r.text)

    def _timing(self, uri: str) -> dict:
        total = {"sum": 0.0, "count": 0.0}
        for name, labels, value in self._numbers():
            for part in total:
                if name == f"{observe.REQUEST_METRIC}_{part}" and labels.get("uri") == uri:
                    total[part] += value
        return total

    def _batch(self, spec: dict, path: str | None, uri: str) -> tuple[float | None, list[str]]:
        before = self._timing(uri)
        with ThreadPoolExecutor(spec["parallel"]) as pool:
            wrong = [w for w in pool.map(lambda _: self._ask(spec, path), range(spec["requests"])) if w]
        return _mean_ms(before, self._timing(uri)), wrong

    # ----------------------------------------------------------------- the three kinds of signal

    def _load(self, spec: dict) -> tuple[dict, list[str]]:
        for path in (None, spec["control_path"]):                      # both warm before anything is timed
            for _ in range(spec["warm_up"]):
                self._ask(spec, path)
        times, control, wrong = [], [], []
        for _ in range(spec["batches"]):
            ms, bad = self._batch(spec, None, spec["uri"])
            times.append(ms)
            wrong += bad
            control.append(self._batch(spec, spec["control_path"], spec["control_uri"])[0])
        out = {"name": spec["name"], "requests": spec["requests"] * spec["batches"], "wrong_answers": len(wrong)}
        known, base = [t for t in times if t is not None], [t for t in control if t is not None]
        if known and base:                                             # the fastest batch: noise only ever adds time
            out |= {"ms": round(min(known), 3), "control_ms": round(min(base), 3)}
        else:
            out["note"] = "the service did not report its request times"
        return out, wrong

    def measure_reference(self) -> dict:
        """The loads on the healthy baseline. Raises when the baseline itself answers wrongly or cannot be timed."""
        self.reference = {}
        for spec in self.exp.loads:
            try:
                got, wrong = self._load(spec)
            except requests.RequestException as exc:
                raise MonitorError(f"load {spec['name']} could not be measured on the baseline: {exc}") from exc
            if wrong or "ms" not in got:
                raise MonitorError(f"load {spec['name']} on the healthy baseline: {wrong[0] if wrong else got['note']}")
            self.reference[spec["name"]] = got
        return self.reference

    def _judge_load(self, spec: dict) -> tuple[dict, list[dict]]:
        got, wrong = self._load(spec)
        findings = []
        if wrong:
            findings.append({"rule": "load_mismatch", "target": spec["path"], "expected": _expected(spec),
                             "actual": wrong[0], "evidence": f"{spec['path']}: {len(wrong)} of {got['requests']} "
                             f"parallel requests ({spec['parallel']} at once) were answered wrongly, e.g. {wrong[0]}"})
        ref = (self.reference or {}).get(spec["name"])
        if ref is None:
            got["note"] = "no reference from a healthy baseline: the time was not judged"
        elif "ms" in got and got["control_ms"] >= CONTROL_SLOWDOWN * ref["control_ms"] \
                and got["control_ms"] - ref["control_ms"] >= CONTROL_EXTRA_MS:
            got["note"] = (f"the control request {spec['control_path']} needs {got['control_ms']:.1f} ms instead of "
                           f"{ref['control_ms']:.1f} ms on the baseline: everything is slower, so one route cannot be judged")
        elif "ms" in got:
            usual = ref["ms"] / ref["control_ms"] * got["control_ms"]  # what the healthy version would need right now
            got |= {"usual_ms": round(usual, 3), "slowdown": round(got["ms"] / usual, 2)}
            if got["slowdown"] >= spec["max_slowdown"] and got["ms"] - usual >= spec["min_extra_ms"]:
                findings.append({"rule": "load_slowdown", "target": spec["path"],
                                 "expected": f"about {usual:.1f} ms per request, as in the healthy version",
                                 "actual": f"{got['ms']:.1f} ms per request",
                                 "evidence": f"{spec['path']} needs {got['ms']:.1f} ms per request on the server, "
                                 f"{got['slowdown']:.1f} times the {usual:.1f} ms expected from the healthy version "
                                 f"(limit {spec['max_slowdown']} times and {spec['min_extra_ms']} ms)"})
        return got, findings

    def _judge_leak(self, spec: dict) -> tuple[dict, list[dict]]:
        def level() -> float:
            values = [v for name, _, v in self._numbers() if name == spec["metric"]]
            if not values:
                raise requests.RequestException(f"the service does not report {spec['metric']}")
            return sum(values)

        growth, answers = [], []
        for _ in range(2):                                             # a garbage collection can hide one series
            before = level()
            answers += [self._ask(spec) for _ in range(spec["requests"])]
            growth.append(level() - before)
        wrong = [a for a in answers if a]
        got = {"name": spec["name"], "requests": len(answers), "growth": growth, "wrong_answers": len(wrong)}
        findings = []
        if wrong:
            findings.append({"rule": "load_mismatch", "target": spec["path"], "expected": _expected(spec),
                             "actual": wrong[0], "evidence": f"{spec['path']}: {len(wrong)} of {len(answers)} requests "
                             f"were answered wrongly, e.g. {wrong[0]}"})
        if max(growth) >= spec["max_growth_per_request"] * spec["requests"]:
            findings.append({"rule": "resource_growth", "target": spec["path"],
                             "expected": f"no more open files after {spec['requests']} requests than before",
                             "actual": f"{max(growth):.0f} more open files after {spec['requests']} requests",
                             "evidence": f"{spec['path']}: {spec['metric']} grew by {max(growth):.0f} during "
                             f"{spec['requests']} requests"})
        return got, findings

    def _judge_concurrency(self, spec: dict, image: str) -> tuple[dict, list[dict]]:
        from pipeline.deploy import LAB_LIMITS

        with tempfile.TemporaryDirectory(prefix="autoimmune-probe-") as tmp:
            source, classes = Path(tmp) / "src", Path(tmp) / "classes"
            for folder in (source, classes):
                folder.mkdir()
                folder.chmod(0o777)                                    # the containers run as other users (Linux)
            Path(tmp).chmod(0o755)
            shutil.copy2(self.exp.folder / "probe" / f"{PROBE_CLASS}.java", source)
            name = sandbox._container_name("probe-build")
            built = self.run(name, sandbox.sandbox_args(name, [(str(source), "/src", "ro"), (str(classes), "/out", "rw")])
                             + ["--entrypoint", "javac", sandbox.MAVEN_IMAGE, "--release", "17", "-d", "/out",
                                f"/src/{PROBE_CLASS}.java"], 60)
            if built.exit_code != 0:
                raise MonitorError(f"the concurrency probe did not compile: {built.output[-300:]}")
            name = sandbox._container_name("probe")
            ran = self.run(name, ["docker", "run", "--rm", "--pull=never", "--name", name, "--network", "none", *LAB_LIMITS,
                                  "--cpus", "3", "-v", f"{classes}:/probe:ro", "--entrypoint", "java", image,
                                  "-cp", "app.jar", f"-Dloader.main={PROBE_CLASS}", "-Dloader.path=/probe", LAUNCHER,
                                  spec["class"], spec["method"], str(spec["threads"]), str(spec["rounds"]),
                                  *map(str, spec["args"])], spec["timeout_s"])
        got = {"name": spec["name"], "image_id": image}
        try:
            got |= json.loads(ran.stdout.strip().splitlines()[-1]) if ran.exit_code == 0 else {}
            wrong = got["wrong_answers"]
        except (ValueError, IndexError, KeyError, TypeError):
            got["note"] = ("the probe did not finish: " + ("timeout" if ran.timed_out else f"exit {ran.exit_code}")
                           + f" {ran.output.strip()[-200:]}")
            return got, []
        if not wrong:
            return got, []
        what = f"{spec['class'].rsplit('.', 1)[-1]}.{spec['method']}"
        return got, [{"rule": "concurrency_mismatch", "target": what,
                      "expected": f"the same answer from {spec['threads']} threads at once as from one",
                      "actual": f"{got.get('example')} in {got.get('wrong_rounds')} of {got.get('rounds')} rounds",
                      "evidence": f"{what} called from {spec['threads']} threads at once gave {wrong} wrong answers in "
                      f"{got.get('calls')} calls, e.g. {got.get('example')}"}]

    def exercise(self, image: str | None) -> dict:
        start = self.clock()
        out: dict = {"findings": [], "unmeasured": [], "loads": [], "leaks": [], "concurrency": []}

        def add(kind: str, spec: dict, judge) -> None:
            try:
                got, findings = judge()
            except requests.RequestException as exc:                   # the plain checks judge a silent service
                got, findings = {"name": spec["name"], "note": f"not measured: {type(exc).__name__}: {exc}"[:300]}, []
            out[kind].append(got)
            out["findings"] += findings
            if "note" in got:
                out["unmeasured"].append(f"{spec['name']}: {got['note']}")

        def probe(spec: dict, image: str) -> tuple[dict, list[dict]]:
            """Once per image, but only a probe that finished is remembered; one that did not gets a second try."""
            key = image, spec["name"]
            if key in self._by_image:
                return self._by_image[key]
            result = self._judge_concurrency(spec, image)
            if "note" in result[0]:
                result = self._judge_concurrency(spec, image)
            if "note" not in result[0]:
                self._by_image[key] = result
            return result

        if image:
            image_id: str = image
            for spec in self.exp.concurrency:
                add("concurrency", spec, lambda: probe(spec, image_id))                                               # noqa: B023
        for spec in self.exp.loads:
            add("loads", spec, lambda: self._judge_load(spec))                                                        # noqa: B023
        for spec in self.exp.leaks:
            add("leaks", spec, lambda: self._judge_leak(spec))                                                        # noqa: B023
        out["seconds"] = round(self.clock() - start, 1)
        return out


def _expected(spec: dict) -> str:
    return f"http={spec['expect_status']}" + (f" value={spec['expect_body']!r}" if spec.get("expect_body") is not None else "")
