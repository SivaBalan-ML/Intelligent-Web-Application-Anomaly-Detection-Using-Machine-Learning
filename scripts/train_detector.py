"""
Train the Isolation Forest anomaly detector and persist it.

    python -m scripts.train_detector
    python -m scripts.train_detector --contamination 0.05 --seed 7
    python -m scripts.train_detector --features pruned

Reads the frozen feature matrix from session_features, trains an unsupervised
Isolation Forest, and saves the whole bundle (forest + feature order + ECDF
calibration + config) to artifacts/isolation_forest.joblib.

Scenario labels are NOT read here. Training is unsupervised. The labels only
appear in scripts.evaluate_detector, afterwards.
"""

import argparse
import sys

from app.database import session_scope
from detector.dataset import load_model_input
from detector.model import (
    DEFAULT_CONTAMINATION,
    AnomalyDetector,
    DetectorConfig,
)
from features.spec import FEATURE_NAMES


def feature_set(name: str) -> list[str]:
    """Named feature subsets. 'full' is the canonical 32; 'pruned' drops the
    one feature the correlation analysis flagged as redundant."""
    if name == "full":
        return list(FEATURE_NAMES)
    if name == "pruned":
        return [f for f in FEATURE_NAMES if f != "n_page_views"]
    raise ValueError(f"unknown feature set '{name}' (use 'full' or 'pruned')")


def main() -> int:
    parser = argparse.ArgumentParser(description="Train the anomaly detector.")
    parser.add_argument(
        "--contamination",
        type=float,
        default=DEFAULT_CONTAMINATION,
        help=f"expected anomaly fraction (default {DEFAULT_CONTAMINATION}, the "
        "observed rate in the synthetic data). Affects only predict(), not the "
        "score ranking.",
    )
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--features",
        choices=["full", "pruned"],
        default="full",
        help="which feature set to train on (default full = 32 features)",
    )
    parser.add_argument("--out", type=str, default=None, help="output artifact path")
    args = parser.parse_args()

    names = feature_set(args.features)

    with session_scope() as db:
        data = load_model_input(db, feature_names=names)

    print(f"Training Isolation Forest ...")
    print(f"  sessions       : {len(data):,}")
    print(f"  features        : {len(names)} ({args.features})")
    print(f"  contamination   : {args.contamination}")
    print(f"  seed            : {args.seed}")

    config = DetectorConfig(
        feature_names=names,
        contamination=args.contamination,
        random_seed=args.seed,
    )
    detector = AnomalyDetector(config).fit(data.X, names)
    saved = detector.save(args.out)

    print(f"\nSaved detector to {saved}")
    print(f"  trained_at      : {detector.trained_at.isoformat()}")
    print(f"  n_train_sessions: {detector.n_train_sessions:,}")
    print(
        "\nNote: training used NO labels. Run `python -m scripts.evaluate_detector` "
        "to score it against the scenario oracle."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
