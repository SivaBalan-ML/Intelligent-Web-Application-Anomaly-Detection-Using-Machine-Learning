"""
The Isolation Forest anomaly detector.

Design decisions and why they are made this way:

FEATURE ORDERING IS PART OF THE MODEL
    A trained tree ensemble is meaningless if the columns are fed in a
    different order at inference. The exact feature list is stored inside the
    saved artifact and re-checked on load, so a silent column reshuffle turns
    into a loud error instead of confidently wrong scores.

THREE SCORES, ONE MODEL
    raw_score      - higher = more anomalous. This is -score_samples(), so the
                     sign matches intuition (sklearn's own score is the other
                     way round: higher = more normal).
    anomaly_score  - raw_score mapped to 0..1 by the empirical CDF of the
                     TRAINING scores. This is a percentile, not a probability:
                     0.98 means "more anomalous than 98% of the training data".
                     It is monotonic in raw_score, so it never changes the
                     ranking - it only makes the number readable.
    rank           - produced by the evaluation code from raw_score.

NO MAGIC THRESHOLD
    `contamination` is the ONE number Isolation Forest needs that looks like a
    threshold. It is not hard-coded: it defaults to the observed anomaly rate
    in the synthetic data (~0.038, documented in FEATURE_ANALYSIS.md) and is a
    constructor argument. It only affects the boolean `predict()`; the raw
    score and the ranking - which is what the evaluation actually uses - do not
    depend on it at all.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import IsolationForest

from app.config import PROJECT_ROOT
from features.spec import FEATURE_NAMES, FEATURE_SPEC_VERSION

DEFAULT_MODEL_PATH = PROJECT_ROOT / "artifacts" / "isolation_forest.joblib"

#: Default contamination = the anomaly rate actually present in the synthetic
#: data (137 injected / 3639 sessions). Documented, not invented. Configurable.
DEFAULT_CONTAMINATION = 0.038

#: Isolation Forest hyper-parameters. n_estimators high enough to be stable;
#: max_samples per sklearn's recommended default of 256.
DEFAULT_N_ESTIMATORS = 300
DEFAULT_MAX_SAMPLES = 256


@dataclass
class DetectorConfig:
    """Everything needed to reproduce a training run."""

    feature_names: list[str] = field(default_factory=lambda: list(FEATURE_NAMES))
    feature_spec_version: str = FEATURE_SPEC_VERSION
    contamination: float = DEFAULT_CONTAMINATION
    n_estimators: int = DEFAULT_N_ESTIMATORS
    max_samples: int = DEFAULT_MAX_SAMPLES
    random_seed: int = 42


class AnomalyDetector:
    """Isolation Forest wrapped with feature-order safety and ECDF calibration."""

    def __init__(self, config: DetectorConfig | None = None):
        self.config = config or DetectorConfig()
        self._forest: IsolationForest | None = None
        #: Sorted training raw scores, for the empirical-CDF normalisation.
        self._train_scores_sorted: np.ndarray | None = None
        self.trained_at: datetime | None = None
        self.n_train_sessions: int = 0

    # -- training --------------------------------------------------------
    def fit(self, X: np.ndarray, feature_names: list[str]) -> "AnomalyDetector":
        """
        Train on the feature matrix.

        `feature_names` must match the order of X's columns and is checked
        against the config, so training with the wrong column order fails
        immediately rather than producing a subtly broken model.
        """
        self._check_feature_order(feature_names)
        if X.ndim != 2 or X.shape[1] != len(self.config.feature_names):
            raise ValueError(
                f"expected X with {len(self.config.feature_names)} columns, "
                f"got shape {X.shape}"
            )
        if not np.all(np.isfinite(X)):
            raise ValueError("training matrix contains non-finite values")

        self._forest = IsolationForest(
            n_estimators=self.config.n_estimators,
            max_samples=self.config.max_samples,
            contamination=self.config.contamination,
            random_state=self.config.random_seed,
            n_jobs=1,  # deterministic; parallel trees can reorder float sums
        )
        self._forest.fit(X)

        # Calibrate the ECDF on the training scores themselves.
        train_raw = self.raw_score(X, feature_names)
        self._train_scores_sorted = np.sort(train_raw)

        self.trained_at = datetime.now(timezone.utc)
        self.n_train_sessions = X.shape[0]
        return self

    # -- scoring ---------------------------------------------------------
    def raw_score(self, X: np.ndarray, feature_names: list[str]) -> np.ndarray:
        """Higher = more anomalous. This is -score_samples()."""
        self._require_fitted()
        self._check_feature_order(feature_names)
        return -self._forest.score_samples(X)

    def anomaly_score(self, X: np.ndarray, feature_names: list[str]) -> np.ndarray:
        """
        Raw score mapped to 0..1 by the empirical CDF of the training scores.

        Monotonic in raw_score, so it preserves the ranking exactly. A value
        of p means "more anomalous than a fraction p of the training data".
        """
        raw = self.raw_score(X, feature_names)
        if self._train_scores_sorted is None:
            raise RuntimeError("detector has no calibration - call fit() first")
        # searchsorted gives, for each raw value, how many training scores are
        # <= it; divide by n to get a percentile in [0, 1].
        ranks = np.searchsorted(self._train_scores_sorted, raw, side="right")
        return ranks / len(self._train_scores_sorted)

    def predict(self, X: np.ndarray, feature_names: list[str]) -> np.ndarray:
        """
        sklearn's boolean verdict: 1 = anomaly, 0 = normal.

        This is the ONLY output that depends on `contamination`. The evaluation
        uses the continuous score and its ranking, not this flag, precisely so
        that no arbitrary cut-off drives the headline results.
        """
        self._require_fitted()
        self._check_feature_order(feature_names)
        raw = self._forest.predict(X)  # -1 anomaly, +1 normal
        return (raw == -1).astype(int)

    # -- persistence -----------------------------------------------------
    def save(self, path: Path | None = None) -> Path:
        """Persist the whole bundle: forest, feature order, calibration, config."""
        self._require_fitted()
        target = Path(path or DEFAULT_MODEL_PATH)
        target.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(
            {
                "config": self.config,
                "forest": self._forest,
                "train_scores_sorted": self._train_scores_sorted,
                "trained_at": self.trained_at,
                "n_train_sessions": self.n_train_sessions,
            },
            target,
        )
        return target

    @classmethod
    def load(cls, path: Path | None = None) -> "AnomalyDetector":
        source = Path(path or DEFAULT_MODEL_PATH)
        if not source.exists():
            raise FileNotFoundError(
                f"no trained detector at {source} - run "
                "`python -m scripts.train_detector` first"
            )
        bundle = joblib.load(source)
        config: DetectorConfig = bundle["config"]

        if config.feature_spec_version != FEATURE_SPEC_VERSION:
            raise ValueError(
                f"detector at {source} was trained for feature spec "
                f"{config.feature_spec_version}, but this code is "
                f"{FEATURE_SPEC_VERSION}. Retrain."
            )

        detector = cls(config)
        detector._forest = bundle["forest"]
        detector._train_scores_sorted = bundle["train_scores_sorted"]
        detector.trained_at = bundle["trained_at"]
        detector.n_train_sessions = bundle["n_train_sessions"]
        return detector

    # -- internals -------------------------------------------------------
    def _require_fitted(self) -> None:
        if self._forest is None:
            raise RuntimeError("detector is not trained yet - call fit()")

    def _check_feature_order(self, feature_names: list[str]) -> None:
        if list(feature_names) != list(self.config.feature_names):
            raise ValueError(
                "feature order mismatch between caller and trained detector.\n"
                f"  expected: {self.config.feature_names}\n"
                f"  got:      {list(feature_names)}"
            )
