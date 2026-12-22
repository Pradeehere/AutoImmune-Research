"""Recovery of interrupted runs: abandoned vs active, ownership, idempotency, concurrency. Docker is faked."""

import json
import os
import socket
import subprocess
import sys
import time

import pytest

from pipeline import __main__ as cli
from pipeline import deploy, docker_health, record, recovery

RUN = "f01-rule-scripted-20261219t061721z"
BASE_ID = "sha256:" + "b" * 64


class FakeLab:
    """A tiny Docker: containers by name, one baseline image."""

    def __init__(self):
        self.containers, self.calls, self.available = {}, [], True

    def add(self, name, run_id=None, role=None, image="order-service:x-faulty", image_id="sha256:" + "f" * 64,
            running=False, labels="auto"):
        if labels == "auto":
            labels = {k: v for k, v in ((deploy.LABEL_RUN, run_id), (deploy.LABEL_ROLE, role)) if v}
        self.containers[name] = {"labels": labels, "image": image, "image_id": image_id, "running": running}

    def docker(self, args, timeout=120):
        self.calls.append(args)
        done = lambda code=0, out="", err="": subprocess.CompletedProcess(args, code, out, err)  # noqa: E731
        if args[0] == "version":
            return done(0, "29.0\n") if self.available else done(1, "", "failed to connect to the docker API")
        if args[0] == "inspect":
            box = self.containers.get(args[-1])
            if box is None:
                return done(1, "", "no such object")
            if args[2] == deploy.INFO_FORMAT:
                labels = box["labels"] if isinstance(box["labels"], str) else json.dumps(box["labels"])
                return done(0, f"{labels}\t{box['image']}\t{box['image_id']}\t{str(box['running']).lower()}\n")
            return done(0, (box["image_id"] if box["running"] else "") + "\n")
        if args[:2] == ["image", "inspect"]:
            return done(0, BASE_ID + "\n") if args[-1] in (deploy.BASELINE_TAG, BASE_ID) else done(1)
        if args[0] == "rm":
            self.containers.pop(args[-1], None)
            return done()
        if args[0] == "kill":
            self.containers[args[-1]]["running"] = False
            return done()
        if args[0] == "rename":
            self.containers[args[2]] = self.containers.pop(args[1])
            return done()
        if args[0] == "run" and args[-3:] == ["route", "del", "default"]:
            return done()                                                         # deploy._cut_off
        if args[0] == "run":
            self.add(args[args.index("--name") + 1], deploy.lab_owner(), "baseline", image=args[-1], image_id=BASE_ID,
                     running=True)
            return done()
        raise AssertionError(f"unexpected docker call {args}")

    @property
    def changes(self):
        return [c for c in self.calls if c[0] in ("rm", "kill", "rename", "run", "start")]


@pytest.fixture
def lab(tmp_path, monkeypatch):
    fake = FakeLab()
    monkeypatch.setattr(deploy, "_docker", fake.docker)
    monkeypatch.setattr(deploy, "LAB_LOCK_PATH", tmp_path / "lab.lock")
    monkeypatch.setattr(deploy, "_health", lambda cfg, *a, **k: {"ok": True, "http": 200, "status": "UP"})
    monkeypatch.setattr(deploy, "wait_until", lambda *a, **k: 1.0)
    fake.data, fake.checkout = tmp_path / "data", tmp_path / "checkout"
    monkeypatch.setattr(deploy, "REPO", fake.checkout)                                               # never the real runs
    return fake


def write_run(lab, run_id=RUN, outcome="running", owner="legacy", under=None):
    folder = (under or lab.data) / "runs" / run_id
    folder.mkdir(parents=True)
    meta = {"run_id": run_id, "fault_id": "F01", "outcome": outcome, "started_at": "20261219T061721Z"}
    if owner != "legacy":
        meta["owner"] = owner
    (folder / "run.json").write_text(json.dumps(meta), encoding="utf-8")
    (folder / "incident.json").write_text("{}", encoding="utf-8")
    return folder


