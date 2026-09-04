"""
STEP 1 - feature correlation analysis.

Two correlation measures are computed because the features are not all
Gaussian:

    Pearson  - linear correlation. Sensitive to the heavy tails that several
               of these features have (z-scores clipped at +-20, log_total_bytes,
               count features with occasional huge spikes).
    Spearman - rank correlation. Insensitive to monotone re-scaling and to
               those tails, so it catches "these two always move together"
               even when the relationship is not a straight line.

A pair is flagged as redundant only if it is highly correlated under BOTH
measures. Agreement between a linear and a rank measure is much stronger
evidence of true redundancy than either alone.

Nothing here deletes a feature. It PROPOSES removals with a written reason,
and the ablation study (step 2) then checks whether acting on those proposals
actually costs any detection signal.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from features.spec import BLOCK_A, BLOCK_B, BLOCK_C, BLOCK_D, Z_SOURCE

#: A pair must clear this under BOTH Pearson and Spearman to be called redundant.
REDUNDANCY_THRESHOLD = 0.95


def _block_of(name: str) -> str:
    if name in BLOCK_A:
        return "A"
    if name in BLOCK_B:
        return "B"
    if name in BLOCK_C:
        return "C"
    if name in BLOCK_D:
        return "D"
    return "?"


@dataclass
class RedundantPair:
    a: str
    b: str
    pearson: float
    spearman: float
    #: Which of the pair we propose to keep, and why.
    keep: str
    drop: str
    reason: str


def correlation_matrices(
    X: np.ndarray, feature_names: list[str]
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (pearson, spearman) correlation matrices as labelled frames."""
    frame = pd.DataFrame(X, columns=feature_names)

    # A constant column has undefined correlation; guard so it shows as 0, not NaN.
    pearson = frame.corr(method="pearson").fillna(0.0)

    rho, _ = spearmanr(X)
    if np.ndim(rho) == 0:  # scipy returns a scalar for 2 columns
        rho = np.array([[1.0, rho], [rho, 1.0]])
    spearman = pd.DataFrame(
        np.nan_to_num(rho, nan=0.0), index=feature_names, columns=feature_names
    )
    return pearson, spearman


def _choose_keep(a: str, b: str) -> tuple[str, str, str]:
    """
    Decide which feature of a redundant pair to retain.

    Preference order, most important first:
      1. Keep a Block B (per-user relative) feature over a Block A (raw) one -
         the relative feature is the entire point of the project.
      2. Keep the more fundamental / less derived raw feature.
      3. Otherwise keep the alphabetically-first name (deterministic).
    """
    block_a, block_b = _block_of(a), _block_of(b)

    # Rule 1: relative beats raw.
    if block_a == "B" and block_b != "B":
        return a, b, "kept the per-user relative feature over the raw count"
    if block_b == "B" and block_a != "B":
        return b, a, "kept the per-user relative feature over the raw count"

    # Rule 2: total_events is a superset of n_page_views; keep the broader one
    # only if the narrower adds nothing. We keep total_events (it counts every
    # activity type, not just page views).
    fundamental = {
        "n_page_views": "total_events",
        "n_distinct_pages": "n_page_views",
    }
    if fundamental.get(a) == b:
        return b, a, f"{b} subsumes {a} (it counts a superset of events)"
    if fundamental.get(b) == a:
        return a, b, f"{a} subsumes {b} (it counts a superset of events)"

    keep, drop = sorted([a, b])
    return keep, drop, "kept alphabetically-first name (no principled reason to prefer either)"


def find_redundant_pairs(
    X: np.ndarray,
    feature_names: list[str],
    threshold: float = REDUNDANCY_THRESHOLD,
) -> list[RedundantPair]:
    """
    Flag feature pairs that are redundant under BOTH correlation measures.

    A Block B z-score is never flagged against its OWN Block A source even if
    they correlate: the whole design intends z_page_views to track
    n_page_views. Removing the source would break the baseline; removing the
    z-score would defeat the project. That pairing is excluded by design.
    """
    pearson, spearman = correlation_matrices(X, feature_names)

    # z_x is meant to track its source; don't flag that intended relationship.
    intended = set()
    for z_name, source in Z_SOURCE.items():
        intended.add(frozenset((z_name, source)))

    pairs: list[RedundantPair] = []
    n = len(feature_names)
    for i in range(n):
        for j in range(i + 1, n):
            a, b = feature_names[i], feature_names[j]
            if frozenset((a, b)) in intended:
                continue
            p = abs(pearson.iloc[i, j])
            s = abs(spearman.iloc[i, j])
            if p >= threshold and s >= threshold:
                keep, drop, reason = _choose_keep(a, b)
                pairs.append(
                    RedundantPair(
                        a=a, b=b,
                        pearson=float(pearson.iloc[i, j]),
                        spearman=float(spearman.iloc[i, j]),
                        keep=keep, drop=drop, reason=reason,
                    )
                )
    # Strongest correlations first.
    pairs.sort(key=lambda pr: min(abs(pr.pearson), abs(pr.spearman)), reverse=True)
    return pairs


def proposed_removals(pairs: list[RedundantPair]) -> list[str]:
    """
    Collapse the flagged pairs into a de-duplicated removal list.

    If A-B and A-C are both redundant and B, C are both marked 'drop', we
    return {B, C}. A feature already being kept elsewhere is never dropped.
    """
    keep = {p.keep for p in pairs}
    drop = {p.drop for p in pairs}
    # Never drop something another pair insists on keeping.
    return sorted(drop - keep)


def top_correlations(
    X: np.ndarray, feature_names: list[str], k: int = 15
) -> pd.DataFrame:
    """The k most-correlated pairs overall, for the report (both measures)."""
    pearson, spearman = correlation_matrices(X, feature_names)
    records = []
    n = len(feature_names)
    for i in range(n):
        for j in range(i + 1, n):
            records.append(
                {
                    "feature_a": feature_names[i],
                    "block_a": _block_of(feature_names[i]),
                    "feature_b": feature_names[j],
                    "block_b": _block_of(feature_names[j]),
                    "pearson": float(pearson.iloc[i, j]),
                    "spearman": float(spearman.iloc[i, j]),
                }
            )
    frame = pd.DataFrame(records)
    frame["min_abs"] = frame[["pearson", "spearman"]].abs().min(axis=1)
    return frame.sort_values("min_abs", ascending=False).head(k).drop(columns="min_abs")
