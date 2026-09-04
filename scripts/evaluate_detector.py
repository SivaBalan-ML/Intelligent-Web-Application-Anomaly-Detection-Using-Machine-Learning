"""
Evaluate the trained detector against the scenario oracle, and persist scores.

    python -m scripts.evaluate_detector
    python -m scripts.evaluate_detector --no-store   # skip DB write

Loads the FROZEN detector artifact (it does not retrain), scores every stored
session, writes the scores to anomaly_results, then joins the scenario labels
in at the very end to measure ranking quality.

The labels are used ONLY here, ONLY after scoring. They never touched training.

IMPORTANT HONESTY NOTE printed with every run: the labels are synthetic. High
metrics mean the detector separates injected patterns from the generated
baseline - evidence the feature representation carries signal. They are not a
claim of real-world attack detection, which this project explicitly is not.
"""

import argparse
import sys
from datetime import datetime, timezone

from sqlalchemy import delete

from app.database import session_scope
from app.models import AnomalyResult
from detector.dataset import (
    label_vector,
    load_eval_labels,
    load_model_input,
    scenario_map,
)
from detector.evaluation import (
    per_scenario_ranking,
    persona_false_positive_check,
    precision_recall_at_k,
    ranking_metrics,
    score_distribution_summary,
)
from detector.model import AnomalyDetector

SCENARIO_NAMES = {
    "S01": "Activity Volume Spike", "S02": "Excessive Downloads",
    "S03": "Excessive Unique Pages", "S04": "Repeated Same-Page Activity",
    "S05": "Unusual Data Volume", "S06": "Rapid Activity Burst",
    "S07": "Machine-Like Regular Timing", "S08": "Unusually Long Session",
    "S09": "Excessive Failed Logins", "S10": "Repeated Login-Logout",
    "S11": "Too Many Sessions", "S12": "Overlapping Sessions",
    "S13": "Sudden Activity After Long Inactivity", "S14": "Unusual Login Time",
    "S15": "Unexpected Weekend Activity", "S16": "Sudden Change in Working Hours",
    "S17": "New Device Usage", "S18": "Multiple Device Usage",
    "S19": "Download-to-Browse Ratio Anomaly", "S20": "Access Failure Rate Spike",
    "S21": "First-Time Section Access", "S22": "Rare Navigation Path",
    "S23": "Multi-Behaviour Deviation", "S24": "Low-and-Slow Composite",
    "S25": "Cold-Start Population Deviation",
}


def _band(score01: float) -> str:
    """A readable band for the dashboard. These cut-points are display sugar
    only - the ranking, not the band, is what the evaluation reports."""
    if score01 >= 0.95:
        return "HIGHLY_UNUSUAL"
    if score01 >= 0.80:
        return "SLIGHTLY_UNUSUAL"
    return "NORMAL"


