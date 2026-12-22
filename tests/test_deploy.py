import ast
import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from pipeline import deploy, record
from pipeline.decide import Decision

CFG = {"host_port": 18080, "app_port": 8080, "latency_limit_ms": 2000, "health_window_s": 30, "check_interval_s": 3}
PROBES = [
    {"name": "order1-total", "path": "/api/orders/1/total", "expect_status": 200, "expect_body": "950.00"},
    {"name": "order2-discount-at-threshold", "path": "/api/orders/2/discount", "expect_status": 200,
     "expect_body": "900.00"},
    {"name": "search-alice", "path": "/api/orders/search?customer=alice", "expect_status": 200,
     "expect_body": '[{"id":1,"customer":"alice"},{"id":3,"customer":"alice"}]'},
]
HEALTHY = {"/actuator/health": (200, '{"status":"UP"}'), "/api/orders/1/total": (200, "950.00"),
           "/api/orders/2/discount": (200, "900.00"),
           "/api/orders/search?customer=alice": (200, '[{"id": 1, "customer": "alice"}, {"id": 3, "customer": "alice"}]')}


class Resp:
    def __init__(self, status, text):
        self.status_code, self.text = status, text
        self.headers = {"Content-Type": "application/json" if text.startswith(("{", "[")) else "text/plain"}

    def json(self):
        return json.loads(self.text)


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += max(s, 0.0)


def fake_http(routes, delay=None, clock=None, stall=None):
    """delay: {path: seconds} added to the fake clock per request. stall: (call number, seconds) frozen once."""
    calls = []

    def get(url, timeout=None):
        path = url.split("18080", 1)[1]
        calls.append(path)
        if delay and path in delay:
            clock.t += delay[path]
        if stall and len(calls) == stall[0]:
            clock.t += stall[1]
        return Resp(*routes[path])

    get.calls = calls
    return get


def window(http, cfg=CFG, clock=None, sleep=None):
    clock = clock or FakeClock()
    return deploy.health_window(cfg, PROBES, http_get=http, clock=clock, sleep=sleep or clock.sleep)


@pytest.fixture(autouse=True)
def hermetic_lab(tmp_path, monkeypatch):
    """No unit test may reach the real Docker CLI or the real host lab lock (P01)."""
    def no_docker(args, timeout=120):
        pytest.fail(f"real docker call in a unit test: docker {' '.join(args)}")
    monkeypatch.setattr(deploy, "_docker", no_docker)
    monkeypatch.setattr(deploy, "LAB_LOCK_PATH", tmp_path / "lab.lock", raising=False)
    yield
    if hasattr(deploy, "_LAB"):
        deploy._LAB.update(owner=None, path=None, fh=None, take_over=False)


@pytest.fixture
def owned_lab(tmp_path):
    """This test process holds the lab lock as run "test-run" (containers labelled with it are ours)."""
    with deploy.LabLock("test-run", tmp_path / "owned.lock") as lock:
        yield lock


def _labels(run_id="test-run", role="candidate"):
    return {"autoimmune.run_id": run_id, "autoimmune.role": role}


def is_cut(args) -> bool:
    """The helper of deploy._cut_off, not a container of the lab."""
    return args[0] == "run" and args[-3:] == ["route", "del", "default"]


class FakeDocker:
    """A tiny in-memory Docker CLI: containers {name: {image, image_id, running, labels}}, images {ref: id}.
    fail_run: stderr text every `docker run` fails with (None: runs succeed).
    source: what every image's autoimmune.source_sha256 label says ("" = built before that label existed).
    connected: running containers that still have a way out of their network (deploy._cut_off takes it away);
    fail_cut: stderr text of a helper that cannot do it."""

    def __init__(self, containers=None, images=None, fail_run=None, source="", fail_cut=None):
        self.source, self.connected, self.fail_cut = source, set(), fail_cut
        self.containers = containers if containers is not None else {}
        self.images = images if images is not None else {}
        self.fail_run = fail_run
        self.calls = []

    @staticmethod
    def _r(rc=0, out="", err=""):
        return SimpleNamespace(returncode=rc, stdout=out, stderr=err)

    def __call__(self, args, timeout=120):
        self.calls.append(list(args))
        cmd = args[0]
        if cmd == "inspect":
            c = self.containers.get(args[-1])
            if c is None:
                return self._r(1, "", f"Error: No such object: {args[-1]}")
            if args[1] != "--format":
                return self._r(0, "[{}]")
            out = (args[2].replace("{{if .State.Running}}{{.Image}}{{end}}", c["image_id"] if c["running"] else "")
                   .replace("{{json .Config.Labels}}", json.dumps(c["labels"] or None))
                   .replace("{{.Config.Image}}", c["image"]).replace("{{.Image}}", c["image_id"])
                   .replace("{{.State.Running}}", "true" if c["running"] else "false"))
            return self._r(0, out + "\n")
        if cmd == "image":
            ref = args[-1]
            iid = self.images.get(ref) or (ref if ref in self.images.values() else None)
            if iid and deploy.LABEL_SOURCE in " ".join(args):
                return self._r(0, self.source + "\n")
            return self._r(0, iid + "\n") if iid else self._r(1, "", f"No such image: {ref}")
        if cmd == "rm":
            self.containers.pop(args[-1], None)
            return self._r()
        if cmd in ("stop", "kill", "start"):
            c = self.containers.get(args[-1])
            if c:
                c["running"] = cmd == "start"
                if cmd == "start":
                    self.connected.add(args[-1])
            return self._r(0 if c else 1)
        if cmd == "rename":
            old, new = args[1], args[2]
            if old not in self.containers or new in self.containers:
                return self._r(1, "", "rename failed")
            self.containers[new] = self.containers.pop(old)
            return self._r()
        if cmd == "run" and is_cut(args):
            if self.fail_cut:
                return self._r(1, "", self.fail_cut)
            self.connected.discard(args[args.index("--network") + 1].removeprefix("container:"))
            return self._r()
        if cmd == "run":
            name, image = args[args.index("--name") + 1], args[-1]
            if self.fail_run:
                return self._r(125, "", self.fail_run)
            if name in self.containers:
                return self._r(125, "", f'Conflict. The container name "/{name}" is already in use')
            iid = self.images.get(image) or (image if image in self.images.values() else None)
            if iid is None:
                return self._r(125, "", f"Unable to find image '{image}' locally")
            labels = dict(args[i + 1].split("=", 1) for i, a in enumerate(args) if a == "--label")
            self.containers[name] = {"image": image, "image_id": iid, "running": True, "labels": labels}
            self.connected.add(name)
            return self._r(0, "cid\n")
        return self._r()

    def runs(self):
        return [c for c in self.calls if c[0] == "run" and not is_cut(c)]


# ------------------------------------------------------------------ health window

def test_window_passes_with_every_check_recorded():
    w = window(fake_http(HEALTHY))
    assert w["passed"] is True and w["breach"] is None
    assert len(w["checks"]) == 11 and [c["t_s"] for c in w["checks"]][:3] == [0.0, 3.0, 6.0]
    assert all(c["ok"] and len(c["probes"]) == 3 for c in w["checks"])


def test_probe_bodies_compare_as_exact_json_decimals():
    assert deploy._same_body("950.00", "950.0") and not deploy._same_body("900.00", "1000.00")
    assert deploy._same_body('[{"a": 1}]', '[{"a":1}]')


def test_wrong_value_is_a_breach():
    w = window(fake_http({**HEALTHY, "/api/orders/2/discount": (200, "1000.00")}))
    assert w["passed"] is False and len(w["checks"]) == 1
    assert w["breach"]["breaches"] == ["probe order2-discount-at-threshold returned http=200 body='1000.00', "
                                       "expected http=200 body='900.00'"]


def test_latency_over_limit_is_a_breach():
    clock = FakeClock()
    w = window(fake_http(HEALTHY, delay={"/api/orders/2/discount": 3.015}, clock=clock), clock=clock)
    assert w["passed"] is False and "invalid" not in w
    assert w["breach"]["breaches"] == ["probe order2-discount-at-threshold took 3015 ms, limit 2000 ms"]


# ------------------------------------------------------------------ observer suspended (host sleep)

def test_oversleep_between_checks_invalidates_the_window():
    clock = FakeClock()
    naps = iter([0, 0, 267])                       # third sleep: the host was suspended for 267 s extra

    def sleep(s):
        clock.t += max(s, 0.0) + next(naps, 0)

    w = window(fake_http(HEALTHY, clock=clock), clock=clock, sleep=sleep)
    assert w["passed"] is None and w["breach"] is None
    assert w["invalid"]["invalid"] == "observer_suspended" and w["invalid"]["sign"] == "gap between checks"
    assert w["invalid"]["gap_s"] > 9 and w["invalid"]["limit_s"] == 9
    assert len(w["checks"]) == 4


def test_request_frozen_mid_check_is_not_a_breach():
    # The 264 s health request seen on the laptop: a host freeze, not the service (its timeout is 5 s).
    clock = FakeClock()
    w = window(fake_http(HEALTHY, clock=clock, stall=(16, 264.0)), clock=clock)
    assert w["passed"] is None and w["invalid"]["sign"] == "request outlasted its timeout"
    assert w["invalid"]["request_s"] == 264.0 and w["invalid"]["limit_s"] == 14.0


def test_hung_service_is_still_a_breach_not_a_suspension():
    clock = FakeClock()
    import requests as rq

    def timing_out(url, timeout=None):
        clock.t += timeout                          # every request runs into its own timeout
        raise rq.Timeout("read timed out")

    w = window(timing_out, clock=clock)
    assert w["passed"] is False and "invalid" not in w
    assert w["breach"]["breaches"][0] == "/actuator/health not UP (http=None, status=None)"


def test_release_with_suspended_observer_neither_promotes_nor_counts_a_rollback(tmp_path, monkeypatch):
    # P01: outcome vocabulary is the shared deploy_outcome contract ("invalid_window" + invalid="observer_suspended"
    # instead of the free text "invalid: observer_suspended" / "invalid"), and the previous image is put back BY
    # IMAGE ID after a cutover (events), not by tag after an unguarded stop (P00 D3/D5).
    invalid = {"invalid": "observer_suspended", "sign": "gap between checks", "gap_s": 267.0, "limit_s": 9}
    events = _fake_swap(monkeypatch, {"passed": None, "invalid": invalid, "checks": [{"ok": True}],
                                      "breach": None, "breach_clock": None})
    res = deploy.release(AUTO, tmp_path, "r", run_dir=tmp_path, cfg=CFG)
    assert res["outcome"] == "invalid_window" and res["invalid"] == "observer_suspended" and res["rolled_back"] is None
    assert events == ["cutover order-service:new", "run sha256:prev", "wait healthy=True"]
    assert res["rollback_verified"] is True and res["deployed"] is True
    rec = json.loads((tmp_path / "deploy.json").read_text(encoding="utf-8"))
    assert rec["outcome"] == "invalid_window" and rec["invalid"] == invalid and "promoted_image" not in rec
    assert rec["health_window_version"] == deploy.HEALTH_WINDOW_VERSION
    assert rec["lab_limits"] == list(deploy.LAB_LIMITS)  # the container limits this release ran under (2026-12-15)
    assert not (tmp_path / "rollback.json").exists()


