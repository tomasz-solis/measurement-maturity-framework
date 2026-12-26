"""Rules that change a verdict: what "ready" requires and how bad input is read."""

from __future__ import annotations

import copy
import itertools
import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from mmf.brief import build_brief
from mmf.config import ScoringConfig
from mmf.cross_vertical import compare_verticals
from mmf.decision_map import build_decision_map
from mmf.exports import export_all
from mmf.layout import heatmap_table_html
from mmf.mermaid import build_strategy_mermaid
from mmf.scoring import score_pack
from mmf.suggestions import deterministic_suggestions
from mmf.validator import validate_metric_pack
from mmf.vertical_scoring import NOT_READY, READY, USABLE, score_vertical
from mmf.vertical_validator import validate_vertical_pack

ROOT = Path(__file__).resolve().parent.parent
ONBOARDING = "onboarding_measurement_ready.yaml"
MAPPING_MESSAGE = (
    "`sql` must be a mapping with `value`, or `numerator` and `denominator`"
)


def _metric(mid: str = "m", **overrides: Any) -> dict:
    metric = {
        "id": mid,
        "name": f"Metric {mid}",
        "role": "primary_metric",
        "tier": "V1",
        "status": "active",
        "accountable": "Team",
        "description": "Measures x.",
        "unit": "percent",
        "grain": "account",
        "sql": {"value": "SELECT 1"},
        "tests": [{"type": "not_null"}],
        "depends_on": ["event"],
    }
    metric.update(overrides)
    return metric


def _decision(did: str = "d", **overrides: Any) -> dict:
    decision = {
        "id": did,
        "question": "Ship it?",
        "owner": "Lead",
        "decision_type": "prioritization",
        "required_metrics": ["m"],
        "guardrails": [],
    }
    decision.update(overrides)
    return decision


def _pack(metrics=None, decisions=None, **extra: Any) -> dict:
    pack = {
        "pack": {"id": "p", "name": "P", "schema_version": "2.0"},
        "metrics": [_metric()] if metrics is None else metrics,
        "decisions": [_decision()] if decisions is None else decisions,
        "instrumentation": [{"id": "event", "status": "complete"}],
    }
    pack.update(extra)
    return pack


def _sample(name: str = ONBOARDING) -> dict:
    return yaml.safe_load((ROOT / "examples" / name).read_text(encoding="utf-8"))


def test_leaving_out_the_events_does_not_beat_declaring_them():
    named, silent = _pack(), _pack(metrics=[_metric(depends_on=[])])
    assert _status(named) == READY
    assert _status(silent) == USABLE
    assert "no instrumentation event" in _reasons(silent)


def _status(pack: dict, index: int = 0) -> str:
    return score_vertical(pack).decision_readiness[index].status


def _reasons(pack: dict, index: int = 0) -> str:
    return " | ".join(score_vertical(pack).decision_readiness[index].reasons)


def _dimension(pack: dict, name: str):
    return score_vertical(pack).dimension(name)


# --- One definition of owner, SQL and tests -----------------------------------


@pytest.mark.parametrize(
    "sql",
    [
        None,
        {},
        "SELECT 1",
        ["SELECT 1"],
        {"value": "   "},
        {"value": "SELECT ..."},
        {"value": "SELECT \u2026"},
        {"value": 5},
        {"numerator": "SELECT 1"},
        {"numerator": "SELECT 1", "denominator": "SELECT ..."},
    ],
)
def test_placeholder_sql_counts_as_missing(sql):
    score = score_pack({"metrics": [_metric(sql=sql)]}).metric_scores[0]
    assert "missing_sql" in score.gaps


@pytest.mark.parametrize("tests", [None, [], "not_null", {"type": "not_null"}, [None]])
def test_unusable_tests_count_as_missing(tests):
    score = score_pack({"metrics": [_metric(tests=tests)]}).metric_scores[0]
    assert "missing_tests" in score.gaps


@pytest.mark.parametrize("owner", [None, "", "   ", False, ["A"]])
def test_unusable_owner_counts_as_missing(owner):
    score = score_pack({"metrics": [_metric(accountable=owner)]}).metric_scores[0]
    assert "missing_accountable" in score.gaps


