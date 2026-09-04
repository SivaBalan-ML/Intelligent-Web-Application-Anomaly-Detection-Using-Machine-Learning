"""
Validation 3 - the generated data is realistic.

These are the tests that matter most for the project's credibility. If the
synthetic data is not realistic, nothing built on top of it means anything.

The key test is `test_personas_have_different_activity_levels`: it proves
that different users genuinely have different normal behaviour, which is the
entire reason this project needs machine learning instead of one threshold.
"""

from datetime import timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.activity_types import ActivityType
from app.models import Activity, ScenarioLabel, Session, User


def as_utc(dt):
    """
    Normalise a timestamp read back from the database to UTC-aware.

    PostgreSQL stores TIMESTAMP WITH TIME ZONE and returns an aware value.
    SQLite has no timezone support and returns a naive one. The tests run on
    both, so they compare in a single normalised form.
    """
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


# ---------------------------------------------------------------------------
# Timestamps
# ---------------------------------------------------------------------------
def test_timestamps_are_within_the_generated_period(seeded, db, start_date, end_date):
    earliest, latest = db.execute(
        select(func.min(Activity.timestamp), func.max(Activity.timestamp))
    ).one()

    assert earliest is not None, "no activities were generated"
    earliest, latest = as_utc(earliest), as_utc(latest)

    # Allow a day of slack: night-shift sessions can spill past midnight.
    assert earliest >= start_date - timedelta(days=1)
    assert latest <= end_date + timedelta(days=2)


def test_sessions_end_after_they_start(seeded, db):
    bad = db.execute(
        select(func.count(Session.id)).where(
            Session.ended_at.isnot(None), Session.ended_at < Session.started_at
        )
    ).scalar_one()
    assert bad == 0, f"{bad} sessions end before they start"


def test_activities_fall_inside_their_session(seeded, db):
    """No activity may be timestamped outside its own session's window."""
    bad = db.execute(
        select(func.count(Activity.id))
        .join(Session, Session.id == Activity.session_id)
        .where(
            Session.ended_at.isnot(None),
            (Activity.timestamp < Session.started_at)
            | (Activity.timestamp > Session.ended_at),
        )
    ).scalar_one()
    assert bad == 0, f"{bad} activities fall outside their session window"


def test_all_sessions_are_closed_after_generation(seeded, db):
    still_open = db.execute(
        select(func.count(Session.id)).where(Session.is_active.is_(True))
    ).scalar_one()
    assert still_open == 0


# ---------------------------------------------------------------------------
# Session structure
# ---------------------------------------------------------------------------
def test_every_session_starts_with_a_login(seeded, db):
    """The first activity of a session must be a login (successful or failed)."""
    sessions = db.execute(select(Session).limit(60)).scalars().all()
    assert sessions

    for session in sessions:
        first = db.execute(
            select(Activity)
            .where(Activity.session_id == session.id)
            .order_by(Activity.timestamp, Activity.id)
            .limit(1)
        ).scalar_one()

        assert first.activity_type in {
            ActivityType.LOGIN_SUCCESS.value,
            ActivityType.LOGIN_FAILED.value,
        }, f"session {session.id} starts with {first.activity_type}"


def test_downloads_have_a_filename_and_size(seeded, db):
    downloads = db.execute(
        select(Activity)
        .where(Activity.activity_type == ActivityType.DOWNLOAD.value)
        .limit(200)
    ).scalars().all()

    assert downloads, "no downloads were generated"
    for d in downloads:
        assert d.resource_name, "download without a filename"
        assert d.bytes_transferred > 0, "download with zero bytes"


def test_page_views_have_a_page_path(seeded, db):
    views = db.execute(
        select(Activity)
        .where(Activity.activity_type == ActivityType.PAGE_VIEW.value)
        .limit(200)
    ).scalars().all()

    assert views
    for v in views:
        assert v.page_path and v.page_path.startswith("/")


# ---------------------------------------------------------------------------
# THE key realism test
# ---------------------------------------------------------------------------
def test_personas_have_different_activity_levels(seeded, db):
    """
    Light, moderate and heavy users must have visibly different normal
    behaviour.

    This is the premise of the entire project. If this test fails, a single
    fixed threshold would work and there would be no need for ML.
    """
    rows = db.execute(
        select(User.persona, func.avg(Session.activity_count))
        .join(Session, Session.user_id == User.id)
        .group_by(User.persona)
    ).all()

    averages = {persona: float(avg or 0) for persona, avg in rows}

    for needed in ("light", "moderate", "heavy"):
        if needed not in averages:
            pytest.skip(f"persona '{needed}' not present in this small sample")

    assert averages["light"] < averages["moderate"] < averages["heavy"], (
        f"personas are not distinct: {averages}"
    )

    # A heavy user should do several times more than a light user, otherwise
    # the difference is too small to be an interesting modelling problem.
    ratio = averages["heavy"] / max(averages["light"], 0.1)
    assert ratio > 3.0, f"heavy/light ratio only {ratio:.1f}x - personas too similar"


def test_users_within_a_persona_are_not_identical(seeded, db):
    """Per-user jitter is actually applied."""
    rows = db.execute(
        select(User.id, func.avg(Session.activity_count))
        .join(Session, Session.user_id == User.id)
        .where(User.persona == "moderate")
        .group_by(User.id)
    ).all()

    if len(rows) < 3:
        pytest.skip("not enough moderate users in this sample")

    values = [float(v or 0) for _, v in rows]
    assert len(set(round(v, 2) for v in values)) > 1, (
        "all moderate users behave identically - jitter is not working"
    )


