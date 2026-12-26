# V2 scoring methodology: vertical measurement readiness

Status: implemented in `mmf/vertical_scoring.py`, except the optional 0 to 100 composite, which is deferred (see below). Related: [V2_SCHEMA.md](V2_SCHEMA.md), [PRD](PRD_v2_product_measurement_readiness.md), [SCORING_METHODOLOGY.md](../SCORING_METHODOLOGY.md) (v1).

The v2 scoring logic, precise enough to reproduce by hand. As in v1, if this doc and the code disagree, the code wins.

## Scope

v2 works on a measurement graph (metrics, decisions, OKRs, guardrails, instrumentation) and reports how ready a vertical's measurement system is to support recurring decisions.

It measures whether the system is documented and structured to support decisions, not whether decisions are actually made that way (PRD P4). Evidence fields (`decision_log_exists`, `last_reviewed`) count for more than self-declared links. The product never claims to observe behaviour from a static pack.

No rule reads a target number of OKRs, KPIs or metrics (PRD P1). Role clarity, ownership and linkage are shares, so the number of items is their denominator. Problems are counted instead: orphans, missing roles, unlinked decisions.

## Two layers

| Layer | Question | Output |
|---|---|---|
| L1: metric readiness | Is this metric structurally ready? | 0 to 100 per metric (same as v1) |
| L2: vertical readiness | Can this vertical support recurring decisions? | Decision-ready fraction, 8 dimension bands, overall band |

### Layer 1

The v1 model: each metric starts at 100 and loses points for structural gaps (tier V0 or no tier, missing owner, SQL, tests, description, grain, unit). A missing owner, SQL or tests also caps the score, and `pack_floor_weight` blends the metrics into a pack score. Deprecated metrics are left out of the pack score while any other metric exists. See [SCORING_METHODOLOGY.md](../SCORING_METHODOLOGY.md). v2 metrics use the same code.

## Layer 2: vertical readiness

Built up from decisions, not as a weighted average of dimensions.

### Step 1: decision readiness

A metric is trusted for gating decisions if its capped L1 score is decision-ready (80). The caps mean that needs an owner, SQL and tests. That bar is deliberately higher than the 60 "usable" cutoff, and it settles PRD open question Q3.

A decision is risk-bearing if `decision_type` is one of `rollout`, `launch`, `ranking_change`, `pricing_change`, `default_change` or `deprecation`, or cannot be read. Others (`prioritization`, `investment`, `monitoring` and so on) don't need a guardrail.

For each decision `d`:

```text
blockers  = d.required_metrics is empty
            or a required or guardrail id is not defined in metrics[]
            or a required metric is not trusted
            or a required metric depends on a missing event

cautions  = a required metric depends on a partial or undeclared event
            or a required or guardrail metric names no event in depends_on
            or a guardrail is not trusted
            or a required or guardrail metric has status deprecated
            or a guardrail depends on an event that is not complete
            or d is risk-bearing and has no guardrail
            or operating rhythm is Weak

status(d) = NOT_READY if blockers, else USABLE_WITH_CAUTION if cautions, else READY
```

An event is declared in `instrumentation` and linked to metrics by `metrics[].depends_on`. A `depends_on` id with no entry is undeclared. A metric that names no event cannot be called instrumented, so its decisions are at most usable with caution. A missing event that no metric depends on gets a validator warning and changes no status.

Authored high or critical debt that touches a decision is named in its reasons. It never changes a status.

### Step 2: headline

> N of M key decisions are decision-ready.

The main number. It counts decisions (allowed by P1), never metrics. The decision statuses map to a band:

| Decisions | Fraction band |
|---|---|
| All ready | Decision-ready |
| None not ready, or at least half ready | Usable with caution |
| At least one not ready, fewer than half ready, not all blocked | Fragile |
| All not ready | Not ready for recurring decisions |
| No decisions defined | Not assessed |

The page, brief and exports show how many of the eight areas were assessed next to the band.

### Step 3: eight dimensions

Each dimension gets an ordinal band (`Strong`, `Partial`, `Weak`, `Not assessed`) with a documented rule. No 0 to 5 averaging. A dimension without inputs is Not assessed (P5), never scored 0.

| # | Dimension | Rule |
|---|---|---|
| 1 | Decision coverage & linkage | With `R` the share of decisions ready: `Weak` if any decision points to an undefined metric. Else `Strong` if `R ≥ 0.8`, `Partial` if `R ≥ 0.5` or no decision is not ready, else `Weak`. Not assessed without `decisions`. |
| 2 | Metric definition quality | From the capped L1 pack score: `Strong` at 80 or more, `Partial` at 60 or more, else `Weak`. Names the weakest metric that is not decision-ready. |
| 3 | Portfolio role clarity | `Strong` if every metric has a `role`, there are no orphans and at least one `primary_metric`. `Partial` if at least 80% have roles and at most 20% are orphaned. Else `Weak`. An orphan links to no decision and no OKR. A metric with role `diagnostic` or `diagnostic_metric` is never an orphan. Not assessed without roles (L0). |
| 4 | Guardrail coverage | Over risk-bearing decisions: `Strong` if all have a guardrail, `Partial` if at least 50% do, else `Weak`. Not assessed without risk-bearing decisions. |
| 5 | Instrumentation readiness | Counts only events some metric names in `depends_on`. `Weak` if any of them is `missing`. `Partial` if any is partial (any other status) or undeclared, or a metric used by a decision names no event. Else `Strong`. Not assessed without `instrumentation` and `depends_on`, or when no metric names an event and no decision uses a metric. |
| 6 | Ownership clarity | `Strong` if all metrics and decisions have owners. `Partial` at 80% or more. Else `Weak`. |
| 7 | Operating rhythm | `Strong` if `review_cadence` is set and there is `decision_log_exists: true` or a recorded `last_reviewed` date. The age of the date is not checked. `Partial` with cadence only. `Weak` with neither. Not assessed without `operating_model`. |
| 8 | Strategy / OKR linkage | Two shares: primary and supporting metrics linked to a defined OKR, and key results that resolve to a defined metric. `Strong` if both exist and are at least 0.8. `Partial` if either is at least 0.5. Else `Weak`. Not assessed without `okrs`, or when both shares are empty. |

