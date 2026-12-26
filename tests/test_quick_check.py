"""The six-answer check uses the same rules as a full pack."""

from __future__ import annotations

import pytest

from mmf.quick_check import check_decision, quick_pack
from mmf.scoring import score_pack

ALL_TICKED = {
    "owner": True,
    "query": True,
    "tests": True,
    "tracking": True,
    "guardrail": True,
    "review": True,
}


def test_all_ticked_is_ready_with_nothing_to_fix():
    result = check_decision(**ALL_TICKED)

    assert result.headline == "Ready, if your answers are right."
    assert result.fixes == []


def test_fields_that_were_not_asked_stay_blank_and_still_clear_the_bar():
    pack = quick_pack(**ALL_TICKED)

    assert set(pack["metrics"][0]) == {
        "id",
        "depends_on",
        "accountable",
        "sql",
        "tests",
    }
    assert score_pack(pack).metric_scores[0].score == 83


@pytest.mark.parametrize(
    "answer, headline, fix",
    [
        ("owner", "Not ready: 1 gap.", "Name an accountable team"),
        ("query", "Not ready: 1 gap.", "Add query logic"),
        ("tests", "Not ready: 1 gap.", "Add basic checks"),
        ("tracking", "Not ready: 1 gap.", "Complete instrumentation"),
        ("guardrail", "Usable with caution: 1 gap.", "Add a guardrail metric"),
        ("review", "Usable with caution: 1 gap.", "Set a regular review"),
    ],
)
def test_each_single_gap_is_named(answer, headline, fix):
    result = check_decision(**{**ALL_TICKED, answer: False})

    assert result.headline == headline
    assert len(result.fixes) == 1 and result.fixes[0].startswith(fix)


def test_nothing_ticked_names_every_gap():
    result = check_decision(**{key: False for key in ALL_TICKED})

    assert result.headline == "Nothing ticked yet: 6 gaps."
    assert len(result.fixes) == 6
