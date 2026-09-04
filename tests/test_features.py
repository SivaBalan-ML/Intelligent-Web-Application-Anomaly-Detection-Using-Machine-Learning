"""
Feature extraction tests.

Block A features are checked against hand-computed values, so a silent change
in arithmetic is caught immediately. Blocks C and D are checked for the
behaviours they exist to capture.

The night-shift tests matter most for the project's credibility: they prove
the system has not degenerated into "activity at 3 a.m. is suspicious".
"""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.activity_types import ActivityType
from app.models import Activity, User
from app.session_manager import end_session, record_activity, start_session
from features.assemble import build_feature_matrix
from features.baseline import UserBaseline
from features.context import SessionHistory, compute_context_block
from features.relative import compute_temporal_block
from features.spec import FEATURE_NAMES, N_FEATURES
from features.transitions import PageTransitionModel
from features.within_session import extract_within_session


# ---------------------------------------------------------------------------
# Block A - checked against hand-computed values
# ---------------------------------------------------------------------------
def test_block_a_matches_hand_computed_values(generator, db, start_date):
    """
    A session built by hand: 6 page views over 4 distinct pages, 2 downloads
    of 100,000 bytes each, 1 failed login, lasting exactly 10 minutes.
    """
    user = generator.users[0]
    device = generator.devices[user.id][0]

    session = start_session(db, user, start_date, device=device)
    db.flush()

    clock = start_date
    record_activity(db, session, ActivityType.LOGIN_FAILED, clock,
                    status_code=401, device=device)
    clock += timedelta(seconds=10)
    record_activity(db, session, ActivityType.LOGIN_SUCCESS, clock, device=device)

    for page in ["/a", "/b", "/c", "/d", "/a", "/b"]:
        clock += timedelta(seconds=30)
        record_activity(db, session, ActivityType.PAGE_VIEW, clock,
                        page_path=page, device=device)

    for _ in range(2):
        clock += timedelta(seconds=30)
        record_activity(db, session, ActivityType.DOWNLOAD, clock,
                        resource_name="f.pdf", bytes_transferred=100_000,
                        device=device)

    end_session(db, session, start_date + timedelta(minutes=10))
    db.flush()

    acts = db.execute(
        select(Activity).where(Activity.session_id == session.id)
    ).scalars().all()
    f = extract_within_session(session, acts)

    assert f["session_duration_min"] == pytest.approx(10.0)
    assert f["n_page_views"] == 6
    assert f["n_distinct_pages"] == 4
    assert f["n_downloads"] == 2
    assert f["n_failed_logins"] == 1
    assert f["total_events"] == 10          # 1 failed + 1 login + 6 pages + 2 downloads
    assert f["actions_per_min"] == pytest.approx(1.0)   # 10 events / 10 min
    assert f["page_repeat_ratio"] == pytest.approx(6 / 4)
    assert f["downloads_per_page"] == pytest.approx(2 / 6)
    assert f["error_rate"] == pytest.approx(1 / 10)     # the 401
    assert f["log_total_bytes"] == pytest.approx(pytest.approx(12.206, abs=0.01))


def test_every_feature_name_is_produced(seeded, db):
    """The pipeline must emit exactly the 32 features in the spec."""
    rows = build_feature_matrix(db)
    assert rows

    for name in FEATURE_NAMES:
        assert name in rows[0], f"missing feature: {name}"
    assert len([k for k in rows[0] if k in FEATURE_NAMES]) == N_FEATURES


def test_all_features_are_finite(seeded, db):
    """No NaN or infinity may reach the model."""
    import math

    rows = build_feature_matrix(db)
    for row in rows:
        for name in FEATURE_NAMES:
            value = row[name]
            assert isinstance(value, (int, float, bool)), f"{name} is {type(value)}"
            assert math.isfinite(float(value)), f"{name} = {value} in session {row['session_id']}"


