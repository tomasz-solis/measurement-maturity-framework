"""Labels and tones for pack analysis results.

These pure functions turn scored and validated pack data into the words and
tones the app shows. They make no Streamlit calls.
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple


def severity_rank(sev: str) -> int:
    """Return a sort key for issue severity - lower means higher priority."""
    return {"ERROR": 0, "WARNING": 1, "INFO": 2}.get((sev or "").upper(), 9)


# One tone per band, for metric and pack scores alike.
_BAND_TONE = {
    "Decision-ready": "good",
    "Usable with caution": "watch",
    "Early/fragile": "alarm",
    "Not safe for decisions": "risk",
}


def score_signal(score: float, config: Any) -> Tuple[str, str]:
    """Return the band label and tone for a capped metric or pack score."""
    label = config.get_threshold_label(score)
    return label, _BAND_TONE[label]


def issue_counts(issues: List[Any]) -> Dict[str, int]:
    """Count validation issues by severity."""
    counts = {"error": 0, "warning": 0, "info": 0}
    for issue in issues:
        sev = getattr(issue, "severity", getattr(issue, "level", "")).lower()
        if sev in counts:
            counts[sev] += 1
    return counts


def suggestion_group_label(items: List[Dict[str, str]]) -> str:
    """Return the word that sums up a metric's suggestions."""
    severities = {(item.get("severity") or "").lower() for item in items}
    if "critical" in severities or "warning" in severities:
        return "Fix"
    if "info" in severities:
        return "Improve"
    return "Good"
