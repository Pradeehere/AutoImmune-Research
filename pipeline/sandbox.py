"""Validation gates V0-V3 for one candidate patch, each in a locked-down Docker container, plus the overfitting check.

    run_gates(fault_id, patch, run_id) -> dict, also written to runs/<run_id>/<candidate_id>/gates.json

Workspace: a temp copy of app/ with faults/<id>/inject.diff applied (the "baseline"), then the candidate
diff (the "patched" tree). Each gate gets a fresh copy of the tree it needs:
  V0  patch scope policy, then git apply --check on the host, the real apply (its exit code, its effect on every
      touched file, and a before/after snapshot of the whole tree: nothing the diff's headers do not name may be
      created, changed or deleted), then `mvn -o -q compile`
  V1  `mvn -o test -Dtest=<target test class>` with faults/<id>/target_test/*.java copied into fault.json's
      test_dir; pass needs exit 0 AND surefire reports showing the target class ran >= 1 test with no failure,
      error or skip
  V2  `mvn -o test`: the existing app/ suite only (no target test); pass needs exit 0 AND surefire reports
      showing >= 1 executed (not skipped) test, no failure or error, and >= 1 executed test in every test class
      of the unpatched app/src/test (surefire default includes)
  V3  Semgrep (config/semgrep.yml, or the rules an experiment names; offline, nosemgrep comments ignored) on baseline and patched production code;
      only NEW findings count. fail = a new finding whose severity is high (ERROR/HIGH/CRITICAL) or missing or
      unknown; new WARNING/INFO findings are recorded and leave the status pass (decide.py turns them into
      ESCALATE). Any Semgrep error about a production file, a skipped rule, or a production .java file missing
      from paths.scanned is an error.
Gates run in order and stop at the first that does not pass; the rest are "not_run". passed_all covers V0-V3.

Overfitting check (pipeline/overfit.py): NOT a gate (the gate id V4 is reserved by contracts/v1 for a study gate), so
it is recorded beside the gates, in gates.json's top-level "overfit" entry, never inside "gates". It runs on the HOST
after V3 passes, with no container and no candidate code: it reads only the diff and the visible target test (the
files V1 copies). fail = the patch adds an equality test on a value the target test sends or expects (F06:
`|| id == 2` for GET /api/orders/2/discount); a diff with no .java file is a pass with check_status
"not_applicable"; a diff it cannot read, or a crash of the check, is an error; V3 not passing leaves it "not_run".
decide.py turns its fail into ESCALATE, never REJECT (the comparison may be a real rule, so a human looks).
Status is pass / fail / error / timeout / not_run. A timeout, a tool error or missing test evidence is never a pass.

Patch scope policy (V0, before git apply): every path the diff names (both 'diff --git' names, every ---/+++
name with git -p1 semantics, every rename/copy name) must lie under config allowed_patch_roots (default
app/src/main/) with no component starting with "." or named target (the gate trees never contain target/
directories), no '..' and no character or name Windows would reinterpret. A file section may carry only the git
header lines index, new file mode 100644 and deleted file mode 100644 (plus its ---/+++ names); every other line
in git's header table (old/new mode, copy from/to, rename from/to/old/new, (dis)similarity index) is refused, as
are binary patches, symlinks and other non-100644 modes and an unreadable file list (V0 "fail", step "patch
policy"). The policy reads the diff; the snapshot check after the real apply does not, so a path the parser
missed but git wrote is still caught (V0 "error", step "git apply"; SandboxError in prepare_patched_app).
Together they keep a candidate away from .mvn/, the pom, the Dockerfile, src/test and a .semgrepignore.

git runs isolated from any enclosing repository (GIT_DIR/GIT_WORK_TREE/GIT_INDEX_FILE dropped,
GIT_CEILING_DIRECTORIES set), otherwise `git apply` silently skips 'diff --git' patches inside a work tree.

Container: --network none, --memory 2g with --memory-swap 2g (no swap beyond the limit), --cpus 2,
--pids-limit 512, --cap-drop ALL, no-new-privileges,
non-root user, the autoimmune-m2 Maven cache mounted read-only (a candidate cannot poison it).
hidden_tests/ and labels.json are never copied, mounted or read. gates.json carries no candidate_kind.

gates-v1 -> gates-v2 (P01): scope policy, apply checks (exit code, per-file effect, whole-tree snapshot) and git
isolation, surefire evidence for V1/V2 (executed = tests - skipped; V2 also every existing test class) and forced
test flags, V3 --disable-nosem / error / coverage / unknown-severity rules, fault.json test_dir, and V0
host_seconds / container_seconds ("seconds" keeps its v1 meaning: the whole V0 step). gates.json records
gates_version.

gates-v2 -> gates-v3 (2026-12-15): --memory-swap equals --memory. Docker's default let a container use the same
amount again in swap, so a candidate held 2.8 GiB under "--memory 2g" before it was killed
(tests/test_runtime_isolation.py). This is the P02 sandbox profile's memory_swap_mb (compatibility check E-04).

gates-v3 -> gates-v4 (2026-12-17): the overfitting check (overfit-v1) runs after V3 and is recorded with its hits in
gates.json's new top-level "overfit" entry (log: overfit.log). The gates themselves, GATES and passed_all are
unchanged.
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import yaml

from pipeline import overfit, overfit_v3
from pipeline.decide import allowed_roots, is_high_severity, normalise_path, parse_diff, strip_component

GATES_VERSION = "gates-v4"
REPO = Path(__file__).resolve().parents[1]
MAVEN_IMAGE = "maven:3.9-eclipse-temurin-17"
SEMGREP_IMAGE = "semgrep/semgrep:1.100.0"
M2_VOLUME = "autoimmune-m2"
TEST_DIR = "app/src/test/java/com/autoimmune/orders"      # default when fault.json has no test_dir
GATES = ("V0", "V1", "V2", "V3")
LOG_TAIL_LINES = 25
MVN = ["-o", "-B", "-Dmaven.repo.local=/m2/repository", "-Duser.home=/tmp"]
# V1/V2: tests must really run; command-line values for the properties a candidate could otherwise flip.
MVN_TEST_FLAGS = ["-DskipTests=false", "-Dmaven.test.skip=false", "-Dmaven.test.failure.ignore=false",
                  "-Dsurefire.failIfNoSpecifiedTests=true"]
REGULAR_FILE_MODE = "100644"
# The only git extended-header lines a file section may carry (decide.GIT_HEADER_OPS lists every one git reads).
ALLOWED_HEADER_OPS = ("---", "+++", "index", "new file mode", "deleted file mode")
MAX_REPORT_BYTES = 20_000_000
COUNTS = ("tests", "failures", "errors", "skipped")
# maven-surefire-plugin's default includes (app/pom.xml configures none); inner classes ('$') are excluded.
SUREFIRE_INCLUDES = ("Test*.java", "*Test.java", "*Tests.java", "*TestCase.java")
# Variables that point git at a repository; dropped so the sandbox's git never sees an enclosing one.
GIT_REPO_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY",
                 "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE", "GIT_PREFIX", "GIT_DISCOVERY_ACROSS_FILESYSTEM",
                 "GIT_CEILING_DIRECTORIES")
UNSAFE_PATH_CHARS = set('\\:*?"<>|')
WINDOWS_DEVICE_NAMES = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(10)), *(f"LPT{i}" for i in range(10))}
# Output that means the environment, not the candidate, failed.
TOOL_ERROR_MARKERS = (
    "in offline mode", "Non-resolvable parent POM", "Could not resolve dependencies",
    "Unable to find image", "Error response from daemon", "OCI runtime", "Cannot connect to the Docker daemon",
    "Could not create local repository", "LocalRepositoryNotAccessibleException",
)
# The container user may not write to its own copy of the source (tree owned by root, for example).
UNWRITABLE_WORK = re.compile(r"Cannot create resource output directory: /work/|/work/[^\n]{0,300}Permission denied"
                             r"|(?:Permission denied|AccessDeniedException)[^\n]{0,20}/work/")
# What untrusted code may write before its container is stopped. A stopped container is an error, never a pass.
OUTPUT_KEEP = 4 * 1024 * 1024               # bytes kept of each stream from its start, and as many from its end
OUTPUT_CAP = 64 * 1024 * 1024               # both streams together
WORKSPACE_CAP = 1024 * 1024 * 1024          # the writable folders of the container together
WORKSPACE_CHECK_S = 5


class SandboxError(RuntimeError):
    """The sandbox itself could not be set up (e.g. inject.diff does not apply)."""


def sandbox_user() -> str:
    """Host uid:gid on Linux/macOS (so the host can delete what the container writes), else 1000:1000; never root.
    Where the host user is root, run_container() gives the container's folders to 1000:1000."""
    if hasattr(os, "getuid") and os.getuid() != 0:
        return f"{os.getuid()}:{os.getgid()}"
    return "1000:1000"


