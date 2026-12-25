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


def test_a_blocking_gap_leads_as_the_first_fix():
    verdict = _vertical(_load("search_decision_gap"))

    assert verdict.headline == "0 of 2 decisions ready"
    assert "Fix first: define 'query_understanding_score'" in verdict.statement
    assert verdict.mark == "'query_understanding_score'"


def test_with_no_blocking_gap_the_decision_names_its_own_reason():
    """This pack has no debt at all, yet neither decision is ready."""
    verdict = _vertical(_load("reporting_operating_gap"))

    assert verdict.headline == "0 of 2 decisions ready"
    assert verdict.mark == "there is no clear review rhythm"


def test_an_unrelated_gap_is_not_blamed_for_the_verdict():
    pack = _load("reporting_operating_gap")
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
