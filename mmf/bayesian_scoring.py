"""Weight sensitivity (Monte Carlo) for metric-pack scoring.

The scorer in ``mmf.scoring`` uses fixed deduction weights (-10 for a V0 tier,
-5 for missing SQL, and so on). Nobody measured them. This module draws the
weights at random around those values and reports how far pack scores, the
pack ranking and the pack bands move.

It reads ``uncapped_score``, the plain sum of deductions. The caps for a
missing owner, SQL or tests are rules, not weights, so they are left out.

Sampling

Each deduction weight w_k is a scaled Beta draw:

    w_k ~ Beta(alpha_k, beta_k) * SCALE

with SCALE = 20, alpha_k + beta_k = CONCENTRATION = 20 and mean equal to the
default weight. The 90% range is about 6.4 to 13.6 for the 10-point weight,
2.2 to 8.4 for a 5-point one and 0.4 to 4.5 for a 2-point one.

Limits

This shows sensitivity to the weights inside those ranges. It does not show
that the weights are right, that the ranking matches human judgment, or
anything about real packs: the 27 packs used in ``analysis/`` are synthetic.

Dependencies

numpy, an analysis-path requirement (see requirements-dev.txt). The rest of
the ``mmf`` package does not need it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Sequence

import numpy as np

from .config import ScoringConfig, load_config
from .scoring import ScoreResult, score_pack

# Sampling constants, kept apart from ScoringConfig so the two can change alone.
SCALE = 20.0
CONCENTRATION = 20.0


@dataclass
class BayesianMetricScore:
    """Spread of one metric's score across the weight draws."""

    metric_id: str
    name: str
    tier: str | None
    status: str
    point_estimate: float  # mean across draws
    ci_lower: float
    ci_upper: float
    std: float
    gaps: List[str]


@dataclass
class BayesianScoreResult:
    """Spread of one pack's score across the weight draws."""

    point_estimate: float
    ci_lower: float
    ci_upper: float
    std: float
    rule_based_score: float  # for reference / divergence tracking
    metric_scores: List[BayesianMetricScore]
    n_samples: int
    ci_level: float


def _beta_params_for_weight(weight: float) -> tuple[float, float]:
    """Return (alpha, beta) for a Beta distribution centred on weight / SCALE.

    The total concentration is fixed at CONCENTRATION so every deduction
    is drawn the same way.
    """
    mean = weight / SCALE
    # Clamp to (0, 1) with a small margin so Beta params stay positive.
    mean = min(max(mean, 1e-6), 1.0 - 1e-6)
    alpha = mean * CONCENTRATION
    beta = (1.0 - mean) * CONCENTRATION
    return alpha, beta


def _sample_weights(
    base_config: ScoringConfig,
    n_samples: int,
    rng: np.random.Generator,
) -> Dict[str, np.ndarray]:
    """Draw n_samples weight vectors, one entry per deduction key.

    Returns a dict mapping deduction_key -> array of shape (n_samples,).
    """
    sampled: Dict[str, np.ndarray] = {}
    for key, weight in base_config.deductions.items():
        alpha, beta = _beta_params_for_weight(float(weight))
        draws = rng.beta(alpha, beta, size=n_samples) * SCALE
        sampled[key] = draws
    return sampled


def _score_pack_with_weights(
    pack: Mapping[str, Any],
    base_config: ScoringConfig,
    weight_sample: Dict[str, float],
) -> ScoreResult:
    """Score the pack using one sampled weight vector.

    Builds a fresh ScoringConfig for each sample so that mutation of
    shared state is impossible. This is the hot path, so we keep
    allocations minimal: only a new deductions dict per sample.
    """
    sampled_config = ScoringConfig(
        base_score=base_config.base_score,
        deductions={k: float(v) for k, v in weight_sample.items()},
        thresholds=dict(base_config.thresholds),
        pack_floor_weight=base_config.pack_floor_weight,
    )
    return score_pack(pack, config=sampled_config)