def test_empty_session_does_not_crash(generator, db, start_date):
    """A login with no further activity must still produce a valid vector."""
    user = generator.users[0]
    device = generator.devices[user.id][0]

    session = start_session(db, user, start_date, device=device)
    db.flush()
    record_activity(db, session, ActivityType.LOGIN_SUCCESS, start_date, device=device)
    end_session(db, session, start_date + timedelta(seconds=5))
    db.commit()

    rows = build_feature_matrix(db)
    row = next(r for r in rows if r["session_id"] == session.id)

    assert row["n_page_views"] == 0
    assert row["n_distinct_pages"] == 0
    assert row["page_repeat_ratio"] == 0.0
    assert row["cv_inter_event_gap"] == 0.0
    # Guarded denominator: a 5-second session must not report a huge rate.
    assert row["actions_per_min"] <= 1.0


# ---------------------------------------------------------------------------
# Timing regularity - the machine-like-behaviour signal
# ---------------------------------------------------------------------------
def test_regular_timing_scores_lower_than_bursty_timing(generator, db, start_date):
    """
    A script fires at a constant rate; a human clicks in bursts and pauses.

    Both sessions here have the same number of actions over the same period,
    so only the regularity differs.
    """
    user = generator.users[0]
    device = generator.devices[user.id][0]

    def build(gaps, offset_days):
        start = start_date + timedelta(days=offset_days)
        session = start_session(db, user, start, device=device)
        db.flush()
        clock = start
        record_activity(db, session, ActivityType.LOGIN_SUCCESS, clock, device=device)
        for gap in gaps:
            clock += timedelta(seconds=gap)
            record_activity(db, session, ActivityType.PAGE_VIEW, clock,
                            page_path="/a", device=device)
        end_session(db, session, clock + timedelta(seconds=5))
        db.flush()
        acts = db.execute(
            select(Activity).where(Activity.session_id == session.id)
        ).scalars().all()
        return extract_within_session(session, acts)

    scripted = build([10] * 20, 0)
    human = build([2, 45, 3, 60, 1, 90, 2, 30, 120, 1, 4, 75, 2, 55, 3, 40, 1, 88, 2, 33], 1)

    assert scripted["cv_inter_event_gap"] < 0.1, "constant gaps should give cv near 0"
    assert human["cv_inter_event_gap"] > 0.5, "bursty gaps should give a high cv"


# ---------------------------------------------------------------------------
# NIGHT SHIFT - the credibility test
# ---------------------------------------------------------------------------
def test_night_shift_user_is_not_penalised_for_working_at_night(
    generator, db, start_date
):
    """
    A user who ALWAYS works at 03:00 must find 03:00 unremarkable.

    If this fails, the system has become a "night is suspicious" rule and
    would flag every night-shift worker on every shift they ever work.
    """
    baseline = UserBaseline(user_id=1, window_days=90, window_sessions=60)

    class FakeSession:
        def __init__(self, started):
            self.started_at = started
            self.ended_at = started + timedelta(minutes=30)
            self.device_id = 1

    # Thirty nights of history, all starting at 03:00.
    for day in range(30):
        when = start_date.replace(hour=3) + timedelta(days=day)
        baseline.add_session(FakeSession(when), {"n_downloads": 2.0}, [])

    as_of = start_date.replace(hour=3) + timedelta(days=31)
    block_c = compute_temporal_block(FakeSession(as_of), baseline, as_of)

    assert block_c["hour_rarity_for_user"] < 0.3, (
        f"a night-shift user's 03:00 session scored rarity "
        f"{block_c['hour_rarity_for_user']:.3f} - the system is treating night "
        "work as inherently unusual"
    )


