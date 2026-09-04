"""
Validation 2 - users, devices, sessions and activities are created correctly
and linked to the right rows.
"""

from datetime import timedelta

from sqlalchemy import func, select

from app.activity_types import ActivityType
from app.models import Activity, Session, User, UserDevice
from app.session_manager import (
    close_idle_sessions,
    end_session,
    get_open_session,
    record_activity,
    start_session,
)


# ---------------------------------------------------------------------------
# Users and devices
# ---------------------------------------------------------------------------
def test_users_are_created(generator, db):
    users = db.execute(select(User)).scalars().all()
    assert len(users) == 12
    assert all(u.username for u in users)
    assert len({u.username for u in users}) == 12, "usernames must be unique"


def test_users_have_different_personas(generator, db):
    """The population is mixed - not everyone behaves the same."""
    personas = db.execute(select(User.persona).distinct()).scalars().all()
    assert len(personas) >= 2, f"expected a mix of personas, got {personas}"


def test_every_user_has_at_least_one_device(generator, db):
    users = db.execute(select(User)).scalars().all()
    for user in users:
        devices = db.execute(
            select(UserDevice).where(UserDevice.user_id == user.id)
        ).scalars().all()
        assert devices, f"{user.username} has no device"
        assert sum(1 for d in devices if d.is_primary) == 1


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------
def test_session_creation_and_closing(generator, db, start_date):
    user = generator.users[0]
    device = generator.devices[user.id][0]

    session = start_session(db, user, start_date, device=device)
    db.flush()

    assert session.is_active is True
    assert session.ended_at is None
    assert session.activity_count == 0

    record_activity(db, session, ActivityType.LOGIN_SUCCESS, start_date)
    record_activity(
        db,
        session,
        ActivityType.PAGE_VIEW,
        start_date + timedelta(minutes=2),
        page_path="/dashboard",
    )
    assert session.activity_count == 2

    end_session(db, session, start_date + timedelta(minutes=10))
    assert session.is_active is False
    assert session.end_reason == "logout"
    assert session.duration_minutes == 10.0


def test_get_open_session_returns_only_open_ones(generator, db, start_date):
    user = generator.users[0]

    session = start_session(db, user, start_date)
    db.flush()
    assert get_open_session(db, user.id) is not None

    end_session(db, session, start_date + timedelta(minutes=5))
    db.flush()
    assert get_open_session(db, user.id) is None


def test_idle_sessions_are_closed_at_last_activity(generator, db, start_date):
    """
    An abandoned session must end when the user stopped, not when the sweep
    ran - otherwise a forgotten browser tab looks like a 12-hour session.
    """
    user = generator.users[0]
    session = start_session(db, user, start_date)
    last_action = start_date + timedelta(minutes=5)
    record_activity(db, session, ActivityType.PAGE_VIEW, last_action, page_path="/x")
    db.flush()

    closed = close_idle_sessions(db, start_date + timedelta(hours=3))

    assert closed == 1
    assert session.is_active is False
    assert session.end_reason == "idle_timeout"
    assert session.ended_at == last_action


def test_recent_sessions_are_not_closed(generator, db, start_date):
    user = generator.users[0]
    session = start_session(db, user, start_date)
    record_activity(db, session, ActivityType.PAGE_VIEW, start_date, page_path="/x")
    db.flush()

    # Only 5 minutes have passed - well inside the 30 minute timeout.
    assert close_idle_sessions(db, start_date + timedelta(minutes=5)) == 0
    assert session.is_active is True


def test_out_of_order_activity_does_not_rewind_last_activity(generator, db, start_date):
    """A late-arriving old event must not make the session look idle."""
    user = generator.users[0]
    session = start_session(db, user, start_date)

    record_activity(db, session, ActivityType.PAGE_VIEW,
                    start_date + timedelta(minutes=10), page_path="/a")
    record_activity(db, session, ActivityType.PAGE_VIEW,
                    start_date + timedelta(minutes=2), page_path="/b")

    assert session.last_activity_at == start_date + timedelta(minutes=10)
    assert session.activity_count == 2


# ---------------------------------------------------------------------------
# Activities belong to the right owner
# ---------------------------------------------------------------------------
def test_activities_belong_to_correct_user_and_session(seeded, db):
    """Every activity's user_id matches the user_id of its session."""
    mismatched = db.execute(
        select(func.count(Activity.id))
        .join(Session, Session.id == Activity.session_id)
        .where(Activity.user_id != Session.user_id)
    ).scalar_one()

    assert mismatched == 0, f"{mismatched} activities point at the wrong user"


def test_no_orphan_activities(seeded, db):
    """Every activity has a session that exists."""
    orphans = db.execute(
        select(func.count(Activity.id))
        .outerjoin(Session, Session.id == Activity.session_id)
        .where(Session.id.is_(None))
    ).scalar_one()

    assert orphans == 0


def test_activity_count_matches_stored_rows(seeded, db):
    """The denormalised counter on sessions agrees with the actual rows."""
    rows = db.execute(
        select(Session.id, Session.activity_count, func.count(Activity.id))
        .join(Activity, Activity.session_id == Session.id)
        .group_by(Session.id, Session.activity_count)
        .limit(300)
    ).all()

    assert rows, "no sessions to check"
    for session_id, stored, actual in rows:
        assert stored == actual, f"session {session_id}: {stored} != {actual}"