def dead_owner(**changes):
    return {"host": socket.gethostname(), "pid": 4_000_000, "process_started_at": 1.0,
            "lab_lock": str(deploy.LAB_LOCK_PATH), **changes}


def test_the_faulty_container_of_a_power_loss_is_replaced_and_the_legacy_run_record_stays_identical(lab):
    folder = write_run(lab)
    lab.add(deploy.APP_CONTAINER, RUN, "faulty")
    original = (folder / "run.json").read_bytes()
    plan = recovery.recover(lab.data)
    assert plan["applied"] is False and len(plan["plan"]) == 2 and not lab.changes      # the default changes nothing
    assert not (folder / "recovery.json").exists()

    done = recovery.recover(lab.data, apply=True)
    assert done["applied"] and done["baseline"]["image_id"] == BASE_ID
    assert lab.containers[deploy.APP_CONTAINER]["image_id"] == BASE_ID
    assert deploy.PREVIOUS_CONTAINER not in lab.containers
    assert (folder / "run.json").read_bytes() == original
    record = json.loads((folder / "recovery.json").read_text())
    assert [e["action"] for e in record["events"]] == ["marked_interrupted", "container_replaced"]
    assert record["events"][0]["last_artifact"] in ("run.json", "incident.json")


@pytest.mark.parametrize("where", ["post_freeze/faults-v3", "lab", "lab/faults-v3"])
def test_a_run_in_another_folder_of_the_checkout_is_recovered_without_naming_the_folder(lab, where, capsys):
    folder = write_run(lab, owner=dead_owner(), under=lab.checkout / where)
    lab.add(deploy.APP_CONTAINER, RUN, "faulty", running=True)
    assert recovery.blocking()["state"] == "recoverable"
    assert cli.main(["status"]) == 1 and "recover --apply" in capsys.readouterr().out
    assert cli.main(["recover", "--apply"]) == 0
    assert deploy.is_baseline_running()
    assert json.loads((folder / "run.json").read_text(encoding="utf-8"))["outcome"] == "interrupted"
    events = json.loads((folder / "recovery.json").read_text(encoding="utf-8"))["events"]
    assert [e["action"] for e in events] == ["marked_interrupted", "container_replaced"]


def test_an_active_run_in_another_folder_is_never_touched(lab):
    alive = dead_owner(pid=os.getpid(), process_started_at=recovery.process_started_at(os.getpid()), lab_lock="other.lock")
    write_run(lab, owner=alive, under=lab.checkout / "post_freeze" / "faults-v3")
    write_run(lab, outcome="completed")                                  # the same id, long finished, in the named folder
    lab.add(deploy.APP_CONTAINER, RUN, "faulty", running=True)
    with pytest.raises(deploy.ForeignContainer):
        recovery.recover(lab.data, apply=True)
    assert not lab.changes


def test_a_run_record_names_neither_the_computer_nor_a_folder_of_its_user(lab):
    owner = json.dumps(recovery.owner_record())
    assert socket.gethostname() not in owner and str(deploy.LAB_LOCK_PATH.parent) not in owner
    folder = write_run(lab, owner={**recovery.owner_record(), "pid": 4_000_000, "process_started_at": 1.0})
    assert recovery.run_state(folder, lock_is_ours=False)["state"] == "abandoned"          # and is still recognised
    assert recovery.run_state(folder, lock_is_ours=True)["state"] == "abandoned"


def test_repeating_a_recovery_changes_nothing(lab):
    folder = write_run(lab, owner=dead_owner())
    lab.add(deploy.APP_CONTAINER, RUN, "faulty")
    recovery.recover(lab.data, apply=True)
    before, calls = (folder / "recovery.json").read_bytes(), len(lab.changes)
    again = recovery.recover(lab.data, apply=True)
    assert again["actions"] == [] and len(lab.changes) == calls
    assert (folder / "recovery.json").read_bytes() == before


