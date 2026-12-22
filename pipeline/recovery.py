"""Find runs that ended without closing (power loss, killed process) and put the Docker lab back to the baseline.

    python -m pipeline status  [--json]             what is running, which runs were abandoned, what is blocked
    python -m pipeline recover [--apply] [--json]   a plan by default; --apply carries it out
    python -m pipeline run ... --recover            recover first, then start the run

How an abandoned run is told apart from an active one: a run holds the lab lock (deploy.LabLock) for its whole life
and the operating system releases that lock when the process dies. While THIS process holds the lock, no other run
that uses the same lock file can be active. A run recorded with another lock file is judged by its process instead
(pid plus process start time, so a reused pid is not mistaken for the run) and is left alone while in doubt.

What recovery may touch: only autoimmune-app, autoimmune-app-previous and autoimmune-candidate, and only when the
container is labelled by a run recorded in this checkout that is no longer active, or is a baseline. The runs of a checkout
are in runs/ (the pilot), lab/runs/ and post_freeze/*/runs/, plus the folder named with --data-dir.
Everything else is refused and left untouched: unlabelled containers, unreadable labels, runs recorded elsewhere and
platform releases (the worker reconciles those from the database). The ownership checks in deploy stay in force.

What recovery records: recovery.json in the run directory. No other artifact changes, with one exception: a run.json
that carries "owner" (written since recovery-v1) is closed with outcome "interrupted". Older run.json files are
published evidence inputs and stay byte-identical, and an older run gets a recovery.json only when its container is
still in the lab. A run is never marked completed. Repeating a recovery is harmless.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import socket
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from pipeline import deploy
from pipeline.record import data_paths, run_folders, without_private_paths

RECOVERY_VERSION = "recovery-v1"
START_TOLERANCE_S = 5                       # process start times are read back with coarse precision on some systems


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# --------------------------------------------------------------------------- process identity

def process_started_at(pid: int) -> float | None:
    """Start time (Unix seconds) of a live process; None when it does not exist or cannot be read."""
    return _process(pid)[1]


def _process(pid: object) -> tuple[bool | None, float | None]:
    """(exists, start time). exists is None for a process this account may not inspect: it can be the run. pid is read
    from run.json, so anything that is not a positive int (a missing pid is None) is a process that does not exist."""
    if not isinstance(pid, int) or pid <= 0:
        return False, None
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        handle = kernel.OpenProcess(0x1000, False, pid)             # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return (None if ctypes.get_last_error() == 5 else False), None                       # 5: ACCESS_DENIED
        try:
            times = [wintypes.FILETIME() for _ in range(4)]
            code = wintypes.DWORD()
            kernel.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
            if kernel.GetExitCodeProcess(handle, ctypes.byref(code)) and code.value != 259:       # 259: STILL_ACTIVE
                return False, None
            kernel.GetProcessTimes.argtypes = (wintypes.HANDLE, *[ctypes.POINTER(wintypes.FILETIME)] * 4)
            if not kernel.GetProcessTimes(handle, *[ctypes.byref(t) for t in times]):
                return None, None
            ticks = (times[0].dwHighDateTime << 32) + times[0].dwLowDateTime
            return True, ticks / 1e7 - 11644473600
        finally:
            kernel.CloseHandle(handle)
    try:
        fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        boot = next(int(line.split()[1]) for line in Path("/proc/stat").read_text().splitlines()
                    if line.startswith("btime "))
        return True, boot + int(fields[19]) / os.sysconf("SC_CLK_TCK")
    except (OSError, ValueError, IndexError, StopIteration):
        pass
    try:                                                            # /proc can hide the processes of other users
        os.kill(pid, 0)                                             # signal 0 only asks; never done on Windows
    except (ProcessLookupError, OverflowError):
        return False, None
    except OSError:
        pass
    return None, None


def _mark(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def owner_record() -> dict:
    """Who is running this run: stored in run.json so a later process can judge whether it is still alive. Run records
    are published, so the computer's name and the path of the lock file (which holds the login name) are only hashed."""
    return {"version": RECOVERY_VERSION, "host": _mark(socket.gethostname()), "pid": os.getpid(),
            "process_started_at": process_started_at(os.getpid()), "lab_lock": _mark(str(deploy.LAB_LOCK_PATH))}


