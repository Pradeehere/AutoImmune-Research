"""Run provenance: what code, prompts, config and environment produced a run.

    prov = collect(cfg)        # dict, written into runs/<run_id>/run.json by the orchestrator

Recorded so every evidence row can be traced (through run_id) to an exact code state:
  - git HEAD, branch, and whether the working tree had uncommitted changes (and which files);
  - code_sha256: one hash over pipeline/*.py, so a run made with uncommitted or since-lost code is detectable
    even when git cannot tell (audit finding F-24);
  - prompts_sha256 (DIAGNOSE_SYSTEM + PATCH_SYSTEM);
  - config_sha256 (provenance_version 2): one hash over the CONTENT of every config file that shapes a run's
    behaviour, CONFIG_FILES (decision.yaml, probes.yaml, fault_probes.yaml, semgrep.yml), plus config_files_sha256
    with each file's own hash (null = the file is missing). A probes.yaml edited between runs is therefore visible
    in the hash, not only in git_dirty_files (P00 finding W3).
    decision_config_sha256 is the provenance_version 1 "config_sha256" (hash of the parsed decision.yaml dict),
    kept under its own name so old and new runs stay comparable;
  - service_pom_sha256: app/pom.xml, i.e. which libraries the service was built with. The published pilot used the file
    kept as experiments/pilot-v1/pom.xml; app/pom.xml was updated on 21 December 2026 (security fixes);
  - the LLM endpoint and model names (never the API key);
  - python, OS and Docker server versions, and the local image IDs and repo digests of the base and tool images
    (app/Dockerfile FROM lines, the Maven and Semgrep sandbox images); an image that is not present is null.
A value that could not be collected is null with a reason, never a guess.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PROVENANCE_VERSION = 2
CONFIG_FILES = ("config/decision.yaml", "config/probes.yaml", "config/fault_probes.yaml", "config/semgrep.yml")


def _git(args: list[str], repo: Path, strip: bool = True) -> str | None:
    try:
        r = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, timeout=15)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0:
        return None
    return r.stdout.strip() if strip else r.stdout


def dirty_files(porcelain: str) -> list[str]:
    """Paths from `git status --porcelain` (format 'XY path'). The text must not be stripped first: a leading
    space is part of the status code of the first line."""
    return [ln[3:] for ln in porcelain.splitlines() if ln.strip()]


def _lf_bytes(p: Path) -> bytes:
    return p.read_bytes().replace(b"\r\n", b"\n")


def code_sha256(repo: Path = REPO) -> str:
    """SHA-256 over (relative path, bytes) of every pipeline/*.py, in sorted order. Line endings normalised to LF
    so a Windows checkout and a Linux checkout of the same commit hash the same."""
    h = hashlib.sha256()
    for p in sorted((repo / "pipeline").glob("*.py")):
        h.update(p.relative_to(repo).as_posix().encode("utf-8") + b"\0")
        h.update(_lf_bytes(p) + b"\0")
    return h.hexdigest()


def prompts_sha256() -> str:
    from pipeline.providers import DIAGNOSE_SYSTEM, PATCH_SYSTEM
    return hashlib.sha256(json.dumps([DIAGNOSE_SYSTEM, PATCH_SYSTEM]).encode("utf-8")).hexdigest()


def config_sha256(cfg: dict) -> str:
    """Hash of a parsed config dict (provenance_version 1 semantics; recorded as decision_config_sha256)."""
    return hashlib.sha256(json.dumps(cfg, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def config_files_sha256(repo: Path = REPO, files: tuple[str, ...] = CONFIG_FILES) -> tuple[str, dict[str, str | None]]:
    """(combined hash, {relative path: sha256 or None if missing}) over the content of the run-shaping config files.
    Line endings are normalised to LF; a missing file enters the combined hash as an explicit 'missing' marker."""
    per_file: dict[str, str | None] = {}
    h = hashlib.sha256()
    for rel in files:
        p = Path(repo) / rel
        data = _lf_bytes(p) if p.is_file() else None
        per_file[rel] = None if data is None else hashlib.sha256(data).hexdigest()
        h.update(rel.encode("utf-8") + b"\0" + (b"missing" if data is None else data) + b"\0")
    return h.hexdigest(), per_file


def docker_server_version() -> str | None:
    try:
        r = subprocess.run(["docker", "version", "--format", "{{.Server.Version}}"], capture_output=True,
                           text=True, timeout=15)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    return r.stdout.strip() or None if r.returncode == 0 else None


def base_images(repo: Path = REPO) -> list[str]:
    """Images a run depends on: the FROM lines of app/Dockerfile and the sandbox's Maven and Semgrep images."""
    images: list[str] = []
    dockerfile = Path(repo) / "app" / "Dockerfile"
    if dockerfile.is_file():
        for line in dockerfile.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^\s*FROM\s+(?:--platform=\S+\s+)?(\S+)", line, re.IGNORECASE)
            if m and m.group(1) not in images:
                images.append(m.group(1))
    try:
        from pipeline.sandbox import MAVEN_IMAGE, SEMGREP_IMAGE
        images += [i for i in (MAVEN_IMAGE, SEMGREP_IMAGE) if i not in images]
    except ImportError:
        pass
    return images


def image_digests(images: list[str], run=None) -> dict[str, dict]:
    """{image: {"id": sha256 image ID or None, "repo_digests": [...], "error": reason or None}} from the LOCAL
    Docker image store (nothing is pulled). A tag records which content it resolved to at run time.
    run defaults to subprocess.run looked up at CALL time (not bound at import), so a replaced runner is obeyed."""
    run = run or subprocess.run
    out: dict[str, dict] = {}
    for img in images:
        try:
            r = run(["docker", "image", "inspect", "--format", "{{.Id}}|{{json .RepoDigests}}", img],
                    capture_output=True, text=True, timeout=15)
        except (FileNotFoundError, subprocess.TimeoutExpired) as e:
            out[img] = {"id": None, "repo_digests": None, "error": type(e).__name__}
            continue
        if r.returncode != 0:
            out[img] = {"id": None, "repo_digests": None,
                        "error": (r.stderr or "").strip()[:200] or f"exit {r.returncode}"}
            continue
        image_id, _, digests = r.stdout.strip().partition("|")
        try:
            repo_digests = json.loads(digests) if digests else None
        except ValueError:
            repo_digests = None
        out[img] = {"id": image_id or None, "repo_digests": repo_digests, "error": None}
    return out


def collect(cfg: dict, repo: Path = REPO, env: dict | None = None, *, docker_images: bool = True) -> dict:
    env = dict(os.environ) if env is None else env
    porcelain = _git(["status", "--porcelain"], repo, strip=False)
    changed = None if porcelain is None else dirty_files(porcelain)
    combined, per_file = config_files_sha256(repo)
    return {
        "provenance_version": PROVENANCE_VERSION,
        "git_head": _git(["rev-parse", "HEAD"], repo),
        "git_branch": _git(["rev-parse", "--abbrev-ref", "HEAD"], repo),
        "git_dirty": None if changed is None else bool(changed),
        "git_dirty_files": changed,
        "code_sha256": code_sha256(repo),
        "prompts_sha256": prompts_sha256(),
        "config_sha256": combined,
        "config_files_sha256": per_file,
        "decision_config_sha256": config_sha256(cfg),
        "service_pom_sha256": config_files_sha256(repo, ("app/pom.xml",))[1]["app/pom.xml"],
        "llm_base_url": env.get("LLM_BASE_URL") or None,
        "llm_model": env.get("LLM_MODEL") or None,
        "python": platform.python_version(),
        "os": platform.platform(),
        "docker_server": docker_server_version(),
        "images": image_digests(base_images(repo)) if docker_images else None,
    }
