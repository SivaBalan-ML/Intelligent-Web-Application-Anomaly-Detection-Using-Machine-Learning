"""
THE MOST IMPORTANT TESTS IN THE PROJECT.

Data leakage is the failure mode that produces no error message. If a
session's features are contaminated by information from its own future, the
model appears to work, the metrics look excellent, and every number in the
final report is invalid. Nothing crashes. Nothing warns.

These tests exist to make that failure loud.

Four things are checked:

    1. No FUTURE leakage   - adding later sessions cannot change an earlier
                             session's features.
    2. No CURRENT leakage  - a session is never part of its own baseline.
    3. No LABEL leakage    - scenario labels never reach the feature matrix.
    4. DETERMINISM         - the same data always produces the same numbers.
"""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.activity_types import ActivityType
from app.models import ScenarioLabel, Session
from app.session_manager import end_session, record_activity, start_session
from features.assemble import build_feature_matrix, fit_population_artifacts
from features.baseline import PopulationBaseline, UserBaseline
from features.spec import FEATURE_NAMES, METADATA_FIELDS


# ---------------------------------------------------------------------------
# Helper: build a simple, controlled session
# ---------------------------------------------------------------------------
def make_session(db, user, device, start, n_pages=5, n_downloads=1, minutes=10):
    """Create one closed session with a known number of activities."""
    session = start_session(db, user, start, device=device)
    db.flush()

    clock = start
    record_activity(db, session, ActivityType.LOGIN_SUCCESS, clock, device=device)

    for i in range(n_pages):
        clock += timedelta(seconds=30)
        record_activity(
            db,
            session,
            ActivityType.PAGE_VIEW,
            clock,
            page_path=f"/page{i % 4}",
            device=device,
        )

    for _ in range(n_downloads):
        clock += timedelta(seconds=20)
        record_activity(
            db,
            session,
            ActivityType.DOWNLOAD,
            clock,
            resource_name="file.pdf",
            bytes_transferred=100_000,
            device=device,
        )

    end = start + timedelta(minutes=minutes)
    end_session(db, session, end)
    db.flush()
    return session


def features_by_session(rows):
    return {r["session_id"]: r for r in rows}


# ---------------------------------------------------------------------------
# 1. FUTURE LEAKAGE - the headline test
# ---------------------------------------------------------------------------
def test_future_sessions_cannot_change_earlier_features(generator, db, start_date):
    """
    Build features. Then add MORE sessions afterwards in time. Then rebuild.

    Every original session's features must be byte-identical. If a later
    session can change an earlier one's numbers, the baseline is reading the
    future and every result built on it is invalid.
    """
    user = generator.users[0]
    device = generator.devices[user.id][0]

    # Ten ordinary sessions, one per day.
    for day in range(10):
        make_session(
            db, user, device, start_date + timedelta(days=day, hours=10),
            n_pages=5, n_downloads=1,
        )
    db.commit()

    # Freeze the population artifacts, exactly as production does: they are
    # fitted once at training time and shipped inside the model bundle.
    artifacts = fit_population_artifacts(db)

    before = features_by_session(build_feature_matrix(db, artifacts=artifacts))
    assert len(before) == 10

    # Now add five WILDLY different sessions, strictly later in time.
    # If any of these can influence the first ten, we have future leakage.
    for day in range(10, 15):
        make_session(
            db, user, device, start_date + timedelta(days=day, hours=10),
            n_pages=400, n_downloads=90, minutes=600,
        )
    db.commit()

    after = features_by_session(build_feature_matrix(db, artifacts=artifacts))
    assert len(after) == 15

    for session_id, original in before.items():
        for name in FEATURE_NAMES:
            assert original[name] == pytest.approx(after[session_id][name], abs=1e-12), (
                f"FUTURE LEAKAGE: feature '{name}' of session {session_id} changed "
                f"from {original[name]} to {after[session_id][name]} after later "
                "sessions were added."
            )


