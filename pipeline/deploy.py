"""Deploy a patched build, watch it through a health window, then promote or roll back.

    with LabLock(run_id):                  exclusive host-level lock on the Docker lab; a second process fails fast
    start_baseline()                       build app/ as order-service:baseline and run it as autoimmune-app
    record_probes()                        write config/probes.yaml with expected values from the running (healthy) app
    deploy(patched_source_dir, run_id)     prepare() + cutover(): see below (fault injection uses it with smoke=False)
    prepare(...)                           BEFORE any cutover: snapshot the running app (its image ID is the rollback
                                           target, its health the level a rollback must reach), build
                                           order-service:<run_id>, SMOKE-TEST it side by side on candidate_port
    cutover(...)                           swap the running container to the new image and wait until it answers
    health_window()                        every check_interval_s for health_window_s: /actuator/health UP and
                                           answered in under latency_limit_ms, each probe returns its expected value
                                           in under latency_limit_ms, and the window p95 from the Prometheus histogram
                                           stays under latency_limit_ms
    release(decision, src, run_id, ...)    approval gate + probes check + deploy + health window + promote
                                           (deploy.json) or roll back (rollback.json)
    approve_cli(decision, diff)            human approve / reject for ESCALATE candidates, bound to candidate id,
                                           patch hash and policy version

Lab lock: every container or image change (_run_app, smoke_test, build_image, _stop_app) refuses with LabNotHeld
unless this process holds LabLock; read-only inspection needs no lock.
Ownership: every container this module starts carries the labels autoimmune.run_id (the lab-lock owner) and
autoimmune.role. autoimmune-app is only ever replaced when it is ours (same run id) or a baseline: labelled
role=baseline, or carrying no autoimmune.* label (labels inherited from the image, e.g. OCI labels, do not count) and
running the baseline (by the tag, or by the image ID the tag points to: a pre-P01 container). Anything else (another
run's build, a container started by hand from another image, labels that cannot be read) aborts with ForeignContainer.
Published ports are bound to 127.0.0.1 only. Further hardening of the app container (non-root user, dropped
capabilities, read-only root) is deferred to P06.

Swap: the old container is stopped and kept (renamed autoimmune-app-previous) until the new one has started; if
`docker run` fails, the old one is renamed back and restarted. Rollback runs the previous image BY IMAGE ID (a
re-pointed or pruned tag cannot change what is restored) and is verified by image ID; it demands /actuator/health
UP unless the app positively answered "not UP" before the cutover (F04's faulty build is DOWN by design; an unknown
pre-cutover health, e.g. a timeout, still demands UP). The baseline is recognised by IMAGE ID (is_baseline_running),
so a baseline restored by ID after a rollback is still the baseline. Any exception after the
cutover triggers a rollback attempt and is recorded in deploy.json (error_rolled_back / error_rollback_failed)
before it is re-raised.

This is local simulated traffic on one laptop, not a production canary. This module never runs git.
A REJECT never reaches deploy; an ESCALATE needs a bound "approve" record first. Rollback (after a deploy)
and reject (before any deploy) are separate events, recorded by different modules.
HEALTH_WINDOW_VERSION is written into deploy.json; deploy.json files without it come from health-window-v1
(health latency not judged, per-socket-read request timeouts only).
"""
from __future__ import annotations

import getpass
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO

import requests
import yaml

from pipeline import detector, docker_health, observe, sandbox
from pipeline.observe import HEALTH_TIMEOUT_S, request_timeout_s, same_value, suspension
from pipeline.record import data_paths, lock_file, patch_sha256 as _patch_sha256, unlock_file

REPO = Path(__file__).resolve().parents[1]
APP_CONTAINER = "autoimmune-app"
PREVIOUS_CONTAINER = "autoimmune-app-previous"
CANDIDATE_CONTAINER = "autoimmune-candidate"
BASELINE_TAG = "order-service:baseline"
STARTUP_TIMEOUT_S = 120
BIND_HOST = "127.0.0.1"
# Every lab container (live app and smoke candidate) runs a patched, still untrusted build. Swap equal to memory makes
# the 1 GiB limit hold (Docker otherwise allows as much swap again, the defect gates-v3 fixed for V0-V3), and the
# app needs no capability, privilege escalation or more than a few hundred threads. Added 2026-12-15.
# 2026-12-21: a normal user and a read-only filesystem. The service writes only to its temporary directory.
# deploy.json records the flags each release ran under (lab_limits), so earlier releases stay distinguishable.
LAB_LIMITS = ("--memory", "1g", "--memory-swap", "1g", "--pids-limit", "512", "--cap-drop", "ALL",
              "--security-opt", "no-new-privileges", "--user", "10001:10001", "--read-only", "--tmpfs", "/tmp:size=64m")
# 2026-12-21: no connections out. The lab needs its published port, so --network none is not possible, and Docker Desktop
# routes a network without address translation all the same. Instead the container loses its default route right after it
# starts (_cut_off): it answers on its port, but reaches neither the internet, name servers nor this computer.
LAB_NETWORK = "published port only, no default route"
# v2 (P01): health endpoint latency judged against latency_limit_ms; every request has a TOTAL deadline
# (observe.bounded_get), so a slow service is a latency breach, never an observer suspension; swap_started_at is
# stamped before docker run; probes validated before cutover; rollback by image ID to the pre-cutover health level,
# verified (promotion/rollback_unverified otherwise); ESCALATE approvals bound to candidate, patch hash and policy.
# The rollback relaxes "UP" to "answering" only when the pre-cutover health answered and was not UP (rollback.json
# required_level_basis says which case applied). Settled in the P01 review, before any v2 artifact was produced.
HEALTH_WINDOW_VERSION = "health-window-v2"
LABEL_RUN = "autoimmune.run_id"
LABEL_ROLE = "autoimmune.role"
LABEL_SOURCE = "autoimmune.source_sha256"
LAB_LOCK_ENV = "AUTOIMMUNE_LAB_LOCK"
LAB_LOCK_PATH = Path(os.environ.get(LAB_LOCK_ENV) or Path(tempfile.gettempdir()) / "autoimmune-lab.lock")
# One docker inspect for everything prepare()/ownership checks need. Fields are tab-separated (JSON has no raw tab).
INFO_FORMAT = "{{json .Config.Labels}}\t{{.Config.Image}}\t{{.Image}}\t{{.State.Running}}"


class DeployError(RuntimeError):
    pass


class LabBusy(DeployError):
    """Another process (or this one) already holds the lab lock."""


class ForeignContainer(DeployError):
    """A container this run does not own is in the way; it is never removed or replaced."""


