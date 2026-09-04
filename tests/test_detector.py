"""
Phase 3 - anomaly-detector tests.

Two jobs:

  STEP 5 - the central personalisation property, verified end to end through
           the ACTUAL feature pipeline and the ACTUAL Isolation Forest, not
           just the z-score arithmetic in isolation.

  STEP 6 - leakage and reproducibility protection specific to the detector:
           frozen artifacts, frozen model, feature ordering, determinism, and
           the guarantee that training never sees a label.

Where a Phase 2 test already covers something (per-session feature leakage,
label separation in the feature matrix), it is NOT duplicated here. These
tests concern the detector layer that sits on top.
"""

from datetime import timedelta

import numpy as np
import pytest
from sqlalchemy import select

from app.activity_types import ActivityType
from app.models import ScenarioLabel, Session, SessionFeature
from app.session_manager import end_session, record_activity, start_session
from detector.dataset import ModelInput, label_vector, load_eval_labels
from detector.model import AnomalyDetector, DetectorConfig
from features.artifacts import PopulationArtifacts
from features.assemble import build_feature_matrix, fit_population_artifacts
from features.spec import FEATURE_NAMES


# ---------------------------------------------------------------------------
# Helpers - build feature rows into a ModelInput without touching the DB store
# ---------------------------------------------------------------------------
def make_session(db, user, device, start, n_pages=5, n_downloads=1, minutes=10):
    session = start_session(db, user, start, device=device)
    db.flush()
    clock = start
    record_activity(db, session, ActivityType.LOGIN_SUCCESS, clock, device=device)
    for i in range(n_pages):
        clock += timedelta(seconds=30)
        record_activity(db, session, ActivityType.PAGE_VIEW, clock,
                        page_path=f"/page{i % 4}", device=device)
    for _ in range(n_downloads):
        clock += timedelta(seconds=20)
        record_activity(db, session, ActivityType.DOWNLOAD, clock,
                        resource_name="file.pdf", bytes_transferred=100_000,
                        device=device)
    end_session(db, session, start + timedelta(minutes=minutes))
    db.flush()
    return session


def rows_to_model_input(rows, personas=None) -> ModelInput:
    """Turn feature-matrix rows into a ModelInput (the detector's expected type)."""
    personas = personas or {}
    X = np.array([[float(r[name]) for name in FEATURE_NAMES] for r in rows], dtype=float)
    return ModelInput(
        X=X,
        feature_names=list(FEATURE_NAMES),
        session_ids=np.array([r["session_id"] for r in rows], dtype=np.int64),
        user_ids=np.array([r["user_id"] for r in rows], dtype=np.int64),
        is_cold_start=np.array([bool(r["is_cold_start"]) for r in rows], dtype=bool),
        personas=np.array([personas.get(r["user_id"], "unknown") for r in rows]),
    )


def train_on(rows, seed=42) -> AnomalyDetector:
    data = rows_to_model_input(rows)
    config = DetectorConfig(random_seed=seed)
    return AnomalyDetector(config).fit(data.X, FEATURE_NAMES), data


# ===========================================================================
# STEP 5 - THE CENTRAL PERSONALISATION PROPERTY, END TO END
# ===========================================================================
def test_same_absolute_volume_is_ranked_by_who_did_it(seeded, db, start_date):
    """
    The User A / User B argument, through the real detector.

    A light user and a heavy user each do a session of the SAME absolute size.
    For the light user this is a big jump above their baseline; for the heavy
    user it is ordinary. The detector must score the light user's session
    higher - decided by each user's own history, not by the raw count.

    No threshold is asserted. Only the RANKING is, exactly as in Phase 2.
    """
    # Establish two very different baselines over the settling period.
    light = seeded.users[0]
    heavy = seeded.users[1]
    light_dev = seeded.devices[light.id][0]
    heavy_dev = seeded.devices[heavy.id][0]

    # 20 quiet sessions each, well after the warm-up window.
    base = start_date + timedelta(days=20)
    for i in range(20):
        when = base + timedelta(days=i)
        make_session(db, light, light_dev, when, n_pages=3, n_downloads=0, minutes=8)
        make_session(db, heavy, heavy_dev, when.replace(hour=14),
                     n_pages=40, n_downloads=6, minutes=90)
    db.commit()

    # Now each does a ~25-page session. Same absolute size.
    probe_day = base + timedelta(days=25)
    light_probe = make_session(db, light, light_dev, probe_day,
                               n_pages=25, n_downloads=3, minutes=30)
    heavy_probe = make_session(db, heavy, heavy_dev, probe_day.replace(hour=14),
                               n_pages=25, n_downloads=3, minutes=30)
    db.commit()

    artifacts = fit_population_artifacts(db)
    rows = build_feature_matrix(db, artifacts=artifacts)
    detector, data = train_on(rows)

    scores = detector.raw_score(data.X, FEATURE_NAMES)
    by_id = {int(sid): scores[i] for i, sid in enumerate(data.session_ids)}

    light_score = by_id[light_probe.id]
    heavy_score = by_id[heavy_probe.id]

    assert light_score > heavy_score, (
        f"the SAME 25-page session scored {light_score:.3f} for the light user "
        f"and {heavy_score:.3f} for the heavy user. The light user's much larger "
        "personal deviation should rank higher - the whole project rests on this."
    )


