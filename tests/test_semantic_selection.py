from pipeline.semantic_selection import CandidateObservation, select


def test_review_requirement_and_missing_or_conflicting_evidence_cannot_be_bypassed():
    first = CandidateObservation("first", "AUTO_APPLY", "pass", "a")
    for other in (
        CandidateObservation("second", "ESCALATE", "pass", "a"),
        CandidateObservation("second", "AUTO_APPLY", "timeout", None),
        CandidateObservation("second", "AUTO_APPLY", "pass", "b"),
    ):
        assert select([first, other])[:2] == ("ESCALATE", None)
    assert select([CandidateObservation("z", "AUTO_APPLY", "pass", "a"), first])[:2] == ("AUTO_APPLY", "first")
    assert select([CandidateObservation("z", "AUTO_APPLY", "fail", None)])[:2] == ("REJECT", None)
