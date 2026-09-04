"""
STEP 2 - block ablation study.

Question: do Blocks B, C and D actually add anomaly-detection signal, or is
Block A (the raw within-session features) already enough?

Method: train a separate Isolation Forest on each cumulative feature set and
compare how well each ranks the (held-out-as-oracle) scenario sessions above
normal ones.

    A         within-session only
    A+B       + per-user relative deviation
    A+B+C     + temporal
    A+B+C+D   + cross-session context   (the full model)

The labels are used ONLY to score the resulting rankings, never to train. The
forests are all trained with the same seed and hyper-parameters, so any
difference in the metrics comes from the features, not from randomness.

Because Isolation Forest is unsupervised, there is no label-driven fitting to
overfit: the same matrix trained twice gives the same model. The ablation
therefore measures the information content of each block, which is exactly the
intent.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from detector.dataset import ModelInput, label_vector, scenario_map
from detector.evaluation import (
    per_scenario_ranking,
    precision_recall_at_k,
    ranking_metrics,
)
from detector.model import AnomalyDetector, DetectorConfig
from features.spec import BLOCK_A, BLOCK_B, BLOCK_C, BLOCK_D

#: The cumulative blocks, in the order they are added.
ABLATION_STEPS = [
    ("A", BLOCK_A),
    ("A+B", BLOCK_A + BLOCK_B),
    ("A+B+C", BLOCK_A + BLOCK_B + BLOCK_C),
    ("A+B+C+D", BLOCK_A + BLOCK_B + BLOCK_C + BLOCK_D),
]


@dataclass
class AblationRow:
    label: str
    n_features: int
    roc_auc: float
    average_precision: float
    precision_at_n: float
    recall_at_n: float
    #: How many of the 25 scenarios are "well ranked" (mean percentile >= 0.90).
    scenarios_well_ranked: int


def run_ablation(
    data: ModelInput,
    labels,
    seed: int = 42,
    contamination: float = 0.038,
) -> list[AblationRow]:
    """Train and evaluate one detector per cumulative block set."""
    y = label_vector(data.session_ids, labels)
    scen = scenario_map(data.session_ids, labels)
    n_anom = int(y.sum())

    rows: list[AblationRow] = []
    for label, names in ABLATION_STEPS:
        X = data.subset_columns(names)

        config = DetectorConfig(
            feature_names=list(names),
            contamination=contamination,
            random_seed=seed,
        )
        detector = AnomalyDetector(config).fit(X, names)
        scores = detector.raw_score(X, names)

        rank = ranking_metrics(scores, y)
        # precision/recall at k = number of true anomalies (a natural budget).
        p_at_n, r_at_n = precision_recall_at_k(scores, y, n_anom)

        per_scen = per_scenario_ranking(scores, data.session_ids, scen, y)
        well = sum(1 for s in per_scen if s["mean_percentile"] >= 0.90)

        rows.append(
            AblationRow(
                label=label,
                n_features=len(names),
                roc_auc=rank.roc_auc,
                average_precision=rank.average_precision,
                precision_at_n=p_at_n,
                recall_at_n=r_at_n,
                scenarios_well_ranked=well,
            )
        )
    return rows


def multi_seed_comparison(
    data: ModelInput,
    labels,
    feature_sets: dict[str, list[str]],
    seeds=range(5),
    contamination: float = 0.038,
) -> list[dict]:
    """
    Mean +/- std of ROC AUC and average precision across several seeds, for
    each named feature set.

    This is what makes the "pruning is within noise" claim in
    FEATURE_ANALYSIS.md reproducible: a single seed cannot tell a real
    difference from forest-to-forest jitter, so the comparison is averaged.
    """
    y = label_vector(data.session_ids, labels)

    results: list[dict] = []
    for name, names in feature_sets.items():
        X = data.subset_columns(names)
        aucs, aps = [], []
        for seed in seeds:
            config = DetectorConfig(
                feature_names=list(names),
                contamination=contamination,
                random_seed=seed,
            )
            detector = AnomalyDetector(config).fit(X, names)
            rank = ranking_metrics(detector.raw_score(X, names), y)
            aucs.append(rank.roc_auc)
            aps.append(rank.average_precision)
        results.append(
            {
                "name": name,
                "n_features": len(names),
                "roc_auc_mean": float(np.mean(aucs)),
                "roc_auc_std": float(np.std(aucs)),
                "avg_precision_mean": float(np.mean(aps)),
                "avg_precision_std": float(np.std(aps)),
                "n_seeds": len(list(seeds)),
            }
        )
    return results


def ablation_deltas(rows: list[AblationRow]) -> list[dict]:
    """The marginal contribution of each block over the previous set."""
    deltas = []
    for i, row in enumerate(rows):
        prev = rows[i - 1] if i > 0 else None
        deltas.append(
            {
                "step": row.label,
                "d_roc_auc": row.roc_auc - prev.roc_auc if prev else row.roc_auc,
                "d_avg_precision": (
                    row.average_precision - prev.average_precision
                    if prev
                    else row.average_precision
                ),
                "d_scenarios": (
                    row.scenarios_well_ranked - prev.scenarios_well_ranked
                    if prev
                    else row.scenarios_well_ranked
                ),
            }
        )
    return deltas