# ===========================================================================
# STEP 6.1 - future sessions cannot change the FROZEN population artifacts
# ===========================================================================
def test_training_does_not_refit_population_artifacts(seeded, db, start_date):
    """
    Retraining the detector on more data must not change the frozen population
    artifacts. The detector consumes features; it never refits the artifacts
    that produced them.
    """
    artifacts = fit_population_artifacts(db)
    before = artifacts.to_dict()

    # Add a pile of new sessions and rebuild features + retrain.
    user = seeded.users[3]
    device = seeded.devices[user.id][0]
    for i in range(10):
        make_session(db, user, device, start_date + timedelta(days=30, hours=i))
    db.commit()

    rows = build_feature_matrix(db, artifacts=artifacts)
    train_on(rows)

    # The artifacts object is unchanged - it was passed in, never refitted.
    assert artifacts.to_dict() == before


# ===========================================================================
# STEP 6.4 - inference uses the FROZEN model; scoring never retrains
# ===========================================================================
def test_save_load_round_trip_produces_identical_scores(seeded, db, tmp_path):
    artifacts = fit_population_artifacts(db)
    rows = build_feature_matrix(db, artifacts=artifacts)
    detector, data = train_on(rows)

    before = detector.raw_score(data.X, FEATURE_NAMES)
    norm_before = detector.anomaly_score(data.X, FEATURE_NAMES)

    path = tmp_path / "iforest.joblib"
    detector.save(path)
    reloaded = AnomalyDetector.load(path)

    after = reloaded.raw_score(data.X, FEATURE_NAMES)
    norm_after = reloaded.anomaly_score(data.X, FEATURE_NAMES)

    np.testing.assert_array_almost_equal(before, after, decimal=10)
    np.testing.assert_array_almost_equal(norm_before, norm_after, decimal=10)


def test_scoring_the_same_matrix_twice_is_identical(seeded, db):
    """Inference is a pure function of (frozen model, feature matrix)."""
    artifacts = fit_population_artifacts(db)
    rows = build_feature_matrix(db, artifacts=artifacts)
    detector, data = train_on(rows)

    first = detector.raw_score(data.X, FEATURE_NAMES)
    second = detector.raw_score(data.X, FEATURE_NAMES)
    np.testing.assert_array_equal(first, second)


# ===========================================================================
# STEP 6.5 - feature ordering cannot silently change
# ===========================================================================
def test_detector_rejects_wrong_feature_order(seeded, db):
    artifacts = fit_population_artifacts(db)
    rows = build_feature_matrix(db, artifacts=artifacts)
    detector, data = train_on(rows)

    shuffled = list(FEATURE_NAMES)
    shuffled[0], shuffled[1] = shuffled[1], shuffled[0]

    with pytest.raises(ValueError, match="feature order mismatch"):
        detector.raw_score(data.X, shuffled)


def test_detector_rejects_wrong_column_count(seeded, db):
    artifacts = fit_population_artifacts(db)
    rows = build_feature_matrix(db, artifacts=artifacts)
    detector, data = train_on(rows)

    with pytest.raises(ValueError):
        # Drop a column but keep the full name list -> mismatch.
        detector.raw_score(data.X[:, :-1], FEATURE_NAMES)


# ===========================================================================
# STEP 6.6 - reproducibility with an explicit seed
# ===========================================================================
def test_same_seed_same_data_gives_identical_models(seeded, db):
    artifacts = fit_population_artifacts(db)
    rows = build_feature_matrix(db, artifacts=artifacts)
    data = rows_to_model_input(rows)

    a = AnomalyDetector(DetectorConfig(random_seed=7)).fit(data.X, FEATURE_NAMES)
    b = AnomalyDetector(DetectorConfig(random_seed=7)).fit(data.X, FEATURE_NAMES)

    np.testing.assert_array_almost_equal(
        a.raw_score(data.X, FEATURE_NAMES),
        b.raw_score(data.X, FEATURE_NAMES),
        decimal=10,
    )


