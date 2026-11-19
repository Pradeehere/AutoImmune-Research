"""pipeline/provenance.py: run fingerprint (audit F-06, F-24). No Docker needed: every Docker CLI call is refused."""
import subprocess
from pathlib import Path

import pytest

from pipeline import provenance


class RealDockerCall(AssertionError):
    pass


@pytest.fixture(autouse=True)
def no_docker(monkeypatch):
    """Review fixup R6: the fast suite stays hermetic. git (read only) may run; the Docker CLI may not."""
    real_run = subprocess.run

    def guarded(cmd, *a, **k):
        if cmd and cmd[0] == "docker":
            raise RealDockerCall(f"real docker call in a unit test: {cmd}")
        return real_run(cmd, *a, **k)

    monkeypatch.setattr(subprocess, "run", guarded)


def make_pipeline(root: Path, files: dict[str, bytes]) -> Path:
    (root / "pipeline").mkdir(parents=True)
    for name, data in files.items():
        (root / "pipeline" / name).write_bytes(data)
    return root


def test_code_hash_changes_when_code_changes(tmp_path):
    a = make_pipeline(tmp_path / "a", {"x.py": b"print(1)\n"})
    b = make_pipeline(tmp_path / "b", {"x.py": b"print(2)\n"})
    c = make_pipeline(tmp_path / "c", {"x.py": b"print(1)\n", "y.py": b""})
    assert len({provenance.code_sha256(a), provenance.code_sha256(b), provenance.code_sha256(c)}) == 3


def test_code_hash_ignores_line_endings(tmp_path):
    lf = make_pipeline(tmp_path / "lf", {"x.py": b"a = 1\nb = 2\n"})
    crlf = make_pipeline(tmp_path / "crlf", {"x.py": b"a = 1\r\nb = 2\r\n"})
    assert provenance.code_sha256(lf) == provenance.code_sha256(crlf)


def fake_docker_queries(monkeypatch):
    """P01 review fixup R6: collect() asks Docker for its server version and the base-image digests; these tests
    answer those queries instead of reaching the real Docker CLI (the module docstring says no Docker is needed)."""
    monkeypatch.setattr(provenance, "docker_server_version", lambda: "test-docker")
    monkeypatch.setattr(provenance, "image_digests", lambda images, run=None: {i: {"id": None} for i in images})


def test_collect_records_model_but_never_the_api_key(tmp_path, monkeypatch):
    fake_docker_queries(monkeypatch)
    repo = make_pipeline(tmp_path / "r", {"x.py": b"pass\n"})
    env = {"LLM_BASE_URL": "http://localhost:11434/v1", "LLM_MODEL": "m", "LLM_API_KEY": "sk-SECRET-123"}
    p = provenance.collect({"max_diff_lines": 20}, repo=repo, env=env)
    assert p["docker_server"] == "test-docker" and isinstance(p["images"], dict)
    assert (p["llm_base_url"], p["llm_model"]) == ("http://localhost:11434/v1", "m")
    assert "SECRET" not in repr(p)
    assert p["git_head"] is None and p["git_dirty"] is None      # not a git repo: unknown, not "clean"
    assert len(p["config_sha256"]) == 64 and len(p["prompts_sha256"]) == 64


def test_config_hash_is_order_independent():
    assert provenance.config_sha256({"a": 1, "b": 2}) == provenance.config_sha256({"b": 2, "a": 1})
    assert provenance.config_sha256({"a": 1}) != provenance.config_sha256({"a": 2})


def test_dirty_files_keeps_the_first_character_of_the_first_path():
    """Regression: stripping porcelain output turned ' M docs/x' into 'M docs/x' and lost the 'd'."""
    porcelain = " M docs/audit/acceptance.json\nM  pipeline/x.py\n?? new.txt\n"
    assert provenance.dirty_files(porcelain) == ["docs/audit/acceptance.json", "pipeline/x.py", "new.txt"]


def test_collect_on_this_repo_reports_full_paths(monkeypatch):
    fake_docker_queries(monkeypatch)
    p = provenance.collect({})
    assert p["git_dirty_files"] is None or all(not f.startswith(("ocs/", "ipeline/", "ests/")) for f in p["git_dirty_files"])


