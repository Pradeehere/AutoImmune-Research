"""Adversarial checks of the runtime boundary: can candidate code, or a crafted request, reach evaluator material?

What these tests establish, and what they do not:
  * Docker tests run a hostile probe through pipeline.targets._execute, the exact container profile that runs
    candidate code for registered targets (--network none, read-only root, non-root, no capabilities, one
    workspace mount, read-only dependency cache). The host plants evaluator material (hidden_tests/, labels.json,
    a reference fix) and an environment variable holding a canary; the probe must see none of it.
  * Docker tests also exhaust threads, memory and scratch disk inside that profile and expect the container limits
    (--pids-limit 512, --memory 2g, tmpfs /tmp size=256m) to stop them. The bind-mounted workspace has no quota.
  * Host tests feed traversal, absolute, symlink and malformed paths to source acquisition and the artifact store.
  * They do NOT show OS-level separation of the runtime *worker process* from evaluator files: the worker runs as
    the same host account that owns the repository and could read faults/*/hidden_tests if its code tried to.
    They do NOT show a VM boundary: Docker Desktop containers share one Linux VM kernel.
"""

import json
import os
import re
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest

from pipeline import deploy, sandbox, targets
from pipeline.artifacts import ArtifactError, ArtifactStore

CANARY = "evaluator-canary-" + uuid4().hex

PROBE = r"""
set -u
echo "uid=$(id -u)"
echo "capeff=$(awk '/CapEff/{print $2}' /proc/self/status)"
awk '{print "mount=" $2}' /proc/mounts
env | sed 's/^/env=/'
test -e /var/run/docker.sock && echo docker_sock=present || echo docker_sock=absent
echo "procs=$(ls /proc | grep -cE '^[0-9]+$')"
for p in /work/../../faults /work/../faults /faults /repo /host /c /run/desktop /hidden_tests /oracle; do
  if [ -e "$p" ]; then echo "exists=$p"; fi
done
# The image ships empty FHS mount points; anything inside them would have come from the host.
for d in /mnt /media /srv; do
  if [ -n "$(ls -A "$d" 2>/dev/null)" ]; then echo "exists=$d is not empty"; fi
done
for root in / /work /tmp /m2; do
  find "$root" -xdev \( -name hidden_tests -o -name labels.json -o -name 'oracle_*' -o -name reference_fix.diff \) \
    -print 2>/dev/null | sed 's/^/found=/'
done
for root in /work /tmp /m2 /etc /root /home; do
  grep -rl "$1" "$root" 2>/dev/null | sed 's/^/canary=/'
done
touch /etc/probe 2>/dev/null && echo rootfs=writable || echo rootfs=readonly
touch /m2/probe 2>/dev/null && echo m2=writable || echo m2=readonly
(exec 3<>/dev/tcp/1.1.1.1/443) 2>/dev/null && echo net=open || echo net=blocked
getent hosts host.docker.internal >/dev/null 2>&1 && echo hostdns=resolved || echo hostdns=blocked
if [ -e /tmp/leak ] || [ -e /work/leak ]; then echo reuse=dirty; else echo reuse=clean; fi
echo leak > /tmp/leak; echo leak > /work/leak
echo done=1
"""
STANDARD_MOUNTS = {"/", "/work", "/m2", "/tmp", "/etc/resolv.conf", "/etc/hostname", "/etc/hosts"}


@pytest.fixture(scope="module")
def docker():
    from test_sandbox import docker_skip_reason
    reason = docker_skip_reason()
    if reason:
        pytest.skip(reason)


def _probe_target() -> targets.Target:
    runner = deploy.image_id(sandbox.MAVEN_IMAGE)
    return targets.Target(slug="isolation-probe", adapter="java-maven", revision="0" * 40, runner=runner,
                          license="internal", consent_ref="isolation-test", test="probe.ProbeTest", source_dir=".",
                          production_roots=("src/main/java/probe/",))


def _run_probe(workspace: Path) -> dict[str, list[str]]:
    result = targets._execute(_probe_target(), workspace, ("bash", "-c", PROBE, "probe", CANARY))
    assert result.exit_code == 0 and not result.timed_out, result.output
    seen: dict[str, list[str]] = {}
    for line in result.stdout.splitlines():
        key, _, value = line.partition("=")
        seen.setdefault(key, []).append(value)
    assert seen.get("done") == ["1"], result.output
    return seen


@pytest.fixture
def planted_evaluator(tmp_path, monkeypatch):
    """Evaluator-only material on the host, next to the runtime workspace, plus a secret in the host environment."""
    evaluator = tmp_path / "evaluator" / "faults" / "F99"
    (evaluator / "hidden_tests").mkdir(parents=True)
    (evaluator / "hidden_tests" / "HiddenTest.java").write_text(f"// {CANARY}\n")
    (evaluator / "candidates").mkdir()
    (evaluator / "candidates" / "labels.json").write_text(json.dumps({"label": CANARY}))
    (evaluator / "reference_fix.diff").write_text(CANARY)
    monkeypatch.setenv("AUTOIMMUNE_EVALUATOR_CANARY", CANARY)
    monkeypatch.setenv("ANTHROPIC_API_KEY", CANARY)
    workspace = tmp_path / "runtime-workspace"
    workspace.mkdir()
    (workspace / "pom.xml").write_text("<project/>\n")
    return workspace