# --- Malformed YAML never crashes and never scores better ----------------------

MALFORMED = {
    "null metrics": _pack(metrics=None) | {"metrics": None},
    "null decisions": _pack() | {"decisions": None},
    "string sql": _pack(metrics=[_metric(sql="SELECT 1")]),
    "scalar required": _pack(decisions=[_decision(required_metrics="m")]),
    "scalar required and guardrails": _pack(
        decisions=[_decision(required_metrics="m", guardrails="m")]
    ),
    "int tier": _pack(metrics=[_metric(tier=1)]),
    "list metric id": _pack(metrics=[_metric(mid=["a"])]),
    "int ids": _pack(
        metrics=[_metric(mid=1)],
        decisions=[_decision(did=2, required_metrics=[1])],
    ),
    "list status": _pack(metrics=[_metric(status=["deprecated"])]),
    "dict required entry": _pack(decisions=[_decision(required_metrics=[{"a": 1}])]),
    "metrics mapping": _pack() | {"metrics": {"m": _metric()}},
    "scalar sections": _pack(
        operating_model="weekly",
        instrumentation="events",
        okrs=5,
        strategy="grow",
        vertical="x",
        measurement_debt="debt",
    ),
    "bad nested": _pack(
        metrics=[_metric(depends_on="e", linked_okrs=5, linked_decisions=[["x"]])],
        okrs=[{"id": ["o"], "key_results": "kr"}],
        instrumentation=[{"id": ["e"], "status": 3}, "junk"],
        measurement_debt=[{"severity": 3, "affected_metrics": "m"}],
    ),
}


@pytest.mark.parametrize("pack", MALFORMED.values(), ids=MALFORMED.keys())
def test_malformed_input_reports_and_never_raises(pack):
    original = copy.deepcopy(pack)
    validation = validate_vertical_pack(pack)
    l1 = score_pack(pack)
    vertical = score_vertical(pack)
    build_decision_map(pack, vertical)
    build_brief(pack, vertical)
    export_all(pack, validation, l1, vertical)
    deterministic_suggestions(pack, l1)
    compare_verticals([("a", pack), ("b", pack)])
    build_strategy_mermaid(validation.pack)

    assert not validation.ok
    assert pack == original


def test_string_sql_message_names_the_mapping():
    result = validate_metric_pack({"metrics": [_metric(sql="SELECT 1")]})
    assert any(MAPPING_MESSAGE in issue.message for issue in result.issues)
    assert "metric_sql_missing" not in {issue.code for issue in result.issues}


@pytest.mark.parametrize(
    "decision",
    [
        {"required_metrics": ["m", {"x": 1}]},
        {"required_metrics": {"x": 1}},
        {"guardrails": [["m"]]},
        {"decision_type": ["rollout"]},
    ],
)
def test_bad_decision_fields_never_read_as_ready(decision):
    assert _status(_pack(decisions=[_decision(**decision)])) != READY


def test_bad_decision_entry_is_counted_not_dropped():
    score = score_vertical(_pack(decisions=[_decision(), "should we ship?"]))
    assert (score.decisions_ready, score.decisions_total) == (1, 2)


def test_string_boolean_is_not_evidence_of_review():
    pack = _pack(
        operating_model={"review_cadence": "weekly", "decision_log_exists": "false"}
    )
    assert _dimension(pack, "Operating rhythm").band == "Partial"
    assert not validate_vertical_pack(pack).ok


# --- A metric needs an owner, SQL and tests -----------------------------------

CORE = {"accountable": None, "sql": None, "tests": None}
CAPS = {0: 100, 1: 79, 2: 59, 3: 39}


@pytest.mark.parametrize(
    "missing",
    [c for size in range(4) for c in itertools.combinations(CORE, size)],
)
def test_missing_core_fields_cap_the_score(missing):
    metric = _metric(**{key: CORE[key] for key in missing})
    score = score_pack({"metrics": [metric]}).metric_scores[0]

    assert score.score == min(score.uncapped_score, CAPS[len(missing)])
    assert score.uncapped_score == 100 - 5 * len(missing)


