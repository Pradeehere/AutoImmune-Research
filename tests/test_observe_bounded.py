"""P01 (P00 finding D8): a service that drips its answer is a latency breach, never an observer suspension.

requests' timeout bounds each socket read, not the whole response; observe.bounded_get adds the total deadline.
The end-to-end test runs a tiny HTTP server on 127.0.0.1 (no network, no Docker) with small timeouts."""
import http.server
import json
import threading
import time
from types import SimpleNamespace

import pytest
import requests

from pipeline import deploy, observe


class _StreamResp:
    """A streamed requests-like response whose chunks arrive with real delays."""

    def __init__(self, chunks, gap_s):
        self.status_code, self.headers, self.encoding = 200, {"Content-Type": "text/plain"}, "utf-8"
        self._chunks, self._gap = chunks, gap_s
        self.closed = False

    def iter_content(self, chunk_size):
        for c in self._chunks:
            time.sleep(self._gap)
            yield c

    def close(self):
        self.closed = True


def test_bounded_get_returns_a_complete_response_with_its_text():
    seen = {}

    def get(url, timeout=None, stream=False):
        seen.update(url=url, timeout=timeout, stream=stream)
        r = requests.models.Response()
        r.status_code, r.encoding = 200, "utf-8"
        r.raw = SimpleNamespace(stream=lambda n, decode_content=True: iter([b"950", b".00"]))
        return r

    r = observe.bounded_get("http://127.0.0.1:1/x", 2.0, get=get)
    assert r.status_code == 200 and r.text == "950.00" and seen["stream"] is True and seen["timeout"] == 2.0


def test_bounded_get_enforces_a_total_deadline_even_when_every_gap_is_short():
    start = time.monotonic()
    with pytest.raises(requests.Timeout, match="total deadline"):
        observe.bounded_get("http://127.0.0.1:1/slow", 0.3, get=lambda url, timeout=None, stream=False:
                            _StreamResp([b"9"] * 50, 0.05))
    assert time.monotonic() - start < 2.0


def test_observers_use_the_bounded_get_by_default(monkeypatch):
    calls = []

    def fake(url, timeout):
        calls.append(url)
        return SimpleNamespace(status_code=200, text='{"status":"UP"}', headers={"Content-Type": "application/json"},
                               json=lambda: {"status": "UP"})

    monkeypatch.setattr(observe, "bounded_get", fake)
    cfg = {"host_port": 18080, "latency_limit_ms": 2000}
    observe.check(cfg, [])
    assert deploy._health(cfg)["ok"] is True
    assert calls == ["http://127.0.0.1:18080/actuator/health"] * 2


@pytest.fixture
def drip_server():
    stop = threading.Event()

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.path == "/actuator/health":
                body = b'{"status":"UP"}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(200)                     # /drip: 20 bytes, one every 0.15 s (3 s in all)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", "20")
            self.end_headers()
            for _ in range(20):
                if stop.is_set():
                    return
                try:
                    self.wfile.write(b"9")
                    self.wfile.flush()
                except OSError:
                    return
                time.sleep(0.15)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        yield server.server_address[1]
    finally:
        stop.set()
        server.shutdown()
        server.server_close()


def test_D8_slow_drip_response_is_a_latency_breach_not_an_observer_suspension(drip_server, monkeypatch):
    port = drip_server
    monkeypatch.setattr(deploy, "base_url", lambda cfg: f"http://127.0.0.1:{cfg['host_port']}")
    monkeypatch.setattr(observe, "HEALTH_TIMEOUT_S", 0.5)       # request timeout 0.5 s
    monkeypatch.setattr(deploy, "HEALTH_TIMEOUT_S", 0.5)
    cfg = {"host_port": port, "app_port": 8080, "latency_limit_ms": 200, "health_window_s": 0.5,
           "check_interval_s": 0.2}                             # suspension limit: 0.5 + 3 x 0.2 = 1.1 s
    probes = [{"name": "drip", "path": "/drip", "expect_status": 200, "expect_body": "9" * 20}]
    w = deploy.health_window(cfg, probes)
    assert "invalid" not in w, w.get("invalid")                 # before P01: observer_suspended (3 s request)
    assert w["passed"] is False
    assert any(b.startswith("probe drip") for b in w["breach"]["breaches"])
    first = w["checks"][0]
    assert first["health"]["ok"] is True and first["health"]["status"] == "UP"     # a normal answer passes through
    assert first["probes"][0]["ms"] < 1100                                          # cut off at the total deadline


def test_a_long_health_answer_is_read_whole_and_stored_short():
    """The detector and the health window must agree: a body over BODY_LIMIT was cut before it was parsed, so the
    detector saw no status (health_down) while the health window saw UP."""
    body = json.dumps({"components": {f"part{i}": {"status": "UP", "details": "x" * 80} for i in range(8)}, "status": "UP"})
    assert len(body) > observe.BODY_LIMIT

    class Answer:
        status_code, text = 200, body

    health = observe.check({"host_port": 1, "latency_limit_ms": 2000}, [], http_get=lambda url, timeout=None: Answer())["health"]
    assert health["status"] == "UP" and len(health["value"]) == observe.BODY_LIMIT