def test_a_run_with_an_owner_is_closed_as_interrupted_never_as_completed(lab):
    folder = write_run(lab, owner=dead_owner())
    recovery.recover(lab.data, apply=True)
    meta = json.loads((folder / "run.json").read_text())
    assert meta["outcome"] == "interrupted" and meta["ended_at"] is None and "recovery.json" in meta["error"]


def test_old_unclosed_runs_without_a_container_are_left_alone(lab):
    folder = write_run(lab)
    result = recovery.recover(lab.data, apply=True)
    assert result["actions"] == [] and not (folder / "recovery.json").exists()


@pytest.mark.parametrize("box, words", [
    (dict(labels={}), "no AutoImmune run label"),                                     # started by hand
    (dict(run_id="f06-other-checkout", role="app"), "is not recorded in"),            # another checkout or data dir
    (dict(run_id="release-5235dbe6", role="app"), "platform release"),                # the worker's job
    (dict(labels="not json"), "could not be read"),
    (dict(run_id="../../etc", role="app"), "is not recorded in"),
])
def test_a_container_of_unknown_owner_is_refused_and_nothing_changes(lab, box, words):
    folder = write_run(lab, owner=dead_owner())
    lab.add(deploy.APP_CONTAINER, **box, running=True)
    with pytest.raises(deploy.ForeignContainer, match="nothing was changed"):
        recovery.recover(lab.data, apply=True)
    assert not lab.changes and not (folder / "recovery.json").exists()
    status = recovery.status(lab.data)
    assert status["refused_containers"] == [deploy.APP_CONTAINER] and words in status["containers"][0]["reason"]


def test_a_live_process_with_another_lock_file_is_not_abandoned(lab):
    owner = dead_owner(pid=os.getpid(), process_started_at=recovery.process_started_at(os.getpid()), lab_lock="other")
    write_run(lab, owner=owner)
    lab.add(deploy.APP_CONTAINER, RUN, "app", running=True)
    assert recovery.status(lab.data)["open_runs"][0]["state"] == "active"
    with pytest.raises(deploy.ForeignContainer):
        recovery.recover(lab.data, apply=True)
    assert not lab.changes


def test_a_reused_pid_does_not_make_an_old_run_look_alive(lab):
    write_run(lab, owner=dead_owner(pid=os.getpid(), process_started_at=1.0, lab_lock="other"))
    assert recovery.status(lab.data)["open_runs"][0]["state"] == "abandoned"


def test_a_run_from_another_computer_cannot_be_judged(lab):
    write_run(lab, owner=dead_owner(host="another-computer", lab_lock="other"))
    assert recovery.status(lab.data)["open_runs"][0]["state"] == "unknown"


def test_recovery_waits_for_nobody_while_a_run_or_another_recovery_holds_the_lab(lab):
    write_run(lab, owner=dead_owner())
    holder = subprocess.Popen(
        [sys.executable, "-c", "import sys,time; from pipeline import deploy; "
         "deploy.LabLock('other-run', sys.argv[1]).acquire(); print('held', flush=True); time.sleep(60)",
         str(deploy.LAB_LOCK_PATH)], stdout=subprocess.PIPE, text=True, cwd=record.REPO)
    try:
        assert holder.stdout.readline().strip() == "held"
        with pytest.raises(deploy.LabBusy):
            recovery.recover(lab.data, apply=True)
        status = recovery.status(lab.data)
        assert status["lab_lock"] == "held" and status["open_runs"][0]["state"] in ("abandoned", "unknown")
    finally:
        holder.kill()
        holder.wait()
    # The lock dies with its process, but Windows releases it a moment after the process has ended.
    deadline = time.monotonic() + 15
    while True:
        try:
            assert recovery.recover(lab.data, apply=True)["applied"]
            break
        except deploy.LabBusy:
            assert time.monotonic() < deadline, "the lock outlived the process that held it"
            time.sleep(0.05)


