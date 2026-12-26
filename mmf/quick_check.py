"""Check one decision from six yes or no answers, without a YAML file.

The answers become a small pack in memory, and ``score_vertical`` judges it with
the same rules as any other pack. Description, unit, grain and tier are not
asked, so they stay blank.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List

from .vertical_scoring import NOT_READY, READY, USABLE, score_vertical

# Stands for a ticked box in a field where the scorer looks for something.
_CONFIRMED = "confirmed"

_METRIC, _DECISION, _EVENT = "your metric", "your decision", "your tracking"


@dataclass(frozen=True)
class QuickCheck:
    """The decision status in words, and one fix line per gap."""

    headline: str
    fixes: List[str]


def quick_pack(
    *,
    owner: bool,
    query: bool,
    tests: bool,
    tracking: bool,
    guardrail: bool,
    review: bool,
) -> Dict[str, Any]:
    """Build the one-metric, one-decision pack that the answers describe."""
    metric: Dict[str, Any] = {"id": _METRIC, "depends_on": [_EVENT]}
    if owner:
        metric["accountable"] = _CONFIRMED
    if query:
        metric["sql"] = {"value": _CONFIRMED}
    if tests:
        metric["tests"] = [_CONFIRMED]
    return {
        "metrics": [metric],
        "decisions": [
            {
                "id": _DECISION,
                # A rollout needs a guardrail; monitoring does not.
                "decision_type": "monitoring" if guardrail else "rollout",
                "required_metrics": [_METRIC],
            }
        ],
        "instrumentation": [
            {"id": _EVENT, "status": "complete" if tracking else "missing"}
        ],
        "operating_model": {"review_cadence": _CONFIRMED if review else None},
    }


def check_decision(**answers: bool) -> QuickCheck:
    """Score the answers and return the status with the fix for each gap."""
    score = score_vertical(quick_pack(**answers))
    status = score.decision_readiness[0].status
    fixes = [item.recommended_fix for item in score.debt]
    count = f"{len(fixes)} gap{'' if len(fixes) == 1 else 's'}."
    headline = {
        READY: "Ready, if your answers are right.",
        USABLE: f"Usable with caution: {count}",
        NOT_READY: f"Not ready: {count}",
    }[status]
    if not any(answers.values()):
        headline = f"Nothing ticked yet: {count}"
    return QuickCheck(headline, fixes)