def _host_folders(args: list[str], mode: str | None = None) -> list[Path]:
    """The host folders that `docker run` arguments mount (with this mode only), named volumes left out."""
    mounts = [value.rsplit(":", 2) for flag, value in zip(args, args[1:]) if flag == "-v"]
    return [Path(m[0]) for m in mounts if len(m) == 3 and mode in (None, m[2]) and os.path.isabs(m[0]) and os.path.isdir(m[0])]


def _give_to_sandbox_user(args: list[str]) -> None:
    """Host user root (a CI container, for example): the sandbox does not run as root, so it could not write to a tree
    that root copied. Only throwaway copies under the temp folder change their owner, and no link is followed."""
    if not hasattr(os, "getuid") or os.getuid() != 0:
        return
    uid, gid = map(int, sandbox_user().split(":"))
    temporary = Path(tempfile.gettempdir()).resolve()
    for folder in _host_folders(args):
        if folder.resolve().is_relative_to(temporary) and folder.resolve() != temporary:
            os.chown(folder, uid, gid)
            for path, folders, files in os.walk(folder, followlinks=False):
                for name in folders + files:
                    os.chown(os.path.join(path, name), uid, gid, follow_symlinks=False)


def load_config(repo: Path = REPO) -> dict:
    return yaml.safe_load((repo / "config" / "decision.yaml").read_text(encoding="utf-8"))


def sandbox_args(name: str, mounts: list[tuple[str, str, str]], workdir: str | None = None,
                 network: str = "none") -> list[str]:
    """`docker run` arguments up to (not including) the image. mounts: (host path or volume, container path, ro|rw)."""
    args = ["docker", "run", "--rm", "--name", name, "--network", network,
            "--memory", "2g", "--memory-swap", "2g", "--cpus", "2", "--pids-limit", "512",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--user", sandbox_user(), "-e", "HOME=/tmp"]
    for host, container, mode in mounts:
        args += ["-v", f"{host}:{container}:{mode}"]
    if workdir:
        args += ["-w", workdir]
    return args


@dataclass
class Exec:
    exit_code: int | None
    seconds: float
    stdout: str
    stderr: str
    timed_out: bool = False

    @property
    def output(self) -> str:
        return self.stdout + ("\n" if self.stdout and self.stderr else "") + self.stderr


def _decode(data) -> str:
    if data is None:
        return ""
    return data.decode("utf-8", "replace") if isinstance(data, bytes) else data


class _Stream:
    """One output stream of a container. A thread empties the pipe and keeps the start and the end of what came, so
    untrusted code cannot fill this computer's memory. seen(n) is told about every chunk."""

    def __init__(self, seen):
        self.first, self.last, self.cut, self.seen = bytearray(), bytearray(), 0, seen
        reader, self.writer = os.pipe()
        self.thread = threading.Thread(target=self._read, args=(reader,), daemon=True)
        self.thread.start()

    def _read(self, reader: int) -> None:
        with open(reader, "rb", buffering=0) as pipe:
            while chunk := pipe.read(1 << 16):
                room = OUTPUT_KEEP - len(self.first)
                self.first += chunk[:room]
                self.last += chunk[room:]
                if (extra := len(self.last) - OUTPUT_KEEP) > OUTPUT_KEEP:
                    del self.last[:extra]
                    self.cut += extra
                self.seen(len(chunk))

    def text(self) -> str:
        """The output so far; the docker command has ended. A helper process it left behind can keep the pipe open."""
        os.close(self.writer)
        self.thread.join(10)
        middle = f"\n[... {self.cut} bytes of output were cut here ...]\n".encode() if self.cut else b""
        return _decode(bytes(self.first) + middle + bytes(self.last)).replace("\r\n", "\n").replace("\r", "\n")


class _Limits:
    """Stops a container that writes more than OUTPUT_CAP or WORKSPACE_CAP. reason says which."""

    def __init__(self, name: str, folders: list[Path]):
        self.name, self.folders, self.bytes = name, folders, 0
        self.reason: str | None = None
        self._lock, self._done = threading.Lock(), threading.Event()
        self._thread = threading.Thread(target=self._watch, daemon=True)
        self._thread.start()

    def output(self, count: int) -> None:
        with self._lock:
            self.bytes += count
        if self.bytes > OUTPUT_CAP:
            self._stop(f"it wrote more than {OUTPUT_CAP // 2**20} MiB of output")

    def _watch(self) -> None:
        while self.folders and self.reason is None and not self._done.wait(WORKSPACE_CHECK_S):
            if sum(_size(folder) for folder in self.folders) > WORKSPACE_CAP:
                self._stop(f"its workspace grew beyond {WORKSPACE_CAP // 2**20} MiB")

    def _stop(self, reason: str) -> None:
        with self._lock:
            if self.reason is not None:
                return
            self.reason = reason
        try:
            subprocess.run(["docker", "kill", self.name], capture_output=True, timeout=15)
        except (OSError, subprocess.TimeoutExpired):
            pass                                            # the time limit still ends it, and the result is an error

    def end(self) -> None:
        self._done.set()
        self._thread.join(20)


def _size(folder: Path) -> int:
    total = 0
    for path, _, files in os.walk(folder, followlinks=False):
        for name in files:
            try:
                total += os.lstat(os.path.join(path, name)).st_size
            except OSError:
                pass                                        # removed meanwhile
    return total


def run_container(name: str, args: list[str], timeout: float) -> Exec:
    """Run `docker run --name <name> ...`; on any outcome force-remove the container."""
    start = time.monotonic()
    cleanup_error = None
    limits = _Limits(name, _host_folders(args, "rw"))
    out, err = _Stream(limits.output), _Stream(limits.output)
    code, timed_out, problem = None, False, None
    try:
        _give_to_sandbox_user(args)
        code = subprocess.run(args, stdout=out.writer, stderr=err.writer, timeout=timeout).returncode
    except subprocess.TimeoutExpired:
        timed_out = True
    except OSError as e:
        problem = f"could not start docker: {e}"
    finally:
        seconds = time.monotonic() - start
        execution = Exec(code, seconds, out.text(), err.text(), timed_out=timed_out)
        limits.end()
        if limits.reason:
            execution.exit_code, problem = None, f"the container was stopped: {limits.reason}"
        if problem:
            execution.stderr = "\n".join(filter(None, (execution.stderr, problem)))
        try:
            cleanup = subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=15)
            if cleanup.returncode and "No such container" not in _decode(cleanup.stderr):
                cleanup_error = "container removal failed"
        except (OSError, subprocess.TimeoutExpired) as exc:
            cleanup_error = f"container removal failed: {type(exc).__name__}"
    if cleanup_error:
        execution.exit_code = None
        execution.stderr = "\n".join(filter(None, (execution.stderr, cleanup_error)))
    return execution


