# Scoring methodology

Version 1.3. Last updated 2026-12-25. Status: active.

The scoring logic as implemented. If this file and the code disagree, the code wins: [mmf/config.py](mmf/config.py) and [mmf/scoring.py](mmf/scoring.py).

## Scope

The score measures how mature a metric definition is and how risky it is to decide on. It doesn't measure business performance, forecast quality or strategic importance. It covers a small set of failure modes that are easy to explain and act on.

## Metric score

Each metric starts at `100` and loses points for these gaps:

| Check | Deduction | Why it matters |
|---|---:|---|
| `tier: V0` | -10 | A V0 metric may change definition mid-quarter, so trends are unreliable. This adds to any other gap. |
| missing `tier` | -10 | Same size as V0, so leaving the tier out never beats declaring it. |
| missing `accountable` or `responsible` | -5 | No owner means slower debugging, weaker follow-up and a metric that outlives its usefulness. |
| missing SQL (default, no `implementation_type`) | -5 | Without query logic nobody can reproduce or inspect the metric. |
| missing SQL with `implementation_type: v0_proxy` | -3 | SQL is deferred while the proxy settles, so the gap is temporary by design. |
| missing SQL with `implementation_type: spreadsheet`/`notebook`/`dashboard`/`other` | -12 | The metric doesn't live in a query engine. The gap is structural, not temporary. |
| missing tests | -5 | Without basic checks, breakage stays hidden until it shows up in a dashboard. |
| missing `description` | -3 | Readers have to guess intent from the name. |
| missing `grain` | -2 | Readers can't tell what one row is, so aggregation is ambiguous. |
| missing `unit` | -2 | Is 0.12 a ratio, a percent or a count? |

