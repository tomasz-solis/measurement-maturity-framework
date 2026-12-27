"""Review of one v2 vertical pack."""

from __future__ import annotations

from typing import Any, Dict

import streamlit as st

from ..config import load_config
from ..streamlit_compat import render_download_button
from ..scoring import score_pack
from ..vertical_validator import validate_vertical_pack
from ..vertical_scoring import score_vertical
from ..mermaid import build_vertical_strategy_mermaid
from ..streamlit_mermaid import render_mermaid
from ..decision_map import build_decision_map
from ..brief import build_brief
from ..quick_check import check_decision
from ..headline import vertical_verdict
from ..exports import export_all
from ..ui import (
    data_table_html,
    render_call,
    render_section_header,
    issue_counts,
)
from .common import (
    DIM_TONE,
    SEV_TONE,
    render_sample_note,
    render_why_it_matters,
    score_tag,
)


def _debt_tone(severity: str) -> str:
    """Map a debt severity to a tag tone."""
    s = (severity or "").lower()
    if s in {"critical", "high"}:
        return "risk"
    if s == "medium":
        return "alarm"
    return "watch"


def _render_export_buttons(
    pack: Dict[str, Any],
    validation: Any,
    score_result: Any,
    vertical_score: Any,
) -> None:
    """Render sidebar download buttons for the four FR10 export artifacts."""
    st.markdown("---")
    st.subheader("Exports")
    bundle = export_all(pack, validation, score_result, vertical_score)
    mimes = {
        "validation.json": "application/json",
        "metric_readiness.csv": "text/csv",
        "vertical_score.csv": "text/csv",
        "brief.md": "text/markdown",
    }
    for file_name, content in bundle.items():
        render_download_button(
            label=f"Download {file_name}",
            data=content.encode("utf-8"),
            file_name=file_name,
            mime=mimes.get(file_name, "text/plain"),
            key=f"export_{file_name}",
        )


def _render_v2_strategy(pack: Dict[str, Any]) -> None:
    """Render the v2 strategy tree (Mermaid) for a vertical pack."""
    try:
        code = build_vertical_strategy_mermaid(pack)
    except Exception as exc:  # noqa: BLE001 - degrade gracefully in the UI
        st.warning(f"Could not build strategy tree: {exc}")
        return

    if not code.strip():
        st.caption("No strategy or OKRs defined in this pack yet.")
        return

    try:
        render_mermaid(code, height=620)
    except Exception as exc:  # noqa: BLE001
        st.warning(f"Could not render diagram in Streamlit: {exc}")
        st.code(code, language="mermaid")


def _render_quick_check() -> None:
    """Let a visitor check one decision of their own with six checkboxes."""
    with st.expander("Check one of your own decisions", expanded=False):
        st.markdown(
            "Pick one decision and the metric it rests on. Tick what you can confirm. "
            "An unticked box counts as missing, so this is the strict reading."
        )
        result = check_decision(
            owner=st.checkbox("The metric has a named owner.", key="quick_owner"),
            query=st.checkbox(
                "Its query is saved where others can review it.", key="quick_query"
            ),
            tests=st.checkbox("An automated test checks it.", key="quick_tests"),
            tracking=st.checkbox(
                "The tracking it needs is complete.", key="quick_tracking"
            ),
            guardrail=st.checkbox(
                "A guardrail is watched, or a wrong call could do no harm.",
                key="quick_guardrail",
            ),
            review=st.checkbox(
                "The decision is reviewed regularly.", key="quick_review"
            ),
        )
        st.markdown(f"**{result.headline}**")
        if result.fixes:
            st.markdown("\n".join(f"- {fix}" for fix in result.fixes))
        st.caption(
            "Based only on your answers. The app has not seen your query, tests or "
            "data. It did not ask about the metric's description, unit, grain or tier."
        )