def test_all_four_bands_are_reachable():
    config = ScoringConfig()
    labels = set()
    for count in range(4):
        metric = _metric(**{key: CORE[key] for key in list(CORE)[:count]})
        result = score_pack({"metrics": [metric]})
        labels.add(config.get_threshold_label(result.metric_scores[0].score))
    assert len(labels) == 4


def test_caps_follow_the_configured_thresholds():
    config = ScoringConfig(
        thresholds={
            "decision_ready": 90,
            "usable_with_caution": 70,
            "early_fragile": 50,
        }
    )
    metric = _metric(tests=None)
    assert score_pack({"metrics": [metric]}, config).metric_scores[0].score == 89
    score = score_vertical(_pack(metrics=[_metric(tier="V0", grain=None)]), config)
    assert score.decision_readiness[0].status == NOT_READY


def test_why_does_not_praise_a_metric_missing_everything():
    why = score_pack({"metrics": [_metric(**CORE)]}).metric_scores[0].why
    assert "Good start" not in why
    assert "Capped at 39" in why


def test_one_gated_metric_keeps_the_pack_below_ready():
    metrics = [_metric(f"m{i}") for i in range(9)] + [_metric("bad", tests=None)]
    result = score_pack({"metrics": metrics})

    assert result.pack_score == 79
    assert result.uncapped_score > 90
    assert result.weakest_not_ready.metric_id == "bad"
    assert score_vertical(_pack(metrics=metrics)).overall_band != "Decision-ready"


def test_deprecated_metric_does_not_gate_the_pack():
    metrics = [_metric("a"), _metric("old", tests=None, status="deprecated")]
    assert score_pack({"metrics": metrics}).weakest_not_ready is None


def test_missing_tier_is_its_own_gap_and_never_beats_v0():
    missing = score_pack({"metrics": [_metric(tier=None)]}).metric_scores[0]
    proxy = score_pack({"metrics": [_metric(tier="V0")]}).metric_scores[0]
    assert "missing_tier" in missing.gaps
    assert missing.score <= proxy.score


def test_deprecated_status_is_reported():
    pack = {"metrics": [_metric(status="deprecated")]}
    result = score_pack(pack)
    assert "deprecated_status" in result.metric_scores[0].gaps
    messages = [s["message"] for s in deterministic_suggestions(pack, result)["m"]]
    assert any("deprecated" in m for m in messages)


@pytest.mark.parametrize("version", [1.0, "1.0", "2.0", 2.0])
def test_schema_version_is_compared_as_text(version):
    pack = {"pack": {"schema_version": version}, "metrics": [_metric()]}
    codes = {issue.code for issue in validate_metric_pack(pack).issues}
    assert "unknown_schema_version" not in codes


# --- What a READY decision requires -------------------------------------------


def test_no_required_metric_is_not_ready():
    pack = _pack(decisions=[_decision(required_metrics=[])])

    assert _status(pack) == NOT_READY
    assert "No required metric is named." in _reasons(pack)
    assert score_vertical(pack).debt[0].severity == "high"
    codes = {issue.code for issue in validate_vertical_pack(pack).issues}
    assert "no_required_metric" in codes


@pytest.mark.parametrize("field", ["accountable", "sql", "tests"])
def test_untrusted_required_metric_is_not_ready(field):
    assert _status(_pack(metrics=[_metric(**{field: None})])) == NOT_READY


@pytest.mark.parametrize(
    ("event_status", "expected"),
    [("complete", READY), ("partial", USABLE), ("planned", USABLE)]
    + [("", USABLE), ("missing", NOT_READY)],
)
def test_instrumentation_status_reaches_the_decision(event_status, expected):
    pack = _pack(
        metrics=[_metric(depends_on=["e"])],
        instrumentation=[{"id": "e", "status": event_status}],
    )
    assert _status(pack) == expected
    band = _dimension(pack, "Instrumentation readiness").band
    assert (band == "Strong") == (expected == READY)


