"""Decision-centered view of a v2 vertical pack.

Turns the decision-readiness results plus the debt graph into per-decision rows
suitable for the app's Decision Map section and the one-page brief.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Mapping, Optional

from .normalise import normalise_pack
from .vertical_scoring import NOT_READY, READY, USABLE, VerticalScore

_READABLE_STATUS = {
    READY: "Decision-ready",
    USABLE: "Usable with caution",
    NOT_READY: "Not ready",
}

_NEXT_STEP = {
    READY: "No blocking measurement gap.",
    USABLE: "Close the noted gap before treating this as a hard decision gate.",
    NOT_READY: "Resolve the blocking metric or debt before using this decision.",
}


@dataclass
class DecisionView:
    """A single decision enriched for display."""

    id: str
    question: str
    owner: Optional[str]
    cadence: Optional[str]
    decision_type: Optional[str]
    required_metrics: List[str]
    guardrails: List[str]
    missing_metrics: List[str]
    readiness: str  # human-readable
    next_step: str = ""
    reasons: List[str] = field(default_factory=list)


def build_decision_map(
    pack: Mapping[str, Any],
    score: VerticalScore,
) -> List[DecisionView]:
    """Build per-decision views from a scored vertical.

    Decisions are joined by position, so a missing or repeated id cannot move
    one decision's status onto another.
    """
    pack = normalise_pack(pack)[0]
    name_by_id = {
        m.get("id"): m.get("name") or m.get("id") for m in pack.get("metrics") or []
    }

    views: List[DecisionView] = []
    for d, r in zip(pack.get("decisions") or [], score.decision_readiness):
        required = d.get("required_metrics") or []
        guardrails = d.get("guardrails") or []
        next_step = _NEXT_STEP.get(r.status, "")
        if r.status == READY and guardrails:
            next_step += " Keep guardrails in the review rhythm."
        views.append(
            DecisionView(
                id=d.get("id", ""),
                question=d.get("question", ""),
                owner=d.get("owner"),
                cadence=d.get("cadence"),
                decision_type=d.get("decision_type"),
                required_metrics=[name_by_id.get(m, m) for m in required],
                guardrails=[name_by_id.get(m, m) for m in guardrails],
                missing_metrics=[
                    m for m in (required + guardrails) if m not in name_by_id
                ],
                readiness=_READABLE_STATUS.get(r.status, r.status),
                next_step=next_step,
                reasons=r.reasons,
            )
        )
    return views