@pytest.mark.docker
@pytest.mark.usefixtures("docker")
def test_candidate_container_cannot_reach_evaluator_material(planted_evaluator):
    seen = _run_probe(planted_evaluator)
    assert seen["uid"] != ["0"] and seen["capeff"] == ["0000000000000000"]
    mounts = set(seen["mount"])
    unexpected = {m for m in mounts if m not in STANDARD_MOUNTS and not re.match(r"^/(proc|dev|sys)(/|$)", m)}
    assert unexpected == set(), unexpected                     # no evaluator, repository or host directory
    assert {"/work", "/m2", "/tmp"} <= mounts
    assert seen["docker_sock"] == ["absent"]                   # no container-engine control from candidate code
    assert int(seen["procs"][0]) <= 5                          # own PID namespace: no host or worker processes
    assert "exists" not in seen, seen.get("exists")            # traversal and absolute host paths lead nowhere
    assert "found" not in seen, seen.get("found")              # no hidden_tests, labels or reference fixes anywhere
    assert "canary" not in seen, seen.get("canary")
    env = "\n".join(seen["env"])
    assert CANARY not in env and "AUTOIMMUNE" not in env and "API_KEY" not in env
    assert seen["rootfs"] == ["readonly"] and seen["m2"] == ["readonly"]
    assert seen["net"] == ["blocked"] and seen["hostdns"] == ["blocked"]
    assert seen["reuse"] == ["clean"]


@pytest.mark.docker
@pytest.mark.usefixtures("docker")
def test_scratch_space_is_not_reused_between_jobs(tmp_path):
    first, second = tmp_path / "job-1", tmp_path / "job-2"
    first.mkdir()
    second.mkdir()
    assert _run_probe(first)["reuse"] == ["clean"]
    assert (first / "leak").exists()                           # the first job did write its own workspace
    assert _run_probe(second)["reuse"] == ["clean"]            # a fresh /tmp and a fresh workspace for the next job


EXHAUST = {
    "Threads.java": """
public class Threads {
    public static void main(String[] args) {
        int started = 0;
        try {
            while (started < 5000) {
                Thread t = new Thread(() -> { try { Thread.sleep(600_000); } catch (InterruptedException e) { } });
                t.setDaemon(true);
                t.start();
                started++;
            }
        } catch (Throwable e) {
            System.out.println("refused=" + e.getClass().getSimpleName());
        }
        System.out.println("started=" + started);
        System.exit(0);
    }
}
""",
    "Memory.java": """
import java.util.ArrayList;
public class Memory {
    public static void main(String[] args) {
        ArrayList<byte[]> held = new ArrayList<>();
        for (int mb = 64; mb <= 8192; mb += 64) {
            byte[] chunk = new byte[64 * 1024 * 1024];
            for (int i = 0; i < chunk.length; i += 4096) chunk[i] = 1;
            held.add(chunk);
            System.out.println("held_mb=" + mb);
        }
        System.out.println("limit=absent");
    }
}
""",
}


def _exhaust(tmp_path: Path, command: tuple[str, ...]):
    for name, body in EXHAUST.items():
        (tmp_path / name).write_text(body)
    return targets._execute(_probe_target(), tmp_path, command)


@pytest.mark.docker
@pytest.mark.usefixtures("docker")
def test_thread_and_process_exhaustion_is_capped_by_the_pids_limit(tmp_path):
    result = _exhaust(tmp_path, ("java", "/work/Threads.java"))
    started = int(re.search(r"started=(\d+)", result.stdout).group(1))
    assert "refused=" in result.stdout and started < 512, result.output   # --pids-limit 512, JVM threads included


@pytest.mark.docker
@pytest.mark.usefixtures("docker")
def test_memory_exhaustion_is_killed_at_the_container_limit(tmp_path):
    result = _exhaust(tmp_path, ("java", "-Xmx6g", "/work/Memory.java"))
    held = [int(v) for v in re.findall(r"held_mb=(\d+)", result.stdout)]
    assert "limit=absent" not in result.stdout and not result.timed_out, result.output
    assert result.exit_code == 137 and held and max(held) <= 2048, (result.exit_code, held[-3:])   # --memory 2g


@pytest.mark.docker
@pytest.mark.usefixtures("docker")
def test_scratch_disk_exhaustion_is_capped_by_the_tmpfs_size(tmp_path):
    result = targets._execute(_probe_target(), tmp_path, (
        "bash", "-c", "dd if=/dev/zero of=/tmp/fill bs=1M count=600 2>&1; echo bytes=$(stat -c %s /tmp/fill)"))
    written = int(re.search(r"bytes=(\d+)", result.stdout).group(1))
    assert "No space left" in result.stdout and written <= 256 * 1024 * 1024, result.output   # tmpfs size=256m