def classify(ex: Exec) -> str:
    if ex.timed_out:
        return "timeout"
    if ex.exit_code == 0:
        return "pass"
    if ex.exit_code is None or ex.exit_code in (125, 126, 127, 137) \
            or any(m in ex.output for m in TOOL_ERROR_MARKERS) or UNWRITABLE_WORK.search(ex.output):
        return "error"
    return "fail"


def _tail(text: str, n: int = LOG_TAIL_LINES) -> str:
    return "\n".join(text.rstrip().splitlines()[-n:])


def _record(status: str, seconds: float, exit_code, log: str, **extra) -> dict:
    return {"status": status, "seconds": round(seconds, 1), "exit_code": exit_code, "log_tail": _tail(log), **extra}


NOT_RUN = {"status": "not_run", "seconds": 0.0, "exit_code": None, "log_tail": ""}


def _container_name(gate: str) -> str:
    return f"autoimmune-{uuid.uuid4().hex[:12]}-{gate.lower()}"


# --------------------------------------------------------------------------- git apply (isolated, verified)

def _git_env(cwd: Path) -> dict:
    """Environment for git in cwd: no inherited repository variables, and repository discovery stops at cwd's
    parent, so git never finds an enclosing work tree (inside one it silently skips 'diff --git' patches)."""
    env = {k: v for k, v in os.environ.items() if k.upper() not in GIT_REPO_VARS}
    env["GIT_CEILING_DIRECTORIES"] = os.path.realpath(Path(cwd).parent)
    return env


def _git_apply(cwd: Path, diff: str, check: bool) -> subprocess.CompletedProcess:
    args = ["git", "apply"] + (["--check"] if check else []) + ["-"]
    text = diff if diff.endswith("\n") else diff + "\n"
    # Bytes, not text mode: on Windows text-mode stdin turns \n into \r\n and git apply then rejects hunks.
    r = subprocess.run(args, cwd=cwd, input=text.encode("utf-8"), capture_output=True, env=_git_env(cwd))
    return subprocess.CompletedProcess(r.args, r.returncode, r.stdout.decode("utf-8", "replace"),
                                       r.stderr.decode("utf-8", "replace"))


def _read(path: Path) -> bytes | None:
    return path.read_bytes() if path.is_file() else None


def _apply_effect_problems(root: Path, files: list[dict], before: dict[str, bytes | None]) -> list[str]:
    """After a successful apply: every added file exists, every deleted file is gone, and every modified file
    changed, unless its hunks are textual no-ops (old side == new side; such a patch changes nothing anyway)."""
    problems = []
    for f in files:
        now = _read(root / f["path"])
        if f["op"] == "delete":
            if now is not None:
                problems.append(f"{f['path']} was not deleted")
        elif f["op"] == "add":
            if now is None:
                problems.append(f"{f['path']} was not created")
        elif now is None:
            problems.append(f"{f['path']} disappeared")
        elif now == before.get(f["path"]) and not f.get("noop"):
            problems.append(f"{f['path']} was not changed")
    return problems


def snapshot(root: Path) -> dict[str, tuple[str, str]]:
    """{relative posix path: (kind, digest)} for every file and symlink under root (symlinks are not followed)."""
    out: dict[str, tuple[str, str]] = {}
    root = Path(root)
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        d = Path(dirpath)
        for name in filenames + [n for n in dirnames if (d / n).is_symlink()]:
            f = d / name
            rel = f.relative_to(root).as_posix()
            try:
                if f.is_symlink():
                    out[rel] = ("symlink", os.readlink(f))
                else:
                    out[rel] = ("file", hashlib.sha256(f.read_bytes()).hexdigest())
            except OSError as e:
                out[rel] = ("unreadable", str(e))
    return out


def unexpected_changes(before: dict, after: dict, named) -> list[str]:
    """Paths a real apply created, changed or deleted although no header of the diff names them. Independent of
    how the diff was parsed: whatever git really did to the tree is compared with what the policy checked.
    (Compared with os.path.normcase, so on Windows a change of letter case is the same file.)"""
    allowed = {os.path.normcase(p) for p in named}
    out = []
    for rel in sorted(before.keys() | after.keys()):
        if before.get(rel) != after.get(rel) and os.path.normcase(rel) not in allowed:
            what = "created" if rel not in before else "deleted" if rel not in after else "changed"
            out.append(f"{rel} was {what} although the diff names no such file")
    return out