def test_docker_down_records_the_run_but_never_claims_a_recovered_lab(lab):
    lab.available = False
    folder = write_run(lab, owner=dead_owner())
    result = recovery.recover(lab.data, apply=True)
    assert result["actions"] == [f"recorded run {RUN} as interrupted"] and "baseline" not in result
    assert json.loads((folder / "recovery.json").read_text())["events"][0]["docker"]["available"] is False


def test_the_run_command_refuses_a_blocked_lab_before_creating_a_run(lab, capsys, monkeypatch):
    write_run(lab)
    lab.add(deploy.APP_CONTAINER, RUN, "faulty")
    from pipeline import orchestrator
    monkeypatch.setattr(orchestrator, "run", lambda *a, **k: pytest.fail("the run must not start"))
    args = ["run", "--fault", "F06", "--diag-mode", "rule", "--patch-mode", "scripted", "--data-dir", str(lab.data)]
    assert cli.main(args) == 2
    assert "--recover" in capsys.readouterr().err and not lab.changes


def test_run_with_recover_restores_the_baseline_and_then_starts(lab, monkeypatch):
    write_run(lab)
    lab.add(deploy.APP_CONTAINER, RUN, "faulty")
    started = []
    from pipeline import orchestrator
    monkeypatch.setattr(orchestrator, "run", lambda *a, **k: started.append(a))
    assert cli.main(["run", "--fault", "F06", "--diag-mode", "rule", "--patch-mode", "scripted", "--recover",
                     "--skip-preflight", "--data-dir", str(lab.data)]) == 0
    assert started and lab.containers[deploy.APP_CONTAINER]["image_id"] == BASE_ID


@pytest.mark.parametrize("containers", [
    {deploy.PREVIOUS_CONTAINER: dict(run_id="f06-x", role="baseline", image_id=BASE_ID)},      # killed between rename and run
    {deploy.PREVIOUS_CONTAINER: dict(run_id=RUN, role="faulty")},
    {deploy.APP_CONTAINER: dict(run_id="f06-x", role="baseline", image_id=BASE_ID)},           # stopped, e.g. by a restart
])
def test_a_missing_or_stopped_app_is_not_a_ready_lab(lab, containers):
    write_run(lab, owner=dead_owner())
    for name, box in containers.items():
        lab.add(name, **box, running=False)
    before = recovery.status(lab.data)
    assert before["recovery_needed"] and "recover --apply" in recovery.format_status(before)
    assert any(deploy.BASELINE_TAG in step for step in recovery.recover(lab.data)["plan"]) and not lab.changes
    recovery.recover(lab.data, apply=True)
    app = lab.containers[deploy.APP_CONTAINER]
    assert app["image_id"] == BASE_ID and app["running"] and deploy.PREVIOUS_CONTAINER not in lab.containers
    after = recovery.status(lab.data)
    assert not after["recovery_needed"] and "the lab is ready" in recovery.format_status(after)


def test_a_swap_of_an_active_run_is_not_taken_for_a_broken_lab(lab):
    lab.add(deploy.PREVIOUS_CONTAINER, "f06-x", "baseline", image_id=BASE_ID)
    assert recovery.inspect_lab(lab.data, lock_is_ours=False)["recovery_needed"] is False
    lab.containers.clear()                                                  # a lab that never ran is ready too
    assert recovery.status(lab.data)["recovery_needed"] is False