def _is(recorded, actual: str) -> bool:
    return recorded in (actual, _mark(actual))                      # in the clear until 21 December 2026


def _owner_alive(owner: dict) -> bool | None:
    """True or False when it can be decided, None when it cannot (another host, no recorded start time, a process that
    may not be inspected)."""
    if not _is(owner.get("host"), socket.gethostname()):
        return None
    exists, started = _process(owner.get("pid"))
    if started is None:
        return exists
    if not isinstance(owner.get("process_started_at"), (int, float)):
        return None
    return abs(started - owner["process_started_at"]) <= START_TOLERANCE_S


# --------------------------------------------------------------------------- runs

def _read_json(path: Path) -> dict | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _write_atomic(path: Path, value: dict) -> None:
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        temporary.write_text(json.dumps(value, indent=2, default=str), encoding="utf-8")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def run_state(run_dir: Path, *, lock_is_ours: bool) -> dict:
    """{"run_id", "state": closed|active|abandoned|unknown, "reason", ...} of one run directory."""
    meta = _read_json(run_dir / "run.json")
    out = {"run_id": run_dir.name, "folder": str(run_dir), "fault_id": (meta or {}).get("fault_id"), "started_at": (meta or {}).get("started_at"),
           "recovered": (run_dir / "recovery.json").is_file()}
    if meta is None:
        return {**out, "state": "unknown", "reason": "run.json is missing or unreadable"}
    if meta.get("outcome") != "running":
        return {**out, "state": "closed", "reason": f"run.json outcome is {meta.get('outcome')!r}"}
    owner = meta.get("owner")
    if not isinstance(owner, dict):                                # a run from before recovery-v1
        if lock_is_ours:
            return {**out, "state": "abandoned", "legacy": True,
                    "reason": "run.json was never closed and no process holds the lab lock"}
        return {**out, "state": "unknown", "legacy": True,
                "reason": "run.json is open and the lab lock is held by another process"}
    here = _is(owner.get("host"), socket.gethostname())
    if here and _is(owner.get("lab_lock"), str(deploy.LAB_LOCK_PATH)) and lock_is_ours:
        return {**out, "state": "abandoned", "reason": "run.json was never closed and no process holds the lab lock"}
    alive = _owner_alive(owner)
    if alive is False:
        return {**out, "state": "abandoned", "reason": f"process {owner.get('pid')} no longer exists"}
    if alive:
        return {**out, "state": "active", "reason": f"process {owner.get('pid')} is running"}
    if here:
        return {**out, "state": "unknown", "reason": f"process {owner.get('pid')} exists but cannot be identified; it may "
                                                     "be the run"}
    return {**out, "state": "unknown", "reason": f"recorded on host {owner.get('host')!r}; it cannot be judged here"}


def open_runs(runs_root: Path, *, lock_is_ours: bool) -> list[dict]:
    if not runs_root.is_dir():
        return []
    states = (run_state(d, lock_is_ours=lock_is_ours) for d in sorted(runs_root.iterdir())
              if d.is_dir() and (d / "run.json").is_file())
    return [s for s in states if s["state"] != "closed"]


# --------------------------------------------------------------------------- containers

def runs_roots(data_dir=None) -> list[Path]:
    """Where a run of this checkout can be recorded: the given or default folder first, then the others."""
    first = data_paths(data_dir, deploy.REPO)[1]
    return [first, *(p for p in run_folders(deploy.REPO) if p.is_dir() and p.resolve() != first.resolve())]


