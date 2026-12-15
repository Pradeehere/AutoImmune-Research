"""Deterministic, separately versioned study selection for visible semantic checks."""

from dataclasses import dataclass


POLICY = "semantic-selection-study-v1"


@dataclass(frozen=True)
class CandidateObservation:
    id: str
    gate_decision: str
    semantic_status: str
    behavior_sha256: str | None


def select(candidates: list[CandidateObservation]) -> tuple[str, str | None, str]:
    if len({candidate.id for candidate in candidates}) != len(candidates):
        raise ValueError("candidate identifiers must be unique within the incident")
    if any(candidate.gate_decision not in {"REJECT", "ESCALATE", "AUTO_APPLY"} for candidate in candidates):
        raise ValueError("unknown gate decision")
    viable = [candidate for candidate in candidates
              if candidate.gate_decision != "REJECT" and candidate.semantic_status != "fail"]
    if not viable:
        return "REJECT", None, "no candidate survived the gate and semantic evidence"
    if any(c.gate_decision == "ESCALATE" or c.semantic_status != "pass" or not c.behavior_sha256
           for c in viable):
        return "ESCALATE", None, "review required or semantic evidence incomplete"
    if len({c.behavior_sha256 for c in viable}) != 1:
        return "ESCALATE", None, "candidate behaviors disagree"
    return "AUTO_APPLY", min(c.id for c in viable), "recorded candidate behaviors agree"
