"""
Loading the feature matrix and (separately) the evaluation labels.

The separation here is structural, not just conventional. There are two public
loaders:

    load_model_input(db)   -> features + metadata, NO labels. This is the ONLY
                              thing training and inference are allowed to touch.
    load_eval_labels(db)   -> the scenario answer key. Used AFTER scoring, to
                              measure how well the detector did.

Because they are different functions returning different objects, there is no
path by which the training code can read a label. The evaluation code joins the
two by session_id at the very end, on its own.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.models import ScenarioLabel, SessionFeature, User
from features.spec import FEATURE_NAMES, METADATA_FIELDS


@dataclass
class ModelInput:
    """The detector's world. Contains no labels, by construction."""

    #: (n_sessions, n_features) float array, columns in canonical spec order.
    X: np.ndarray
    #: Feature names, in the exact order of X's columns.
    feature_names: list[str]
    #: session_id for each row of X, same order.
    session_ids: np.ndarray
    #: user_id for each row of X, same order.
    user_ids: np.ndarray
    #: is_cold_start metadata (NOT a feature - kept for slicing during eval).
    is_cold_start: np.ndarray
    #: The persona of each row's user (generator bookkeeping, eval-only).
    personas: np.ndarray

    def __len__(self) -> int:
        return self.X.shape[0]

    def subset_columns(self, names: list[str]) -> np.ndarray:
        """Return X restricted to the given feature names, in that order.

        Used by the ablation study to train on a subset of blocks without
        recomputing anything.
        """
        index = {name: i for i, name in enumerate(self.feature_names)}
        cols = [index[name] for name in names]
        return self.X[:, cols]


def load_model_input(db: DbSession, feature_names: list[str] | None = None) -> ModelInput:
    """
    Read the stored feature matrix. No labels are touched here.

    Rows are returned sorted by session_id so the ordering is deterministic
    and reproducible across runs.
    """
    names = feature_names or FEATURE_NAMES

    rows = (
        db.execute(select(SessionFeature).order_by(SessionFeature.session_id))
        .scalars()
        .all()
    )
    if not rows:
        raise ValueError(
            "no rows in session_features - run `python -m scripts.build_features` first"
        )

    personas = {u.id: u.persona for u in db.execute(select(User)).scalars().all()}

    X = np.array(
        [[float(getattr(r, name)) for name in names] for r in rows], dtype=float
    )
    session_ids = np.array([r.session_id for r in rows], dtype=np.int64)
    user_ids = np.array([r.user_id for r in rows], dtype=np.int64)
    cold = np.array([bool(r.is_cold_start) for r in rows], dtype=bool)
    persona_arr = np.array([personas.get(r.user_id, "unknown") for r in rows])

    # Guard: the model must never receive a NaN or infinity.
    if not np.all(np.isfinite(X)):
        bad = np.argwhere(~np.isfinite(X))
        raise ValueError(f"non-finite feature values at (row, col) = {bad[:5].tolist()}")

    return ModelInput(
        X=X,
        feature_names=list(names),
        session_ids=session_ids,
        user_ids=user_ids,
        is_cold_start=cold,
        personas=persona_arr,
    )


def load_eval_labels(db: DbSession) -> pd.DataFrame:
    """
    Read the scenario answer key. FOR EVALUATION ONLY.

    Returns one row per labelled session: session_id, scenario_code,
    scenario_name. A session absent from this table is a normal session.
    """
    rows = db.execute(
        select(
            ScenarioLabel.session_id,
            ScenarioLabel.scenario_code,
            ScenarioLabel.scenario_name,
        )
    ).all()
    return pd.DataFrame(
        rows, columns=["session_id", "scenario_code", "scenario_name"]
    )


def label_vector(session_ids: np.ndarray, labels: pd.DataFrame) -> np.ndarray:
    """
    Build a 0/1 ground-truth vector aligned to `session_ids`.

    1 = this session was deliberately made anomalous by some scenario.
    0 = normal.

    This is the join between model output and the oracle. It happens here, in
    the evaluation path, and nowhere near training.
    """
    anomalous = set(labels["session_id"].tolist())
    return np.array([1 if sid in anomalous else 0 for sid in session_ids], dtype=int)


def scenario_map(session_ids: np.ndarray, labels: pd.DataFrame) -> dict[int, str]:
    """session_id -> scenario_code, for the labelled sessions only."""
    lookup = dict(zip(labels["session_id"], labels["scenario_code"]))
    return {int(sid): lookup[sid] for sid in session_ids if sid in lookup}


# Sanity check used by tests: the metadata fields we rely on are real.
assert set(METADATA_FIELDS) >= {"session_id", "user_id", "is_cold_start"}
