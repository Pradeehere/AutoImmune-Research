"""Docker preflight checks, failure classification and bounded retries for transient registry errors.

    python -m pipeline preflight [--pull] [--gates-only] [--json]

`run` performs the same checks before it creates a run directory, so a missing image or a stopped Docker Desktop is
reported in seconds instead of after minutes of candidate validation.

Why base images are pulled up front: `docker build` asks the registry for the metadata of a base image that is not
in the local image store, even when every layer is in the build cache. eclipse-temurin:17-jre was in that state, so
each build depended on Docker Hub and failed with "TLS handshake timeout" on a slow network. Once the image itself is
present locally, a build does not need the registry. TLS verification is never relaxed.

Environment overrides: AUTOIMMUNE_DOCKER_RETRIES (attempts, default 3), AUTOIMMUNE_DOCKER_BACKOFF_S (first wait,
default 5, doubling), AUTOIMMUNE_BUILD_TIMEOUT_S (default 900), AUTOIMMUNE_PULL_TIMEOUT_S (default 600).
"""

from __future__ import annotations

import os
import re
import shutil
import socket
import subprocess
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
MAX_BACKOFF_S = 60

# Order matters: the first match wins, so the specific causes come before the general ones.
_PATTERNS = (
    ("daemon_unavailable", r"cannot connect to the docker daemon|failed to connect to the docker api|error during connect"
                           r"|is the docker daemon running|docker desktop is (unable to start|not running)"
                           r"|no such host.*docker_engine|open //\./pipe/"),
    ("authentication", r"unauthorized|authentication required|access denied|denied: requested access|no basic auth"),
    ("rate_limited", r"toomanyrequests|too many requests|pull rate limit"),
    ("network", r"tls handshake timeout|i/o timeout|connection (refused|reset)|no such host|temporary failure in name"
                r"|network is unreachable|unexpected eof|context deadline exceeded|request canceled"
                r"|net/http: |dial tcp|failed to do request|service unavailable|bad gateway|proxyconnect"),
    ("disk_full", r"no space left on device|not enough space"),
    ("port_conflict", r"port is already allocated|address already in use|ports are not available"
                      r"|bind: an attempt was made to access a socket"),
    ("name_conflict", r"the container name .* is already in use"),
    ("image_missing", r"no such image|manifest unknown|not found: manifest|pull access denied|unable to find image"
                      r"|: not found"),
    ("compilation", r"compilation (error|failure)|\[error\] .*\.java|build failure|failed to execute goal"),
)
ADVICE = {
    "daemon_unavailable": "Start Docker Desktop, wait until `docker version` shows a server, then try again.",
    "authentication": "The registry refused the credentials. Check `docker login`; retrying will not help.",
    "rate_limited": "The registry's pull limit was reached. Wait, or sign in with `docker login`.",
    "network": "The registry could not be reached. Check the connection or proxy, then `python -m pipeline preflight --pull`.",
    "disk_full": "Free disk space, or review `python -m pipeline cleanup`.",
    "port_conflict": "Another program uses the port. `python -m pipeline status` shows whether it is a lab container.",
    "name_conflict": "`python -m pipeline status` shows who owns the container.",
    "image_missing": "`python -m pipeline preflight --pull` fetches the required images.",
    "compilation": "The patched source does not compile. This is a property of the patch, not of Docker.",
    "timeout": "The command was stopped at its time limit. AUTOIMMUNE_BUILD_TIMEOUT_S raises the build limit.",
    "other": "See the output above.",
}
RETRYABLE = frozenset({"network"})


def classify(text: str) -> str:
    """The cause of a failed docker command: a key of ADVICE. Compiler output is checked last because a build that
    failed on the network can also print Maven's generic BUILD FAILURE."""
    low = (text or "").lower()
    return next((name for name, pattern in _PATTERNS if re.search(pattern, low)), "other")


def _number(name: str, default: float, low: float, high: float) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        raise ValueError(f"{name} must be a number, not {raw!r}") from None
    if not low <= value <= high:
        raise ValueError(f"{name} must be between {low:g} and {high:g}, not {value:g}")
    return value


def attempts() -> int:
    return int(_number("AUTOIMMUNE_DOCKER_RETRIES", 3, 1, 10))


def build_timeout_s() -> float:
    return _number("AUTOIMMUNE_BUILD_TIMEOUT_S", 900, 30, 7200)


def pull_timeout_s() -> float:
    return _number("AUTOIMMUNE_PULL_TIMEOUT_S", 600, 30, 7200)


def with_retries(command, *, log=print, sleep=time.sleep):
    """Run command() -> CompletedProcess and repeat it only while the failure is a transient network error.
    Returns (result, cause, attempts used); cause is None on success."""
    limit, wait = attempts(), _number("AUTOIMMUNE_DOCKER_BACKOFF_S", 5, 0, MAX_BACKOFF_S)
    for number in range(1, limit + 1):
        result = command()
        if result.returncode == 0:
            return result, None, number
        cause = classify((result.stdout or "") + "\n" + (result.stderr or ""))
        if cause not in RETRYABLE or number == limit:
            return result, cause, number
        log(f"  docker: transient network error (attempt {number} of {limit}); retrying in {wait:.0f}s")
        sleep(wait)
        wait = min(max(wait, 1) * 2, MAX_BACKOFF_S)
    raise AssertionError("unreachable")