def _apply_verified(cwd: Path, diff: str, label: str) -> None:
    """Apply a trusted diff (inject.diff) or an already-gated one; raise SandboxError if git fails, skips it or
    touches a path the diff does not name."""
    files = touched_files(diff)
    named = named_paths(diff)
    before = {f["path"]: _read(cwd / f["path"]) for f in files}
    tree_before = snapshot(cwd)
    r = _git_apply(cwd, diff, check=False)
    if r.returncode != 0:
        raise SandboxError(f"{label} does not apply: {r.stderr.strip()}")
    stray = unexpected_changes(tree_before, snapshot(cwd), named)
    if stray:
        raise SandboxError(f"{label}: git apply changed files the diff's headers do not name: {'; '.join(stray)}")
    problems = _apply_effect_problems(cwd, files, before)
    if not files or problems:
        raise SandboxError(f"{label}: git apply reported success but "
                           f"{'; '.join(problems) or 'no file was named'} (did git skip the patch?)")


def _copy_tree(src: Path, dst: Path) -> Path:
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("target"))
    return dst


def _maven(tree: Path, gate: str, mvn_args: list[str], timeout: float) -> Exec:
    name = _container_name(gate)
    args = sandbox_args(name, [(str(tree), "/work", "rw"), (M2_VOLUME, "/m2", "ro")], workdir="/work")
    return run_container(name, args + ["--entrypoint", "mvn", MAVEN_IMAGE] + MVN + mvn_args, timeout)


# --------------------------------------------------------------------------- V0: patch scope policy

def _path_problems(path: str, roots: list[str]) -> list[str]:
    probs = [f"unsafe character {ch!r} in path" for ch in sorted({c for c in path if c in UNSAFE_PATH_CHARS
                                                                    or ord(c) < 32 or ord(c) == 127})]
    if path.startswith("/"):
        probs.append("absolute path")
    for part in path.strip("/").split("/"):
        if part in ("", ".", ".."):
            probs.append(f"path component {part!r} is not allowed")
        elif part.startswith("."):
            probs.append(f"path component {part!r} starts with '.'")
        elif part.endswith((".", " ")):
            probs.append(f"path component {part!r} ends with '.' or a space")
        elif "~" in part:
            probs.append(f"path component {part!r} contains '~' (a Windows short name could alias another file)")
        elif part.lower() == "target":
            probs.append(f"path component {part!r}: the gates never copy target/ directories, so its code "
                         "would be deployed without being compiled, tested or scanned")
        elif part.split(".")[0].upper() in WINDOWS_DEVICE_NAMES:
            probs.append(f"path component {part!r} is a Windows device name")
    if not any(path.startswith(r) for r in roots):
        probs.append(f"outside the allowed patch roots ({', '.join(roots)})")
    return probs


def _section_files(sec: dict) -> tuple[list[str], list[str], dict | None]:
    """(paths git could write, names that could not be read, {"path", "op"}) for one parsed diff section. The
    paths are every name the section mentions: both 'diff --git' names, every ---/+++ name (git -p1) and every
    rename/copy name (used as written, as git does)."""
    paths, unreadable = [], list(sec["unreadable_names"])
    raw = [*(sec["git"] or ())] + [n for n in sec["header_names"] if n is not None and n != "/dev/null"]
    for name in raw:
        eff = strip_component(name)
        if eff is None:
            unreadable.append(name)
        elif eff not in paths:
            paths.append(eff)
    for key in ("rename_from", "rename_to", "copy_from", "copy_to"):
        if sec[key] and sec[key] not in paths:
            paths.append(sec[key])
    if not paths:
        return paths, unreadable, None
    if sec["new_file_mode"] or (sec["has_header"] and sec["old"] == "/dev/null"):
        op = "add"
    elif sec["deleted_file_mode"] or (sec["has_header"] and sec["new"] == "/dev/null"):
        op = "delete"
    else:
        op = "modify"
    new = strip_component(sec["new"]) if sec["new"] not in (None, "/dev/null") else None
    old = strip_component(sec["old"]) if sec["old"] not in (None, "/dev/null") else None
    git_b = strip_component(sec["git"][1]) if sec["git"] else None
    path = (old if op == "delete" else new) or git_b or paths[0]
    noop = op == "modify" and sec["hunks"] > 0 and sec["changed_hunks"] == 0 and not sec["binary"]
    return paths, unreadable, {"path": path, "op": op, "noop": noop}


def _norm(path) -> str:
    """normalise_path for a path that is not None (normalise_path returns None only for None)."""
    norm = normalise_path(path)
    if norm is None:
        raise TypeError(f"expected a path, got {path!r}")
    return norm


def patch_policy(diff: str, roots=None) -> dict:
    """Decide whether a candidate diff may be applied at all. Returns {"ok", "violations", "files", "paths"}, where
    files is [{"path", "op": add|delete|modify, "noop"}] in the order the diff names them (git -p1 paths, relative
    to the directory that holds app/; noop = every hunk leaves its lines as they were) and paths is every path any
    header of the diff names (the only paths a real apply may create, change or delete)."""
    roots = [_norm(r).rstrip("/") + "/" for r in (roots or allowed_roots({}))]
    parsed = parse_diff(diff)
    violations: list[str] = []
    files: list[dict] = []
    named: list[str] = []
    if not parsed["files"]:
        violations.append("unparseable file list: the diff names no file (no diff --git or ---/+++ header)")
    for sec in parsed["files"]:
        if sec["git_line"] is not None and sec["git"] is None:
            violations.append(f"unparseable file list: cannot read the file names in {sec['git_line'][:200]!r}")
        paths, unreadable, entry = _section_files(sec)
        for name in unreadable:
            violations.append(f"unparseable file list: cannot read the file name {name!r} (bad quoting, or no a/ "
                              "or b/ style prefix to strip)")
        if entry is None:
            if sec["git"] is None and not unreadable:
                violations.append("unparseable file list: a hunk or section without a file header")
            continue
        label = entry["path"]
        for p in paths:
            violations += [f"{p}: {v}" for v in _path_problems(p, roots)]
        if len(paths) > 1:     # git removes the old name and writes the new one, i.e. renames without saying so
            violations.append(f"{label}: one file section names {len(paths)} different paths ({', '.join(paths)}); "
                              "git would move or copy between them")
        if sec["binary"]:
            violations.append(f"{label}: binary patch (cannot be reviewed or sized as text)")
        for kind in ("rename", "copy"):
            if sec[f"{kind}_from"] or sec[f"{kind}_to"]:
                violations.append(f"{label}: {kind} from {sec[f'{kind}_from']} to {sec[f'{kind}_to']} "
                                  "(renames and copies are not allowed)")
        if sec["old_mode"] or sec["new_mode"]:
            violations.append(f"{label}: mode change ({sec['old_mode']} -> {sec['new_mode']})")
        for op in dict.fromkeys(sec["ops"]):
            if op not in ALLOWED_HEADER_OPS:
                violations.append(f"{label}: git header line '{op} ...' is not allowed (a file section may only "
                                  f"carry {', '.join(sorted(ALLOWED_HEADER_OPS))})")
        for mode in (sec["new_file_mode"], sec["deleted_file_mode"], sec["index_mode"]):
            if mode and mode != REGULAR_FILE_MODE:
                violations.append(f"{label}: file mode {mode} (only regular {REGULAR_FILE_MODE} files may be patched)")
        _merge(files, entry)
        named += [p for p in paths if p not in named]
    return {"ok": not violations, "violations": list(dict.fromkeys(violations)), "files": files, "paths": named}


