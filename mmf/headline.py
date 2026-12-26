"""The verdict at the top of the page, for each view of the app.

Pure functions: they turn finished scores into a headline, the reason behind it
and the figures beside it. They make no Streamlit calls. The one score they run
is on an in-memory copy of a pack, to check the advice before it is given.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .components import issue_counts
from .config import ScoringConfig
from .cross_vertical import CrossVerticalView
from .decision_map import DecisionView
from .scoring import ScoreResult, counted_metrics
from .vertical_scoring import NO_RHYTHM, VerticalScore, score_vertical

# The longest reason that is marked whole. Anything longer marks only its lead-in.
_LONGEST_MARK = 60


@dataclass
class Figure:
    """One ruled figure beside the verdict."""

    label: str
    value: str
    meta: str


@dataclass
class Verdict:
    """What the page says first.

    ``mark`` is the part of ``statement`` that decides the verdict, copied word
    for word, or ``None`` when nothing is left to fix.
    """

    headline: str
    statement: str
    mark: Optional[str] = None
    settings: List[str] = field(default_factory=list)
    figures: List[Figure] = field(default_factory=list)


def vertical_verdict(
    name: str,
    schema_version: str,
    score: VerticalScore,
    decisions: Sequence[DecisionView],
    metrics: ScoreResult,
    issues: List[Any],
    config: ScoringConfig,
    pack: Mapping[str, Any],
) -> Verdict:
    """Say how many recurring decisions a v2 pack can back, and what to fix first."""
    ready, total = score.decisions_ready, score.decisions_total
    headline = f"{ready} of {total} decisions ready"
    if total == 0:
        headline = "No decisions to check"
        lead = (
            f"{name} names no recurring decision, so there is nothing for its "
            "metrics to back."
        )
        action, mark = "", "no recurring decision"
    elif ready == total:
        lead = f"Every recurring decision in {name} is backed by ready metrics."
        action, mark = _first_fix(score)
    else:
        lead = (
            f"No recurring decision in {name} is backed well enough yet."
            if ready == 0
            else f"{total - ready} of the recurring decisions in {name} "
            f"{'is' if total - ready == 1 else 'are'} not backed well enough yet."
        )
        action, mark = closest_to_ready(pack, score, config) or _first_blocker(
            score, decisions
        )

    ready_metrics = sum(
        config.get_threshold_label(m.score) == "Decision-ready"
        for m in metrics.metric_scores
    )
    return Verdict(
        headline=headline,
        statement=f"{lead} {action}".strip(),
        mark=mark or None,
        settings=[name, f"Schema {schema_version}"],
        figures=[
            Figure("Readiness", score.overall_band, f"{score.areas_assessed}."),
            Figure(
                "Metrics ready",
                f"{ready_metrics} of {len(metrics.metric_scores)}",
                "Owner, SQL and tests are in place.",
            ),
            Figure(
                "Measurement debt",
                str(len(score.debt)),
                "Gaps found in the pack, plus any written in by hand.",
            ),
            _validation_figure(issues),
        ],
    )


def pack_verdict(
    pack_meta: Mapping[str, Any],
    result: ScoreResult,
    issues: List[Any],
    config: ScoringConfig,
) -> Verdict:
    """Say whether a v1 metric pack is safe to decide on, and what to fix first."""
    settings = [
        str(pack_meta.get("name") or "Untitled Metric Pack"),
        f"Version {pack_meta.get('version') or 'not set'}",
        f"Schema {pack_meta.get('schema_version') or '1.0'}",
    ]
    if not result.metric_scores:
        return Verdict(
            headline="No metrics to review",
            statement="This pack defines no metrics. Add at least one to get a score.",
            mark="no metrics",
            settings=settings,
            figures=[_validation_figure(issues)],
        )

    counted = counted_metrics(result.metric_scores)
    weakest = min(counted, key=lambda m: m.score)
    count = len(counted)
    kind = "metric" if count == len(result.metric_scores) else "active metric"
    if count == 1:
        lead = f"Its one {kind}, {weakest.name}, scores {int(weakest.score)}."
    else:
        lead = (
            f"The weakest of {count} {kind}s, {weakest.name}, scores "
            f"{int(weakest.score)} and pulls the pack toward it."
        )
    action, mark = _first_metric_action(result)
    return Verdict(
        headline=config.get_threshold_label(result.pack_score),
        statement=f"{lead} {action}".strip(),
        mark=mark or None,
        settings=settings,
        figures=[
            Figure(
                "Pack score",
                f"{result.pack_score:.2f}",
                "The average, pulled toward the weakest metric.",
            ),
            Figure("Weakest metric", str(int(weakest.score)), weakest.name),
            Figure(
                "Average metric",
                f"{result.avg_metric_score:.2f}",
                "Before the weakest metric pulls it down.",
            ),
            _validation_figure(issues),
        ],
    )


def comparison_verdict(view: CrossVerticalView) -> Verdict:
    """Say how many decisions are ready across verticals, and the gap they share."""
    count = len(view.summaries)
    ready = sum(s.decisions_ready for s in view.summaries)
    total = sum(s.decisions_total for s in view.summaries)
    statement, mark = f"No area is weak or partial in any of {count} verticals.", None
    if view.shared_gaps:
        gap = view.shared_gaps[0]
        mark = gap.dimension
        if gap.weak:
            where = f"weak in {gap.weak} of {count} verticals"
            named = f": {_listed(gap.verticals_weak)}"
        else:
            where, named = f"partial in {gap.partial} of {count} verticals", ""
        statement = f"Start with {mark}. It is {where}{named}."
    return Verdict(
        headline=(
            f"{ready} of {total} decisions ready" if total else "No decisions to check"
        ),
        statement=statement,
        mark=mark,
        settings=[f"{count} verticals compared"],
        figures=[
            Figure(
                "Verticals decision-ready",
                f"{sum(s.overall_band == 'Decision-ready' for s in view.summaries)}"
                f" of {count}",
                "The overall band of each vertical.",
            ),
            Figure(
                "Areas with a gap",
                f"{len(view.shared_gaps)} of {len(view.dimension_names)}",
                "Weak or partial in at least one vertical.",
            ),
        ],
    )


def _first_fix(score: VerticalScore) -> Tuple[str, str]:
    """Return the top fix in the debt list as a sentence, and the part to mark."""
    fix = next((d.recommended_fix for d in score.debt if d.recommended_fix), "")
    return _marked("Fix first", fix) if fix else ("", "")


def closest_to_ready(
    pack: Mapping[str, Any],
    score: VerticalScore,
    config: Optional[ScoringConfig] = None,
) -> Optional[Tuple[str, str]]:
    """Name a decision whose only gap is the review rhythm, and what closing it gives."""
    decision = next(
        (d for d in score.decision_readiness if d.gaps == [NO_RHYTHM]), None
    )
    if decision is None:
        return None
    model = {**pack["operating_model"], "review_cadence": "set"}
    reviewed = score_vertical({**pack, "operating_model": model}, config)
    ready, total = reviewed.decisions_ready, reviewed.decisions_total
    question = decision.question or decision.id
    stop = "" if question.endswith(("?", ".", "!")) else "."
    mark = "a regular review"
    return (
        f"Closest to ready: '{question}'{stop} It only lacks {mark}. "
        f"Set one and {ready} of {total} {'is' if ready == 1 else 'are'} ready."
    ), mark


def _first_blocker(
    score: VerticalScore, decisions: Sequence[DecisionView]
) -> Tuple[str, str]:
    """Return what keeps a decision from being ready.

    The top fix leads only when it unblocks a decision. Otherwise the decision's
    own first reason does, so an unrelated gap is never blamed for the verdict.
    """
    if score.debt and score.debt[0].blocking and score.debt[0].recommended_fix:
        return _marked("Fix first", score.debt[0].recommended_fix)
    open_decisions = [d for d in decisions if d.readiness != "Decision-ready"]
    open_decisions.sort(key=lambda d: d.readiness != "Not ready")
    reason = next((d.reasons[0] for d in open_decisions if d.reasons), "")
    return _marked("What holds it back", reason) if reason else ("", "")


def _first_metric_action(result: ScoreResult) -> Tuple[str, str]:
    """Name what keeps the weakest not-ready metric from being decision-ready."""
    metric = result.weakest_not_ready
    if metric is None:
        if all(m.status.lower() == "deprecated" for m in result.metric_scores):
            return "Every metric in this pack is deprecated.", ""
        return "Every active metric has an owner, SQL and tests.", ""
    missing = [
        text
        for text, prefix in (
            ("an owner", "missing_accountable"),
            ("SQL", "missing_sql"),
            ("tests", "missing_tests"),
        )
        if any(gap.startswith(prefix) for gap in metric.gaps)
    ]
    if not missing:
        return f"Fix first: close the gaps in {metric.name}.", "Fix first"
    items = _listed(missing)
    return f"Fix first: give {metric.name} {items}.", items


def _marked(lead: str, text: str) -> Tuple[str, str]:
    """Return ``lead: text.`` and the part of it that takes the mark."""
    text = text.strip().rstrip(".")
    if text[1:2].islower():  # a plain word, not an acronym or an id
        text = text[0].lower() + text[1:]
    quoted = re.search(r"'[^']+'", text)
    if quoted:
        mark = quoted.group()
    else:
        mark = text if len(text) <= _LONGEST_MARK else lead
    return f"{lead}: {text}.", mark


def _listed(items: Sequence[str]) -> str:
    """Join names the way a sentence does: ``a, b and c``."""
    if len(items) < 2:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


def _validation_figure(issues: List[Any]) -> Figure:
    """Summarise validation as one word, with the counts under it."""
    counts: Dict[str, int] = issue_counts(issues)
    errors, warnings = counts["error"], counts["warning"]
    word = "Errors" if errors else "Warnings" if warnings else "Clean"
    detail = (
        f"{errors} error{'' if errors == 1 else 's'}, "
        f"{warnings} warning{'' if warnings == 1 else 's'}."
    )
    return Figure("Validation", word, detail)
