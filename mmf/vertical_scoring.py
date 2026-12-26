"""Layer 2: vertical measurement readiness scoring.

Decision-centric: readiness is built bottom-up from whether each key decision
is backed by trusted, owned, instrumented, guardrailed metrics, then rolled up
into eight ordinal dimension bands and an overall band. No rule reads a target
number of metrics (PRD principle P1). Role, orphan and ownership rules are
shares, so the number of metrics is their denominator.

See docs/V2_SCORING_METHODOLOGY.md for the full specification; this code is the
source of truth if the two disagree.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from .config import ScoringConfig, load_config
from .definitions import has_owner
from .measurement_debt import (
    DIAGNOSTIC_ROLES,
    DebtItem,
    build_debt,
    event_gaps,
    event_states,
    graph_linkage,
    is_risk_bearing,
    severity_rank,
)
from .normalise import normalise_pack
from .scoring import ScoreResult, score_pack

READY = "READY"
USABLE = "USABLE_WITH_CAUTION"
NOT_READY = "NOT_READY"

STRONG, PARTIAL, WEAK, NOT_ASSESSED = "Strong", "Partial", "Weak", "Not assessed"

NO_RHYTHM = "there is no clear review rhythm"

# Best -> worst.
BAND_ORDER = [
    "Decision-ready",
    "Usable with caution",
    "Fragile",
    "Not ready for recurring decisions",
]

# Per-dimension cap applied to the overall band when a dimension is Weak.
_DIMENSION_CAP = {
    "Decision coverage & linkage": "Fragile",
    "Metric definition quality": "Fragile",
    "Instrumentation readiness": "Fragile",
    "Portfolio role clarity": "Usable with caution",
    "Guardrail coverage": "Usable with caution",
    "Operating rhythm": "Usable with caution",
    "Ownership clarity": "Usable with caution",
    "Strategy / OKR linkage": "Usable with caution",
}


@dataclass
class DecisionReadiness:
    """Readiness of a single decision."""

    id: str
    question: str
    status: str  # READY | USABLE_WITH_CAUTION | NOT_READY
    reasons: List[str] = field(default_factory=list)
    gaps: List[str] = field(default_factory=list)  # reasons that set the status


@dataclass
class Dimension:
    """One scored dimension and the evidence behind its band."""

    name: str
    band: str  # Strong | Partial | Weak | Not assessed
    driver: str


@dataclass
class VerticalScore:
    """Full Layer-2 result for one vertical pack."""

    decisions_ready: int
    decisions_total: int
    overall_band: str
    decision_readiness: List[DecisionReadiness]
    dimensions: List[Dimension]
    debt: List[DebtItem]

    @property
    def areas_assessed(self) -> str:
        """How much of the pack the band rests on."""
        assessed = sum(1 for d in self.dimensions if d.band != NOT_ASSESSED)
        return f"{assessed} of {len(self.dimensions)} areas assessed"

    def dimension(self, name: str) -> Optional[Dimension]:
        """Return the named dimension, or None."""
        for d in self.dimensions:
            if d.name == name:
                return d
        return None


def _worse(a: str, b: str) -> str:
    """Return the worse (lower-ranked) of two overall bands."""
    return a if BAND_ORDER.index(a) >= BAND_ORDER.index(b) else b


def _fraction_band(readiness: Sequence[DecisionReadiness]) -> Optional[str]:
    total = len(readiness)
    if total == 0:
        return None
    ready = sum(1 for r in readiness if r.status == READY)
    blocked = sum(1 for r in readiness if r.status == NOT_READY)
    if ready == total:
        return "Decision-ready"
    if blocked == 0 or ready / total >= 0.5:
        return "Usable with caution"
    if blocked < total:
        return "Fragile"
    return "Not ready for recurring decisions"


def _decision_status(
    decision: Mapping[str, Any],
    scores: Mapping[str, float],
    gaps: Mapping[str, Sequence[Tuple[str, str]]],
    debt: Sequence[DebtItem],
    rhythm_weak: bool,
    ready_at: float,
    deprecated: Set[str],
    eventless: Set[str],
) -> DecisionReadiness:
    """Grade one decision. ``scores`` holds the capped score per metric id.

    A metric is trusted when its capped score is decision-ready. The caps in
    ``ScoringConfig`` already require an owner, SQL and tests for that.
    """
    required = decision.get("required_metrics") or []
    guardrails = decision.get("guardrails") or []
    others = [g for g in guardrails if g not in required]
    blockers: List[str] = []
    cautions: List[str] = []

    def untrusted(ids: Sequence[str]) -> str:
        return ", ".join(m for m in ids if m in scores and scores[m] < ready_at)

    def events(ids: Sequence[str], *states: str) -> str:
        return ", ".join(
            f"{event} (used by {m})"
            for m in ids
            for event, state in gaps.get(m, [])
            if state in states
        )

    if not required:
        blockers.append("No required metric is named.")
    missing_ref = [m for m in dict.fromkeys(required + guardrails) if m not in scores]
    if missing_ref:
        blockers.append(f"references undefined metric(s): {', '.join(missing_ref)}")
    if untrusted(required):
        blockers.append(f"required metric(s) not decision-ready: {untrusted(required)}")
    if events(required, "missing"):
        blockers.append(f"instrumentation is missing: {events(required, 'missing')}")

    incomplete = events(required, "partial", "undeclared")
    if incomplete:
        cautions.append(f"instrumentation is incomplete or has no entry: {incomplete}")
    # Leaving the events out must not score better than declaring a gap in them.
    silent = [m for m in dict.fromkeys(required + guardrails) if m in eventless]
    if silent:
        cautions.append(f"no instrumentation event is named for: {', '.join(silent)}")
    if untrusted(others):
        cautions.append(f"guardrail(s) not decision-ready: {untrusted(others)}")
    guarded = events(others, "missing", "partial", "undeclared")
    if guarded:
        cautions.append(f"guardrail instrumentation is not complete: {guarded}")
    retired = [m for m in dict.fromkeys(required + guardrails) if m in deprecated]
    if retired:
        cautions.append(f"uses deprecated metric(s): {', '.join(retired)}")
    if is_risk_bearing(decision) and not guardrails:
        cautions.append("risk-bearing decision has no guardrail")
    if rhythm_weak:
        cautions.append(NO_RHYTHM)

    status = NOT_READY if blockers else USABLE if cautions else READY

    did = decision.get("id", "")
    used = set(required) | set(guardrails)
    disclosed = [
        f"disclosed {item.severity} debt (does not change the status): {item.id}"
        for item in debt
        if item.source == "authored"
        and severity_rank(item.severity) <= 1
        and (did in item.affected_decisions or used & set(item.affected_metrics))
    ]

    return DecisionReadiness(
        id=did,
        question=decision.get("question", ""),
        status=status,
        reasons=blockers + cautions + disclosed,
        gaps=blockers + cautions,
    )


def _operating_rhythm_band(pack: Mapping[str, Any]) -> Dimension:
    om = pack.get("operating_model")
    if not isinstance(om, dict):
        return Dimension(
            "Operating rhythm", NOT_ASSESSED, "No operating_model provided."
        )
    has_cadence = bool(om.get("review_cadence"))
    has_evidence = om.get("decision_log_exists") is True or bool(
        om.get("last_reviewed")
    )
    if has_cadence and has_evidence:
        band, driver = (
            STRONG,
            "Review cadence plus a decision log or a recorded review date.",
        )
    elif has_cadence:
        band, driver = (
            PARTIAL,
            "A review cadence exists but there is little evidence it runs.",
        )
    else:
        band, driver = WEAK, "No review cadence is set."
    return Dimension("Operating rhythm", band, driver)


def score_vertical(
    pack: Mapping[str, Any],
    config: Optional[ScoringConfig] = None,
) -> VerticalScore:
    """Compute Layer-2 vertical readiness for a v2 pack."""
    pack = normalise_pack(pack)[0]
    if config is None:
        config = load_config()
    ready_at = config.thresholds["decision_ready"]

    l1 = score_pack(pack, config)
    # A duplicated id is read as its worst copy.
    scores: Dict[str, float] = {}
    for metric, ms in zip(pack.get("metrics") or [], l1.metric_scores):
        mid = metric.get("id", "")
        scores[mid] = min(ms.score, scores.get(mid, ms.score))

    debt = build_debt(pack)
    rhythm = _operating_rhythm_band(pack)
    gaps = event_gaps(pack)

    deprecated = {
        m.get("id", "")
        for m in pack.get("metrics") or []
        if (m.get("status") or "").lower() == "deprecated"
    }

    eventless = {m.get("id", "") for m in pack["metrics"] if not m.get("depends_on")}
    readiness = [
        _decision_status(
            d, scores, gaps, debt, rhythm.band == WEAK, ready_at, deprecated, eventless
        )
        for d in pack.get("decisions") or []
    ]

    dimensions = _score_dimensions(pack, l1, readiness, rhythm, config)

    return VerticalScore(
        decisions_ready=sum(1 for r in readiness if r.status == READY),
        decisions_total=len(readiness),
        overall_band=_overall_band(readiness, dimensions, l1.weakest_not_ready is None),
        decision_readiness=readiness,
        dimensions=dimensions,
        debt=debt,
    )


def _score_dimensions(
    pack: Mapping[str, Any],
    l1: ScoreResult,
    readiness: List[DecisionReadiness],
    rhythm: Dimension,
    config: ScoringConfig,
) -> List[Dimension]:
    metrics = pack.get("metrics") or []
    decisions = pack.get("decisions") or []
    metric_ids = {m.get("id") for m in metrics}
    linkage = graph_linkage(pack)
    dims: List[Dimension] = []

    # 1. Decision coverage & linkage
    if not decisions:
        dims.append(
            Dimension(
                "Decision coverage & linkage", NOT_ASSESSED, "No decisions defined."
            )
        )
    else:
        any_missing = any(
            mid not in metric_ids
            for d in decisions
            for mid in (d.get("required_metrics") or []) + (d.get("guardrails") or [])
        )
        ready = sum(1 for r in readiness if r.status == READY)
        blocked = sum(1 for r in readiness if r.status == NOT_READY)
        r = ready / len(decisions)
        count = f"{ready}/{len(decisions)} decisions are decision-ready."
        if any_missing:
            band, driver = WEAK, "A decision references an undefined metric."
        elif r >= 0.8:
            band, driver = STRONG, count
        elif r >= 0.5 or blocked == 0:
            band, driver = PARTIAL, count
        else:
            band, driver = WEAK, f"Only {count}"
        dims.append(Dimension("Decision coverage & linkage", band, driver))

    # 2. Metric definition quality (rollup of Layer 1)
    ps = l1.pack_score
    if ps >= config.thresholds["decision_ready"]:
        band = STRONG
    elif ps >= config.thresholds["usable_with_caution"]:
        band = PARTIAL
    else:
        band = WEAK
    driver = f"Layer-1 pack score {ps:.0f}."
    if l1.weakest_not_ready:
        driver += f" {l1.weakest_not_ready.name} is not decision-ready."
    dims.append(Dimension("Metric definition quality", band, driver))

    # 3. Portfolio role clarity
    if metrics and not any(m.get("role") for m in metrics):
        dims.append(
            Dimension(
                "Portfolio role clarity", NOT_ASSESSED, "No roles set on any metric."
            )
        )
    elif not metrics:
        dims.append(Dimension("Portfolio role clarity", NOT_ASSESSED, "No metrics."))
    else:
        with_role = [m for m in metrics if m.get("role")]
        orphans = [
            m.get("id", "")
            for m in metrics
            if (m.get("role") or "") not in DIAGNOSTIC_ROLES
            and not linkage.get(m.get("id", ""), {}).get("decision")
            and not linkage.get(m.get("id", ""), {}).get("okr")
        ]
        has_primary = any((m.get("role") or "") == "primary_metric" for m in metrics)
        role_frac = len(with_role) / len(metrics)
        orphan_frac = len(orphans) / len(metrics)
        if role_frac == 1.0 and not orphans and has_primary:
            band, driver = (
                STRONG,
                "Every metric has a role; none are orphaned; a primary is identifiable.",
            )
        elif role_frac >= 0.8 and orphan_frac <= 0.2:
            band, driver = PARTIAL, "Most metrics have clear roles and links."
        else:
            unrole = [m.get("id") for m in metrics if not m.get("role")]
            bits = []
            if unrole:
                bits.append(f"{len(unrole)} metric(s) have no role")
            if orphans:
                bits.append(
                    f"{len(orphans)} metric(s) are not linked to a decision or OKR"
                )
            band, driver = WEAK, "; ".join(bits) + "."
        dims.append(Dimension("Portfolio role clarity", band, driver))

    # 4. Guardrail coverage
    risk = [d for d in decisions if is_risk_bearing(d)]
    if not risk:
        dims.append(
            Dimension("Guardrail coverage", NOT_ASSESSED, "No risk-bearing decisions.")
        )
    else:
        covered = sum(1 for d in risk if d.get("guardrails"))
        frac = covered / len(risk)
        if frac == 1.0:
            band, driver = STRONG, "All risk-bearing decisions have a guardrail."
        elif frac >= 0.5:
            band, driver = (
                PARTIAL,
                f"{covered}/{len(risk)} risk-bearing decisions have a guardrail.",
            )
        else:
            band, driver = (
                WEAK,
                f"Only {covered}/{len(risk)} risk-bearing decisions have a guardrail.",
            )
        dims.append(Dimension("Guardrail coverage", band, driver))

    # 5. Instrumentation readiness
    declared = event_states(pack)
    gap_states = {state for found in event_gaps(pack).values() for _, state in found}
    if not declared and not gap_states:
        dims.append(
            Dimension(
                "Instrumentation readiness",
                NOT_ASSESSED,
                "No instrumentation declared.",
            )
        )
    else:
        named = {eid for m in metrics for eid in m.get("depends_on") or []}
        states = {declared[eid] for eid in named if eid in declared} | gap_states
        used = {
            mid
            for d in decisions
            for mid in (d.get("required_metrics") or []) + (d.get("guardrails") or [])
        }
        if any(m.get("id") in used and not m.get("depends_on") for m in metrics):
            states.add("undeclared")
        if "missing" in states:
            band, driver = WEAK, "Instrumentation is missing."
        elif states - {"complete"}:
            band, driver = (
                PARTIAL,
                "Some instrumentation is incomplete or has no entry.",
            )
        elif states:
            band, driver = STRONG, "Instrumentation the metrics use is complete."
        else:
            band, driver = NOT_ASSESSED, "No metric names an instrumentation event."
        dims.append(Dimension("Instrumentation readiness", band, driver))

    # 6. Ownership clarity
    owned_metrics = sum(1 for m in metrics if has_owner(m))
    owned_decisions = sum(1 for d in decisions if (d.get("owner") or "").strip())
    denom = len(metrics) + len(decisions)
    if denom == 0:
        dims.append(Dimension("Ownership clarity", NOT_ASSESSED, "Nothing to own yet."))
    else:
        frac = (owned_metrics + owned_decisions) / denom
        if frac == 1.0:
            band, driver = STRONG, "Every metric and decision has an owner."
        elif frac >= 0.8:
            band, driver = PARTIAL, "Most metrics and decisions have owners."
        else:
            band, driver = WEAK, "Several metrics or decisions have no owner."
        dims.append(Dimension("Ownership clarity", band, driver))

    # 7. Operating rhythm (computed earlier)
    dims.append(rhythm)

    # 8. Strategy / OKR linkage
    okrs = pack.get("okrs") or []
    prim_supp = [
        m
        for m in metrics
        if (m.get("role") or "") in {"primary_metric", "supporting_metric"}
    ]
    krs = [kr for o in okrs for kr in (o.get("key_results") or [])]
    linked = [m for m in prim_supp if linkage.get(m.get("id", ""), {}).get("okr")]
    resolved = [
        kr
        for kr in krs
        if any(mid in metric_ids for mid in (kr.get("linked_metrics") or []))
    ]
    # A side with nothing on it gives no evidence, so it cannot count as linked.
    sides = [
        len(found) / len(of)
        for found, of in ((linked, prim_supp), (resolved, krs))
        if of
    ]
    if not okrs:
        band, driver = NOT_ASSESSED, "No OKRs defined."
    elif not sides:
        band, driver = NOT_ASSESSED, "No outcome metrics or key results to connect."
    elif len(sides) == 2 and min(sides) >= 0.8:
        band, driver = STRONG, "Outcome metrics and key results are well connected."
    elif max(sides) >= 0.5:
        band, driver = PARTIAL, "Strategy linkage is partial."
    else:
        band, driver = WEAK, "Few outcome metrics or key results connect to each other."
    dims.append(Dimension("Strategy / OKR linkage", band, driver))

    return dims


def _overall_band(
    readiness: Sequence[DecisionReadiness],
    dimensions: List[Dimension],
    all_metrics_ready: bool,
) -> str:
    band = _fraction_band(readiness)
    if band is None:
        return "Not assessed (no decisions defined)"
    for dim in dimensions:
        if dim.band == WEAK and dim.name in _DIMENSION_CAP:
            band = _worse(band, _DIMENSION_CAP[dim.name])
    if not all_metrics_ready:
        band = _worse(band, "Usable with caution")
    return band