def test_different_seed_can_differ_but_stays_close(seeded, db):
    """Different seeds give different forests, but the ranking is stable."""
    artifacts = fit_population_artifacts(db)
    rows = build_feature_matrix(db, artifacts=artifacts)
    data = rows_to_model_input(rows)

    a = AnomalyDetector(DetectorConfig(random_seed=1)).fit(data.X, FEATURE_NAMES)
    b = AnomalyDetector(DetectorConfig(random_seed=2)).fit(data.X, FEATURE_NAMES)

    sa = a.raw_score(data.X, FEATURE_NAMES)
    sb = b.raw_score(data.X, FEATURE_NAMES)
    # Spearman rank correlation between the two score orderings should be high.
    from scipy.stats import spearmanr
    rho, _ = spearmanr(sa, sb)
    assert rho > 0.95, f"two seeds disagreed on the ranking (rho={rho:.3f})"


# ===========================================================================
# STEP 6.3 - training never reads a label (detector layer)
# ===========================================================================
def test_training_ignores_scenario_labels(seeded, db, start_date):
    """
    Deleting every scenario label must not change the trained detector at all.

    If training read the labels, removing them would change the model. It does
    not, because the detector only ever sees the feature matrix.
    """
    artifacts = fit_population_artifacts(db)

    # Manufacture a couple of labels so there is something to delete.
    some = db.execute(select(Session.id).limit(3)).scalars().all()
    for sid in some:
        db.add(ScenarioLabel(session_id=sid, is_anomaly=True,
                             scenario_code="S99", scenario_name="test"))
    db.commit()

    rows = build_feature_matrix(db, artifacts=artifacts)
    data = rows_to_model_input(rows)
    with_labels = AnomalyDetector(DetectorConfig(random_seed=3)).fit(
        data.X, FEATURE_NAMES
    ).raw_score(data.X, FEATURE_NAMES)

    db.execute(ScenarioLabel.__table__.delete())
    db.commit()

    rows2 = build_feature_matrix(db, artifacts=artifacts)
    data2 = rows_to_model_input(rows2)
    without_labels = AnomalyDetector(DetectorConfig(random_seed=3)).fit(
        data2.X, FEATURE_NAMES
    ).raw_score(data2.X, FEATURE_NAMES)

    np.testing.assert_array_almost_equal(with_labels, without_labels, decimal=10)


# ===========================================================================
# Basic detector sanity
# ===========================================================================
def test_anomaly_score_is_in_unit_interval_and_monotonic(seeded, db):
    artifacts = fit_population_artifacts(db)
    rows = build_feature_matrix(db, artifacts=artifacts)
    detector, data = train_on(rows)

    raw = detector.raw_score(data.X, FEATURE_NAMES)
    norm = detector.anomaly_score(data.X, FEATURE_NAMES)

    assert norm.min() >= 0.0 and norm.max() <= 1.0
    # Monotonic: sorting by raw and by normalised gives the same order.
    assert np.array_equal(np.argsort(raw, kind="stable"),
                          np.argsort(norm, kind="stable"))


def test_injected_scenarios_tend_to_outrank_normal_sessions(seeded, db):
    """
    A coarse end-to-end smoke test: on the seeded data with a few scenarios,
    the labelled sessions should on average rank above the median. This is a
    sanity floor, not the real evaluation (that lives in scripts).
    """
    # The seeded fixture has only normal history, so inject one obvious anomaly.
    user = seeded.users[2]
    device = seeded.devices[user.id][0]
    from datetime import datetime, timezone
    spike_day = min(s.started_at for s in db.execute(select(Session)).scalars().all())
    spike_day = spike_day.replace(tzinfo=timezone.utc) if spike_day.tzinfo is None else spike_day
    spike = make_session(db, user, device, spike_day + timedelta(days=13, hours=2),
                         n_pages=300, n_downloads=50, minutes=15)
    db.add(ScenarioLabel(session_id=spike.id, is_anomaly=True,
                         scenario_code="S01", scenario_name="Activity Volume Spike"))
    db.commit()

    artifacts = fit_population_artifacts(db)
    rows = build_feature_matrix(db, artifacts=artifacts)
    detector, data = train_on(rows)
    scores = detector.raw_score(data.X, FEATURE_NAMES)

    by_id = {int(sid): scores[i] for i, sid in enumerate(data.session_ids)}
    spike_score = by_id[spike.id]
    assert spike_score > np.median(scores), (
        "a 300-page, 50-download spike should rank above the median session"
    )
