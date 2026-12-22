"""Unit tests for terminal presentation and ANSI formatting."""
import os
import re

from pipeline.terminal import (
    Style,
    format_status,
    print_approval_section,
    print_execution_summary,
    print_gate_table,
    print_header,
    print_stage,
)
from pipeline import terminal


def test_style_enabled_and_disabled():
    s_on = Style(enabled=True)
    assert s_on.CYAN == "\033[36m"
    assert s_on.RESET == "\033[0m"

    s_off = Style(enabled=False)
    assert s_off.CYAN == ""
    assert s_off.RESET == ""


def test_format_status():
    st_pass = format_status("pass")
    assert "PASS" in st_pass
    st_fail = format_status("fail")
    assert "FAIL" in st_fail
    st_esc = format_status("escalate")
    assert "ESCALATE" in st_esc


def test_print_header(monkeypatch, capsys):
    monkeypatch.setattr(terminal.style, "enabled", False)
    print_header("run-123", "F06", "rule", "scripted")
    out = capsys.readouterr().out
    assert "AUTOIMMUNE" in out
    assert "AUTOMATED SOFTWARE REPAIR ENGINE" in out
    assert "Run ID:         run-123" in out
    assert "Fault:          F06" in out
    assert "Diagnosis Mode: rule" in out
    assert "Patch Mode:     scripted" in out


def test_print_header_uses_centered_figlet_gradient_when_color_is_supported(monkeypatch, capsys):
    monkeypatch.setattr(terminal.style, "enabled", True)
    monkeypatch.setattr(terminal.shutil, "get_terminal_size", lambda fallback: os.terminal_size((100, 24)))

    print_header("run-123", "F01", "rule", "scripted")
    out = capsys.readouterr().out
    plain = re.sub(r"\033\[[0-9;]*m", "", out)

    assert "\033[38;2;" in out
    assert "AUTOMATED SOFTWARE REPAIR ENGINE" in plain
    assert "Run ID:         run-123" in plain
    title = terminal._figlet_lines(100)
    assert title is not None and max(map(len, title)) < 100
    first_title_line = next(line for line in title if line.strip())
    assert terminal._center(first_title_line, 100) in plain.splitlines()
    assert terminal._center("AUTOMATED SOFTWARE REPAIR ENGINE", 100) in plain.splitlines()


def test_print_header_uses_plain_title_without_color(monkeypatch, capsys):
    monkeypatch.setattr(terminal.style, "enabled", False)
    monkeypatch.setattr(terminal.shutil, "get_terminal_size", lambda fallback: os.terminal_size((80, 24)))

    print_header("run-123", "F01", "rule", "scripted")
    out = capsys.readouterr().out

    assert "\033[" not in out
    assert "AUTOIMMUNE" in out
    assert "AUTOMATED SOFTWARE REPAIR ENGINE" in out


def test_print_header_falls_back_when_figlet_rendering_is_unavailable(monkeypatch, capsys):
    monkeypatch.setattr(terminal.style, "enabled", True)
    monkeypatch.setattr(terminal, "_figlet_lines", lambda width: None)
    monkeypatch.setattr(terminal.shutil, "get_terminal_size", lambda fallback: os.terminal_size((80, 24)))

    print_header("run-123", "F01", "rule", "scripted")
    out = capsys.readouterr().out

    assert "AUTOIMMUNE" in out
    assert "\033[38;2;" not in out


def test_print_stage(capsys):
    print_stage(1, 10, "Baseline Initialization", elapsed_s=0.5)
    out = capsys.readouterr().out
    assert "[01/10] BASELINE INITIALIZATION" in out
    assert "Stage [1/10]" in out


def test_print_gate_table(capsys):
    candidates = [
        {
            "candidate_id": "cand-1",
            "gates": {"V0": "pass", "V1": "pass", "V2": "pass", "V3": "pass"},
            "decision": "AUTO_APPLY",
        },
        {
            "candidate_id": "cand-2",
            "gates": {"V0": "pass", "V1": "fail", "V2": "-", "V3": "-"},
            "decision": "REJECT",
        },
    ]
    print_gate_table(candidates)
    out = capsys.readouterr().out
    assert "CANDIDATE ID" in out
    assert "cand-1" in out
    assert "AUTO_APPLY" in out
    assert "cand-2" in out
    assert "REJECT" in out


