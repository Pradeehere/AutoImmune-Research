"""Run the whole platform on this computer. platform.ps1 wraps it: .\\platform.ps1 <command>

    check          what this computer still needs; changes nothing
    setup          build the services, create the database and a workspace; --demo adds a project to try
    start | stop   the services and the worker; stopping keeps all data
    autostart on   start the platform whenever you sign in to Windows; `autostart off` undoes it
    status         what runs, and the result of every installation check
    logs           the last lines of every service and the worker
    watch          repeat the checks and tell somebody when something stops working; --restart-worker brings it back
    token          issue a sign-in token; it is shown once. `token-list` shows all of them without their value,
                   `token-revoke ID` ends one and its browser sessions at once
    backup         write the database and the patch store into one file and prove that it restores
    restore FILE   bring a backup back; the database it replaces is kept under another name

Everything it writes is under .autoimmune/ (git-ignored; --home names another place): generated passwords, the operator
registry, artifacts, logs and backups; `autostart on` adds one file to your Startup folder. It never touches the research files, the lab container autoimmune-app, or any
container or volume it did not create.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

REPO = Path(__file__).resolve().parent.parent
IMAGES = {"AUTOIMMUNE_POSTGRES_IMAGE": "postgres:17", "AUTOIMMUNE_PYTHON_IMAGE": "python:3.12-bookworm",
          "AUTOIMMUNE_NODE_IMAGE": "node:24-bookworm-slim",
          "AUTOIMMUNE_WEB_IMAGE": "nginxinc/nginx-unprivileged:stable-alpine"}
TLS = ("AUTOIMMUNE_TLS_CERTIFICATE", "AUTOIMMUNE_TLS_KEY", "AUTOIMMUNE_HTTPS_PORT", "AUTOIMMUNE_WEB_ADDRESS")
DATABASE, LOGIN = "autoimmune", "autoimmune_runtime"
DEMO = "orders-demo"
DISK_FREE, RESTARTS = 2 * 2**30, 3                       # watch: free space wanted; worker restarts in an hour
# Linux: PostgreSQL reads its password as root; the other files are read by containers in this user's group (group_add).
SECRETS = {"postgres_password": 0o600, "runtime_password": 0o640, "migration_url": 0o640, "runtime_url": 0o640}


class Stop(RuntimeError):
    """A reason to stop, in words for the person at the keyboard."""


def say(text: str) -> None:
    print(text, flush=True)


def run(command: list[str], *, timeout: float = 120, check: bool = True, cwd: Path = REPO, **options):
    try:
        done = subprocess.run(command, cwd=cwd, timeout=timeout, text=True, encoding="utf-8", errors="replace",
                              capture_output=True, **options)
    except FileNotFoundError:
        raise Stop(f"{command[0]} is not installed or not on the PATH") from None
    except subprocess.TimeoutExpired:
        raise Stop(f"{' '.join(command[:4])} did not finish in {timeout:.0f} s") from None
    if check and done.returncode:
        raise Stop(f"{' '.join(command[:4])} failed:\n" + "\n".join((done.stderr or done.stdout).strip().splitlines()[-12:]))
    return done


class Home:
    def __init__(self, path: Path):
        self.path = path.resolve()
        self.secrets, self.installation = self.path / "secrets", self.path / "installation"
        self.artifacts, self.logs, self.backups = self.path / "artifacts", self.path / "logs", self.path / "backups"
        self.env, self.worker, self.stop_file = self.path / "platform.env", self.path / "worker.json", self.path / "worker.stop"
        self.registry, self.workspace = self.installation / "targets.json", self.path / "workspace"

    @property
    def settings(self) -> dict[str, str]:
        if not self.env.exists():
            raise Stop("the platform is not set up yet; run: .\\platform.ps1 setup")
        lines = (line.partition("=") for line in self.env.read_text(encoding="utf-8").splitlines() if "=" in line)
        return {name.strip(): value.strip() for name, _, value in lines if not name.startswith("#")}

    @property
    def project(self) -> str:
        return "autoimmune-" + hashlib.sha256(str(self.path).lower().encode()).hexdigest()[:8]

    def compose(self, *args: str, timeout: float = 120, **options):
        files = ["-f", str(REPO / "compose.yaml")]
        if self.settings.get("AUTOIMMUNE_TLS_CERTIFICATE"):
            files += ["-f", str(REPO / "deploy" / "compose.tls.yaml")]
        return run(["docker", "compose", "--project-name", self.project, "--project-directory", str(REPO), "--env-file",
                    str(self.env), *files, *args], timeout=timeout, **options)

    def runtime_url(self) -> str:
        from pipeline.persistence import installation_url
        return installation_url(self.path)

    def database(self):
        from pipeline.persistence import Persistence
        return Persistence(self.runtime_url(), 2)

    def environment(self) -> dict[str, str]:
        return {**os.environ, "AUTOIMMUNE_DATABASE_URL": self.runtime_url()}


# --------------------------------------------------------------------------- check and setup

def check(home: Home) -> list[str]:
    """Problems that keep the platform from working on this computer; empty when there are none."""
    problems = []
    if sys.version_info[:2] != (3, 12):
        problems.append(f"Python 3.12 is needed, this is {sys.version_info.major}.{sys.version_info.minor}")
    for module, package in (("fastapi", "fastapi"), ("psycopg", "psycopg"), ("psycopg_pool", "psycopg-pool")):
        try:
            __import__(module)
        except ImportError:
            problems.append(f"the Python package {package} is missing: pip install -r requirements-platform.txt")
    if shutil.which("git") is None:
        problems.append("git is not on the PATH")
    try:
        run(["docker", "info", "--format", "{{.ServerVersion}}"], timeout=30)
        run(["docker", "compose", "version", "--short"], timeout=30)
    except Stop as exc:
        problems.append(f"Docker is not usable; start Docker Desktop and wait until it says it is running ({str(exc)[:160]})")
    return problems


def missing_for_java() -> list[str]:
    """What validating a Java patch needs and this computer lacks. The platform itself, and Python projects, work without it."""
    from pipeline.sandbox import M2_VOLUME, MAVEN_IMAGE

    missing = []
    if run(["docker", "image", "inspect", MAVEN_IMAGE], check=False).returncode:
        missing.append(f"the image {MAVEN_IMAGE}: python -m pipeline preflight --pull")
    if run(["docker", "volume", "inspect", M2_VOLUME], check=False).returncode:
        missing.append(f"the Maven cache {M2_VOLUME}: see Setup in README.md")
    return missing


def java_note(missing: list[str]) -> str:
    return "Java projects, including the demonstration, still need:\n- " + "\n- ".join(missing) if missing else ""


def _digest(image: str) -> str:
    """The immutable name of an image, downloaded first when it is not here."""
    from pipeline.docker_health import ADVICE, pull_timeout_s, with_retries

    inspect = ["docker", "image", "inspect", "--format", "{{index .RepoDigests 0}}", image]
    found = run(inspect, check=False)
    if found.returncode:
        say(f"downloading {image}")
        pulled, cause, _ = with_retries(
            lambda: run(["docker", "pull", "-q", image], timeout=pull_timeout_s(), check=False), log=say)
        if cause is not None:
            raise Stop(f"{image} could not be downloaded: {pulled.stderr.strip()[-300:]}\n{ADVICE[cause]}")
        found = run(inspect)
    return found.stdout.strip()


def _group() -> int:
    """The number by which containers see this user's group: 0 where Docker itself runs as this user."""
    try:
        daemon = run(["docker", "info", "--format", "{{.OperatingSystem}} {{json .SecurityOptions}}"], check=False).stdout
    except Stop:
        daemon = ""
    return 0 if "Docker Desktop" in daemon or "name=rootless" in daemon else os.getgid()


