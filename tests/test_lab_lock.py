"""P01 (P00 finding C1): one host-level lab lock; a second process fails fast instead of swapping our containers.
The lock lives in tmp_path here, never in the real system temp dir. No Docker is used."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from pipeline import deploy

ROOT = Path(__file__).resolve().parents[1]
PROBE = """
import sys
from pipeline import deploy
try:
    with deploy.LabLock("second-run", sys.argv[1]):
        print("ACQUIRED")
except deploy.LabBusy as e:
    print("BUSY:", e)
    sys.exit(3)
"""


def _other_process(lock_path: Path) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([str(ROOT), env.get("PYTHONPATH", "")])
    return subprocess.run([sys.executable, "-B", "-c", PROBE, str(lock_path)], capture_output=True, text=True,
                          env=env, cwd=str(ROOT), timeout=60)


@pytest.fixture(autouse=True)
def reset_lab():
    yield
    deploy._LAB.update(owner=None, path=None, fh=None)


def test_a_second_process_fails_fast_while_the_lock_is_held(tmp_path):
    lock_path = tmp_path / "lab.lock"
    with deploy.LabLock("first-run", lock_path):
        assert deploy.lab_owner() == "first-run"
        busy = _other_process(lock_path)
        assert busy.returncode == 3, busy.stdout + busy.stderr
        assert "lab is busy" in busy.stdout and "first-run" in busy.stdout       # names the holder
    assert deploy.lab_owner() is None
    free = _other_process(lock_path)
    assert free.returncode == 0 and "ACQUIRED" in free.stdout, free.stdout + free.stderr


def test_the_same_process_cannot_take_the_lock_twice(tmp_path):
    with deploy.LabLock("first-run", tmp_path / "a.lock"):
        with pytest.raises(deploy.LabBusy, match="already holds"):
            deploy.LabLock("nested", tmp_path / "b.lock").acquire()
    with deploy.LabLock("again", tmp_path / "a.lock"):                          # released cleanly
        assert deploy.lab_owner() == "again"


def test_lock_path_defaults_to_the_system_temp_dir_and_can_be_overridden(tmp_path, monkeypatch):
    import tempfile
    assert Path(deploy.LAB_LOCK_PATH).parent in (Path(tempfile.gettempdir()),
                                                 Path(os.environ.get(deploy.LAB_LOCK_ENV, "x")).parent)
    monkeypatch.setattr(deploy, "LAB_LOCK_PATH", tmp_path / "custom.lock")
    lock = deploy.LabLock("r")
    assert lock.path == tmp_path / "custom.lock"
