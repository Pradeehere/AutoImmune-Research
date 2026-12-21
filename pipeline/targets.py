"""Pinned local source acquisition and adapter-owned validation commands."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Protocol
from uuid import uuid4

from pipeline import sandbox
from pipeline.decide import is_high_severity
from pipeline.source_policy import FORBIDDEN_PARTS


class TargetError(ValueError):
    """An invalid or unsupported project request."""


_DIGEST = re.compile(r"sha256:[a-f0-9]{64}")
_COMMIT = re.compile(r"(?:[a-f0-9]{40}|[a-f0-9]{64})")
_SLUG = re.compile(r"[a-z][a-z0-9-]{2,39}")
_SAFE_COMPONENT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}")
_JAVA_TEST = re.compile(r"(?:[a-zA-Z_]\w*\.)*[a-zA-Z_]\w*(?:#[a-zA-Z_]\w*)?", re.ASCII)
_PYTHON_TEST = re.compile(r"tests/(?:[\w-]+/)*test_[\w-]+\.py(?:::[A-Za-z_]\w*){0,2}", re.ASCII)
_EXCLUDED = {"faults", "oracle", "results", "runs", "cache", *FORBIDDEN_PARTS}
_MAX_BLOB = 1024 * 1024
_MAX_SOURCE = 32 * _MAX_BLOB
LOG_TAIL = 4000
_MAX_TESTS = 1_000_000


def source_path(name: str) -> PurePosixPath:
    parts = name.split("/")
    if len(name) > 240 or any(
        not _SAFE_COMPONENT.fullmatch(part)
        or part.endswith(".")
        or part.split(".")[0].upper() in sandbox.WINDOWS_DEVICE_NAMES
        for part in parts
    ):
        raise TargetError(f"unsupported source path {name!r}")
    if any(part.lower() in _EXCLUDED or part.lower().startswith("oracle_") for part in parts):
        raise TargetError(f"protected source path {name!r}")
    return PurePosixPath(name)


class TargetAdapter(Protocol):
    marker: str
    test_root: str
    report_glob: str
    production_root: str
    extension: str

    def commands(self, test: str) -> tuple[tuple[str, ...], ...]: ...


@dataclass(frozen=True)
class Maven:
    marker = "pom.xml"
    test_root = "src/test/"
    report_glob = "target/surefire-reports/TEST-*.xml"
    production_root = "src/main/java/"
    extension = ".java"

    def commands(self, test: str) -> tuple[tuple[str, ...], ...]:
        if not _JAVA_TEST.fullmatch(test):
            raise TargetError("Maven selector must be a class or class#method")
        prefix = ("mvn", *sandbox.MVN)
        return (prefix + ("compile",), prefix + (f"-Dtest={test}", "test"), prefix + ("test",))


@dataclass(frozen=True)
class Python:
    marker = "pyproject.toml"
    test_root = "tests/"
    report_glob = "reports.xml"
    production_root = "src/"
    extension = ".py"

    def commands(self, test: str) -> tuple[tuple[str, ...], ...]:
        if not _PYTHON_TEST.fullmatch(test):
            raise TargetError("pytest selector must name a test file under tests/ and optional test nodes")
        prefix = ("python", "-m", "pytest", "-p", "no:cacheprovider", "--junitxml=reports.xml")
        return (
            ("python", "-m", "compileall", "-q", "src"),
            prefix + ("--", test),
            prefix + ("--", "tests"),
        )


ADAPTERS: dict[str, TargetAdapter] = {"java-maven": Maven(), "python-pytest": Python()}


@dataclass(frozen=True)
class Target:
    slug: str
    adapter: str
    revision: str
    runner: str
    license: str
    consent_ref: str
    test: str
    source_dir: str
    production_roots: tuple[str, ...]

    @classmethod
    def from_json(cls, raw: bytes) -> Target:
        def unique_keys(pairs):
            result = dict(pairs)
            if len(result) != len(pairs):
                raise TargetError("duplicate target manifest key")
            return result

        if len(raw) > 16_384:
            raise TargetError("target manifest exceeds 16 KiB")
        try:
            data = json.loads(raw, object_pairs_hook=unique_keys)
        except (ValueError, UnicodeError) as exc:
            raise TargetError(f"invalid target manifest: {exc}") from exc
        fields = {"schema_version", "slug", "adapter", "revision", "runner", "license", "consent_ref", "source_dir",
                  "test", "production_roots"}
        if (not isinstance(data, dict) or set(data) != fields
                or type(data["schema_version"]) is not int or data["schema_version"] != 1):
            raise TargetError("expected exactly the target manifest v1 fields")
        if any(not isinstance(data[key], str) or not 0 < len(data[key]) <= 256
               for key in fields - {"schema_version", "production_roots"}):
            raise TargetError("invalid target manifest text field")
        adapter = ADAPTERS.get(data["adapter"])
        if adapter is None:
            raise TargetError(f"unsupported adapter {data['adapter']!r}")
        if (not _SLUG.fullmatch(data["slug"]) or not _DIGEST.fullmatch(data["runner"])
                or not _COMMIT.fullmatch(data["revision"])):
            raise TargetError("invalid slug, pinned image ID or full source commit")
        if data["source_dir"] != ".":
            source_path(data["source_dir"])
        roots = data["production_roots"]
        if not isinstance(roots, list) or not 1 <= len(roots) <= 16 or any(
            not isinstance(root, str) or not root.endswith("/") for root in roots
        ):
            raise TargetError("production_roots must contain 1–16 directory paths with trailing slashes")
        for root in roots:
            source_path(root[:-1])
            if not root.startswith(adapter.production_root) or root == adapter.production_root:
                raise TargetError(f"production root must narrow the adapter root {adapter.production_root}")
        adapter.commands(data["test"])
        return cls(**{key: data[key] for key in fields - {"schema_version", "production_roots"}},
                   production_roots=tuple(roots))


@dataclass(frozen=True)
class SourceEntry:
    path: str
    oid: str
    size: int


def _git(repo: Path, *args: str, content: bytes | None = None) -> bytes:
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0",
               GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1")
    try:
        result = subprocess.run(
            ["git", "--no-replace-objects", "-c", f"safe.directory={repo.resolve().as_posix()}",
             "-C", str(repo), *args],
            env=env, input=content, capture_output=True, check=False, timeout=45,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise TargetError(f"Git source read failed: {exc}") from exc
    if result.returncode:
        raise TargetError(f"Git source read failed for {args[0]} (exit {result.returncode})")
    return result.stdout


def source_entries(target: Target, git_root: Path, approved_root: Path) -> tuple[SourceEntry, ...]:
    root = git_root.resolve(strict=True)
    if not root.is_dir() or root != approved_root.resolve(strict=True):
        raise TargetError("source is outside the approved local repository")
    if Path(_git(root, "rev-parse", "--show-toplevel").decode("utf-8").strip()).resolve() != root:
        raise TargetError("approved source path must identify the Git checkout root")
    if _git(root, "cat-file", "-t", target.revision).strip() != b"commit":
        raise TargetError("pinned source object is not a Git commit")
    try:
        prefix = "" if target.source_dir == "." else target.source_dir + "/"
        query = ("--", f":(literal){prefix}") if prefix else ()
        tree = _git(root, "ls-tree", "-r", "-l", "-z", target.revision, *query).decode("utf-8")
        records = tree.split("\0")[:-1]
        if not 1 <= len(records) <= 20_000:
            raise TargetError("invalid source tree file count")
        entries = []
        seen: dict[str, str] = {}
        size_total = 0
        for record in records:
            metadata, name = record.split("\t", 1)
            mode, kind, oid, size = metadata.split()
            if not name.startswith(prefix):
                raise TargetError("Git returned an entry outside the selected source directory")
            name = name[len(prefix):]
            if name in {".dockerignore", ".gitignore", ".gitattributes"} and mode == "100644":
                continue
            relative = source_path(name)
            if mode not in {"100644", "100755"} or kind != "blob":
                raise TargetError(f"source entry is not a regular file: {name}")
            for path in (relative, *relative.parents):
                key = path.as_posix()
                if seen.setdefault(key.casefold(), key) != key:
                    raise TargetError(f"case-insensitive source path collision: {name}")
            length = int(size)
            size_total += length
            if not 0 <= length <= _MAX_BLOB or size_total > _MAX_SOURCE:
                raise TargetError("source tree exceeds the intake size limit")
            entries.append(SourceEntry(name, oid, length))
    except (UnicodeError, ValueError) as exc:
        if isinstance(exc, TargetError):
            raise
        raise TargetError("could not parse Git tree metadata") from exc
    adapter = ADAPTERS[target.adapter]
    paths = {entry.path for entry in entries}
    selected_file = target.test.split("::", 1)[0]
    if (adapter.marker not in paths or not any(path.startswith(adapter.test_root) for path in paths)
            or (target.adapter == "python-pytest" and selected_file not in paths)
            or any(not any(path.startswith(prefix) and path.endswith(adapter.extension) for path in paths)
                   for prefix in target.production_roots)):
        raise TargetError("source tree lacks the adapter build marker, selected test or production files")
    return tuple(entries)


def materialize(repo: Path, entries: tuple[SourceEntry, ...], destination: Path) -> str:
    requested = b"".join(entry.oid.encode("ascii") + b"\n" for entry in entries)
    answer = _git(repo, "cat-file", "--batch", content=requested)
    digest = hashlib.sha256()
    offset = 0
    for entry in entries:
        expected = f"{entry.oid} blob {entry.size}\n".encode("ascii")
        if not answer.startswith(expected, offset):
            raise TargetError("Git blob metadata changed during acquisition")
        start = offset + len(expected)
        end = start + entry.size
        if answer[end:end + 1] != b"\n":
            raise TargetError("Git blob was incomplete")
        payload = answer[start:end]
        offset = end + 1
        path = destination.joinpath(*source_path(entry.path).parts)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as file:
            file.write(payload)
        digest.update(entry.path.encode("utf-8") + b"\0" + hashlib.sha256(payload).digest())
    if offset != len(answer):
        raise TargetError("Git returned unrequested blob data")
    return digest.hexdigest()


def check_target(target: Target, approved_root: Path) -> dict:
    """Read-only onboarding check for an owner-approved local Git checkout."""
    entries = source_entries(target, approved_root, approved_root)
    with tempfile.TemporaryDirectory(prefix=f"autoimmune-{target.slug}-") as tmp:
        digest = materialize(approved_root, entries, Path(tmp))
    return {
        "slug": target.slug,
        "adapter": target.adapter,
        "revision": target.revision,
        "runner": target.runner,
        "source_sha256": digest,
        "files": len(entries),
        "license": target.license,
        "consent_ref": target.consent_ref,
        "capabilities": {"inspect_source": True, "deploy": False},
    }


def _execute(target: Target, workspace: Path, command: tuple[str, ...]) -> sandbox.Exec:
    name = f"{target.slug}-{uuid4().hex}"
    mounts = [(str(workspace), "/work", "rw")]
    if target.adapter == "java-maven":
        mounts.append((sandbox.M2_VOLUME, "/m2", "ro"))
    args = sandbox.sandbox_args(name, mounts, workdir="/work")
    args += ["--pull", "never", "--read-only", "--tmpfs", "/tmp:rw,nosuid,nodev,size=256m",
             "--entrypoint", command[0], target.runner, *command[1:]]
    return sandbox.run_container(name, args, timeout=180)


def _storable(text: str) -> str:
    """Text from untrusted code without what jsonb cannot store: control characters and lone surrogates (a file name
    that is not UTF-8 has them)."""
    return "".join(ch for ch in text if ch in "\n\t" or (ch >= " " and not "\ud800" <= ch <= "\udfff"))


def _log_tail(result: sandbox.Exec) -> dict:
    """The end of the container's output, for the person who reads the record."""
    text = _storable(result.output.strip()[-LOG_TAIL:])
    return {"log_tail": text} if text else {}