class LabNotHeld(DeployError):
    """A container or image change was attempted by a process that does not hold the lab lock."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_config(repo: Path = REPO) -> dict:
    return yaml.safe_load((Path(repo) / "config" / "decision.yaml").read_text(encoding="utf-8"))


def load_probes(repo: Path = REPO) -> list[dict]:
    return yaml.safe_load((Path(repo) / "config" / "probes.yaml").read_text(encoding="utf-8")) or []


def base_url(cfg: dict) -> str:
    return f"http://{BIND_HOST}:{cfg['host_port']}"


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")


# --------------------------------------------------------------------------- lab lock

_LAB: dict = {"owner": None, "path": None, "fh": None, "take_over": False}


def lab_owner() -> str | None:
    """Run id of the lab lock this process holds, or None."""
    return _LAB["owner"]


def _require_lab_lock(action: str) -> None:
    """Every change to the shared Docker lab (starting, replacing or removing a container, building or re-tagging an
    image) needs the lab lock. All production callers (orchestrator.run, tools/deploy_demo.py) hold it; anything
    else, e.g. a library call or a test that forgot to fake Docker, is refused before any Docker command."""
    if _LAB["owner"] is None:
        raise LabNotHeld(f"{action}: this process does not hold the AutoImmune lab lock (pipeline.deploy.LabLock); "
                         "the shared Docker lab is never changed without it")


def _holder_info(path: Path) -> str:
    try:
        info = json.loads(path.with_name(path.name + ".json").read_text(encoding="utf-8"))
        return f"held by {info.get('owner')!r}, pid {info.get('pid')}, since {info.get('started_at')}"
    except (OSError, ValueError):
        return "holder unknown"


class LabLock:
    """Exclusive host-level lock for the shared Docker lab (autoimmune-app, autoimmune-candidate, host ports).

    An OS-level lock (msvcrt on Windows, flock on POSIX) on a file in the system temp dir (AUTOIMMUNE_LAB_LOCK
    overrides the path). The OS releases it when the process dies, so a crash never leaves a stale lock. Taking it
    while another process (or this one) holds it raises LabBusy at once: concurrent runs fail fast instead of
    swapping each other's containers (P00 finding C1).

    take_over=True (an explicit operator choice, e.g. deploy_demo --take-over): containers that carry AutoImmune
    labels of ANOTHER run may be replaced while this lock is held (their owner cannot be running, because it would
    hold the lock). An unlabelled container is never replaced."""

    def __init__(self, owner: str, path: Path | str | None = None, *, take_over: bool = False):
        if not owner:
            raise ValueError("LabLock needs an owner (the run id)")
        self.owner = str(owner)
        self.path = Path(path) if path else Path(LAB_LOCK_PATH)
        self.take_over = bool(take_over)
        self.fh: BinaryIO | None = None

    def acquire(self) -> "LabLock":
        if _LAB["owner"] is not None:
            raise LabBusy(f"this process already holds the lab lock for {_LAB['owner']!r}; "
                          f"{self.owner!r} cannot take it too")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(self.path, "a+b")
        try:
            lock_file(fh, blocking=False)
        except OSError:
            fh.close()
            raise LabBusy(f"the AutoImmune lab is busy: lock {self.path} is {_holder_info(self.path)}. Only one "
                          "pipeline run, deploy demo or healthy watch may use the Docker lab (autoimmune-app, "
                          "ports 18080/18081) at a time; wait until it has finished.") from None
        self.fh = fh
        _LAB.update(owner=self.owner, path=self.path, fh=fh, take_over=self.take_over)
        try:
            _write_json(self.path.with_name(self.path.name + ".json"),
                        {"owner": self.owner, "pid": os.getpid(), "host": socket.gethostname(), "started_at": _now()})
        except OSError:
            pass                                          # the info file is a courtesy for the error message only
        return self

    def release(self) -> None:
        if self.fh is None:
            return
        try:
            self.path.with_name(self.path.name + ".json").unlink(missing_ok=True)
        except OSError:
            pass
        try:
            unlock_file(self.fh)
        except OSError:
            pass
        self.fh.close()
        self.fh = None
        if _LAB["owner"] == self.owner:
            _LAB.update(owner=None, path=None, fh=None, take_over=False)

    def __enter__(self) -> "LabLock":
        return self.acquire()

    def __exit__(self, *exc) -> None:
        self.release()


# --------------------------------------------------------------------------- docker

def _docker(args: list[str], timeout: float = 120) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout)


TAG_MAX = 120


def image_tag(run_id: str) -> str:
    """Docker tag for a build. Ids that fit keep their readable form; a longer one is cut and given a hash of the
    FULL id, so two long ids that share a prefix never share a tag (one build can never stand in for another)."""
    tag = re.sub(r"[^a-z0-9_.-]", "-", run_id.lower()).strip(".-")
    if not tag or len(tag) > TAG_MAX:
        digest = hashlib.sha256(run_id.encode("utf-8")).hexdigest()[:12]
        head = tag[:TAG_MAX - 13].rstrip(".-")
        tag = f"{head}-{digest}" if head else digest
    return f"order-service:{tag}"


def current_image() -> str | None:
    """The image reference autoimmune-app was started from (a tag, or an ID after a rollback); None if absent."""
    r = _docker(["inspect", "--format", "{{.Config.Image}}", APP_CONTAINER])
    return r.stdout.strip() if r.returncode == 0 else None


def image_id(tag: str) -> str | None:
    """Content-addressed image ID (sha256:...) of a local tag or ID; None if unknown."""
    r = _docker(["image", "inspect", "--format", "{{.Id}}", tag])
    return (r.stdout.strip() or None) if r.returncode == 0 else None


def running_image_id(container: str = APP_CONTAINER) -> str | None:
    """Image ID of the container if it is RUNNING; None if it is absent or stopped."""
    r = _docker(["inspect", "--format", "{{if .State.Running}}{{.Image}}{{end}}", container])
    return (r.stdout.strip() or None) if r.returncode == 0 else None


def container_info(name: str = APP_CONTAINER) -> dict | None:
    """{"labels", "labels_known", "image", "image_id", "running"} of a container; None when it does not exist.
    Docker prints `null` for a container without labels (labels {}, known). Output that cannot be parsed gives labels
    {} with labels_known False (unknown owner), which the ownership check treats as foreign."""
    r = _docker(["inspect", "--format", INFO_FORMAT, name])
    if r.returncode != 0:
        return None
    parts = r.stdout.strip("\r\n").split("\t")
    try:
        labels = json.loads(parts[0])
        known = labels is None or isinstance(labels, dict)
    except ValueError:
        labels, known = None, False
    return {"labels": labels if isinstance(labels, dict) else {}, "labels_known": known,
            "image": parts[1].strip() if len(parts) > 1 else None,
            "image_id": (parts[2].strip() or None) if len(parts) > 2 else None,
            "running": (parts[3].strip().lower() == "true") if len(parts) > 3 else None}


def is_baseline_running() -> bool:
    """True when autoimmune-app is RUNNING the current baseline build: its image ID equals the ID that
    order-service:baseline points to. Compared by ID because a baseline restored after a rollback runs BY ID
    (.Config.Image "sha256:..."), and because a container started from an older build of the tag is not the
    current baseline."""
    want = image_id(BASELINE_TAG)
    return want is not None and running_image_id() == want


def _autoimmune_labels(info: dict) -> dict:
    """Only the labels this module sets; labels inherited from the image (OCI labels etc.) are ignored."""
    return {k: v for k, v in (info.get("labels") or {}).items() if k in (LABEL_RUN, LABEL_ROLE)}


def _unlabelled_baseline(info: dict) -> bool:
    """A container without any autoimmune.* label (pre-P01, or started by hand) that runs the baseline: from the
    tag, or from the image ID the tag points to. Labels that could not be read never qualify."""
    if not info.get("labels_known", True) or _autoimmune_labels(info):
        return False
    if info.get("image") == BASELINE_TAG:
        return True
    base_id = image_id(BASELINE_TAG)
    return base_id is not None and info.get("image_id") == base_id


def _labels_for(role: str) -> list[str]:
    return ["--label", f"{LABEL_RUN}={lab_owner() or 'unowned'}", "--label", f"{LABEL_ROLE}={role}"]


def _assert_replaceable(name: str, *, stale_ok: bool = False) -> dict | None:
    """Raise ForeignContainer unless the container is absent, ours (label autoimmune.run_id == lab-lock owner) or a
    baseline (label autoimmune.role == baseline, or no autoimmune.* label at all and running the baseline image:
    _unlabelled_baseline). stale_ok (scratch containers: candidate, previous), or a lab lock taken with
    take_over=True: any AutoImmune-labelled container may go while we hold the lab lock, because its owner cannot
    be running then. Returns the container info."""
    info = container_info(name)
    if info is None:
        return None
    ours = _autoimmune_labels(info) if info.get("labels_known", True) else {}
    role, rid, owner = ours.get(LABEL_ROLE), ours.get(LABEL_RUN), lab_owner()
    if role == "baseline" or (owner is not None and rid is not None and rid == owner):
        return info
    if _unlabelled_baseline(info):
        return info
    if (stale_ok or _LAB.get("take_over")) and owner is not None and rid:
        return info
    held = owner or "no lab lock held"
    if not info.get("labels_known", True):
        raise ForeignContainer(
            f"{name} (image {info.get('image')}): its labels could not be read, so its owner is unknown "
            f"(this run: {held}). It is left untouched; inspect it (docker inspect {name}) and, if nothing else uses "
            f"it, remove it yourself (docker rm -f {name}) and start again.")
    if ours:
        raise ForeignContainer(
            f"{name} (image {info.get('image')}) is not owned by this run ({held}): it is labelled by AutoImmune run "
            f"{rid!r}, role {role!r}. It is left untouched. If that run has finished and nothing else uses it, "
            f"tools/deploy_demo.py ... --take-over may replace it; or remove it yourself (docker rm -f {name}).")
    raise ForeignContainer(
        f"{name} (image {info.get('image')}, id {info.get('image_id')}) is not owned by this run ({held}): it has "
        f"no autoimmune.* labels and does not run {BASELINE_TAG} (started by hand, or a pre-P01 build). It is left "
        f"untouched; if nothing else uses it, remove it yourself (docker rm -f {name}) and start again.")


def candidate_cfg(cfg: dict) -> dict:
    return {**cfg, "host_port": cfg.get("candidate_port", cfg["host_port"] + 1)}


def _publish(cfg: dict, host_port: int) -> list[str]:
    return ["-p", f"{BIND_HOST}:{host_port}:{cfg['app_port']}"]


def _cut_off(container: str) -> str | None:
    """Remove the default route of a running lab container; the service in it has no right to add it again. Returns the
    problem, or None when it is done or the container has already ended (then the health check says so)."""
    r = _docker(["run", "--rm", "--pull=never", "--network", f"container:{container}", "--cap-drop", "ALL", "--cap-add",
                 "NET_ADMIN", "--security-opt", "no-new-privileges", "--user", "0", "--read-only", "--entrypoint", "ip",
                 sandbox.SEMGREP_IMAGE, "route", "del", "default"], timeout=60)
    if r.returncode == 0:
        return None
    info = container_info(container)
    if info is None or not info.get("running"):
        return None
    return f"{container} could not be cut off from the network: {r.stderr.strip()[:300]}"


def smoke_test(tag: str, cfg: dict, timeout: float = STARTUP_TIMEOUT_S) -> dict:
    """Run the candidate image NEXT TO the live app (own container, own port) and require /actuator/health UP before
    any cutover. Latency and probe values are the health window's job, after cutover. The candidate container is always
    removed afterwards; the live app is never touched."""
    _require_lab_lock(f"smoke test of {tag}")
    ccfg = candidate_cfg(cfg)
    if _assert_replaceable(CANDIDATE_CONTAINER, stale_ok=True) is not None:
        _docker(["rm", "-f", CANDIDATE_CONTAINER])
    start = time.monotonic()
    r = _docker(["run", "-d", "--pull=never", "--name", CANDIDATE_CONTAINER, *_labels_for("smoke"),
                 *_publish(cfg, ccfg["host_port"]), *LAB_LIMITS, "--cpus", "1", tag])
    try:
        if r.returncode != 0:
            return {"passed": False, "port": ccfg["host_port"], "seconds": 0.0,
                    "reason": f"candidate container did not start: {r.stderr.strip()[:300]}"}
        if problem := _cut_off(CANDIDATE_CONTAINER):
            return {"passed": False, "port": ccfg["host_port"], "seconds": 0.0, "reason": problem}
        try:
            secs = wait_until(ccfg, healthy=True, timeout=timeout)
            return {"passed": True, "port": ccfg["host_port"], "seconds": round(secs, 1), "health": _health(ccfg)}
        except DeployError:
            return {"passed": False, "port": ccfg["host_port"], "seconds": round(time.monotonic() - start, 1),
                    "health": _health(ccfg), "reason": f"candidate not healthy within {timeout:.0f}s"}
    finally:
        _docker(["rm", "-f", CANDIDATE_CONTAINER])


def source_sha256(source_dir: Path) -> str:
    """One hash over the name and content (line endings as LF) of everything a build of source_dir reads."""
    h = hashlib.sha256()
    root = Path(source_dir)
    for p in sorted(p for p in root.rglob("*") if p.is_file() and p.relative_to(root).parts[0] != "target"):
        h.update(p.relative_to(root).as_posix().encode() + b"\0" + p.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return h.hexdigest()


def baseline_is_current(repo: Path = REPO) -> bool:
    """Was order-service:baseline built from app/ as it is now? An image without the label (built before 21 December
    2026) counts as outdated: rebuilding an unchanged source takes seconds, testing against old code is worse."""
    r = _docker(["image", "inspect", "--format", f'{{{{index .Config.Labels "{LABEL_SOURCE}"}}}}', BASELINE_TAG])
    return r.returncode == 0 and r.stdout.strip() == source_sha256(Path(repo) / "app")


def build_image(source_dir: Path, tag: str) -> float:
    """docker build with a time limit. A transient registry error is retried a bounded number of times (see
    pipeline.docker_health); a compile error, a refused login or a full disk is reported at once with its cause."""
    _require_lab_lock(f"docker build {tag}")
    start = time.monotonic()
    limit = docker_health.build_timeout_s()
    try:
        r, cause, used = docker_health.with_retries(
            lambda: _docker(["build", "-t", tag, "--label", f"{LABEL_SOURCE}={source_sha256(source_dir)}",
                             str(source_dir)], timeout=limit))
    except subprocess.TimeoutExpired:
        raise DeployError(f"docker build of {tag} failed (timeout): no result within {limit:.0f}s. "
                          f"{docker_health.ADVICE['timeout']}") from None
    if cause is not None:
        tail = "\n".join((r.stdout + r.stderr).strip().splitlines()[-15:])
        raise DeployError(f"docker build of {tag} failed ({cause}, {used} attempt(s)):\n{tail}\n"
                          f"{docker_health.ADVICE[cause]}")
    return time.monotonic() - start


def _stop_app(retries: int = 3, retry_delay: float = 0.5) -> None:
    """Remove APP_CONTAINER (only if it is ours or a baseline), ensuring the name is freed."""
    _require_lab_lock(f"remove {APP_CONTAINER}")
    if _assert_replaceable(APP_CONTAINER) is None:
        return
    for attempt in range(retries):
        _docker(["rm", "-f", APP_CONTAINER])
        if container_info(APP_CONTAINER) is None:
            return
        time.sleep(retry_delay * (attempt + 1))


def _run_app(image: str, cfg: dict, retries: int = 3, *, role: str = "app") -> None:
    """Make `image` (tag or image ID) the running APP_CONTAINER.

    The old container is checked for ownership, stopped and kept as PREVIOUS_CONTAINER until the new one has
    started; if docker run fails it is renamed back and restarted, so a failed swap never leaves the lab without
    the old app (P00 finding D5). --pull=never: a missing image is an error, never a registry pull."""
    _require_lab_lock(f"run {image} as {APP_CONTAINER}")
    old = _assert_replaceable(APP_CONTAINER)
    if _assert_replaceable(PREVIOUS_CONTAINER, stale_ok=True) is not None:
        _docker(["rm", "-f", PREVIOUS_CONTAINER])          # left over from an interrupted swap
    if old is not None:
        # Killed (as the former `rm -f` did, so swap timing is unchanged) but kept: it can be started again.
        _docker(["kill", APP_CONTAINER])
        ren = _docker(["rename", APP_CONTAINER, PREVIOUS_CONTAINER])
        if ren.returncode != 0:
            if old.get("running"):
                _docker(["start", APP_CONTAINER])
                _cut_off(APP_CONTAINER)
            raise DeployError(f"could not set the old {APP_CONTAINER} aside: {ren.stderr.strip()[:300]}")
    last_err, failure = "", None
    try:
        for attempt in range(retries):
            r = _docker(["run", "-d", "--pull=never", "--name", APP_CONTAINER, *_labels_for(role),
                         *_publish(cfg, cfg["host_port"]), *LAB_LIMITS, "--cpus", "2", image])
            if r.returncode == 0 and (problem := _cut_off(APP_CONTAINER)):
                last_err = problem
                break
            if r.returncode == 0:
                if old is not None:
                    _docker(["rm", "-f", PREVIOUS_CONTAINER])
                return
            last_err = r.stderr.strip()
            retryable = any(s in last_err for s in ("Conflict", "already in use", "port is already allocated"))
            if retryable and attempt + 1 < retries:
                # The name or port is still held (Windows Docker frees them asynchronously, and a run that failed
                # at port binding leaves a created container). Clear the name only if the holder is ours.
                if _assert_replaceable(APP_CONTAINER) is not None:
                    _docker(["rm", "-f", APP_CONTAINER])
                time.sleep(0.5 * (attempt + 1))
                continue
            break
        if _assert_replaceable(APP_CONTAINER) is not None:
            _docker(["rm", "-f", APP_CONTAINER])           # a container of ours that did not start, or not safely
    except ForeignContainer as e:                          # someone else took the name: never touch it
        failure = e
    restored = False
    if old is not None and container_info(APP_CONTAINER) is None:
        _docker(["rename", PREVIOUS_CONTAINER, APP_CONTAINER])
        restored = (not old.get("running")) or _docker(["start", APP_CONTAINER]).returncode == 0
        if restored and old.get("running"):
            _cut_off(APP_CONTAINER)
    if old is not None:
        note = (f"; the previous container ({old.get('image')}) was put back" if restored else
                f"; the previous container ({old.get('image')}) could NOT be put back (left as {PREVIOUS_CONTAINER})")
    else:
        note = ""
    if failure is not None:
        raise ForeignContainer(f"{failure}{note}") from None
    raise DeployError(f"docker run {image} failed: {last_err}{note}")


# --------------------------------------------------------------------------- HTTP checks

def _health(cfg: dict, http_get=None, clock=time.monotonic) -> dict:
    http_get = http_get or observe.bounded_get
    url = base_url(cfg) + "/actuator/health"
    start = clock()
    try:
        r = http_get(url, timeout=HEALTH_TIMEOUT_S)
        ms = (clock() - start) * 1000
        try:
            body = r.json() if "json" in r.headers.get("Content-Type", "") else None
            status = body.get("status") if isinstance(body, dict) else None
        except ValueError:
            status = None
        return {"http": r.status_code, "status": status, "ms": round(ms), "ok": r.status_code == 200 and status == "UP"}
    except requests.RequestException as e:
        return {"http": None, "status": None, "ms": round((clock() - start) * 1000), "ok": False,
                "error": type(e).__name__}


def wait_until(cfg: dict, healthy: bool, timeout: float = STARTUP_TIMEOUT_S, http_get=None) -> float:
    """Seconds until /actuator/health answers at all (healthy=False) or answers UP (healthy=True)."""
    start = time.monotonic()
    while time.monotonic() - start < timeout:
        h = _health(cfg, http_get)
        if (h["ok"] if healthy else h["http"] is not None):
            return time.monotonic() - start
        time.sleep(1)
    raise DeployError(f"{APP_CONTAINER} not {'healthy' if healthy else 'answering'} after {timeout:.0f}s")


_same_body = same_value


def check_once(cfg: dict, probes: list[dict], http_get=None, clock=time.monotonic) -> dict:
    http_get = http_get or observe.bounded_get
    limit = cfg["latency_limit_ms"]
    health = _health(cfg, http_get, clock)
    results, breaches = [], []
    if not health["ok"]:
        breaches.append(f"/actuator/health not UP (http={health['http']}, status={health['status']})")
    if health["ms"] >= limit:                                  # health-window-v2 (P00 D10)
        breaches.append(f"/actuator/health took {health['ms']} ms, limit {limit} ms")
    for p in probes:
        start = clock()
        try:
            r = http_get(base_url(cfg) + p["path"], timeout=request_timeout_s(cfg))
            ms = round((clock() - start) * 1000)
            body_ok = observe.status_ok(p, r.status_code) and (
                p.get("expect_body") is None or _same_body(p["expect_body"], r.text))
            res = {"probe": p["name"], "http": r.status_code, "ms": ms, "body_ok": body_ok,
                   "latency_ok": ms < limit, "body": r.text[:200] if p.get("record_body", True) else None}
        except requests.RequestException as e:
            ms = round((clock() - start) * 1000)
            res = {"probe": p["name"], "http": None, "ms": ms, "body_ok": False, "latency_ok": False,
                   "error": type(e).__name__}
        if not res["body_ok"]:
            breaches.append(f"probe {p['name']} returned http={res['http']} body={res.get('body', res.get('error'))!r}, "
                            f"expected http={p['expect_status']}"
                            + (f" body={p['expect_body']!r}" if p.get("expect_body") is not None else ""))
        if not res["latency_ok"]:
            breaches.append(f"probe {p['name']} took {res['ms']} ms, limit {limit} ms")
        results.append(res)
    return {"at": _now(), "health": health, "probes": results, "ok": not breaches, "breaches": breaches}


def health_window(cfg: dict | None = None, probes: list[dict] | None = None, *, http_get=None,
                  clock=time.monotonic, sleep=time.sleep, exercise=None, stop_requested=None) -> dict:
    """Check every check_interval_s for health_window_s; stop at the first breach. Every check is recorded.
    If the observer itself was frozen (observe.suspension), the window is invalid: neither passed nor breached.
    http_get=None: observe.bounded_get, whose total deadline keeps a slow service from looking like a frozen
    observer.
    exercise() (an experiment's Monitor.exercise, health-window-v4) runs with the first and the last check; its
    findings are breaches, and its time is added to the window, so the plain checks stay as far apart as without it.
    stop_requested() (the platform's operator abort) is asked after every check; a reason ends the window as a breach.
    v3 also retries a missing first metrics scrape; v2 records that p95 was not judged."""
    cfg = cfg or load_config()
    probes = load_probes() if probes is None else probes
    window, interval = cfg["health_window_s"], cfg["check_interval_s"]
    start = clock()
    schedule = start                      # start plus the time spent in exercise()
    checks = []
    k, prev_end = 0, None
    base = observe.scrape(cfg, http_get, clock) if "metrics" in cfg else None
    base_snap = base.get("snapshot") if base else None
    while True:
        begin, frozen = clock(), None
        gap: float | None = None if prev_end is None else begin - prev_end
        c = check_once(cfg, probes, http_get, clock)
        last = (k + 1) * interval > window
        if exercise is not None and c["ok"] and (k == 0 or last):
            began = clock()
            c["exercise"] = exercise()
            spent = clock() - began
            schedule += spent
            if spent > detector.MONITOR_LIMIT_S:
                frozen = {"invalid": "observer_suspended", "sign": "the active monitor outlasted its time limits",
                          "gap_s": round(spent, 1), "limit_s": detector.MONITOR_LIMIT_S}
            c["breaches"] += [f["evidence"] for f in c["exercise"]["findings"]]
            c["breaches"] += [f"could not be measured, so not a pass: {u}" for u in c["exercise"]["unmeasured"]]
            c["ok"] = not c["breaches"]
        if base_snap is None and base is not None:
            c["window_p95"] = {"p95_ms": None, "requests": 0, "note": f"p95 not judged, no first scrape: {base.get('error')}"}
            if exercise is not None:
                base = observe.scrape(cfg, http_get, clock)
                base_snap = base.get("snapshot")
        elif base_snap is not None:
            wp = _window_p95(cfg, base_snap, clock() - start, http_get, clock)
            c["window_p95"] = wp
            over = (wp.get("p95_ms") is not None and wp["requests"] >= cfg["metrics"].get("min_requests", 20)
                    and wp["p95_ms"] > cfg["latency_limit_ms"])
            if over:
                c["ok"] = False
                c["breaches"].append(f"window p95 {wp['p95_ms']:.0f} ms over {wp['requests']} requests, "
                                     f"limit {cfg['latency_limit_ms']} ms")
        if stop_requested is not None and (asked := stop_requested()):
            c["ok"] = False
            c["breaches"].append(asked)
        prev_end = clock()
        c["t_s"] = round(prev_end - start, 1)
        checks.append(c)
        stalled = frozen or suspension(gap, c, interval, cfg)
        if stalled:
            return {"passed": None, "invalid": stalled, "checks": checks, "breach": None, "breach_clock": None}
        if not c["ok"]:
            return {"passed": False, "checks": checks, "breach": c, "breach_clock": clock()}
        k += 1
        if k * interval > window:
            return {"passed": True, "checks": checks, "breach": None, "breach_clock": None}
        sleep(max(0.0, schedule + k * interval - clock()))


def _window_p95(cfg: dict, base_snap: dict, seconds: float, http_get, clock) -> dict:
    """p95 latency since the window started, from the http.server.requests histogram (actuator traffic excluded).
    Unavailable metrics are recorded as such and are neither a pass nor a breach on their own."""
    now = observe.scrape(cfg, http_get, clock)
    if not now.get("snapshot"):
        return {"p95_ms": None, "requests": 0, "note": f"metrics unavailable: {now.get('error')}"}
    stats = detector.window_stats(base_snap, now["snapshot"], seconds)
    if stats is None:
        return {"p95_ms": None, "requests": 0, "note": "counters went backwards (restart)"}
    return {"p95_ms": stats["p95_ms"], "requests": stats["requests"]}


# --------------------------------------------------------------------------- probes

def validate_probes(probes, cfg: dict) -> list[dict]:
    """The health-window probe list, checked BEFORE any cutover. Refuses a malformed list and, unless
    allow_health_only_window is true in config/decision.yaml, an empty one: a window that only checks
    /actuator/health would promote a candidate whose API answers wrongly (P00 finding D4)."""
    if not isinstance(probes, list) or not all(isinstance(p, dict) for p in probes):
        raise DeployError("config/probes.yaml must be a list of probe mappings")
    names = set()
    for p in probes:
        if not isinstance(p.get("name"), str) or not p["name"] or p["name"] in names:
            raise DeployError(f"probe without a unique name: {p!r}")
        names.add(p["name"])
        if not isinstance(p.get("path"), str) or not p["path"].startswith("/"):
            raise DeployError(f"probe {p['name']}: path must start with '/'")
        if not isinstance(p.get("expect_status"), int) or isinstance(p.get("expect_status"), bool):
            raise DeployError(f"probe {p['name']}: expect_status must be an integer")
        if p.get("expect_body") is not None and not isinstance(p["expect_body"], str):
            raise DeployError(f"probe {p['name']}: expect_body must be text")
    if not probes and not cfg.get("allow_health_only_window", False):
        raise DeployError("config/probes.yaml has no probes: the health window would only check /actuator/health. "
                          "Record probes (tools/deploy_demo.py record-probes) or set allow_health_only_window: true "
                          "in config/decision.yaml")
    return probes


def load_validated_probes(cfg: dict, repo: Path = REPO) -> list[dict]:
    try:
        raw = load_probes(repo)
    except (OSError, yaml.YAMLError) as e:
        raise DeployError(f"cannot load config/probes.yaml: {type(e).__name__}: {e}") from None
    return validate_probes(raw, cfg)


# --------------------------------------------------------------------------- baseline and probes

def start_baseline(repo: Path | None = None, cfg: dict | None = None) -> dict:
    if isinstance(repo, dict) and cfg is None:
        cfg, repo = repo, REPO
    repo = repo or REPO
    cfg = cfg or load_config(repo)
    if is_baseline_running() and baseline_is_current(repo) and _health(cfg)["ok"]:
        return {"image": BASELINE_TAG, "container": APP_CONTAINER, "url": base_url(cfg),
                "build_s": 0.0, "startup_s": 0.0, "already_running": True}
    _assert_replaceable(APP_CONTAINER)                     # before a long build: refuse early if not ours
    build_s = build_image(Path(repo) / "app", BASELINE_TAG)
    _run_app(BASELINE_TAG, cfg, role="baseline")
    startup_s = wait_until(cfg, healthy=True)
    _verify_baseline_image()
    h = _health(cfg)
    if not h.get("ok"):
        raise DeployError(f"Baseline health verification failed: status={h.get('status')} http={h.get('http')}")
    return {"image": BASELINE_TAG, "container": APP_CONTAINER, "url": base_url(cfg),
            "build_s": round(build_s, 1), "startup_s": round(startup_s, 1)}


def _verify_baseline_image() -> None:
    if not is_baseline_running():
        raise DeployError(f"Baseline image verification failed: expected {BASELINE_TAG} "
                          f"({image_id(BASELINE_TAG)}), found {current_image()} ({running_image_id()})")


def restore_baseline(cfg: dict, repo: Path = REPO) -> dict:
    """Idempotently restore the baseline container and verify its health.

    1. Inspect the existing container.
    2. If it is already the healthy baseline, reuse it.
    3. If it is a faulty or candidate container OF THIS RUN, set it aside and start the baseline (a container
       owned by someone else is never touched: ForeignContainer).
    4. Verify the baseline image and /actuator/health endpoint after restoration.
    """
    cfg = cfg or load_config(repo)
    if is_baseline_running():                              # by image ID: also a baseline restored by ID
        h = _health(cfg)
        if h.get("ok"):
            return {"status": "already_healthy", "image": BASELINE_TAG, "seconds": 0.0,
                    "health": h, "message": f"{BASELINE_TAG} running, health check UP"}

    seconds = switch_to(BASELINE_TAG, cfg, healthy=True, role="baseline")

    _verify_baseline_image()
    h = _health(cfg)
    if not h.get("ok"):
        raise DeployError(f"Baseline health verification failed: status={h.get('status')} http={h.get('http')}")

    return {"status": "restored", "image": BASELINE_TAG, "seconds": round(seconds, 1),
            "health": h, "message": f"{BASELINE_TAG} restored, health check UP after {seconds:.1f}s"}


PROBE_PATHS = [  # (name, path, compare body?)
    ("order1-total", "/api/orders/1/total", True),
    ("order2-discount-at-threshold", "/api/orders/2/discount", True),
    ("search-alice", "/api/orders/search?customer=alice", True),
    # Healthy answer is 400; its error body carries a timestamp, so only the status is compared.
    ("search-no-customer", "/api/orders/search", False),
]


def record_probes(repo: Path = REPO, cfg: dict | None = None, http_get=requests.get, *, write: bool = True) -> list[dict]:
    """Record expected status/body of each PROBE_PATHS probe from the running app. Run against the healthy baseline
    only. Probes already in config/probes.yaml that PROBE_PATHS does not know are KEPT unchanged (not re-recorded)
    and named in the file header, never silently dropped (P00 finding PR1). write=False only returns them."""
    cfg = cfg or load_config(repo)
    if not is_baseline_running():
        raise DeployError(f"record_probes must run against {BASELINE_TAG} ({image_id(BASELINE_TAG)}), not "
                          f"{current_image()} ({running_image_id()})")
    path = Path(repo) / "config" / "probes.yaml"
    existing = (yaml.safe_load(path.read_text(encoding="utf-8")) or []) if path.is_file() else []
    probes = []
    for name, ppath, with_body in PROBE_PATHS:
        r = http_get(base_url(cfg) + ppath, timeout=10)
        probe = {"name": name, "path": ppath, "expect_status": r.status_code}
        if with_body:
            probe["expect_body"] = r.text
        probes.append(probe)
    known = {p["name"] for p in probes}
    kept = [p for p in existing if isinstance(p, dict) and p.get("name") not in known]
    probes += kept
    if not write:
        return probes
    header = (f"# Health-window probes. Expected values recorded from the healthy app ({BASELINE_TAG}) on {_now()}\n"
              "# by pipeline.deploy.record_probes(). Bodies are compared as JSON (exact decimals) or as text.\n")
    if kept:
        header += ("# Kept unchanged from the previous file (not re-recorded, not in PROBE_PATHS): "
                   + ", ".join(str(p.get("name")) for p in kept) + "\n")
    path.write_text(header + yaml.safe_dump(probes, sort_keys=False, allow_unicode=True, width=1000),
                    encoding="utf-8", newline="\n")
    return probes


# --------------------------------------------------------------------------- deploy / rollback / release

def prepare(patched_source_dir: Path, run_id: str, cfg: dict, *, smoke: bool = True) -> dict:
    """Everything before the cutover; autoimmune-app is not touched here.

    The rollback target is the image ID of the RUNNING container (not whatever a tag points to now). No running app,
    or an image ID that no longer exists locally, means there is nothing to roll back to: refuse (P00 finding D3).
    The pre-cutover health is recorded: a rollback must bring the app back to that level, not necessarily UP."""
    prev = container_info(APP_CONTAINER)
    if prev is None or not prev.get("running"):
        raise DeployError(f"no running {APP_CONTAINER} to replace (call start_baseline() first): there would be "
                          "nothing to roll back to")
    prev_id = prev.get("image_id")
    if not prev_id or image_id(prev_id) is None:
        raise DeployError(f"the running {APP_CONTAINER} image {prev_id!r} is not a local image: no rollback target, "
                          "refusing to deploy")
    _assert_replaceable(APP_CONTAINER)
    pre_health = _health(cfg)
    labels = _autoimmune_labels(prev)
    # An unlabelled (pre-P01) baseline is restored as a baseline, so the next run may replace it again.
    role = labels.get(LABEL_ROLE) or ("baseline" if _unlabelled_baseline(prev) else None)
    tag = image_tag(run_id)
    build_s = build_image(Path(patched_source_dir), tag)   # a failed build leaves the running app untouched
    smoke_res = smoke_test(tag, cfg) if smoke else {"passed": None, "skipped": "fault injection"}
    return {"run_id": run_id, "new_image": tag, "previous_image": prev.get("image"), "build_s": round(build_s, 1),
            "previous_image_id": prev_id, "new_image_id": image_id(tag), "smoke": smoke_res,
            "pre_cutover": {"image": prev.get("image"), "image_id": prev_id, "role": role,
                            "run_id": labels.get(LABEL_RUN), "health": pre_health}}


def cutover(prep: dict, cfg: dict, *, role: str = "candidate") -> dict:
    """Swap autoimmune-app to the new image and wait until it answers. swap_started_at is stamped BEFORE docker run
    (health-window-v2; P00 finding D10)."""
    swap_started_at, start = _now(), time.monotonic()
    _run_app(prep["new_image"], cfg, role=role)
    try:
        answer_s, answered = round(wait_until(cfg, healthy=False), 1), True
    except DeployError:
        answer_s, answered = None, False
    return {"cutover": True, "swap_started_at": swap_started_at, "swap_clock": start,
            "swap_to_answer_s": answer_s, "answered": answered}


def deploy(patched_source_dir: Path, run_id: str, cfg: dict | None = None, *, smoke: bool = True,
           role: str | None = None) -> dict:
    """Build the patched source, swap the running container to it, wait until it answers.

    smoke=True (every candidate patch): smoke-test side by side first; a failure means no cutover.
    smoke=False ONLY for deliberate fault injection: a faulty build is often meant to be unhealthy (F04), and the
    smoke test would otherwise refuse to inject it, so no incident could ever be observed."""
    cfg = cfg or load_config()
    prep = prepare(patched_source_dir, run_id, cfg, smoke=smoke)
    if prep["smoke"]["passed"] is False:                   # no cutover: the live app keeps serving
        return {**prep, "cutover": False, "answered": False, "swap_to_answer_s": None,
                "swap_started_at": None, "swap_clock": None}
    return {**prep, **cutover(prep, cfg, role=role or ("candidate" if smoke else "faulty"))}


def verify_running(expected_id: str | None) -> bool | None:
    """True/False: the RUNNING app container is/isn't the expected image; None: no expected ID to check against."""
    return None if not expected_id else running_image_id() == expected_id


def required_level(pre_health: dict | None) -> tuple[bool, str]:
    """(want UP?, basis) for a rollback, from the health recorded before the cutover. Relaxed to "answering" only
    when the app positively answered and was not UP (F04's faulty build answers 503 DOWN by design). An unknown
    pre-cutover health (no answer: timeout, connection error, not recorded) demands UP: a transient error must not
    let a restored app that answers 503 count as recovered."""
    h = pre_health or {}
    if h.get("ok"):
        return True, "pre_cutover_up"
    if h.get("http") is not None:
        return False, "pre_cutover_answered_not_up"
    return True, "pre_cutover_health_unknown"


def rollback(prep: dict, breach: dict, breach_clock: float | None, cfg: dict) -> dict:
    """Put back the image that was running before the cutover, BY IMAGE ID, and verify it. Never raises an
    Exception: a failed or unverifiable rollback is returned with verified=False.

    verified = the previous image ID is the running autoimmune-app AND the app reached its required level
    (required_level: UP, or merely answering when it answered "not UP" before the cutover; rollback.json
    required_level_basis says which case applied). Idempotent: when the previous image is already running, nothing
    is swapped."""
    prev_id = prep.get("previous_image_id")
    pre = prep.get("pre_cutover") or {}
    want_up, basis = required_level(pre.get("health"))
    rb = {"event": "rollback", "at": _now(), "reason": "; ".join(breach.get("breaches", [])) or "unknown",
          "failed_check": breach, "rolled_back_image": prep.get("new_image"),
          "restored_image": prep.get("previous_image"), "restored_image_id": prev_id,
          "required_level": "UP" if want_up else "answering", "required_level_basis": basis,
          "pre_cutover_health": pre.get("health")}
    reached = False
    try:
        if not prev_id:
            raise DeployError("no previous image ID recorded: nothing to roll back to")
        if running_image_id() != prev_id:
            _run_app(prev_id, cfg, role=pre.get("role") or "restored")
        wait_until(cfg, healthy=want_up)
        reached = True
    except Exception as e:                                   # recorded, never hidden, never raised from here
        rb["error"] = f"{type(e).__name__}: {e}"[:1000]
    id_ok = verify_running(prev_id)
    health = _health(cfg)
    verified = bool(reached and id_ok is True)
    secs = round(time.monotonic() - breach_clock, 1) if (verified and breach_clock is not None) else None
    rb.update(restored_image_verified=id_ok, health_after=health, healthy_after=bool(health.get("ok")),
              verified=verified, seconds_breach_to_restored=secs,
              seconds_breach_to_healthy=secs if want_up else None)
    return rb


def switch_to(ref: str, cfg: dict, healthy: bool = True, *, role: str | None = None) -> float:
    """Run an existing image (tag or image ID) as the app (no build) and wait until it answers (or is healthy).
    Returns seconds. Nothing is swapped when the running container already runs that image ID and is at the
    required level. Callers verify the result by image ID (running_image_id)."""
    want = image_id(ref)
    if want is not None and running_image_id() == want:
        h = _health(cfg)
        if (healthy and h.get("ok")) or (not healthy and h.get("http") is not None):
            return 0.0
    _run_app(ref, cfg, role=role or ("baseline" if ref == BASELINE_TAG else "restored"))
    return wait_until(cfg, healthy=healthy)


def _decision_dict(decision) -> dict:
    return decision.to_dict() if hasattr(decision, "to_dict") else dict(decision)


def may_deploy(decision, approval: dict | None = None, *, candidate_id: str | None = None,
               patch_sha256: str | None = None) -> tuple[bool, str, str]:
    """(allowed, reason, outcome if refused). An ESCALATE needs an approval record that says "approve", came from a
    trusted source (not stdin_noninteractive) and is bound to THIS candidate id, patch hash and policy version."""
    d = _decision_dict(decision)
    kind = d["decision"]
    if kind == "AUTO_APPLY":
        return True, "AUTO_APPLY", "deploy"
    if kind != "ESCALATE":
        return False, f"{kind} candidates are never deployed", "not_deployed"
    if not approval:
        return False, "ESCALATE without an approval record: awaiting human review, not deployed", "awaiting_review"
    who = f"{approval.get('user')} at {approval.get('time')} ({approval.get('approval_source')})"
    answer = approval.get("answer")
    if answer == "reject":
        return False, f"ESCALATE rejected by {who}: not deployed", "human_rejected"
    if answer != "approve":
        return False, f"ESCALATE without an approve answer ({answer!r}): awaiting human review, not deployed", \
            "awaiting_review"
    if approval.get("prompt_complete") is False:
        return False, ("the diff or the reasons were not shown in full when the approval was asked: awaiting human "
                       "review, not deployed"), "awaiting_review"
    if approval.get("approval_source") not in APPROVAL_SOURCES:
        return False, (f"approval source {approval.get('approval_source')!r} is not trusted (an answer read from a "
                       "non-interactive stdin needs an explicit source: human_relayed or scripted_test): "
                       "awaiting human review, not deployed"), "awaiting_review"
    wanted = {"candidate_id": candidate_id, "patch_sha256": patch_sha256, "policy_version": d.get("policy_version")}
    wrong = [f"{k} {approval.get(k)!r} != {v!r}" for k, v in wanted.items() if v is None or approval.get(k) != v]
    if wrong:
        return False, ("approval is not bound to this candidate, patch and policy (" + "; ".join(wrong)
                       + "): awaiting human review, not deployed"), "awaiting_review"
    return True, f"ESCALATE approved by {who}", "deploy"


def _not_deployed(outcome: str, why: str, awaiting: bool) -> dict:
    return {"deployed": False, "awaiting_review": awaiting, "rolled_back": None, "outcome": outcome, "reason": why,
            "recovery_s": None, "promotion_verified": None, "rollback_verified": None, "invalid": None,
            "image_id": None}


def _release_paused() -> bool:
    marker = os.environ.get("AUTOIMMUNE_RELEASE_PAUSE_FILE")
    if not marker:
        return False
    try:
        Path(marker).stat()
    except FileNotFoundError:
        return False
    except OSError:
        return True
    return True


def release(decision, patched_source_dir: Path, run_id: str, *, approval: dict | None = None,
            run_dir: Path | None = None, cfg: dict | None = None, candidate_id: str | None = None,
            patch_sha256: str | None = None, probes: list[dict] | None = None, before_cutover=None,
            monitor=None, stop_requested=None) -> dict:
    """Approval gate, probes check, deploy, health window, then promote or roll back. Returns
    {deployed, awaiting_review, rolled_back, outcome (record.DEPLOY_OUTCOMES), reason, recovery_s,
     promotion_verified, rollback_verified, invalid, image_id, ...}. Every refusal happens before any cutover; every
    exception after the cutover triggers a rollback attempt and is recorded in deploy.json, then re-raised.
    before_cutover(prep) runs after the last pause check and immediately before the cutover: it durably records the
    cutover intent and returns None, or returns a reason that cancels the release with nothing changed.
    monitor (an experiment's pipeline.monitor.Monitor): its probes and active checks judge the health window.
    stop_requested() returns a reason to end the health window with a rollback, else None."""
    cfg = cfg or load_config()
    run_dir = Path(run_dir) if run_dir else data_paths(default_root=REPO)[1] / run_id   # AUTOIMMUNE_DATA_DIR
    run_dir.mkdir(parents=True, exist_ok=True)
    d = _decision_dict(decision)
    ok, why, refused = may_deploy(decision, approval, candidate_id=candidate_id, patch_sha256=patch_sha256)
    if not ok:
        return _not_deployed(refused, why, refused == "awaiting_review")
    if _release_paused():
        return _not_deployed("not_deployed", "release paused by the lab operator", False)

    if monitor is not None:
        probes = monitor.exp.probes                       # checked by experiments.load
    else:
        probes = load_validated_probes(cfg) if probes is None else validate_probes(probes, cfg)   # before any cutover
    prep = prepare(patched_source_dir, run_id, cfg)       # raises before the cutover: nothing was changed
    versions = monitor.exp.spec if monitor else {}
    record = {"health_window_version": versions.get("health_window_version", HEALTH_WINDOW_VERSION),
              "observer_version": versions.get("observer_version", observe.OBSERVER_VERSION),
              **({"experiment": monitor.exp.record()} if monitor else {}),
              "lab_limits": list(LAB_LIMITS), "lab_network": LAB_NETWORK, "candidate_id": candidate_id,
              "patch_sha256": patch_sha256, **prep, "authorised_by": why, "decision": d, "approval": approval,
              "probes": probes}
    if prep["smoke"]["passed"] is False:
        record.update(cutover=False, outcome="smoke_failed", finished_at=_now())
        _write_json(run_dir / "deploy.json", record)
        return {**_not_deployed("smoke_failed", f"smoke test failed before cutover: {prep['smoke'].get('reason')}",
                                False)}
    if _release_paused():
        record.update(cutover=False, outcome="not_deployed", reason="release paused before cutover", finished_at=_now())
        _write_json(run_dir / "deploy.json", record)
        return _not_deployed("not_deployed", record["reason"], False)
    stop = before_cutover(prep) if before_cutover is not None else None
    if stop is not None:
        record.update(cutover=False, outcome="not_deployed", reason=str(stop), finished_at=_now())
        _write_json(run_dir / "deploy.json", record)
        return _not_deployed("not_deployed", record["reason"], False)
    try:
        cut = cutover(prep, cfg, role="candidate")
        record.update({k: v for k, v in cut.items() if k != "swap_clock"})
        if cut["answered"]:
            window = health_window(cfg, probes, **({"exercise": lambda: monitor.exercise(prep.get("new_image_id"))}
                                                   if monitor else {}), stop_requested=stop_requested)
        else:
            breach = {"at": _now(), "ok": False,
                      "breaches": [f"new container did not answer within {STARTUP_TIMEOUT_S}s"]}
            window = {"passed": False, "checks": [breach], "breach": breach, "breach_clock": time.monotonic()}
        record["health_window"] = {"passed": window["passed"], "window_s": cfg["health_window_s"],
                                   "interval_s": cfg["check_interval_s"], "latency_limit_ms": cfg["latency_limit_ms"],
                                   "checks": window["checks"]}
        n = len(window["checks"])
        if window["passed"] is None:
            # Observer suspended: the window proves nothing. Do not promote; put the previous image back as a
            # precaution. This is not a breach, so there is no rollback.json and rolled_back stays unknown.
            rb = rollback(prep, {"breaches": ["observer suspended: precautionary restore"]}, None, cfg)
            record.update(outcome="invalid_window", invalid=window["invalid"], restored_image=prep["previous_image"],
                          restore=rb, rollback_verified=rb["verified"], finished_at=_now())
            _write_json(run_dir / "deploy.json", record)
            return {"deployed": True, "awaiting_review": False, "rolled_back": None, "outcome": "invalid_window",
                    "invalid": (window["invalid"] or {}).get("invalid", "observer_suspended"),
                    "image": prep["previous_image"], "image_id": prep["previous_image_id"], "checks": n,
                    "recovery_s": None, "promotion_verified": None, "rollback_verified": rb["verified"],
                    "reason": "health window invalid (observer suspended); previous image restored"}
        if window["passed"]:
            verified = verify_running(prep.get("new_image_id"))
            outcome = "promoted" if verified is True else "promotion_unverified"
            record.update(outcome=outcome, promoted_image=prep["new_image"], promotion_verified=verified,
                          promoted_image_verified=verified, finished_at=_now())
            _write_json(run_dir / "deploy.json", record)
            return {"deployed": True, "awaiting_review": False, "rolled_back": False, "outcome": outcome,
                    "image": prep["new_image"], "image_id": prep.get("new_image_id"), "checks": n,
                    "recovery_s": None, "promotion_verified": verified, "rollback_verified": None, "invalid": None,
                    "reason": "health window passed" + ("" if verified is True else
                                                        "; running image NOT verified as the candidate")}
        rb = rollback(prep, window["breach"], window["breach_clock"], cfg)
        outcome = "rolled_back" if rb["verified"] else "rollback_unverified"
        record.update(outcome=outcome, rollback_verified=rb["verified"], finished_at=_now())
        _write_json(run_dir / "deploy.json", record)
        _write_json(run_dir / "rollback.json", rb)
        return {"deployed": True, "awaiting_review": False, "rolled_back": True, "outcome": outcome,
                "image": rb["restored_image"], "image_id": prep["previous_image_id"], "reason": rb["reason"],
                "checks": n, "recovery_s": rb["seconds_breach_to_restored"], "promotion_verified": None,
                "rollback_verified": rb["verified"], "invalid": None}
    except BaseException as exc:
        try:
            rb = rollback(prep, {"breaches": [f"error after cutover: {type(exc).__name__}: {exc}"]},
                          time.monotonic(), cfg)
        except BaseException as again:                     # e.g. a second Ctrl+C during the rollback
            rb = {"event": "rollback", "verified": False, "error": f"rollback interrupted: {type(again).__name__}"}
        record.update(outcome="error_rolled_back" if rb.get("verified") else "error_rollback_failed",
                      error={"type": type(exc).__name__, "message": str(exc)[:2000]}, rollback=rb,
                      rollback_verified=rb.get("verified"), finished_at=_now())
        try:
            _write_json(run_dir / "deploy.json", record)
        except Exception:
            pass
        raise


# --------------------------------------------------------------------------- human approval

APPROVAL_SOURCES = ("human_cli", "human_relayed", "human_api", "scripted_test")   # trusted sources; human_api:
# an authenticated reviewer of the private API echoed the release binding (pipeline.releases)
NONINTERACTIVE_SOURCE = "stdin_noninteractive"


def _stdin_isatty() -> bool:
    try:
        return bool(sys.stdin is not None and sys.stdin.isatty())
    except (AttributeError, ValueError, OSError):
        return False


def _approver(source: str) -> str:
    """Who answered. For a script's answer that is the script, not the person whose account runs it."""
    return "test script" if source == "scripted_test" else getpass.getuser()


def approve_cli(decision, diff: str, *, input_fn=input, out=print, user: str | None = None,
                run_dir: Path | None = None, max_tries: int = 3, source: str | None = None,
                candidate_id: str | None = None, isatty=None) -> dict:
    """Ask approve / reject for an ESCALATE candidate and record the answer.

    source None or "human_cli": a person at this terminal. Recorded as "human_cli" only when stdin is a TTY;
    otherwise "stdin_noninteractive", which release() refuses (a piped answer is not a human review unless the
    caller says where it came from). "human_relayed": a person decided elsewhere and a tool feeds the answer in;
    "scripted_test": a script supplies the answer.
    The record binds candidate_id, patch_sha256 (of the diff shown, which is the gated diff) and policy_version;
    release() deploys only when they match the candidate being released."""
    if source is not None and source not in APPROVAL_SOURCES:
        raise ValueError(f"approval source must be one of {APPROVAL_SOURCES}, not {source!r}")
    if source in (None, "human_cli"):
        source = "human_cli" if (isatty or _stdin_isatty)() else NONINTERACTIVE_SOURCE
    d = _decision_dict(decision)
    cid = candidate_id or d.get("candidate_id") or "Candidate"

    from pipeline.terminal import print_approval_section
    shown = print_approval_section(
        candidate_id=cid,
        tier=str(d.get("tier", "MEDIUM")),
        reasons=d.get("reasons", []),
        diff=diff,
        policy_version=d.get("policy_version"),
        out=out,
    )
    # A decision is asked only when the whole diff and every reason reached the reviewer's output
    # (P01 cross-package review FAIL-OPEN-2: an undisplayable diff used to be skipped silently).
    prompt_complete = bool(shown and shown.get("complete"))

    answer = "no_answer"
    for _ in range(max_tries if prompt_complete else 0):
        try:
            raw = input_fn("approve / reject: ").lstrip("﻿").strip().lower()   # BOM: PowerShell 5.1 pipes add one
        except EOFError:
            break
        if raw in ("approve", "reject"):
            answer = raw
            break
        out(f"please type 'approve' or 'reject' (got {raw!r})")
    record = {"answer": answer, "approval_source": source, "user": user or _approver(source), "time": _now(),
              "candidate_id": candidate_id, "patch_sha256": _patch_sha256(diff),
              "policy_version": d.get("policy_version"),
              "decision": d["decision"], "tier": d["tier"], "reasons": d["reasons"],
              "prompt_complete": prompt_complete, "prompt_shown": shown}
    if run_dir:
        _write_json(Path(run_dir) / "approval.json", record)
    return record
