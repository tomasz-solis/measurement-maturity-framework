"""Comparison across v2 vertical packs. It shows patterns and never ranks."""

from __future__ import annotations

from typing import Any

import streamlit as st
import yaml  # type: ignore[import-untyped]

from ..streamlit_compat import render_download_button
from ..schema import is_v2_pack
from ..headline import (
    Verdict,
    comparison_verdict,
)
from ..cross_vertical import compare_verticals
from ..exports import (
    cross_vertical_matrix_to_csv,
    cross_vertical_shared_gaps_to_csv,
)
from ..ui import (
    data_table_html,
    heatmap_table_html,
    render_call,
    render_section_header,
    load_sidebar_examples,
)
from .common import DIM_TONE, MAX_UPLOAD_BYTES, load_yaml_bytes

_OVERALL_TONE = {
    "Decision-ready": "good",
    "Usable with caution": "watch",
    "Fragile": "alarm",
    "Not ready for recurring decisions": "risk",
}


def _decisions_tone(ready: int, total: int) -> str:
    """Tone for the 'decisions ready' heatmap row."""
    if total == 0:
        return "none"
    if ready == total:
        return "good"
    if ready == 0:
        return "risk"
    return "watch"


def _load_bundled_v2_examples() -> list:
    """Load bundled example packs that use the v2 schema, as (name, pack) pairs."""
    out = []
    for example in load_sidebar_examples():
        try:
            data = yaml.safe_load(example.content.decode("utf-8"))
        except Exception:
            continue
        if isinstance(data, dict) and is_v2_pack(data):
            out.append((example.file_name, data))
    return out


def render_cross_vertical(uploaded_list: Any, include_samples: bool) -> None:
    """Render the cross-vertical comparison (pattern view, never a ranking)."""
    packs = []
    for uploaded in uploaded_list or []:
        size = len(uploaded.getvalue())
        if size > MAX_UPLOAD_BYTES:
            st.warning(
                f"Skipped {uploaded.name}: {size:,} bytes is over the "
                f"{MAX_UPLOAD_BYTES:,} byte limit."
            )
            continue
        try:
            data = load_yaml_bytes(uploaded.getvalue())
        except Exception as exc:
            st.warning(f"Skipped {uploaded.name}: {exc}")
            continue
        if is_v2_pack(data):
            packs.append((uploaded.name, data))
        else:
            st.warning(f"Skipped {uploaded.name}: not a v2 vertical pack.")

    if include_samples:
        packs.extend(_load_bundled_v2_examples())

    unique: list = []
    for name, data in packs:
        if any(data == other for _, other in unique):
            st.warning(
                f"Skipped {name}: the same content is already in the comparison."
            )
        else:
            unique.append((name, data))
    packs = unique

    if len(packs) < 2:
        render_call(
            Verdict(
                headline="Nothing to compare yet",
                statement=(
                    "A comparison needs at least two v2 vertical packs. Upload them in "
                    "the sidebar, or include the bundled samples."
                ),
                mark="at least two",
            )
        )
        return

    view = compare_verticals(packs)
    render_call(comparison_verdict(view))
    render_section_header(
        "Compare Verticals",
        "Patterns across verticals: shared gaps and where to focus enablement. It compares "
        "patterns and doesn't rank verticals.",
    )

    # Verticals as columns, dimensions as rows: reads top-to-bottom, no
    # horizontal scrolling on a desktop, and the marks get heavier as areas get weaker.
    column_headers = [summary.name for summary in view.summaries]
    heat_rows = [
        (
            "Overall readiness",
            [
                (s.overall_band, _OVERALL_TONE.get(s.overall_band, "none"))
                for s in view.summaries
            ],
        ),
        (
            "Decisions ready",
            [
                (
                    f"{s.decisions_ready}/{s.decisions_total}",
                    _decisions_tone(s.decisions_ready, s.decisions_total),
                )
                for s in view.summaries
            ],
        ),
        (
            "Areas assessed",
            [(s.areas_assessed, "none") for s in view.summaries],
        ),
    ]
    for dim in view.dimension_names:
        heat_rows.append(
            (
                dim,
                [
                    (
                        s.dimensions.get(dim, " - "),
                        DIM_TONE.get(s.dimensions.get(dim, ""), "none"),
                    )
                    for s in view.summaries
                ],
            )
        )
    st.markdown(heatmap_table_html(column_headers, heat_rows), unsafe_allow_html=True)
    st.caption(
        "The heavier the mark, the weaker the area. Plain text needs nothing, an "
        "outline needs care, a thick outline is fragile, and a solid block is weak "
        "or not ready. Grey text is not graded."
    )
    render_download_button(
        label="Download cross_vertical_matrix.csv",
        data=cross_vertical_matrix_to_csv(view).encode("utf-8"),
        file_name="cross_vertical_matrix.csv",
        mime="text/csv",
        key="cv_matrix_download",
    )

    render_section_header(
        "Shared Gaps",
        "Dimensions that are weak in several verticals. These are the enablement priorities a "
        "cross-vertical owner can act on.",
    )
    if view.shared_gaps:
        gap_rows = [
            {
                "Dimension": gap.dimension,
                "Weak in": gap.weak,
                "Partial in": gap.partial,
                "Verticals (weak)": ", ".join(gap.verticals_weak) or " - ",
            }
            for gap in view.shared_gaps
        ]
        st.markdown(data_table_html(gap_rows), unsafe_allow_html=True)
        render_download_button(
            label="Download shared_gaps.csv",
            data=cross_vertical_shared_gaps_to_csv(view).encode("utf-8"),
            file_name="shared_gaps.csv",
            mime="text/csv",
            key="cv_gaps_download",
        )
    else:
        st.caption("No shared gaps across the selected verticals.")
    st.caption("This view compares patterns, not a single-number ranking of verticals.")