def test_same_hour_is_rare_for_a_day_worker_but_not_for_a_night_worker(
    generator, db, start_date
):
    """
    The same clock time, opposite verdicts, decided purely by each user's own
    history. This is the per-user principle applied to time of day.
    """

    class FakeSession:
        def __init__(self, started):
            self.started_at = started
            self.ended_at = started + timedelta(minutes=30)
            self.device_id = 1

    def build_baseline(hour):
        baseline = UserBaseline(user_id=1, window_days=90, window_sessions=60)
        for day in range(30):
            when = start_date.replace(hour=hour) + timedelta(days=day)
            baseline.add_session(FakeSession(when), {"n_downloads": 2.0}, [])
        return baseline

    night_worker = build_baseline(3)
    day_worker = build_baseline(10)

    at_3am = start_date.replace(hour=3) + timedelta(days=31)

    night_rarity = compute_temporal_block(
        FakeSession(at_3am), night_worker, at_3am
    )["hour_rarity_for_user"]
    day_rarity = compute_temporal_block(
        FakeSession(at_3am), day_worker, at_3am
    )["hour_rarity_for_user"]

    assert day_rarity > night_rarity + 0.5, (
        f"03:00 scored {day_rarity:.3f} for the day worker and {night_rarity:.3f} "
        "for the night worker - the gap should be large"
    )


def test_night_shift_users_in_real_data_are_not_flagged_as_odd_hours(seeded, db):
    """The same guarantee, measured on generated data rather than fixtures."""
    rows = build_feature_matrix(db)
    personas = {u.id: u.persona for u in db.execute(select(User)).scalars().all()}

    settled = [r for r in rows if not r["is_cold_start"]]
    night = [r["hour_rarity_for_user"] for r in settled
             if personas.get(r["user_id"]) == "night_shift"]
    day = [r["hour_rarity_for_user"] for r in settled
           if personas.get(r["user_id"]) in {"light", "moderate"}]

    if len(night) < 5 or len(day) < 5:
        pytest.skip("not enough settled sessions of each kind in this sample")

    mean_night = sum(night) / len(night)
    mean_day = sum(day) / len(day)

    assert mean_night <= mean_day + 0.05, (
        f"night-shift users average hour-rarity {mean_night:.3f} vs {mean_day:.3f} "
        "for day users - night work is being treated as unusual"
    )


def test_weekday_session_has_zero_weekend_rarity(generator, db, start_date):
    """Weekend rarity should only ever fire at weekends."""

    class FakeSession:
        def __init__(self, started):
            self.started_at = started
            self.ended_at = started + timedelta(minutes=30)
            self.device_id = 1

    baseline = UserBaseline(user_id=1, window_days=90, window_sessions=60)

    # 2026-06-01 is a Monday.
    monday = start_date.replace(hour=10)
    assert monday.weekday() == 0

    block_c = compute_temporal_block(FakeSession(monday), baseline, monday)
    assert block_c["weekend_rarity_for_user"] == 0.0


# ---------------------------------------------------------------------------
# Block D - cross-session context
# ---------------------------------------------------------------------------
def test_session_counts_and_gaps(generator, db, start_date):
    """n_sessions_last_24h and the dormancy gap behave as documented."""
    from features.baseline import PopulationBaseline

    class FakeSession:
        def __init__(self, started, minutes=20, device_id=1):
            self.started_at = started
            self.ended_at = started + timedelta(minutes=minutes)
            self.device_id = device_id

    history = SessionHistory()
    baseline = UserBaseline(user_id=1, window_days=90, window_sessions=60)
    population = PopulationBaseline.fit([{"n_downloads": 2.0}])

    # Three sessions two hours apart.
    for i in range(3):
        s = FakeSession(start_date + timedelta(hours=2 * i))
        history.add(s)
        baseline.add_session(s, {"n_downloads": 1.0}, [])

    fourth = FakeSession(start_date + timedelta(hours=6))
    block_d = compute_context_block(fourth, history, baseline, population)

    assert block_d["n_sessions_last_24h"] == 3
    # Two hours since the previous one started.
    assert block_d["log_hours_since_prev_session"] == pytest.approx(
        __import__("math").log1p(2.0), abs=1e-6
    )


