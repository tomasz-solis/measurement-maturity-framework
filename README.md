# Measurement Maturity Framework

A Streamlit app and Python library that checks whether metric definitions are ready to drive decisions.

Live app: [metricready.streamlit.app](https://metricready.streamlit.app/)

It works at two levels:

1. Product area: how many of the area's key decisions are backed by trusted, owned, instrumented, guardrailed metrics, and where the gaps are.
2. Metric: whether one metric is structurally ready (owner, SQL, tests, grain, unit).

At both levels it validates the pack, scores it, and suggests the next improvement step, deterministically.

Most metric problems are structural before they are analytical. A team debating DAU methodology is often missing something more basic: nobody owns the metric, the SQL isn't written down, and the first time anyone notices the number is wrong is in a board deck. This tool finds those gaps while they are cheap to fix. It doesn't generate metrics, choose KPIs or validate business logic.

## Vertical measurement readiness (v2)

v1 asks whether one metric is structurally ready. v2 asks whether a product area can use its measurement system to make reliable recurring decisions.

A v2 vertical measurement pack models one product area as a graph: metrics, the decisions they feed, the OKRs they ladder to, the guardrails that protect them, the instrumentation they depend on, and the owners and review rhythm that keep them alive. The headline result is how many of the area's key decisions are backed by trusted, owned, instrumented, guardrailed metrics, reported as a band and not a falsely precise number.

Built: the v2 schema and validator, the decision map, derived measurement debt, readiness bands, the one-page brief, exports, and the comparison across verticals. Not built: a single 0 to 100 composite score, which stays out until a sensitivity check supports it.

MetricReady doesn't judge whether a team has too many or too few metrics. No rule reads a target number of metrics. Some rules are shares (owned, linked, without a role), so the number of metrics is their denominator. Problems are counted instead: orphaned metrics, missing roles, decisions with no metric.

The public repo is company-agnostic (engine and sample packs). To use it on your own OKRs, KPIs and metric definitions, write them in the same schema and keep those packs out of any public repo.

Three sample packs. All have well-defined metrics. The differences are in the system around them:

| Pack | What it shows |
|---|---|
| [onboarding_measurement_ready.yaml](examples/onboarding_measurement_ready.yaml) | A healthy, decision-ready system |
| [collaboration_portfolio_design.yaml](examples/collaboration_portfolio_design.yaml) | Good metrics, two of them with no role and no link |
| [search_decision_gap.yaml](examples/search_decision_gap.yaml) | Good metrics, weak decision model |

Docs: [PRD](docs/PRD_v2_product_measurement_readiness.md) · [V2 schema](docs/V2_SCHEMA.md) · [V2 scoring methodology](docs/V2_SCORING_METHODOLOGY.md). v1 packs still load. Their scores now use the caps below.

## Evidence

Three side studies probe the framework. None of them shows that a score predicts a good decision.

Weight sensitivity (Monte Carlo) ([`analysis/bayesian_robustness.ipynb`](analysis/bayesian_robustness.ipynb)). The deduction weights in `mmf/config.py` are set by hand. The notebook draws them 2000 times around those values and rescores 27 synthetic packs on the uncapped score. Against the default weights, the per-draw Spearman correlation has a median of 0.99 and a 5th percentile of 0.978. On average 5% of packs change band (18.5% at the 95th percentile). The range drawn for missing SQL stops short of the 10 points the calibration below suggests. It does not show that the weights are right, or anything about real packs or the caps.

Weight calibration ([`analysis/weight_calibration.ipynb`](analysis/weight_calibration.ipynb)). Exploratory: I built the tool and ranked the packs, with one language model as second rater. Not blind, and fitted on the same 27 packs. The fit suggests `missing_sql` and `missing_owner` deserve more weight and `tier_v0` less. The new magnitudes have not shipped.

Retrospective case studies ([`case_studies/`](case_studies/README.md)). Three public metric failures rebuilt as YAML packs and scored: Netflix's 2019 "view" redefinition, Facebook's 2014 to 2016 video watch-time inflation, and Uber's MAPC at IPO. None of the three failures was detected from structure alone. MMF does not see definition drift, a wrong query or a misleading headline metric.

The sensitivity and calibration studies use the uncapped score, so the caps below do not change their figures.

## Verdict changes (December 2026)

These rules now decide the result differently from earlier versions.

- A metric missing one, two or all three of owner, SQL and tests is capped at 79, 59 and 39. A pack with any active metric under 80 is capped at 79. A missing `tier` costs 10 points, and SQL that still holds `...` counts as missing.
- A decision with no required metric is not ready. A missing instrumentation event makes a dependent decision not ready. A partial or undeclared one, or a guardrail that is not ready, makes it usable with caution.
- Authored `measurement_debt` is listed and no longer changes a status or band. A weak review rhythm now applies to decisions without guardrails too.
- A v2 pack is at most Usable with caution while any active metric is not ready. Strategy linkage is Strong only with both outcome metrics and key results. A diagnostic metric is no longer counted as an orphan. A decision that uses a deprecated metric, or one that names no instrumentation event, is at most usable with caution.
- Fields of the wrong type are reported as errors instead of crashing the page. The SQL syntax check is gone.
- Deprecated metrics are left out of the pack score while any other metric exists. The instrumentation grade counts only events some metric uses.

Of the bundled samples, Search decision gap goes from 1 of 2 decisions ready to 0 of 2, and Reporting operating gap from 2 of 2 to 0 of 2. Both keep their overall band.

## Quick start

```bash
pip install -r requirements.txt        # runtime, pinned
pip install -r requirements-dev.txt    # formatters, linters, tests
streamlit run app.py
```

In the app:

1. The app opens on a bundled sample, Search decision gap, already scored. Pick another under **Or view a bundled sample**, upload your own pack, or start from `templates/`.
2. Review the vertical readiness, decision map, measurement debt, strategy tree and brief.
3. Or pick **Compare verticals** for the heatmap across the bundled packs. Once you upload packs, the samples are left out unless you tick them back in.
4. To try the rules on a decision of your own without YAML, open **Check one of your own decisions** under a sample verdict. It relies only on your six answers.

The sidebar offers the sample on screen and a blank template as downloads. The samples are made up.

## Scope

| It is | It isn't |
|---|---|
| A review layer for YAML metric definitions | A BI framework |
| A quick way to find ownership, reproducibility and guardrail gaps | A metrics catalog |
| A decision-risk check before metrics reach dashboards, planning or targets | A replacement for judgment, or a system that auto-fixes or auto-approves metrics |

## Pack shape

A top-level YAML mapping with a `metrics` list and optional pack metadata.

```yaml
pack:
  id: product_pilot
  name: Product Pilot Metrics
  version: 0.1.0
  schema_version: "1.0"

strategy_board:
  title: TEAM SUCCESS
  success_node_id: team_success
  company_goals_box:
    title: Company Goals
    goals:
      - id: revenue_growth
  levers: []

impact_graph:
  nodes:
    - id: revenue_growth
      type: goal
      label: Revenue Growth
  edges:
    - from: team_success
      to: revenue_growth

metrics:
  - id: feature_activation_rate
    name: Feature Activation Rate
    description: Percentage of accounts that finish setup within 14 days.
    tier: V1
    status: active
    accountable: Growth Team
    unit: percent
    grain: account_week
    requires:
      - warehouse.product.setup_events
    sql:
      numerator: |
        SELECT COUNT(DISTINCT a.account_id) FROM warehouse.product.accounts a
        JOIN warehouse.product.setup_events e ON e.account_id = a.account_id
        WHERE e.completed_at < a.signup_at + INTERVAL '14 days'
          AND a.signup_at < CURRENT_DATE - INTERVAL '14 days'
      denominator: |
        SELECT COUNT(DISTINCT account_id) FROM warehouse.product.accounts
        WHERE signup_at < CURRENT_DATE - INTERVAL '14 days'
    tests:
      - type: not_null
      - type: range
        field: value
        min: 0
        max: 100
```

`strategy_board` and `impact_graph` are optional and only feed the strategy diagram.

## What the validator checks

Validation never blocks. Structural errors mark a pack as not clean, but scoring still runs so you can inspect the rest.

| Check | Result |
|---|---|
| Top-level YAML is not a mapping | Error |
| `metrics` missing or not a list | Error |
| A field has the wrong type (for example `sql` written as a string) | Error |
| Metric `id` missing or duplicated | Error |
| Metric `name` missing | Error |
| `accountable` or `responsible` missing | Warning |
| SQL missing | Warning |
| Tests missing | Warning |
| Unknown `schema_version` | Warning |
| `requires` missing | Info |
| `pack.schema_version` missing | Info |

It doesn't enforce `description`, `grain` or `unit`, run SQL, or check warehouse objects.

## How scoring works

Scores measure how mature a definition is, not business performance.

### Metric score

Every metric starts at `100` and loses points for specific gaps:

| Check | Deduction |
|---|---:|
| `tier: V0` | -10 |
| missing `tier` | -10 |
| missing `accountable` / `responsible` | -5 |
| missing SQL (default) | -5 |
| missing SQL with `implementation_type: v0_proxy` | -3 |
| missing SQL with `implementation_type: spreadsheet`/`notebook`/`dashboard`/`other` | -12 |
| missing tests | -5 |
| missing `description` | -3 |
| missing `grain` | -2 |
| missing `unit` | -2 |

Only one of the three missing-SQL rows fires, chosen by the optional `implementation_type` field. "SQL is coming for this V0 proxy" and "this metric lives in a spreadsheet" are different problems that look the same on the surface. [SCORING_METHODOLOGY.md](SCORING_METHODOLOGY.md) has the reasoning.

The score is clamped to `0-100`. Then a metric missing one of owner, SQL or tests is capped at 79, two at 59 and all three at 39. SQL that still holds `...` is a placeholder and counts as missing. The studies above read `uncapped_score`, the value before the cap.

### Pack score

```text
pack_score = (1 - pack_floor_weight) * average_metric_score
           + pack_floor_weight * min_metric_score
```

Deprecated metrics are left out of both figures while any other metric exists. The default `pack_floor_weight` is `0.3`, so the weakest metric still pulls the pack down. A pack with any active metric under 80 is capped at 79.

### Reading the score

| Range | Meaning |
|---|---|
| `80-100` | Decision-ready |
| `60-79` | Usable with caution |
| `40-59` | Early or fragile |
| `0-39` | Not safe for decisions |

Conservative on purpose. A polished chart isn't a reliable metric.

## Suggestions

Suggestions are deterministic: no hidden prompts, no silent edits. They combine positive signals (clear naming, strong maturity), actions for each gap (add an owner, SQL or tests) and some tier-aware prioritisation.

The scorer emits gaps for V0 tier, missing tier, missing owner, missing SQL, missing tests, missing description, missing grain, missing unit and deprecated status (reported, not deducted).

## Strategy tree

If a pack has `strategy_board` and `impact_graph`, the app draws a Mermaid strategy tree showing which KPI anchors each pillar, which levers connect to the team success node, and how success rolls up to company goals. Packs without it still validate, score and get suggestions, and the app draws no diagram.

## Files

| File | Role |
|---|---|
| [app.py](app.py) | Streamlit app |
| [mmf/validator.py](mmf/validator.py) | Validation |
| [mmf/scoring.py](mmf/scoring.py) | Metric and pack scoring |
| [mmf/suggestions.py](mmf/suggestions.py) | Suggestions |
| [mmf/mermaid.py](mmf/mermaid.py) | Strategy diagram |

Docs: [SCORING_METHODOLOGY.md](SCORING_METHODOLOGY.md), [PROJECT_STRUCTURE.md](PROJECT_STRUCTURE.md), [examples/README.md](examples/README.md).

Templates: [vertical_measurement_pack_template.yaml](templates/vertical_measurement_pack_template.yaml), [metric_template.yaml](templates/metric_template.yaml), [metric_pack_template.yaml](templates/metric_pack_template.yaml).

## Part of the Product Decision Lab

One of three headline projects in my [Product Decision Lab](https://github.com/tomasz-solis/product-decision-lab): tools for product teams deciding with incomplete evidence.

Tomasz Solis · [LinkedIn](https://www.linkedin.com/in/tomaszsolis) · [GitHub](https://github.com/tomasz-solis)