def _merge(files: list[dict], entry: dict) -> None:
    """One entry per path; a file named by several sections is a no-op only if every section is."""
    for f in files:
        if f["path"] == entry["path"]:
            f["noop"] = f["noop"] and entry["noop"]
            return
    files.append(dict(entry))


def named_paths(diff: str) -> list[str]:
    """Every path any header of the diff names (git -p1 for ---/+++ and 'diff --git', as written for rename/copy)."""
    out: list[str] = []
    for sec in parse_diff(diff)["files"]:
        out += [p for p in _section_files(sec)[0] if p not in out]
    return out


def touched_files(diff: str) -> list[dict]:
    """[{"path", "op", "noop"}] the diff touches (git -p1 paths), whether or not the policy allows them."""
    out: list[dict] = []
    for sec in parse_diff(diff)["files"]:
        entry = _section_files(sec)[2]
        if entry:
            _merge(out, entry)
    return out


# --------------------------------------------------------------------------- V1/V2: surefire evidence

def parse_surefire_reports(tree: Path, *, report_glob: str = "target/surefire-reports/TEST-*.xml"
                           ) -> tuple[list[dict] | None, str | None]:
    """Per-suite counts from tree/target/surefire-reports/TEST-*.xml: (suites, None), or (None, why not)."""
    reports = sorted(Path(tree).glob(report_glob))
    if not reports:
        return None, (f"no surefire reports ({report_glob}) were written, "
                      "so no test is known to have run")
    suites = []
    for f in reports:
        if (f.is_symlink() or not f.resolve().is_relative_to(Path(tree).resolve())
                or not f.is_file() or f.stat().st_size > MAX_REPORT_BYTES):
            return None, f"unparseable surefire report {f.name}: not a regular file under {MAX_REPORT_BYTES} bytes"
        try:
            raw = f.read_bytes()
            if b"<!DOCTYPE" in raw.replace(b"\0", b"").upper():
                return None, f"unparseable surefire report {f.name}: DTD is not allowed"
            root = ET.fromstring(raw)
        except (ET.ParseError, OSError) as e:
            return None, f"unparseable surefire report {f.name}: {e}"
        nodes = [root] if root.tag == "testsuite" else list(root.iter("testsuite")) if root.tag == "testsuites" else []
        if not nodes:
            return None, f"unparseable surefire report {f.name}: no <testsuite> element"
        for n in nodes:
            try:
                counts = {k: int(n.get(k, "")) for k in COUNTS}     # missing -> int("") -> ValueError
            except (TypeError, ValueError):
                return None, f"unparseable surefire report {f.name}: missing or non-integer test counts"
            if min(counts.values()) < 0:
                return None, f"unparseable surefire report {f.name}: negative test counts"
            suites.append({"suite": n.get("name") or "", **counts})
    return suites, None


def existing_test_classes(app: Path) -> list[str]:
    """Fully qualified names of the test classes surefire runs by default from app/src/test/java (default
    includes; abstract classes and interfaces are left out because they produce no report)."""
    root = Path(app) / "src" / "test" / "java"
    out = []
    for f in sorted(root.rglob("*.java")) if root.is_dir() else []:
        if "$" in f.name or not any(fnmatch.fnmatchcase(f.name, pat) for pat in SUREFIRE_INCLUDES):
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        if re.search(rf"\b(?:abstract\s+class|interface)\s+{re.escape(f.stem)}\b", text):
            continue
        out.append(f.relative_to(root).with_suffix("").as_posix().replace("/", "."))
    return out


def _executed(counts: dict) -> int:
    """Tests that really ran: surefire's 'tests' includes skipped ones."""
    return counts["tests"] - counts["skipped"]


def _class_counts(suites: list[dict], cls: str) -> dict:
    """Counts of a class's suites (the class itself and its nested classes, 'cls$Inner')."""
    mine = [s for s in suites if s["suite"] == cls or s["suite"].startswith(cls + "$")]
    return {k: sum(s[k] for s in mine) for k in COUNTS}


def _summarise(suites: list[dict], target: str | None, required: list[str] | None = None) -> dict:
    rep = {"suites": suites, "totals": {k: sum(s[k] for s in suites) for k in COUNTS}}
    if target:
        rep["target"] = {"suite": target, **_class_counts(suites, target)}
    if required is not None:
        not_run = [c for c in required if _executed(_class_counts(suites, c)) < 1]
        rep["required_classes"] = {"classes": list(required), "not_run": not_run}
    return rep


def _judge_tests(ex: Exec, tree: Path, target: str | None,
                 required: list[str] | None = None) -> tuple[str, str | None, dict | None]:
    """(status, evidence sentence, test_reports) for V1 (target = the target class) or V2 (target None; required
    = the existing test classes, each of which must have executed >= 1 test). A non-zero exit keeps its
    classify() status; exit 0 passes only if the reports prove the tests ran. Executed = tests - skipped."""
    status = classify(ex)
    suites, err = parse_surefire_reports(tree)
    reports = None if suites is None else _summarise(suites, target, None if target else required)
    if status != "pass":
        return status, err, reports
    if suites is None or reports is None:                  # reports is None exactly when suites is None
        return "error", err, None
    if target:
        t = reports["target"]
        what = f"target test class {target}"
        if t["tests"] == 0:
            return "fail", f"{what} executed 0 tests", reports
        if t["failures"] or t["errors"]:
            return "fail", (f"{what} had {t['failures']} failure(s) and {t['errors']} error(s) "
                            "although Maven exited 0"), reports
        if t["skipped"]:
            return "fail", f"{what} skipped {t['skipped']} test(s)", reports
        return "pass", f"{what}: {t['tests']} test(s) ran and passed", reports
    tot = reports["totals"]
    executed = _executed(tot)
    if executed < 1:
        return "fail", f"the test suite executed 0 tests ({tot['tests']} reported, {tot['skipped']} skipped)", reports
    if tot["failures"] or tot["errors"]:
        return "fail", (f"the test suite had {tot['failures']} failure(s) and {tot['errors']} error(s) "
                        "although Maven exited 0"), reports
    not_run = (reports.get("required_classes") or {}).get("not_run") or []
    if not_run:
        return "fail", (f"existing test class(es) executed no test: {', '.join(not_run)} (the suite was narrowed "
                        "although Maven exited 0)"), reports
    return "pass", (f"{executed} test(s) executed and passed in {len(suites)} suite(s); {tot['skipped']} skipped"
                    + (f"; all {len(required)} existing test classes ran" if required else "")), reports