def _tests(workspace: Path, pattern: str, result: sandbox.Exec) -> dict:
    suites, error = sandbox.parse_surefire_reports(workspace, report_glob=pattern)
    if suites is not None and max(suite[key] for suite in suites for key in sandbox.COUNTS) > _MAX_TESTS:
        suites, error = None, f"a test report claims more than {_MAX_TESTS} tests"
    totals = None if suites is None else {
        key: sum(suite[key] for suite in suites) for key in sandbox.COUNTS
    }
    status = sandbox.classify(result)
    if status == "pass":
        if totals is None or not 0 < totals["tests"] - totals["skipped"]:
            status = "error"
        elif totals["errors"] or totals["failures"] or totals["skipped"]:
            status = "fail"
    return {"status": status, "exit_code": result.exit_code, "seconds": result.seconds,
            "tests": totals, "error": None if error is None else _storable(error), **_log_tail(result)}


def validate_target(target: Target, approved_root: Path, diff: str, progress=lambda step, status: None) -> dict:
    """Validate a scoped repair on a pinned target with deployment disabled. progress(step, status) is told when a
    step starts and how it ended; it has no influence on the result."""
    adapter = ADAPTERS[target.adapter]
    if len(diff.encode("utf-8")) > _MAX_BLOB:
        raise TargetError("candidate diff exceeds 1 MiB")
    policy = sandbox.patch_policy(diff, target.production_roots)
    if not policy["ok"] or any(not path.endswith(adapter.extension) for path in policy["paths"]):
        violations = policy["violations"] or ["candidate touches a file outside the adapter language"]
        raise TargetError("candidate violates production scope: " + ", ".join(violations))
    entries = source_entries(target, approved_root, approved_root)
    compile_command, target_command, suite_command = adapter.commands(target.test)
    gates: dict[str, dict] = {name: {"status": "not_run"} for name in sandbox.GATES}
    result = {"revision": target.revision, "adapter": target.adapter, "gates": gates, "deployed": False}
    with tempfile.TemporaryDirectory(prefix=f"autoimmune-{target.slug}-") as tmp:
        root = Path(tmp)

        def workspace(name: str, patched: bool = False) -> Path:
            path = root / name
            path.mkdir()
            materialize(approved_root, entries, path)
            if list(path.glob(adapter.report_glob)):
                raise TargetError("pinned source contains pre-existing test reports")
            if patched:
                check = sandbox._git_apply(path, diff, check=True)
                if check.returncode:
                    raise TargetError("candidate failed git apply --check")
                sandbox._apply_verified(path, diff, "candidate")
            return path

        progress("baseline", "running")
        baseline = workspace("baseline-test")
        original = _tests(baseline, adapter.report_glob, _execute(target, baseline, target_command))
        result["baseline_target"] = original
        progress("baseline", original["status"])
        original_counts = original["tests"] or {}
        if original["status"] != "fail" or not original_counts.get("failures") or original_counts.get("errors"):
            # V0-V3 stay not_run (never a pass). Say why: an erroring test (for example an uncaught exception)
            # or a passing test does not show that the target test detects the fault.
            result["not_run_reason"] = (
                "baseline target test must fail by assertion on the unpatched source "
                f"(status {original['status']}, failures {original_counts.get('failures', 0)}, "
                f"errors {original_counts.get('errors', 0)})")
            return result

        progress("V0", "running")
        compile_result = _execute(target, workspace("compile", patched=True), compile_command)
        gates["V0"] = {"status": sandbox.classify(compile_result), "exit_code": compile_result.exit_code,
                       "seconds": compile_result.seconds, **_log_tail(compile_result)}
        progress("V0", gates["V0"]["status"])
        if gates["V0"]["status"] != "pass":
            return result
        for name, command in (("V1", target_command), ("V2", suite_command)):
            progress(name, "running")
            path = workspace(name, patched=True)
            gates[name] = _tests(path, adapter.report_glob, _execute(target, path, command))
            progress(name, gates[name]["status"])
            if gates[name]["status"] != "pass":
                return result
        progress("V3", "running")
        options: dict = {"scan_roots": tuple(prefix.rstrip("/") for prefix in target.production_roots),
                   "extension": adapter.extension, "file_prefix": "",
                   "rules_file": "semgrep-python.yml" if target.adapter == "python-pytest" else "semgrep-v2.yml"}
        baseline_scan, before, baseline_error, _ = sandbox._semgrep(
            workspace("baseline-scan"), sandbox.REPO, 180, **options)
        if baseline_error is not None or before is None:
            gates["V3"] = {"status": "timeout" if baseline_scan.timed_out else "error", "error": baseline_error}
            progress("V3", gates["V3"]["status"])
            return result
        scan, after, error, _ = sandbox._semgrep(workspace("scan", patched=True), sandbox.REPO, 180, **options)
        if error is not None or after is None:
            gates["V3"] = {"status": "timeout" if scan.timed_out else "error", "error": error}
            progress("V3", gates["V3"]["status"])
            return result
        findings = sandbox.new_findings(before, after)
        gates["V3"] = {"status": "fail" if any(is_high_severity(f["severity"]) for f in findings) else "pass",
                       "new_findings": findings, "seconds": baseline_scan.seconds + scan.seconds}
        progress("V3", gates["V3"]["status"])
        return result