def test_a_run_json_that_could_not_be_written_is_closed_by_the_next_recovery(lab, monkeypatch):
    folder = write_run(lab, owner=dead_owner())
    lab.add(deploy.APP_CONTAINER, RUN, "faulty")
    replace = os.replace

    def busy(source, target):
        if str(target).endswith("run.json"):
            raise PermissionError(13, "another program has the file open")
        replace(source, target)
    monkeypatch.setattr(recovery.os, "replace", busy)
    first = recovery.recover(lab.data, apply=True)
    assert "NOT recorded" in first["actions"][0] and lab.containers[deploy.APP_CONTAINER]["image_id"] == BASE_ID
    assert json.loads((folder / "run.json").read_text())["outcome"] == "running"
    assert not list(folder.glob(".*.tmp"))
    monkeypatch.setattr(recovery.os, "replace", replace)
    assert recovery.status(lab.data)["abandoned_runs"] == [RUN]
    recovery.recover(lab.data, apply=True)
    assert json.loads((folder / "run.json").read_text())["outcome"] == "interrupted"
    events = json.loads((folder / "recovery.json").read_text())["events"]
    assert [e["action"] for e in events].count("marked_interrupted") == 1


def test_a_process_that_may_not_be_inspected_can_be_the_run(lab):
    """The first process of the system: always there, and not to be opened by a normal account."""
    pid = 4 if sys.platform == "win32" else 1
    exists, started = recovery._process(pid)
    if started is not None:
        pytest.skip("this account may inspect the system's first process")
    assert exists is None and recovery._process(4_000_000) == (False, None)
    write_run(lab, owner=dead_owner(pid=pid, lab_lock="other"))
    lab.add(deploy.APP_CONTAINER, RUN, "app", running=True)
    assert recovery.status(lab.data)["open_runs"][0]["state"] == "unknown"
    with pytest.raises(deploy.ForeignContainer):
        recovery.recover(lab.data, apply=True)
    assert not lab.changes


@pytest.mark.skipif(sys.platform == "win32", reason="signal 0 is a question on POSIX only")
@pytest.mark.parametrize("answer, exists", [(None, None), (PermissionError(1, "no"), None), (ProcessLookupError(3, "no"), False)])
def test_a_hidden_proc_entry_does_not_mean_that_the_process_ended(monkeypatch, answer, exists):
    def kill(pid, signal):
        assert signal == 0
        if answer:
            raise answer
    monkeypatch.setattr(recovery.os, "kill", kill)
    monkeypatch.setattr(recovery.Path, "read_text", lambda self, *a, **k: (_ for _ in ()).throw(FileNotFoundError(2, "hidden")))
    assert recovery._process(12345) == (exists, None)


def test_a_new_run_records_who_owns_it():
    owner = recovery.owner_record()
    assert owner["pid"] == os.getpid() and abs(owner["process_started_at"] - recovery.process_started_at(os.getpid())) < 1
    assert recovery._owner_alive(owner) is True


# --------------------------------------------------------------------------- docker_health

@pytest.mark.parametrize("text, cause", [
    ('failed to resolve source metadata for docker.io/library/eclipse-temurin:17-jre: failed to do request: Head '
     '"https://registry-1.docker.io/v2/": net/http: TLS handshake timeout', "network"),
    ("failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine; check if the path is correct",
     "daemon_unavailable"),
    ("unauthorized: authentication required", "authentication"),
    ("toomanyrequests: You have reached your pull rate limit", "rate_limited"),
    ("[ERROR] /build/src/main/java/A.java:[3,1] ';' expected\n[ERROR] COMPILATION ERROR", "compilation"),
    ("Bind for 127.0.0.1:18080 failed: port is already allocated", "port_conflict"),
    ("manifest unknown: manifest unknown", "image_missing"),
    ("something else entirely", "other"),
])
def test_docker_failures_are_classified(text, cause):
    assert docker_health.classify(text) == cause and cause in docker_health.ADVICE


def _results(*outcomes):
    outcomes = iter(outcomes)
    return lambda: subprocess.CompletedProcess([], *next(outcomes))