# --------------------------------------------------------------------------- V3

def _mentions_production(error: dict) -> bool:
    places = [error.get("path")] + [s.get("file") for s in error.get("spans") or [] if isinstance(s, dict)]
    return any(isinstance(p, str) and "src/main/" in p.replace("\\", "/") for p in places)


def _semgrep(tree: Path, repo: Path, timeout: float, *, scan_roots: tuple[str, ...] = ("src/main",),
             extension: str = ".java", rules_file: str = "semgrep.yml",
             file_prefix: str = "app/") -> tuple[Exec, list[dict] | None, str | None, int]:
    """Scan tree/src/main. Returns (exec, findings or None, error message or None, non-fatal warning count)."""
    name = _container_name("v3")
    args = sandbox_args(name, [(str(tree), "/src", "ro"), (str(repo / "config" / rules_file), "/rules.yml", "ro")])
    ex = run_container(name, args + [SEMGREP_IMAGE, "semgrep", "scan", "--config", "/rules.yml",
                                     "--metrics=off", "--disable-version-check", "--disable-nosem", "--quiet",
                                     "--json", *[f"/src/{root}" for root in scan_roots]], timeout)
    if ex.timed_out or ex.exit_code != 0:
        return ex, None, "semgrep timed out" if ex.timed_out else f"semgrep exited {ex.exit_code}", 0
    try:
        data = json.loads(ex.stdout)
    except ValueError as e:
        return ex, None, f"semgrep output is not JSON: {e}", 0
    if not isinstance(data, dict):
        return ex, None, "semgrep output is not a JSON object", 0
    errors = [e for e in data.get("errors") or [] if isinstance(e, dict)]
    fatal = [e for e in errors if e.get("level") == "error"]
    if fatal:
        return ex, None, f"semgrep reported {len(fatal)} error(s): {str(fatal[0].get('message', ''))[:200]}", 0
    on_main = [e for e in errors if _mentions_production(e)] if file_prefix else errors
    if on_main:
        first = on_main[0]
        return ex, None, (f"semgrep reported {len(on_main)} error(s) on production code (any level fails the scan): "
                          f"{first.get('type')}: {str(first.get('message', ''))[:200]}"), 0
    skipped_rules = data.get("skipped_rules") or []
    if skipped_rules:
        return ex, None, f"semgrep skipped {len(skipped_rules)} rule(s): {str(skipped_rules)[:200]}", 0
    paths = data.get("paths")
    scanned = paths.get("scanned") if isinstance(paths, dict) else None
    if not isinstance(scanned, list):
        return ex, None, "semgrep did not report the scanned paths, so its coverage cannot be checked", 0
    expected = {"/src/" + p.relative_to(tree).as_posix()
                for root in scan_roots for p in (tree / root).rglob(f"*{extension}") if p.is_file()}
    if not expected and not file_prefix:
        return ex, None, "no production files remain for the configured scan", 0
    missing = sorted(expected - set(scanned))
    if missing:
        return ex, None, f"semgrep did not scan {len(missing)} production file(s): {', '.join(missing[:5])}", 0
    findings = []
    try:
        for r in data.get("results") or []:
            if not str(r["path"]).startswith("/src/"):
                return ex, None, f"semgrep reported a finding outside the scanned tree: {r['path']}", 0
            rel = r["path"].removeprefix("/src/")
            if not (tree / rel).resolve().is_relative_to(tree.resolve()):
                return ex, None, "semgrep reported a finding outside the scanned tree", 0
            lines = (tree / rel).read_text(encoding="utf-8", errors="replace").splitlines()
            start, end = int(r["start"]["line"]), int(r["end"]["line"])
            snippet = " ".join(line.strip() for line in lines[start - 1:end])
            extra = r.get("extra") or {}
            findings.append({"rule_id": str(r["check_id"]).rsplit(".", 1)[-1], "file": f"{file_prefix}{rel}", "line": start,
                             "severity": extra.get("severity"), "message": extra.get("message", ""), "_key": snippet})
    except (KeyError, TypeError, ValueError, OSError) as e:
        return ex, None, f"semgrep result could not be read: {type(e).__name__}: {e}", 0
    return ex, findings, None, len(errors)


def new_findings(baseline: list[dict], patched: list[dict]) -> list[dict]:
    """Findings in patched that are not in baseline, matched on (rule, file, code) so line shifts don't count."""
    remaining = Counter((f["rule_id"], f["file"], f["_key"]) for f in baseline)
    new = []
    for f in patched:
        k = (f["rule_id"], f["file"], f["_key"])
        if remaining[k]:
            remaining[k] -= 1
        else:
            new.append({k2: v for k2, v in f.items() if k2 != "_key"})
    return new


def prepare_patched_app(fault_id: str, diff: str | None, dest: Path, repo: Path = REPO) -> Path:
    """dest/app = app/ + inject.diff (+ candidate diff): a buildable source tree for deploy.py. Returns dest/app.
    diff=None gives the faulty build (fault injected, no fix), used to trigger the detector. A candidate diff
    that the V0 patch policy refuses is never applied here either."""
    dest = Path(dest)
    _copy_tree(Path(repo) / "app", dest / "app")
    _apply_verified(dest, (Path(repo) / "faults" / fault_id / "inject.diff").read_text(encoding="utf-8"), "inject.diff")
    if diff is not None:
        pol = patch_policy(diff, allowed_roots(load_config(Path(repo))))
        if not pol["ok"]:
            raise SandboxError(f"candidate diff violates the patch policy: {'; '.join(pol['violations'])}")
        _apply_verified(dest, diff, "candidate diff")
    return dest / "app"


# --------------------------------------------------------------------------- run_gates

def _get(patch, attr: str):
    return patch[attr] if isinstance(patch, dict) else getattr(patch, attr)


def _test_dir(fault: dict) -> str:
    """fault.json test_dir (default TEST_DIR): where the target test is copied; must be under app/src/test/."""
    raw = fault.get("test_dir") or TEST_DIR
    td = _norm(raw)                                         # raw is never None (falls back to TEST_DIR)
    if not td.startswith("app/src/test/") or any(p == ".." or p.startswith(".") for p in td.split("/")):
        raise SandboxError(f"fault.json test_dir {raw!r} must be a directory under app/src/test/")
    return td


