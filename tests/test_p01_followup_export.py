"""P01 follow-up: exporter findings of the cross-package review.

FAIL-OPEN-4 / EVIDENCE-CONTRACT-5: the "Human Approval" stage passed whenever the recorded answer was "approve",
even when a script supplied it or the release refused it.
EVIDENCE-CONTRACT-4: the recovery time was read only from seconds_breach_to_healthy, which is null for a rollback to
a build that is DOWN by design ("in None s").
"""
from __future__ import annotations

from tools import export_ui_data as ex


def cand(source, answer, outcome, deployed=None):
    return {"candidate_id": "c1", "approval_source": source, "approval_answer": answer, "deploy_outcome": outcome,
            "deployed": deployed, "decision": {"decision": "ESCALATE"}}


def stage(cands):
    st = ex.build_timeline_stages({}, None, None, cands, None, None, deployments=[])
    return next(s for s in st if s["id"] == "approval")


def test_a_human_approval_that_was_released_passes():
    assert ex.approval_stage([cand("human_cli", "approve", "promoted", True)])[0] == "pass"
    assert ex.approval_stage([cand("human_relayed", "approve", "rolled_back", True)])[0] == "pass"


def test_a_scripted_answer_is_never_a_passed_human_approval():
    st, why = ex.approval_stage([cand("scripted_test", "approve", "promoted", True)])
    assert st == "skipped" and "No human review" in why


def test_a_refused_noninteractive_answer_is_not_a_pass():
    st, _ = ex.approval_stage([cand("stdin_noninteractive", "approve", "awaiting_review", False)])
    assert st != "pass"


def test_a_human_approve_that_the_release_did_not_accept_is_not_a_pass():
    st, why = ex.approval_stage([cand("human_relayed", "approve", "awaiting_review", False)])
    assert st == "unknown" and "not accepted" in why


def test_a_human_reject_fails_and_a_legacy_deployed_human_approval_passes():
    assert ex.approval_stage([cand("human_cli", "reject", "human_rejected", False)])[0] == "fail"
    assert ex.approval_stage([cand("human_cli", None, None, True)])[0] == "pass"


def test_the_stage_in_the_timeline_uses_the_same_rule():
    assert stage([cand("scripted_test", "approve", "promoted", True)])["status"] == "skipped"


def test_recovery_seconds_prefers_the_restored_time_and_never_invents_one():
    assert ex.recovery_seconds({"seconds_breach_to_restored": 4.2, "seconds_breach_to_healthy": None}) == 4.2
    assert ex.recovery_seconds({"seconds_breach_to_healthy": 5.9}) == 5.9
    assert ex.recovery_seconds({"seconds_breach_to_restored": None, "seconds_breach_to_healthy": None}) is None
    assert ex.recovery_seconds(None) is None


def test_recovery_text_never_reads_none_seconds():
    d = [{"candidate_id": "c1", "deploy_outcome": "rolled_back", "deployed": True,
          "rollback": {"seconds_breach_to_restored": None, "seconds_breach_to_healthy": None, "reason": "probe"}}]
    c = [cand(None, None, "rolled_back", True)]
    rec = next(s for s in ex.build_timeline_stages({}, None, None, c, None, None, deployments=d)
               if s["id"] == "recovery")
    assert "None" not in rec["details"] and "recovery time not recorded" in rec["details"]
