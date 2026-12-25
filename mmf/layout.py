"""HTML/CSS layout helpers for the MMF Streamlit app.

All functions here produce HTML or inject CSS. None of them depend on
Streamlit session state or uploaded data - they only take plain Python
arguments and call st.markdown / st.write.
"""

from __future__ import annotations

from html import escape
from pathlib import Path
from typing import Any, Dict, List, Tuple

import streamlit as st

from .headline import Verdict

_THEME_CSS_PATH = Path(__file__).parent / "theme.css"
_THEME_TOKENS_PATH = Path(__file__).parent / "theme-tokens.css"

# Headlines with more characters than this use the smaller size.
_LONG_HEADLINE = 22
# On a phone, a table cell with more characters than this takes the full width.
_WIDE_CELL = 18
# A figure that is a word, not a measured number, is set in the sans.
_WORDS = ' class="lab-figures__words"'


def inject_theme_css() -> None:
    """Inject the shared design tokens, then the main app theme from theme.css."""
    try:
        tokens = _THEME_TOKENS_PATH.read_text(encoding="utf-8")
    except FileNotFoundError:
        tokens = ""  # Degrade gracefully if the file is missing
    try:
        css = _THEME_CSS_PATH.read_text(encoding="utf-8")
    except FileNotFoundError:
        css = ""  # Degrade gracefully if the file is missing

    st.markdown(f"<style>\n{tokens}\n{css}\n</style>", unsafe_allow_html=True)


def render_masthead(settings: List[str]) -> None:
    """Render the one mono line that names the app and what is under review."""
    items = "".join(f"<span>{escape(item)}</span>" for item in settings)
    st.markdown(
        '<div class="lab-masthead">'
        "<p><strong>Product Decision Lab</strong><span>Measurement Maturity</span></p>"
        f"<p>{items}</p>"
        "</div>",
        unsafe_allow_html=True,
    )


def call_html(verdict: Verdict) -> str:
    """Return the verdict as the headline, with its reason and the figures behind it."""
    size = " lab-call__headline--long" if len(verdict.headline) > _LONG_HEADLINE else ""
    statement = escape(verdict.statement)
    if verdict.mark:
        mark = escape(verdict.mark)
        statement = statement.replace(
            mark, f'<span class="lab-mark lab-mark--words">{mark}</span>', 1
        )
    figures = "".join(
        f"<div><dt>{escape(f.label)}<span>{escape(f.meta)}</span></dt>"
        f"<dd{'' if _has_digit(f.value) else _WORDS}>{escape(f.value)}</dd></div>"
        for f in verdict.figures
    )
    return (
        '<div class="lab-call">'
        f'<h1 class="lab-call__headline{size}">{escape(verdict.headline)}</h1>'
        '<div class="lab-call__body">'
        f'<div class="lab-call__reason"><p class="lab-call__statement">{statement}</p>'
        "</div>"
        + (f'<dl class="lab-figures">{figures}</dl>' if figures else "")
        + "</div></div>"
    )


def render_call(verdict: Verdict) -> None:
    """Render the masthead and the verdict that opens every view."""
    render_masthead(verdict.settings)
    st.markdown(call_html(verdict), unsafe_allow_html=True)


def _has_digit(text: str) -> bool:
    """Return whether the text holds a number, which decides sans or mono."""
    return any(character.isdigit() for character in text)


def render_section_header(title: str, description: str) -> None:
    """Open a major section with an ink rule, its name and what it is for."""
    st.markdown(
        '<div class="lab-section">'
        f"<h2>{escape(title)}</h2>"
        f'<p class="section-copy">{escape(description)}</p>'
        "</div>",
        unsafe_allow_html=True,
    )


def threshold_band_html(
    t_ready: float,
    t_caution: float,
    t_early: float,
    pack_label: str,
) -> str:
    """Return the threshold band markup for the scoring section.

    The active band is highlighted based on ``pack_label``.
    """
    thresholds = [
        (
            "Decision-ready",
            f"{int(t_ready)}-100",
            "Owner, SQL and tests are present.",
        ),
        (
            "Usable with caution",
            f"{int(t_caution)}-{int(t_ready - 1)}",
            "One of owner, SQL or tests is missing, or several smaller gaps add up.",
        ),
        (
            "Early/fragile",
            f"{int(t_early)}-{int(t_caution - 1)}",
            "Two of owner, SQL and tests are missing.",
        ),
        (
            "Not safe for decisions",
            f"0-{int(t_early - 1)}",
            "Owner, SQL and tests are all missing.",
        ),
    ]

    parts = ['<div class="mmf-threshold-band">']
    for label, range_label, description in thresholds:
        active_class = " is-active" if label == pack_label else ""
        parts.append(
            f'<div class="mmf-threshold{active_class}">'
            f"<strong>{escape(label)}</strong>"
            f"<span>{escape(range_label)}</span>{escape(description)}"
            + ("<em>This pack is here.</em>" if active_class else "")
            + "</div>"
        )
    parts.append("</div>")
    return "".join(parts)