def test_deleting_future_sessions_does_not_change_earlier_features(
    generator, db, start_date
):
    """The mirror image of the test above - removal must not matter either."""
    user = generator.users[0]
    device = generator.devices[user.id][0]

    for day in range(12):
        make_session(db, user, device, start_date + timedelta(days=day, hours=9))
    db.commit()

    artifacts = fit_population_artifacts(db)
    with_all = features_by_session(build_feature_matrix(db, artifacts=artifacts))
    first_six = {sid: row for sid, row in with_all.items() if row["n_prior_sessions"] < 6}

    # Delete the last four sessions entirely.
    late = db.execute(
        select(Session).order_by(Session.started_at.desc()).limit(4)
    ).scalars().all()
    for session in late:
        db.delete(session)
    db.commit()

    after = features_by_session(build_feature_matrix(db, artifacts=artifacts))

    for session_id, original in first_six.items():
        if session_id not in after:
            continue
        for name in FEATURE_NAMES:
            assert original[name] == pytest.approx(after[session_id][name], abs=1e-12), (
                f"feature '{name}' of session {session_id} depended on sessions "
                "that came after it"
            )


def test_baseline_window_excludes_sessions_that_ended_later(generator, db, start_date):
    """
    Direct unit test of the point-in-time window.

    A session that has not finished before the one being scored started must
    not contribute to its baseline - its counts are not final yet.
    """
    baseline = UserBaseline(user_id=1, window_days=90, window_sessions=60)

    class FakeSession:
        def __init__(self, started, ended, device_id=1):
            self.started_at = started
            self.ended_at = ended
            self.device_id = device_id

    # A session that starts early but runs long, ending AFTER our cutoff.
    long_running = FakeSession(
        start_date, start_date + timedelta(hours=5)
    )
    baseline.add_session(long_running, {"n_downloads": 999.0}, [])

    # Score something that starts one hour in - the long session has not
    # ended yet, so it must not be in the window.
    as_of = start_date + timedelta(hours=1)
    assert baseline.n_prior_sessions(as_of) == 0

    population = PopulationBaseline.fit([{"n_downloads": 3.0}])
    center, _scale, n = baseline.stats_for("n_downloads", as_of, population)
    assert n == 0
    assert center == pytest.approx(3.0), "should have fallen back to population"


# ---------------------------------------------------------------------------
# 2. CURRENT-SESSION LEAKAGE
# ---------------------------------------------------------------------------
def test_session_is_not_in_its_own_baseline(generator, db, start_date):
    """
    A session must never contribute to the baseline it is scored against.

    Constructed so the answer is unambiguous: ten identical quiet sessions,
    then one enormous one. If the big session leaked into its own baseline
    it would pull its own median up and its z-score would collapse.
    """
    user = generator.users[0]
    device = generator.devices[user.id][0]

    for day in range(10):
        make_session(
            db, user, device, start_date + timedelta(days=day, hours=10),
            n_pages=5, n_downloads=1,
        )

    spike = make_session(
        db, user, device, start_date + timedelta(days=11, hours=10),
        n_pages=200, n_downloads=50, minutes=120,
    )
    db.commit()

    rows = features_by_session(build_feature_matrix(db))
    spike_row = rows[spike.id]

    # With a baseline of ~5 page views and near-zero MAD, 200 page views must
    # score at or near the clip.
    assert spike_row["z_page_views"] > 10.0, (
        f"z_page_views was only {spike_row['z_page_views']:.2f}. The spike "
        "session appears to have contaminated its own baseline."
    )
    assert spike_row["n_prior_sessions"] == 10


def test_first_session_of_a_user_has_no_history(generator, db, start_date):
    """The very first session cannot have any prior sessions."""
    user = generator.users[0]
    device = generator.devices[user.id][0]

    first = make_session(db, user, device, start_date + timedelta(hours=9))
    make_session(db, user, device, start_date + timedelta(days=1, hours=9))
    db.commit()

    rows = features_by_session(build_feature_matrix(db))

    assert rows[first.id]["n_prior_sessions"] == 0
    assert rows[first.id]["is_cold_start"] is True
    # No history means no page has been seen before, so novelty is defined
    # as 0.0 rather than 1.0 (see within_session.py).
    assert rows[first.id]["frac_pages_new_to_user"] == 0.0