def test_activity_gaps_are_irregular(seeded, db):
    """
    Real users click in bursts and then pause. If every gap were the same,
    the generated data would look like a script and the 'machine-like timing'
    scenario would be meaningless.
    """
    session = db.execute(
        select(Session).where(Session.activity_count > 15).limit(1)
    ).scalar_one_or_none()

    if session is None:
        pytest.skip("no sufficiently long session in this sample")

    times = db.execute(
        select(Activity.timestamp)
        .where(Activity.session_id == session.id)
        .order_by(Activity.timestamp)
    ).scalars().all()

    gaps = [
        (times[i + 1] - times[i]).total_seconds() for i in range(len(times) - 1)
    ]
    gaps = [g for g in gaps if g > 0]
    assert len(gaps) > 5

    mean = sum(gaps) / len(gaps)
    variance = sum((g - mean) ** 2 for g in gaps) / len(gaps)
    cv = (variance**0.5) / mean if mean else 0

    # A script would have cv near 0. Humans are much more irregular.
    assert cv > 0.3, f"activity gaps too regular (cv={cv:.2f}) - looks scripted"


def test_night_shift_users_work_at_night(seeded, db):
    """
    A night_shift user's normal hours really are at night.

    This is what stops the project degenerating into 'activity at 3 a.m. is
    suspicious' - for these users it is completely normal.
    """
    night_user = db.execute(
        select(User).where(User.persona == "night_shift").limit(1)
    ).scalar_one_or_none()

    if night_user is None:
        pytest.skip("no night_shift user in this small sample")

    starts = db.execute(
        select(Session.started_at).where(Session.user_id == night_user.id)
    ).scalars().all()

    if len(starts) < 5:
        pytest.skip("not enough sessions for the night-shift user")

    night_hours = sum(1 for s in starts if s.hour >= 21 or s.hour <= 7)
    assert night_hours / len(starts) > 0.5, (
        "night_shift user is not actually working at night"
    )


# ---------------------------------------------------------------------------
# Scenarios
# ---------------------------------------------------------------------------
def test_all_25_scenarios_can_be_generated(generator, db, start_date):
    """Every scenario runs and produces at least one labelled session."""
    from data_generator.scenarios import COLD_START_SCENARIOS, SCENARIOS

    assert len(SCENARIOS) == 25, f"expected 25 scenarios, found {len(SCENARIOS)}"

    base_time = start_date + timedelta(days=3)

    for code, (name, fn) in sorted(SCENARIOS.items()):
        if code in COLD_START_SCENARIOS:
            continue  # needs a fresh user; covered by the seed script

        user = generator.users[0]
        profile = generator.profiles[user.id]

        plans = fn(generator, user, profile, base_time)
        assert plans, f"{code} produced no session plans"
        assert any(p.is_anomalous for p in plans), f"{code} did not label anything"

        for plan in plans:
            generator.materialise(user, plan)

    db.commit()

    labelled = db.execute(
        select(ScenarioLabel.scenario_code).distinct()
    ).scalars().all()
    assert len(labelled) == 24, f"expected 24 non-cold-start scenarios, got {len(labelled)}"


def test_scenario_sessions_are_actually_unusual(generator, db, start_date):
    """
    A spot check that the injected behaviour is genuinely more extreme than
    this user's normal - the generator is doing what it claims.
    """
    from data_generator.scenarios import s02_excessive_downloads

    user = generator.users[0]
    profile = generator.profiles[user.id]

    # Build some normal sessions for comparison.
    for day in range(10):
        when = start_date + timedelta(days=day, hours=profile.active_hours[0])
        generator.materialise(user, generator.build_normal_plan(profile, when))
    db.commit()

    normal_downloads = db.execute(
        select(func.count(Activity.id)).where(
            Activity.user_id == user.id,
            Activity.activity_type == ActivityType.DOWNLOAD.value,
        )
    ).scalar_one()

    # Now inject the scenario.
    plans = s02_excessive_downloads(
        generator, user, profile, start_date + timedelta(days=11)
    )
    session_id = generator.materialise(user, plans[0])
    db.commit()

    scenario_downloads = db.execute(
        select(func.count(Activity.id)).where(
            Activity.session_id == session_id,
            Activity.activity_type == ActivityType.DOWNLOAD.value,
        )
    ).scalar_one()

    assert scenario_downloads >= 30
    assert scenario_downloads > normal_downloads, (
        "one anomalous session should contain more downloads than 10 normal "
        f"sessions combined ({scenario_downloads} vs {normal_downloads})"
    )


def test_labels_are_stored_separately_from_sessions(generator, db, start_date):
    """
    The answer key lives in its own table.

    Keeping labels out of `sessions` and `activities` makes it structurally
    harder to leak them into the model in Phase 3.
    """
    from data_generator.scenarios import s01_activity_volume_spike

    user = generator.users[0]
    profile = generator.profiles[user.id]

    plans = s01_activity_volume_spike(generator, user, profile, start_date)
    session_id = generator.materialise(user, plans[0])
    db.commit()

    label = db.execute(
        select(ScenarioLabel).where(ScenarioLabel.session_id == session_id)
    ).scalar_one()

    assert label.is_anomaly is True
    assert label.scenario_code == "S01"

    # The session row itself carries no hint that it is anomalous.
    session = db.get(Session, session_id)
    assert not hasattr(session, "is_anomaly")
    assert not hasattr(session, "scenario_code")