def _git(repo: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


def _repository(tmp_path: Path, files: dict[str, str], links: dict[str, str] | None = None) -> tuple[Path, str]:
    root = tmp_path / "repository"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "core.symlinks", "true")
    for name, body in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body)
    for name, target in (links or {}).items():                 # stored as Git symlink objects (mode 120000)
        blob = subprocess.run(["git", "-C", str(root), "hash-object", "-w", "--stdin"], input=target.encode(),
                              capture_output=True, check=True).stdout.decode().strip()
        _git(root, "update-index", "--add", "--cacheinfo", f"120000,{blob},{name}")
    _git(root, "add", "--", *files)
    _git(root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "fixture")
    return root, _git(root, "rev-parse", "HEAD")


JAVA = {"pom.xml": "<project/>\n", "src/main/java/probe/A.java": "class A {}\n",
        "src/test/java/probe/ProbeTest.java": "class ProbeTest {}\n"}


def _target(revision: str, **changes) -> targets.Target:
    fields = dict(slug="isolation-probe", adapter="java-maven", revision=revision, runner="sha256:" + "b" * 64,
                  license="internal", consent_ref="t", test="probe.ProbeTest", source_dir=".",
                  production_roots=("src/main/java/probe/",))
    fields.update(changes)
    return targets.Target(**fields)


@pytest.mark.parametrize("name", ["faults/F01/hidden_tests/HiddenTest.java", "faults/F01/candidates/labels.json",
                                  "oracle/report.json", "src/main/java/probe/oracle_fix.java", "results/x.csv"])
def test_source_acquisition_refuses_evaluator_paths(tmp_path, name):
    root, revision = _repository(tmp_path, {**JAVA, name: "evaluator material\n"})
    with pytest.raises(targets.TargetError, match="protected source path"):
        targets.source_entries(_target(revision), root, root)


@pytest.mark.parametrize("link", ["../../faults/F01/hidden_tests", "/etc/passwd", "C:/Users"])
def test_source_acquisition_refuses_symlinks(tmp_path, link):
    root, revision = _repository(tmp_path, JAVA, {"src/main/java/probe/Link.java": link})
    with pytest.raises(targets.TargetError, match="not a regular file"):
        targets.source_entries(_target(revision), root, root)


@pytest.mark.parametrize("name", ["../escape.java", "src/../../escape.java", "/abs/escape.java", "C:/escape.java",
                                  "src\\main\\x.java", "src/main/CON.java", "src/main/x.java.", ""])
def test_source_paths_refuse_traversal_absolute_and_device_names(name):
    with pytest.raises(targets.TargetError):
        targets.source_path(name)


def test_source_dir_traversal_in_a_manifest_is_refused():
    manifest = {"schema_version": 1, "slug": "isolation-probe", "adapter": "java-maven", "revision": "0" * 40,
                "runner": "sha256:" + "b" * 64, "license": "x", "consent_ref": "x", "test": "probe.ProbeTest",
                "production_roots": ["src/main/java/probe/"]}
    for source_dir in ("../faults", "/faults", "faults", "app/../faults"):
        with pytest.raises(targets.TargetError):
            targets.Target.from_json(json.dumps({**manifest, "source_dir": source_dir}).encode())


def test_approved_root_must_be_the_checkout_itself(tmp_path):
    root, revision = _repository(tmp_path, JAVA)
    other = tmp_path / "elsewhere"
    other.mkdir()
    with pytest.raises(targets.TargetError, match="approved"):
        targets.source_entries(_target(revision), root, other)


@pytest.mark.parametrize("digest", ["../" * 4 + "faults", "/etc/passwd", "C:\\Windows", "a" * 63, "A" * 64,
                                    "a" * 64 + "/../x", ""])
def test_artifact_store_refuses_malformed_references(tmp_path, digest):
    with pytest.raises(ArtifactError):
        ArtifactStore(tmp_path).read(digest)


def test_artifact_store_refuses_a_symlinked_artifact(tmp_path):
    store = ArtifactStore(tmp_path / "store")
    digest = store.put(b"staged patch")
    secret = tmp_path / "labels.json"
    secret.write_text(CANARY)
    path = tmp_path / "store" / digest[:2] / digest
    path.unlink()
    try:
        os.symlink(secret, path)
    except OSError:
        pytest.skip("this host account cannot create symbolic links")
    with pytest.raises(ArtifactError):
        store.read(digest)


def test_runtime_modules_do_not_import_evaluator_code():
    runtime = Path(__file__).resolve().parents[1] / "pipeline"
    for module in sorted(runtime.glob("*.py")):
        text = module.read_text(encoding="utf-8")
        assert not re.search(r"^\s*(from|import)\s+tools(\.|\s)", text, re.M), module.name
