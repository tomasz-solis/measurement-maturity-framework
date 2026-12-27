# app.py
"""Entry point for the Measurement Maturity Framework Streamlit app."""

from __future__ import annotations

from typing import Any

import streamlit as st

from mmf.schema import is_v2_pack
from mmf.headline import Verdict
from mmf.ui import (
    inject_theme_css,
    render_call,
    render_footer,
    load_sidebar_examples,
    render_sample_picker,
    render_sidebar_examples,
)
from mmf.views.common import MAX_UPLOAD_BYTES, load_yaml_bytes
from mmf.views.metric_pack import render_v1_pack
from mmf.views.vertical import render_v2_pack
from mmf.views.compare import render_cross_vertical

APP_TITLE = "Measurement Maturity Framework | Metric Pack Auditor"
FOOTER_TEXT = (
    "Rules-based checks. No silent edits. "
    "Schema-valid does not mean decision-ready. Use the suggestions as a checklist, not a verdict."
)


def main() -> None:
    """Render the Streamlit app."""
    st.set_page_config(
        page_title=APP_TITLE, layout="wide", initial_sidebar_state="auto"
    )
    inject_theme_css()

    sidebar_examples = load_sidebar_examples()

    uploaded = None
    sample = None
    multi_uploads: Any = []
    include_samples = True
    with st.sidebar:
        st.header("Inputs")
        mode = st.radio(
            "Mode",
            ["Review a pack", "Compare verticals"],
            index=0,
            help="Review one pack (v1 or v2), or compare several v2 verticals.",
        )
        if mode == "Review a pack":
            uploaded = st.file_uploader(
                "Upload a metric-pack YAML", type=["yaml", "yml"]
            )
            sample = render_sample_picker(sidebar_examples)
            render_sidebar_examples(sample)
        else:
            multi_uploads = (
                st.file_uploader(
                    "Upload vertical packs",
                    type=["yaml", "yml"],
                    accept_multiple_files=True,
                )
                or []
            )
            # The key changes with the uploads, so the default is applied again.
            include_samples = st.checkbox(
                "Include bundled v2 sample packs",
                value=not multi_uploads,
                key=f"include_samples_{bool(multi_uploads)}",
            )

    if mode == "Compare verticals":
        render_cross_vertical(multi_uploads, include_samples)
        render_footer(FOOTER_TEXT)
        return

    # --- Parse ---
    if uploaded:
        sample = None
        raw_bytes = uploaded.getvalue()
    elif sample is not None:
        raw_bytes = sample.content
    else:
        render_call(
            Verdict(
                headline="No pack to review yet",
                statement=(
                    "Upload a metric pack in the sidebar. The review checks owners, SQL, "
                    "tests and links to decisions. It never edits your file."
                ),
                mark="Upload a metric pack",
            )
        )
        render_footer(FOOTER_TEXT)
        return
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        st.error(
            f"File too large ({len(raw_bytes):,} bytes). Maximum is {MAX_UPLOAD_BYTES:,} bytes."
        )
        st.stop()

    try:
        pack = load_yaml_bytes(raw_bytes)
    except ValueError as exc:
        st.error(f"Cannot use this file. {exc}")
        st.stop()

    if is_v2_pack(pack):
        render_v2_pack(pack, sample)
    else:
        render_v1_pack(pack, sample)
    render_footer(FOOTER_TEXT)


if __name__ == "__main__":
    main()
