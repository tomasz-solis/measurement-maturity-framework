"""Compatibility layer for UI helpers used by the Streamlit app.

The UI code was split into smaller modules, but the app still imports
symbols from ``mmf.ui``. This module keeps that import path stable while
re-exporting the public helpers from their new homes.
"""

from __future__ import annotations

from .components import (
    issue_counts,
    score_signal,
    severity_rank,
    suggestion_group_label,
)
from .layout import (
    data_table_html,
    heatmap_table_html,
    inject_theme_css,
    render_call,
    render_footer,
    render_section_header,
    threshold_band_html,
)
from .sidebar import (
    load_sidebar_examples,
    render_sample_picker,
    render_sidebar_examples,
)

__all__ = [
    "data_table_html",
    "heatmap_table_html",
    "inject_theme_css",
    "issue_counts",
    "load_sidebar_examples",
    "render_sample_picker",
    "render_call",
    "render_footer",
    "render_section_header",
    "render_sidebar_examples",
    "score_signal",
    "severity_rank",
    "suggestion_group_label",
    "threshold_band_html",
]
