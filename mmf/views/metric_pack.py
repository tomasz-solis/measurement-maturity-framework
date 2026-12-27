"""Review of a v1 metric pack."""

from __future__ import annotations

from typing import Any, Dict, Mapping

import streamlit as st

from ..config import load_config
from ..validator import validate_metric_pack
from ..scoring import score_pack
from ..suggestions import deterministic_suggestions
from ..mermaid import build_strategy_mermaid
from ..streamlit_mermaid import render_mermaid
from ..headline import pack_verdict
from ..ui import (
    data_table_html,
    render_call,
    render_section_header,
    threshold_band_html,
    severity_rank,
    issue_counts,
    suggestion_group_label,
)
from .common import SEV_TONE, render_sample_note, render_why_it_matters, score_tag


def _render_validation_section(
    validation: Any,
    issues: list,
    grouped: Dict[str, list],
) -> tuple[int, int]:
    """Render the validation results: status banner, stat cards, and issue table."""
    render_section_header(
        "Validation",
        "Check the structure first. Scoring still runs when there are issues, but this section "
        "shows how far to trust the input.",
    )

    if validation.ok:
        st.success(
            "Schema checks passed. That does not mean the pack is ready to use without review."
        )
    else:
        st.error(
            "Schema errors found. Fix these first. Scoring still runs, but the results may be misleading."
        )

    counts = issue_counts(issues)
    metrics_needing_attention = sum(
        1
        for items in grouped.values()
        if any((item.get("severity") or "").lower() != "good" for item in items)
    )
    metrics_showing_strength = sum(
        1
        for items in grouped.values()
        if items
        and all((item.get("severity") or "").lower() == "good" for item in items)
    )

    col_a, col_b, col_c = st.columns(3)
    col_a.metric(
        "Errors",
        counts["error"],
        help="Blocking issues that can distort scoring or meaning.",
    )
    col_b.metric(
        "Warnings",
        counts["warning"],
        help="Gaps that weaken decision confidence.",
    )
    col_c.metric(
        "Info",
        counts["info"],
        help="Optional cleanups and future-proofing notes.",
    )

    issues_sorted = sorted(
        issues,
        key=lambda i: (
            severity_rank(getattr(i, "severity", getattr(i, "level", ""))),
            getattr(i, "code", ""),
        ),
    )

    if issues_sorted:

        def _icon(sev: str) -> str:
            s = sev.lower()
            if s == "error":
                return "ERROR"
            if s == "warning":
                return "WARNING"
            if s == "info":
                return "INFO"
            return sev

        rows = []
        for i in issues_sorted:
            sev = getattr(i, "severity", getattr(i, "level", "")) or ""
            rows.append(
                {
                    "Location": getattr(i, "human_location", "")
                    or getattr(i, "path", ""),
                    "Severity": (_icon(sev), SEV_TONE.get(sev.upper(), "none")),
                    "Code": getattr(i, "code", ""),
                    "Message": getattr(i, "message", ""),
                }
            )
        st.markdown(data_table_html(rows), unsafe_allow_html=True)
    else:
        st.caption("No issues found.")

    render_why_it_matters(issues)

    return metrics_needing_attention, metrics_showing_strength


def _render_scoring_section(
    score_result: Any,
    config: Any,
    t_ready: float,
    t_caution: float,
    t_early: float,
) -> None:
    """Render the scoring section: summary metrics, threshold band, per-metric table."""
    render_section_header(
        "Scoring",
        "This score is about metric safety, not business performance. The pack score blends "
        "average metric quality with the weakest metric.",
    )

    pack_score = score_result.pack_score
    pack_label = config.get_threshold_label(pack_score)

    col_a, col_b, col_c = st.columns(3)
    col_a.metric(
        "Pack Score",
        f"{pack_score:.2f}",
        help=(
            f"{pack_label} "
            f"({t_ready}+ = decision-ready, "
            f"{t_caution}-{int(t_ready - 1)} = caution, "
            f"{t_early}-{int(t_caution - 1)} = early/fragile, "
            f"<{t_early} = not safe)"
        ),
    )
    col_b.metric(
        "Weakest Metric",
        f"{score_result.min_metric_score:.0f}",
        help=(
            "Lowest metric score. The pack score is pulled toward this value. "
            "Deprecated metrics are left out while any other metric exists."
        ),
    )
    col_c.metric(
        "Average Metric",
        f"{score_result.avg_metric_score:.2f}",
        help=(
            "Simple average of the metric scores before the floor is applied. "
            "Deprecated metrics are left out while any other metric exists."
        ),
    )

    st.markdown(
        threshold_band_html(
            t_ready=t_ready, t_caution=t_caution, t_early=t_early, pack_label=pack_label
        ),
        unsafe_allow_html=True,
    )

    metric_rows = [
        {
            "Metric": ms.name,
            "Signal": score_tag(ms.score, config),
            "Score": int(ms.score),
            "Status": ms.status,
            "Tier": ms.tier or " - ",
            "ID": ms.metric_id,
            "Why": ms.why,
        }
        for ms in score_result.metric_scores
    ]
    st.markdown(data_table_html(metric_rows), unsafe_allow_html=True)