def base_images(dockerfile: Path) -> list[str]:
    """Images named by FROM in a Dockerfile, without the names of its own build stages."""
    stages, images = set(), []
    for line in dockerfile.read_text(encoding="utf-8").splitlines():
        match = re.match(r"\s*FROM\s+(?:--platform=\S+\s+)?(\S+)(?:\s+AS\s+(\S+))?", line, re.IGNORECASE)
        if match:
            if match[1] not in stages and match[1] not in images and "$" not in match[1]:
                images.append(match[1])
            if match[2]:
                stages.add(match[2])
    return images


def _docker(args: list[str], timeout: float = 30) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["docker", *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout)
    except FileNotFoundError:
        return subprocess.CompletedProcess(args, 127, "", "the docker command was not found; install Docker Desktop")
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(args, 124, "", f"docker {args[0]} gave no answer within {timeout:g}s")


def _check(name: str, status: str, detail: str, fix: str = "") -> dict:
    return {"name": name, "status": status, "detail": detail, "fix": fix}


def _image_check(image: str, why: str, pull: bool, docker, log) -> dict:
    found = docker(["image", "inspect", "--format", "{{.Id}}", image])
    if found.returncode == 0:
        return _check(f"image {image}", "ok", f"present ({why})")
    if not pull:
        return _check(f"image {image}", "fail", f"not present locally ({why})", ADVICE["image_missing"])
    log(f"  docker: pulling {image} ({why})")
    result, cause, used = with_retries(lambda: docker(["pull", image], timeout=pull_timeout_s()), log=log)
    if cause is None:
        return _check(f"image {image}", "ok", f"pulled after {used} attempt(s) ({why})")
    last = ((result.stderr or result.stdout).strip().splitlines() or ["no output"])[-1][:240]
    return _check(f"image {image}", "fail", f"pull failed after {used} attempt(s), {cause}: {last}", ADVICE[cause])


def _port_free(port: int) -> bool:
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def preflight(*, pull: bool = False, gates_only: bool = False, docker=_docker, log=print) -> dict:
    """Every prerequisite of a pipeline run, checked in a few seconds. {"ok", "checks": [{name,status,detail,fix}]}."""
    from pipeline import deploy, sandbox

    checks = []
    version = docker(["version", "--format", "{{.Server.Version}}"])
    if version.returncode != 0:
        text = (version.stderr or version.stdout).strip()
        checks.append(_check("docker", "fail", text[:240] or "no answer", ADVICE["daemon_unavailable"]))
        return {"ok": False, "checks": checks}
    checks.append(_check("docker", "ok", f"server {version.stdout.strip()}"))
    wanted = {sandbox.MAVEN_IMAGE: "gates V0-V2", sandbox.SEMGREP_IMAGE: "gate V3"}
    for image in base_images(REPO / "app" / "Dockerfile"):
        wanted.setdefault(image, "building the application image")
    checks += [_image_check(image, why, pull, docker, log) for image, why in wanted.items()]
    volume = docker(["volume", "inspect", sandbox.M2_VOLUME])
    checks.append(_check(f"volume {sandbox.M2_VOLUME}", "ok", "present (offline Maven cache)") if volume.returncode == 0
                  else _check(f"volume {sandbox.M2_VOLUME}", "fail", "the offline Maven cache is missing",
                              "Fill it as described in README.md (Maven cache volume)."))
    if volume.returncode == 0 and docker(["image", "inspect", sandbox.MAVEN_IMAGE]).returncode == 0:
        # `docker run -v` creates the volume before anything is in it, so an interrupted fill leaves an empty one
        filled = docker(["run", "--rm", "--network", "none", "-v", f"{sandbox.M2_VOLUME}:/m2:ro", sandbox.MAVEN_IMAGE, "sh", "-c",
                         "ls /m2/repository/org > /dev/null"])
        if filled.returncode:
            checks[-1] = _check(f"volume {sandbox.M2_VOLUME}", "fail", "the offline Maven cache is empty",
                                "Fill it as described in README.md (Maven cache volume).")
    if not gates_only:
        cfg = deploy.load_config()
        lab = {name: docker(["inspect", "--format", "{{.State.Running}}", name]).stdout.strip() == "true"
               for name in (deploy.APP_CONTAINER, deploy.CANDIDATE_CONTAINER)}
        for port, container in ((cfg["host_port"], deploy.APP_CONTAINER),
                                (cfg.get("candidate_port", cfg["host_port"] + 1), deploy.CANDIDATE_CONTAINER)):
            free = lab[container] or _port_free(port)
            checks.append(_check(f"port {port}", "ok" if free else "fail",
                                 f"used by {container}" if lab[container] else "free" if free else
                                 "used by another program", "" if free else ADVICE["port_conflict"]))
    free_gb = shutil.disk_usage(REPO).free / 1e9
    checks.append(_check("disk space", "ok" if free_gb >= 5 else "warn", f"{free_gb:.0f} GB free",
                         "" if free_gb >= 5 else ADVICE["disk_full"]))
    return {"ok": all(c["status"] != "fail" for c in checks), "checks": checks}


def format_report(report: dict) -> str:
    mark = {"ok": "OK  ", "warn": "WARN", "fail": "FAIL"}
    lines = [f"{mark[c['status']]}  {c['name']}: {c['detail']}" + (f"\n      {c['fix']}" if c["fix"] else "")
             for c in report["checks"]]
    return "\n".join([*lines, "Ready." if report["ok"] else "Not ready: fix the FAIL lines first."])