def test_health_down_is_a_breach():
    w = window(fake_http({**HEALTHY, "/actuator/health": (503, '{"status":"DOWN"}')}))
    assert w["breach"]["breaches"] == ["/actuator/health not UP (http=503, status=DOWN)"]


# ------------------------------------------------------------------ approval gate and release

AUTO = Decision("low", "AUTO_APPLY", ("ok",), "v")
ESC = Decision("medium", "ESCALATE", ("diff touches a sensitive path",), "v")
REJ = Decision("high", "REJECT", ("V2 failed",), "v")


DIFF = "--- a/x\n+++ b/x\n"


def bound(answer="approve", source="scripted_test", cid="c1", diff=DIFF, decision=None):
    """An approval record as approve_cli writes it, bound to candidate c1 / DIFF / policy "v"."""
    return {"answer": answer, "approval_source": source, "user": "u", "time": "t", "candidate_id": cid,
            "patch_sha256": record.patch_sha256(diff), "policy_version": (decision or ESC).policy_version}


# P01 (P00 E3/E4): an approve answer alone no longer deploys; it must be bound to the candidate id, the gated patch
# hash and the policy version, and come from a trusted source. The former case
# (ESC, {"answer": "approve", "user": "u", "time": "t"}, True) encoded the unbound approval and is now False.
@pytest.mark.parametrize("decision, approval, allowed", [
    (AUTO, None, True), (ESC, None, False), (ESC, {"answer": "reject"}, False),
    (ESC, {"answer": "no_answer"}, False), (ESC, {"answer": "approve", "user": "u", "time": "t"}, False),
    (ESC, bound(), True), (ESC, bound(cid="other"), False), (ESC, bound(diff="--- other"), False),
    (ESC, bound(source="stdin_noninteractive"), False), (ESC, {**bound(), "policy_version": "old"}, False),
    (REJ, None, False), (REJ, {"answer": "approve"}, False), (REJ, bound(), False),
])
def test_may_deploy(decision, approval, allowed):
    assert deploy.may_deploy(decision, approval, candidate_id="c1",
                             patch_sha256=record.patch_sha256(DIFF))[0] is allowed


@pytest.mark.parametrize("decision", [ESC, REJ])
def test_release_never_deploys_without_permission(tmp_path, monkeypatch, decision):
    monkeypatch.setattr(deploy, "deploy", lambda *a, **k: pytest.fail("deploy must not be called"))
    monkeypatch.setattr(deploy, "prepare", lambda *a, **k: pytest.fail("prepare must not be called"))
    res = deploy.release(decision, tmp_path, "r", run_dir=tmp_path, cfg=CFG)
    assert res["deployed"] is False and res["awaiting_review"] is (decision is ESC)
    assert not (tmp_path / "deploy.json").exists()


def _prep(pre_ok=True):
    return {"run_id": "r", "new_image": "order-service:new", "previous_image": "order-service:baseline",
            "build_s": 1.0, "previous_image_id": "sha256:prev", "new_image_id": "sha256:new",
            "smoke": {"passed": True},
            "pre_cutover": {"image": "order-service:baseline", "image_id": "sha256:prev", "role": "baseline",
                            "run_id": "x", "health": {"ok": pre_ok, "http": 200 if pre_ok else 503,
                                                      "status": "UP" if pre_ok else "DOWN", "ms": 3}}}


def test_lab_pause_blocks_start_and_rechecks_before_cutover(tmp_path, monkeypatch):
    marker = tmp_path / "release.pause"
    probes = [{"name": "order list", "path": "/api/orders", "expect_status": 200}]
    marker.touch()
    monkeypatch.setenv("AUTOIMMUNE_RELEASE_PAUSE_FILE", str(marker))
    monkeypatch.setattr(deploy, "prepare", lambda *a, **k: pytest.fail("paused release must not prepare"))
    paused = deploy.release(AUTO, tmp_path, "r", run_dir=tmp_path, cfg=CFG, probes=probes)
    assert paused["outcome"] == "not_deployed" and not paused["deployed"]
    assert "paused" in paused["reason"]

    marker.unlink()

    def prepare(*args, **kwargs):
        marker.touch()
        return _prep()

    monkeypatch.setattr(deploy, "prepare", prepare)
    monkeypatch.setattr(deploy, "cutover", lambda *a, **k: pytest.fail("paused release must not cut over"))
    paused = deploy.release(AUTO, tmp_path, "r", run_dir=tmp_path, cfg=CFG, probes=probes)
    assert paused["outcome"] == "not_deployed" and not paused["deployed"]
    assert json.loads((tmp_path / "deploy.json").read_text())["cutover"] is False


def _fake_swap(monkeypatch, window_result, *, pre_ok=True, restored_id="sha256:prev", promoted_id="sha256:new",
               restore_fails=False):
    """release() with the Docker seams faked: prepare (pre-cutover snapshot), cutover, the health window and the
    rollback primitives. events lists what touched the (fake) app container, in order."""
    events = []
    state = {"running": "sha256:prev"}
    monkeypatch.setattr(deploy, "prepare", lambda src, run_id, cfg, smoke=True: _prep(pre_ok), raising=False)

    def cutover(prep, cfg, role="candidate"):
        events.append(f"cutover {prep['new_image']}")
        state["running"] = promoted_id
        return {"cutover": True, "swap_started_at": "t", "swap_clock": 0.0, "swap_to_answer_s": 2.0, "answered": True}

    def run_app(image, cfg, retries=3, *, role="app"):
        events.append(f"run {image}")
        state["running"] = restored_id

    def wait(cfg, healthy, **k):
        events.append(f"wait healthy={healthy}")
        if restore_fails:
            raise deploy.DeployError("autoimmune-app not healthy after 120s")
        return 1.0

    monkeypatch.setattr(deploy, "cutover", cutover, raising=False)
    monkeypatch.setattr(deploy, "health_window", lambda cfg, probes=None, **k: window_result)
    monkeypatch.setattr(deploy, "_run_app", run_app)
    monkeypatch.setattr(deploy, "wait_until", wait)
    monkeypatch.setattr(deploy, "running_image_id", lambda container=deploy.APP_CONTAINER: state["running"])
    monkeypatch.setattr(deploy, "_health", lambda cfg, *a, **k: {"ok": pre_ok, "http": 200, "status": "UP", "ms": 3})
    return events


def test_release_promotes_on_a_clean_window(tmp_path, monkeypatch):
    # P01: the cutover is now a separate seam (events shows it); nothing else touches the app on a clean window.
    events = _fake_swap(monkeypatch, {"passed": True, "checks": [{"ok": True}], "breach": None, "breach_clock": None})
    res = deploy.release(AUTO, tmp_path, "r", run_dir=tmp_path, cfg=CFG)
    assert res["outcome"] == "promoted" and res["rolled_back"] is False and events == ["cutover order-service:new"]
    assert res["promotion_verified"] is True
    rec = json.loads((tmp_path / "deploy.json").read_text(encoding="utf-8"))
    assert rec["outcome"] == "promoted" and rec["promoted_image"] == "order-service:new"
    assert not (tmp_path / "rollback.json").exists()


def test_release_rolls_back_to_previous_image_on_breach(tmp_path, monkeypatch):
    # P01: the approval must be bound (candidate id, patch hash, policy) and the rollback runs the previous image
    # by its ID (P00 D3); the restored tag name is still reported.
    breach = {"ok": False, "breaches": ["probe x took 3021 ms, limit 2000 ms"]}
    events = _fake_swap(monkeypatch, {"passed": False, "checks": [breach], "breach": breach,
                                      "breach_clock": time.monotonic()})
    res = deploy.release(ESC, tmp_path, "r", approval=bound(), run_dir=tmp_path, cfg=CFG, candidate_id="c1",
                         patch_sha256=record.patch_sha256(DIFF))
    assert events == ["cutover order-service:new", "run sha256:prev", "wait healthy=True"]
    assert res["rolled_back"] is True and res["image"] == "order-service:baseline"
    assert res["outcome"] == "rolled_back" and res["rollback_verified"] is True
    rb = json.loads((tmp_path / "rollback.json").read_text(encoding="utf-8"))
    assert rb["reason"] == "probe x took 3021 ms, limit 2000 ms" and rb["failed_check"] == breach
    assert rb["restored_image"] == "order-service:baseline" and rb["rolled_back_image"] == "order-service:new"
    assert rb["seconds_breach_to_healthy"] >= 0
    assert json.loads((tmp_path / "deploy.json").read_text(encoding="utf-8"))["outcome"] == "rolled_back"


def test_an_abort_during_the_health_window_ends_it_as_a_breach(tmp_path, monkeypatch):
    answers = iter([None, "abort requested by an operator"])
    clock = FakeClock()
    w = deploy.health_window(CFG, PROBES, http_get=fake_http(HEALTHY), clock=clock, sleep=clock.sleep,
                             stop_requested=lambda: next(answers))
    assert w["passed"] is False and len(w["checks"]) == 2 and w["breach"]["breaches"] == ["abort requested by an operator"]
    assert w["breach_clock"] is not None
    # and release() hands the question to the window, whose breach restores the previous image
    events = _fake_swap(monkeypatch, {**w, "breach_clock": time.monotonic()})
    asked, window_of = [], deploy.health_window
    monkeypatch.setattr(deploy, "health_window", lambda *a, **k: asked.append(k["stop_requested"]) or window_of(*a, **k))
    stop = lambda: None  # noqa: E731
    res = deploy.release(AUTO, tmp_path, "r", run_dir=tmp_path, cfg=CFG, stop_requested=stop)
    assert asked == [stop] and res["outcome"] == "rolled_back" and res["reason"] == "abort requested by an operator"
    assert "run sha256:prev" in events


# ------------------------------------------------------------------ approve_cli

def _ask(answers):
    it = iter(answers)

    def input_fn(prompt):
        try:
            return next(it)
        except StopIteration:
            raise EOFError from None

    return input_fn


@pytest.mark.parametrize("answers, expected", [(["approve"], "approve"), (["maybe", " Reject "], "reject"), ([], "no_answer"),
                                               (["﻿approve"], "approve")])
