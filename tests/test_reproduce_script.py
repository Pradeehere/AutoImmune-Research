"""reproduce.ps1 (TESTS-TOOLING-11), checked statically (it runs the whole suite and Docker, so it is not executed
here): stale results must fail BEFORE anything is regenerated, every tool's exit code is checked, and -Oracle never
overwrites the published oracle report or labels."""
import re
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "reproduce.ps1"


def code_lines() -> list[str]:
    return [ln.strip() for ln in SCRIPT.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.strip().startswith("#")]


def test_check_runs_before_any_regeneration():
    calls = [ln for ln in code_lines() if re.search(r"analyse\.py", ln)]
    assert calls, "reproduce.ps1 no longer runs analyse.py"
    assert "--check" in calls[0], calls[0]
    first_check = code_lines().index(calls[0])
    later = code_lines()[first_check:]
    regen = [i for i, ln in enumerate(later) if "analyse.py" in ln and "--check" not in ln]
    # regeneration only inside an explicit -Regenerate branch that comes after the failing check
    assert all("Regenerate" in " ".join(later[max(0, i - 3):i + 1]) for i in regen), later


def test_every_tool_call_checks_its_exit_code():
    for ln in code_lines():
        if re.match(r"&\s*\$py\b", ln) and "pytest" not in ln:
            assert "LASTEXITCODE" in ln, ln


def test_stale_results_throw_unless_regenerate_is_explicit():
    text = SCRIPT.read_text(encoding="utf-8")
    assert re.search(r"param\(.*\[switch\]\$Regenerate", text)
    assert "stale" in text.lower() and "throw" in text


def test_oracle_rerun_never_overwrites_published_labels_or_report():
    oracle = [ln for ln in code_lines() if "oracle.py" in ln]
    assert oracle and all("--out" in ln and "--labels-out" in ln for ln in oracle), oracle
    for ln in oracle:
        assert "results\\oracle_report.jsonl" not in ln and "faults" not in ln, ln
