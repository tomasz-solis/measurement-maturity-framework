"""Measurement debt for v2 vertical packs.

Most debt is *derived* from the pack's graph (PRD principle P2): orphaned
metrics, decisions that reference undefined metrics, missing guardrails,
incomplete instrumentation, and so on. Authored debt (the optional
``measurement_debt`` block) is merged in for problems the graph cannot see.

Items that leave a decision not ready are marked ``blocking`` and sort first.
Authored debt is listed and never changes a status or a band.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Set, Tuple

from .definitions import has_owner, has_sql, has_tests
from .normalise import UNREADABLE, normalise_pack

# Ordered worst -> best.
SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}

RISK_BEARING_TYPES = {
    "rollout",
    "launch",
    "ranking_change",
    "pricing_change",
    "default_change",
    "deprecation",
}

# Their use is declared by the role, so they are never counted as orphans.
DIAGNOSTIC_ROLES = {"diagnostic", "diagnostic_metric"}


@dataclass
class DebtItem:
    """A single measurement-debt entry, derived or authored."""

    id: str
    type: str
    severity: str
    description: str
    affected_metrics: List[str] = field(default_factory=list)
    affected_decisions: List[str] = field(default_factory=list)
    recommended_fix: str = ""
    source: str = "derived"  # derived | authored
    blocking: bool = False  # it leaves a decision not ready


def severity_rank(severity: str) -> int:
    """Return a sortable rank for a severity (lower = more severe)."""
    return SEVERITY_ORDER.get((severity or "").lower(), 99)


def is_risk_bearing(decision: Mapping[str, Any]) -> bool:
    """True for decision types that need a guardrail, or cannot be read."""
    kind = (decision.get("decision_type") or "").lower()
    return kind in RISK_BEARING_TYPES or kind == UNREADABLE


def event_state(status: Any) -> str:
    """``complete``, ``missing``, or ``partial`` for anything else."""
    text = str(status or "").strip().lower()
    return text if text in {"complete", "missing"} else "partial"


def event_states(pack: Mapping[str, Any]) -> Dict[str, str]:
    """State of each declared instrumentation event; the worst copy wins."""
    worst = {"complete": 0, "partial": 1, "missing": 2}
    states: Dict[str, str] = {}
    for event in pack.get("instrumentation") or []:
        eid = event.get("id")
        if not eid:
            continue
        state = event_state(event.get("status"))
        if worst[state] >= worst[states.get(eid, "complete")]:
            states[eid] = state
    return states


def event_gaps(pack: Mapping[str, Any]) -> Dict[str, List[Tuple[str, str]]]:
    """Per metric id, the events it depends on that are not complete.

    Each gap is ``(event_id, state)``. The state is ``missing``, ``partial`` or
    ``undeclared`` (no instrumentation entry). Expects a normalised pack.
    """
    states = event_states(pack)
    gaps: Dict[str, List[Tuple[str, str]]] = {}
    for metric in pack.get("metrics") or []:
        for eid in metric.get("depends_on") or []:
            state = states.get(eid, "undeclared")
            if state != "complete":
                gaps.setdefault(metric.get("id", ""), []).append((eid, state))
    return gaps


def graph_linkage(pack: Mapping[str, Any]) -> Dict[str, Dict[str, bool]]:
    """Return, per metric id, whether it is linked to a decision and/or an OKR.

    A metric counts as decision-linked if it appears in any decision's
    ``required_metrics``/``guardrails`` or names a resolvable decision in its
    own ``linked_decisions``. OKR-linked is the same check across ``okrs`` and
    the metric's ``linked_okrs``. An id that resolves to nothing is not a link.
    """
    pack = normalise_pack(pack)[0]
    decisions = pack.get("decisions") or []
    decision_ids = {d.get("id") for d in decisions if d.get("id")}
    referenced: Set[str] = set()
    for d in decisions:
        referenced.update(_refs_of(d))

    okrs = pack.get("okrs") or []
    okr_ids = {o.get("id") for o in okrs if o.get("id")}
    okr_metric_ids: Set[str] = set()
    for okr in okrs:
        for kr in okr.get("key_results") or []:
            okr_metric_ids.update(kr.get("linked_metrics") or [])

    linkage: Dict[str, Dict[str, bool]] = {}
    for m in pack.get("metrics") or []:
        mid = m.get("id", "")
        linkage[mid] = {
            "decision": mid in referenced
            or any(d in decision_ids for d in (m.get("linked_decisions") or [])),
            "okr": mid in okr_metric_ids
            or any(o in okr_ids for o in (m.get("linked_okrs") or [])),
        }
    return linkage


def _refs_of(decision: Mapping[str, Any]) -> List[str]:
    """Required metrics then guardrails, each id once."""
    both = (decision.get("required_metrics") or []) + (decision.get("guardrails") or [])
    return list(dict.fromkeys(both))


def derive_debt(pack: Mapping[str, Any]) -> List[DebtItem]:
    """Derive debt items from the pack graph (no authored input read here)."""
    pack = normalise_pack(pack)[0]
    items: List[DebtItem] = []
    metrics = pack.get("metrics") or []
    decisions = pack.get("decisions") or []
    metric_ids = {m.get("id", "") for m in metrics}
    required = {mid for d in decisions for mid in (d.get("required_metrics") or [])}
    linkage = graph_linkage(pack)

    # --- Metric-level derived debt ---
    for m in metrics:
        mid = m.get("id", "")
        link = linkage.get(mid, {"decision": False, "okr": False})
        diagnostic = (m.get("role") or "") in DIAGNOSTIC_ROLES
        if diagnostic:
            pass  # its use is declared, so there is nothing to assign
        elif not link["decision"] and not link["okr"]:
            items.append(
                DebtItem(
                    id=f"orphan_{mid}",
                    type="decision_linkage",
                    severity="medium",
                    description=f"Metric '{mid}' is not linked to any decision or OKR.",
                    affected_metrics=[mid],
                    recommended_fix=(
                        f"Map '{mid}' to a decision or an OKR, "
                        "or set its role to diagnostic."
                    ),
                )
            )
        elif link["okr"] and not link["decision"]:
            items.append(
                DebtItem(
                    id=f"okr_only_{mid}",
                    type="decision_linkage",
                    severity="low",
                    description=f"Metric '{mid}' is linked to an OKR but to no recurring decision.",
                    affected_metrics=[mid],
                    recommended_fix=f"Map '{mid}' to a recurring decision or mark it diagnostic.",
                )
            )

        blocks = mid in required
        gates = (
            (
                has_sql(m),
                "missing_sql",
                "definition",
                "medium",
                f"Metric '{mid}' has no source-controlled SQL definition.",
                f"Add query logic for '{mid}' so it can be reproduced and reviewed.",
            ),
            (
                has_tests(m),
                "missing_tests",
                "testing",
                "low",
                f"Metric '{mid}' has no tests.",
                f"Add basic checks (not_null, range) to '{mid}'.",
            ),
            (
                has_owner(m),
                "missing_owner",
                "ownership",
                "medium",
                f"Metric '{mid}' has no accountable or responsible owner.",
                f"Name an accountable team or role for '{mid}'.",
            ),
        )
        for present, prefix, kind, severity, description, fix in gates:
            if not present:
                items.append(
                    DebtItem(
                        id=f"{prefix}_{mid}",
                        type=kind,
                        severity="high" if blocks else severity,
                        description=description,
                        affected_metrics=[mid],
                        recommended_fix=fix,
                        blocking=blocks,
                    )
                )

    # --- Decision-level derived debt ---
    for d in decisions:
        did = d.get("id", "")
        if not d.get("required_metrics"):
            items.append(
                DebtItem(
                    id=f"no_required_metric_{did}",
                    type="decision_linkage",
                    severity="high",
                    description=f"Decision '{did}' names no required metric.",
                    affected_decisions=[did],
                    recommended_fix=f"Name the metric that decision '{did}' rests on.",
                    blocking=True,
                )
            )
        for mid in _refs_of(d):
            if mid not in metric_ids:
                items.append(
                    DebtItem(
                        id=f"missing_metric_{did}_{mid}",
                        type="decision_linkage",
                        severity="high",
                        description=(
                            f"Decision '{did}' references metric '{mid}', "
                            "which is not defined in the pack."
                        ),
                        affected_decisions=[did],
                        recommended_fix=f"Define '{mid}' or remove it from decision '{did}'.",
                        blocking=True,
                    )
                )
        if is_risk_bearing(d) and not (d.get("guardrails") or []):
            items.append(
                DebtItem(
                    id=f"no_guardrail_{did}",
                    type="operating_rhythm",
                    severity="medium",
                    description=(
                        f"Risk-bearing decision '{did}' has no guardrail metric."
                    ),
                    affected_decisions=[did],
                    recommended_fix=f"Add a guardrail metric to decision '{did}'.",
                )
            )

    items += _instrumentation_debt(pack, decisions, required)
    items += _caution_debt(pack, decisions)

    # --- Strategy-linkage derived debt ---
    for okr in pack.get("okrs") or []:
        for kr in okr.get("key_results") or []:
            if not any(mid in metric_ids for mid in (kr.get("linked_metrics") or [])):
                kid = kr.get("id")
                items.append(
                    DebtItem(
                        id=f"okr_kr_{kid}",
                        type="strategy_linkage",
                        severity="low",
                        description=f"Key result '{kid}' has no resolvable metric.",
                        recommended_fix=f"Link key result '{kid}' to a defined metric.",
                    )
                )

    return items


def _caution_debt(
    pack: Mapping[str, Any], decisions: List[Dict[str, Any]]
) -> List[DebtItem]:
    """Gaps that hold a decision back from ready without blocking it."""
    items: List[DebtItem] = []
    model = pack.get("operating_model")
    if isinstance(model, dict) and not model.get("review_cadence"):
        items.append(
            DebtItem(
                id="no_review_rhythm",
                type="operating_rhythm",
                severity="medium",
                description="No review rhythm is set.",
                affected_decisions=[d.get("id", "") for d in decisions],
                recommended_fix="Set a regular review cadence.",
            )
        )

    metrics = pack.get("metrics") or []
    eventless = {m.get("id", "") for m in metrics if not m.get("depends_on")}
    deprecated = {
        m.get("id", "")
        for m in metrics
        if (m.get("status") or "").lower() == "deprecated"
    }
    for mid in sorted(eventless | deprecated):
        used_by = [d.get("id", "") for d in decisions if mid in _refs_of(d)]
        if not used_by:
            continue
        if mid in eventless:
            items.append(
                DebtItem(
                    id=f"no_event_{mid}",
                    type="instrumentation",
                    severity="medium",
                    description=f"Metric '{mid}' names no instrumentation event.",
                    affected_metrics=[mid],
                    affected_decisions=used_by,
                    recommended_fix=f"Name the events '{mid}' is built from in depends_on.",
                )
            )
        if mid in deprecated:
            items.append(
                DebtItem(
                    id=f"deprecated_{mid}",
                    type="definition",
                    severity="medium",
                    description=f"Metric '{mid}' is deprecated and still used by a decision.",
                    affected_metrics=[mid],
                    affected_decisions=used_by,
                    recommended_fix=f"Replace '{mid}' in the decisions that use it.",
                )
            )
    return items


def _instrumentation_debt(
    pack: Mapping[str, Any],
    decisions: List[Dict[str, Any]],
    required: Set[str],
) -> List[DebtItem]:
    """One item per event that is not complete, linked to what depends on it."""
    dependents: Dict[str, List[str]] = {}
    for metric in pack.get("metrics") or []:
        for eid in metric.get("depends_on") or []:
            dependents.setdefault(eid, []).append(metric.get("id", ""))

    states = event_states(pack)
    events = {eid: state for eid, state in states.items() if state != "complete"}
    events.update({eid: "undeclared" for eid in dependents if eid not in states})

    items: List[DebtItem] = []
    for eid, state in events.items():
        metrics = sorted(set(dependents.get(eid, [])))
        used_by = [
            d.get("id", "") for d in decisions if set(metrics) & set(_refs_of(d))
        ]
        named = ", ".join(f"'{m}'" for m in metrics) or "no metric"
        text = {
            "missing": f"Instrumentation '{eid}' is missing.",
            "partial": f"Instrumentation '{eid}' is not complete.",
            "undeclared": f"Instrumentation '{eid}' has no entry in the pack.",
        }[state]
        items.append(
            DebtItem(
                id=f"instrumentation_{eid}",
                type="instrumentation",
                severity="high" if state == "missing" else "medium",
                description=f"{text} Depended on by {named}.",
                affected_metrics=metrics,
                affected_decisions=used_by,
                recommended_fix=(
                    f"Complete instrumentation '{eid}' before relying on {named}."
                    if metrics
                    else f"Complete instrumentation '{eid}' or remove it."
                ),
                blocking=state == "missing" and bool(set(metrics) & required),
            )
        )
    return items


def _authored_debt(pack: Mapping[str, Any]) -> List[DebtItem]:
    return [
        DebtItem(
            id=entry.get("id") or "authored",
            type=entry.get("type") or "definition",
            severity=entry.get("severity") or "medium",
            description=entry.get("description") or "",
            affected_metrics=list(entry.get("affected_metrics") or []),
            affected_decisions=list(entry.get("affected_decisions") or []),
            recommended_fix=entry.get("recommended_fix") or "",
            source="authored",
        )
        for entry in pack.get("measurement_debt") or []
    ]


def build_debt(pack: Mapping[str, Any]) -> List[DebtItem]:
    """Return derived + authored debt: blockers, then by (severity, type, id).

    The sort is a total order, so the top-N is deterministic (PRD P6).
    """
    pack = normalise_pack(pack)[0]
    items = derive_debt(pack) + _authored_debt(pack)
    items.sort(key=lambda d: (not d.blocking, severity_rank(d.severity), d.type, d.id))
    return items