def test_approve_cli_records_answer_user_and_time(tmp_path, answers, expected):
    # P01 (P00 E4): "human_cli" is recorded only when stdin is a TTY, so this test now states that it is one.
    shown = []
    rec = deploy.approve_cli(ESC, "--- a/x\n+++ b/x\n", input_fn=_ask(answers), out=shown.append,
                             user="tester", run_dir=tmp_path, isatty=lambda: True)
    assert rec["answer"] == expected and rec["user"] == "tester" and rec["time"].endswith("+00:00")
    assert rec["approval_source"] == "human_cli"
    # P01 integration (FAIL-OPEN-2): the diff is written line by line, and the record says it was shown in full.
    assert "--- a/x" in shown and "+++ b/x" in shown and any("diff touches a sensitive path" in s for s in shown)
    assert rec["prompt_complete"] is True and rec["prompt_shown"]["diff_lines_shown"] == 2
    assert json.loads((tmp_path / "approval.json").read_text(encoding="utf-8")) == rec


@pytest.mark.parametrize("source, user", [("scripted_test", "test script"), ("human_relayed", "login-name")])
def test_a_scripted_approval_does_not_carry_a_persons_name(monkeypatch, source, user):
    monkeypatch.setattr(deploy.getpass, "getuser", lambda: "login-name")
    rec = deploy.approve_cli(ESC, "--- a/x\n+++ b/x\n", input_fn=_ask(["approve"]), out=lambda s: None, source=source)
    assert rec["user"] == user and rec["approval_source"] == source


SENSITIVE_DIFF = "--- a/x\n+++ b/x\n+# score ≥ 5 → ok\n+management.endpoints.web.exposure.include=*\n"


def test_p01_integration_FAIL_OPEN_2_no_decision_is_asked_when_the_diff_could_not_be_shown(tmp_path):
    """Before: one out() call for the whole diff inside try/except pass, so a diff the stream could not write was
    skipped, the prompt still appeared and "approve" was recorded as bound to the hash of a diff nobody saw."""
    asked, written = [], []

    def ask(prompt):
        asked.append(prompt)
        return "approve"

    def broken_out(s):
        if "exposure.include" in s:
            raise OSError("stream closed")
        written.append(s)

    rec = deploy.approve_cli(ESC, SENSITIVE_DIFF, input_fn=ask, out=broken_out, user="u", source="human_relayed",
                             candidate_id="c1", run_dir=tmp_path)
    assert asked == [], "no decision may be asked for a diff that was not shown in full"
    assert rec["answer"] == "no_answer" and rec["prompt_complete"] is False
    assert (rec["prompt_shown"]["diff_lines_shown"], rec["prompt_shown"]["diff_lines_total"]) == (3, 4)
    assert not any("[APPROVE / REJECT]" in s for s in written) and any("No decision is asked" in s for s in written)
    sha = record.patch_sha256(SENSITIVE_DIFF)
    assert deploy.may_deploy(ESC, rec, candidate_id="c1", patch_sha256=sha)[::2] == (False, "awaiting_review")
    # Defence in depth: even an "approve" on a record that says the prompt was incomplete is refused.
    ok, reason, outcome = deploy.may_deploy(ESC, dict(rec, answer="approve"), candidate_id="c1", patch_sha256=sha)
    assert (ok, outcome) == (False, "awaiting_review") and "not shown in full" in reason


def test_p01_integration_FAIL_OPEN_2_a_cp1252_stream_gets_the_whole_diff_with_escapes(tmp_path):
    """Redirected stdout on Windows is cp1252: U+2265 / U+2192 cannot be encoded. Every diff line must still reach
    the reviewer (as backslash escapes), and only then is the decision asked and accepted."""
    import io
    raw = io.BytesIO()
    stream = io.TextIOWrapper(raw, encoding="cp1252", errors="strict", newline="\n")
    rec = deploy.approve_cli(ESC, SENSITIVE_DIFF, input_fn=_ask(["approve"]), out=lambda s: print(s, file=stream),
                             user="u", source="human_relayed", candidate_id="c1", run_dir=tmp_path)
    stream.flush()
    lines = raw.getvalue().decode("cp1252").splitlines()
    assert "+management.endpoints.web.exposure.include=*" in lines
    assert "+# score \\u2265 5 \\u2192 ok" in lines
    assert rec["answer"] == "approve" and rec["prompt_complete"] is True
    assert rec["prompt_shown"] == {"complete": True, "diff_lines_total": 4, "diff_lines_shown": 4,
                                   "reasons_total": 1, "reasons_shown": 1}
    assert deploy.may_deploy(ESC, rec, candidate_id="c1", patch_sha256=record.patch_sha256(SENSITIVE_DIFF))[0] is True


def test_approve_cli_records_scripted_source_and_refuses_unknown_ones(tmp_path):
    rec = deploy.approve_cli(ESC, "d", input_fn=_ask(["approve"]), out=lambda s: None, source="scripted_test")
    assert rec["approval_source"] == "scripted_test"
    with pytest.raises(ValueError, match="approval source"):
        deploy.approve_cli(ESC, "d", input_fn=_ask(["approve"]), out=lambda s: None, source="human")


def test_image_tags_are_valid_docker_tags():
    assert deploy.image_tag("Demo F06/Correct 2026-10-19T12:00:00Z") == "order-service:demo-f06-correct-2026-10-19t12-00-00z"


def _strings(module: Path) -> set[str]:
    tree = ast.parse(module.read_text(encoding="utf-8"))
    return {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)}


@pytest.mark.parametrize("name", ["deploy", "recovery", "releases", "orchestrator", "worker"])
def test_modules_that_roll_back_never_run_git(name):
    strings = _strings(Path(deploy.__file__).with_name(f"{name}.py"))
    assert "git" not in strings and not any(s.startswith("git ") for s in strings)


def test_no_module_of_the_pipeline_uses_a_git_command_that_puts_old_files_back():
    words = {"reset", "checkout", "restore", "revert", "stash", "switch", "clean", "checkout-index", "read-tree"}
    modules = sorted(Path(deploy.__file__).parent.glob("*.py"))
    running_git = [m.stem for m in modules if "git" in _strings(m)]
    assert {"sandbox", "providers", "targets"} <= set(running_git)                      # the search does find git commands
    assert {m.stem: found for m in modules
            if (found := {s for s in _strings(m) if s in words or s.startswith(tuple(f"git {w}" for w in words))})} == {}


# ------------------------------------------------------------------ S3: smoke test, image identity, window p95

def prom(count_fast, count_slow):
    """Prometheus text: count_fast requests under 0.1 s and count_slow requests between 2.5 and 5 s."""
    total = count_fast + count_slow
    lines = []
    for le, c in (("0.1", count_fast), ("2.5", count_fast), ("5.0", total), ("+Inf", total)):
        lines.append(f'http_server_requests_seconds_bucket{{uri="/api/orders",status="200",le="{le}"}} {c}')
    lines.append(f'http_server_requests_seconds_count{{uri="/api/orders",status="200"}} {total}')
    return "\n".join(lines) + "\n"


def http_with_metrics(snapshots):
    """HEALTHY routes plus /actuator/prometheus returning the given texts in order (last one repeats)."""
    state = {"i": 0}

    def get(url, timeout=None):
        path = url.split("18080", 1)[1]
        if path == "/actuator/prometheus":
            text = snapshots[min(state["i"], len(snapshots) - 1)]
            state["i"] += 1
            return Resp(200, text)
        return Resp(*HEALTHY[path])
    return get


METRICS_CFG = {**CFG, "metrics": {"min_requests": 20}}


def test_window_p95_over_limit_is_a_breach():
    # base: nothing yet; then 10 fast + 30 slow requests -> p95 lands in the 2.5-5 s bucket
    res = window(http_with_metrics([prom(0, 0), prom(10, 30)]), cfg=METRICS_CFG)
    assert res["passed"] is False
    assert any("window p95" in b for b in res["breach"]["breaches"])


def test_window_p95_under_limit_passes_and_is_recorded():
    res = window(http_with_metrics([prom(0, 0), prom(40, 0)]), cfg=METRICS_CFG)
    assert res["passed"] is True and res["checks"][-1]["window_p95"]["requests"] == 40


def test_window_p95_with_too_few_requests_is_not_judged():
    res = window(http_with_metrics([prom(0, 0), prom(0, 5)]), cfg=METRICS_CFG)
    assert res["passed"] is True                      # 5 slow requests < min_requests: no verdict from metrics


def test_missing_metrics_are_neither_pass_nor_breach():
    res = window(fake_http({**HEALTHY, "/actuator/prometheus": (503, "down")}), cfg=METRICS_CFG)
    # no baseline snapshot: p95 is not used, and every check says so instead of leaving it out
    assert res["passed"] is True
    assert all(c["window_p95"]["p95_ms"] is None and "p95 not judged" in c["window_p95"]["note"] for c in res["checks"])


RUNNING_BASELINE = {"labels": {"autoimmune.run_id": "x", "autoimmune.role": "baseline"},
                    "image": "order-service:baseline", "image_id": "sha256:base", "running": True}


def test_failed_smoke_test_means_no_cutover(tmp_path, monkeypatch):
    # P01: the pre-cutover snapshot now reads the running container (container_info) and its health, and the app
    # swap takes a role; the fakes say so. The assertions are unchanged.
    calls = []
    monkeypatch.setattr(deploy, "container_info", lambda name=deploy.APP_CONTAINER: dict(RUNNING_BASELINE))
    monkeypatch.setattr(deploy, "_health", lambda cfg, *a, **k: {"ok": True, "http": 200, "status": "UP", "ms": 2})
    monkeypatch.setattr(deploy, "build_image", lambda src, tag: 1.0)
    monkeypatch.setattr(deploy, "image_id", lambda tag: f"sha256:{tag[-4:]}")
    monkeypatch.setattr(deploy, "smoke_test", lambda tag, cfg: {"passed": False, "reason": "candidate not healthy"})
    monkeypatch.setattr(deploy, "_run_app", lambda tag, cfg, *a, **k: calls.append(("run", tag)))
    monkeypatch.setattr(deploy, "_stop_app", lambda *a, **k: calls.append(("stop",)))
    res = deploy.release(AUTO, tmp_path, "r", run_dir=tmp_path, cfg=CFG)
    assert calls == []                                 # the live app was never touched
    assert res["deployed"] is False and res["outcome"] == "smoke_failed" and res["rolled_back"] is None
    rec = json.loads((tmp_path / "deploy.json").read_text(encoding="utf-8"))
    assert rec["outcome"] == "smoke_failed" and rec["cutover"] is False and rec["new_image_id"]