@pytest.mark.parametrize("instrumentation", [None, [{"id": "other"}]])
def test_event_without_an_entry_is_a_gap(instrumentation):
    pack = _pack(
        metrics=[_metric(depends_on=["e"])], instrumentation=instrumentation or []
    )
    assert _status(pack) == USABLE
    assert _dimension(pack, "Instrumentation readiness").band == "Partial"
    debt = [d for d in score_vertical(pack).debt if d.type == "instrumentation"]
    assert any(d.affected_metrics == ["m"] for d in debt)


def test_missing_event_blocks_the_onboarding_decisions():
    pack = _sample()
    for event in pack["instrumentation"]:
        event["status"] = "missing"
    score = score_vertical(pack)

    assert score.decisions_ready == 0
    assert {r.status for r in score.decision_readiness} == {NOT_READY}
    instrumentation = [d for d in score.debt if d.type == "instrumentation"]
    assert all(d.affected_metrics for d in instrumentation)


def test_unused_missing_event_is_a_validator_warning():
    pack = _pack(instrumentation=[{"id": "unused", "status": "missing"}])
    codes = {issue.code for issue in validate_vertical_pack(pack).issues}
    assert "unused_missing_event" in codes


def test_guardrail_on_a_missing_event_caps_at_usable():
    pack = _pack(
        metrics=[_metric(), _metric("g", depends_on=["e"])],
        decisions=[_decision(decision_type="rollout", guardrails=["g"])],
        instrumentation=[{"id": "e", "status": "missing"}],
    )
    assert _status(pack) == USABLE


def test_untrusted_guardrail_is_never_ready():
    pack = _pack(
        metrics=[_metric(), _metric("g", sql=None, accountable=None, tier="V0")],
        decisions=[_decision(decision_type="pricing_change", guardrails=["g"])],
    )
    assert _status(pack) == USABLE


def test_unedited_template_is_not_ready():
    path = ROOT / "templates" / "vertical_measurement_pack_template.yaml"
    score = score_vertical(yaml.safe_load(path.read_text(encoding="utf-8")))

    assert score.decisions_ready == 0
    assert score.overall_band != "Decision-ready"


# --- Map, coverage and overall band agree -------------------------------------


def test_all_usable_decisions_read_as_usable_everywhere():
    pack = _pack(decisions=[_decision(decision_type="launch")])
    score = score_vertical(pack)

    assert [r.status for r in score.decision_readiness] == [USABLE]
    assert score.overall_band == "Usable with caution"
    assert score.dimension("Decision coverage & linkage").band == "Partial"


def test_weak_rhythm_applies_without_guardrails():
    pack = _pack(operating_model={"review_cadence": None})
    assert _status(pack) == USABLE


def test_authored_debt_is_shown_but_never_lowers_a_band():
    pack = _sample()
    before = score_vertical(pack)
    pack["measurement_debt"] = [
        {
            "id": "flaky_event",
            "type": "instrumentation",
            "severity": "high",
            "affected_metrics": ["activation_rate"],
        }
    ]
    after = score_vertical(pack)

    assert after.overall_band == before.overall_band
    assert [d.band for d in after.dimensions] == [d.band for d in before.dimensions]
    assert after.decision_readiness[0].status == before.decision_readiness[0].status
    assert any("flaky_event" in r for r in after.decision_readiness[0].reasons)


def test_brief_and_csv_show_areas_assessed():
    pack = _pack()
    vertical = score_vertical(pack)
    bundle = export_all(pack, validate_vertical_pack(pack), score_pack(pack), vertical)
    text = f"of {len(vertical.dimensions)} areas assessed"
    assert text in bundle["brief.md"]
    assert text in bundle["vertical_score.csv"]


def test_missing_and_duplicate_decision_ids_keep_their_own_status():
    pack = _pack(
        decisions=[
            _decision("d", required_metrics=[]),
            _decision("d"),
            _decision(""),
        ]
    )
    views = build_decision_map(pack, score_vertical(pack))

    assert [v.readiness for v in views] == [
        "Not ready",
        "Decision-ready",
        "Decision-ready",
    ]
    codes = {issue.code for issue in validate_vertical_pack(pack).issues}
    assert {"duplicate_decision_id", "missing_decision_id"} <= codes