def container_state(name: str, runs: Path | list[Path], *, lock_is_ours: bool) -> dict:
    """{"name", "state": absent|baseline|recoverable|active|foreign, "reason", ...}. foreign is never touched."""
    roots = [runs] if isinstance(runs, Path) else runs
    info = deploy.container_info(name)
    if info is None:
        return {"name": name, "state": "absent", "reason": "no such container"}
    out = {"name": name, "image": info.get("image"), "image_id": info.get("image_id"), "running": info.get("running")}
    if not info.get("labels_known", True):
        return {**out, "state": "foreign", "reason": "its labels could not be read, so its owner is unknown"}
    labels = deploy._autoimmune_labels(info)
    run_id, role = labels.get(deploy.LABEL_RUN), labels.get(deploy.LABEL_ROLE)
    out.update(run_id=run_id, role=role)
    if role == "baseline" or deploy._unlabelled_baseline(info):
        return {**out, "state": "baseline", "reason": "runs a baseline build"}
    if not run_id:
        return {**out, "state": "foreign", "reason": "it carries no AutoImmune run label"}
    if run_id.startswith("release-"):
        return {**out, "state": "foreign",
                "reason": "it belongs to a platform release. If that release is still running, the platform's worker finishes it "
                          "(platform.ps1 start). If it has ended and the container is stopped, remove it (docker rm -f "
                          f"{name}) and run `python -m pipeline baseline`"}
    known = [root / run_id for root in roots if re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,120}", run_id)
             and (root / run_id / "run.json").is_file()]
    if not known:
        return {**out, "state": "foreign", "reason": f"run {run_id!r} is not recorded in this checkout (looked in "
                f"{', '.join(map(str, roots))}); if it was started with --data-dir, name the same folder here"}
    states = [run_state(folder, lock_is_ours=lock_is_ours) for folder in known]
    state = next((s for s in states if s["state"] not in ("abandoned", "closed")), states[0])       # any doubt counts
    out["folder"] = state["folder"]
    if state["state"] in ("abandoned", "closed"):
        return {**out, "state": "recoverable", "reason": f"left behind by run {run_id}: {state['reason']}"}
    return {**out, "state": "active" if state["state"] == "active" else "foreign",
            "reason": f"run {run_id}: {state['reason']}"}


CONTAINERS = ("APP_CONTAINER", "PREVIOUS_CONTAINER", "CANDIDATE_CONTAINER")


def _docker_available() -> tuple[bool, str]:
    try:
        r = deploy._docker(["version", "--format", "{{.Server.Version}}"], timeout=20)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"{type(exc).__name__}: {exc}"
    return r.returncode == 0, (r.stdout if r.returncode == 0 else r.stderr).strip()[:200]


def inspect_lab(data_dir=None, *, lock_is_ours: bool) -> dict:
    roots = runs_roots(data_dir)
    available, detail = _docker_available()
    containers = [container_state(getattr(deploy, name), roots, lock_is_ours=lock_is_ours)
                  for name in CONTAINERS] if available else []
    runs = [r for root in roots for r in open_runs(root, lock_is_ours=lock_is_ours)]
    leftover = [c for c in containers if c["state"] == "recoverable"]
    # A run from before recovery-v1 is a historical record: it is only written to when its container is still here.
    # Any other abandoned run is pending until its run.json is closed: recovery.json alone does not close it.
    owned = {c["run_id"] for c in leftover}
    pending = [r for r in runs if r["state"] == "abandoned"
               and (not r.get("legacy") or (not r["recovered"] and r["run_id"] in owned))]
    blocked = [c for c in containers if c["state"] == "foreign"]
    down = _app_down(containers) if lock_is_ours else None          # an active run may be in the middle of a swap
    return {"version": RECOVERY_VERSION, "checked_at": _now(), "runs_root": str(roots[0]), "runs_roots": [str(r) for r in roots],
            "docker": {"available": available, "detail": detail}, "containers": containers, "open_runs": runs,
            "abandoned_runs": [r["run_id"] for r in pending],
            "leftover_containers": [c["name"] for c in leftover], "refused_containers": [c["name"] for c in blocked],
            "app_down": down, "recovery_needed": bool(leftover or down), "recovery_possible": available and not blocked}


