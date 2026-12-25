"""What counts as an owner, SQL and tests. Every module asks here."""

from __future__ import annotations

from typing import Any, Mapping

# SQL that still holds an ellipsis is an unfilled template.
_PLACEHOLDERS = ("...", "\u2026")


def owner_of(metric: Mapping[str, Any]) -> str:
    """Return the accountable or responsible owner, or "" when neither is named."""
    for key in ("accountable", "responsible"):
        value = metric.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return ""


def has_owner(metric: Mapping[str, Any]) -> bool:
    """True when someone is named as accountable or responsible."""
    return bool(owner_of(metric))


def _is_query(text: Any) -> bool:
    return (
        isinstance(text, str)
        and bool(text.strip())
        and not any(mark in text for mark in _PLACEHOLDERS)
    )


def has_sql(metric: Mapping[str, Any]) -> bool:
    """True for a real ``value`` query, or a real numerator and denominator."""
    sql = metric.get("sql")
    if not isinstance(sql, dict):
        return False
    return _is_query(sql.get("value")) or (
        _is_query(sql.get("numerator")) and _is_query(sql.get("denominator"))
    )


def has_tests(metric: Mapping[str, Any]) -> bool:
    """True when ``tests`` is a list with at least one test in it."""
    tests = metric.get("tests")
    if not isinstance(tests, list):
        return False
    return any(
        isinstance(t, dict) or (isinstance(t, str) and bool(t.strip())) for t in tests
    )