def test_duplicate_metric_id_uses_the_worst_copy():
    pack = _pack(metrics=[_metric(tests=None), _metric()])
    assert _status(pack) == NOT_READY


def test_next_step_mentions_guardrails_only_when_there_are_some():
    pack = _pack()
    view = build_decision_map(pack, score_vertical(pack))[0]
    assert "guardrail" not in view.next_step.lower()


# --- Missing evidence is not strength -----------------------------------------


def test_broken_okr_link_is_an_orphan():
    pack = _pack(
        metrics=[_metric(linked_okrs=["nope"])],
        decisions=[],
        okrs=[{"id": "o", "key_results": []}],
    )
    score = score_vertical(pack)
    assert any(d.id == "orphan_m" for d in score.debt)
    assert score.dimension("Strategy / OKR linkage").band != "Strong"


def test_empty_okr_is_not_assessed():
    pack = _pack(metrics=[_metric(role="input_metric")], okrs=[{"id": "o"}])
    assert _dimension(pack, "Strategy / OKR linkage").band == "Not assessed"


def test_unreadable_review_date_is_not_evidence():
    pack = _pack(operating_model={"review_cadence": "weekly", "last_reviewed": "never"})
    assert _dimension(pack, "Operating rhythm").band == "Partial"


# --- What to do first ---------------------------------------------------------


def test_blockers_come_first_and_name_their_metric():
    pack = _sample("collaboration_portfolio_design.yaml")
    metrics = {m["id"]: m for m in pack["metrics"]}
    del metrics["active_collaborators"]["accountable"]
    del metrics["comment_volume"]["sql"]
    debt = score_vertical(pack).debt

    assert debt[0].id == "missing_owner_active_collaborators"
    assert "active_collaborators" in debt[0].recommended_fix
    assert "active_collaborators" in build_brief(pack)


def test_diagnostic_metric_raises_no_orphan_item():
    pack = _sample("collaboration_portfolio_design.yaml")
    mentions = next(m for m in pack["metrics"] if m["id"] == "mentions_per_user")
    mentions["role"] = "diagnostic_metric"
    result = score_vertical(pack)
    ids = {d.id for d in result.debt}
    assert "orphan_mentions_per_user" not in ids
    assert result.overall_band == "Decision-ready"
    assert "orphan_comment_volume" in ids


def test_v0_advice_names_only_what_is_missing():
    pack = {"metrics": [_metric(tier="V0")]}
    items = deterministic_suggestions(pack, score_pack(pack))["m"]
    text = " ".join(i["message"] for i in items if i["severity"] == "info")
    assert "tier V1" in text
    assert "SQL" not in text and "test" not in text


# --- Display ------------------------------------------------------------------


def test_fragile_cell_keeps_its_tone():
    html = heatmap_table_html(["x"], [("r", [("Fragile", "alarm")])])
    assert "mmf-hm-alarm" in html


def test_v1_pack_without_a_board_has_no_diagram():
    assert build_strategy_mermaid({"metrics": [_metric()]}) == ""


def test_ids_cannot_add_mermaid_statements():
    bad = 'a\nclick x href "javascript:1"'
    code = build_strategy_mermaid(
        {
            "metrics": [],
            "strategy_board": {
                "success_node_id": bad,
                "company_goals_box": {"goals": [{"id": bad}]},
                "levers": [{"pillars": [{"id": bad}]}],
            },
            "impact_graph": {"edges": [{"from": bad, "to": bad}]},
        }
    )
    assert not any(line.strip().startswith("click") for line in code.splitlines())


def test_published_sensitivity_numbers_match_the_code():
    pytest.importorskip("numpy")
    from mmf.bayesian_scoring import weight_sensitivity

    root = Path(__file__).resolve().parents[1]
    published = json.loads((root / "analysis" / "weight_sensitivity.json").read_text())
    packs = [
        yaml.safe_load(p.read_text(encoding="utf-8"))
        for p in sorted((root / "tests/fixtures/synthetic_packs").glob("*.yaml"))
    ]
    assert len(packs) == 27
    assert weight_sensitivity(packs, n_samples=2000, seed=42) == published