Debt isn't its own dimension. That would double count. Derived debt describes the same gaps the rules above read, and authored debt is listed without changing anything (P4).

### Step 4: overall band

Bands from best to worst: `Decision-ready`, `Usable with caution`, `Fragile`, `Not ready for recurring decisions`. These names differ from the metric-level bands on purpose, so a metric score and a vertical score can't be confused.

The overall band is the worst of the fraction band and every dimension cap. It is also at most Usable with caution while any active metric is not decision-ready.

| Weak dimension | Caps overall at |
|---|---|
| Decision coverage & linkage | Fragile |
| Metric definition quality | Fragile |
| Instrumentation readiness | Fragile |
| Portfolio role clarity | Usable with caution |
| Guardrail coverage | Usable with caution |
| Operating rhythm | Usable with caution |
| Ownership clarity | Usable with caution |
| Strategy / OKR linkage | Usable with caution |

`Strong`, `Partial` and `Not assessed` dimensions don't cap anything.

```text
overall_band = min( fraction_band, *[cap(dim) for dim in dimensions if band(dim) == Weak],
                    "Usable with caution" if any active metric is not decision-ready )
```

### Optional 0 to 100 composite (deferred)

A single 0 to 100 number may come later, labelled directional, and only with a sensitivity check (in `analysis/`) showing the band order is stable under reasonable threshold changes. The v1 weight sensitivity study does not cover this. It will never be the headline. Until then the headline is the fraction plus the bands.

## Measurement debt

### Derived (default, PRD P2)

Worked out from the graph, not written by hand:

| Condition | Debt type | Default severity |
|---|---|---|
| Metric linked to no decision and no OKR (orphan), unless its role is diagnostic | `decision_linkage` | medium |
| Metric linked to an OKR but no decision, unless its role is diagnostic | `decision_linkage` | low |
| Decision names no required metric | `decision_linkage` | high |
| Decision points to an undefined metric | `decision_linkage` | high |
| Metric missing SQL or tests | `definition` / `testing` | medium / low, high if a decision requires it |
| Metric missing owner | `ownership` | medium, high if a decision requires it |
| Event not complete, or named in `depends_on` with no entry | `instrumentation` | medium (high if missing) |
| Risk-bearing decision with no guardrail | `operating_rhythm` | medium |
| OKR key result with no resolvable metric | `strategy_linkage` | low |
| `operating_model` with no `review_cadence` | `operating_rhythm` | medium |
| Metric used by a decision names no event in `depends_on` | `instrumentation` | medium |
| Decision uses a deprecated metric | `definition` | medium |

With the default config, every decision that is not ready has at least one derived item.

### Authored

Only for what the graph can't see. Authored debt never changes a status, dimension or band: disclosing a known problem must never score worse than hiding it (P4).

### Ordering

Debt that leaves a decision not ready comes first. Then `(severity desc, type asc, id asc)`, a total order, so the same input always gives the same top N (PRD P6). The top 3 appear in the one-page brief.

## Determinism

Same input, same output. Every sort has an explicit secondary key (ids). No randomness and no model calls in scoring.

## Designed-case regression test

A unit test on three public sample packs. The packs were written to produce these results under the rules above, so it shows that the rules still do what they were designed to do. It is not evidence that the score predicts anything.

| Pack | Decisions ready | Overall band | Definition quality | Designed weak dimension(s) | Signature debt |
|---|---|---|---|---|---|
| `onboarding_measurement_ready` | 2 / 2 | Decision-ready | Strong | none | nothing above `low` |
| `collaboration_portfolio_design` | 2 / 2 | Usable with caution | Strong | Portfolio role clarity | `decision_linkage`: `comment_volume` and `mentions_per_user` orphaned |
| `search_decision_gap` | 0 / 2 | Fragile | Strong | Decision coverage & linkage; also Guardrail coverage, Operating rhythm | `decision_linkage`: `ship_search_ranking_change` points to undefined `query_understanding_score` |

### Must hold

1. The bands rank strictly: onboarding `Decision-ready`, collaboration `Usable with caution`, search `Fragile`.
2. The designed weakness shows: collaboration has Portfolio role clarity `Weak`, search has Decision coverage & linkage `Weak`, and onboarding has no `Weak` dimension.
3. Strength is kept: all three rate Metric definition quality `Strong`. Good metrics alone don't make a system decision-ready; what separates them is the system around the metrics, not the metrics or their count.
4. Each non-healthy pack's signature debt is in its top 3 by id.

If an assertion fails after a rules change, either the rules or the packs are wrong. Fix one; never quietly re-baseline.

### What it does not show

It does not show that the rules are correct, or that real teams make worse decisions when a band is lower. No real pack has been rated by anyone else.