# ====================================================================== P01 (P00 W3 provenance part, C2)

def make_config(root: Path, probes: str = "- name: a\n") -> Path:
    (root / "config").mkdir(parents=True, exist_ok=True)
    (root / "config" / "decision.yaml").write_text("max_diff_lines: 20\n", encoding="utf-8")
    (root / "config" / "probes.yaml").write_bytes(probes.encode("utf-8"))      # exact bytes (no newline translation)
    (root / "config" / "fault_probes.yaml").write_text("F01: []\n", encoding="utf-8")
    (root / "config" / "semgrep.yml").write_text("rules: []\n", encoding="utf-8")
    return root


def test_W3_config_hash_covers_probes_fault_probes_and_semgrep(tmp_path, monkeypatch):
    fake_docker_queries(monkeypatch)
    a = make_pipeline(make_config(tmp_path / "a"), {"x.py": b"pass\n"})
    b = make_pipeline(make_config(tmp_path / "b", probes="- name: a\n- name: report-path-traversal\n"),
                      {"x.py": b"pass\n"})
    cfg = {"max_diff_lines": 20}                    # identical decision.yaml content and parsed dict
    pa = provenance.collect(cfg, repo=a, env={}, docker_images=False)
    pb = provenance.collect(cfg, repo=b, env={}, docker_images=False)
    assert pa["config_sha256"] != pb["config_sha256"]                  # before P01: equal (decision dict only)
    assert pa["decision_config_sha256"] == pb["decision_config_sha256"] == provenance.config_sha256(cfg)
    assert set(pa["config_files_sha256"]) == set(provenance.CONFIG_FILES)
    diff = {f for f in provenance.CONFIG_FILES if pa["config_files_sha256"][f] != pb["config_files_sha256"][f]}
    assert diff == {"config/probes.yaml"} and pa["provenance_version"] == 2


def test_config_files_hash_ignores_line_endings_and_marks_missing_files(tmp_path):
    lf = make_config(tmp_path / "lf")
    crlf = make_config(tmp_path / "crlf", probes="- name: a\r\n")
    assert provenance.config_files_sha256(lf) == provenance.config_files_sha256(crlf)
    (lf / "config" / "semgrep.yml").unlink()
    combined, per_file = provenance.config_files_sha256(lf)
    assert per_file["config/semgrep.yml"] is None and combined != provenance.config_files_sha256(crlf)[0]


def test_C2_base_image_ids_and_digests_are_recorded_without_pulling(tmp_path):
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "Dockerfile").write_text("FROM maven:3.9-eclipse-temurin-17 AS build\nRUN x\n"
                                                 "FROM eclipse-temurin:17-jre\n", encoding="utf-8")
    images = provenance.base_images(tmp_path)
    assert images[:2] == ["maven:3.9-eclipse-temurin-17", "eclipse-temurin:17-jre"]
    assert "semgrep/semgrep:1.100.0" in images
    seen = []

    def fake_run(cmd, **kw):
        seen.append(cmd)
        if cmd[-1] == "eclipse-temurin:17-jre":
            return type("R", (), {"returncode": 1, "stdout": "", "stderr": "No such image"})()
        return type("R", (), {"returncode": 0, "stdout": 'sha256:abc|["maven@sha256:def"]\n', "stderr": ""})()

    got = provenance.image_digests(images, run=fake_run)
    assert got["maven:3.9-eclipse-temurin-17"] == {"id": "sha256:abc", "repo_digests": ["maven@sha256:def"],
                                                   "error": None}
    assert got["eclipse-temurin:17-jre"]["id"] is None and "No such image" in got["eclipse-temurin:17-jre"]["error"]
    assert all(c[:3] == ["docker", "image", "inspect"] for c in seen)    # local store only, never a pull


def test_R6_image_digests_looks_up_the_docker_runner_when_called():
    """The default runner is resolved at call time, so a test (or a caller) that replaces subprocess.run is obeyed;
    before the fixup it was bound when the module was imported and reached the real Docker CLI."""
    with pytest.raises(RealDockerCall):
        provenance.image_digests(["eclipse-temurin:17-jre"])
