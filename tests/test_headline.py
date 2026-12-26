"""The headline must say what the scores say, and mark what decides them."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from mmf.config import load_config
from mmf.cross_vertical import compare_verticals
from mmf.decision_map import build_decision_map
from mmf.headline import Verdict, comparison_verdict, pack_verdict, vertical_verdict
from mmf.layout import call_html
from mmf.scoring import score_pack
from mmf.vertical_scoring import score_vertical
from mmf.vertical_validator import validate_vertical_pack

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def _load(name: str) -> dict:
    return yaml.safe_load((EXAMPLES / f"{name}.yaml").read_text(encoding="utf-8"))


def _vertical(pack: dict) -> Verdict:
    validation = validate_vertical_pack(pack)
    clean = dict(validation.pack)
    score = score_vertical(clean)
    return vertical_verdict(
        "Area",
        "2.0",
        score,
        build_decision_map(clean, score),
        score_pack(clean),
        list(validation.issues),
        load_config(),
        clean,
    )


def _metric(name: str, **overrides: Any) -> dict:
    return {
        "id": name.lower(),
        "name": name,
        "tier": "V1",
        "status": "active",
        "accountable": "Team",
        "sql": {"value": "select 1"},
        "tests": [{"type": "not_null"}],
        "description": "A metric.",
        **overrides,
    }


def _pack(*metrics: dict) -> Verdict:
    return pack_verdict(
        {"name": "Pack"}, score_pack({"metrics": list(metrics)}), [], load_config()
    )


@pytest.mark.parametrize("path", sorted(EXAMPLES.glob("*.yaml")), ids=lambda p: p.stem)
def test_every_sample_marks_words_that_are_in_its_statement(path):
    verdict = _vertical(_load(path.stem))

    assert verdict.mark is None or verdict.mark in verdict.statement
    assert "lab-mark" in call_html(verdict) or verdict.mark is None


def _reviewed(name: str) -> dict:
    """A sample with a review rhythm set, as the headline advises."""
    pack = _load(name)
    pack["operating_model"]["review_cadence"] = "monthly"
    return pack


def _with_a_deprecated_metric() -> dict:
    """A healthy pack held back only by a deprecated metric."""
    pack = _load("onboarding_measurement_ready")
    pack["metrics"][0]["status"] = "deprecated"
    return pack


def test_a_decision_that_only_lacks_a_review_leads():
    verdict = _vertical(_load("search_decision_gap"))

    assert verdict.headline == "0 of 2 decisions ready"
    assert (
        "Closest to ready: 'Where should we invest to improve relevance next?' "
        "It only lacks a regular review. Set one and 1 of 2 is ready."
    ) in verdict.statement
    assert verdict.mark == "a regular review"


def test_following_that_advice_gives_the_promised_count():
    assert _vertical(_reviewed("search_decision_gap")).headline == (
        "1 of 2 decisions ready"
    )
    assert "Set one and 2 of 2 are ready." in (
        _vertical(_load("reporting_operating_gap")).statement
    )


def test_a_blocking_gap_leads_as_the_first_fix():
    verdict = _vertical(_reviewed("search_decision_gap"))

    assert "Fix first: define 'query_understanding_score'" in verdict.statement
    assert verdict.mark == "'query_understanding_score'"


def test_with_no_blocking_gap_the_decision_names_its_own_reason():
    verdict = _vertical(_with_a_deprecated_metric())

    assert "What holds it back: uses deprecated metric(s)" in verdict.statement


def test_an_unrelated_gap_is_not_blamed_for_the_verdict():
    pack = _with_a_deprecated_metric()
    pack["measurement_debt"] = [
        {
            "id": "x",
            "type": "definition",
            "severity": "high",
            "description": "Unrelated.",
            "recommended_fix": "Rename a column.",
        }
    ]

    assert "ename a column" not in _vertical(pack).statement


def test_a_healthy_pack_marks_nothing():
    verdict = _vertical(_load("onboarding_measurement_ready"))

    assert verdict.headline == "2 of 2 decisions ready"
    assert verdict.mark is None
    assert "lab-mark" not in call_html(verdict)


def test_a_pack_without_decisions_says_so():
    pack = _load("onboarding_measurement_ready")
    pack["decisions"] = []

    assert _vertical(pack).headline == "No decisions to check"


def test_metric_pack_leads_with_its_band_and_the_missing_items():
    verdict = _pack(_metric("Good"), _metric("Bad", accountable="", sql={}, tests=[]))

    assert verdict.headline == load_config().get_threshold_label(
        float(verdict.figures[0].value)
    )
    assert "Fix first: give Bad an owner, SQL and tests." in verdict.statement
    assert verdict.mark == "an owner, SQL and tests"


def test_metric_pack_without_metrics_has_no_score():
    assert _pack().headline == "No metrics to review"


def test_comparison_names_the_gap_shared_by_most_verticals():
    packs = [(p.stem, _load(p.stem)) for p in sorted(EXAMPLES.glob("*.yaml"))]
    verdict = comparison_verdict(compare_verticals(packs))

    assert verdict.headline == "10 of 14 decisions ready"
    assert verdict.mark == "Operating rhythm"
    assert "weak in 2 of 7 verticals" in verdict.statement


def test_text_from_a_pack_is_escaped():
    html = call_html(Verdict(headline="<b>", statement="Fix 'a<i>' now", mark="'a<i>'"))

    assert "<b>" not in html and "<i>" not in html
    assert "lab-mark" in html


def test_a_deprecated_metric_is_not_named_as_the_weakest():
    verdict = _pack(
        _metric("Good"),
        _metric("Old", status="deprecated", accountable="", sql={}, tests=[]),
    )

    assert "Its one active metric, Good," in verdict.statement
    assert "Every active metric has an owner, SQL and tests." in verdict.statement
