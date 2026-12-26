"""Read a pack safely: keep what is usable and report what is not.

Every public entry point calls ``normalise_pack``, so hand-written YAML with a
wrong type cannot crash the review. One rule decides what happens to a bad
value: it must never score better than a correct pack would. A lone id where a
list belongs is kept as a list of one. An unreadable reference stays in place
and resolves to nothing. Anything else is ignored.
"""

from __future__ import annotations

import copy
import datetime as dt
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

Problem = Tuple[str, str]  # (location, message)

# Stands in for a decision type that cannot be read. Treated as risk-bearing.
UNREADABLE = "unreadable"

SQL_SHAPE = "`sql` must be a mapping with `value`, or `numerator` and `denominator`."


def normalise_pack(pack: Mapping[str, Any]) -> Tuple[Dict[str, Any], List[Problem]]:
    """Return a safe copy of ``pack`` and a list of type problems.

    The input is not changed. Running the result through again changes nothing.
    """
    if not isinstance(pack, dict):
        return {}, []
    out = copy.deepcopy(pack)
    problems: List[Problem] = []

    for key in ("pack", "vertical", "strategy"):
        _mapping(out, key, key, problems)
    for key in ("id", "name", "description", "owner", "lifecycle_stage"):
        _text(out.get("vertical"), key, "vertical", problems)

    # The validator reports a missing list and non-mapping entries itself.
    metrics = out.get("metrics")
    out["metrics"] = (
        [m for m in metrics if isinstance(m, dict)] if isinstance(metrics, list) else []
    )
    for index, metric in enumerate(out["metrics"]):
        _metric(metric, f"metrics[{index}]", problems)

    if "decisions" in out and out["decisions"] is None:
        problems.append(("decisions", "`decisions` is empty. It must be a list."))
    for index, decision in enumerate(
        _entries(out, "decisions", "decisions", problems, _placeholder_decision)
    ):
        _decision(decision, f"decisions[{index}]", problems)

    for index, event in enumerate(
        _entries(out, "instrumentation", "instrumentation", problems)
    ):
        where = f"instrumentation[{index}]"
        _text(event, "id", where, problems)
        _text(event, "description", where, problems)
        _strict_text(event, "status", where, problems, fallback="missing")

    for index, okr in enumerate(_entries(out, "okrs", "okrs", problems)):
        where = f"okrs[{index}]"
        for key in ("id", "objective", "owner"):
            _text(okr, key, where, problems)
        for n, result in enumerate(
            _entries(okr, "key_results", f"{where}.key_results", problems)
        ):
            inner = f"{where}.key_results[{n}]"
            _text(result, "id", inner, problems)
            _refs(result, "linked_metrics", inner, problems)

    strategy = out.get("strategy")
    if strategy:
        for key in ("company_goals", "vertical_outcomes"):
            for index, node in enumerate(
                _entries(strategy, key, f"strategy.{key}", problems)
            ):
                where = f"strategy.{key}[{index}]"
                _text(node, "id", where, problems)
                _text(node, "name", where, problems)
                _refs(node, "linked_company_goals", where, problems)

    _operating_model(out, problems)

    for index, item in enumerate(
        _entries(
            out,
            "measurement_debt",
            "measurement_debt",
            problems,
            lambda entry: {"description": str(entry)},
        )
    ):
        where = f"measurement_debt[{index}]"
        for key in ("id", "description", "recommended_fix"):
            _text(item, key, where, problems)
        _strict_text(item, "type", where, problems)
        _strict_text(item, "severity", where, problems)
        _refs(item, "affected_metrics", where, problems)
        _refs(item, "affected_decisions", where, problems)

    return out, problems


def _metric(metric: Dict[str, Any], where: str, problems: List[Problem]) -> None:
    for key in ("id", "name", "description", "grain", "unit"):
        _text(metric, key, where, problems)
    for key in ("tier", "status", "role", "accountable", "responsible"):
        _strict_text(metric, key, where, problems)
    # "other" carries the largest missing-SQL deduction, so it cannot help.
    _strict_text(metric, "implementation_type", where, problems, fallback="other")
    for key in ("depends_on", "linked_okrs", "linked_decisions"):
        _refs(metric, key, where, problems)

    # Bad sql and tests stay in place: definitions.py already counts them missing.
    sql = metric.get("sql")
    if sql is not None and not isinstance(sql, dict):
        problems.append((f"{where}.sql", SQL_SHAPE))
    elif isinstance(sql, dict):
        for key in ("value", "numerator", "denominator"):
            if sql.get(key) is not None and not isinstance(sql[key], str):
                problems.append((f"{where}.sql.{key}", f"`sql.{key}` must be text."))
    tests = metric.get("tests")
    if tests is not None and not isinstance(tests, list):
        problems.append((f"{where}.tests", "`tests` must be a list."))