def store_scores(db, detector, data, raw, norm, predictions) -> None:
    """Write one anomaly_results row per session for this model version."""
    version = f"iforest-{detector.config.feature_spec_version}"
    db.execute(delete(AnomalyResult).where(AnomalyResult.model_version == version))
    now = datetime.now(timezone.utc)
    db.add_all(
        [
            AnomalyResult(
                session_id=int(sid),
                model_version=version,
                raw_score=float(raw[i]),
                anomaly_score=float(norm[i]),
                band=_band(float(norm[i])),
                prediction=int(predictions[i]),
                scored_at=now,
            )
            for i, sid in enumerate(data.session_ids)
        ]
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate the anomaly detector.")
    parser.add_argument("--model", type=str, default=None, help="detector artifact path")
    parser.add_argument("--no-store", action="store_true", help="do not write to DB")
    args = parser.parse_args()

    detector = AnomalyDetector.load(args.model)
    names = detector.config.feature_names

    with session_scope() as db:
        data = load_model_input(db, feature_names=names)
        labels = load_eval_labels(db)

        raw = detector.raw_score(data.X, names)
        norm = detector.anomaly_score(data.X, names)
        predictions = detector.predict(data.X, names)

        if not args.no_store:
            store_scores(db, detector, data, raw, norm, predictions)

    y = label_vector(data.session_ids, labels)
    scen = scenario_map(data.session_ids, labels)
    n_anom = int(y.sum())

    print("=" * 74)
    print("ANOMALY DETECTOR EVALUATION")
    print("=" * 74)
    print(f"  model            : iforest, {len(names)} features, seed "
          f"{detector.config.random_seed}")
    print(f"  sessions scored  : {len(data):,}")
    print(f"  labelled anomalies: {n_anom} ({n_anom/len(data):.2%} of sessions)")

    # 1. Overall ranking
    rank = ranking_metrics(raw, y)
    print("\n" + "-" * 74)
    print("1. OVERALL SCENARIO-VS-NORMAL RANKING")
    print("-" * 74)
    print(f"  ROC AUC           : {rank.roc_auc:.4f}   (0.5 = useless, 1.0 = perfect)")
    print(f"  Average precision : {rank.average_precision:.4f}   "
          f"(random baseline = {rank.base_rate:.4f}, "
          f"lift = {rank.average_precision/rank.base_rate:.1f}x)")

    # 3. Top-K precision/recall
    print("\n" + "-" * 74)
    print("3. TOP-K PRECISION / RECALL  (an analyst reviewing the top k)")
    print("-" * 74)
    print(f"  {'k':>6}{'precision@k':>14}{'recall@k':>12}")
    for k in [n_anom, n_anom * 2, 50, 100, 200]:
        p, r = precision_recall_at_k(raw, y, k)
        tag = "  <- k = #anomalies" if k == n_anom else ""
        print(f"  {k:>6}{p:>14.3f}{r:>12.3f}{tag}")

    # 4. Score distributions
    print("\n" + "-" * 74)
    print("4. SCORE DISTRIBUTIONS  (normalised 0..1)")
    print("-" * 74)
    dist = score_distribution_summary(norm, y)
    for group in ("normal", "anomalous"):
        d = dist[group]
        print(f"  {group:<10} n={d['n']:>5}  mean={d['mean']:.3f}  "
              f"p50={d['p50']:.3f}  p90={d['p90']:.3f}  max={d['max']:.3f}")

    # 2 & 5. Per-scenario
    print("\n" + "-" * 74)
    print("2/5. PER-SCENARIO DETECTABILITY  (mean percentile rank of its sessions)")
    print("-" * 74)
    per_scen = per_scenario_ranking(raw, data.session_ids, scen, y)
    print(f"  {'code':<6}{'scenario':<38}{'n':>3}{'mean%':>8}{'min%':>8}")
    for s in per_scen:
        name = SCENARIO_NAMES.get(s["scenario"], "")[:36]
        print(f"  {s['scenario']:<6}{name:<38}{s['n_sessions']:>3}"
              f"{s['mean_percentile']:>8.3f}{s['min_percentile']:>8.3f}")
    weak = [s for s in per_scen if s["mean_percentile"] < 0.80]
    print(f"\n  scenarios with mean percentile >= 0.90: "
          f"{sum(1 for s in per_scen if s['mean_percentile']>=0.90)}/25")
    if weak:
        print(f"  hardest scenarios (mean < 0.80): "
              f"{', '.join(s['scenario'] for s in weak)}")

    # 6. Persona false-positive check
    print("\n" + "-" * 74)
    print("6. LEGITIMATE PERSONA DIFFERENCES STAY LOW-SCORED")
    print("-" * 74)
    print(f"  {'persona':<14}{'normal sessions':>17}{'mean score':>13}{'p90 score':>12}")
    for row in persona_false_positive_check(norm, data.personas, y):
        print(f"  {row['persona']:<14}{row['n_normal_sessions']:>17}"
              f"{row['mean_score']:>13.3f}{row['p90_score']:>12.3f}")
    print("\n  If per-user normalisation works, every persona's NORMAL sessions")
    print("  should have similar low mean scores - heavy and night_shift users")
    print("  are not anomalies just for being themselves.")

    print("\n" + "=" * 74)
    print("HONESTY NOTE: labels are SYNTHETIC. These numbers show the detector")
    print("separates injected patterns from the generated baseline - evidence the")
    print("feature representation carries signal, NOT a real-world attack-detection")
    print("claim. This system detects behavioural DEVIATION, nothing more.")
    print("=" * 74)
    return 0


if __name__ == "__main__":
    sys.exit(main())