def test_first_ever_session_reports_a_long_dormancy_gap(generator, db, start_date):
    """
    With no previous session there is no real gap, so a documented sentinel
    of one week is used rather than 0 - a brand-new account has not just been
    active, it has never been active.
    """
    import math

    from features.baseline import PopulationBaseline
    from features.spec import NO_PREVIOUS_SESSION_HOURS

    class FakeSession:
        def __init__(self, started):
            self.started_at = started
            self.ended_at = started + timedelta(minutes=10)
            self.device_id = 1

    history = SessionHistory()
    baseline = UserBaseline(user_id=1, window_days=90, window_sessions=60)
    population = PopulationBaseline.fit([{"n_downloads": 2.0}])

    block_d = compute_context_block(
        FakeSession(start_date), history, baseline, population
    )
    assert block_d["log_hours_since_prev_session"] == pytest.approx(
        math.log1p(NO_PREVIOUS_SESSION_HOURS)
    )
    assert block_d["n_sessions_last_24h"] == 0


def test_new_device_is_detected(generator, db, start_date):
    from features.baseline import PopulationBaseline

    class FakeSession:
        def __init__(self, started, device_id):
            self.started_at = started
            self.ended_at = started + timedelta(minutes=10)
            self.device_id = device_id

    history = SessionHistory()
    baseline = UserBaseline(user_id=1, window_days=90, window_sessions=60)
    population = PopulationBaseline.fit([{"n_downloads": 2.0}])

    known = FakeSession(start_date, device_id=1)
    history.add(known)
    baseline.add_session(known, {"n_downloads": 1.0}, [])

    same = compute_context_block(
        FakeSession(start_date + timedelta(hours=1), device_id=1),
        history, baseline, population,
    )
    assert same["is_new_device"] == 0.0

    unknown = compute_context_block(
        FakeSession(start_date + timedelta(hours=2), device_id=77),
        history, baseline, population,
    )
    assert unknown["is_new_device"] == 1.0


def test_overlapping_sessions_are_detected_on_the_later_session(
    generator, db, start_date
):
    """
    Two sessions running at once.

    Only the LATER session can report the overlap. When the first one starts,
    the second has not begun, so a real-time system genuinely cannot know
    about it - detecting it there would require future information.
    """
    from features.baseline import PopulationBaseline

    class FakeSession:
        def __init__(self, started, minutes, device_id=1):
            self.started_at = started
            self.ended_at = started + timedelta(minutes=minutes)
            self.device_id = device_id

    history = SessionHistory()
    baseline = UserBaseline(user_id=1, window_days=90, window_sessions=60)
    population = PopulationBaseline.fit([{"n_downloads": 2.0}])

    first = FakeSession(start_date, minutes=60, device_id=1)
    first_block = compute_context_block(first, history, baseline, population)
    assert first_block["concurrent_session_minutes"] == 0.0

    history.add(first)

    # Starts 20 minutes in, so overlaps the remaining 40 minutes.
    second = FakeSession(start_date + timedelta(minutes=20), minutes=40, device_id=2)
    second_block = compute_context_block(second, history, baseline, population)
    assert second_block["concurrent_session_minutes"] == pytest.approx(40.0)


# ---------------------------------------------------------------------------
# Page transition model
# ---------------------------------------------------------------------------
def test_transition_model_scores_rare_paths_higher():
    model = PageTransitionModel().fit(
        [["/dashboard", "/documents", "/reports"]] * 40
    )

    common = model.score_sequence(["/dashboard", "/documents", "/reports"])
    rare = model.score_sequence(["/admin/exports", "/admin", "/documents/hr"])

    assert rare > common, "an unseen route should score as rarer"
    assert common >= 0


def test_transition_model_handles_short_sessions():
    model = PageTransitionModel().fit([["/a", "/b"]] * 10)
    assert model.score_sequence([]) == 0.0
    assert model.score_sequence(["/a"]) == 0.0


def test_unfitted_transition_model_returns_zero():
    assert PageTransitionModel().score_sequence(["/a", "/b", "/c"]) == 0.0