def share(home: Home) -> None:
    """Linux: let this user's group, and so the containers, read the registry and the patch store, and nobody else.
    Docker Desktop on Windows does not look at modes."""
    if os.name != "posix":
        return
    for top in (home.installation, home.artifacts):
        for path in (top, *top.rglob("*")):
            if not path.is_symlink():
                path.chmod((path.stat().st_mode | (0o050 if path.is_dir() else 0o040)) & 0o770)


def write_settings(home: Home, args) -> None:
    for directory in (home.secrets, home.installation, home.artifacts, home.logs, home.backups):
        directory.mkdir(parents=True, exist_ok=True)
    if os.name == "posix":                                             # Docker mounts the files themselves, so the
        home.path.chmod(0o711)                                         # directory above a secret can stay closed
        for directory in (home.secrets, home.logs, home.backups):
            directory.chmod(0o700)
    for name in ("postgres_password", "runtime_password"):             # an existing database keeps its passwords
        if not (home.secrets / name).exists():
            (home.secrets / name).write_text(secrets.token_urlsafe(32))
    admin, runtime = ((home.secrets / name).read_text().strip() for name in ("postgres_password", "runtime_password"))
    (home.secrets / "migration_url").write_text(f"postgresql+psycopg://postgres:{admin}@postgres:5432/{DATABASE}")
    (home.secrets / "runtime_url").write_text(f"postgresql+psycopg://{LOGIN}:{runtime}@postgres:5432/{DATABASE}")
    for name, mode in SECRETS.items():
        (home.secrets / name).chmod(mode)
    if not home.registry.exists():
        home.registry.write_text("[]\n", encoding="utf-8")
    before = home.settings if home.env.exists() else {}                # running setup again keeps what was chosen
    values = {"AUTOIMMUNE_WEB_PORT": args.web_port or before.get("AUTOIMMUNE_WEB_PORT", 8080),
              "AUTOIMMUNE_POSTGRES_PORT": args.postgres_port or before.get("AUTOIMMUNE_POSTGRES_PORT", 15432),
              "AUTOIMMUNE_INSTALLATION": home.installation.as_posix(), "AUTOIMMUNE_ARTIFACTS": home.artifacts.as_posix(),
              "AUTOIMMUNE_SECRETS": home.secrets.as_posix(), **{name: _digest(image) for name, image in IMAGES.items()}}
    if os.name == "posix":
        values["AUTOIMMUNE_GID"] = _group()
    tls = {} if args.no_tls else {name: before[name] for name in TLS if name in before}
    if args.tls_certificate or args.tls_key:
        if not (args.tls_certificate and args.tls_key):
            raise Stop("TLS needs both --tls-certificate and --tls-key")
        tls |= {"AUTOIMMUNE_TLS_CERTIFICATE": args.tls_certificate.resolve(strict=True).as_posix(),
                "AUTOIMMUNE_TLS_KEY": args.tls_key.resolve(strict=True).as_posix()}
    if tls:
        values |= {**tls, "AUTOIMMUNE_HTTPS_PORT": args.https_port or tls.get("AUTOIMMUNE_HTTPS_PORT", 8443),
                   "AUTOIMMUNE_WEB_ADDRESS": args.address or tls.get("AUTOIMMUNE_WEB_ADDRESS", "127.0.0.1")}
    elif args.https_port or args.address:
        raise Stop("--https-port and --address need a certificate: add --tls-certificate and --tls-key")
    home.env.write_text("# Written by tools/platform_ctl.py setup. Image names are digests: setup resolves them again.\n"
                        + "".join(f"{name}={value}\n" for name, value in values.items()), encoding="utf-8")


