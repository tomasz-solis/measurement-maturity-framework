"""Weight sensitivity (Monte Carlo) for measurement-maturity-framework.

Outputs
-------
analysis/weight_sensitivity.json
    The published numbers. Committed, and checked by a test.
analysis/outputs/synthetic_summary.csv
    Per pack: default-weight uncapped score, mean and range across draws.
analysis/outputs/divergence_table.csv
    Packs where |mean - default| is largest.
analysis/outputs/score_distributions.png
    Score histograms for selected packs.
analysis/outputs/ci_width_vs_gap_count.png
    Range width against total gap count.
analysis/outputs/default_vs_mean_scatter.png
    Default-weight score against the mean across draws.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from mmf.bayesian_scoring import score_pack_bayesian, weight_sensitivity  # noqa: E402
from mmf.scoring import score_pack  # noqa: E402

FIXTURES = REPO_ROOT / "tests" / "fixtures" / "synthetic_packs"
OUTPUTS = REPO_ROOT / "analysis" / "outputs"
OUTPUTS.mkdir(exist_ok=True, parents=True)

N_SAMPLES = 3000
SEED = 42
CI_LEVEL = 0.90
SENSITIVITY_SAMPLES = 2000
SENSITIVITY_PATH = REPO_ROOT / "analysis" / "weight_sensitivity.json"


def _count_gaps(pack: dict) -> int:
    """Return the total number of gaps across all metrics in the pack."""
    total = 0
    for m in pack.get("metrics", []):
        score = score_pack({"metrics": [m]}).metric_scores[0]
        total += len(score.gaps)
    return total


def build_summary() -> pd.DataFrame:
    """Score every synthetic pack under both methods and return a summary frame."""
    rows = []
    for path in sorted(FIXTURES.glob("*.yaml")):
        with path.open() as f:
            pack = yaml.safe_load(f)
        r = score_pack_bayesian(pack, n_samples=N_SAMPLES, seed=SEED, ci_level=CI_LEVEL)
        rows.append(
            {
                "pack": path.stem,
                "n_metrics": len(pack.get("metrics", [])),
                "total_gaps": _count_gaps(pack),
                "rule_based": r.rule_based_score,
                "mean_score": r.point_estimate,
                "ci_lower": r.ci_lower,
                "ci_upper": r.ci_upper,
                "ci_width": r.ci_upper - r.ci_lower,
                "std": r.std,
                "divergence": r.point_estimate - r.rule_based_score,
            }
        )
    return pd.DataFrame(rows).sort_values("rule_based", ascending=False).reset_index(drop=True)


def write_sensitivity() -> dict:
    """Compute the published sensitivity numbers and save them."""
    packs = [
        yaml.safe_load(path.read_text(encoding="utf-8"))
        for path in sorted(FIXTURES.glob("*.yaml"))
    ]
    result = weight_sensitivity(packs, n_samples=SENSITIVITY_SAMPLES, seed=SEED)
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    SENSITIVITY_PATH.write_text(text, encoding="utf-8", newline="\n")
    return result


def plot_scatter(summary: pd.DataFrame, out_path: Path) -> None:
    """Scatter of default-weight score against the mean across draws."""
    fig, ax = plt.subplots(figsize=(7, 6))
    ax.errorbar(
        summary["rule_based"],
        summary["mean_score"],
        yerr=[
            summary["mean_score"] - summary["ci_lower"],
            summary["ci_upper"] - summary["mean_score"],
        ],
        fmt="o",
        capsize=3,
        alpha=0.7,
        color="#0277bd",
        ecolor="#90caf9",
    )
    lims = [summary["rule_based"].min() - 3, 102]
    ax.plot(lims, lims, "--", color="gray", alpha=0.5, label="y = x")
    ax.set_xlabel("Default-weight score (uncapped)")
    ax.set_ylabel("Mean across draws (with 90% range)")
    ax.set_title("Default weights against drawn weights, synthetic packs")
    ax.set_xlim(lims)
    ax.set_ylim(lims)
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(out_path, dpi=120)
    plt.close(fig)


def plot_ci_width_vs_gaps(summary: pd.DataFrame, out_path: Path) -> None:
    """Range width as a function of total gap count in the pack."""
    fig, ax = plt.subplots(figsize=(7, 5))
    ax.scatter(summary["total_gaps"], summary["ci_width"], color="#0277bd", alpha=0.7)
    ax.set_xlabel("Total gaps across all metrics in pack")
    ax.set_ylabel("90% range width (score points)")
    ax.set_title("Score spread against gap count")
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(out_path, dpi=120)
    plt.close(fig)


def plot_distributions(
    selected_packs: list[str],
    out_path: Path,
) -> None:
    """Small multiples showing score histograms for selected packs."""
    fig, axes = plt.subplots(1, len(selected_packs), figsize=(4 * len(selected_packs), 4), sharey=True)
    if len(selected_packs) == 1:
        axes = [axes]
    for ax, name in zip(axes, selected_packs):
        with (FIXTURES / f"{name}.yaml").open() as f:
            pack = yaml.safe_load(f)
        # Draw raw samples by running many small batches - reuse seeded sampler
        # For density plotting we need the raw draws, so call the lower-level
        # machinery directly.
        from mmf.bayesian_scoring import _sample_weights, _score_pack_with_weights
        from mmf.config import load_config

        config = load_config()
        rng = np.random.default_rng(SEED)
        samples = _sample_weights(config, N_SAMPLES, rng)
        draws = np.empty(N_SAMPLES)
        for i in range(N_SAMPLES):
            w = {k: samples[k][i] for k in samples}
            draws[i] = _score_pack_with_weights(pack, config, w).uncapped_score

        rule_based = score_pack(pack).uncapped_score
        ax.hist(draws, bins=40, color="#0277bd", alpha=0.6, density=True)
        ax.axvline(rule_based, color="red", linestyle="--", label=f"default = {rule_based:.1f}")
        ax.axvline(np.mean(draws), color="black", linestyle="-", alpha=0.6, label=f"mean = {np.mean(draws):.1f}")
        ax.set_title(name, fontsize=10)
        ax.set_xlabel("Pack score")
        ax.legend(fontsize=8)
        ax.grid(alpha=0.3)
    axes[0].set_ylabel("Density")
    fig.suptitle("Pack scores under drawn weights", y=1.02)
    fig.tight_layout()
    fig.savefig(out_path, dpi=120, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    """Run the full analysis and save all outputs."""
    print(f"Weight sensitivity on {len(list(FIXTURES.glob('*.yaml')))} synthetic packs")
    print(json.dumps(write_sensitivity(), indent=2, sort_keys=True))
    print()

    summary = build_summary()
    summary.to_csv(OUTPUTS / "synthetic_summary.csv", index=False)

    # Top 5 divergences
    div = summary.reindex(
        summary["divergence"].abs().sort_values(ascending=False).index
    ).head(5)
    div.to_csv(OUTPUTS / "divergence_table.csv", index=False)
    print("Top 5 divergences (|mean - default|):")
    print(div[["pack", "rule_based", "mean_score", "divergence", "ci_width"]].to_string(index=False))
    print()

    plot_scatter(summary, OUTPUTS / "default_vs_mean_scatter.png")
    plot_ci_width_vs_gaps(summary, OUTPUTS / "ci_width_vs_gap_count.png")
    plot_distributions(
        ["prod_ready_03", "mixed_05", "early_02", "edge_single_worst"],
        OUTPUTS / "score_distributions.png",
    )
    print(f"Wrote figures to {OUTPUTS}")


if __name__ == "__main__":
    main()