def test_only_network_errors_are_retried_with_a_growing_wait(monkeypatch):
    monkeypatch.setenv("AUTOIMMUNE_DOCKER_RETRIES", "3")
    waits = []
    timeout = (1, "", "net/http: TLS handshake timeout")
    result, cause, used = docker_health.with_retries(_results(timeout, timeout, (0, "ok", "")), log=lambda _: None,
                                                     sleep=waits.append)
    assert (result.returncode, cause, used, waits) == (0, None, 3, [5, 10])
    result, cause, used = docker_health.with_retries(_results(timeout, timeout, timeout), log=lambda _: None,
                                                     sleep=lambda _: None)
    assert (cause, used) == ("network", 3)
    _, cause, used = docker_health.with_retries(_results((1, "", "COMPILATION ERROR")), sleep=pytest.fail)
    assert (cause, used) == ("compilation", 1)


def test_a_build_failure_names_its_cause(lab, monkeypatch, tmp_path):
    monkeypatch.setattr(deploy, "_docker", lambda args, timeout: subprocess.CompletedProcess(
        args, 1, "", "ERROR: denied: requested access to the resource is denied"))
    (tmp_path / "source").mkdir()                       # the lab lock is in tmp_path itself
    with deploy.LabLock("test"), pytest.raises(deploy.DeployError, match=r"authentication, 1 attempt"):
        deploy.build_image(tmp_path / "source", "order-service:x")


def test_base_images_come_from_the_dockerfile_without_build_stages(tmp_path):
    (tmp_path / "Dockerfile").write_text("FROM a:1 AS build\nFROM --platform=linux/amd64 b:2\nCOPY --from=build x y\n"
                                         "FROM build\n")
    assert docker_health.base_images(tmp_path / "Dockerfile") == ["a:1", "b:2"]
    assert "eclipse-temurin:17-jre" in docker_health.base_images(deploy.REPO / "app" / "Dockerfile")


@pytest.mark.parametrize("filled", [True, False])
def test_preflight_notices_an_empty_maven_cache(filled):
    """`docker run -v` creates the volume first, so an interrupted download leaves an empty one."""
    def docker(args, timeout=30):
        return subprocess.CompletedProcess(args, 0 if args[0] != "run" or filled else 2, "29\n", "")
    report = docker_health.preflight(docker=docker, gates_only=True)
    [cache] = [c for c in report["checks"] if c["name"].startswith("volume")]
    assert (cache["status"] == "ok") is filled and report["ok"] is filled


def test_preflight_stops_at_a_missing_daemon_and_reports_missing_images(monkeypatch):
    down = docker_health.preflight(docker=lambda a, timeout=30: subprocess.CompletedProcess(a, 1, "", "no daemon"))
    assert not down["ok"] and [c["name"] for c in down["checks"]] == ["docker"]

    def no_images(args, timeout=30):
        return subprocess.CompletedProcess(args, 0 if args[0] in ("version", "volume") else 1, "29\n", "")
    report = docker_health.preflight(docker=no_images, gates_only=True)
    missing = [c["name"] for c in report["checks"] if c["status"] == "fail"]
    assert not report["ok"] and "image eclipse-temurin:17-jre" in missing and "--pull" in docker_health.format_report(report)


def test_bad_retry_settings_are_refused(monkeypatch):
    monkeypatch.setenv("AUTOIMMUNE_DOCKER_RETRIES", "many")
    with pytest.raises(ValueError, match="must be a number"):
        docker_health.attempts()


@pytest.mark.parametrize("pid", [None, "123", 0, -5, 1.5])
def test_a_missing_or_malformed_recorded_pid_is_a_process_that_does_not_exist(pid):
    """owner["pid"] comes from run.json and can be missing (None); _process takes any value and only an int > 0 is
    looked up."""
    assert recovery._process(pid) == (False, None)
    owner = {k: v for k, v in dead_owner(pid=pid).items() if pid is not None or k != "pid"}
    assert recovery._owner_alive(owner) is False