def test_print_approval_section():
    buf = []
    print_approval_section(
        candidate_id="cand-esc-1",
        tier="MEDIUM",
        reasons=["diff touches a sensitive path"],
        diff="--- a/x\n+++ b/x\n",
        out=buf.append,
    )
    full = "\n".join(buf)
    assert "HUMAN APPROVAL REQUIRED" in full
    assert "Candidate:  cand-esc-1" in full
    assert "Risk Level: MEDIUM" in full
    assert "diff touches a sensitive path" in full
    assert "--- a/x\n+++ b/x" in full
    assert "[APPROVE / REJECT]" in full


def test_p01_integration_FAIL_OPEN_2_approval_section_reports_whether_everything_was_shown():
    diff = "--- a/x\n+++ b/x\n+secret → open\n"
    buf = []
    shown = print_approval_section(candidate_id="c", tier="MEDIUM", reasons=["r1", "r2"], diff=diff, out=buf.append)
    assert shown == {"complete": True, "diff_lines_total": 3, "diff_lines_shown": 3,
                     "reasons_total": 2, "reasons_shown": 2}
    assert buf.count("+secret → open") == 1                 # one out() call per diff line

    buf2 = []

    def fails_on_the_secret(s):
        if "secret" in s:
            raise OSError("closed")
        buf2.append(s)

    shown = print_approval_section(candidate_id="c", tier="MEDIUM", reasons=["r1"], diff=diff, out=fails_on_the_secret)
    assert shown["complete"] is False and (shown["diff_lines_shown"], shown["diff_lines_total"]) == (2, 3)
    assert not any("[APPROVE / REJECT]" in s for s in buf2) and any("No decision is asked" in s for s in buf2)
    # An empty diff is nothing to approve.
    assert print_approval_section(candidate_id="c", tier="MEDIUM", reasons=["r1"], diff=" \n",
                                  out=lambda s: None)["complete"] is False


def test_print_execution_summary(capsys):
    print_execution_summary(
        run_id="run-test",
        fault="F01",
        candidates_count=3,
        val_passed_count=1,
        val_failed_count=2,
        auto_apply_count=1,
        escalated_count=0,
        rejected_count=2,
        deployment_status="Promoted",
        baseline_status="Restored & Healthy",
        evidence_saved="results/evidence.jsonl",
        final_status="SUCCESS",
        seconds=12.4,
    )
    out = capsys.readouterr().out
    assert "AUTOIMMUNE EXECUTION SUMMARY" in out
    assert "Run ID:               run-test" in out
    assert "Fault:                F01" in out
    assert "Candidates Generated: 3" in out
    assert "Validation Passed:    1" in out
    assert "Validation Failed:    2" in out
    assert "Auto Apply:           1" in out
    assert "Rejected:             2" in out
    assert "Final Status:         SUCCESS" in out


# ====================================================================== P01 (P00 D9)

def test_D9_approval_section_shows_control_characters_as_escapes():
    esc, cr, rlo = chr(27), chr(13), chr(0x202E)
    buf = []
    print_approval_section(candidate_id=f"c{esc}[5;99m", tier="MEDIUM", reasons=[f"r{cr}x"],
                           diff=f"+ok // {esc}[2K{esc}[1A\n+tab\tkept\n+rtl {rlo}evil", out=buf.append)
    full = "\n".join(buf)
    for raw in (f"{esc}[5;99m", f"{esc}[2K", f"{esc}[1A", cr, rlo):
        assert raw not in full                          # nothing reaches the terminal raw
    assert "c\\x1b[5;99m" in full and "r\\x0dx" in full and "\\x1b[2K\\x1b[1A" in full and "\\u202eevil" in full
    assert "+tab\tkept" in full                         # tab and newline are not escaped


def test_printable_keeps_ordinary_text_unchanged():
    from pipeline.terminal import printable
    text = "--- a/x\n+++ b/x\n@@ -1 +1 @@\n-a\n+b\tc  é ✓"
    assert printable(text) == text
    assert printable(chr(7) + chr(8) + chr(0x7F) + chr(0x9B)) == "\\x07\\x08\\x7f\\x9b"