def heatmap_table_html(
    column_headers: List[str],
    rows: List[Tuple[str, List[Tuple[str, str]]]],
) -> str:
    """Return an HTML heatmap table.

    ``column_headers`` are the column labels (e.g. vertical names). Each row is
    ``(row_label, cells)`` where each cell is ``(text, tone)`` and ``tone`` is one
    of ``good`` | ``watch`` | ``alarm`` | ``risk`` | ``none``, drawn as plain text,
    an outline, a thick outline, a solid ink block and grey text.
    Verticals are columns and dimensions are rows, so the table reads top to
    bottom and stays narrow.
    """
    valid_tones = {"good", "watch", "alarm", "risk", "none"}
    head = "".join(f"<th>{escape(str(h))}</th>" for h in column_headers)
    thead = f'<thead><tr><th class="mmf-hm-corner"></th>{head}</tr></thead>'

    body_rows: List[str] = []
    for label, cells in rows:
        tds = []
        for text, tone in cells:
            cls = tone if tone in valid_tones else "none"
            tds.append(
                f'<td class="mmf-hm-{cls}"><span class="mmf-tag mmf-tag-{cls}">'
                f"{escape(str(text))}</span></td>"
            )
        body_rows.append(f"<tr><th>{escape(str(label))}</th>{''.join(tds)}</tr>")
    tbody = f"<tbody>{''.join(body_rows)}</tbody>"

    return (
        f'<p class="mmf-heatmap-hint">Scroll sideways for all {len(column_headers)}.</p>'
        '<div class="mmf-heatmap-wrap">'
        f'<table class="mmf-heatmap">{thead}{tbody}</table>'
        "</div>"
    )


def data_table_html(rows: List[Dict[str, Any]]) -> str:
    """Return a ruled HTML table matching the app design.

    ``rows`` is a list of dicts; the first row's keys become the column headers
    (in order). A cell value may be a plain value, or a ``(text, tone)`` tuple to
    render a status tag, where ``tone`` is one of
    ``good`` | ``watch`` | ``alarm`` | ``risk`` | ``accent`` | ``none``.

    Each cell carries its column name, which a phone shows above the value.
    """
    if not rows:
        return (
            '<div class="mmf-table-wrap"><table class="mmf-table">'
            "<tbody><tr><td>No rows.</td></tr></tbody></table></div>"
        )

    valid_tones = {"good", "watch", "alarm", "risk", "accent", "none"}
    headers = list(rows[0].keys())
    head = "".join(f"<th>{escape(str(h))}</th>" for h in headers)
    thead = f"<thead><tr>{head}</tr></thead>"

    body_rows: List[str] = []
    for row in rows:
        cells = []
        for header in headers:
            value = row.get(header, "")
            label = f'data-label="{escape(str(header))}"'
            if isinstance(value, tuple) and len(value) == 2:
                text, tone = value
                cls = tone if tone in valid_tones else "none"
                cells.append(
                    f'<td {label}><span class="mmf-tag mmf-tag-{cls}">'
                    f"{escape(str(text))}</span></td>"
                )
            else:
                text = str(value)
                kind = ""
                if isinstance(value, (int, float)):
                    kind = ' class="mmf-num"'
                elif len(text) > _WIDE_CELL:
                    kind = ' class="mmf-wide"'
                cells.append(f"<td {label}{kind}>{escape(text)}</td>")
        body_rows.append(f"<tr>{''.join(cells)}</tr>")
    tbody = f"<tbody>{''.join(body_rows)}</tbody>"

    return (
        '<div class="mmf-table-wrap">'
        f'<table class="mmf-table">{thead}{tbody}</table>'
        "</div>"
    )


def render_footer(footer_text: str) -> None:
    """Render the page footer note."""
    st.markdown(
        f'<p class="mmf-footer">{escape(footer_text)}</p>', unsafe_allow_html=True
    )
