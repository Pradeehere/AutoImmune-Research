"""One observation of the running service: /actuator/health plus every probe in config/probes.yaml.

    check() -> {"at", "health": {...}, "probes": [{...}, ...]}

Each entry records the HTTP status, the returned value, the latency in ms and, for 4xx/5xx or transport
errors, the error body or exception. observe.py only measures; detector.py decides what is bad.

Every request goes through bounded_get() unless a caller injects its own http_get: the response must be COMPLETE
within the request timeout (a total deadline, not requests' per-socket-read timeout). A service that drips its
answer is therefore cut off at the timeout and shows up as a slow/failed request (a latency breach), and only a
frozen observer can make one request outlast its timeout by the suspension() margin (P00 finding D8).
The service is addressed on 127.0.0.1, the only interface its port is published on.
"""
from __future__ import annotations

import json
import math
import re
import threading
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import requests
import yaml

REPO = Path(__file__).resolve().parents[1]
BODY_LIMIT = 500
HEALTH_TIMEOUT_S = 5.0
SUSPEND_FACTOR = 3
# observer-v2 (P01): every request has a TOTAL deadline (bounded_get) and the service is addressed on 127.0.0.1.
# observer-v1 (unversioned artifacts): requests' per-socket-read timeout only, http://localhost.
OBSERVER_VERSION = "observer-v2"


def request_timeout_s(cfg: dict) -> float:
    return max(HEALTH_TIMEOUT_S, 2.5 * cfg["latency_limit_ms"] / 1000)


def bounded_get(url: str, timeout: float, *, get=None, chunk_size: int = 8192):
    """requests.get with a TOTAL deadline of `timeout` seconds for the complete response.

    requests' own timeout bounds each socket wait, not the whole response, so a service that sends a byte every few
    seconds could make one request last arbitrarily long, and suspension() would then mistake a slow service for a
    frozen observer. Here the body is read in a worker thread; if it is not complete within `timeout`,
    requests.Timeout is raised (the caller records a failed, slow request) and the worker stops at its next chunk.
    Returns the requests.Response with its body already read (.text / .json() work as usual)."""
    get = get or requests.get
    box: dict = {}
    done, cancel = threading.Event(), threading.Event()

    def work() -> None:
        try:
            r = get(url, timeout=timeout, stream=True)
            try:
                parts = []
                for chunk in r.iter_content(chunk_size):
                    if cancel.is_set():
                        return
                    parts.append(chunk)
                r._content = b"".join(parts)          # exactly what requests does when it reads .content
                r._content_consumed = True
                box["r"] = r
            finally:
                r.close()
        except BaseException as e:                    # handed to the caller below
            box["e"] = e
        finally:
            done.set()

    threading.Thread(target=work, name="bounded-get", daemon=True).start()
    if not done.wait(timeout):
        cancel.set()
        raise requests.Timeout(f"no complete response from {url} within {timeout:.1f}s (total deadline)")
    if "e" in box:
        raise box["e"]
    return box["r"]


def suspension(gap_s: float | None, check: dict, interval_s: float, cfg: dict) -> dict | None:
    """Was the observer itself frozen (e.g. host sleep)? Then the check proves nothing about the service.

    Two signs, both a gap much longer than the check interval (SUSPEND_FACTOR x):
      - the time from the end of the previous check to the start of this one, normally <= interval_s;
      - one request lasting longer than its own timeout plus that margin, which a slow, dripping or hung service
        cannot cause: bounded_get() ends every request at its total deadline, so a slow service is a latency
        breach. (Valid for requests made through bounded_get; an injected http_get must keep the same bound.)
    """
    margin = SUSPEND_FACTOR * interval_s
    if gap_s is not None and gap_s > margin:
        return {"invalid": "observer_suspended", "sign": "gap between checks",
                "gap_s": round(gap_s, 1), "limit_s": margin}
    worst_ms = max([check["health"]["ms"]] + [p["ms"] for p in check["probes"]]
                   + ([check["metrics"]["ms"]] if check.get("metrics") else []))
    limit_s = request_timeout_s(cfg) + margin
    if worst_ms / 1000 > limit_s:
        return {"invalid": "observer_suspended", "sign": "request outlasted its timeout",
                "request_s": round(worst_ms / 1000, 1), "limit_s": limit_s}
    return None


def load_config(repo: Path = REPO) -> dict:
    return yaml.safe_load((Path(repo) / "config" / "decision.yaml").read_text(encoding="utf-8"))


def load_probes(repo: Path = REPO) -> list[dict]:
    return yaml.safe_load((Path(repo) / "config" / "probes.yaml").read_text(encoding="utf-8")) or []


def base_url(cfg: dict) -> str:
    return f"http://127.0.0.1:{cfg['host_port']}"


def same_value(expected: str, actual: str) -> bool:
    """Compare as JSON with exact decimals when both parse, else as stripped text."""
    try:
        return json.loads(expected, parse_float=Decimal) == json.loads(actual, parse_float=Decimal)
    except ValueError:
        return expected.strip() == actual.strip()


