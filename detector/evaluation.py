"""
STEP 4 - evaluation, using the scenario labels ONLY as an oracle.

Everything here runs AFTER scoring. The labels are joined to the scores at the
last moment to answer one question: do the sessions we deliberately made
unusual tend to receive higher anomaly scores than the ordinary ones?

The evaluation is RANKING-BASED, not threshold-based:

    ROC AUC          - probability a random anomaly outranks a random normal
                       session. 0.5 = useless, 1.0 = perfect separation.
    Average Precision - area under the precision-recall curve. More honest than
                       ROC AUC when anomalies are rare (~4% here).
    precision@k / recall@k - if an analyst reviewed only the top k sessions,
                       how many would be real, and how many of all anomalies
                       would they catch. This is how such a system is actually
                       used, so it is the most practically meaningful metric.

Nothing here optimises a threshold. Nothing feeds the labels back into the
model. These numbers describe the ranking the model already produced.

A caveat repeated wherever these numbers appear: the labels are SYNTHETIC. A
high score here means the detector separates the injected patterns from the
generated baseline. It is evidence the representation carries signal - not a
claim about real-world attack detection, which this project explicitly is not.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from sklearn.metrics import average_precision_score, roc_auc_score


@dataclass
class RankingResult:
    roc_auc: float
    average_precision: float
    n_total: int
    n_anomalies: int
    #: anomaly base rate = a random detector's average_precision.
    base_rate: float


def ranking_metrics(scores: np.ndarray, y_true: np.ndarray) -> RankingResult:
    """Overall ranking quality of `scores` (higher = more anomalous)."""
    n_anom = int(y_true.sum())
    n = len(y_true)
    if n_anom == 0 or n_anom == n:
        # Degenerate: AUC/AP undefined. Report NaN rather than crash.
        return RankingResult(
            roc_auc=float("nan"),
            average_precision=float("nan"),
            n_total=n,
            n_anomalies=n_anom,
            base_rate=n_anom / n if n else float("nan"),
        )
    return RankingResult(
        roc_auc=float(roc_auc_score(y_true, scores)),
        average_precision=float(average_precision_score(y_true, scores)),
        n_total=n,
        n_anomalies=n_anom,
        base_rate=n_anom / n,
    )


def precision_recall_at_k(
    scores: np.ndarray, y_true: np.ndarray, k: int
) -> tuple[float, float]:
    """
    If an analyst reviewed the top-k highest-scoring sessions:
      precision@k = fraction of those k that are truly anomalous
      recall@k    = fraction of ALL anomalies that appear in those k
    """
    k = min(k, len(scores))
    if k == 0:
        return 0.0, 0.0
    top = np.argsort(-scores)[:k]
    hits = int(y_true[top].sum())
    total_anom = int(y_true.sum())
    precision = hits / k
    recall = hits / total_anom if total_anom else 0.0
    return precision, recall


def per_scenario_ranking(
    scores: np.ndarray,
    session_ids: np.ndarray,
    scenario_by_session: dict[int, str],
    y_true: np.ndarray,
) -> list[dict]:
    """
    How detectable is each scenario on its own?

    For each scenario code we compute the mean percentile-rank of its sessions
    within the full score ordering. A rank near 1.0 means those sessions sit at
    the very top of the anomaly ranking; near 0.5 means they are
    indistinguishable from normal.

    Percentile rank is used instead of a per-scenario AUC because some
    scenarios have very few sessions, and a rank is stable and interpretable
    even at n = 3.
    """
    order = np.argsort(np.argsort(scores))  # 0 = lowest score
    percentile = order / (len(scores) - 1)

    scenarios: dict[str, list[float]] = {}
    for i, sid in enumerate(session_ids):
        code = scenario_by_session.get(int(sid))
        if code is not None:
            scenarios.setdefault(code, []).append(float(percentile[i]))

    results = []
    for code, ranks in sorted(scenarios.items()):
        arr = np.array(ranks)
        results.append(
            {
                "scenario": code,
                "n_sessions": len(arr),
                "mean_percentile": float(arr.mean()),
                "min_percentile": float(arr.min()),
                "median_percentile": float(np.median(arr)),
            }
        )
    results.sort(key=lambda r: r["mean_percentile"], reverse=True)
    return results


def score_distribution_summary(
    scores: np.ndarray, y_true: np.ndarray
) -> dict[str, dict[str, float]]:
    """Compare the score distributions of anomalous vs normal sessions."""

    def summarise(arr: np.ndarray) -> dict[str, float]:
        if len(arr) == 0:
            return {}
        return {
            "n": int(len(arr)),
            "mean": float(arr.mean()),
            "p50": float(np.percentile(arr, 50)),
            "p90": float(np.percentile(arr, 90)),
            "max": float(arr.max()),
            "min": float(arr.min()),
        }

    return {
        "anomalous": summarise(scores[y_true == 1]),
        "normal": summarise(scores[y_true == 0]),
    }


def persona_false_positive_check(
    scores: np.ndarray,
    personas: np.ndarray,
    y_true: np.ndarray,
) -> list[dict]:
    """
    Do legitimate persona differences stay LOW-scored?

    A heavy user is not an anomaly, and neither is a night-shift worker on
    their normal shift. If the per-user normalisation is doing its job, the
    NORMAL sessions of every persona should have similar, low mean scores -
    the model should not be quietly penalising 'heavy' or 'night_shift' just
    for being themselves.
    """
    normal = y_true == 0
    results = []
    for persona in sorted(set(personas.tolist())):
        mask = normal & (personas == persona)
        arr = scores[mask]
        if len(arr) == 0:
            continue
        results.append(
            {
                "persona": persona,
                "n_normal_sessions": int(len(arr)),
                "mean_score": float(arr.mean()),
                "p90_score": float(np.percentile(arr, 90)),
            }
        )
    results.sort(key=lambda r: r["mean_score"])
    return results