def test_smoke_test_uses_a_separate_container_and_port_and_always_cleans_up(monkeypatch, owned_lab):
    # P01 R10: container/image changes need the lab lock (owned_lab), as every production caller holds it.
    # P01: `docker inspect` now answers "no such container" (rc 1) in this fake, because smoke_test checks who owns
    # an existing candidate container before removing it; and the port is published on 127.0.0.1 only
    # (APP-FAULTS-11), so the expected -p value is "127.0.0.1:18081:8080" instead of "18081:8080".
    seen = []
    monkeypatch.setattr(deploy, "_docker", lambda args, timeout=120: seen.append(args) or
                        type("R", (), {"returncode": 1 if args[0] == "inspect" else 0, "stdout": "", "stderr": ""})())
    monkeypatch.setattr(deploy, "wait_until", lambda cfg, healthy, timeout=0: (_ for _ in ()).throw(
        deploy.DeployError("not healthy")))
    monkeypatch.setattr(deploy, "_health", lambda cfg, *a, **k: {"ok": False, "http": 503})
    res = deploy.smoke_test("order-service:x", CFG)
    run = next(a for a in seen if a[0] == "run")
    assert deploy.CANDIDATE_CONTAINER in run and "127.0.0.1:18081:8080" in run and deploy.APP_CONTAINER not in run
    assert "18081:8080" not in run                     # never published on all interfaces
    assert seen[-1] == ["rm", "-f", deploy.CANDIDATE_CONTAINER] and res["passed"] is False
    assert_lab_limits(run)


def assert_lab_limits(run):
    """2026-12-15: lab containers forbid swap beyond the memory limit and drop every capability. 2026-12-21: they run
    as a normal user on a read-only filesystem."""
    value = {flag: run[run.index(flag) + 1] for flag in ("--memory", "--memory-swap", "--pids-limit", "--cap-drop",
                                                         "--security-opt", "--user", "--tmpfs")}
    assert value == {"--memory": "1g", "--memory-swap": "1g", "--pids-limit": "512", "--cap-drop": "ALL",
                     "--security-opt": "no-new-privileges", "--user": "10001:10001", "--tmpfs": "/tmp:size=64m"}
    assert "--read-only" in run


def test_live_app_container_gets_the_lab_limits(monkeypatch, owned_lab):
    seen = []
    monkeypatch.setattr(deploy, "_docker", lambda args, timeout=120: seen.append(args) or
                        type("R", (), {"returncode": 1 if args[0] == "inspect" else 0, "stdout": "", "stderr": ""})())
    deploy._run_app("order-service:x", CFG)
    run = next(a for a in seen if a[0] == "run")
    assert deploy.APP_CONTAINER in run and "127.0.0.1:18080:8080" in run
    assert_lab_limits(run)


def test_rollback_is_verified_by_image_id(monkeypatch):
    # P01: rollback_verified() is gone (rollback() verifies itself, by the image ID of the container that was
    # RUNNING before the cutover). The same three cases are checked on verify_running(), and the effect on release
    # outcomes is covered by test_release_*_unverified below.
    monkeypatch.setattr(deploy, "running_image_id", lambda container=deploy.APP_CONTAINER: "sha256:aaa")
    assert (deploy.verify_running("sha256:aaa"), deploy.verify_running("sha256:bbb"), deploy.verify_running(None)) == \
        (True, False, None)


def test_fault_injection_skips_the_smoke_test_and_still_cuts_over(monkeypatch):
    """Regression (live F04 run 20261108): an injected unhealthy build must still be deployed so the fault is seen."""
    calls = []
    monkeypatch.setattr(deploy, "container_info", lambda name=deploy.APP_CONTAINER: dict(RUNNING_BASELINE))
    monkeypatch.setattr(deploy, "_health", lambda cfg, *a, **k: {"ok": True, "http": 200, "status": "UP", "ms": 2})
    monkeypatch.setattr(deploy, "build_image", lambda src, tag: 1.0)
    monkeypatch.setattr(deploy, "image_id", lambda tag: "sha256:x")
    monkeypatch.setattr(deploy, "smoke_test", lambda tag, cfg: pytest.fail("smoke test must not run for a fault"))
    monkeypatch.setattr(deploy, "_run_app", lambda tag, cfg, *a, **k: calls.append(tag))
    monkeypatch.setattr(deploy, "wait_until", lambda cfg, healthy, **k: 1.0)
    dep = deploy.deploy(Path("."), "r-faulty", CFG, smoke=False)
    assert dep["cutover"] is True and calls == ["order-service:r-faulty"] and dep["smoke"]["passed"] is None


# ------------------------------------------------------------------ Idempotent Baseline Restoration

def test_restore_baseline_reuses_existing_healthy_container(monkeypatch):
    """Test 1: Existing healthy baseline container is reused without restart."""
    # P01 review fixup R4: restore_baseline recognises the baseline by IMAGE ID (is_baseline_running), not by the
    # .Config.Image string; this fake says which image is running through that seam. Assertions unchanged.
    seen_docker = []
    monkeypatch.setattr(deploy, "current_image", lambda: deploy.BASELINE_TAG)
    monkeypatch.setattr(deploy, "is_baseline_running", lambda: True)
    monkeypatch.setattr(deploy, "_health", lambda cfg, *a, **k: {"ok": True, "http": 200, "status": "UP"})
    monkeypatch.setattr(deploy, "_docker", lambda args, timeout=120: seen_docker.append(args))
    
    res = deploy.restore_baseline(CFG)
    assert res["status"] == "already_healthy"
    assert res["image"] == deploy.BASELINE_TAG
    assert res["seconds"] == 0.0
    assert res["health"]["ok"] is True
    assert "running, health check UP" in res["message"]
    # Ensure no docker run or rm was called
    assert not any("run" in a or "rm" in a for a in seen_docker)


def test_restore_baseline_removes_faulty_container_and_starts_baseline(monkeypatch, owned_lab):
    """Test 2: Existing faulty container is stopped/removed and baseline is started and verified.
    P01: the faulty container must be OURS (labelled with this run's id) to be replaced; this test now says so
    (the fake answers the ownership inspect), and the old container is set aside, then removed."""
    # P01 review fixup R4: restore_baseline recognises the baseline by IMAGE ID (is_baseline_running), not by the
    # .Config.Image string; this fake says which image is running through that seam. Assertions unchanged.
    state = {"image": "order-service:f01-faulty"}
    monkeypatch.setattr(deploy, "current_image", lambda: state["image"])
    monkeypatch.setattr(deploy, "is_baseline_running", lambda: state["image"] == deploy.BASELINE_TAG)
    monkeypatch.setattr(deploy, "_health", lambda cfg, *a, **k: {"ok": True, "http": 200, "status": "UP"})
    docker_calls = []
    def fake_docker(args, timeout=120):
        docker_calls.append(args)
        if args[0] == "inspect" and args[-1] == deploy.APP_CONTAINER:
            gone = any(c[0] in ("rm", "rename") for c in docker_calls)
            out = (json.dumps(_labels(role="faulty")) + "\torder-service:f01-faulty\tsha256:f01\ttrue\n")
            return type("R", (), {"returncode": 1 if gone else 0, "stdout": "" if gone else out, "stderr": ""})()
        if args[0] == "inspect":
            return type("R", (), {"returncode": 1, "stdout": "", "stderr": "No such object"})()
        if args[0] == "run":
            state["image"] = deploy.BASELINE_TAG
            return type("R", (), {"returncode": 0, "stdout": "cid", "stderr": ""})()
        return type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()
    monkeypatch.setattr(deploy, "_docker", fake_docker)
    monkeypatch.setattr(deploy, "wait_until", lambda cfg, healthy, **k: 2.5)

    res = deploy.restore_baseline(CFG)
    assert res["status"] == "restored"
    assert res["image"] == deploy.BASELINE_TAG
    assert res["seconds"] == 2.5
    assert res["health"]["ok"] is True
    assert "restored, health check UP after 2.5s" in res["message"]
    assert any("rm" in c for c in docker_calls)
    assert any("run" in c and deploy.BASELINE_TAG in c for c in docker_calls)


def test_restore_baseline_handles_container_name_conflict(monkeypatch, owned_lab):
    """Test 3: Name conflict on docker run is handled idempotently with retry."""
    # P01 R10: container/image changes need the lab lock (owned_lab), as every production caller holds it.
    # P01 review fixup R4: restore_baseline recognises the baseline by IMAGE ID (is_baseline_running), not by the
    # .Config.Image string; this fake says which image is running through that seam. Assertions unchanged.
    state = {"image": "order-service:f01-faulty"}
    monkeypatch.setattr(deploy, "current_image", lambda: state["image"])
    monkeypatch.setattr(deploy, "is_baseline_running", lambda: state["image"] == deploy.BASELINE_TAG)
    monkeypatch.setattr(deploy, "_health", lambda cfg, *a, **k: {"ok": True, "http": 200, "status": "UP"})
    monkeypatch.setattr(deploy, "wait_until", lambda cfg, healthy, **k: 1.8)
    
    run_attempts = []
    def fake_docker(args, timeout=120):
        if args[0] == "run" and not is_cut(args):
            run_attempts.append(args)
            if len(run_attempts) == 1:
                return type("R", (), {
                    "returncode": 1,
                    "stdout": "",
                    "stderr": f'Conflict. The container name "/{deploy.APP_CONTAINER}" is already in use by container "abc".'
                })()
            state["image"] = deploy.BASELINE_TAG
            return type("R", (), {"returncode": 0, "stdout": "cid123", "stderr": ""})()
        return type("R", (), {"returncode": 1 if args[0] == "inspect" else 0, "stdout": "", "stderr": ""})()

    monkeypatch.setattr(deploy, "_docker", fake_docker)
    monkeypatch.setattr(time, "sleep", lambda s: None)

    res = deploy.restore_baseline(CFG)
    assert res["status"] == "restored"
    assert len(run_attempts) == 2


def test_restore_baseline_fails_on_startup_error(monkeypatch, owned_lab):
    """Test 4: Permanent docker run error raises DeployError."""
    # P01 R10: container/image changes need the lab lock (owned_lab), as every production caller holds it.
    monkeypatch.setattr(deploy, "current_image", lambda: "order-service:f01-faulty")
    monkeypatch.setattr(time, "sleep", lambda s: None)
    def fake_docker(args, timeout=120):
        if args[0] == "run":
            return type("R", (), {"returncode": 1, "stdout": "", "stderr": "docker daemon fatal error: image corrupted"})()
        return type("R", (), {"returncode": 1 if args[0] == "inspect" else 0, "stdout": "", "stderr": ""})()

    monkeypatch.setattr(deploy, "_docker", fake_docker)

    with pytest.raises(deploy.DeployError, match="docker run order-service:baseline failed"):
        deploy.restore_baseline(CFG)