def _app_down(containers: list[dict]) -> str | None:
    """Why the baseline has to be started again although no container is left over. A lab that never ran has neither
    container; the first run starts the baseline itself."""
    if not containers:
        return None
    app, previous = containers[:2]
    if app["state"] == "absent" and previous["state"] in ("baseline", "recoverable"):
        return f"{app['name']} is missing and {previous['name']} is still there: a swap was cut in half"
    if app["state"] == "baseline" and app["running"] is False:
        return f"{app['name']} is stopped"
    return None


def status(data_dir=None) -> dict:
    """The lab as it is now. Takes the lab lock for a moment to learn whether a run is active; changes nothing."""
    try:
        with deploy.LabLock("status-check"):
            return {"lab_lock": "free", **inspect_lab(data_dir, lock_is_ours=True)}
    except deploy.LabBusy as busy:
        return {"lab_lock": "held", "lab_lock_detail": str(busy), **inspect_lab(data_dir, lock_is_ours=False)}


def recover(data_dir=None, *, apply: bool = False, cfg: dict | None = None) -> dict:
    """Plan, or with apply=True carry out, the recovery. Raises deploy.LabBusy when a run or another recovery holds
    the lab, and deploy.ForeignContainer when a container that is not ours is in the way (nothing is changed then)."""
    owner = f"recovery-{datetime.now(timezone.utc).strftime('%Y%m%dt%H%M%Sz')}"
    # take_over lets deploy replace a container labelled by another run. It is safe here because every container was
    # judged above under the same lock, and the lab is refused as a whole unless all of them are ours or absent.
    with deploy.LabLock(owner, take_over=True):
        before = inspect_lab(data_dir, lock_is_ours=True)
        result = {**before, "applied": False, "actions": [], "recovery_id": owner}
        plan = [f"record run {run} as interrupted" for run in before["abandoned_runs"]]
        if before["leftover_containers"]:
            plan.append(f"replace {', '.join(before['leftover_containers'])} and restore {deploy.BASELINE_TAG}")
        elif before["app_down"]:
            plan.append(f"start {deploy.BASELINE_TAG}: {before['app_down']}")
        result["plan"] = plan
        if not apply:
            return result
        foreign = [c for c in before["containers"] if c["state"] in ("foreign", "active")]
        if foreign:
            raise deploy.ForeignContainer("recovery refused, nothing was changed: "
                                          + "; ".join(f"{c['name']}: {c['reason']}" for c in foreign))
        for state in (r for r in before["open_runs"] if r["run_id"] in before["abandoned_runs"] and r["state"] == "abandoned"):
            run_id = state["run_id"]
            try:
                _close_run(Path(state["folder"]), owner, state, before)
                result["actions"].append(f"recorded run {run_id} as interrupted")
            except OSError as exc:                     # a file somebody holds open must not keep the lab down
                result["actions"].append(f"run {run_id} is NOT recorded as interrupted ({type(exc).__name__}); it stays "
                                         "open, repeat the recovery")
        if before["recovery_needed"]:
            if not before["docker"]["available"]:
                raise deploy.DeployError(f"Docker is not available: {before['docker']['detail']}")
            restored = _restore(cfg or deploy.load_config())
            result["baseline"] = restored
            result["actions"].append(f"{restored['message']} ({restored.get('image_id')})")
            for item in before["containers"]:
                if item["state"] == "recoverable":
                    _append(Path(item["folder"]), {"action": "container_replaced", "at": _now(), "by": owner,
                                                         "container": item, "baseline": restored})
        result["applied"] = True
        result["after"] = inspect_lab(data_dir, lock_is_ours=True)
        return result


def _restore(cfg: dict) -> dict:
    candidate = deploy.container_info(deploy.CANDIDATE_CONTAINER)
    if candidate is not None:
        deploy._assert_replaceable(deploy.CANDIDATE_CONTAINER, stale_ok=True)
        deploy._docker(["rm", "-f", deploy.CANDIDATE_CONTAINER])
    if deploy.image_id(deploy.BASELINE_TAG) is None:               # never built here, or removed since
        built = deploy.start_baseline(cfg=cfg)
        restored = {"status": "rebuilt", "message": f"{deploy.BASELINE_TAG} built and started", **built}
    else:
        restored = deploy.restore_baseline(cfg)
    if not deploy.is_baseline_running():
        raise deploy.DeployError("the baseline did not start; the lab was not recovered")
    previous = deploy.container_info(deploy.PREVIOUS_CONTAINER)    # left by a swap that was cut in half
    if previous is not None:
        deploy._assert_replaceable(deploy.PREVIOUS_CONTAINER, stale_ok=True)
        deploy._docker(["rm", "-f", deploy.PREVIOUS_CONTAINER])
    return {**restored, "image_id": deploy.running_image_id()}