def demo_project(home: Home, workspace: str) -> None:
    """order-service with fault F06 injected and its visible target test, as a target that can be released to the lab."""
    from pipeline import deploy, sandbox

    source = home.installation / "orders"
    if not (source / ".git").exists():
        source.mkdir(parents=True, exist_ok=True)
        run(["git", "init", "-q"], cwd=source)
        run(["git", "config", "core.autocrlf", "false"], cwd=source)
        for name in run(["git", "ls-files", "app"]).stdout.splitlines():
            (source / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(REPO / name, source / name)
        run(["git", "apply", str(REPO / "faults" / "F06" / "inject.diff")], cwd=source)
        test = "src/test/java/com/autoimmune/orders/F06TargetTest.java"
        shutil.copyfile(REPO / "faults" / "F06" / "target_test" / "F06TargetTest.java", source / "app" / test)
        run(["git", "add", "."], cwd=source)
        run(["git", "-c", "user.name=AutoImmune demo", "-c", "user.email=demo@example.invalid", "commit", "-qm",
             "order-service with fault F06"], cwd=source)
    runner = deploy.image_id(sandbox.MAVEN_IMAGE)
    if runner is None:
        raise Stop(f"{sandbox.MAVEN_IMAGE} is not on this computer; run: python -m pipeline preflight --pull")
    (home.installation / "orders-demo.json").write_text(json.dumps({
        "schema_version": 1, "slug": DEMO, "adapter": "java-maven", "revision": run(["git", "rev-parse", "HEAD"], cwd=source).stdout.strip(),
        "runner": runner, "license": "project-internal", "consent_ref": "local demonstration", "source_dir": "app",
        "production_roots": ["src/main/java/com/autoimmune/orders/"], "test": "com.autoimmune.orders.F06TargetTest"}, indent=2))
    before = json.loads(home.registry.read_bytes())
    entries = [e for e in before if e["manifest"] != "orders-demo.json"]
    known = [name for e in before if e["manifest"] == "orders-demo.json" for name in e.get("tenants", [])]
    entries.append({"manifest": "orders-demo.json", "approved_root": "orders", "release": {"environment": "order-service-lab"},
                    "tenants": sorted({*known, workspace})})
    home.registry.write_text(json.dumps(entries, indent=2), encoding="utf-8")    # UTF-8, as the worker reads it
    patches = home.path / "demo-patches"                               # the paths a pinned app/ source sees
    patches.mkdir(exist_ok=True)
    for candidate in (REPO / "faults" / "F06" / "candidates").glob("*.diff"):
        text = candidate.read_text(encoding="utf-8").replace("a/app/", "a/").replace("b/app/", "b/")
        (patches / candidate.name).write_text(text, encoding="utf-8", newline="\n")


def tenant(home: Home, slug: str | None = None) -> dict:
    """The named workspace, else the one setup recorded, else the only one. Never a guess between several."""
    from pipeline.admin import list_tenants

    found = list_tenants(home.database())
    if not found:
        raise Stop("there is no workspace; run: .\\platform.ps1 setup")
    recorded = home.workspace.read_text().strip() if home.workspace.exists() else None
    chosen = [t for t in found if (t["slug"] == slug if slug else str(t["id"]) == recorded if recorded else len(found) == 1)]
    if not chosen:
        raise Stop((f"there is no workspace {slug!r}" if slug else "the workspace that setup recorded is not in this database"
                    if recorded else "there are several workspaces") + "; choose one with --workspace (setup records it): "
                   + ", ".join(t["slug"] for t in found))
    return chosen[0]


def setup(home: Home, args) -> int:
    from pipeline import admin
    from pipeline.credentials import create_credential
    from pipeline.projects import register_project
    from pipeline.worker import read_registry

    problems = check(home)
    if args.demo and not problems:                     # before the build, not after it
        problems = [m for m in missing_for_java() if m.startswith("the image")]
    if problems:
        raise Stop("this computer is not ready:\n- " + "\n- ".join(problems))
    write_settings(home, args)
    say("building the services (a few minutes the first time)")
    home.compose("build", timeout=1800)
    say("starting the database and preparing its tables")
    home.compose("up", "-d", "--wait", "postgres", timeout=300)
    home.compose("run", "--rm", "migrate", timeout=300)
    database = home.database()
    existing = {t["slug"] for t in admin.list_tenants(database)}
    name = args.workspace or (None if existing else "local")
    if name and name not in existing:
        admin.create_tenant(database, name)
    workspace = tenant(home, name)
    home.workspace.write_text(str(workspace["id"]))
    issued = {}
    if args.demo:
        demo_project(home, workspace["slug"])
        register_project(database, workspace["id"], read_registry(home.registry)[DEMO])
        issued = {role: create_credential(database, workspace["id"], role=role, subject=name, label="demonstration", days=args.days)
                  for role, name in (("admin", "ada"), ("operator", "omar"), ("reviewer", "rita"))}
    share(home)
    say(f"ready. Workspace: {workspace['slug']}. Start it with: .\\platform.ps1 start")
    if issued:
        say("\nSign-in tokens, shown only now (issue others with: .\\platform.ps1 token --role ... --subject ...):")
        for role, credential in issued.items():
            say(f"  {role:9} {credential['token']}")
        say(f"\nPatches to try are in {home.path / 'demo-patches'}")
    if note := java_note(missing_for_java()):
        say("\n" + note)
    return 0


# --------------------------------------------------------------------------- start, stop, status

def worker_alive(home: Home) -> int | None:
    """The process id of this installation's worker, checked against its command line: a number can be reused."""
    if not home.worker.exists():
        return None
    pid = json.loads(home.worker.read_text())["pid"]
    if os.name == "nt":
        asked = run(["powershell", "-NoProfile", "-Command", "$ErrorActionPreference = 'Stop'; "
                     f"(Get-CimInstance Win32_Process -Filter 'ProcessId={int(pid)}').CommandLine"], check=False)
        if asked.returncode:                                           # no answer is not the answer "no worker"
            raise Stop("Windows did not say whether the worker runs; try again")
        shown = asked.stdout
    else:
        shown = run(["ps", "-o", "args=", "-p", str(int(pid))], check=False).stdout
    return pid if "pipeline.worker" in shown and str(home.artifacts) in shown else None


def served(home: Home) -> str | None:
    """The workspace of the recorded worker. One worker serves one workspace, not always the one that setup recorded."""
    return json.loads(home.worker.read_text()).get("workspace") if home.worker.exists() else None


def start_worker(home: Home, workspace: dict) -> int:
    alive = worker_alive(home)
    projects = hashlib.sha256(home.registry.read_bytes()).hexdigest()
    if alive:
        if home.stop_file.exists():
            raise Stop("the worker is still finishing its last job after a stop; run .\\platform.ps1 start again when it has ended")
        now = json.loads(home.worker.read_text())
        if now.get("workspace", workspace["slug"]) != workspace["slug"]:
            raise Stop(f"the worker already runs, for workspace {now['workspace']}; stop it first with: .\\platform.ps1 stop")
        if now.get("projects", projects) != projects:                  # the worker and the API read the list when they start
            raise Stop("the list of projects changed after the platform started; run .\\platform.ps1 stop and then start")
        return alive
    home.stop_file.unlink(missing_ok=True)
    detached: dict = {"start_new_session": True}
    if sys.platform == "win32":
        detached = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
    with (home.logs / "worker.log").open("a", encoding="utf-8") as log:
        process = subprocess.Popen(
            [sys.executable, "-m", "pipeline.worker", "--tenant", str(workspace["id"]), "--registry", str(home.registry),
             "--artifact-root", str(home.artifacts), "--stop-file", str(home.stop_file)],
            cwd=REPO, env=home.environment(), stdin=subprocess.DEVNULL, stdout=log, stderr=log, **detached)
    home.worker.write_text(json.dumps({"pid": process.pid, "workspace": workspace["slug"], "projects": projects,
                                       "started_at": datetime.now(timezone.utc).isoformat()}))
    time.sleep(2)
    if process.poll() is not None:
        raise Stop(f"the worker ended at once; see {home.logs / 'worker.log'}")
    return process.pid


def address(home: Home) -> str:
    settings = home.settings
    if settings.get("AUTOIMMUNE_TLS_CERTIFICATE"):
        listens = settings.get("AUTOIMMUNE_WEB_ADDRESS", "127.0.0.1")
        return f"https://{'127.0.0.1' if listens == '0.0.0.0' else listens}:{settings['AUTOIMMUNE_HTTPS_PORT']}"
    return f"http://127.0.0.1:{settings['AUTOIMMUNE_WEB_PORT']}"


def answers(url: str) -> int:
    import ssl

    try:
        with urllib.request.urlopen(url, timeout=5, context=ssl._create_unverified_context() if url.startswith("https") else None) as reply:
            return reply.status                                        # an address of this computer: this asks who answers, it sends nothing
    except urllib.error.HTTPError as exc:
        return exc.code
    except OSError:
        return 0


def wait_for_docker(seconds: float) -> None:
    """After a sign-in Docker Desktop needs a few minutes; until then every call fails."""
    if shutil.which("docker") is None:
        raise Stop("docker is not installed or not on the PATH")
    until = time.monotonic() + seconds
    while True:
        try:
            run(["docker", "info", "--format", "{{.ServerVersion}}"], timeout=30)
            return
        except Stop as exc:
            if time.monotonic() >= until:
                raise Stop(f"Docker did not answer within {seconds:.0f} s; start Docker Desktop, then run .\\platform.ps1 start "
                           f"({str(exc)[-160:]})") from None
        time.sleep(5)


def start(home: Home, args) -> int:
    if args.wait_docker:
        wait_for_docker(args.wait_docker)
    home.compose("up", "-d", "--wait", timeout=600)
    workspace = tenant(home, args.workspace)
    pid = None if args.no_worker else start_worker(home, workspace)
    if answers(f"{address(home)}/v1/session") != 401:                  # the API answered, and refused a request without a session
        raise Stop("the services started but the console does not reach the API; see: .\\platform.ps1 logs")
    say(f"running: {address(home)}/operations for workspace {workspace['slug']}"
        + (f" (worker process {pid})" if pid else " (no worker: queued work waits)"))
    return 0


def autostart(home: Home, args) -> int:
    """One file in this Windows user's Startup folder: they can see it, read it and delete it. No service, no administrator."""
    if os.name != "nt":
        raise Stop("autostart works on Windows only. Elsewhere let your service manager call: "
                   "python -m tools.platform_ctl start --wait-docker 900")
    file = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Startup" / f"{home.project}.cmd"
    if args.state == "on":
        assert home.settings                                           # says so when the platform is not set up yet
        tool = f'"{sys.executable}" -m tools.platform_ctl --home "{home.path}"'.replace("%", "%%")
        text = ["@echo off", "rem Written by AutoImmune: platform.ps1 autostart off removes this file.", "chcp 65001 >nul",
                'if not "%1"=="run" (start "AutoImmune platform" /min "%~f0" run & exit /b)',
                f'cd /d "{REPO}"'.replace("%", "%%"),
                f"{tool} start --wait-docker 900", f"{tool} watch --restart-worker", "if errorlevel 1 pause", "exit"]
        file.write_bytes(("\r\n".join(text) + "\r\n").encode("utf-8"))
    elif args.state == "off":
        file.unlink(missing_ok=True)
    say(f"the platform starts when you sign in to Windows, in a minimised window ({file})" if file.exists() else
        "the platform does not start by itself")
    if file.exists():
        say("Docker Desktop must do the same: Settings, General, \"Start Docker Desktop when you sign in\"")
    return 0


def stop_worker(home: Home, wait_s: float) -> bool:
    if worker_alive(home) is None:
        home.worker.unlink(missing_ok=True)
        return True
    home.stop_file.touch()
    deadline = time.monotonic() + wait_s
    while time.monotonic() < deadline:
        time.sleep(1)
        if worker_alive(home) is None:
            home.worker.unlink(missing_ok=True)
            return True
    return False


def stop(home: Home, args) -> int:
    if not stop_worker(home, args.wait):
        say(f"the worker is still finishing a job and ends afterwards. The services stay up; run stop again, or wait longer with --wait {int(args.wait * 4)}")
        return 1
    home.compose("stop", timeout=180)
    say("stopped. All data is kept; start again with: .\\platform.ps1 start")
    return 0


def container_problems(rows: list[dict]) -> dict[str, str]:
    states = {row["Service"]: (row["State"], row.get("Health") or "") for row in rows}
    found = {}
    for name in ("postgres", "api", "web"):
        state, health = states.get(name, ("missing", ""))
        if state != "running" or health == "unhealthy":
            found[name] = f"the container is {health if state == 'running' else state}"
    return found


def lab_problem() -> str | None:
    """Nothing starts the deployed service again after a restart of the computer. None as well when there is none yet."""
    if run(["docker", "inspect", "--format", "{{.State.Running}}", "autoimmune-app"], check=False).stdout.strip() != "false":
        return None
    return ("autoimmune-app is stopped, so no release can start. Remove it (docker rm -f autoimmune-app), then run: "
            "python -m pipeline baseline")


def status(home: Home, args) -> int:
    from pipeline.admin import list_tenants, verify
    from pipeline.history import platform_status

    no_worker = getattr(args, "no_worker", False)
    rows = [json.loads(line) for line in home.compose("ps", "-a", "--format", "json").stdout.splitlines() if line.strip()]
    for row in rows:
        say(f"  {row['Service']:9} {row['State']:8} {row.get('Health') or ''}")
    pid = worker_alive(home)
    serves = served(home) if pid else None
    say(f"  {'worker':9} " + (f"running  process {pid}" + (f" for workspace {serves}" if serves else "") if pid else "not running"))
    if not any(row["Service"] == "postgres" and row["State"] == "running" for row in rows):
        say("  PROBLEM   the platform is stopped, so nothing was checked. Start it with: .\\platform.ps1 start")
        return 1
    code = answers(address(home) + "/v1/session")
    say(f"  {'console':9} {address(home)} answers {code or 'nothing'} (401 is right: nobody is signed in)")
    try:
        database = home.database()
        result = verify(database, home.registry if json.loads(home.registry.read_bytes()) else None, home.artifacts)
        checks = [item for item in result["checks"] if item["name"] != "worker"]    # that one asks for a worker in every workspace
        try:
            mine = tenant(home, serves)
            say(f"  {'workspace':9} {mine['slug']}")
        except Stop as exc:
            checks.insert(0, {"name": "workspace", "ok": False, "detail": str(exc)})
        else:
            if not no_worker:
                alive = pid is not None and platform_status(database, mine["id"])["worker_alive"]
                checks.append({"name": "worker", "ok": alive, "detail": f"reports to the database for workspace {mine['slug']}" if alive
                               else "the process runs but does not report to the database" if pid else "no worker runs; queued work waits"})
        others = [t["slug"] for t in list_tenants(database) if t["slug"] != serves] if serves else []
    except Exception as exc:
        raise Stop(f"the database cannot be reached: {type(exc).__name__}") from None
    down = container_problems(rows)
    if code != 401:
        down["console"] = f"{address(home)} answers {code or 'nothing'}"
    if stopped := lab_problem():
        down["lab"] = stopped
    checks += [{"name": name, "ok": False, "detail": text} for name, text in down.items()]
    for item in checks:
        say(f"  {'ok' if item['ok'] else 'PROBLEM':9} {item['name']}: {item['detail']}")
    if no_worker:
        say("  skipped   worker: started without one")
    if others:
        say(f"  note      one worker serves one workspace; work queued in {', '.join(others)} waits")
    return 0 if all(item["ok"] for item in checks) else 1


def logs(home: Home, args) -> int:
    say(home.compose("logs", "--no-color", "--tail", str(args.lines)).stdout)
    file = home.logs / "worker.log"
    if file.exists():
        say("worker:\n" + "\n".join(file.read_text(encoding="utf-8", errors="replace").splitlines()[-args.lines:]))
    return 0


def token(home: Home, args) -> int:
    from pipeline.credentials import create_credential

    workspace = tenant(home, args.workspace)
    made = create_credential(home.database(), workspace["id"], role=args.role, subject=args.subject, label="platform_ctl", days=args.days)
    say(f"{made['token']}\n(for workspace {workspace['slug']}; shown only now; it ends {made['expires_at'][:10]}; revoke it with: "
        f".\\platform.ps1 token-revoke {made['id']})")
    return 0


def token_list(home: Home, args) -> int:
    from pipeline.credentials import list_credentials

    workspace = tenant(home, args.workspace)
    say(f"tokens of workspace {workspace['slug']}, without their value:")
    for row in list_credentials(home.database(), workspace["id"]):
        state = "revoked" if row["revoked_at"] else "valid until" if row["active"] else "ended"
        say(f"  {row['id']}  {row['role']:9} {row['subject'] or '-':20} {state}"
            + ("" if row["revoked_at"] else f" {row['expires_at']:%Y-%m-%d}"))
    return 0


def token_revoke(home: Home, args) -> int:
    from pipeline.credentials import revoke_credential

    workspace = tenant(home, args.workspace)
    if not revoke_credential(home.database(), workspace["id"], args.id):
        raise Stop(f"workspace {workspace['slug']} has no valid token with this ID; see: .\\platform.ps1 token-list")
    say("revoked. It no longer signs anybody in, and its browser sessions have ended")
    return 0


# --------------------------------------------------------------------------- watch

def problems(home: Home, *, no_worker: bool = False, backup_days: float = 7) -> dict[str, str]:
    """What is wrong now, by name. Every part is asked on its own, so one that is down hides none of the others, and
    nothing here goes through the API: it could not report its own end."""
    from pipeline.admin import verify
    from pipeline.history import platform_status

    found: dict[str, str] = {}

    def services() -> None:
        rows = [json.loads(line) for line in home.compose("ps", "-a", "--format", "json").stdout.splitlines() if line.strip()]
        found.update(container_problems(rows))

    def console() -> None:
        if (code := answers(address(home) + "/v1/session")) != 401:    # 401: the API answered, and nobody is signed in
            found["console"] = f"{address(home)} answers {code or 'nothing'}"

    def database() -> None:
        database = home.database()
        for item in verify(database, home.registry if json.loads(home.registry.read_bytes()) else None, home.artifacts)["checks"]:
            if not item["ok"] and item["name"] != "worker":            # that one asks for a worker in every workspace
                found[item["name"]] = item["detail"]
        if not no_worker and worker_alive(home) and not platform_status(database, tenant(home, served(home))["id"])["worker_alive"]:
            found["worker"] = "the process runs but no longer reports to the database"

    def worker() -> None:
        if not no_worker and worker_alive(home) is None:
            found["worker"] = "the process is not running; queued work waits"

    def lab() -> None:
        if stopped := lab_problem():
            found["lab"] = stopped

    def disk() -> None:
        if (free := shutil.disk_usage(home.path).free) < DISK_FREE:
            found["disk"] = f"only {free / 2**30:.1f} GB free"

    def backups() -> None:
        ages = [(time.time() - path.stat().st_mtime) / 86400 for path in home.backups.glob("*.tar")]
        if backup_days and (not ages or min(ages) > backup_days):
            found["backup"] = f"the newest one is {min(ages):.0f} days old" if ages else "there is none yet"

    for name, ask in (("docker", services), ("console", console), ("database", database), ("worker", worker),
                      ("lab", lab), ("disk", disk), ("backup", backups)):
        try:
            ask()
        except Exception as exc:
            found[name] = f"{type(exc).__name__}: {str(exc).strip()[-200:]}"
    return found


def tell(home: Home, text: str, found: dict[str, str]) -> bool:
    """Write one line to the screen and logs/alerts.log, and send it to AUTOIMMUNE_ALERT_URL when that is set. The
    address is a secret (whoever knows it can post there), so it is never written anywhere."""
    line = f"{datetime.now().astimezone().isoformat(timespec='seconds')}  {text}"
    sent, url = True, os.environ.get("AUTOIMMUNE_ALERT_URL")
    if url:
        body = json.dumps({"text": f"AutoImmune: {text}", "problems": found}).encode()     # "text": Slack, Teams, Mattermost
        try:
            urllib.request.urlopen(urllib.request.Request(url, body, {"Content-Type": "application/json"}), timeout=10).close()
        except (OSError, ValueError) as exc:
            sent, line = False, f"{line}  (not delivered: {type(exc).__name__})"
    say(line)
    with (home.logs / "alerts.log").open("a", encoding="utf-8") as log:
        log.write(line + "\n")
    return sent


def watch(home: Home, args) -> int:
    """Repeat the checks and tell somebody when the answer changes. A problem counts when two checks in a row find it.
    --once is one check of a scheduled task: what the last one told and when a worker was restarted are kept in watch.json."""
    say(f"watching {address(home)} " + ("once" if args.once else f"every {args.every:.0f} s; stop with Ctrl+C")
        + f". Alerts go to {home.logs / 'alerts.log'}" + (" and to AUTOIMMUNE_ALERT_URL" if os.environ.get("AUTOIMMUNE_ALERT_URL") else ""))
    memory = home.logs / "watch.json"
    try:
        kept = json.loads(memory.read_text())
        restarts, last = [float(at) for at in kept["restarts"]], None if kept["told"] is None else set(map(str, kept["told"]))
    except (OSError, ValueError, KeyError, TypeError):                 # the first time, or not a file of ours
        restarts, last = [], None
    told: set[str] = last or set() if args.once else set()
    before: set[str] = set()
    silent = last is None or not args.once                             # nothing was said yet
    while True:
        found = problems(home, no_worker=args.no_worker, backup_days=args.backup_days)
        if args.restart_worker and "worker" in found:
            restarts = [at for at in restarts if 0 <= time.time() - at < 3600]
            bring_back(home, found, restarts)
        certain = set(found) if args.once else set(found) & (before | told)
        new, gone = certain - told, told - set(found)
        if new or gone or (silent and not found):
            parts = ["PROBLEM  " + "; ".join(f"{name}: {found[name]}" for name in sorted(new))] if new else []
            parts += [f"solved: {', '.join(sorted(gone))}"] if gone else []
            parts += ["everything works"] if not found else []
            if tell(home, " | ".join(parts), {name: found[name] for name in certain}):
                told, silent = certain, False                          # otherwise the next check says it again
        elif args.once:                                                # on the screen only: it was told before
            say("no change: " + ("; ".join(f"{name}: {found[name]}" for name in sorted(found)) or "everything works"))
        memory.write_text(json.dumps({"told": None if silent else sorted(told), "restarts": restarts}))
        if args.once:
            return 1 if found else 0
        before = set(found)
        time.sleep(args.every)


def bring_back(home: Home, found: dict[str, str], restarts: list[float]) -> None:
    """Start a worker that ended by itself: worker.json is there (`stop` removes it) and nobody asked the worker to end."""
    if not home.worker.exists() or home.stop_file.exists() or "database" in found or len(restarts) >= RESTARTS:
        return
    try:
        if worker_alive(home) is not None:
            return
        restarts.append(time.time())
        pid = start_worker(home, tenant(home, served(home)))
    except Stop as exc:
        found["worker"] = f"it ended and does not start: {exc}"
    else:
        del found["worker"]
        tell(home, f"the worker had ended and was started again (process {pid}, {len(restarts)} of at most {RESTARTS} this hour)", found)


# --------------------------------------------------------------------------- backup and restore

def psql(home: Home, sql: str, database: str = DATABASE) -> str:
    return home.compose("exec", "-T", "postgres", "psql", "-U", "postgres", "-d", database, "-v", "ON_ERROR_STOP=1", "-Atc", sql).stdout.strip()


def counts(home: Home, database: str) -> dict[str, int]:
    tables = psql(home, "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY 1", database).splitlines()
    query = " UNION ALL ".join(f"SELECT '{t}', count(*) FROM \"{t}\"" for t in tables)
    return {name: int(n) for name, n in (line.split("|") for line in psql(home, query, database).splitlines())} if tables else {}


def _load(home: Home, dump: Path, database: str) -> None:
    inside = f"/tmp/{secrets.token_hex(8)}.dump"
    home.compose("cp", str(dump), f"postgres:{inside}", timeout=600)
    try:
        psql(home, f'CREATE DATABASE "{database}"', "postgres")
        home.compose("exec", "-T", "postgres", "pg_restore", "-U", "postgres", "--exit-on-error", "-d", database, inside, timeout=1800)
    finally:
        home.compose("exec", "-T", "-u", "root", "postgres", "rm", "-f", inside, check=False)


def _extract(archive: Path, into: Path) -> dict:
    """Unpack a backup and check every file against the digests recorded in it."""
    try:
        with tarfile.open(archive) as tar:
            tar.extractall(into, filter="data")
        manifest = json.loads((into / "manifest.json").read_text())
        for name, digest in manifest["sha256"].items():
            if hashlib.sha256((into / name).read_bytes()).hexdigest() != digest:
                raise Stop(f"the backup is damaged: {name} does not match its digest")
    except (tarfile.TarError, EOFError, FileNotFoundError, ValueError, KeyError) as exc:
        raise Stop(f"{archive.name} is damaged, incomplete or no backup: {exc}") from None
    return manifest


def _prove(home: Home, archive: Path) -> dict:
    """Restore a backup into a database made for this check, compare every table, and remove that database again."""
    trial = f"restore_check_{secrets.token_hex(4)}"
    with tempfile.TemporaryDirectory(prefix="autoimmune-restore-") as tmp:
        manifest = _extract(archive, Path(tmp))
        try:
            _load(home, Path(tmp) / "database.dump", trial)
            found = counts(home, trial)
        finally:
            psql(home, f'DROP DATABASE IF EXISTS "{trial}"', "postgres")
    if found != manifest["rows"]:
        raise Stop("the restored database differs from the backed-up one: "
                   + json.dumps({k: (manifest["rows"].get(k), found.get(k)) for k in {*manifest["rows"], *found}
                                 if manifest["rows"].get(k) != found.get(k)}))
    return manifest


def backup(home: Home, args) -> int:
    name = f"autoimmune-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}"
    target = home.backups / f"{name}.tar"                              # a backup has this name only once it is proven
    partial = target.with_suffix(".partial")
    inside = f"/tmp/{secrets.token_hex(8)}.dump"
    home.compose("up", "-d", "--wait", "postgres", timeout=300)          # after a stop or a crash the database is down
    with tempfile.TemporaryDirectory(prefix="autoimmune-backup-") as tmp:
        root = Path(tmp)
        try:
            # One snapshot for the dump and the counts, so that rows written meanwhile cannot make them differ.
            script = (f"psql -U postgres -d {DATABASE} -v ON_ERROR_STOP=1 -At <<'SQL'\nBEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;\n"
                      "SELECT pg_export_snapshot() AS s \\gset\n"
                      f"\\setenv SNAP :s\n\\! pg_dump -U postgres -Fc --snapshot=$SNAP -f {inside} {DATABASE} || touch {inside}.failed\n"
                      "SELECT format('SELECT %L, count(*) FROM %I', tablename, tablename) FROM pg_tables WHERE schemaname='public' ORDER BY 1 \\gexec\n"
                      "COMMIT;\nSQL\ntest ! -e " + inside + ".failed")
            rows = home.compose("exec", "-T", "postgres", "sh", "-c", script, timeout=1800).stdout.splitlines()
            home.compose("cp", f"postgres:{inside}", str(root / "database.dump"), timeout=600)
        finally:
            home.compose("exec", "-T", "-u", "root", "postgres", "rm", "-f", inside, f"{inside}.failed", check=False)
        if any(home.artifacts.iterdir()):
            shutil.copytree(home.artifacts, root / "artifacts", ignore=shutil.ignore_patterns(".writing-*"))   # half a file
        shutil.copytree(home.installation, root / "installation")
        files = [p for p in sorted(root.rglob("*")) if p.is_file()]
        manifest: dict = {"created_at": datetime.now(timezone.utc).isoformat(), "migration": psql(home, "SELECT version_num FROM alembic_version"),
                    "rows": {n: int(c) for n, c in (line.split("|") for line in rows if "|" in line)},
                    "sha256": {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}}
        (root / "manifest.json").write_text(json.dumps(manifest, indent=2))
        partial.touch(mode=0o600)                                      # from the start: it holds every patch and record
        with tarfile.open(partial, "w") as tar:
            for path in sorted(root.iterdir()):
                tar.add(path, path.name)
    try:
        _prove(home, partial)
    except BaseException:
        say(f"this backup did not pass its check. It is kept as {partial}, but do not rely on it")
        raise
    partial.replace(target)
    say(f"{target}\n{sum(manifest['rows'].values())} rows in {len(manifest['rows'])} tables; restored once into a temporary "
        "database and every table matched.\nIt holds patches, records and token digests, no passwords. Keep it private, and copy it to another disk.")
    return 0


def _close_access(home: Home, current: str, restored: str) -> tuple[int, int]:
    """A backup brings back tokens that were revoked after it was made, and sessions that have ended. Revoke those tokens
    again, as recorded in the current database, and end every session: (tokens, sessions)."""
    revoked = psql(home, "SELECT id, revoked_at FROM credential WHERE revoked_at IS NOT NULL", current).splitlines()
    again = 0
    for start in range(0, len(revoked), 200):
        rows = ",".join("('{}'::uuid,'{}'::timestamptz)".format(*line.split("|")) for line in revoked[start:start + 200])
        again += int(psql(home, f"""WITH again AS (UPDATE credential c SET revoked_at=k.at FROM (VALUES {rows}) k(id, at)
                                    WHERE c.id=k.id AND c.revoked_at IS NULL RETURNING 1) SELECT count(*) FROM again""", restored))
    ended = psql(home, "WITH ended AS (UPDATE api_session SET revoked_at=now() WHERE revoked_at IS NULL RETURNING 1) "
                       "SELECT count(*) FROM ended", restored)
    return again, int(ended)


def _add_missing(source: Path, target: Path) -> tuple[list[str], list[str]]:
    """Copy the files that target lacks: (added, different). A file that exists there is never overwritten."""
    added, different = [], []
    for path in sorted(p for p in source.rglob("*") if p.is_file()):
        name = path.relative_to(source)
        if not os.path.lexists(target / name):
            (target / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target / name)
            added.append(name.as_posix())
        elif not (target / name).is_file() or (target / name).read_bytes() != path.read_bytes():
            different.append(name.as_posix())
    return added, different


def _names(files: list[str]) -> str:
    return ", ".join(files[:8]) + (f" and {len(files) - 8} more" if len(files) > 8 else "")


def _swap(home: Home, ready: str, kept: str) -> None:
    """The restored database takes the place of the current one, which is kept: both or neither."""
    psql(home, f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname IN ('{DATABASE}','{ready}')", "postgres")
    psql(home, f'BEGIN; ALTER DATABASE "{DATABASE}" RENAME TO "{kept}"; ALTER DATABASE "{ready}" RENAME TO "{DATABASE}"; COMMIT', "postgres")


def _give_up(home: Home, ready: str, kept: str) -> None:
    """After a restore that did not finish: remove the prepared copy and say which database is in place."""
    try:
        if psql(home, f"SELECT 1 FROM pg_database WHERE datname='{kept}'", "postgres"):
            say(f"the backup is in place; the replaced database is kept as {kept}")
        else:
            psql(home, f'DROP DATABASE IF EXISTS "{ready}" WITH (FORCE)', "postgres")
            say("the backup was not put in place; the database is as it was before")
    except (Stop, KeyboardInterrupt):
        say(f"the database could not be asked how far this came. If it has one named {kept}, the backup is in place; "
            f"otherwise nothing was replaced, and {ready} is an unfinished copy")
    say("The services were stopped. Start them with: .\\platform.ps1 start")


def restore(home: Home, args) -> int:
    archive = args.file.resolve(strict=True)
    home.compose("up", "-d", "--wait", "postgres", timeout=300)
    manifest = _prove(home, archive)
    say(f"the backup of {manifest['created_at'][:19]} is complete and restores")
    if not args.yes:
        say("nothing was changed. To put it in place, run the same command with --yes; the current database is kept under another name.")
        return 0
    stamp = f"{datetime.now(timezone.utc):%Y%m%d%H%M%S}"
    kept, ready = f"{DATABASE}_before_{stamp}", f"{DATABASE}_restored_{stamp}"
    with tempfile.TemporaryDirectory(prefix="autoimmune-restore-") as tmp:
        root = Path(tmp)
        _extract(archive, root)                                        # before anything stops: the disk may be too small
        if not stop_worker(home, 60):
            raise Stop("the worker is still working and ends after this job; no data was changed. Run restore again then")
        home.compose("stop", "web", "api", timeout=120)
        # The backup is prepared in a database of its own. The current one is untouched until both change names in one
        # step, so an interruption at any moment (Ctrl+C, a power cut) leaves one complete database in place.
        try:
            _load(home, root / "database.dump", ready)
            home.compose("run", "--rm", "migrate", "python", "-m", "pipeline", "admin", "setup-db", "--database", ready,
                         timeout=300)                                  # an older backup is brought to today's tables
            revoked, ended = _close_access(home, DATABASE, ready)
            files = [(folder, *_add_missing(root / folder.name, folder)) for folder in (home.artifacts, home.installation)]
            _swap(home, ready, kept)
        except BaseException:
            _give_up(home, ready, kept)
            raise
    share(home)
    say(f"restored. {revoked} token(s) revoked after the backup were revoked again, and {ended} open session(s) ended: "
        "everybody signs in again.")
    for folder, added, different in files:
        say(f"Brought back into {folder}: " + (_names(added) or "nothing, no file was missing"))
        if different:
            say(f"Kept in {folder}, although the backup has other content: {_names(different)}")
    say(f"The replaced database is kept as {kept}. Start again with: .\\platform.ps1 start")
    return 0


def _at_least_one(text: str) -> int:
    """`logs --lines 0` would print the whole worker log: [-0:] is the whole list."""
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog="platform.ps1", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    top.add_argument("--home", type=Path, default=Path(os.environ.get("AUTOIMMUNE_HOME", REPO / ".autoimmune")))
    commands = top.add_subparsers(dest="command", required=True)
    commands.add_parser("check")
    new = commands.add_parser("setup")
    new.add_argument("--demo", action="store_true", help="add order-service with fault F06 and issue three tokens")
    named = "the workspace to use instead of the one setup recorded"
    new.add_argument("--workspace", help="created when it is missing, and then used by start and token; default local, "
                                         "or the one setup used before")
    new.add_argument("--web-port", type=int, help="default 8080, or what setup used before")
    new.add_argument("--postgres-port", type=int, help="default 15432, or what setup used before")
    new.add_argument("--days", type=int, default=30, help="lifetime of the demonstration tokens")
    new.add_argument("--tls-certificate", type=Path, help="PEM chain; the console is then served over HTTPS only")
    new.add_argument("--tls-key", type=Path)
    new.add_argument("--no-tls", action="store_true", help="go back to plain HTTP on this computer")
    new.add_argument("--https-port", type=int, help="with TLS: default 8443, or what setup used before")
    new.add_argument("--address", help="with TLS: the address to listen on (0.0.0.0 for the network); default 127.0.0.1, or what setup used before")
    begin = commands.add_parser("start")
    begin.add_argument("--no-worker", action="store_true")
    begin.add_argument("--workspace", help=named)
    begin.add_argument("--wait-docker", type=float, default=0, metavar="SECONDS", help="wait until Docker answers")
    commands.add_parser("autostart").add_argument("state", nargs="?", choices=("on", "off"), help="without it: say which")
    end = commands.add_parser("stop")
    end.add_argument("--wait", type=float, default=30, help="seconds to wait for the worker's current job")
    commands.add_parser("status").add_argument("--no-worker", action="store_true", help="do not ask for a running worker")
    commands.add_parser("logs").add_argument("--lines", type=_at_least_one, default=40)
    guard = commands.add_parser("watch")
    guard.add_argument("--every", type=float, default=60, help="seconds between two checks")
    guard.add_argument("--once", action="store_true", help="check once; the exit code is 1 when something is wrong")
    guard.add_argument("--restart-worker", action="store_true", help=f"start a worker that ended by itself, at most {RESTARTS} times an hour")
    guard.add_argument("--no-worker", action="store_true", help="do not ask for a running worker")
    guard.add_argument("--backup-days", type=float, default=7, help="report when the newest backup is older; 0: never")
    issue = commands.add_parser("token")
    issue.add_argument("--role", required=True, choices=("admin", "operator", "reviewer", "reader"))
    issue.add_argument("--subject", required=True, help="the person; needed to request and approve")
    issue.add_argument("--days", type=int, default=30)
    issue.add_argument("--workspace", help=named)
    commands.add_parser("token-list").add_argument("--workspace", help=named)
    revoke = commands.add_parser("token-revoke")
    revoke.add_argument("id", type=UUID, help="from token-list")
    revoke.add_argument("--workspace", help=named)
    commands.add_parser("backup")
    back = commands.add_parser("restore")
    back.add_argument("file", type=Path)
    back.add_argument("--yes", action="store_true")
    return top


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    home = Home(args.home)
    try:
        if args.command == "check":
            problems = check(home)
            say("\n".join(f"- {p}" for p in problems) or "this computer has what the platform needs")
            if not problems and (note := java_note(missing_for_java())):
                say(note)
            return 1 if problems else 0
        return {"setup": setup, "start": start, "autostart": autostart, "stop": stop, "status": status, "logs": logs, "token": token,
                "watch": watch, "token-list": token_list, "token-revoke": token_revoke,
                "backup": backup, "restore": restore}[args.command](home, args)
    except KeyboardInterrupt:
        if args.command == "watch":                                    # the way to end it
            return 0
        print("INTERRUPTED: the command did not finish", file=sys.stderr)
        return 130
    except (Stop, ValueError, OSError) as exc:
        print(f"STOPPED: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