@pytest.mark.parametrize("slot", ["required_metrics", "guardrails"])
def test_a_deprecated_metric_is_never_fully_ready(slot):
    old = _metric("old", status="Deprecated")
    decision = _decision(**{slot: ["old"] if slot == "guardrails" else ["m", "old"]})
    pack = _pack(metrics=[_metric(), old], decisions=[decision])
    assert _status(pack) == USABLE
    assert "uses deprecated metric(s): old" in _reasons(pack)


@pytest.mark.parametrize("role", ["diagnostic", "diagnostic_metric"])
def test_setting_the_role_to_diagnostic_clears_the_orphan(role):
    """The debt item's own advice has to work on the role clarity band too."""
    loose = _metric("loose", role="supporting_metric")
    pack = _pack(metrics=[_metric(), loose])
    assert _dimension(pack, "Portfolio role clarity").band == "Weak"

    loose["role"] = role
    assert _dimension(pack, "Portfolio role clarity").band == "Strong"
    assert not any("loose" in d.id for d in score_vertical(pack).debt)


def _not_ready_without_debt(pack: dict) -> list:
    score = score_vertical(pack)
    missing = []
    for decision, result in zip(pack.get("decisions") or [], score.decision_readiness):
        used = set(decision.get("required_metrics") or []) | set(
            decision.get("guardrails") or []
        )
        if result.status != READY and not any(
            result.id in item.affected_decisions or used & set(item.affected_metrics)
            for item in score.debt
        ):
            missing.append(result.id)
    return missing


@pytest.mark.parametrize(
    "path",
    sorted([*ROOT.glob("examples/*.yaml"), *ROOT.glob("templates/vertical_*.yaml")]),
    ids=lambda p: p.stem,
)
def test_every_bundled_decision_that_is_not_ready_has_debt(path):
    assert not _not_ready_without_debt(yaml.safe_load(path.read_text("utf-8")))


@pytest.mark.parametrize(
    "pack, item",
    [
        (_pack(operating_model={"review_cadence": None}), "no_review_rhythm"),
        (_pack(metrics=[_metric(depends_on=[])]), "no_event_m"),
        (_pack(metrics=[_metric(status="deprecated")]), "deprecated_m"),
    ],
)
def test_a_caution_is_listed_as_debt_that_does_not_block(pack, item):
    debt = {d.id: d for d in score_vertical(pack).debt}

    assert not debt[item].blocking
    assert not _not_ready_without_debt(pack)


def test_an_unused_missing_event_keeps_a_ready_pack_ready():
    pack = _sample()
    before = score_vertical(pack)
    pack["instrumentation"].append({"id": "unused", "status": "missing"})
    after = score_vertical(pack)

    assert after.overall_band == before.overall_band == "Decision-ready"
    assert after.dimension("Instrumentation readiness").driver == (
        "Instrumentation the metrics use is complete."
    )


def test_events_no_metric_names_are_not_graded():
    pack = _pack(metrics=[_metric(depends_on=[])], decisions=[])

    dimension = score_vertical(pack).dimension("Instrumentation readiness")
    assert dimension.band == "Not assessed"


def test_a_blank_id_does_not_crash():
    pack = _pack(metrics=[_metric(), _metric(id=None)])

    assert score_vertical(pack).debt is not None


def test_a_blank_key_is_dropped():
    pack = _pack(metrics=[_metric(id=None, role=None)])

    metric = validate_vertical_pack(pack).pack["metrics"][0]
    assert "id" not in metric and "role" not in metric


def test_a_deprecated_metric_leaves_the_blend_and_the_weakest_pick():
    old = _metric("old", accountable="", sql={}, tests=[], status="deprecated")
    alone = score_pack({"metrics": [_metric("a")]})
    both = score_pack({"metrics": [_metric("a"), old]})

    assert both.pack_score == alone.pack_score
    assert both.min_metric_score == alone.min_metric_score
    assert len(both.metric_scores) == 2
    assert score_pack({"metrics": [old]}).pack_score > 0