def _append(run_dir: Path, event: dict) -> None:
    path = run_dir / "recovery.json"
    record = _read_json(path) or {"version": RECOVERY_VERSION, "run_id": run_dir.name, "events": []}
    record["events"].append(without_private_paths(event, deploy.REPO))
    _write_atomic(path, record)


def _close_run(run_dir: Path, owner: str, state: dict, seen: dict) -> None:
    last = max((p for p in run_dir.rglob("*") if p.is_file()), key=lambda p: p.stat().st_mtime, default=None)
    evidence = {"last_artifact": None if last is None else last.relative_to(run_dir).as_posix(),
                "last_artifact_at": None if last is None else
                datetime.fromtimestamp(last.stat().st_mtime, timezone.utc).isoformat(timespec="seconds")}
    recorded = (_read_json(run_dir / "recovery.json") or {}).get("events", [])
    if not any(event.get("action") == "marked_interrupted" for event in recorded):   # an earlier try got no further
        _append(run_dir, {"action": "marked_interrupted", "at": _now(), "by": owner, "reason": state["reason"],
                          **evidence, "containers": seen["containers"], "docker": seen["docker"]})
    if state.get("legacy"):
        return
    meta = _read_json(run_dir / "run.json")
    if meta is not None and meta.get("outcome") == "running":
        meta.update(outcome="interrupted", ended_at=None,
                    error=f"interrupted: closed by {owner}; the end time is unknown, see recovery.json")
        _write_atomic(run_dir / "run.json", meta)


def blocking(data_dir=None) -> dict | None:
    """What stands in the way of a new run, or None. Used by `run` to refuse before it creates a run directory."""
    lab = status(data_dir)
    if lab["lab_lock"] == "held" or not lab["docker"]["available"]:
        return None                                        # the run itself reports both with its own message
    app = next((c for c in lab["containers"] if c["name"] == deploy.APP_CONTAINER), None)
    return app if app and app["state"] in ("recoverable", "foreign") else None


def format_status(lab: dict) -> str:
    lines = [f"Lab lock:   {lab['lab_lock']}" + (f"  ({lab['lab_lock_detail']})" if lab.get("lab_lock_detail") else ""),
             f"Docker:     {'available, server ' if lab['docker']['available'] else 'NOT available: '}"
             f"{lab['docker']['detail']}"] if "lab_lock" in lab else []
    for item in lab["containers"]:
        lines.append(f"Container:  {item['name']}: {item['state']} ({item['reason']})")
    shown = [r for r in lab["open_runs"] if r["run_id"] in lab["abandoned_runs"] or r["state"] == "active"]
    for run in shown:
        lines.append(f"Open run:   {run['run_id']}: {run['state']} ({run['reason']})")
    older = [r for r in lab["open_runs"] if r not in shown and not r["recovered"]]
    if older:
        lines.append(f"History:    {len(older)} older run(s) were never closed; they are kept as recorded (--json lists them)")
    if not lab["docker"]["available"]:
        lines.append("Next step:  start Docker Desktop; containers cannot be checked without it")
    elif lab["refused_containers"]:
        lines.append("Next step:  a container this checkout does not own is in the way. It will not be touched.")
    elif lab["recovery_needed"]:
        lines.append("Next step:  python -m pipeline recover --apply" + (f"  ({lab['app_down']})" if lab["app_down"] else ""))
    elif lab["abandoned_runs"]:
        lines.append("Next step:  optional: python -m pipeline recover --apply records the open runs as interrupted")
    else:
        lines.append("Next step:  none, the lab is ready")
    return "\n".join(lines)
