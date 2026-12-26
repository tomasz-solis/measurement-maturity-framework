"""Scoring logic for metric packs."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional

from .config import ScoringConfig, load_config
from .definitions import has_owner, has_sql, has_tests
from .normalise import normalise_pack

logger = logging.getLogger(__name__)


@dataclass
class MetricScore:
    """Score details for a single metric."""

    metric_id: str
    name: str
    tier: Optional[str]
    status: str
    score: float
    why: str
    gaps: List[str]
    uncapped_score: float


@dataclass
class ScoreResult:
    """Aggregate scoring output for a metric pack."""

    pack_score: float
    avg_metric_score: float
    min_metric_score: float
    metric_scores: List[MetricScore]
    uncapped_score: float
    weakest_not_ready: Optional[MetricScore] = None


def score_pack(
    pack: Mapping[str, Any],
    config: Optional[ScoringConfig] = None,
) -> ScoreResult:
    """Score a metric pack and return both pack-level and metric-level results.

    ``score`` and ``pack_score`` carry the caps for a missing owner, SQL or
    tests. ``uncapped_score`` is the plain sum of deductions, which the weight
    studies in ``analysis/`` use.

    Parameters
    ----------
    pack
        The metric pack to score.
    config
        Optional scoring configuration. Defaults to ``load_config()``.
        Pass an explicit config when running robustness analyses or
        calibration studies that need to vary deductions independently.
    """
    metrics = normalise_pack(pack)[0].get("metrics", [])
    logger.debug("Scoring pack with %d metric(s)", len(metrics))

    if config is None:
        config = load_config()
    metric_scores = [_score_metric(metric, config) for metric in metrics]
    counted = counted_metrics(metric_scores)
    scores = [m.score for m in counted]
    pack_score = _blend(scores, config)

    # A pack is decision-ready only if every active metric is.
    ready_at = config.thresholds["decision_ready"]
    not_ready = [
        m
        for m in metric_scores
        if m.status.lower() != "deprecated" and m.score < ready_at
    ]
    if not_ready:
        pack_score = min(pack_score, config.cap_for_missing(1))

    return ScoreResult(
        pack_score=round(pack_score, 2),
        avg_metric_score=round(sum(scores) / len(scores), 2) if scores else 0.0,
        min_metric_score=round(min(scores, default=0.0), 2),
        metric_scores=metric_scores,
        uncapped_score=round(_blend([m.uncapped_score for m in counted], config), 2),
        weakest_not_ready=min(not_ready, key=lambda m: m.score, default=None),
    )


def counted_metrics(metric_scores: List[MetricScore]) -> List[MetricScore]:
    """The metrics the pack score is read from.

    Deprecated metrics are left out while any other metric exists.
    """
    active = [m for m in metric_scores if m.status.lower() != "deprecated"]
    return active or metric_scores


def _blend(scores: List[float], config: ScoringConfig) -> float:
    """Average of the metric scores, pulled toward the weakest one."""
    if not scores:
        return 0.0
    average = sum(scores) / len(scores)
    weight = config.pack_floor_weight
    return (1 - weight) * average + weight * min(scores)


def _score_metric(metric: Dict[str, Any], config: ScoringConfig) -> MetricScore:
    """Score a single metric definition."""

    base = float(config.base_score)
    gaps: List[str] = []

    tier = metric.get("tier") or None
    status = metric.get("status") or "active"

    deductions = config.deductions

    # Tier stability - V0 proxies carry instability risk on top of any other gaps
    if (tier or "").upper() == "V0":
        base -= deductions["v0_tier"]
        gaps.append("tier_v0")
    elif not tier:
        base -= deductions.get("missing_tier", 0)
        gaps.append("missing_tier")

    # Ownership - no accountable team means slower debugging and weaker follow-up
    owned = has_owner(metric)
    if not owned:
        base -= deductions["missing_accountable"]
        gaps.append("missing_accountable")

    # SQL - without query logic the metric can't be reproduced or inspected.
    # When the metric declares implementation_type, we refine the deduction:
    # spreadsheet/notebook/dashboard/other signal structural unreviewability
    # (larger deduction); v0_proxy signals the SQL is just not written yet
    # (smaller deduction). Without implementation_type, the default
    # missing_sql applies - this keeps older packs backward-compatible.
    queried = has_sql(metric)
    if not queried:
        impl_type = (metric.get("implementation_type") or "").strip().lower()
        if impl_type in {"spreadsheet", "notebook", "dashboard", "other"}:
            base -= deductions.get(
                "missing_sql_structural",
                deductions["missing_sql"],
            )
            gaps.append("missing_sql_structural")
        elif impl_type == "v0_proxy":
            base -= deductions.get(
                "missing_sql_temporary",
                deductions["missing_sql"],
            )
            gaps.append("missing_sql_temporary")
        else:
            base -= deductions["missing_sql"]
            gaps.append("missing_sql")

    # Tests - without basic checks, silent breakage goes undetected
    tested = has_tests(metric)
    if not tested:
        base -= deductions["missing_tests"]
        gaps.append("missing_tests")

    # Description - intent should be readable without opening the SQL
    if not metric.get("description"):
        base -= deductions.get("missing_description", 0)
        gaps.append("missing_description")

    # Grain - what one row of the output represents
    if not metric.get("grain"):
        base -= deductions.get("missing_grain", 0)
        gaps.append("missing_grain")

    # Unit - how to interpret the value (count, percent, currency, etc.)
    if not metric.get("unit"):
        base -= deductions.get("missing_unit", 0)
        gaps.append("missing_unit")

    if status.lower() == "deprecated":
        gaps.append("deprecated_status")  # reported, not deducted

    uncapped = max(0.0, min(100.0, base))
    missing_core = [owned, queried, tested].count(False)
    score = min(uncapped, config.cap_for_missing(missing_core))
    why = _build_why(score=score, gaps=gaps, label=config.get_threshold_label(score))
    if score < uncapped:
        why += f" Capped at {score:.0f} from {uncapped:.0f}."

    return MetricScore(
        metric_id=metric.get("id") or "unknown",
        name=metric.get("name") or "Unnamed metric",
        tier=tier,
        status=status,
        score=float(score),
        why=why,
        gaps=gaps,
        uncapped_score=float(uncapped),
    )


_WHY_LEAD = {
    "Decision-ready": "Good start, but ",
    "Usable with caution": "Review before relying on it: ",
    "Early/fragile": "Still a draft signal: ",
    "Not safe for decisions": "Not safe to decide on: ",
}


def _build_why(score: float, gaps: List[str], label: str) -> str:
    """Build a short human-readable explanation for a metric score."""

    if score >= 95 and not gaps:
        return "Well-defined and production-ready."

    # Safety gaps first (higher deduction), then completeness gaps
    critical_parts: List[str] = []
    if "deprecated_status" in gaps:
        critical_parts.append("it is deprecated")
    if "tier_v0" in gaps:
        critical_parts.append("it's a V0 proxy")
    if "missing_tier" in gaps:
        critical_parts.append("no tier is declared")
    if "missing_accountable" in gaps:
        critical_parts.append("no accountable team is listed")
    if "missing_sql_structural" in gaps:
        critical_parts.append(
            "the implementation is outside a query engine "
            "(spreadsheet, notebook, or dashboard)"
        )
    elif "missing_sql_temporary" in gaps:
        critical_parts.append("SQL is deferred while the proxy settles")
    elif "missing_sql" in gaps:
        critical_parts.append("no SQL is included yet")
    if "missing_tests" in gaps:
        critical_parts.append("no tests are defined")

    completeness_parts: List[str] = []
    if "missing_description" in gaps:
        completeness_parts.append("no description is set")
    if "missing_grain" in gaps:
        completeness_parts.append("grain is unspecified")
    if "missing_unit" in gaps:
        completeness_parts.append("unit is missing")

    all_parts = critical_parts + completeness_parts

    if not all_parts:
        return "Minor maturity gaps."

    # Short, readable, not judgemental
    return _WHY_LEAD[label] + ", ".join(all_parts) + "."
