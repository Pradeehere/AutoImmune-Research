"""The deployment files and the tool that runs the platform on one computer (tools/platform_ctl.py), without Docker."""

import argparse
import fnmatch
import hashlib
import http.server
import json
import os
import re
import subprocess
import tarfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from pipeline import worker
from pipeline.artifacts import ArtifactStore
from pipeline.persistence import installation_url, setting
from tools import platform_ctl

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def compose():
    return yaml.safe_load((REPO / "compose.yaml").read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- compose.yaml and the images

def test_services_run_without_privileges_and_without_the_docker_socket(compose):
    text = (REPO / "compose.yaml").read_text(encoding="utf-8")
    assert "docker.sock" not in text and "privileged" not in text.replace("no-new-privileges", "")
    for name in ("api", "web", "migrate"):
        service = compose["services"][name]
        assert service["read_only"] is True and service["cap_drop"] == ["ALL"], name
        assert service["security_opt"] == ["no-new-privileges:true"], name
    assert all("no-new-privileges:true" in s["security_opt"] for s in compose["services"].values())
    assert compose["networks"]["backend"] == {"internal": True}


def test_ports_are_loopback_only_and_the_api_publishes_none(compose):
    for name, service in compose["services"].items():
        assert all(str(port).startswith("127.0.0.1:") for port in service.get("ports", [])), name
    assert "ports" not in compose["services"]["api"]


def test_the_api_reads_the_registry_and_the_artifacts_but_writes_neither(compose):
    mounts = compose["services"]["api"]["volumes"]
    assert {m["target"] for m in mounts} == {"/installation", "/artifacts"} and all(m["read_only"] for m in mounts)


def test_the_api_has_no_way_out_and_only_a_network_with_a_way_out_publishes_a_port(compose):
    internal = {name for name, network in compose["networks"].items() if (network or {}).get("internal")}
    assert set(compose["services"]["api"]["networks"]) <= internal
    for name, service in compose["services"].items():
        assert bool(service.get("ports")) == bool(set(service["networks"]) - internal), name


def test_containers_with_their_own_user_read_the_private_files_through_the_operators_group(compose):
    """Every secret but PostgreSQL's (read there as root) is 0640, and the services that read files join that group."""
    tls = yaml.load((REPO / "deploy/compose.tls.yaml").read_text(encoding="utf-8").replace("!override", ""), yaml.SafeLoader)
    readers = {"api": compose["services"]["api"], "migrate": compose["services"]["migrate"], "web": tls["services"]["web"]}
    for name, service in readers.items():
        assert len(service["group_add"]) == 1 and service["group_add"][0].startswith("${AUTOIMMUNE_GID:-"), name
        assert all(platform_ctl.SECRETS.get(secret, 0o640) == 0o640 for secret in service["secrets"]), name
    assert set(platform_ctl.SECRETS) == set(compose["secrets"]) and platform_ctl.SECRETS["postgres_password"] == 0o600


def test_passwords_reach_the_containers_as_files_only(compose):
    for name, service in compose["services"].items():
        for variable in service.get("environment", {}):
            assert not re.search(r"PASSWORD|_URL|TOKEN|KEY", variable) or variable.endswith("_FILE"), (name, variable)


def test_the_build_context_holds_what_the_images_need():
    """The API recomputes decisions, so config/decision.yaml has to be in its image."""
    kept = [line[1:].strip() for line in (REPO / ".dockerignore").read_text(encoding="utf-8").splitlines() if line.startswith("!")]
    for path in ("config/decision.yaml", "config/semgrep.yml", "pipeline/api.py", "migrations/env.py", "alembic.ini",
                 "requirements.lock", "requirements-platform.txt", "deploy/web.conf", "deploy/nginx/site.conf",
                 "deploy/nginx/http.conf", "frontend/package.json"):
        assert any(fnmatch.fnmatch(path, pattern.replace("**", "*")) for pattern in kept), path
    for secret in (".env", ".autoimmune/secrets/runtime_url", "faults/F01/labels.json"):
        assert not any(fnmatch.fnmatch(secret, pattern.replace("**", "*")) for pattern in kept), secret


def test_the_web_server_sends_the_security_headers_and_allows_no_foreign_script():
    site = (REPO / "deploy/nginx/site.conf").read_text(encoding="utf-8")
    headers = dict(re.findall(r'^add_header (\S+) "?([^";]+(?:;[^"]*)?)"?(?: always)?;', site, re.M))
    policy = dict(part.strip().split(" ", 1) for part in headers["Content-Security-Policy"].split(";"))
    assert policy["script-src"] == "'self'" and policy["frame-ancestors"] == "'none'" and policy["object-src"] == "'none'"
    assert {"X-Content-Type-Options", "X-Frame-Options", "Referrer-Policy", "Permissions-Policy",
            "Strict-Transport-Security"} <= set(headers)
    # An add_header inside a location would silently drop every header above.
    assert not re.search(r"^\s+add_header", site, re.M)
    index = (REPO / "frontend/index.html").read_text(encoding="utf-8")
    assert not re.search(r"<script(?![^>]*\bsrc=)", index), "the policy blocks inline scripts"


def test_the_web_server_finds_the_api_again_after_it_moved():
    """nginx looks a name up once, at its start, unless it stands in a variable: an API container made anew under another
    address would be answered with 502, or by whatever container has the old address now."""
    site = (REPO / "deploy/nginx/site.conf").read_text(encoding="utf-8")
    assert re.search(r"^resolver 127\.0\.0\.11 valid=\d+s", site, re.M) and "set $api http://api:8000;" in site
    assert set(re.findall(r"proxy_pass ([^;]+);", site)) == {"$api"}


def test_tls_serves_nothing_in_the_clear():
    conf = (REPO / "deploy/web-tls.conf").read_text(encoding="utf-8")
    plain, secure = conf.split("server {")[1:]
    assert "return 308 https://" in plain and "include" not in plain
    assert "listen 8443 ssl" in secure and "TLSv1.2 TLSv1.3" in secure
    # The redirect names the port this host publishes, which only the start of the container knows.
    assert "https://$host$https_port$request_uri" in plain
    tls = (REPO / "deploy/compose.tls.yaml").read_text(encoding="utf-8")
    assert "$$https_port { default :$$AUTOIMMUNE_HTTPS_PORT; }" in tls and "AUTOIMMUNE_HTTPS_PORT: ${AUTOIMMUNE_HTTPS_PORT" in tls
    written = re.search(r"> (/run/\S+)", tls)[1]
    assert f"include {written};" in conf.split("server {")[0]


def test_the_installation_check_in_ci_skips_only_the_worker_it_did_not_start():
    jobs = yaml.safe_load((REPO / ".github/workflows/docker-checks.yml").read_text(encoding="utf-8"))["jobs"]
    commands = [line.strip().split("  #")[0].strip() for step in jobs["platform"]["steps"] for line in step.get("run", "").splitlines()]
    started = [n for n, line in enumerate(commands) if line.endswith("platform_ctl start --no-worker")]
    assert len(started) == 2 and all(commands[n + 1].endswith("platform_ctl status --no-worker") for n in started)
    assert not any("|| true" in line for line in commands)


# --------------------------------------------------------------------------- settings and the worker

def test_a_setting_can_come_from_a_mounted_file(tmp_path, monkeypatch):
    monkeypatch.delenv("AUTOIMMUNE_X", raising=False)
    with pytest.raises(KeyError):
        setting("AUTOIMMUNE_X")
    monkeypatch.setenv("AUTOIMMUNE_X", "from the variable")
    assert setting("AUTOIMMUNE_X") == "from the variable"
    (tmp_path / "x").write_text("from the file\n")
    monkeypatch.setenv("AUTOIMMUNE_X_FILE", str(tmp_path / "x"))
    assert setting("AUTOIMMUNE_X") == "from the file"


def test_the_worker_ends_after_its_current_job_when_asked(tmp_path, monkeypatch):
    stop, done = tmp_path / "stop", []

    def job(*_):
        done.append(1)
        stop.touch()
        return True
    monkeypatch.setattr(worker, "work_once", job)
    args = argparse.Namespace(once=False, stop_file=stop, tenant=None, artifact_root=tmp_path)
    assert worker._loop(args, None, None, {}, releasing=False) == 0 and done == [1]


# --------------------------------------------------------------------------- the tool

@pytest.fixture
def home(tmp_path):
    return platform_ctl.Home(tmp_path / "home")


def options(**changed):
    return SimpleNamespace(**{"web_port": 8080, "postgres_port": 15432, "tls_certificate": None, "tls_key": None, "no_tls": False,
                              "https_port": None, "address": None, **changed})


def test_setup_keeps_existing_passwords_and_writes_no_password_into_the_settings(home, monkeypatch):
    monkeypatch.setattr(platform_ctl, "_digest", lambda image: f"{image}@sha256:{'0' * 64}")
    platform_ctl.write_settings(home, options())
    first = {p.name: p.read_text() for p in home.secrets.iterdir()}
    assert len(first["runtime_password"]) >= 32 and first["runtime_password"] != first["postgres_password"]
    platform_ctl.write_settings(home, options(web_port=9000))
    assert {p.name: p.read_text() for p in home.secrets.iterdir()} == first
    text = home.env.read_text()
    assert home.settings["AUTOIMMUNE_WEB_PORT"] == "9000" and not any(value in text for value in first.values())
    needed = set(re.findall(r"\$\{(AUTOIMMUNE_\w+):\?", (REPO / "compose.yaml").read_text(encoding="utf-8")))
    assert needed <= set(home.settings)


def test_the_host_and_the_containers_use_the_same_login_and_database(home, monkeypatch):
    monkeypatch.setattr(platform_ctl, "_digest", lambda image: f"{image}@sha256:{'0' * 64}")
    platform_ctl.write_settings(home, options(postgres_port=15999))
    inside = (home.secrets / "runtime_url").read_text()
    assert home.runtime_url() == installation_url(home.path) == inside.replace("@postgres:5432/", "@127.0.0.1:15999/")


def docker_with(monkeypatch, pull, present=False):
    """`docker image inspect` finds an image once it was pulled; pull is the outcome of `docker pull`."""
    calls, there = [], [present]

    def run(command, *, check=True, **_):
        calls.append(command[1])
        if command[1] == "pull":
            there[0] = pull[0] == 0
            return subprocess.CompletedProcess(command, *pull)
        if there[0]:
            return subprocess.CompletedProcess(command, 0, "postgres@sha256:" + "a" * 64 + "\n", "")
        assert not check
        return subprocess.CompletedProcess(command, 1, "", "Error: No such image: postgres:17")
    monkeypatch.setattr(platform_ctl, "run", run)
    monkeypatch.setenv("AUTOIMMUNE_DOCKER_BACKOFF_S", "0")
    return calls


def test_an_image_that_is_not_here_is_downloaded_first(monkeypatch):
    calls = docker_with(monkeypatch, (0, "postgres:17\n", ""))
    assert platform_ctl._digest("postgres:17") == "postgres@sha256:" + "a" * 64
    assert calls == ["image", "pull", "image"]


@pytest.mark.parametrize("error, advice, pulls", [
    ("net/http: TLS handshake timeout", "The registry could not be reached", 3),
    ("toomanyrequests: You have reached your pull rate limit", "pull limit was reached", 1),
])
def test_a_failed_download_says_what_to_do(monkeypatch, error, advice, pulls):
    calls = docker_with(monkeypatch, (1, "", error))
    with pytest.raises(platform_ctl.Stop) as stopped:
        platform_ctl._digest("postgres:17")
    assert error in str(stopped.value) and advice in str(stopped.value) and "postgres:17" in str(stopped.value)
    assert calls.count("pull") == pulls


@pytest.mark.skipif(os.name != "posix", reason="Windows has no such modes; Docker Desktop does not look at them")
def test_only_the_operator_and_the_containers_can_read_the_private_files(home, monkeypatch):
    monkeypatch.setattr(platform_ctl, "_digest", lambda image: image)
    monkeypatch.setattr(platform_ctl, "_group", lambda: 4321)
    mode = lambda path: path.stat().st_mode & 0o777  # noqa: E731
    before = os.umask(0o022)
    try:
        platform_ctl.write_settings(home, options())
        (home.installation / "orders").mkdir()
        (home.installation / "orders" / "gradlew").write_text("#!/bin/sh\n")
        (home.installation / "orders" / "gradlew").chmod(0o755)
        os.umask(0o077)                                                # the strictest account
        ArtifactStore(home.artifacts / "tenant" / "runtime").put(b"patch")
        os.umask(0o022)
        platform_ctl.share(home)
    finally:
        os.umask(before)
    assert {p.name: mode(p) for p in home.secrets.iterdir()} == platform_ctl.SECRETS
    assert [mode(d) for d in (home.secrets, home.logs, home.backups)] == [0o700] * 3
    assert mode(home.registry) == 0o640 and mode(home.installation / "orders" / "gradlew") == 0o750
    assert home.settings["AUTOIMMUNE_GID"] == "4321"


@pytest.mark.skipif(os.name != "posix", reason="Windows has no such modes; Docker Desktop does not look at them")
@pytest.mark.parametrize("umask", [0o022, 0o077])
def test_a_staged_patch_can_be_read_by_the_operators_group_whatever_the_umask(tmp_path, umask):
    before = os.umask(umask)
    try:
        digest = ArtifactStore(tmp_path / "tenant" / "runtime").put(b"patch")
    finally:
        os.umask(before)
    file = tmp_path / "tenant" / "runtime" / digest[:2] / digest
    assert file.stat().st_mode & 0o777 == 0o640
    assert all(d.stat().st_mode & 0o777 == 0o750 for d in (file.parent, file.parent.parent, tmp_path / "tenant"))


@pytest.mark.skipif(os.name != "posix", reason="only used on POSIX")
@pytest.mark.parametrize("daemon, group", [('Ubuntu 24.04 ["name=apparmor"]', None), ('Ubuntu 24.04 ["name=rootless"]', 0),
                                           ('Docker Desktop ["name=seccomp"]', 0)])
def test_the_group_number_fits_how_docker_runs(monkeypatch, daemon, group):
    monkeypatch.setattr(platform_ctl, "run", lambda *a, **k: SimpleNamespace(stdout=daemon))
    assert platform_ctl._group() == (os.getgid() if group is None else group)


def test_half_a_tls_configuration_is_refused(home, tmp_path, monkeypatch):
    monkeypatch.setattr(platform_ctl, "_digest", lambda image: image)
    with pytest.raises(platform_ctl.Stop, match="both"):
        platform_ctl.write_settings(home, options(tls_certificate=tmp_path / "chain.pem"))


def test_running_setup_again_keeps_the_ports_and_the_certificate(tmp_path, monkeypatch):
    monkeypatch.setattr(platform_ctl, "_digest", lambda image: f"{image}@sha256:" + "0" * 64)
    for name in ("chain.pem", "key.pem"):
        (tmp_path / name).write_text("x")
    home = platform_ctl.Home(tmp_path / "home")
    tls = {"tls_certificate": tmp_path / "chain.pem", "tls_key": tmp_path / "key.pem", "https_port": 9443}
    platform_ctl.write_settings(home, options(web_port=9000, postgres_port=None, **tls))
    first = home.settings
    assert (first["AUTOIMMUNE_WEB_PORT"], first["AUTOIMMUNE_POSTGRES_PORT"], first["AUTOIMMUNE_HTTPS_PORT"]) == ("9000", "15432", "9443")
    platform_ctl.write_settings(home, options(web_port=None, postgres_port=None))
    assert home.settings == first
    platform_ctl.write_settings(home, options(web_port=None, postgres_port=None, address="192.168.1.5"))     # not ignored
    assert home.settings == {**first, "AUTOIMMUNE_WEB_ADDRESS": "192.168.1.5"}
    assert platform_ctl.address(home) == "https://192.168.1.5:9443"                     # 127.0.0.1 would not answer there
    platform_ctl.write_settings(home, options(web_port=None, postgres_port=None, address="0.0.0.0"))
    assert platform_ctl.address(home) == "https://127.0.0.1:9443"
    platform_ctl.write_settings(home, options(web_port=None, postgres_port=None, no_tls=True))
    assert home.settings == {k: v for k, v in first.items() if k not in platform_ctl.TLS}
    with pytest.raises(platform_ctl.Stop, match="need a certificate"):
        platform_ctl.write_settings(home, options(https_port=9443))


def test_commands_say_what_to_do_first(home, capsys):
    assert platform_ctl.main(["--home", str(home.path), "status"]) == 2
    assert "platform.ps1 setup" in capsys.readouterr().err


def test_status_of_a_stopped_platform_says_so_and_asks_the_database_nothing(home, monkeypatch, capsys):
    monkeypatch.setattr(home, "compose", lambda *a, **k: SimpleNamespace(stdout='{"Service": "postgres", "State": "exited"}\n'))
    monkeypatch.setattr(home, "database", lambda: pytest.fail("the database is not running"))
    assert platform_ctl.status(home, None) == 1
    out = capsys.readouterr().out
    assert "the platform is stopped" in out and ".\\platform.ps1 start" in out


# --------------------------------------------------------------------------- the workspace

def workspaces(monkeypatch, *slugs):
    """The tenants in the database, in the order admin.list_tenants gives them: by name."""
    found = [{"id": f"id-of-{slug}", "slug": slug} for slug in sorted(slugs)]
    monkeypatch.setattr("pipeline.admin.list_tenants", lambda database: found)
    monkeypatch.setattr("pipeline.admin.create_tenant", lambda database, slug: found.append({"id": f"id-of-{slug}", "slug": slug}))
    monkeypatch.setattr(platform_ctl.Home, "database", lambda self: None)
    return found


def test_the_workspace_is_the_recorded_one_and_never_the_first_by_name(home, monkeypatch):
    workspaces(monkeypatch, "local", "acme")
    home.path.mkdir()
    with pytest.raises(platform_ctl.Stop, match="several workspaces.*acme, local"):
        platform_ctl.tenant(home)
    home.workspace.write_text("id-of-local")
    assert platform_ctl.tenant(home)["slug"] == "local" and platform_ctl.tenant(home, "acme")["slug"] == "acme"
    with pytest.raises(platform_ctl.Stop, match="no workspace 'missing'"):
        platform_ctl.tenant(home, "missing")
    home.workspace.write_text("id-of-a-database-that-was-replaced")
    with pytest.raises(platform_ctl.Stop, match="not in this database"):
        platform_ctl.tenant(home)


@pytest.mark.parametrize("existing, asked, chosen", [
    ((), None, "local"), ((), "acme", "acme"), (("mine",), None, "mine"), (("acme", "mine"), "mine", "mine"),
    (("acme",), "new", "new")])
def test_setup_records_the_workspace_it_used(home, monkeypatch, capsys, existing, asked, chosen):
    workspaces(monkeypatch, *existing)
    monkeypatch.setattr(platform_ctl, "check", lambda h: [])
    monkeypatch.setattr(platform_ctl, "missing_for_java", lambda: ["the Maven cache"])      # a note, never a stop
    monkeypatch.setattr(platform_ctl, "_digest", lambda image: image)
    monkeypatch.setattr(platform_ctl, "_group", lambda: 1)
    monkeypatch.setattr(platform_ctl.Home, "compose", lambda *a, **k: SimpleNamespace(stdout=""))
    assert platform_ctl.setup(home, options(workspace=asked, demo=False, days=30)) == 0
    assert platform_ctl.tenant(home)["slug"] == chosen and f"Workspace: {chosen}." in (told := capsys.readouterr().out)
    assert "still need:\n- the Maven cache" in told


@pytest.mark.parametrize("image, cache", [(True, True), (True, False), (False, True)])
def test_what_only_java_projects_need_does_not_stop_the_platform(home, monkeypatch, capsys, image, cache):
    monkeypatch.setattr(platform_ctl, "check", lambda h: [])
    monkeypatch.setattr(platform_ctl, "run", lambda argv, **k: SimpleNamespace(returncode=0 if {"image": image, "volume": cache}[argv[1]] else 1))
    assert platform_ctl.main(["--home", str(home.path), "check"]) == 0
    told = capsys.readouterr().out
    assert ("maven:" in told) == (not image) and ("Maven cache" in told) == (not cache)
    if not image:                                       # the demonstration cannot be prepared without it: said before the build
        monkeypatch.setattr(platform_ctl, "write_settings", lambda *a: pytest.fail("setup went on"))
        with pytest.raises(platform_ctl.Stop, match="not ready:\n- the image maven:"):
            platform_ctl.setup(home, options(workspace=None, demo=True, days=30))


def test_start_and_token_use_and_name_the_workspace(home, monkeypatch, capsys):
    workspaces(monkeypatch, "local", "acme")
    home.logs.mkdir(parents=True)
    home.workspace.write_text("id-of-local")
    home.installation.mkdir()
    home.registry.write_text("[]")
    home.secrets.mkdir()
    (home.secrets / "runtime_password").write_text("x")
    home.env.write_text("AUTOIMMUNE_POSTGRES_PORT=1\nAUTOIMMUNE_WEB_PORT=2\n")
    started, issued = [], []
    monkeypatch.setattr(platform_ctl.Home, "compose", lambda *a, **k: SimpleNamespace(stdout=""))
    monkeypatch.setattr(platform_ctl, "answers", lambda url: 401)
    monkeypatch.setattr(platform_ctl.time, "sleep", lambda s: None)
    monkeypatch.setattr(platform_ctl.subprocess, "Popen",
                        lambda command, **k: started.append(command) or SimpleNamespace(pid=7, poll=lambda: None))
    monkeypatch.setattr("pipeline.credentials.create_credential", lambda database, tenant, **k: issued.append(tenant) or {
        "token": "the-token", "id": "the-id", "expires_at": "2027-01-01T00:00:00"})
    run = lambda *args: platform_ctl.main(["--home", str(home.path), *args])  # noqa: E731
    assert run("start") == 0 and started[0][started[0].index("--tenant") + 1] == "id-of-local"
    assert "for workspace local" in capsys.readouterr().out
    monkeypatch.setattr(platform_ctl, "worker_alive", lambda h: 7)
    assert run("start") == 0 and len(started) == 1                  # it already runs for this workspace
    assert run("start", "--workspace", "acme") == 2 and "for workspace local" in capsys.readouterr().err
    home.registry.write_text('[{"manifest": "new.json"}]')              # the worker and the API still have the old list
    assert run("start") == 2 and "list of projects changed" in capsys.readouterr().err and len(started) == 1
    home.registry.write_text("[]")
    assert run("token", "--role", "reader", "--subject", "ray", "--workspace", "acme") == 0
    out = capsys.readouterr().out
    assert issued == ["id-of-acme"] and out.splitlines()[0] == "the-token" and "for workspace acme" in out
    assert "token-revoke the-id" in out


def test_start_can_wait_for_docker_and_says_when_it_never_came(home, monkeypatch, capsys):
    asked, clock = [], [0.0]
    monkeypatch.setattr(platform_ctl.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(platform_ctl.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))

    def docker(command, **_):
        asked.append(command)
        if len(asked) < 3:
            raise platform_ctl.Stop("cannot connect")
    monkeypatch.setattr(platform_ctl, "run", docker)
    monkeypatch.setattr(platform_ctl.shutil, "which", lambda name: None)
    with pytest.raises(platform_ctl.Stop, match="not installed"):      # waiting would not help
        platform_ctl.wait_for_docker(60)
    monkeypatch.setattr(platform_ctl.shutil, "which", lambda name: name)
    platform_ctl.wait_for_docker(60)
    assert len(asked) == 3 and clock[0] == 10
    monkeypatch.setattr(platform_ctl, "run", lambda *a, **k: (_ for _ in ()).throw(platform_ctl.Stop("cannot connect")))
    assert platform_ctl.main(["--home", str(home.path), "start", "--wait-docker", "20"]) == 2
    assert "Docker did not answer within 20 s" in capsys.readouterr().err


@pytest.mark.skipif(os.name != "nt", reason="the Startup folder of Windows")
def test_autostart_is_one_file_of_this_user_and_can_be_undone(tmp_path, monkeypatch, capsys):
    home = platform_ctl.Home(tmp_path / "100% ours \u00e9")               # a percent sign and a letter outside ASCII
    folder = tmp_path / "Microsoft/Windows/Start Menu/Programs/Startup"
    folder.mkdir(parents=True)
    monkeypatch.setenv("APPDATA", str(tmp_path))
    run = lambda *args: platform_ctl.main(["--home", str(home.path), "autostart", *args])  # noqa: E731
    assert run("on") == 2 and "not set up yet" in capsys.readouterr().err and not list(folder.iterdir())
    home.path.mkdir()
    home.env.write_text("AUTOIMMUNE_WEB_PORT=2\n")
    repo = tmp_path / "project %TEMP%"                                 # what the file starts: a stand-in that writes down its call
    (repo / "tools").mkdir(parents=True)
    (repo / "tools/platform_ctl.py").write_text(
        "import json, sys\nopen('called.txt', 'a').write(json.dumps(sys.argv[1:]) + '\\n')\n")
    monkeypatch.setattr(platform_ctl, "REPO", repo)
    assert run("on") == 0 and "starts when you sign in" in capsys.readouterr().out
    [file] = folder.iterdir()
    assert file.name == home.project + ".cmd" and run() == 0 and "starts when you sign in" in capsys.readouterr().out
    subprocess.run(["cmd", "/c", str(file), "run"], timeout=60, stdin=subprocess.DEVNULL, check=True, capture_output=True)
    calls = [json.loads(line) for line in (repo / "called.txt").read_text().splitlines()]
    assert calls == [["--home", str(home.path), "start", "--wait-docker", "900"], ["--home", str(home.path), "watch", "--restart-worker"]]
    assert run("off") == 0 and "does not start by itself" in capsys.readouterr().out and not list(folder.iterdir())
    assert run("off") == 0


@pytest.mark.parametrize("other_problem", [False, True])
def test_status_without_a_worker_skips_only_that_check(home, monkeypatch, capsys, other_problem):
    workspaces(monkeypatch, "local")
    home.installation.mkdir(parents=True)
    home.registry.write_text("[]")
    home.env.write_text("AUTOIMMUNE_WEB_PORT=2\n")
    checks = [{"name": "database", "ok": not other_problem, "detail": "d"}, {"name": "worker", "ok": False, "detail": "0 of 1"}]
    monkeypatch.setattr("pipeline.admin.verify", lambda *a: {"ok": False, "checks": list(checks)})
    services = "\n".join(f'{{"Service": "{name}", "State": "running"}}' for name in ("postgres", "api", "web"))
    monkeypatch.setattr(platform_ctl.Home, "compose", lambda *a, **k: SimpleNamespace(stdout=services))
    monkeypatch.setattr(platform_ctl, "lab_problem", lambda: None)
    monkeypatch.setattr(platform_ctl, "answers", lambda url: 401)
    run = lambda *args: platform_ctl.main(["--home", str(home.path), *args])  # noqa: E731
    assert run("status") == 1 and "PROBLEM   worker: no worker runs" in capsys.readouterr().out
    assert run("status", "--no-worker") == int(other_problem)
    out = capsys.readouterr().out
    assert "skipped   worker" in out and "workspace local" in out
    assert ("PROBLEM   database" in out) is other_problem


def test_with_two_workspaces_the_worker_is_judged_by_the_one_it_serves(home, monkeypatch, capsys):
    """One worker serves one workspace, here not the one that setup recorded. That is no problem, and it is said."""
    workspaces(monkeypatch, "local", "second")
    for folder in (home.installation, home.logs, home.backups, home.artifacts):
        folder.mkdir(parents=True)
    home.registry.write_text("[]")
    home.workspace.write_text("id-of-local")
    home.env.write_text("AUTOIMMUNE_WEB_PORT=2\n")
    home.worker.write_text('{"pid": 7, "workspace": "second"}')
    (home.backups / "new.tar").touch()
    alive = [7]
    monkeypatch.setattr(platform_ctl, "worker_alive", lambda h: alive[0])
    monkeypatch.setattr("pipeline.history.platform_status", lambda database, tenant: {"worker_alive": tenant == "id-of-second"})
    monkeypatch.setattr("pipeline.admin.verify", lambda *a: {"checks": [
        {"name": "database", "ok": True, "detail": "d"}, {"name": "worker", "ok": False, "detail": "1 of 2 tenant(s) have a live worker"}]})
    rows = "\n".join(json.dumps({"Service": name, "State": "running"}) for name in ("postgres", "api", "web"))
    monkeypatch.setattr(platform_ctl.Home, "compose", lambda *a, **k: SimpleNamespace(stdout=rows))
    monkeypatch.setattr(platform_ctl, "answers", lambda url: 401)
    monkeypatch.setattr(platform_ctl, "lab_problem", lambda: None)
    assert platform_ctl.status(home, None) == 0
    out = capsys.readouterr().out
    assert "ok        worker: reports to the database for workspace second" in out and "work queued in local waits" in out
    assert platform_ctl.problems(home) == {}
    alive[0], started = None, []
    monkeypatch.setattr(platform_ctl, "start_worker", lambda h, workspace: started.append(workspace["slug"]) or 8)
    platform_ctl.bring_back(home, {"worker": "gone"}, [])
    assert started == ["second"]


def test_the_demonstration_target_names_the_workspaces_that_asked_for_it(home, monkeypatch):
    from pipeline import deploy
    monkeypatch.setattr(deploy, "image_id", lambda image: "sha256:" + "b" * 64)
    home.installation.mkdir(parents=True)
    home.registry.write_text('[{"manifest": "own.json", "approved_root": "own"}]')
    platform_ctl.demo_project(home, "local")
    platform_ctl.demo_project(home, "acme")
    own, demo = json.loads(home.registry.read_text())
    assert own == {"manifest": "own.json", "approved_root": "own"} and demo["tenants"] == ["acme", "local"]
    home.registry.write_text(json.dumps([demo]))
    assert worker.read_registry(home.registry)["orders-demo"].tenants == ("acme", "local")


def test_a_process_with_a_reused_number_is_not_taken_for_the_worker(home):
    home.path.mkdir()
    home.worker.write_text(json.dumps({"pid": os.getpid()}))           # alive, but it is this test
    assert platform_ctl.worker_alive(home) is None
    assert platform_ctl.stop_worker(home, 0) and not home.worker.exists()


def test_stop_waits_for_the_job_and_reports_when_it_still_runs(home, monkeypatch):
    home.path.mkdir()
    home.worker.write_text('{"pid": 1}')
    monkeypatch.setattr(platform_ctl, "worker_alive", lambda h: 1)
    started = time.monotonic()
    assert platform_ctl.stop_worker(home, 1) is False
    assert home.stop_file.exists() and home.worker.exists() and time.monotonic() - started < 5


def test_a_worker_that_was_asked_to_end_is_not_brought_back(home, monkeypatch):
    """`stop` gave up waiting, the worker ended later: the watch must not take that for a crash."""
    home.path.mkdir()
    home.installation.mkdir()
    home.registry.write_text("[]")
    home.worker.write_text('{"pid": 1, "workspace": "local"}')
    monkeypatch.setattr(platform_ctl, "worker_alive", lambda h: 1)
    assert platform_ctl.stop_worker(home, 0) is False
    with pytest.raises(platform_ctl.Stop, match="still finishing its last job"):       # not "it runs": it is about to end
        platform_ctl.start_worker(home, {"slug": "local", "id": 1})
    monkeypatch.setattr(platform_ctl, "worker_alive", lambda h: None)
    monkeypatch.setattr(platform_ctl, "start_worker", lambda *a: pytest.fail("started again"))
    found = {"worker": "the process is not running; queued work waits"}
    platform_ctl.bring_back(home, found, [])
    assert home.stop_file.exists() and "worker" in found


@pytest.mark.parametrize("rows, code, app, problem", [
    ([("postgres", ""), ("api", ""), ("web", "")], 401, "true", None),
    ([("postgres", ""), ("web", "")], 401, "true", "api: the container is missing"),
    ([("postgres", ""), ("api", "unhealthy"), ("web", "")], 401, "true", "api: the container is unhealthy"),
    ([("postgres", ""), ("api", ""), ("web", "")], 502, "true", "console: http://127.0.0.1:1 answers 502"),
    ([("postgres", ""), ("api", ""), ("web", "")], 401, "false", "lab: autoimmune-app is stopped"),
])
def test_status_fails_when_any_part_is_down(home, monkeypatch, capsys, rows, code, app, problem):
    home.installation.mkdir(parents=True)
    home.registry.write_text("[]")
    home.env.write_text("AUTOIMMUNE_WEB_PORT=1\n")
    lines = "\n".join(json.dumps({"Service": name, "State": "running", "Health": health}) for name, health in rows)
    monkeypatch.setattr(platform_ctl.Home, "compose", lambda self, *a, **k: SimpleNamespace(stdout=lines))
    monkeypatch.setattr(platform_ctl.Home, "database", lambda self: None)
    monkeypatch.setattr(platform_ctl, "answers", lambda url: code)
    monkeypatch.setattr(platform_ctl, "run", lambda *a, **k: SimpleNamespace(stdout=app + "\n", returncode=0))
    monkeypatch.setattr(platform_ctl, "tenant", lambda home, slug=None: {"slug": "local", "id": 1})
    monkeypatch.setattr("pipeline.admin.verify", lambda *a: {"checks": [{"name": "database", "ok": True, "detail": "fine"}]})
    assert platform_ctl.main(["--home", str(home.path), "status", "--no-worker"]) == (1 if problem else 0)
    out = capsys.readouterr().out
    assert f"PROBLEM   {problem}" in out if problem else "PROBLEM" not in out


def test_tokens_are_listed_without_their_value_and_revoked_by_id(home, monkeypatch, capsys):
    from datetime import datetime, timezone
    end, id_ = datetime(2027, 1, 2, tzinfo=timezone.utc), "0" * 8 + "-0000-4000-8000-" + "0" * 12
    row = {"id": id_, "role": "reviewer", "subject": "rita", "expires_at": end, "revoked_at": None, "active": True}
    rows, asked = [row, {**row, "subject": None, "active": False}, {**row, "revoked_at": end}], []
    monkeypatch.setattr(platform_ctl.Home, "database", lambda self: "db")
    monkeypatch.setattr(platform_ctl, "tenant", lambda home, slug=None: {"slug": slug or "local", "id": 1})
    monkeypatch.setattr("pipeline.credentials.list_credentials", lambda db, tenant: rows)
    monkeypatch.setattr("pipeline.credentials.revoke_credential", lambda db, tenant, id: asked.append(str(id)) or len(asked) == 1)
    run = lambda *args: platform_ctl.main(["--home", str(home.path), *args])  # noqa: E731
    assert run("token-list") == 0
    first, valid, ended, revoked = capsys.readouterr().out.splitlines()
    assert "workspace local" in first and "rita" in valid and "valid until 2027-01-02" in valid and "ended 2027" in ended
    assert revoked.endswith("revoked")
    assert run("token-revoke", id_) == 0 and asked == [id_]
    assert run("token-revoke", id_, "--workspace", "acme") == 2 and "acme has no valid token" in capsys.readouterr().err


@pytest.mark.skipif(os.name != "nt", reason="Windows is asked through PowerShell")
def test_no_answer_about_the_worker_is_not_taken_for_no_worker(home, monkeypatch):
    home.path.mkdir()
    home.worker.write_text('{"pid": 1, "workspace": "local"}')
    monkeypatch.setattr(platform_ctl, "run", lambda *a, **k: SimpleNamespace(returncode=1, stdout="", stderr="no memory"))
    with pytest.raises(platform_ctl.Stop, match="did not say"):
        platform_ctl.stop_worker(home, 1)
    assert home.worker.exists()                                        # still known, so a later stop finds it
    platform_ctl.bring_back(home, found := {"worker": "?"}, [])        # and no second worker is started
    assert "did not say" in found["worker"]


def archive(tmp_path, content=b"dump", digest=None, installation=None):
    root = tmp_path / "content"
    root.mkdir()
    (root / "database.dump").write_bytes(content)
    for name, text in (installation or {}).items():
        (root / "installation" / name).parent.mkdir(parents=True, exist_ok=True)
        (root / "installation" / name).write_text(text)
    (root / "manifest.json").write_text(json.dumps(
        {"rows": {"job": 1}, "sha256": {"database.dump": digest or hashlib.sha256(content).hexdigest()}}))
    with tarfile.open(tmp_path / "backup.tar", "w") as tar:
        for path in sorted(root.iterdir()):
            tar.add(path, path.name)
    return tmp_path / "backup.tar"


def test_a_damaged_backup_is_refused_before_the_database_is_touched(tmp_path):
    into = tmp_path / "into"
    into.mkdir()
    with pytest.raises(platform_ctl.Stop, match="damaged"):
        platform_ctl._extract(archive(tmp_path, digest="0" * 64), into)


@pytest.mark.parametrize("content", [
    lambda whole: whole[:3000], lambda whole: whole[:700], lambda whole: b"", lambda whole: b"not an archive" * 100,
    lambda whole: whole.replace(b"manifest.json", b"manifest.txt\0"), lambda whole: whole.replace(b'"sha256"', b'"sha25x"')])
def test_a_file_that_is_no_complete_backup_is_named_and_not_a_crash(tmp_path, content):
    file, into = archive(tmp_path), tmp_path / "into"
    into.mkdir()
    file.write_bytes(content(file.read_bytes()))
    with pytest.raises(platform_ctl.Stop, match="backup.tar is damaged, incomplete or no backup"):
        platform_ctl._extract(file, into)


def test_a_backup_counts_as_good_only_when_every_table_matches(home, tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(platform_ctl, "_load", lambda h, dump, database: calls.append(database))
    monkeypatch.setattr(platform_ctl, "psql", lambda h, sql, database="": calls.append(sql) or "")
    monkeypatch.setattr(platform_ctl, "counts", lambda h, database: {"job": 1})
    file = archive(tmp_path)
    assert platform_ctl._prove(home, file)["rows"] == {"job": 1}
    trial = calls[0]
    assert trial.startswith("restore_check_") and calls[1] == f'DROP DATABASE IF EXISTS "{trial}"'
    monkeypatch.setattr(platform_ctl, "counts", lambda h, database: {"job": 0})
    with pytest.raises(platform_ctl.Stop, match="differs"):
        platform_ctl._prove(home, file)


def test_only_a_backup_that_passed_its_check_gets_the_name_of_a_backup(home, monkeypatch, capsys):
    for folder in (home.backups, home.artifacts, home.installation):
        folder.mkdir(parents=True)

    def compose(self, *args, **k):
        if args[0] == "cp":
            Path(args[2]).write_bytes(b"dump")
        return SimpleNamespace(stdout="job|1\n")
    monkeypatch.setattr(platform_ctl.Home, "compose", compose)
    monkeypatch.setattr(platform_ctl, "psql", lambda *a: "0003")
    monkeypatch.setattr(platform_ctl, "_prove", lambda h, a: (_ for _ in ()).throw(platform_ctl.Stop("the restored database differs")))
    assert platform_ctl.main(["--home", str(home.path), "backup"]) == 2
    assert [p.suffix for p in home.backups.iterdir()] == [".partial"]          # `watch` and people count *.tar
    assert "do not rely on it" in capsys.readouterr().out
    monkeypatch.setattr(platform_ctl, "_prove", lambda h, a: {})
    (next(home.backups.iterdir())).unlink()
    assert platform_ctl.main(["--home", str(home.path), "backup"]) == 0
    assert [p.suffix for p in home.backups.iterdir()] == [".tar"]


def test_restore_changes_nothing_without_yes(home, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(platform_ctl, "_prove", lambda h, a: {"created_at": "2026-12-21T00:00:00"})
    called = []
    monkeypatch.setattr(platform_ctl.Home, "compose", lambda self, *a, **k: called.append(a))
    assert platform_ctl.restore(home, SimpleNamespace(file=archive(tmp_path), yes=False)) == 0
    assert "nothing was changed" in capsys.readouterr().out
    assert called == [("up", "-d", "--wait", "postgres")]              # the check itself needs the database server, nothing else


def restorable(home, monkeypatch, answers):
    """A home whose database is a recorder: `answers` maps a word of the SQL to what psql prints."""
    done = []
    for directory in (home.artifacts, home.installation):
        directory.mkdir(parents=True)

    def psql(h, sql, database=platform_ctl.DATABASE):
        done.append((re.sub(r"\d{14}", "T", database), re.sub(r"\d{14}", "T", " ".join(sql.split()))))
        return next((answer for word, answer in answers.items() if word in sql), "")
    monkeypatch.setattr(platform_ctl, "psql", psql)
    monkeypatch.setattr(platform_ctl, "_prove", lambda h, a: {"created_at": "2026-12-21T00:00:00"})
    monkeypatch.setattr(platform_ctl, "_load", lambda h, dump, database: done.append((re.sub(r"\d{14}", "T", database), "LOAD")))
    monkeypatch.setattr(platform_ctl.Home, "compose", lambda self, *a, **k: done.append(("compose", re.sub(r"\d{14}", "T", " ".join(a)))))
    return done


def test_a_restore_does_not_bring_back_revoked_tokens_or_old_sessions(home, tmp_path, monkeypatch, capsys):
    revoked = "0b7e2f5e-8a0e-4b0f-9d1b-3f6d5a4c2b1a"
    done = restorable(home, monkeypatch, {"revoked_at IS NOT NULL": f"{revoked}|2026-12-20 10:00:00+00", "UPDATE credential": "1",
                                          "UPDATE api_session": "3"})
    assert platform_ctl.restore(home, SimpleNamespace(file=archive(tmp_path), yes=True)) == 0
    steps = [(where, sql) for where, sql in done if sql == "LOAD" or "migrate" in sql or "revoked_at" in sql]
    ready = "autoimmune_restored_T"
    assert [where for where, _ in steps] == [ready, "compose", "autoimmune", ready, ready] and steps[1][1].endswith(f"--database {ready}")
    assert done[-1] == ("postgres", f'BEGIN; ALTER DATABASE "autoimmune" RENAME TO "autoimmune_before_T"; ALTER DATABASE "{ready}" '
                                    'RENAME TO "autoimmune"; COMMIT')          # nothing touched the current database before this
    assert f"('{revoked}'::uuid,'2026-12-20 10:00:00+00'::timestamptz)" in steps[3][1] and "UPDATE credential" in steps[3][1]
    assert "UPDATE api_session SET revoked_at=now()" in steps[4][1]
    out = capsys.readouterr().out
    assert "1 token(s)" in out and "3 open session(s) ended" in out


def test_a_restore_brings_missing_installation_files_back_and_overwrites_none(home, tmp_path, monkeypatch, capsys):
    restorable(home, monkeypatch, {"count(*)": "0"})
    (home.installation / "targets.json").write_text("mine")
    (home.installation / "same.json").write_text("same")
    file = archive(tmp_path, installation={"targets.json": "from the backup", "same.json": "same", "orders/pom.xml": "<project/>"})
    assert platform_ctl.restore(home, SimpleNamespace(file=file, yes=True)) == 0
    assert (home.installation / "targets.json").read_text() == "mine"
    assert (home.installation / "orders" / "pom.xml").read_text() == "<project/>"
    lines = capsys.readouterr().out.splitlines()
    assert any(line.startswith("Brought back") and line.endswith("orders/pom.xml") for line in lines)
    assert f"Kept in {home.installation}, although the backup has other content: targets.json" in lines


def test_a_restore_never_overwrites_a_newer_record(home, tmp_path, monkeypatch):
    """Release records are written again as a release goes on, so the file that is there is the newer one."""
    restorable(home, monkeypatch, {"count(*)": "0"})
    file = archive(tmp_path, installation={"x": "x"})
    with tarfile.open(file, "a") as tar:
        for name in ("release.json", "missing.json"):
            (tmp_path / name).write_text("old")
            tar.add(tmp_path / name, f"artifacts/{name}")
    (home.artifacts / "release.json").write_text("new")
    assert platform_ctl.restore(home, SimpleNamespace(file=file, yes=True)) == 0
    assert [(home.artifacts / name).read_text() for name in ("release.json", "missing.json")] == ["new", "old"]


@pytest.mark.parametrize("reason, code", [(platform_ctl.Stop("no answer"), 2), (KeyboardInterrupt(), 130), (OSError("disk full"), 2)])
def test_an_interrupted_restore_leaves_the_current_database_in_place(home, tmp_path, monkeypatch, capsys, reason, code):
    done = restorable(home, monkeypatch, {})
    monkeypatch.setattr(platform_ctl, "_close_access", lambda h, current, restored: (_ for _ in ()).throw(reason))
    file = archive(tmp_path)
    assert platform_ctl.main(["--home", str(home.path), "restore", str(file), "--yes"]) == code
    assert not any("RENAME" in sql for _, sql in done)
    assert done[-1] == ("postgres", 'DROP DATABASE IF EXISTS "autoimmune_restored_T" WITH (FORCE)')
    assert "the database is as it was before" in capsys.readouterr().out


def test_a_restore_interrupted_after_the_swap_says_that_the_backup_is_in_place(home, tmp_path, monkeypatch, capsys):
    done = restorable(home, monkeypatch, {"SELECT 1 FROM pg_database": "1", "count(*)": "0"})
    monkeypatch.setattr(platform_ctl, "_swap", lambda *a: (_ for _ in ()).throw(KeyboardInterrupt))
    assert platform_ctl.main(["--home", str(home.path), "restore", str(archive(tmp_path)), "--yes"]) == 130
    assert not any("DROP" in sql for _, sql in done) and "the backup is in place" in capsys.readouterr().out


# --------------------------------------------------------------------------- watch

def watching(home, monkeypatch, rounds, **changed):
    """Run watch over prepared answers of problems(); returns what was told. The loop ends after the last one."""
    home.logs.mkdir(parents=True, exist_ok=True)
    home.env.write_text("AUTOIMMUNE_WEB_PORT=8080\n")
    answers = iter(rounds)

    def problems(home, **_):
        try:
            return dict(next(answers))
        except StopIteration:
            raise KeyboardInterrupt from None

    monkeypatch.setattr(platform_ctl, "problems", problems)
    monkeypatch.setattr(platform_ctl.time, "sleep", lambda seconds: None)
    arguments = [part for name, value in changed.items() for part in ([f"--{name}"] if value is True else [f"--{name}", str(value)])]
    code = platform_ctl.main(["--home", str(home.path), "watch", *(a.replace("_", "-") for a in arguments)])
    log = home.logs / "alerts.log"
    return code, [line.split("  ", 1)[1] for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []


def test_watch_tells_each_change_once_and_ignores_a_single_bad_check(home, monkeypatch):
    down = {"api": "the container is exited"}
    code, told = watching(home, monkeypatch, [{}, down, {}, {}, down, down, down, {**down, "web": "x"}, {**down, "web": "x"}, {}, {}])
    assert code == 0
    assert told == ["everything works", "PROBLEM  api: the container is exited", "PROBLEM  web: x",
                    "solved: api, web | everything works"]


def test_watch_once_reports_at_once_by_exit_code_and_tells_each_change_once(home, monkeypatch, capsys):
    """A scheduled task runs it every few minutes: the same state must not be sent again each time."""
    said = []
    for found in ({}, {}, {"disk": "full"}, {"disk": "full"}, {}, {}):
        code, said = watching(home, monkeypatch, [found], once=True)
        assert code == bool(found)
    assert said == ["everything works", "PROBLEM  disk: full", "solved: disk | everything works"]
    out = capsys.readouterr().out
    assert "no change: disk: full" in out and "no change: everything works" in out


def test_watch_once_counts_restarts_across_runs(home, monkeypatch):
    dead, started = {"worker": "gone"}, []
    home.path.mkdir()
    home.worker.write_text('{"pid": 1}')
    monkeypatch.setattr(platform_ctl, "worker_alive", lambda home: None)
    monkeypatch.setattr(platform_ctl, "tenant", lambda home, slug=None: {"slug": "local", "id": 1})
    monkeypatch.setattr(platform_ctl, "start_worker", lambda home, workspace: started.append(1) or 77)
    for _ in range(6):
        watching(home, monkeypatch, [dead], once=True, restart_worker=True)
    assert len(started) == platform_ctl.RESTARTS


def test_an_alert_is_sent_to_the_address_and_again_when_it_did_not_arrive(home, monkeypatch, capsys):
    received, replies = [], [500, 200]

    class Hook(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(replies.pop(0))
            self.end_headers()

        def log_message(self, *_):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Hook)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("AUTOIMMUNE_ALERT_URL", f"http://127.0.0.1:{server.server_port}/hook-secret-path")
    try:
        down = {"api": "the container is exited"}
        _, told = watching(home, monkeypatch, [down, down, down, down])
    finally:
        server.shutdown()
        server.server_close()
    assert received == [{"text": "AutoImmune: PROBLEM  api: the container is exited", "problems": down}] * 2
    assert told == ["PROBLEM  api: the container is exited  (not delivered: HTTPError)", "PROBLEM  api: the container is exited"]
    assert "hook-secret-path" not in capsys.readouterr().out + (home.logs / "alerts.log").read_text(encoding="utf-8")


def test_watch_starts_a_worker_that_ended_by_itself_but_not_for_ever_and_not_after_stop(home, monkeypatch):
    dead, started = {"worker": "the process is not running; queued work waits"}, []
    monkeypatch.setattr(platform_ctl, "worker_alive", lambda home: None)
    monkeypatch.setattr(platform_ctl, "tenant", lambda home, slug=None: {"slug": "local", "id": 1})
    monkeypatch.setattr(platform_ctl, "start_worker", lambda home, workspace: started.append(workspace["slug"]) or 77)
    _, told = watching(home, monkeypatch, [dead] * 3, restart_worker=True)
    assert started == [] and told == ["PROBLEM  worker: the process is not running; queued work waits"]     # stopped on purpose
    (home.logs / "alerts.log").unlink()
    home.worker.write_text('{"pid": 1}')
    _, told = watching(home, monkeypatch, [dead] * 6, restart_worker=True)
    assert started == ["local"] * platform_ctl.RESTARTS
    assert told[0].startswith("the worker had ended and was started again (process 77, 1 of at most 3")
    assert told[-1] == "PROBLEM  worker: the process is not running; queued work waits"


def test_one_part_that_is_down_hides_none_of_the_others(home, monkeypatch):
    for folder in (home.logs, home.backups, home.installation):
        folder.mkdir(parents=True)
    home.registry.write_text("{}")
    home.env.write_text("AUTOIMMUNE_WEB_PORT=8080\n")
    old = home.backups / "a.tar"
    old.touch()
    os.utime(old, (time.time() - 20 * 86400,) * 2)
    rows = [{"Service": "postgres", "State": "running", "Health": "unhealthy"}, {"Service": "api", "State": "exited"}]
    monkeypatch.setattr(platform_ctl.Home, "compose", lambda self, *a, **k: SimpleNamespace(stdout="\n".join(map(json.dumps, rows))))
    monkeypatch.setattr(platform_ctl, "answers", lambda url: 502)
    monkeypatch.setattr(platform_ctl.Home, "database", lambda self: (_ for _ in ()).throw(OSError("no connection")))
    monkeypatch.setattr(platform_ctl.shutil, "disk_usage", lambda path: SimpleNamespace(free=2**29))
    monkeypatch.setattr(platform_ctl, "run", lambda *a, **k: SimpleNamespace(stdout="false\n", returncode=0))
    found = platform_ctl.problems(home)
    assert "autoimmune-app is stopped" in found.pop("lab")
    monkeypatch.setattr(platform_ctl, "run", lambda *a, **k: SimpleNamespace(stdout="", returncode=1))   # none: no release yet
    assert platform_ctl.problems(home) == found == {
        "postgres": "the container is unhealthy", "api": "the container is exited", "web": "the container is missing",
        "console": "http://127.0.0.1:8080 answers 502", "database": "OSError: no connection",
        "worker": "the process is not running; queued work waits", "disk": "only 0.5 GB free",
        "backup": "the newest one is 20 days old"}


def test_the_demonstration_keeps_a_registry_entry_with_a_non_ascii_path(home, monkeypatch):
    # The registry is UTF-8 JSON (worker.read_registry reads its bytes). Read with the locale's encoding (cp1252 on
    # Windows) a path such as "projets/caf\u00e9" came back as "projets/caf\u00c3\u00a9" and was written so: the entry then named a
    # folder that does not exist. Bytes 0x81, 0x8d, 0x8f, 0x90 or 0x9d in it (e.g. "\u00c1") even stopped the command.
    from pipeline import deploy
    monkeypatch.setattr(deploy, "image_id", lambda image: "sha256:" + "b" * 64)
    home.installation.mkdir(parents=True)
    own = {"manifest": "own.json", "approved_root": "projets/caf\u00e9-\u00c1"}
    home.registry.write_bytes(json.dumps([own], ensure_ascii=False).encode("utf-8"))
    platform_ctl.demo_project(home, "local")
    kept, demo = json.loads(home.registry.read_bytes())
    assert kept == own and demo["tenants"] == ["local"]


@pytest.mark.parametrize("lines", ["0", "-3"])
def test_logs_refuses_a_line_count_below_one(lines, capsys):
    # [-0:] is the whole list, so --lines 0 printed the entire worker log instead of nothing.
    with pytest.raises(SystemExit) as stop:
        platform_ctl.parser().parse_args(["logs", "--lines", lines])
    assert stop.value.code == 2
    assert "must be 1 or more" in capsys.readouterr().err