def test_out_of_order_scoring_raises(start_date):
    """
    The independent guard fires if sessions are processed out of order.

    This is the safety net behind the structural guarantee: if a future
    refactor ever shuffles the processing order, this raises instead of
    silently leaking.
    """
    baseline = UserBaseline(user_id=1, window_days=90, window_sessions=60)

    class FakeSession:
        def __init__(self, started):
            self.started_at = started
            self.ended_at = started + timedelta(minutes=10)
            self.device_id = 1

    later = FakeSession(start_date + timedelta(days=5))
    baseline.add_session(later, {"n_downloads": 1.0}, [])

    with pytest.raises(ValueError, match="out-of-order"):
        baseline.assert_can_score(start_date + timedelta(days=1))


# ---------------------------------------------------------------------------
# 3. LABEL LEAKAGE
# ---------------------------------------------------------------------------
def test_feature_matrix_contains_no_label_columns(seeded, db):
    """No column in a feature row may be a label or hint at one."""
    rows = build_feature_matrix(db)
    assert rows

    allowed = set(FEATURE_NAMES) | set(METADATA_FIELDS)
    forbidden_words = ("anomal", "scenario", "label", "is_attack", "persona")

    for key in rows[0]:
        assert key in allowed, f"unexpected column in feature row: {key}"
        assert not any(w in key.lower() for w in forbidden_words), (
            f"column '{key}' looks like a label"
        )


def test_features_are_identical_with_and_without_labels(generator, db, start_date):
    """
    Deleting every scenario label must not change a single feature value.

    This proves the labels are not being read, rather than merely not being
    output.
    """
    user = generator.users[0]
    device = generator.devices[user.id][0]

    sessions = [
        make_session(db, user, device, start_date + timedelta(days=d, hours=10))
        for d in range(6)
    ]
    # Attach labels to half of them.
    for session in sessions[:3]:
        db.add(
            ScenarioLabel(
                session_id=session.id,
                is_anomaly=True,
                scenario_code="S01",
                scenario_name="Activity Volume Spike",
                note="test",
            )
        )
    db.commit()

    with_labels = features_by_session(build_feature_matrix(db))

    db.execute(ScenarioLabel.__table__.delete())
    db.commit()

    without_labels = features_by_session(build_feature_matrix(db))

    assert set(with_labels) == set(without_labels)
    for session_id in with_labels:
        for name in FEATURE_NAMES:
            assert with_labels[session_id][name] == pytest.approx(
                without_labels[session_id][name], abs=1e-12
            ), f"feature '{name}' changed when labels were removed - labels are leaking"


def test_scenario_labels_live_in_a_separate_table():
    """The answer key must not be a column on sessions or features."""
    from app.models import SessionFeature

    for model in (Session, SessionFeature):
        columns = {c.name for c in model.__table__.columns}
        for forbidden in ("is_anomaly", "scenario_code", "scenario_name", "label"):
            assert forbidden not in columns, (
                f"{model.__tablename__} has a label column '{forbidden}'"
            )


# ---------------------------------------------------------------------------
# 4. DETERMINISM
# ---------------------------------------------------------------------------
def test_feature_extraction_is_deterministic(seeded, db):
    """Running the pipeline twice on the same data gives identical output."""
    first = features_by_session(build_feature_matrix(db))
    second = features_by_session(build_feature_matrix(db))

    assert set(first) == set(second)
    for session_id in first:
        for name in FEATURE_NAMES:
            assert first[session_id][name] == pytest.approx(
                second[session_id][name], abs=1e-15
            ), f"feature '{name}' is not deterministic"


