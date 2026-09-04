"""
STEP 1 + STEP 2 - correlation analysis and block ablation, printed as a report.

    python -m scripts.analyze_features

Reads the frozen feature matrix, runs both analyses, and prints the tables.
The findings and their written interpretation live in docs/FEATURE_ANALYSIS.md;
this script is the reproducible source of the numbers in that document.

Uses scenario labels only as an evaluation oracle for the ablation (never to
train), consistent with the rest of Phase 3.
"""

import sys

from app.database import session_scope
from detector.ablation import ablation_deltas, multi_seed_comparison, run_ablation
from detector.correlation import (
    REDUNDANCY_THRESHOLD,
    find_redundant_pairs,
    proposed_removals,
    top_correlations,
)
from detector.dataset import load_eval_labels, load_model_input
from features.spec import FEATURE_NAMES


def main() -> int:
    with session_scope() as db:
        data = load_model_input(db)
        labels = load_eval_labels(db)

    print("=" * 74)
    print("STEP 1 - FEATURE CORRELATION ANALYSIS")
    print("=" * 74)
    print(f"  {len(data):,} sessions, {len(data.feature_names)} features")
    print("  Two measures: Pearson (linear) and Spearman (rank). A pair is")
    print(f"  called redundant only if BOTH |r| >= {REDUNDANCY_THRESHOLD}.")

    print("\n  Top correlated pairs (ranked by the weaker of the two measures):")
    print(f"  {'feature A':<26}{'feature B':<26}{'Pearson':>9}{'Spearman':>10}")
    for _, r in top_correlations(data.X, data.feature_names, k=12).iterrows():
        print(f"  {r.feature_a+' ('+r.block_a+')':<26}"
              f"{r.feature_b+' ('+r.block_b+')':<26}"
              f"{r.pearson:>9.3f}{r.spearman:>10.3f}")

    pairs = find_redundant_pairs(data.X, data.feature_names)
    print(f"\n  Redundant pairs (both measures >= {REDUNDANCY_THRESHOLD}): {len(pairs)}")
    for p in pairs:
        print(f"    {p.a} <-> {p.b}  (P={p.pearson:+.3f}, S={p.spearman:+.3f})")
        print(f"      -> keep {p.keep}, remove {p.drop}")
        print(f"         {p.reason}")
    removals = proposed_removals(pairs)
    print(f"\n  Proposed removals: {removals or '(none)'}")

    # A flagged pair is NOT a licence to delete: a correlated feature can still
    # carry a little independent signal. Test the removal across several seeds
    # so forest-to-forest jitter cannot be mistaken for a real difference.
    if removals:
        print("\n  Does removing the flagged feature actually help? (5 seeds)")
        pruned = [f for f in FEATURE_NAMES if f not in set(removals)]
        comparison = multi_seed_comparison(
            data,
            labels,
            {"full (32)": list(FEATURE_NAMES), f"pruned ({len(pruned)})": pruned},
        )
        print(f"  {'feature set':<16}{'ROC AUC':>20}{'Avg precision':>22}")
        for c in comparison:
            print(
                f"  {c['name']:<16}"
                f"{c['roc_auc_mean']:>11.4f} +/-{c['roc_auc_std']:>6.4f}"
                f"{c['avg_precision_mean']:>13.4f} +/-{c['avg_precision_std']:>6.4f}"
            )
        print("  If the two overlap within one std dev, pruning buys nothing and")
        print("  the full set is kept (deletion for its own sake is avoided).")

    print("\n" + "=" * 74)
    print("STEP 2 - BLOCK ABLATION STUDY")
    print("=" * 74)
    print("  One Isolation Forest per cumulative block set, same seed and")
    print("  hyper-parameters. Labels used only to score the ranking.")
    rows = run_ablation(data, labels)
    print(f"\n  {'feature set':<12}{'n':>4}{'ROC AUC':>10}{'Avg Prec':>10}"
          f"{'P@n':>8}{'R@n':>8}{'scen>=.90':>11}")
    for r in rows:
        print(f"  {r.label:<12}{r.n_features:>4}{r.roc_auc:>10.4f}"
              f"{r.average_precision:>10.4f}{r.precision_at_n:>8.3f}"
              f"{r.recall_at_n:>8.3f}{r.scenarios_well_ranked:>11}")

    print("\n  Marginal contribution of each block:")
    for d in ablation_deltas(rows):
        print(f"    +{d['step']:<10} dROC={d['d_roc_auc']:+.4f}  "
              f"dAP={d['d_avg_precision']:+.4f}  dScenarios={d['d_scenarios']:+d}")

    print("\n" + "=" * 74)
    print("See docs/FEATURE_ANALYSIS.md for the written interpretation.")
    print("=" * 74)
    return 0


if __name__ == "__main__":
    sys.exit(main())