def test_restore_baseline_fails_on_health_verification(monkeypatch, owned_lab):
    """Test 5: Failed /actuator/health verification raises DeployError and does not claim restored."""
    # P01 R10: container/image changes need the lab lock (owned_lab), as every production caller holds it.
    # P01 review fixup R4: restore_baseline recognises the baseline by IMAGE ID (is_baseline_running), not by the
    # .Config.Image string; this fake says which image is running through that seam. Assertions unchanged.
    state = {"image": "order-service:f01-faulty"}
    monkeypatch.setattr(deploy, "current_image", lambda: state["image"])
    monkeypatch.setattr(deploy, "is_baseline_running", lambda: state["image"] == deploy.BASELINE_TAG)
    def fake_docker(args, timeout=120):
        if args[0] == "run":
            state["image"] = deploy.BASELINE_TAG
            return type("R", (), {"returncode": 0, "stdout": "cid", "stderr": ""})()
        return type("R", (), {"returncode": 1 if args[0] == "inspect" else 0, "stdout": "", "stderr": ""})()
    monkeypatch.setattr(deploy, "_docker", fake_docker)
    monkeypatch.setattr(deploy, "wait_until", lambda cfg, healthy, **k: 1.0)
    monkeypatch.setattr(deploy, "_health", lambda cfg, *a, **k: {"ok": False, "http": 503, "status": "DOWN"})

    with pytest.raises(deploy.DeployError, match="Baseline health verification failed: status=DOWN"):
        deploy.restore_baseline(CFG)


# ====================================================================== P01 regression tests (P00 ledger)
# Each test names the P00 finding it reproduces. They are written against seams that exist both before and after
# the fix where that was cheap, so running them on the unmodified code shows the defect.

def _cut_over_dep(monkeypatch):
    """Pre-P01 seam: release() called deploy() and got a cut-over record back (unused by the P01 code)."""
    monkeypatch.setattr(deploy, "deploy", lambda *a, **k: {
        "run_id": "r", "new_image": "order-service:new", "previous_image": "order-service:baseline", "build_s": 1.0,
        "previous_image_id": "sha256:prev", "new_image_id": "sha256:new", "smoke": {"passed": True},
        "cutover": True, "swap_to_answer_s": 2.0, "answered": True, "swap_started_at": "t", "swap_clock": 0.0})
    monkeypatch.setattr(deploy, "_stop_app", lambda *a, **k: None)


def test_D1_promotion_whose_running_image_is_not_the_candidate_is_a_failure(tmp_path, monkeypatch):
    _cut_over_dep(monkeypatch)
    _fake_swap(monkeypatch, {"passed": True, "checks": [{"ok": True}], "breach": None, "breach_clock": None},
               promoted_id="sha256:someone-else")
    res = deploy.release(AUTO, tmp_path, "r", run_dir=tmp_path, cfg=CFG)
    assert res["outcome"] == "promotion_unverified" and res["promotion_verified"] is False
    rec = json.loads((tmp_path / "deploy.json").read_text(encoding="utf-8"))
    assert rec["outcome"] == "promotion_unverified" and rec["promotion_verified"] is False


def test_D1_TT8b_rollback_that_restores_a_different_image_is_unverified(tmp_path, monkeypatch):
    _cut_over_dep(monkeypatch)
    breach = {"ok": False, "breaches": ["probe x returned http=500"]}
    _fake_swap(monkeypatch, {"passed": False, "checks": [breach], "breach": breach, "breach_clock": time.monotonic()},
               restored_id="sha256:other-runs-faulty-build")
    res = deploy.release(AUTO, tmp_path, "r", run_dir=tmp_path, cfg=CFG)
    assert res["outcome"] == "rollback_unverified" and res["rollback_verified"] is False
    assert res["recovery_s"] is None                    # a failed recovery is never shown as a number
    rb = json.loads((tmp_path / "rollback.json").read_text(encoding="utf-8"))
    assert rb["restored_image_verified"] is False and rb["verified"] is False


def test_TT8a_restore_that_never_becomes_healthy_is_recorded_not_lost(tmp_path, monkeypatch):
    _cut_over_dep(monkeypatch)
    breach = {"ok": False, "breaches": ["probe x returned http=500"]}
    _fake_swap(monkeypatch, {"passed": False, "checks": [breach], "breach": breach, "breach_clock": time.monotonic()},
               restore_fails=True)
    res = deploy.release(AUTO, tmp_path, "r", run_dir=tmp_path, cfg=CFG)      # no exception escapes
    assert res["outcome"] == "rollback_unverified" and res["rolled_back"] is True
    rec = json.loads((tmp_path / "deploy.json").read_text(encoding="utf-8"))
    rb = json.loads((tmp_path / "rollback.json").read_text(encoding="utf-8"))
    assert rec["outcome"] == "rollback_unverified" and "not healthy" in rb["error"] and rb["verified"] is False


def test_F04_rollback_does_not_demand_UP_when_the_app_was_DOWN_before_the_cutover(tmp_path, monkeypatch):
    """F04's faulty build is DOWN by design; restoring it must only require that it answers (P00 D2 refinement)."""
    breach = {"ok": False, "breaches": ["probe x returned http=500"]}
    events = _fake_swap(monkeypatch, {"passed": False, "checks": [breach], "breach": breach,
                                      "breach_clock": time.monotonic()}, pre_ok=False)
    res = deploy.release(AUTO, tmp_path, "r", run_dir=tmp_path, cfg=CFG)
    assert events[-1] == "wait healthy=False" and res["outcome"] == "rolled_back" and res["rollback_verified"] is True
    rb = json.loads((tmp_path / "rollback.json").read_text(encoding="utf-8"))
    rec = json.loads((tmp_path / "deploy.json").read_text(encoding="utf-8"))
    assert rb["required_level"] == "answering" and rec["pre_cutover"]["health"]["ok"] is False
    assert rb["seconds_breach_to_healthy"] is None and rb["seconds_breach_to_restored"] >= 0


@pytest.mark.parametrize("restore_fails, outcome", [(False, "error_rolled_back"), (True, "error_rollback_failed")])
def test_D2_exception_after_cutover_rolls_back_and_is_recorded_before_reraising(tmp_path, monkeypatch, restore_fails,
                                                                               outcome):
    _cut_over_dep(monkeypatch)
    events = _fake_swap(monkeypatch, None, restore_fails=restore_fails)

    def broken_window(*a, **k):
        raise AttributeError("'list' object has no attribute 'get'")     # e.g. a non-object health JSON

    monkeypatch.setattr(deploy, "health_window", broken_window)
    with pytest.raises(AttributeError):
        deploy.release(AUTO, tmp_path, "r", run_dir=tmp_path, cfg=CFG)
    rec = json.loads((tmp_path / "deploy.json").read_text(encoding="utf-8"))
    assert rec["outcome"] == outcome and rec["error"]["type"] == "AttributeError"
    assert rec["rollback"]["restored_image_id"] == "sha256:prev"
    assert "run sha256:prev" in events                    # rollback attempted by IMAGE ID


def test_D3_deploy_refuses_without_a_running_app_or_a_rollback_target(monkeypatch):
    built = []
    monkeypatch.setattr(deploy, "build_image", lambda src, tag: built.append(tag) or 1.0)
    stopped = FakeDocker(containers={deploy.APP_CONTAINER: {**RUNNING_BASELINE, "running": False}},
                         images={"order-service:baseline": "sha256:base"})
    monkeypatch.setattr(deploy, "_docker", stopped)
    with pytest.raises(deploy.DeployError, match="no running"):
        deploy.deploy(Path("."), "r", CFG)
    pruned = FakeDocker(containers={deploy.APP_CONTAINER: dict(RUNNING_BASELINE)}, images={})   # image gone
    monkeypatch.setattr(deploy, "_docker", pruned)
    with pytest.raises(deploy.DeployError, match="rollback target"):
        deploy.deploy(Path("."), "r", CFG)
    assert built == [] and pruned.runs() == []            # nothing built, nothing started


def test_D3_previous_image_id_is_taken_from_the_running_container_not_the_tag(monkeypatch, owned_lab):
    # P01 R10: container/image changes need the lab lock (owned_lab), as every production caller holds it.
    # the tag was re-pointed (e.g. another run rebuilt the baseline) while the app still runs the old image
    fake = FakeDocker(containers={deploy.APP_CONTAINER: dict(RUNNING_BASELINE)},
                      images={"order-service:baseline": "sha256:rebuilt", "old": "sha256:base",
                              "order-service:r": "sha256:new"})
    monkeypatch.setattr(deploy, "_docker", fake)
    monkeypatch.setattr(deploy, "build_image", lambda src, tag: 1.0)
    monkeypatch.setattr(deploy, "wait_until", lambda cfg, healthy, **k: 1.0)
    monkeypatch.setattr(deploy, "_health", lambda cfg, *a, **k: {"ok": True, "http": 200, "status": "UP", "ms": 1})
    dep = deploy.deploy(Path("."), "r", CFG, smoke=False)
    assert dep["previous_image_id"] == "sha256:base"


def test_D4_empty_probe_list_is_refused_before_cutover(tmp_path, monkeypatch):
    _cut_over_dep(monkeypatch)
    events = _fake_swap(monkeypatch, {"passed": True, "checks": [{"ok": True}], "breach": None, "breach_clock": None})
    monkeypatch.setattr(deploy, "load_probes", lambda *a, **k: [])
    with pytest.raises(deploy.DeployError, match="no probes"):
        deploy.release(AUTO, tmp_path, "r", run_dir=tmp_path, cfg=CFG)
    assert events == [] and not (tmp_path / "deploy.json").exists()
    res = deploy.release(AUTO, tmp_path, "r", run_dir=tmp_path, cfg={**CFG, "allow_health_only_window": True})
    assert res["outcome"] == "promoted"                    # explicitly allowed by config


@pytest.mark.parametrize("probes", [{"name": "x"}, [{"name": "a", "path": "no-slash", "expect_status": 200}],
                                    [{"name": "a", "path": "/x", "expect_status": "200"}],
                                    [{"name": "a", "path": "/x", "expect_status": 200}] * 2])
def test_D4_malformed_probes_are_refused(probes):
    with pytest.raises(deploy.DeployError):
        deploy.validate_probes(probes, CFG)


def test_D5_failed_docker_run_puts_the_previous_container_back(monkeypatch, owned_lab):
    # P01 R10: container/image changes need the lab lock (owned_lab), as every production caller holds it.
    fake = FakeDocker(containers={deploy.APP_CONTAINER: dict(RUNNING_BASELINE)},
                      images={"order-service:baseline": "sha256:base", "order-service:new": "sha256:new"},
                      fail_run="docker: Error response from daemon: range of CPUs is from 0.01 to 1.00")
    monkeypatch.setattr(deploy, "_docker", fake)
    monkeypatch.setattr(time, "sleep", lambda s: None)
    with pytest.raises(deploy.DeployError, match="docker run order-service:new failed"):
        deploy._run_app("order-service:new", CFG)
    app = fake.containers.get(deploy.APP_CONTAINER)
    assert app is not None and app["running"] and app["image_id"] == "sha256:base"