def test_activity_order_in_memory_does_not_affect_features(generator, db, start_date):
    """
    Features must not depend on the order rows come back from the database.

    Everything sorts by (timestamp, id) internally; this proves it.
    """
    from features.within_session import extract_within_session
    from app.models import Activity

    user = generator.users[0]
    device = generator.devices[user.id][0]
    session = make_session(db, user, device, start_date + timedelta(hours=9),
                           n_pages=12, n_downloads=3)
    db.commit()

    acts = db.execute(
        select(Activity).where(Activity.session_id == session.id)
    ).scalars().all()

    forward = extract_within_session(session, list(acts))
    backward = extract_within_session(session, list(reversed(acts)))

    for name, value in forward.items():
        assert value == pytest.approx(backward[name], abs=1e-12), (
            f"feature '{name}' depends on input row order"
        )


# ---------------------------------------------------------------------------
# 5. POPULATION-LEVEL LEAKAGE
# ---------------------------------------------------------------------------
# The tests above cover per-user leakage. These cover the subtler global kind:
# the shared population baseline and page-transition model absorbing data
# recorded AFTER the sessions they are used to score.
#
# This is a real bug that these tests caught during development. The artifacts
# were originally refitted on every build, so adding new sessions inside the
# warm-up window silently changed the features of older sessions.
# ---------------------------------------------------------------------------
def test_population_artifacts_ignore_post_cutoff_sessions(generator, db, start_date):
    """
    Sessions after the warm-up cutoff must not affect the fitted artifacts.

    Fit once on a short history, then add far-future sessions with wildly
    different behaviour and refit. Because those sessions fall outside the
    warm-up window, the artifacts must come out identical.
    """
    user = generator.users[0]
    device = generator.devices[user.id][0]

    for day in range(5):
        make_session(db, user, device, start_date + timedelta(days=day, hours=10))
    db.commit()

    first = fit_population_artifacts(db)

    # Well past the 14-day warm-up cutoff, and behaviourally extreme.
    for day in range(60, 70):
        make_session(
            db, user, device, start_date + timedelta(days=day, hours=3),
            n_pages=500, n_downloads=200, minutes=900,
        )
    db.commit()

    second = fit_population_artifacts(db)

    assert first.n_warmup_sessions == second.n_warmup_sessions
    assert first.warmup_cutoff == second.warmup_cutoff
    for name, value in first.population.centers.items():
        assert value == pytest.approx(second.population.centers[name], abs=1e-12), (
            f"POPULATION LEAKAGE: center for '{name}' changed after sessions "
            "outside the warm-up window were added"
        )
    assert first.transitions.n_transitions == second.transitions.n_transitions


def test_artifacts_survive_a_save_load_round_trip(generator, db, start_date, tmp_path):
    """
    Frozen artifacts must reload exactly, or a rebuild would silently produce
    different features from the same data.
    """
    from features.artifacts import PopulationArtifacts

    user = generator.users[0]
    device = generator.devices[user.id][0]
    for day in range(6):
        make_session(db, user, device, start_date + timedelta(days=day, hours=10))
    db.commit()

    original = fit_population_artifacts(db)
    path = original.save(tmp_path / "population.json")
    reloaded = PopulationArtifacts.load(path)

    assert reloaded is not None
    assert reloaded.population.centers == original.population.centers
    assert reloaded.population.scales == original.population.scales
    assert reloaded.transitions.n_transitions == original.transitions.n_transitions

    # And the features they produce must match exactly.
    a = features_by_session(build_feature_matrix(db, artifacts=original))
    b = features_by_session(build_feature_matrix(db, artifacts=reloaded))
    for session_id in a:
        for name in FEATURE_NAMES:
            assert a[session_id][name] == pytest.approx(b[session_id][name], abs=1e-12)


def test_stale_artifacts_are_rejected(tmp_path):
    """
    Artifacts fitted under a different feature spec must refuse to load.

    Silently using them could pair a 32-feature vector with baselines fitted
    for a different set of quantities.
    """
    import json

    from features.artifacts import PopulationArtifacts

    path = tmp_path / "stale.json"
    path.write_text(
        json.dumps(
            {
                "feature_spec_version": "1.0.0",
                "fitted_at": "2026-01-01T00:00:00+00:00",
                "warmup_cutoff": "2026-01-15T00:00:00+00:00",
                "n_warmup_sessions": 10,
                "population": {},
                "transitions": {},
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="feature spec"):
        PopulationArtifacts.load(path)
