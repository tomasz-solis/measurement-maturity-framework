"""Build the weight calibration notebook.

Assembles analysis/weight_calibration.ipynb from the saved calibration
artefacts. Run after calibration_results.json and figures/ are generated.
"""

from __future__ import annotations

from pathlib import Path

import nbformat as nbf

REPO_ROOT = Path(__file__).resolve().parent.parent
NOTEBOOK_PATH = REPO_ROOT / "analysis" / "weight_calibration.ipynb"


def md(text: str) -> nbf.NotebookNode:
    return nbf.v4.new_markdown_cell(text)


def code(source: str) -> nbf.NotebookNode:
    return nbf.v4.new_code_cell(source)


def build() -> nbf.NotebookNode:
    nb = nbf.v4.new_notebook()
    nb.cells = []

    nb.cells.append(md(
        "# Weight calibration\n"
        "\n"
        "Exploratory: I built the tool and ranked the packs, with one language model as second "
        "rater. Not blind, and fitted on the same 27 packs.\n"
        "\n"
        "The question is which direction the deduction weights would move if they were fitted "
        "to a ranking of packs by decision-readiness. All MMF scores here are uncapped scores, "
        "the plain sum of deductions, so the caps added later do not change these figures.\n"
        "\n"
        "## Scope and caveats\n"
        "\n"
        "- One human rater (me), who ranked the 27 synthetic packs twice, a few minutes apart, "
        "with a different model of gap severity each time.\n"
        "- One language model rater (Claude), which ranked the same 27 packs with its own "
        "weights chosen to differ from MMF's.\n"
        "- A consensus from the average of the three rankings.\n"
        "\n"
        "The limits of this setup:\n"
        "\n"
        "1. I built MMF, so my sense of decision-readiness comes from the same reasoning that "
        "produced its weights.\n"
        "2. The model rater reasons about metric quality much as I do, which pushes our "
        "rankings together whether or not either is right.\n"
        "3. The model's ranking was visible to me before I finalised mine.\n"
        "4. A ridge regression with 7 features on 27 packs can overfit, and it is scored on "
        "the data it was fitted to.\n"
        "5. The packs are synthetic. Real packs may behave differently.\n"
        "6. The two saved weight files, `calibration_results.json` and `fitted_weights.json`, "
        "disagree on some values, and the fitting script is not in the repo.\n"
        "\n"
        "Read the results as hints about direction. They do not support new weights."
    ))

    nb.cells.append(code(
        "# Setup\n"
        "import json\n"
        "import sys\n"
        "from pathlib import Path\n"
        "\n"
        "import matplotlib.pyplot as plt\n"
        "import numpy as np\n"
        "import pandas as pd\n"
        "from scipy.stats import kendalltau, spearmanr\n"
        "\n"
        "REPO_ROOT = Path.cwd().parent if Path.cwd().name == 'analysis' else Path.cwd()\n"
        "sys.path.insert(0, str(REPO_ROOT))\n"
        "\n"
        "CALIB = REPO_ROOT / 'analysis' / 'calibration'\n"
        "FIG = CALIB / 'figures'\n"
        "print(f'Calibration artefacts: {CALIB.relative_to(REPO_ROOT).as_posix()}')"
    ))

    # ---------------------------------------------------------------------
    # Test-retest
    # ---------------------------------------------------------------------

    nb.cells.append(md(
        "## Test-retest reliability of the human rater\n"
        "\n"
        "First, a question calibration studies rarely ask, because most use one pass: how stable "
        "is the human ranking? If the same person ranks the same 27 packs twice, how well do the "
        "rankings agree?\n"
        "\n"
        "The rater did exactly that, and between attempts deliberately changed their own model "
        "of gap severity (V0 went from critical to medium; description went the other way). Even "
        "so, the two attempts agree at:\n"
        "\n"
        "- Spearman ρ about 0.97\n"
        "- Kendall τ about 0.89\n"
        "\n"
        "One rater agreeing with themselves a few minutes apart shows consistency, not "
        "correctness."
    ))

    nb.cells.append(code(
        "from IPython.display import Image, display\n"
        "display(Image(str(FIG / 'test_retest.png')))\n"
        "\n"
        "v1 = pd.read_csv(CALIB / '_user_ranking.csv', decimal=',')[['pack_id', 'your_rank']].rename(columns={'your_rank': 'v1'})\n"
        "v2 = pd.read_csv(CALIB / '_user_ranking_v2.csv').rename(columns={'user_rank_v2': 'v2'})\n"
        "merged = v1.merge(v2, on='pack_id')\n"
        "rho, _ = spearmanr(merged['v1'], merged['v2'])\n"
        "tau, _ = kendalltau(merged['v1'], merged['v2'])\n"
        "print(f'Test-retest: Spearman={rho:.4f}, Kendall={tau:.4f}')\n"
        "\n"
        "merged['shift'] = (merged['v1'] - merged['v2']).abs()\n"
        "print('\\nLargest shifts between attempts:')\n"
        "print(merged.nlargest(5, 'shift')[['pack_id', 'v1', 'v2', 'shift']].to_string(index=False))"
    ))

    nb.cells.append(md(
        "The five biggest re-ranks are interesting. `prod_ready_02` moved from rank 3 to 8 "
        "because missing descriptions mattered more in the second model. "
        "`edge_all_v0_but_documented` moved from 10 to 5 because V0 dropped from critical to "
        "medium. These are principled reassessments, not noise, and the high overall agreement "
        "shows the ordering held for most packs.\n"
        "\n"
        "The average of the two attempts is the human consensus used from here on."
    ))

    # ---------------------------------------------------------------------
    # Three-way ranking comparison
    # ---------------------------------------------------------------------

    nb.cells.append(md(
        "## Three-way ranking agreement\n"
        "\n"
        "With the human consensus (mean of two attempts), the LLM ranking and MMF's rule-based "
        "scores, we can measure agreement between each pair."
    ))

    nb.cells.append(code(
        "df = pd.read_csv(CALIB / 'all_rankings_merged.csv')\n"
        "\n"
        "pairs = [\n"
        "    ('user_consensus', 'claude_rank', 'User vs Claude'),\n"
        "    ('user_consensus', 'mmf_rank', 'User vs MMF'),\n"
        "    ('claude_rank', 'mmf_rank', 'Claude vs MMF'),\n"
        "]\n"
        "print(f'{\"pair\":<24} {\"Spearman\":>10} {\"Kendall\":>10}')\n"
        "print()\n"
        "for a, b, label in pairs:\n"
        "    rho, _ = spearmanr(df[a], df[b])\n"
        "    tau, _ = kendalltau(df[a], df[b])\n"
        "    print(f'{label:<24} {rho:>10.4f} {tau:>10.4f}')\n"
        "\n"
        "display(Image(str(FIG / 'three_way_ranks.png')))"
    ))

    nb.cells.append(md(
        "Three things stand out:\n"
        "\n"
        "1. My ranking and the model's agree more with each other than either does with MMF.\n"
        "2. Both still agree with MMF above 0.9 (Spearman).\n"
        "3. The disagreements are concentrated. Most rankings track closely, and a few packs "
        "account for most of the difference. Those packs show what to fix."
    ))

    # ---------------------------------------------------------------------
    # Fitted weights
    # ---------------------------------------------------------------------

    nb.cells.append(md(
        "## Fitted weights\n"
        "\n"
        "To find the weights that best explain the consensus ranking, a ridge regression "
        "(positive=True, so weights can't go negative) uses gap counts per metric as features "
        "and the mean rank as the target. Ridge regularisation (α=1.0) damps the extreme "
        "coefficients small samples tend to produce.\n"
        "\n"
        "The saved fitted weights, scaled so the largest equals MMF's largest (10):"
    ))

    nb.cells.append(code(
        "display(Image(str(FIG / 'fitted_weights.png')))\n"
        "\n"
        "results = json.loads((CALIB / 'calibration_results.json').read_text())\n"
        "mmf = results['mmf_baseline_weights']\n"
        "fit = results['fitted_weights']\n"
        "comparison = pd.DataFrame({\n"
        "    'gap': list(mmf.keys()),\n"
        "    'mmf': list(mmf.values()),\n"
        "    'fitted': [round(fit[k], 1) for k in mmf],\n"
        "})\n"
        "comparison['delta'] = comparison['fitted'] - comparison['mmf']\n"
        "print(comparison.to_string(index=False))"
    ))

    nb.cells.append(md(
        "### What the fitted weights suggest\n"
        "\n"
        "| Weight | Direction | Reading |\n"
        "|---|---|---|\n"
        "| `missing_sql` | Up, about 5 to 10 | Both raters penalised missing SQL more than MMF |\n"
        "| `missing_owner` | Up, about 5 to 7.5 | Both raters weighted it above the default |\n"
        "| `tier_v0` | Down, about 10 to 5 or 6 | A documented V0 metric lost less than MMF takes |\n"
        "| `missing_grain` | Up | Within the noise of this setup |\n"
        "| `missing_description`, `missing_tests`, `missing_unit` | Little change | |\n"
        "\n"
        "The fit agrees with the consensus better than the defaults do. It has to: it "
        "optimises that agreement on this data."
    ))

    # ---------------------------------------------------------------------
    # Recommendations
    # ---------------------------------------------------------------------

    nb.cells.append(md(
        "## What shipped\n"
        "\n"
        "Three directions are worth recording. Each has its status, so the notebook doesn't "
        "overstate its effect on the live framework.\n"
        "\n"
        "### Finding 1: `missing_sql` is underweighted\n"
        "\n"
        "Direction: raise `missing_sql` from -5. Both raters placed missing SQL as the worst "
        "single gap. A separate point, in "
        "[SCORING_METHODOLOGY.md](../SCORING_METHODOLOGY.md), is that one deduction is too "
        "coarse when the implementation can't be reviewed at all.\n"
        "\n"
        "Status: structural change shipped, magnitude change held. The gap is now split into "
        "`missing_sql_temporary` (-3) and `missing_sql_structural` (-12), chosen by an optional "
        "`implementation_type` field on each metric. That does not rely on the fit. Raising the "
        "default `missing_sql` is deliberately not shipped.\n"
        "\n"
        "### Finding 2: `tier_v0` is overweighted\n"
        "\n"
        "Direction: lower `tier_v0` from -10. A V0 tag is useful information, "
        "not a severe defect. Over-penalising it makes V0 tagging painful and discourages the "
        "honest declaration of instability the framework wants.\n"
        "\n"
        "Status: held. Two raters on synthetic data are not enough to change it.\n"
        "\n"
        "### Finding 3: `missing_owner` is slightly underweighted\n"
        "\n"
        "Direction: raise `missing_owner` from -5. Ownership gaps are process failures that "
        "compound over time.\n"
        "\n"
        "Status: held, for the same reason as Finding 2.\n"
        "\n"
        "The other fitted changes (grain up, tests slightly down) are within the noise of this "
        "setup.\n"
        "\n"
        "### What this calibration can't tell us\n"
        "\n"
        "- Whether the weights generalise beyond the 27 synthetic packs.\n"
        "- Whether a more varied rater pool would produce different weights.\n"
        "- Whether there are interactions (for example \"V0 with no owner\" being worse than the "
        "sum of its parts) that a linear model can't capture.\n"
        "- Whether weights should vary by metric tier (V0, V1, V2+).\n"
        "\n"
        "Each needs more raters, more packs or a richer model."
    ))

    # ---------------------------------------------------------------------
    # Inputs
    # ---------------------------------------------------------------------

    nb.cells.append(md(
        "## Inputs\n"
        "\n"
        "Saved in `analysis/calibration/`:\n"
        "\n"
        "| File | Contents |\n"
        "|---|---|\n"
        "| `_user_ranking.csv` | Human rater, first attempt |\n"
        "| `_user_ranking_v2.csv` | Human rater, second attempt |\n"
        "| `_claude_ranking.csv` | Model rater's ranking |\n"
        "| `_mmf_reference_scores.csv` | MMF uncapped scores (not shown to raters) |\n"
        "| `all_rankings_merged.csv` | All rankings joined per pack |\n"
        "| `calibration_results.json` | Fitted weights and summary statistics |\n"
        "| `figures/` | PNG outputs used here |\n"
        "\n"
        "The script that fitted the weights is not in the repo, so the fit itself cannot be "
        "rerun from these files."
    ))

    nb.metadata = {
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python", "version": "3.10+"},
    }
    return nb


def main() -> None:
    nb = build()
    NOTEBOOK_PATH.parent.mkdir(parents=True, exist_ok=True)
    with NOTEBOOK_PATH.open("w", encoding="utf-8", newline="\n") as f:
        nbf.write(nb, f)
    print(f"Wrote {NOTEBOOK_PATH}")


if __name__ == "__main__":
    main()