# ------------------------------------------------------------------ no connections out of the lab (deploy._cut_off)

def _lab(**kw):
    return FakeDocker(containers={deploy.APP_CONTAINER: dict(RUNNING_BASELINE)},
                      images={"order-service:baseline": "sha256:base", "order-service:new": "sha256:new"}, **kw)


def test_a_started_app_and_a_smoke_candidate_lose_their_way_out(monkeypatch, owned_lab):
    fake = _lab()
    monkeypatch.setattr(deploy, "_docker", fake)
    monkeypatch.setattr(deploy, "wait_until", lambda cfg, **k: fake.connected and pytest.fail("still connected") or 1.0)
    monkeypatch.setattr(deploy, "_health", lambda cfg, *a, **k: {"ok": True})
    deploy._run_app("order-service:new", CFG)
    assert deploy.smoke_test("order-service:new", CFG)["passed"] is True and fake.connected == set()
    helper = next(c for c in fake.calls if is_cut(c))
    assert helper[helper.index("--network") + 1] == f"container:{deploy.APP_CONTAINER}" and "--pull=never" in helper


def test_an_app_that_cannot_be_cut_off_is_not_deployed(monkeypatch, owned_lab):
    fake = _lab(fail_cut="ip: RTNETLINK answers: Operation not permitted")
    monkeypatch.setattr(deploy, "_docker", fake)
    with pytest.raises(deploy.DeployError, match="could not be cut off from the network: ip: RTNETLINK.*was put back"):
        deploy._run_app("order-service:new", CFG)
    assert fake.containers[deploy.APP_CONTAINER]["image_id"] == "sha256:base"
    smoke = deploy.smoke_test("order-service:new", CFG)
    assert smoke["passed"] is False and "cut off" in smoke["reason"] and deploy.CANDIDATE_CONTAINER not in fake.containers


def test_an_app_that_ended_at_once_is_left_to_the_health_check(monkeypatch, owned_lab):
    fake = _lab(fail_cut="cannot join network of a non running container")
    monkeypatch.setattr(deploy, "_docker", fake)
    fake.containers[deploy.APP_CONTAINER]["running"] = False
    assert deploy._cut_off(deploy.APP_CONTAINER) is None and deploy._cut_off("autoimmune-gone") is None


def test_the_previous_app_is_cut_off_again_when_it_is_put_back(monkeypatch, owned_lab):
    fake = _lab(fail_run="range of CPUs is from 0.01 to 1.00")
    monkeypatch.setattr(deploy, "_docker", fake)
    with pytest.raises(deploy.DeployError, match="was put back"):
        deploy._run_app("order-service:new", CFG)
    assert fake.containers[deploy.APP_CONTAINER]["running"] and fake.connected == set()


class PortBusyOnce(FakeDocker):
    """The first `docker run` creates the container but fails to bind the port (Docker Desktop frees ports late)."""

    def __call__(self, args, timeout=120):
        if args[0] == "run" and not getattr(self, "failed", False):
            self.failed = True
            self.calls.append(list(args))
            labels = dict(args[i + 1].split("=", 1) for i, a in enumerate(args) if a == "--label")
            self.containers[deploy.APP_CONTAINER] = {"image": args[-1], "image_id": "sha256:new", "running": False,
                                                     "labels": labels}
            return self._r(125, "", "Bind for 127.0.0.1:18080 failed: port is already allocated")
        return super().__call__(args, timeout)


def test_D5_port_still_held_is_retried_and_the_half_created_container_of_ours_cleared(monkeypatch, owned_lab):
    fake = PortBusyOnce(containers={deploy.APP_CONTAINER: dict(RUNNING_BASELINE)},
                        images={"order-service:baseline": "sha256:base", "order-service:new": "sha256:new"})
    monkeypatch.setattr(deploy, "_docker", fake)
    monkeypatch.setattr(time, "sleep", lambda s: None)
    deploy._run_app("order-service:new", CFG)
    assert len(fake.runs()) == 2 and fake.containers[deploy.APP_CONTAINER]["running"]
    assert deploy.PREVIOUS_CONTAINER not in fake.containers


def test_D5_name_taken_by_someone_else_mid_swap_puts_nothing_of_theirs_at_risk(monkeypatch, owned_lab):
    class Intruder(FakeDocker):
        def __call__(self, args, timeout=120):
            if args[0] == "run" and args[args.index("--name") + 1] == deploy.APP_CONTAINER:
                self.calls.append(list(args))
                self.containers[deploy.APP_CONTAINER] = {"image": "theirs", "image_id": "sha256:theirs",
                                                         "running": True, "labels": _labels(run_id="intruder")}
                return self._r(125, "", 'Conflict. The container name "/autoimmune-app" is already in use')
            return super().__call__(args, timeout)

    fake = Intruder(containers={deploy.APP_CONTAINER: dict(RUNNING_BASELINE)},
                    images={"order-service:baseline": "sha256:base", "order-service:new": "sha256:new"})
    monkeypatch.setattr(deploy, "_docker", fake)
    monkeypatch.setattr(time, "sleep", lambda s: None)
    with pytest.raises(deploy.ForeignContainer, match="could NOT be put back"):
        deploy._run_app("order-service:new", CFG)
    assert fake.containers[deploy.APP_CONTAINER]["image_id"] == "sha256:theirs"          # untouched
    assert fake.containers[deploy.PREVIOUS_CONTAINER]["image_id"] == "sha256:base"      # ours kept, not deleted


def test_C1_containers_are_labelled_bound_to_loopback_and_never_pulled(monkeypatch, owned_lab):
    fake = FakeDocker(containers={deploy.APP_CONTAINER: dict(RUNNING_BASELINE)},
                      images={"order-service:baseline": "sha256:base", "order-service:new": "sha256:new"})
    monkeypatch.setattr(deploy, "_docker", fake)
    deploy._run_app("order-service:new", CFG, role="candidate")
    run = fake.runs()[-1]
    assert "127.0.0.1:18080:8080" in run and "--pull=never" in run
    assert "autoimmune.run_id=test-run" in run and "autoimmune.role=candidate" in run
    assert fake.containers[deploy.APP_CONTAINER]["image_id"] == "sha256:new"
    assert deploy.PREVIOUS_CONTAINER not in fake.containers     # old one removed once the new one started


@pytest.mark.parametrize("labels, image", [(_labels(run_id="another-run", role="faulty"), "order-service:x"),
                                           ({}, "order-service:hand-started")])
def test_C1_a_container_of_another_run_is_never_replaced(monkeypatch, owned_lab, labels, image):
    fake = FakeDocker(containers={deploy.APP_CONTAINER: {"labels": labels, "image": image, "image_id": "sha256:x",
                                                         "running": True}},
                      images={"order-service:new": "sha256:new", image: "sha256:x"})
    monkeypatch.setattr(deploy, "_docker", fake)
    with pytest.raises(deploy.ForeignContainer, match="not owned by this run"):
        deploy._run_app("order-service:new", CFG)
    # looked, touched nothing. P01 review fixup R1: for an unlabelled container the check also reads the baseline
    # tag's image ID (`docker image inspect`, read only), so "only inspects" replaces "exactly one inspect".
    assert fake.calls and all(c[0] == "inspect" or c[:2] == ["image", "inspect"] for c in fake.calls)
    assert fake.containers[deploy.APP_CONTAINER]["running"]


def test_C1_take_over_replaces_only_containers_labelled_by_another_autoimmune_run(monkeypatch, tmp_path):
    images = {"order-service:new": "sha256:new"}
    with deploy.LabLock("demo-f06-correct", tmp_path / "t.lock", take_over=True):
        left = FakeDocker(containers={deploy.APP_CONTAINER: {"labels": _labels(run_id="detect-f06", role="faulty"),
                                                             "image": "order-service:detect-f06",
                                                             "image_id": "sha256:f", "running": True}}, images=images)
        monkeypatch.setattr(deploy, "_docker", left)
        deploy._run_app("order-service:new", CFG)
        assert left.containers[deploy.APP_CONTAINER]["image_id"] == "sha256:new"
        by_hand = FakeDocker(containers={deploy.APP_CONTAINER: {"labels": {}, "image": "hand", "image_id": "sha256:h",
                                                                "running": True}}, images=images)
        monkeypatch.setattr(deploy, "_docker", by_hand)
        with pytest.raises(deploy.ForeignContainer):
            deploy._run_app("order-service:new", CFG)
        assert by_hand.containers[deploy.APP_CONTAINER]["image_id"] == "sha256:h"
    assert deploy._LAB["take_over"] is False                  # released with the lock


def test_C1_baseline_and_unlabelled_pre_p01_baseline_may_be_replaced(monkeypatch, owned_lab):
    for labels in ({"autoimmune.run_id": "old-run", "autoimmune.role": "baseline"}, {}):
        fake = FakeDocker(containers={deploy.APP_CONTAINER: {**RUNNING_BASELINE, "labels": labels}},
                          images={"order-service:baseline": "sha256:base", "order-service:new": "sha256:new"})
        monkeypatch.setattr(deploy, "_docker", fake)
        deploy._run_app("order-service:new", CFG)
        assert fake.containers[deploy.APP_CONTAINER]["image_id"] == "sha256:new"


def test_D9_approval_display_escapes_terminal_control_characters():
    esc, cr, bel = chr(27), chr(13), chr(7)
    diff = f"--- a/X.java\n+++ b/X.java\n@@ -1 +1 @@\n-a\n+b // {esc}[2K{esc}[1A{cr}hidden{bel}\n{esc}[1A{esc}[2K\n"
    shown = []
    deploy.approve_cli(ESC, diff, input_fn=_ask(["reject"]), out=shown.append, user="u")
    text = "\n".join(shown)
    assert esc not in text and cr not in text and bel not in text
    assert "\\x1b[2K" in text and "\\x0dhidden\\x07" in text      # shown, as escapes


def test_D10_slow_health_endpoint_is_a_latency_breach():
    clock = FakeClock()
    w = window(fake_http(HEALTHY, delay={"/actuator/health": 3.0}, clock=clock), clock=clock)
    assert w["passed"] is False
    assert "/actuator/health took 3000 ms, limit 2000 ms" in w["breach"]["breaches"]


