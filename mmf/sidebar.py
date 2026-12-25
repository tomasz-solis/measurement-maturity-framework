"""Sidebar logic: example discovery and download buttons.

These helpers are separated from the main render loop so the sidebar
setup can be tested and reasoned about independently.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Sequence

import streamlit as st

from .streamlit_compat import render_download_button


@dataclass(frozen=True)
class SidebarExample:
    """Represent one example pack that can be downloaded from the sidebar."""

    label: str
    file_name: str
    content: bytes
    description: str


_EXAMPLE_METADATA: dict[str, tuple[str, str]] = {
    "onboarding_measurement_ready.yaml": (
        "Onboarding (healthy)",
        "A healthy, decision-ready measurement system. What good looks like.",
    ),
    "mobile_app_measurement.yaml": (
        "Mobile app",
        "Reliable, decision-linked mobile metrics with a crash-free guardrail.",
    ),
    "notifications_measurement.yaml": (
        "Notifications",
        "Relevance and opt-out metrics wired to notification decisions.",
    ),
    "support_experience_measurement.yaml": (
        "Support experience",
        "Resolution, response time, and CSAT linked to support decisions.",
    ),
    "collaboration_portfolio_design.yaml": (
        "Collaboration portfolio design",
        "Good metrics, but two have no role and no link.",
    ),
    "search_decision_gap.yaml": (
        "Search decision gap",
        "Well-defined metrics, but a weak decision model.",
    ),
    "reporting_operating_gap.yaml": (
        "Reporting operating gap",
        "Solid metrics with no operating rhythm; used in the cross-vertical view.",
    ),
}
_PREFERRED_EXAMPLE_ORDER = tuple(_EXAMPLE_METADATA)

# The pack shown before anything is uploaded. A pack with gaps shows what the
# review finds; a healthy one would open on a page with nothing to report.
DEFAULT_SAMPLE_FILE = "search_decision_gap.yaml"


def repo_root() -> Path:
    """Return the repository root directory for template and example lookup.

    app.py lives at the repo root, so its parent is the anchor.
    sidebar.py lives in ``mmf/``, so we walk up one level from that
    package directory to reach the repository root.
    """
    return Path(__file__).resolve().parent.parent


def read_text_if_exists(path: Path) -> Optional[str]:
    """Read a UTF-8 text file and return its contents, or None if absent."""
    try:
        if path.exists() and path.is_file():
            return path.read_text(encoding="utf-8")
    except Exception:
        return None
    return None


def _example_sort_key(path: Path) -> tuple[int, str]:
    """Return a stable sort key that keeps the most useful examples first."""
    try:
        return (_PREFERRED_EXAMPLE_ORDER.index(path.name), path.name)
    except ValueError:
        return (len(_PREFERRED_EXAMPLE_ORDER), path.name)


def _example_label_and_description(file_name: str) -> tuple[str, str]:
    """Return sidebar copy for a known example pack, with a safe fallback."""
    if file_name in _EXAMPLE_METADATA:
        return _EXAMPLE_METADATA[file_name]

    stem = file_name.rsplit(".", 1)[0].replace("_", " ").strip()
    label = stem.title() or file_name
    return label, ""


def load_sidebar_examples() -> list[SidebarExample]:
    """Load the example packs that should be exposed in the sidebar."""
    root = repo_root()
    examples_dir = root / "examples"
    if not examples_dir.exists() or not examples_dir.is_dir():
        return []

    example_paths = sorted(
        [*examples_dir.glob("*.yaml"), *examples_dir.glob("*.yml")],
        key=_example_sort_key,
    )

    examples: list[SidebarExample] = []
    for path in example_paths:
        text = read_text_if_exists(path)
        if text is None:
            continue

        label, description = _example_label_and_description(path.name)
        examples.append(
            SidebarExample(
                label=label,
                file_name=path.name,
                content=text.encode("utf-8"),
                description=description,
            )
        )

    return examples


def render_sidebar_examples(examples: Sequence[SidebarExample]) -> None:
    """Render the sidebar section that exposes downloadable example packs."""
    st.markdown("---")
    st.subheader("Example Packs")

    if not examples:
        st.markdown(
            (
                '<p class="mmf-sidebar-note">'
                "No example packs found in ./examples "
                "(add one there to expose it in the app)."
                "</p>"
            ),
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            (
                '<p class="mmf-sidebar-note">'
                "Download one of the repo examples, then upload it here or adapt it locally."
                "</p>"
            ),
            unsafe_allow_html=True,
        )
        for example in examples:
            render_download_button(
                label=example.label,
                data=example.content,
                file_name=example.file_name,
                mime="text/yaml",
            )
            if example.description:
                st.markdown(
                    f'<p class="mmf-sidebar-example-copy">{example.description}</p>',
                    unsafe_allow_html=True,
                )


def default_sample_index(examples: Sequence[SidebarExample]) -> int:
    """Return the position of the default sample, or the first pack if it is absent."""
    for index, example in enumerate(examples):
        if example.file_name == DEFAULT_SAMPLE_FILE:
            return index
    return 0


def render_sample_picker(
    examples: Sequence[SidebarExample],
) -> Optional[SidebarExample]:
    """Let the reader choose which bundled pack to view when nothing is uploaded."""
    if not examples:
        return None
    labels = [example.label for example in examples]
    choice = st.selectbox(
        "Or view a bundled sample",
        labels,
        index=default_sample_index(examples),
        key="sample_pack",
        help="Shown until you upload a pack of your own.",
    )
    return examples[labels.index(choice)]