def _render_suggestions_section(
    grouped: Dict[str, list],
    metrics: list,
    metric_count: int,
    metrics_needing_attention: int,
    metrics_showing_strength: int,
) -> None:
    """Render the deterministic suggestions section, grouped by metric."""
    render_section_header(
        "Suggestions",
        "Suggestions are rules-based too, grouped by metric so the next step is easy to see.",
    )

    col_a, col_b, col_c = st.columns(3)
    col_a.metric(
        "Metrics to improve",
        metrics_needing_attention,
        help="Metrics with at least one warning, info, or critical follow-up.",
    )
    col_b.metric(
        "Metrics with nothing to add",
        metrics_showing_strength,
        help="Metrics showing only positive signals in this pass.",
    )
    col_c.metric(
        "Total metrics", metric_count, help="The full scope of the reviewed pack."
    )

    if not grouped:
        st.caption("No suggestions.")
        return

    name_by_id = {m.get("id"): m.get("name") or m.get("id") for m in metrics}
    ordered_groups = sorted(
        grouped.items(),
        key=lambda pair: (
            (
                0
                if any(
                    (item.get("severity") or "").lower() != "good" for item in pair[1]
                )
                else 1
            ),
            name_by_id.get(pair[0], pair[0] or ""),
        ),
    )

    for mid, items in ordered_groups:
        title = f"[{suggestion_group_label(items)}] {name_by_id.get(mid, mid)} - {mid}"
        with st.expander(title, expanded=False):
            order = {"critical": 0, "warning": 0, "info": 1}
            for it in sorted(
                items, key=lambda it: order.get((it.get("severity") or "").lower(), 2)
            ):
                sev = (it.get("severity") or "").lower()
                msg = it.get("message") or ""
                if sev == "good":
                    st.caption(msg)
                elif sev in ("warning", "critical"):
                    st.warning(msg)
                else:
                    st.info(msg)


def _render_strategy_section(normalized_pack: Mapping[str, Any]) -> None:
    """Render the optional Mermaid strategy tree section."""
    render_section_header(
        "Strategy Tree",
        "Optional: how the pack rolls up into levers and business outcomes, and where one weak "
        "metric can distort the bigger picture.",
    )

    try:
        mermaid_code = build_strategy_mermaid(normalized_pack)
    except Exception as e:
        st.warning(f"Could not build strategy tree: {e}")
        return

    if not mermaid_code:
        st.caption("No strategy defined in this pack.")
        return

    try:
        render_mermaid(mermaid_code, height=760)
    except Exception as e:
        st.warning(f"Could not render diagram in Streamlit: {e}")
        st.code(mermaid_code, language="mermaid")


def render_v1_pack(pack: Dict[str, Any], sample: Any = None) -> None:
    """Render the original v1 metric-pack review for a single pack."""
    validation = validate_metric_pack(pack)
    normalized_pack = validation.pack
    issues = list(validation.issues or [])
    score_result = score_pack(normalized_pack)
    grouped = deterministic_suggestions(normalized_pack, score_result)
    config = load_config()
    t_ready = config.thresholds["decision_ready"]
    t_caution = config.thresholds["usable_with_caution"]
    t_early = config.thresholds["early_fragile"]

    pack_meta = normalized_pack.get("pack") or {}

    metrics = normalized_pack.get("metrics", []) or []
    metric_count = len(metrics)

    render_call(pack_verdict(pack_meta, score_result, issues, config))
    render_sample_note(sample)

    metrics_needing, metrics_strong = _render_validation_section(
        validation, issues, grouped
    )
    _render_scoring_section(score_result, config, t_ready, t_caution, t_early)
    _render_suggestions_section(
        grouped, metrics, metric_count, metrics_needing, metrics_strong
    )
    _render_strategy_section(normalized_pack)