def _decision(decision: Dict[str, Any], where: str, problems: List[Problem]) -> None:
    for key in ("id", "question", "cadence"):
        _text(decision, key, where, problems)
    _strict_text(decision, "owner", where, problems)
    _strict_text(decision, "decision_type", where, problems, fallback=UNREADABLE)
    _refs(decision, "required_metrics", where, problems)
    _refs(decision, "guardrails", where, problems)


def _operating_model(out: Dict[str, Any], problems: List[Problem]) -> None:
    value = out.get("operating_model")
    if value is None:
        return
    if not isinstance(value, dict):
        # An empty mapping reads as Weak. Dropping it would read as Not assessed.
        problems.append(("operating_model", "`operating_model` must be a mapping."))
        out["operating_model"] = {}
        return
    for key in ("review_cadence", "primary_forum"):
        _strict_text(value, key, "operating_model", problems)
    logged = value.get("decision_log_exists")
    if logged is not None and not isinstance(logged, bool):
        problems.append(
            (
                "operating_model.decision_log_exists",
                "`decision_log_exists` must be true or false. The value was ignored.",
            )
        )
        del value["decision_log_exists"]
    reviewed = value.get("last_reviewed")
    if reviewed is not None and not _is_date(reviewed):
        problems.append(
            (
                "operating_model.last_reviewed",
                "`last_reviewed` must be a date (YYYY-MM-DD) or null. "
                "The value was ignored.",
            )
        )
        del value["last_reviewed"]


def _is_date(value: Any) -> bool:
    if isinstance(value, dt.date):
        return True
    try:
        dt.date.fromisoformat(str(value))
    except ValueError:
        return False
    return True


def _mapping(
    holder: Dict[str, Any], key: str, where: str, problems: List[Problem]
) -> None:
    if holder.get(key) is not None and not isinstance(holder[key], dict):
        problems.append((where, f"`{key}` must be a mapping. The value was ignored."))
        holder[key] = {}


def _text(holder: Any, key: str, where: str, problems: List[Problem]) -> None:
    """Names and ids: a number or date is kept as text, anything else is ignored."""
    if not isinstance(holder, dict):
        return
    value = holder.get(key)
    if value is None:
        holder.pop(key, None)  # a blank key reads as absent, never as None
        return
    if isinstance(value, str):
        return
    problems.append((f"{where}.{key}", f"`{key}` must be text."))
    if isinstance(value, (int, float, dt.date)) and not isinstance(value, bool):
        holder[key] = str(value)
    else:
        del holder[key]


def _strict_text(
    holder: Dict[str, Any],
    key: str,
    where: str,
    problems: List[Problem],
    fallback: Optional[str] = None,
) -> None:
    """Fields that drive a score: anything but text is ignored or replaced."""
    value = holder.get(key)
    if value is None:
        holder.pop(key, None)
        return
    if isinstance(value, str):
        return
    problems.append((f"{where}.{key}", f"`{key}` must be text."))
    if fallback is None:
        del holder[key]
    else:
        holder[key] = fallback


def _refs(
    holder: Dict[str, Any], key: str, where: str, problems: List[Problem]
) -> None:
    """A list of ids. Unreadable entries are kept as text that resolves to nothing."""
    value = holder.get(key)
    if value is None:
        return
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return
    problems.append((f"{where}.{key}", f"`{key}` must be a list of ids."))
    items = value if isinstance(value, list) else [value]
    holder[key] = [str(item) for item in items if item is not None]


def _entries(
    holder: Dict[str, Any],
    key: str,
    where: str,
    problems: List[Problem],
    placeholder: Optional[Callable[[Any], Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """A list of mappings. A lone mapping is kept as a list of one."""
    value = holder.get(key)
    if value is None:
        if key in holder:
            holder[key] = []
        return []
    if not isinstance(value, list):
        problems.append((where, f"`{key}` must be a list."))
        value = [value]
    kept: List[Dict[str, Any]] = []
    for index, item in enumerate(value):
        if isinstance(item, dict):
            kept.append(item)
            continue
        problems.append((f"{where}[{index}]", "Each entry must be a mapping."))
        if item is not None and placeholder is not None:
            kept.append(placeholder(item))
    holder[key] = kept
    return kept


def _placeholder_decision(entry: Any) -> Dict[str, Any]:
    # No required metric, so it counts as a decision that is not ready.
    return {"question": str(entry)}