Only one of the three missing-SQL deductions fires, chosen by `implementation_type` (see [the missing SQL split](#the-missing-sql-split--3---5---12)).

```text
metric_score = clamp(
    base_score
    - tier_deduction             # v0_tier, or missing_tier
    - missing_accountable_deduction
    - sql_deduction              # one of: missing_sql | missing_sql_temporary | missing_sql_structural
    - missing_tests_deduction
    - missing_description_deduction
    - missing_grain_deduction
    - missing_unit_deduction,
    0,
    100
)
```

The default base score is `100`. This sum is the `uncapped_score`. The score the app shows applies the caps below.

### Caps for a missing owner, SQL or tests

A metric needs an owner, SQL and tests to be decision-ready. Deductions alone do not enforce that (three gaps of -5 still leave 85), so the score has a ceiling:

| Missing from owner, SQL, tests | Highest score | Band |
|---|---:|---|
| one | 79 | Usable with caution |
| two | 59 | Early/fragile |
| all three | 39 | Not safe for decisions |

Each ceiling is one point under a band threshold, so it follows the thresholds if you change them.

What counts:

- Owner: a non-blank `accountable` or `responsible` string.
- SQL: a mapping with a `value` query, or both `numerator` and `denominator`. Text that still contains `...` is a placeholder and counts as missing.
- Tests: a list with at least one entry.

The check is for presence. SQL is not parsed or run, and a test entry is not executed.

The studies in `analysis/` use `uncapped_score`, so the caps do not change their published figures.

## Why these weights

The deductions reflect relative risk.

### V0 tier: -10

Second to structural missing SQL (-12), and level with a missing tier, because instability adds to every other gap. A V0 metric can change definition mid-quarter, so even with SQL and tests today, last month's number may not compare with this month's. The -10 is for lost comparability over time, not current completeness.

### Missing owner, SQL or tests: -5 each, plus the cap

Three independent failure modes, weighted equally:

- No owner: the metric may be right today but breaks when upstream tables change and nobody knows they should update it.
- No SQL: the number can't be reproduced, audited or handed to another team.
- No tests: without basic checks (not_null, range bounds), breakage is found in a board deck instead of a pipeline alert.

None dominates. A metric with SQL but no owner is as risky as one with an owner but no SQL. The -5 orders metrics within a band. The cap decides the band.

### Missing description, grain or unit: -3, -2, -2

Softer deductions. They penalise metrics that are harder to read or maintain without blocking an otherwise sound pack. A metric with SQL, tests and an owner but no description is still usable; new teammates just need longer to understand it. Missing intent (-3) is a bigger reading risk than missing formatting metadata (-2).

### The missing SQL split: -3 / -5 / -12

One `missing_sql = -5` was too coarse for two different situations:

- Temporary: a V0 proxy where the team hasn't written SQL yet on purpose ("we'll add it once the definition settles"). A soft gap, because the metric is tagged as work in progress.
- Structural: no SQL because the metric isn't in a query engine at all (a spreadsheet pipeline, an undocumented notebook, a black-box dashboard calculation). Not temporary, and hard to review independently.

The optional `implementation_type` field tells them apart:

| `implementation_type` | Deduction | Gap code | Reason |
|---|---:|---|---|
| (absent) | -5 | `missing_sql` | Default, compatible with existing packs |
| `v0_proxy` | -3 | `missing_sql_temporary` | Temporary by design |
| `spreadsheet` / `notebook` / `dashboard` / `other` | -12 | `missing_sql_structural` | Can't be reviewed |

Older packs without `implementation_type` get the -5 default. Analysts who want the stronger signal declare the type.

## Weight sensitivity (Monte Carlo)

The weights are set by judgment, not derived, so the fair question is how much the results depend on them. [`analysis/bayesian_robustness.ipynb`](analysis/bayesian_robustness.ipynb) draws every weight 2000 times (seed 42) from a Beta distribution centred on its default, rescores 27 synthetic packs, and compares each draw with the default weights. The 90% range is about 6.4 to 13.6 for a 10-point weight, 2.2 to 8.4 for a 5-point one and 0.4 to 4.5 for a 2-point one.

| Measure, per draw, on the uncapped score | Result |
|---|---:|
| Spearman correlation with the default-weight scores, median | 0.99 |
| Spearman correlation, 5th percentile | 0.978 |
| Share of packs that change band, mean | 5.0% |
| Share of packs that change band, 95th percentile | 18.5% |

The numbers are in [`analysis/weight_sensitivity.json`](analysis/weight_sensitivity.json) and a test recomputes them.

What this does not show:

- Whether the weights are right. A weight far outside its range is never drawn.
- Anything about the caps, which are rules and were not varied. The bands counted here come from the uncapped score, so they are not always the bands the app shows.
- How real packs behave. All 27 are synthetic.
- Agreement with human judgment. The next section is a first, weak look at that.

### `pack_floor_weight` sensitivity

How the pack score moves with `pack_floor_weight` for a two-metric pack scoring `[100, 85]`. Both metrics are decision-ready, so no cap applies. The weight sensitivity study does not vary this setting.

| pack_floor_weight | Pack score | Meaning |
|---|---|---|
| 0.0 | 92.50 | Plain average, ignores the weakest metric |
| 0.1 | 91.75 | |
| 0.2 | 91.00 | |
| 0.3 | 90.25 | Default: 70% average, 30% floor |
| 0.4 | 89.50 | |
| 0.5 | 88.75 | Close to 50/50 |
| 1.0 | 85.00 | Pack score equals the weakest metric |

The default 0.3 is conservative. A pack is often used as one decision surface, and one fragile metric can distort the story in ways an average hides. Full minimum (1.0) overpunishes packs where one metric is a deliberate V0 proxy and the rest are production-ready.

## Calibration findings

Exploratory: I built the tool and ranked the packs, with one language model as second rater. Not blind, and fitted on the same 27 packs.

[`analysis/weight_calibration.ipynb`](analysis/weight_calibration.ipynb) fits weights to the average of my two rankings and the model's ranking, using ridge regression (positive weights) on gap counts per metric. It compares against the uncapped score.

| Direction in the fit | Default | Fitted, roughly | Status |
|---|---|---|---|
| `missing_sql` weighs more | -5 | -10 | Magnitude not shipped. The structural split (above) shipped. |
| `tier_v0` weighs less | -10 | -5 to -6 | Not shipped |
| `missing_owner` weighs more | -5 | -7.5 | Not shipped |

Why the magnitudes have not shipped:

- The fit is scored on the data it was fitted to, so its better agreement says little about new packs.
- Two raters, one of them the author and one a language model that reasons in a similar way.
- The packs are synthetic.
- The two saved weight files (`calibration_results.json` and `fitted_weights.json`) disagree on some values, and the fitting script is not in the repo.

## Pack score

The pack score blends the average metric score with the weakest one:

```text
pack_score = (1 - pack_floor_weight) * average_metric_score
           + pack_floor_weight * min_metric_score
```

Metrics with `status: deprecated` are left out of both figures while any other metric exists.

With the default `pack_floor_weight = 0.3`, that is 70% average quality and 30% weakest-metric floor. A pack is often one decision surface, and a plain average hides a single fragile metric too easily.

A pack is decision-ready only if every active metric is. If any metric that is not `deprecated` scores under 80, the pack score is capped at 79 and the app names the weakest one. So a pack is never labelled above its best metric.

## Bands

Thresholds come from [mmf/config.py](mmf/config.py):

| Range | Label | Usually means | Safe for |
|---|---|---|---|
| `80-100` | Decision-ready | Owner, SQL and tests all present, and the other gaps are small. A V0 tier alone does not block it. | Dashboards in regular reviews, target tracking, decisions needing a stable definition |
| `60-79` | Usable with caution | One of owner, SQL or tests is missing, or several smaller gaps add up. Fine for direction, review it before it becomes a commitment metric. | Exploration, trend monitoring, forming hypotheses |
| `40-59` | Early/fragile | Two of owner, SQL and tests are missing. More a draft signal than an operating metric. | Prototypes, early exploration |
| `0-39` | Not safe for decisions | Owner, SQL and tests are all missing | Nothing yet. Fix owner, SQL and tests first. |

## Worked examples

### 1. Fully defined V1 metric

```yaml
id: active_accounts
name: Active Accounts
description: Daily active accounts with at least one qualifying event.
tier: V1
accountable: Growth Team
grain: account_day
unit: count
sql:
  value: |
    SELECT COUNT(DISTINCT account_id) FROM account_activity
tests:
  - type: not_null
```

Score: `100`.

### 2. V0 proxy with no SQL or tests

```yaml
id: support_ticket_ratio
name: Support Ticket Ratio
tier: V0
responsible: Customer Success
```

Uncapped: `100 - 10 - 5 - 5 - 3 - 2 - 2 = 73`. Score: `59`. It has an owner but no SQL and no tests, so two of the three are missing.

### 3. Mixed pack

Metric scores `[100, 85]`, so the average is 92.5 and the minimum is 85:

```text
pack_score = 0.7 * 92.5 + 0.3 * 85 = 90.25
```

This is why a pack can score below its average when most metrics look strong.

With scores `[100, 59]` the blend is `73.35`. With `[100, 100, 100, 79]` the blend is `90.03`, but one metric is not ready, so the pack score is `79`.

### 4. The SQL split in action

Example 2, now declared as a `v0_proxy`:

```yaml
id: support_ticket_ratio
name: Support Ticket Ratio
tier: V0
responsible: Customer Success
implementation_type: v0_proxy
```

```text
100 - 10 (V0) - 3 (missing_sql_temporary) - 5 (tests) - 3 (desc) - 2 (grain) - 2 (unit) = 75
score = 59 (no SQL and no tests)
```

Declaring the proxy softens the SQL gap by 2 points in the uncapped score, from 73 to 75. The band does not move: missing SQL is still missing.

Compare a metric with an owner, tests, description, grain and unit that lives in a spreadsheet:

```yaml
id: weekly_ticket_ratio
name: Weekly Ticket Ratio
description: Weekly ratio of tickets to active accounts.
grain: account_week
unit: ratio
responsible: Customer Success
implementation_type: spreadsheet
tests:
  - type: not_null
```

```text
100 - 12 (missing_sql_structural) = 88
score = 79 (no SQL)
```

Otherwise well defined. The -12 reflects that a spreadsheet is hard to review outside the spreadsheet. Without SQL it is usable with caution, not decision-ready.

## Validation vs scoring

Validation checks some things that don't change the score: missing or unknown `schema_version`, missing `requires`, missing metric `name`, duplicate ids and fields of the wrong type. So a pack can validate with warnings and still score well, and not every validation issue is a deduction.

A field of the wrong type is reported as an error and never improves the score.

## Suggestions

Suggestions come from the scored output and the metric definitions. The scorer emits these gaps:

| Gap | When |
|---|---|
| `tier_v0` | Tier is V0 |
| `missing_tier` | No tier |
| `deprecated_status` | `status: deprecated` (reported, not deducted) |
| `missing_accountable` | No owner |
| `missing_sql` | No SQL, no `implementation_type` |
| `missing_sql_temporary` | No SQL, `implementation_type: v0_proxy` |
| `missing_sql_structural` | No SQL, `implementation_type` is `spreadsheet`, `notebook`, `dashboard` or `other` |
| `missing_tests` | No tests |
| `missing_description` | No description |
| `missing_grain` | No grain |
| `missing_unit` | No unit |

Exactly one `missing_sql*` gap fires per metric without SQL.

## Configuration

Defaults live in [mmf/config.py](mmf/config.py):

```python
ScoringConfig(
    base_score=100,
    deductions={
        "v0_tier": 10,
        "missing_accountable": 5,
        "missing_sql": 5,              # default when implementation_type is not set
        "missing_sql_temporary": 3,    # v0_proxy
        "missing_sql_structural": 12,  # spreadsheet | notebook | dashboard | other
        "missing_tests": 5,
        "missing_description": 3,
        "missing_grain": 2,
        "missing_unit": 2,
        "missing_tier": 10,
    },
    thresholds={
        "decision_ready": 80,
        "usable_with_caution": 60,
        "early_fragile": 40,
    },
    pack_floor_weight=0.3,
)
```

If you change them:

1. Update the tests.
2. Update this document.
3. Check the app labels and band descriptions.
4. Rerun `python analysis/run_analysis.py` and check the sensitivity numbers.

## Current limits

No deduction today for deprecated status or missing upstream dependencies (`requires`). A deprecated metric is left out of the pack score while any other metric exists.

The three weight changes from the calibration study (`missing_sql` to about -10, `tier_v0` to about -5, `missing_accountable` to about -7.5) are on hold until a larger rater pool exists. They don't affect scoring now; they are recorded so the next study starts from a clear list of what was considered and deferred.
