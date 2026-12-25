"""Build the weight sensitivity notebook.

Generates analysis/bayesian_robustness.ipynb. Run from the repo root:

    python analysis/build_notebook.py

then execute it in Jupyter to fill in the outputs. The file name keeps the old
"bayesian" wording so existing links still work.
"""

from __future__ import annotations

from pathlib import Path

import nbformat as nbf

REPO_ROOT = Path(__file__).resolve().parent.parent
NOTEBOOK_PATH = REPO_ROOT / "analysis" / "bayesian_robustness.ipynb"


def md(text: str) -> nbf.NotebookNode:
    """Return a markdown cell."""
    return nbf.v4.new_markdown_cell(text)


def code(source: str) -> nbf.NotebookNode:
    """Return a code cell."""
    return nbf.v4.new_code_cell(source)


def build() -> nbf.NotebookNode:
    """Assemble the notebook structure."""
    nb = nbf.v4.new_notebook()
    nb.cells = [
        md(
            "# Weight sensitivity (Monte Carlo)\n"
            "\n"
            "The scorer in `mmf.scoring` uses fixed deduction weights: -10 for a V0 tier, -5 for "
            "missing SQL, and so on. I set them by judgment. This notebook draws them at random "
            "around those values and asks how much the pack ranking and pack bands move.\n"
            "\n"
            "Everything here uses `uncapped_score`, the plain sum of deductions. The caps for a "
            "missing owner, SQL or tests are rules, not weights, so they are not varied.\n"
            "\n"
            "It does not test whether the weights are right. That would need judgments from "
            "people other than me; `weight_calibration.ipynb` is a weak first look."
        ),
        md(
            "## Method\n"
            "\n"
            "Each weight $w_k$ is a scaled Beta draw, "
            "$w_k \\sim \\text{Beta}(\\alpha_k, \\beta_k) \\cdot 20$, with "
            "$\\alpha_k + \\beta_k = 20$ and mean equal to the default weight. The 27 packs are "
            "synthetic, from `analysis/generate_synthetic_packs.py`."
        ),
        code(
            "import sys\n"
            "from pathlib import Path\n"
            "\n"
            "import matplotlib.pyplot as plt\n"
            "import numpy as np\n"
            "import pandas as pd\n"
            "import yaml\n"
            "\n"
            "REPO_ROOT = Path.cwd().parent if Path.cwd().name == 'analysis' else Path.cwd()\n"
            "sys.path.insert(0, str(REPO_ROOT))\n"
            "\n"
            "from mmf.bayesian_scoring import _sample_weights, score_pack_bayesian, weight_sensitivity\n"
            "from mmf.config import load_config\n"
            "from mmf.scoring import score_pack\n"
            "\n"
            "FIXTURES = REPO_ROOT / 'tests' / 'fixtures' / 'synthetic_packs'\n"
            "PACKS = {p.stem: yaml.safe_load(p.read_text(encoding='utf-8')) for p in sorted(FIXTURES.glob('*.yaml'))}\n"
            "SEED = 42\n"
            "print(f'{len(PACKS)} synthetic packs')"
        ),
        md("The 90% range of each drawn weight:"),
        code(
            "config = load_config()\n"
            "samples = _sample_weights(config, 20000, np.random.default_rng(SEED))\n"
            "pd.DataFrame([\n"
            "    {'deduction': k, 'default': config.deductions[k],\n"
            "     'p5': round(float(np.quantile(v, 0.05)), 1), 'p95': round(float(np.quantile(v, 0.95)), 1)}\n"
            "    for k, v in samples.items()\n"
            "])"
        ),
        md(
            "## Ranking and band movement\n"
            "\n"
            "For each of 2000 draws, every pack is rescored with the same weights. The draw gives "
            "one Spearman correlation against the default-weight scores, and one share of packs "
            "whose band differs from their default-weight band."
        ),
        code("weight_sensitivity(list(PACKS.values()), n_samples=2000, seed=SEED)"),
        md(
            "The ranking moves little inside these ranges. Some packs do change band: they are "
            "the ones near a threshold. The bands here come from the uncapped score, so they are "
            "not always the bands the app shows."
        ),
        md("## Spread by pack"),
        code(
            "rows = []\n"
            "for name, pack in PACKS.items():\n"
            "    r = score_pack_bayesian(pack, n_samples=3000, seed=SEED, ci_level=0.90)\n"
            "    rows.append({\n"
            "        'pack': name,\n"
            "        'default': r.rule_based_score,\n"
            "        'mean': r.point_estimate,\n"
            "        'p5': r.ci_lower,\n"
            "        'p95': r.ci_upper,\n"
            "        'gaps': sum(len(m.gaps) for m in score_pack(pack).metric_scores),\n"
            "    })\n"
            "results = pd.DataFrame(rows).sort_values('default', ascending=False).reset_index(drop=True)\n"
            "results['width'] = results['p95'] - results['p5']\n"
            "results.round(2)"
        ),
        code(
            "fig, ax = plt.subplots(figsize=(7, 5))\n"
            "ax.scatter(results['gaps'], results['width'], color='#0277bd', alpha=0.7, s=50)\n"
            "ax.set_xlabel('Total gaps across all metrics in pack')\n"
            "ax.set_ylabel('90% range width (score points)')\n"
            "ax.set_title('Score spread against gap count')\n"
            "ax.grid(alpha=0.3)\n"
            "plt.show()"
        ),
        md(
            "The mean across draws can differ a little from the default-weight score. Each draw "
            "takes the weakest metric of that draw, and the average of a minimum is at or below "
            "the minimum of the averages."
        ),
        md(
            "## What this does not show\n"
            "\n"
            "- That the weights are right. A weight far outside its range is never drawn.\n"
            "- Anything about the caps or the band thresholds. Neither was varied.\n"
            "- How real packs behave. All 27 are synthetic.\n"
            "- Agreement with anyone else's judgment."
        ),
    ]
    nb.metadata = {
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python", "version": "3.10+"},
    }
    return nb


def main() -> None:
    """Build the notebook and save it."""
    nb = build()
    NOTEBOOK_PATH.parent.mkdir(parents=True, exist_ok=True)
    with NOTEBOOK_PATH.open("w", encoding="utf-8", newline="\n") as f:
        nbf.write(nb, f)
    print(f"Wrote {NOTEBOOK_PATH}")


if __name__ == "__main__":
    main()