def test_D10_swap_started_at_is_stamped_before_docker_run(monkeypatch):
    ran = []
    monkeypatch.setattr(deploy, "_now", lambda: "after-run" if ran else "before-run")
    monkeypatch.setattr(deploy, "container_info", lambda name=deploy.APP_CONTAINER: dict(RUNNING_BASELINE),
                        raising=False)
    monkeypatch.setattr(deploy, "current_image", lambda: "order-service:baseline")
    monkeypatch.setattr(deploy, "_health", lambda cfg, *a, **k: {"ok": True, "http": 200, "status": "UP", "ms": 1})
    monkeypatch.setattr(deploy, "build_image", lambda src, tag: 1.0)
    monkeypatch.setattr(deploy, "image_id", lambda tag: "sha256:x")
    monkeypatch.setattr(deploy, "_run_app", lambda tag, cfg, *a, **k: ran.append(tag))
    monkeypatch.setattr(deploy, "wait_until", lambda cfg, healthy, **k: 1.0)
    dep = deploy.deploy(Path("."), "r-faulty", CFG, smoke=False)
    assert dep["swap_started_at"] == "before-run"


def test_E3_a_reject_answer_is_recorded_as_human_rejected_not_pending(tmp_path, monkeypatch):
    monkeypatch.setattr(deploy, "deploy", lambda *a, **k: pytest.fail("must not deploy"))
    monkeypatch.setattr(deploy, "prepare", lambda *a, **k: pytest.fail("must not deploy"), raising=False)
    res = deploy.release(ESC, tmp_path, "r", approval=bound("reject"), run_dir=tmp_path, cfg=CFG)
    assert res["deployed"] is False and res["awaiting_review"] is False and res["outcome"] == "human_rejected"
    assert "rejected by u" in res["reason"]
    res = deploy.release(ESC, tmp_path, "r", approval=bound("no_answer"), run_dir=tmp_path, cfg=CFG,
                         candidate_id="c1", patch_sha256=record.patch_sha256(DIFF))
    assert res["awaiting_review"] is True and res["outcome"] == "awaiting_review"


def test_E4_an_answer_read_from_a_non_tty_stdin_is_not_a_human_review(tmp_path, monkeypatch):
    monkeypatch.setattr(deploy, "_stdin_isatty", lambda: False, raising=False)     # also under `pytest -s`
    rec = deploy.approve_cli(ESC, DIFF, input_fn=_ask(["approve"]), out=lambda s: None, user="u",
                             candidate_id="c1")             # piped answer, no explicit source
    assert rec["approval_source"] == "stdin_noninteractive" and rec["answer"] == "approve"
    assert (rec["candidate_id"], rec["patch_sha256"], rec["policy_version"]) == ("c1", record.patch_sha256(DIFF), "v")
    monkeypatch.setattr(deploy, "prepare", lambda *a, **k: pytest.fail("must not deploy"))
    res = deploy.release(ESC, tmp_path, "r", approval=rec, run_dir=tmp_path, cfg=CFG, candidate_id="c1",
                         patch_sha256=record.patch_sha256(DIFF))
    assert res["deployed"] is False and res["outcome"] == "awaiting_review" and "non-interactive" in res["reason"]
    relayed = deploy.approve_cli(ESC, DIFF, input_fn=_ask(["approve"]), out=lambda s: None, user="u",
                                 candidate_id="c1", source="human_relayed", isatty=lambda: False)
    assert relayed["approval_source"] == "human_relayed"
    assert deploy.may_deploy(ESC, relayed, candidate_id="c1", patch_sha256=record.patch_sha256(DIFF))[0] is True


def test_PR1_record_probes_keeps_probes_it_does_not_know(tmp_path, monkeypatch):
    (tmp_path / "config").mkdir()
    extra = {"name": "search-alice-uppercase", "path": "/api/orders/search?customer=ALICE", "expect_status": 200,
             "expect_body": "[]"}
    (tmp_path / "config" / "probes.yaml").write_text(json.dumps([extra]), encoding="utf-8")
    monkeypatch.setattr(deploy, "current_image", lambda: deploy.BASELINE_TAG)
    monkeypatch.setattr(deploy, "is_baseline_running", lambda: True)     # review fixup R4: checked by image ID
    probes = deploy.record_probes(tmp_path, CFG, http_get=lambda url, timeout=None: SimpleNamespace(
        status_code=200, text="1"))
    import yaml
    saved = yaml.safe_load((tmp_path / "config" / "probes.yaml").read_text(encoding="utf-8"))
    assert extra in saved and extra in probes and len(saved) == len(deploy.PROBE_PATHS) + 1
    assert "search-alice-uppercase" in (tmp_path / "config" / "probes.yaml").read_text(encoding="utf-8").split("- ")[0]


def test_probes_can_be_measured_without_replacing_the_published_file(tmp_path, monkeypatch):
    path = tmp_path / "config" / "probes.yaml"
    path.parent.mkdir()
    path.write_text("[]\n", encoding="utf-8")
    monkeypatch.setattr(deploy, "is_baseline_running", lambda: True)
    probes = deploy.record_probes(tmp_path, CFG, write=False, http_get=lambda url, timeout=None: SimpleNamespace(
        status_code=200, text="1"))
    assert len(probes) == len(deploy.PROBE_PATHS) and path.read_text(encoding="utf-8") == "[]\n"


# ====================================================================== P01 review fixups (R1-R4)

OCI_LABELS = {"org.opencontainers.image.ref.name": "ubuntu", "org.opencontainers.image.version": "24.04"}


@pytest.mark.parametrize("image", ["order-service:baseline", "sha256:base"])
def test_R1_unlabelled_baseline_with_inherited_image_labels_may_be_replaced(monkeypatch, owned_lab, image):
    """A pre-P01 baseline container also carries the labels of its image (eclipse-temurin's OCI labels). It is
    unlabelled for AutoImmune (no autoimmune.* key) and runs the baseline, by tag or by the baseline's image ID."""
    fake = FakeDocker(containers={deploy.APP_CONTAINER: {"labels": dict(OCI_LABELS), "image": image,
                                                         "image_id": "sha256:base", "running": True}},
                      images={"order-service:baseline": "sha256:base", "order-service:new": "sha256:new"})
    monkeypatch.setattr(deploy, "_docker", fake)
    deploy._run_app("order-service:new", CFG)
    assert fake.containers[deploy.APP_CONTAINER]["image_id"] == "sha256:new"


def test_R1_unlabelled_non_baseline_container_is_refused_with_an_accurate_message(monkeypatch, owned_lab):
    fake = FakeDocker(containers={deploy.APP_CONTAINER: {"labels": dict(OCI_LABELS), "image": "order-service:hand",
                                                         "image_id": "sha256:hand", "running": True}},
                      images={"order-service:baseline": "sha256:base", "order-service:new": "sha256:new"})
    monkeypatch.setattr(deploy, "_docker", fake)
    with pytest.raises(deploy.ForeignContainer) as ei:
        deploy._run_app("order-service:new", CFG)
    msg = str(ei.value)
    assert "no autoimmune.* labels" in msg and "docker rm -f autoimmune-app" in msg
    assert "run None" not in msg and "--take-over" not in msg          # --take-over cannot help here
    assert fake.containers[deploy.APP_CONTAINER]["image_id"] == "sha256:hand"


def test_R1_labels_that_cannot_be_read_are_never_taken_for_an_unlabelled_baseline(monkeypatch, owned_lab):
    class Garbled(FakeDocker):
        def __call__(self, args, timeout=120):
            r = super().__call__(args, timeout)
            if args[0] == "inspect" and r.returncode == 0 and "{{json .Config.Labels}}" in args[2]:
                r.stdout = "{not json" + r.stdout[r.stdout.index("\t"):]
            return r

    fake = Garbled(containers={deploy.APP_CONTAINER: dict(RUNNING_BASELINE, labels={})},
                   images={"order-service:baseline": "sha256:base", "order-service:new": "sha256:new"})
    monkeypatch.setattr(deploy, "_docker", fake)
    with pytest.raises(deploy.ForeignContainer, match="could not be read"):
        deploy._run_app("order-service:new", CFG)
    assert fake.containers[deploy.APP_CONTAINER]["image_id"] == "sha256:base"


def test_R1_prepare_records_an_unlabelled_baseline_as_a_baseline_so_a_rollback_restores_it_as_one(monkeypatch):
    fake = FakeDocker(containers={deploy.APP_CONTAINER: {"labels": dict(OCI_LABELS), "image": "order-service:baseline",
                                                         "image_id": "sha256:base", "running": True}},
                      images={"order-service:baseline": "sha256:base", "order-service:r": "sha256:new"})
    monkeypatch.setattr(deploy, "_docker", fake)
    monkeypatch.setattr(deploy, "build_image", lambda src, tag: 1.0)
    monkeypatch.setattr(deploy, "_health", lambda cfg, *a, **k: {"ok": True, "http": 200, "status": "UP", "ms": 1})
    prep = deploy.prepare(Path("."), "r", CFG, smoke=False)
    assert prep["pre_cutover"]["role"] == "baseline" and prep["pre_cutover"]["run_id"] is None


@pytest.mark.parametrize("pre_health, wait_healthy, level, basis", [
    ({"ok": True, "http": 200, "status": "UP", "ms": 3}, True, "UP", "pre_cutover_up"),
    ({"ok": False, "http": 503, "status": "DOWN", "ms": 3}, False, "answering", "pre_cutover_answered_not_up"),
    ({"ok": False, "http": None, "status": None, "ms": 5000, "error": "Timeout"}, True, "UP",
     "pre_cutover_health_unknown"),
])
def test_R2_rollback_relaxes_to_answering_only_when_the_app_answered_not_up_before_the_cutover(
        tmp_path, monkeypatch, pre_health, wait_healthy, level, basis):
    breach = {"ok": False, "breaches": ["probe x returned http=500"]}
    events = _fake_swap(monkeypatch, {"passed": False, "checks": [breach], "breach": breach,
                                      "breach_clock": time.monotonic()})
    prep = _prep()
    prep["pre_cutover"]["health"] = pre_health
    monkeypatch.setattr(deploy, "prepare", lambda src, run_id, cfg, smoke=True: prep)
    res = deploy.release(AUTO, tmp_path, "r", run_dir=tmp_path, cfg=CFG)
    assert events[-1] == f"wait healthy={wait_healthy}" and res["outcome"] == "rolled_back"
    rb = json.loads((tmp_path / "rollback.json").read_text(encoding="utf-8"))
    assert rb["required_level"] == level and rb["required_level_basis"] == basis


def test_R3_long_run_ids_never_share_an_image_tag():
    rid = "f06-rule-scripted-" + "x" * 97                       # 115 characters: a valid run id
    tags = [deploy.image_tag(f"{rid}-{s}") for s in ("F06-scripted-correct-1", "F06-scripted-correct-2", "faulty")]
    assert len(set(tags)) == 3
    for t in tags:
        name = t.split(":", 1)[1]
        assert len(name) <= 128 and __import__("re").fullmatch(r"[a-z0-9_][a-z0-9_.-]*", name)
    assert deploy.image_tag("t1-c1") == "order-service:t1-c1"   # short ids keep their readable tag