def _v0(patched: Path, tmp: Path, diff: str, roots: list[str], timeout: float, logs: dict) -> dict:
    start = time.monotonic()

    def host_only(status: str, exit_code, log: str, step: str, **extra) -> dict:
        logs["V0"] = log
        secs = time.monotonic() - start
        return _record(status, secs, exit_code, log, step=step, host_seconds=round(secs, 1),
                       container_seconds=None, **extra)

    pol = patch_policy(diff, roots)
    if not pol["ok"]:
        return host_only("fail", None, "patch policy: " + "; ".join(pol["violations"]), "patch policy",
                         policy_violations=pol["violations"])
    chk = _git_apply(patched, diff, check=True)
    if chk.returncode != 0:
        return host_only("fail", chk.returncode, chk.stderr, "git apply --check")
    before = {f["path"]: _read(patched / f["path"]) for f in pol["files"]}
    tree_before = snapshot(patched)
    app = _git_apply(patched, diff, check=False)
    if app.returncode != 0:
        return host_only("error", app.returncode, f"git apply --check passed but the real apply failed "
                         f"(exit {app.returncode}): {app.stderr.strip()}", "git apply")
    stray = unexpected_changes(tree_before, snapshot(patched), pol["paths"])
    if stray:
        return host_only("error", 0, "git apply changed files the policy never saw (the diff's headers do not "
                         "name them): " + "; ".join(stray), "git apply", unexpected_changes=stray)
    problems = _apply_effect_problems(patched, pol["files"], before)
    if problems:
        return host_only("error", 0, "git apply reported success but " + "; ".join(problems) +
                         " (the patch was not really applied; e.g. git skips patches inside an enclosing work tree)",
                         "git apply")
    ex = _maven(_copy_tree(patched / "app", tmp / "v0" / "app"), "V0", ["-q", "compile"], timeout)
    logs["V0"] = ex.output
    total = time.monotonic() - start
    return _record(classify(ex), total, ex.exit_code, ex.output, step="mvn compile",
                   host_seconds=round(max(total - ex.seconds, 0.0), 1), container_seconds=round(ex.seconds, 1))


def _overfit_check(diff: str, target_files: list[Path], logs: dict, v3: bool = False) -> dict:
    """The overfitting check on the host: overfit.check over the diff and the visible target test files. Not a gate;
    no container, no candidate code. A crash of the check is a tool error ("error"), never a pass."""
    start = time.monotonic()
    try:
        res = (overfit_v3 if v3 else overfit).check(diff, {f.name: f.read_text(encoding="utf-8") for f in target_files})
    except Exception as e:  # noqa: BLE001 - any failure of the check must be recorded, not mistaken for a pass
        res = {"check": "overfit", "version": overfit_v3.VERSION if v3 else overfit.OVERFIT_VERSION, "status": "error", "hits": [],
               "analysed_files": [], "skipped_files": [], "test_literals": None,
               "error": f"the overfitting check crashed: {type(e).__name__}: {e}"}
    status = {"flag": "fail", "pass": "pass", "not_applicable": "pass"}.get(res["status"], "error")
    if res["status"] == "flag":
        log = "patch special-cases target-test value(s): " + "; ".join(
            f"{h['literal']} at {h['file']}:{h['line']}: {h['code']}" for h in res["hits"])
    elif res["status"] == "not_applicable":
        log = "no .java file in the diff, nothing to check: " + ", ".join(res["skipped_files"])
    elif res["status"] == "pass":
        log = "no new equality test on a target-test value in " + ", ".join(res["analysed_files"])
    else:
        log = f"overfitting check error: {res['error']}"
    logs["overfit"] = log
    return _record(status, time.monotonic() - start, None, log, step="overfit check (host)",
                   check=res["check"], check_version=res["version"], check_status=res["status"], hits=res["hits"],
                   analysed_files=res["analysed_files"], skipped_files=res["skipped_files"],
                   test_literals=res["test_literals"], error=res["error"])


def _target_files(fault_id: str, repo: Path, experiment) -> list[Path]:
    """The visible target test: the experiment's own version if it has one, else the published one in faults/."""
    folder = (experiment.target_tests(fault_id) if experiment else None) or repo / "faults" / fault_id / "target_test"
    files = sorted(folder.glob("*.java"))
    if not files:
        raise SandboxError(f"no target test in {folder}")
    return files


def _target_test(tree: Path, fault: dict, target_files: list[Path], gate: str, timeout: float) -> tuple:
    """Copy the visible target test into tree and run it there: (Exec, status, evidence, reports)."""
    dest = tree / _test_dir(fault).removeprefix("app/")
    dest.mkdir(parents=True, exist_ok=True)
    for f in target_files:
        shutil.copy2(f, dest / f.name)
    target = fault["target_test"]
    ex = _maven(tree, gate, ["test", f"-Dtest={target.rsplit('.', 1)[-1]}", *MVN_TEST_FLAGS], timeout)
    return (ex, *_judge_tests(ex, tree, target))


def reproduce_fault(fault_id: str, *, experiment=None, repo: Path = REPO, config: dict | None = None) -> dict:
    """Does the visible target test fail on the faulty code? A test that passes there proves nothing about a patch.
    {"status": "confirmed" | "not_reproduced" | "error", "evidence", ...}; confirmed needs a surefire report in which
    the target class ran and at least one of its tests failed (a compile error or a dead container is no proof)."""
    repo = Path(repo)
    cfg = config or load_config(repo)
    fault = json.loads((repo / "faults" / fault_id / "fault.json").read_text(encoding="utf-8"))
    files = _target_files(fault_id, repo, experiment)
    with tempfile.TemporaryDirectory(prefix="autoimmune-sbx-") as tmp:
        tree = prepare_patched_app(fault_id, None, Path(tmp) / "faulty", repo)
        ex, status, evidence, reports = _target_test(tree, fault, files, "V1", cfg["gate_timeouts_s"]["V1"])
    target = (reports or {}).get("target") or {}
    failed = target.get("failures", 0) + target.get("errors", 0)
    if status == "fail" and failed:
        verdict, why = "confirmed", f"{failed} of {target['tests']} target test(s) fail on the faulty code"
    elif status == "pass":
        verdict, why = "not_reproduced", "the target test passes on the faulty code, so passing it proves nothing"
    else:
        verdict, why = "error", f"the target test could not be judged on the faulty code ({status}): {evidence or _tail(ex.output, 3)}"
    return {"status": verdict, "evidence": why, "seconds": round(ex.seconds, 1), "test_reports": reports,
            "target_test_files": {f.name: hashlib.sha256(f.read_bytes().replace(b"\r\n", b"\n")).hexdigest() for f in files},
            "log_tail": _tail(ex.output)}