def render_v2_pack(pack: Dict[str, Any], sample: Any = None) -> None:
    """Render the v2 vertical-readiness view for a single vertical pack."""
    validation = validate_vertical_pack(pack)
    pack = dict(validation.pack)  # normalised, so a wrong type cannot crash a section
    config = load_config()
    issues = list(validation.issues or [])
    vertical_score = score_vertical(pack)
    score_result = score_pack(pack)
    decision_views = build_decision_map(pack, vertical_score)
    brief_md = build_brief(pack, vertical_score)

    vertical = pack.get("vertical") or {}
    pack_meta = pack.get("pack") or {}

    name = str(vertical.get("name") or pack_meta.get("name") or "Untitled Vertical")
    with st.sidebar:
        _render_export_buttons(pack, validation, score_result, vertical_score)

    render_call(
        vertical_verdict(
            name,
            str(pack_meta.get("schema_version", "2.0")),
            vertical_score,
            decision_views,
            score_result,
            issues,
            config,
            pack,
        )
    )
    render_sample_note(sample)
    if sample is not None:
        _render_quick_check()

    # --- Vertical overview ---
    render_section_header(
        "Vertical Overview",
        "What this product area is and who owns its measurement.",
    )
    st.markdown(f"**{name}** - {vertical.get('description', '')}")
    st.caption(
        f"Owner: {vertical.get('owner', ' - ')} | "
        f"Lifecycle: {vertical.get('lifecycle_stage', ' - ')}"
    )

    # --- Vertical readiness scorecard ---
    render_section_header(
        "Vertical Readiness",
        "Decision-ready fraction plus a dimension profile, shown as bands, not a falsely precise "
        "number. Missing sections are 'not assessed', not zero.",
    )
    dim_rows = [
        {
            "Dimension": d.name,
            "Status": (d.band, DIM_TONE.get(d.band, "none")),
            "Why": d.driver,
        }
        for d in vertical_score.dimensions
    ]
    st.markdown(data_table_html(dim_rows), unsafe_allow_html=True)

    # --- Decision map ---
    render_section_header(
        "Decision Map",
        "Each recurring decision and whether its measurement can support it.",
    )
    if not decision_views:
        st.caption("No decisions defined in this pack.")
    for dv in decision_views:
        title = f"[{dv.readiness}] {dv.question or dv.id}"
        with st.expander(title, expanded=False):
            st.caption(
                f"Owner: {dv.owner or ' - '} | Cadence: {dv.cadence or ' - '} | "
                f"Type: {dv.decision_type or ' - '}"
            )
            if dv.required_metrics:
                st.markdown("**Required metrics:** " + ", ".join(dv.required_metrics))
            if dv.guardrails:
                st.markdown("**Guardrails:** " + ", ".join(dv.guardrails))
            if dv.missing_metrics:
                st.warning(
                    "Missing metric reference(s): " + ", ".join(dv.missing_metrics)
                )
            for reason in dv.reasons:
                st.markdown(f"- {reason}")
            if dv.next_step:
                st.info(dv.next_step)

    # --- Measurement debt ---
    render_section_header(
        "Measurement Debt",
        "Derived from the graph (plus any authored items), sorted by severity.",
    )
    if vertical_score.debt:
        debt_rows = [
            {
                "Severity": (item.severity, _debt_tone(item.severity)),
                "Type": item.type,
                "Source": item.source,
                "Description": item.description,
                "Recommended fix": item.recommended_fix,
            }
            for item in vertical_score.debt
        ]
        st.markdown(data_table_html(debt_rows), unsafe_allow_html=True)
    else:
        st.success("No measurement debt detected from the structure.")

    # --- Metric readiness (Layer 1) ---
    render_section_header(
        "Metric Readiness",
        "The v1 structural score for each metric, reused unchanged.",
    )
    metric_rows = [
        {
            "Metric": ms.name,
            "Signal": score_tag(ms.score, config),
            "Score": int(ms.score),
            "Tier": ms.tier or " - ",
            "Status": ms.status,
            "ID": ms.metric_id,
            "Why": ms.why,
        }
        for ms in score_result.metric_scores
    ]
    st.markdown(data_table_html(metric_rows), unsafe_allow_html=True)

    # --- Validation ---
    render_section_header(
        "Validation",
        "Structural and cross-reference checks. Warnings do not block scoring.",
    )
    if validation.ok:
        note = "No structural errors."
        if issue_counts(issues)["warning"]:
            note += " Review the warnings below."
        st.success(note)
    else:
        st.error("Structural errors found. Fix these first.")
    if issues:
        issue_rows = [
            {
                "Location": getattr(i, "human_location", "") or getattr(i, "path", ""),
                "Severity": (
                    i.severity,
                    SEV_TONE.get((i.severity or "").upper(), "none"),
                ),
                "Code": i.code,
                "Message": i.message,
            }
            for i in issues
        ]
        st.markdown(data_table_html(issue_rows), unsafe_allow_html=True)
    else:
        st.caption("No issues found.")
    render_why_it_matters(issues)

    # --- Strategy tree ---
    render_section_header(
        "Strategy Tree",
        "How primary metrics ladder up through OKRs to vertical outcomes and "
        "company goals.",
    )
    _render_v2_strategy(pack)

    # --- One-page brief ---
    render_section_header(
        "One-Page Brief",
        "Deterministic Markdown you can paste into a planning doc.",
    )
    with st.container(key="brief"):
        st.markdown(brief_md)
    render_download_button(
        label="Download brief.md",
        data=brief_md.encode("utf-8"),
        file_name="brief.md",
        mime="text/markdown",
        key="brief_download_section",
    )
