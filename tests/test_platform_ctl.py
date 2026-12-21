"""The deployment files and the tool that runs the platform on one computer (tools/platform_ctl.py), without Docker."""

import argparse
import fnmatch
import hashlib
import json
import os
import re
import tarfile
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from pipeline import worker
from pipeline.persistence import setting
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


def test_tls_serves_nothing_in_the_clear():
    conf = (REPO / "deploy/web-tls.conf").read_text(encoding="utf-8")
    plain, secure = conf.split("server {")[1:]
    assert "return 308 https://" in plain and "include" not in plain
    assert "listen 8443 ssl" in secure and "TLSv1.2 TLSv1.3" in secure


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
                              "https_port": 8443, "address": "127.0.0.1", **changed})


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
    platform_ctl.write_settings(home, options(web_port=None, postgres_port=None, no_tls=True))
    assert home.settings == {k: v for k, v in first.items() if k not in platform_ctl.TLS}


def test_commands_say_what_to_do_first(home, capsys):
    assert platform_ctl.main(["--home", str(home.path), "status"]) == 2
    assert "platform.ps1 setup" in capsys.readouterr().err


def test_status_of_a_stopped_platform_says_so_and_asks_the_database_nothing(home, monkeypatch, capsys):
    monkeypatch.setattr(home, "compose", lambda *a, **k: SimpleNamespace(stdout='{"Service": "postgres", "State": "exited"}\n'))
    monkeypatch.setattr(home, "database", lambda: pytest.fail("the database is not running"))
    assert platform_ctl.status(home, None) == 1
    out = capsys.readouterr().out
    assert "the platform is stopped" in out and ".\\platform.ps1 start" in out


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


def archive(tmp_path, content=b"dump", digest=None):
    root = tmp_path / "content"
    root.mkdir()
    (root / "database.dump").write_bytes(content)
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


def test_restore_changes_nothing_without_yes(home, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(platform_ctl, "_prove", lambda h, a: {"created_at": "2026-12-21T00:00:00"})
    monkeypatch.setattr(platform_ctl.Home, "compose", lambda *a, **k: pytest.fail("restore touched the services"))
    assert platform_ctl.restore(home, SimpleNamespace(file=archive(tmp_path), yes=False)) == 0
    assert "nothing was changed" in capsys.readouterr().out