def test_R4_a_baseline_restored_by_image_id_is_recognised_as_the_baseline(tmp_path, monkeypatch, owned_lab):
    """After a rollback or an invalid-window restore, the baseline runs BY IMAGE ID (.Config.Image 'sha256:...')."""
    fake = FakeDocker(containers={deploy.APP_CONTAINER: {"labels": _labels(role="baseline"), "image": "sha256:base",
                                                         "image_id": "sha256:base", "running": True}},
                      images={"order-service:baseline": "sha256:base"}, source=_app_source(tmp_path))
    monkeypatch.setattr(deploy, "_docker", fake)
    monkeypatch.setattr(deploy, "_health", lambda cfg, *a, **k: {"ok": True, "http": 200, "status": "UP", "ms": 1})
    monkeypatch.setattr(deploy, "build_image", lambda *a, **k: pytest.fail("the running baseline must be reused"))
    assert deploy.restore_baseline(CFG)["status"] == "already_healthy"
    assert deploy.start_baseline(tmp_path, CFG)["already_running"] is True
    (tmp_path / "config").mkdir()
    deploy.record_probes(tmp_path, CFG, http_get=lambda url, timeout=None: SimpleNamespace(status_code=200, text="1"))
    assert fake.runs() == [] and (tmp_path / "config" / "probes.yaml").is_file()


def _app_source(repo, text="class Healthy {}"):
    """A one-file service in <repo>/app; returns the digest a current baseline image carries."""
    (repo / "app").mkdir(exist_ok=True)
    (repo / "app" / "pom.xml").write_text(text, encoding="utf-8")
    return deploy.source_sha256(repo / "app")


@pytest.mark.parametrize("label", ["", "0" * 64])
def test_a_baseline_built_from_older_service_code_is_rebuilt(tmp_path, monkeypatch, owned_lab, label):
    """After app/ (or its libraries) changed, the running baseline is an old build even though its image ID matches
    the tag. Reusing it would compare every repair with a service that no longer exists."""
    fake = FakeDocker(containers={deploy.APP_CONTAINER: dict(RUNNING_BASELINE)},
                      images={"order-service:baseline": "sha256:base"}, source=label)
    _app_source(tmp_path)
    built = []
    monkeypatch.setattr(deploy, "_docker", fake)
    monkeypatch.setattr(deploy, "_health", lambda cfg, *a, **k: {"ok": True, "http": 200, "status": "UP", "ms": 1})
    monkeypatch.setattr(deploy, "build_image", lambda src, tag: built.append((Path(src).name, tag)) or 1.0)
    assert deploy.is_baseline_running() is True and deploy.baseline_is_current(tmp_path) is False
    deploy.start_baseline(tmp_path, CFG)
    assert built == [("app", deploy.BASELINE_TAG)]
    fake.source = _app_source(tmp_path)
    assert deploy.baseline_is_current(tmp_path) is True
    _app_source(tmp_path, "class Changed {}")
    assert deploy.baseline_is_current(tmp_path) is False


def test_source_digest_ignores_build_output(tmp_path):
    before = _app_source(tmp_path)
    (tmp_path / "app" / "target").mkdir()
    (tmp_path / "app" / "target" / "x.class").write_bytes(b"1")
    assert deploy.source_sha256(tmp_path / "app") == before
    package = tmp_path / "app" / "src" / "target"                # only the build folder at the top is output
    package.mkdir(parents=True)
    (package / "X.java").write_bytes(b"1")
    assert deploy.source_sha256(tmp_path / "app") != before


# ------------------------------------------------- the health window of an experiment (health-window-v4)

def _exercise(findings=(), unmeasured=(), calls=None):
    def run():
        if calls is not None:
            calls.append(1)
        return {"findings": [{"rule": "resource_growth", "evidence": e} for e in findings],
                "unmeasured": list(unmeasured), "loads": [], "leaks": [], "concurrency": []}
    return run


def _window_with(exercise, http=None, cfg=CFG):
    clock = FakeClock()
    return deploy.health_window(cfg, PROBES, http_get=http or fake_http(HEALTHY), clock=clock, sleep=clock.sleep,
                                exercise=exercise)


def test_the_active_monitor_runs_at_the_start_and_the_end_of_the_window():
    calls = []
    w = _window_with(_exercise(calls=calls))
    assert w["passed"] is True and len(calls) == 2
    assert "exercise" in w["checks"][0] and "exercise" in w["checks"][-1]
    assert not any("exercise" in c for c in w["checks"][1:-1])


@pytest.mark.parametrize("bad, text", [
    ({"findings": ["41 more open files"]}, "41 more open files"),
    ({"unmeasured": ["order-lookup: timeout"]}, "could not be measured, so not a pass: order-lookup: timeout"),
])
def test_a_finding_or_a_missing_measurement_is_a_breach(bad, text):
    w = _window_with(_exercise(**bad))
    assert w["passed"] is False and len(w["checks"]) == 1 and text in w["breach"]["breaches"][0]


def _slow_window(seconds):
    clock = FakeClock()

    def slow():
        clock.t += seconds
        return _exercise()()
    return deploy.health_window(CFG, PROBES, http_get=fake_http(HEALTHY), clock=clock, sleep=clock.sleep, exercise=slow)


def test_the_time_of_the_active_monitor_neither_looks_frozen_nor_shortens_the_window():
    w = _slow_window(90)
    assert w["passed"] is True and not w.get("invalid")
    times = [c["t_s"] for c in w["checks"]]
    assert len(times) == 11 and times[0] == 90.0 and times[1:4] == [93.0, 96.0, 99.0] and times[-1] == 210.0


def test_an_active_monitor_that_was_frozen_makes_the_window_invalid():
    w = _slow_window(5000)
    assert w["passed"] is None and w["invalid"]["sign"] == "the active monitor outlasted its time limits"


def test_a_probe_with_several_right_statuses_and_an_unrecorded_body():
    probe = {"name": "closed", "path": "/closed", "expect_status": [403, 500], "record_body": False}
    for status, ok in ((403, True), (500, True), (200, False)):
        c = deploy.check_once(CFG, [probe], fake_http({**HEALTHY, "/closed": (status, "db.password=x")}), FakeClock())
        assert c["ok"] is ok and c["probes"][0]["body"] is None and "password" not in json.dumps(c)


def test_R4_an_older_baseline_build_is_not_taken_for_the_current_one(monkeypatch):
    # the container runs from the tag, but the tag has since been re-pointed to a new build
    fake = FakeDocker(containers={deploy.APP_CONTAINER: dict(RUNNING_BASELINE)},
                      images={"order-service:baseline": "sha256:rebuilt"})
    monkeypatch.setattr(deploy, "_docker", fake)
    assert deploy.is_baseline_running() is False
    fake.images["order-service:baseline"] = "sha256:base"
    assert deploy.is_baseline_running() is True
    fake.containers[deploy.APP_CONTAINER]["running"] = False
    assert deploy.is_baseline_running() is False


@pytest.mark.parametrize("action", ["run_app", "smoke_test", "build_image", "restore_baseline"])
def test_R10_the_shared_lab_is_never_changed_without_the_lab_lock(monkeypatch, action):
    """Found while fixing the review: a non-hermetic test reached deploy.restore_baseline() without the lab lock and
    replaced the real autoimmune-app (labelled run_id=unowned). Every production caller holds deploy.LabLock, so a
    container or image change without it is refused before any Docker command."""
    fake = FakeDocker(containers={deploy.APP_CONTAINER: {**RUNNING_BASELINE, "running": False}},
                      images={"order-service:baseline": "sha256:base", "order-service:new": "sha256:new"})
    monkeypatch.setattr(deploy, "_docker", fake)
    monkeypatch.setattr(deploy, "_health", lambda cfg, *a, **k: {"ok": False, "http": None, "status": None, "ms": 1})
    monkeypatch.setattr(deploy, "wait_until", lambda cfg, healthy, **k: 1.0)          # never wait for real
    monkeypatch.setattr(time, "sleep", lambda s: None)
    assert deploy.lab_owner() is None
    call = {"run_app": lambda: deploy._run_app("order-service:new", CFG),
            "smoke_test": lambda: deploy.smoke_test("order-service:new", CFG),
            "build_image": lambda: deploy.build_image(Path("."), "order-service:new"),
            "restore_baseline": lambda: deploy.restore_baseline(CFG)}[action]
    with pytest.raises(getattr(deploy, "LabNotHeld", deploy.DeployError), match="lab lock"):   # name-agnostic
        call()
    assert [c for c in fake.calls if c[0] not in ("inspect", "image")] == []        # nothing changed
    assert fake.containers[deploy.APP_CONTAINER]["image_id"] == "sha256:base"


# ------------------------------------------------- the active monitor of an experiment decides about a release

@pytest.mark.parametrize("found, outcome", [({}, "promoted"), ({"findings": ["41 more open files"]}, "rolled_back"),
                                            ({"unmeasured": ["order-lookup: timeout"]}, "rolled_back")])
def test_release_judges_a_candidate_with_the_probes_and_the_active_checks_of_the_experiment(tmp_path, monkeypatch, found, outcome):
    window_of, clock, http = deploy.health_window, FakeClock(), fake_http(HEALTHY)
    events, exercised = _fake_swap(monkeypatch, None), []
    monkeypatch.setattr(deploy, "health_window", lambda cfg, probes=None, **k: window_of(
        cfg, probes, http_get=http, clock=clock, sleep=clock.sleep, **k))              # the real window on a fake clock
    record_of = {"name": "x-v1", "sha256": "f" * 64}
    exp = SimpleNamespace(probes=PROBES[:1], record=lambda: record_of,
                          spec={"health_window_version": "health-window-x", "observer_version": "observer-x"})
    monitor = SimpleNamespace(exp=exp, exercise=lambda image: exercised.append(image) or _exercise(**found)())

    res = deploy.release(AUTO, tmp_path, "r", run_dir=tmp_path, cfg=CFG, monitor=monitor)

    assert res["outcome"] == outcome and res["rolled_back"] is (outcome == "rolled_back")
    assert exercised == ["sha256:new"] * (2 if outcome == "promoted" else 1)            # the candidate, by image ID
    assert ("run sha256:prev" in events) is (outcome == "rolled_back")
    assert set(http.calls) == {PROBES[0]["path"]}                                       # the experiment's probes, no others
    saved = json.loads((tmp_path / "deploy.json").read_text(encoding="utf-8"))
    assert saved["probes"] == PROBES[:1] and saved["experiment"] == record_of
    assert (saved["health_window_version"], saved["observer_version"]) == ("health-window-x", "observer-x")
    if outcome == "rolled_back":
        assert "".join(*found.values()) in res["reason"]
