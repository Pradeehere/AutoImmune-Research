import subprocess
import sys
from pathlib import Path

import pytest


def test_import_pipeline():
    import pipeline  # noqa: F401


@pytest.mark.skipif(sys.platform != "win32", reason="Windows PowerShell script (verify.sh is its twin)")
@pytest.mark.parametrize("arguments, answer, code", [
    (["F06", "F01", "F04"], "Checking 3 fault(s): F06, F01, F04", 0), (["F06,F01"], "Checking 2 fault(s): F06, F01", 0),
    ([], "Checking 3 fault(s): F06, F01, F04", 0), (["F06", "F99"], "No such fault: F99", 2),
])
def test_the_verify_script_checks_every_fault_it_is_given(arguments, answer, code):
    """`verify.ps1 F06 F01 F04`, as its header says, checked only F06 and reported success."""
    script = Path(__file__).resolve().parents[1] / "faults" / "verify.ps1"
    done = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), *arguments, "-ListOnly"],
                          capture_output=True, text=True, timeout=60)
    assert (done.stdout.strip(), done.returncode) == (answer, code), done.stderr