def status_ok(probe: dict, http: int | None) -> bool:
    """Is this the status the probe expects? An experiment's probe may list several right ones (pipeline/experiments.py)."""
    want = probe["expect_status"]
    return http in want if isinstance(want, list) else http == want


def _get(url: str, timeout: float, http_get, clock, record_body: bool = True, whole: list | None = None) -> dict:
    """whole: receives the uncut answer, for a caller that has to parse it; only the first BODY_LIMIT characters are kept."""
    start = clock()
    try:
        r = http_get(url, timeout=timeout)
    except requests.RequestException as e:
        return {"http": None, "value": None, "ms": round((clock() - start) * 1000),
                "error": f"{type(e).__name__}: {e}"[:BODY_LIMIT]}
    out = {"http": r.status_code, "value": r.text[:BODY_LIMIT], "ms": round((clock() - start) * 1000)}
    if whole is not None:
        whole.append(r.text)
    if not record_body:                               # e.g. an endpoint that shows configuration values when it is open
        out["value"] = None
    elif r.status_code >= 400:
        out["error_body"] = r.text[:BODY_LIMIT]
    return out


# --------------------------------------------------------------------------- /actuator/prometheus

REQUEST_METRIC = "http_server_requests_seconds"
_SAMPLE = re.compile(r"^([a-zA-Z_:][a-zA-Z0-9_:]*)(?:\{(.*)\})?\s+(\S+)")
_LABEL = re.compile(r'([a-zA-Z_][a-zA-Z0-9_]*)="((?:[^"\\]|\\.)*)"')


def parse_prometheus(text: str) -> list[tuple[str, dict, float]]:
    """Prometheus text exposition format -> [(metric name, labels, value)]. Comments and blank lines skipped."""
    samples = []
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        m = _SAMPLE.match(line)
        if not m:
            continue
        try:
            value = float(m.group(3))
        except ValueError:
            continue
        samples.append((m.group(1), dict(_LABEL.findall(m.group(2) or "")), value))
    return samples


def request_snapshot(text: str, exclude_prefix: str = "/actuator") -> dict:
    """Cumulative http.server.requests counts per (uri, status) and histogram buckets summed over all series.
    Actuator traffic (health checks, the scrape itself) is left out: it is the observer, not the service's users."""
    counts: dict[tuple[str, str], float] = {}
    buckets: dict[float, float] = {}
    for name, labels, value in parse_prometheus(text):
        if labels.get("uri", "").startswith(exclude_prefix):
            continue
        if name == REQUEST_METRIC + "_count":
            key = (labels.get("uri", ""), labels.get("status", ""))
            counts[key] = counts.get(key, 0.0) + value
        elif name == REQUEST_METRIC + "_bucket" and "le" in labels:
            le = math.inf if labels["le"] in ("+Inf", "Inf") else float(labels["le"])
            buckets[le] = buckets.get(le, 0.0) + value
    return {"counts": counts, "buckets": buckets}


def scrape(cfg: dict, http_get=None, clock=time.monotonic) -> dict:
    """GET /actuator/prometheus (full body, not truncated) -> {"http", "ms", "snapshot" or None, "error"}."""
    http_get = http_get or bounded_get
    start = clock()
    try:
        r = http_get(base_url(cfg) + "/actuator/prometheus", timeout=HEALTH_TIMEOUT_S)
    except requests.RequestException as e:
        return {"http": None, "ms": round((clock() - start) * 1000), "snapshot": None,
                "error": f"{type(e).__name__}: {e}"[:BODY_LIMIT]}
    ms = round((clock() - start) * 1000)
    if r.status_code != 200:
        return {"http": r.status_code, "ms": ms, "snapshot": None, "error": r.text[:BODY_LIMIT]}
    return {"http": 200, "ms": ms, "snapshot": request_snapshot(r.text), "error": None}


def check(cfg: dict | None = None, probes: list[dict] | None = None, *, http_get=None,
          clock=time.monotonic) -> dict:
    http_get = http_get or bounded_get
    cfg = cfg or load_config()
    probes = load_probes() if probes is None else probes
    timeout = request_timeout_s(cfg)
    answer: list[str] = []
    health = _get(base_url(cfg) + "/actuator/health", HEALTH_TIMEOUT_S, http_get, clock, whole=answer)
    try:
        health["status"] = json.loads(answer[0]).get("status") if answer and answer[0] else None
    except (ValueError, AttributeError):
        health["status"] = None
    results = []
    for p in probes:
        res = {"probe": p["name"], "path": p["path"],
               **_get(base_url(cfg) + p["path"], timeout, http_get, clock, p.get("record_body", True)),
               "expect_status": p["expect_status"], "expect_body": p.get("expect_body")}
        results.append(res)
    obs = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "health": health, "probes": results}
    if "metrics" in cfg:
        obs["metrics"] = scrape(cfg, http_get, clock)
    return obs