def run_gates(fault_id: str, patch, run_id: str | None = None, *, repo: Path = REPO,
              runs_dir: Path | None = None, config: dict | None = None, experiment=None,
              reproduction: dict | None = None) -> dict:
    """experiment (pipeline/experiments.py): its target tests, gate version and overfitting check instead of the
    published ones, and V1 is an error unless `reproduction` (reproduce_fault) confirmed that the target test fails
    on the faulty code."""
    repo = Path(repo)
    cfg = config or load_config(repo)
    timeouts = cfg["gate_timeouts_s"]
    roots = allowed_roots(cfg)
    candidate_id, diff = _get(patch, "candidate_id"), _get(patch, "diff")
    run_id = run_id or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    fault_dir = repo / "faults" / fault_id
    fault = json.loads((fault_dir / "fault.json").read_text(encoding="utf-8"))
    target_fqn = fault["target_test"]
    target_class = target_fqn.rsplit(".", 1)[-1]
    test_dir = _test_dir(fault)
    target_files = _target_files(fault_id, repo, experiment)

    out_dir = Path(runs_dir or repo / "runs") / run_id / candidate_id
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "candidate.diff").write_text(diff, encoding="utf-8", newline="\n")

    result = {
        "run_id": run_id, "fault_id": fault_id, "candidate_id": candidate_id,
        "provider_mode": _get(patch, "provider_mode") if not isinstance(patch, dict) else patch.get("provider_mode"),
        "gates_version": experiment.spec["gates_version"] if experiment else GATES_VERSION,
        "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "sandbox": {"maven_image": MAVEN_IMAGE, "semgrep_image": SEMGREP_IMAGE, "network": "none",
                    "memory": "2g", "cpus": "2", "user": sandbox_user(), "m2_volume": f"{M2_VOLUME} (read-only)",
                    "timeouts_s": timeouts, "allowed_patch_roots": roots},
        "target_test": target_class,
        "test_dir": test_dir,
        "gates": {},
    }
    if experiment:
        result |= {"experiment": experiment.record(),
                   "reproduction": reproduction or {"status": "error", "evidence": "not checked"}}
    gates = result["gates"]
    logs: dict[str, str] = {}

    with tempfile.TemporaryDirectory(prefix="autoimmune-sbx-") as folder:
        tmp = Path(folder)
        base = _copy_tree(repo / "app", tmp / "base" / "app").parent
        _apply_verified(base, (fault_dir / "inject.diff").read_text(encoding="utf-8"), "inject.diff (to app/)")
        patched = _copy_tree(base / "app", tmp / "patched" / "app").parent
        required_tests = existing_test_classes(base / "app")     # unpatched tree: a candidate cannot shrink it

        # V0: scope policy + apply check + real apply (verified) + compile
        gates["V0"] = _v0(patched, tmp, diff, roots, timeouts["V0"], logs)

        # V1: target test only
        if gates["V0"]["status"] == "pass" and experiment and result["reproduction"]["status"] != "confirmed":
            logs["V1"] = "the fault was not reproduced: " + result["reproduction"]["evidence"]
            gates["V1"] = _record("error", 0.0, None, logs["V1"], test_class=target_class, test_evidence=logs["V1"],
                                  test_reports=None)
        elif gates["V0"]["status"] == "pass":
            tree = _copy_tree(patched / "app", tmp / "v1" / "app")
            ex, status, evidence, reports = _target_test(tree, fault, target_files, "V1", timeouts["V1"])
            logs["V1"] = ex.output
            gates["V1"] = _record(status, ex.seconds, ex.exit_code, ex.output, test_class=target_class,
                                  test_evidence=evidence, test_reports=reports)

        # V2: existing suite only
        if gates.get("V1", {}).get("status") == "pass":
            tree = _copy_tree(patched / "app", tmp / "v2" / "app")
            ex = _maven(tree, "V2", ["test", *MVN_TEST_FLAGS], timeouts["V2"])
            logs["V2"] = ex.output
            status, evidence, reports = _judge_tests(ex, tree, None, required_tests)
            gates["V2"] = _record(status, ex.seconds, ex.exit_code, ex.output, test_evidence=evidence,
                                  test_reports=reports)

        # V3: new Semgrep findings, baseline (fault only) vs patched
        if gates.get("V2", {}).get("status") == "pass":
            rules = experiment.spec["security_rules"] if experiment else "semgrep.yml"
            b_ex, b_find, b_err, b_warn = _semgrep(base / "app", repo, timeouts["V3"], rules_file=rules)
            p_ex, p_find, p_err, p_warn = _semgrep(patched / "app", repo, timeouts["V3"], rules_file=rules)
            seconds = b_ex.seconds + p_ex.seconds
            logs["V3"] = f"--- baseline\n{b_ex.output}\n--- patched\n{p_ex.output}"
            err = b_err or p_err
            if err or b_find is None or p_find is None:         # _semgrep gives findings None only with an error
                err = err or "semgrep returned no findings and no error"
                status = "timeout" if (b_ex.timed_out or p_ex.timed_out) else "error"
                gates["V3"] = _record(status, seconds, p_ex.exit_code if b_err is None else b_ex.exit_code,
                                      f"{err}\n{_tail(b_ex.stderr if b_err else p_ex.stderr)}", new_findings=None)
            else:
                new = new_findings(b_find, p_find)
                status = "fail" if any(is_high_severity(f["severity"]) for f in new) else "pass"
                summary = "; ".join(f"{f['severity']} {f['rule_id']} {f['file']}:{f['line']}" for f in new)
                gates["V3"] = _record(status, seconds, p_ex.exit_code, f"new findings: {summary or 'none'}",
                                      new_findings=new, baseline_findings=len(b_find), patched_findings=len(p_find),
                                      semgrep_warnings=b_warn + p_warn)

    for g in GATES:
        gates.setdefault(g, dict(NOT_RUN))
    result["passed_all"] = all(gates[g]["status"] == "pass" for g in GATES)
    # Overfitting check on the host, beside the gates (not one of them): the diff and the visible target test only
    passed_v3 = gates["V3"]["status"] == "pass"
    v3 = bool(experiment and experiment.spec["overfit_version"] == overfit_v3.VERSION)
    result["overfit"] = _overfit_check(diff, target_files, logs, v3) if passed_v3 else dict(NOT_RUN)
    result["finished_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for g, text in logs.items():
        (out_dir / f"{g.lower()}.log").write_text(text, encoding="utf-8")
    (out_dir / "gates.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result
