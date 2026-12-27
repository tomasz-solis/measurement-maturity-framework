"""Pieces that more than one view uses."""

from __future__ import annotations

from typing import Any, Dict

import streamlit as st
import yaml  # type: ignore[import-untyped]

from ..ui import (
    data_table_html,
    score_signal,
)

MAX_UPLOAD_BYTES = 1_000_000  # 1 MB

# Band -> status tone. The tone sets the weight of the mark, never a hue.
DIM_TONE = {
    "Strong": "good",
    "Partial": "watch",
    "Weak": "risk",
    "Not assessed": "none",
}

# Severity -> tag tone, shared by validation tables.
SEV_TONE = {"ERROR": "risk", "WARNING": "watch", "INFO": "accent", "CRITICAL": "risk"}

# Plain-English "why this check matters" for the validation panel. Codes not
# listed fall back to the issue's own message.
_WHY_IT_MATTERS = {
    "metric_sql_missing": (
        "Without source-controlled SQL, the number cannot be reproduced, "
        "audited, or handed to another team."
    ),
    "metric_tests_missing": (
        "With no checks, a broken metric surfaces in a board deck instead of a "
        "pipeline alert."
    ),
    "metric_requires_missing": (
        "Upstream dependencies are not listed, so tracing a break later takes "
        "longer."
    ),
    "missing_metric_accountable": (
        "With no owner, the metric drifts and no one is responsible when it breaks."
    ),
    "missing_schema_version": (
        "Without a schema version, future compatibility is harder to track."
    ),
    "unknown_schema_version": (
        "The declared schema version is not recognised by this build."
    ),
    "duplicate_metric_id": (
        "Duplicate ids make references ambiguous and risk double-counting."
    ),
    "missing_metric_name": (
        "A metric with no name is hard to reference, review, or discuss."
    ),
    "metric_missing_role": (
        "Without a role, it is unclear whether this is a primary, supporting, "
        "diagnostic, or guardrail metric."
    ),
    "broken_required_metric_reference": (
        "A decision points at a metric that does not exist, so it cannot "
        "actually be supported."
    ),
    "broken_guardrail_reference": (
        "A guardrail points at a metric that does not exist, so the safety check "
        "is not real."
    ),
    "broken_okr_reference": (
        "A metric links to an OKR that does not exist, so strategy linkage is "
        "broken."
    ),
    "broken_decision_reference": ("A metric links to a decision that does not exist."),
    "broken_kr_metric_reference": (
        "A key result points at a metric that does not exist."
    ),
    "unlinked_okr": (
        "This OKR has no key result that resolves to a defined metric, so it is "
        "not measured yet."
    ),
    "missing_vertical_owner": (
        "With no vertical owner, measurement decisions lack a clear accountable "
        "person."
    ),
    "internal_reference_in_public_sample": (
        "A public sample has private links. Clear them before committing."
    ),
}

# Short tag text per tone, for the narrow metric tables.
_SIGNAL_WORD = {"good": "Good", "watch": "Watch", "alarm": "Fragile", "risk": "Risk"}


def load_yaml_bytes(raw: bytes) -> Dict[str, Any]:
    """Parse raw YAML bytes and return a dict, raising ValueError on bad input."""
    try:
        data = yaml.safe_load(raw.decode("utf-8"))
    except UnicodeDecodeError as exc:
        raise ValueError("The file is not UTF-8 text.") from exc
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f" Look near line {mark.line + 1}." if mark else ""
        raise ValueError(f"The file is not valid YAML.{where}") from exc
    if not isinstance(data, dict):
        raise ValueError("The file must have named sections at the top, not a list.")
    return data


def score_tag(score: float, config: Any) -> tuple:
    """Return a (label, tone) tag for a capped metric score."""
    tone = score_signal(score, config)[1]
    return _SIGNAL_WORD[tone], tone


def render_why_it_matters(issues: list) -> None:
    """Render an exec-friendly 'why these checks matter' panel (no raw JSON)."""
    if not issues:
        return
    first_msg: Dict[str, str] = {}
    codes: list = []
    for issue in issues:
        code = getattr(issue, "code", "")
        if code and code not in first_msg:
            first_msg[code] = getattr(issue, "message", "")
            codes.append(code)
    if not codes:
        return
    rows = [
        {
            "Check": code.replace("_", " ").title(),
            "Why it matters": _WHY_IT_MATTERS.get(code, first_msg.get(code, "")),
        }
        for code in codes
    ]
    with st.expander("Why these checks matter", expanded=False):
        st.markdown(data_table_html(rows), unsafe_allow_html=True)


def render_sample_note(sample: Any) -> None:
    """Say that a bundled sample is on screen, and how to replace it."""
    if sample is not None:
        st.caption(
            f"Showing the bundled sample **{sample.label}**. {sample.description} "
            "Upload your own pack in the sidebar to review it instead."
        )