def score_pack_bayesian(
    pack: Mapping[str, Any],
    n_samples: int = 2000,
    ci_level: float = 0.90,
    seed: int = 42,
    config: ScoringConfig | None = None,
) -> BayesianScoreResult:
    """Return the spread of one pack's uncapped score under drawn weights.

    Parameters
    ----------
    pack
        The metric pack to score.
    n_samples
        Number of weight draws.
    ci_level
        Share of draws inside ``ci_lower`` to ``ci_upper``.
    seed
        RNG seed for reproducibility.
    config
        Base scoring config. Defaults to load_config() output.

    Returns
    -------
    BayesianScoreResult for the pack and each metric, with the default-weight
    uncapped score in ``rule_based_score``.
    """
    if config is None:
        config = load_config()

    rng = np.random.default_rng(seed)
    weight_samples = _sample_weights(config, n_samples, rng)

    # Pack-level draws
    pack_scores = np.empty(n_samples)
    # Per-metric draws: we need the metric list in stable order.
    metrics_in_pack = [m for m in (pack.get("metrics") or []) if isinstance(m, dict)]
    metric_score_draws: Dict[str, np.ndarray] = {
        m.get("id", f"unknown_{i}"): np.empty(n_samples)
        for i, m in enumerate(metrics_in_pack)
    }
    # Also keep metric_id -> dataclass fields that don't vary across samples
    metric_meta: Dict[str, Dict[str, Any]] = {}

    for i in range(n_samples):
        w = {k: weight_samples[k][i] for k in weight_samples}
        result = _score_pack_with_weights(pack, config, w)
        pack_scores[i] = result.uncapped_score
        for ms in result.metric_scores:
            if ms.metric_id in metric_score_draws:
                metric_score_draws[ms.metric_id][i] = ms.uncapped_score
            if ms.metric_id not in metric_meta:
                metric_meta[ms.metric_id] = {
                    "name": ms.name,
                    "tier": ms.tier,
                    "status": ms.status,
                    "gaps": ms.gaps,
                }

    alpha = (1 - ci_level) / 2
    q_lo = alpha
    q_hi = 1 - alpha

    rule_based = score_pack(pack, config=config).uncapped_score

    metric_results = []
    for mid, draws in metric_score_draws.items():
        meta = metric_meta.get(mid, {})
        metric_results.append(
            BayesianMetricScore(
                metric_id=mid,
                name=meta.get("name", "Unnamed metric"),
                tier=meta.get("tier"),
                status=meta.get("status", "active"),
                point_estimate=float(np.mean(draws)),
                ci_lower=float(np.quantile(draws, q_lo)),
                ci_upper=float(np.quantile(draws, q_hi)),
                std=float(np.std(draws)),
                gaps=meta.get("gaps", []),
            )
        )

    return BayesianScoreResult(
        point_estimate=float(np.mean(pack_scores)),
        ci_lower=float(np.quantile(pack_scores, q_lo)),
        ci_upper=float(np.quantile(pack_scores, q_hi)),
        std=float(np.std(pack_scores)),
        rule_based_score=rule_based,
        metric_scores=metric_results,
        n_samples=n_samples,
        ci_level=ci_level,
    )


def weight_sensitivity(
    packs: Sequence[Mapping[str, Any]],
    n_samples: int = 2000,
    seed: int = 42,
    config: ScoringConfig | None = None,
) -> Dict[str, float]:
    """How far the pack ranking and pack bands move when the weights move.

    For each draw, every pack is scored with the same drawn weights. The draw
    gives one Spearman correlation against the default-weight scores, and one
    share of packs whose band differs from their default-weight band. Both use
    the uncapped score.
    """
    if config is None:
        config = load_config()
    samples = _sample_weights(config, n_samples, np.random.default_rng(seed))

    def scores(cfg: ScoringConfig) -> np.ndarray:
        return np.array([score_pack(p, config=cfg).uncapped_score for p in packs])

    base = scores(config)
    base_bands = [config.get_threshold_label(s) for s in base]
    rho = np.empty(n_samples)
    moved = np.empty(n_samples)
    for i in range(n_samples):
        drawn_config = ScoringConfig(
            base_score=config.base_score,
            deductions={k: float(v[i]) for k, v in samples.items()},
            thresholds=dict(config.thresholds),
            pack_floor_weight=config.pack_floor_weight,
        )
        drawn = scores(drawn_config)
        rho[i] = np.corrcoef(_ranks(base), _ranks(drawn))[0, 1]
        moved[i] = np.mean(
            [config.get_threshold_label(s) != b for s, b in zip(drawn, base_bands)]
        )

    return {
        "n_packs": len(packs),
        "n_samples": n_samples,
        "seed": seed,
        "spearman_median": round(float(np.median(rho)), 3),
        "spearman_p5": round(float(np.quantile(rho, 0.05)), 3),
        "band_change_share_mean": round(float(np.mean(moved)), 3),
        "band_change_share_p95": round(float(np.quantile(moved, 0.95)), 3),
    }


def _ranks(values: np.ndarray) -> np.ndarray:
    """Ranks with ties averaged, as Spearman needs."""
    _, inverse, counts = np.unique(values, return_inverse=True, return_counts=True)
    return (np.cumsum(counts) - (counts - 1) / 2)[inverse]
