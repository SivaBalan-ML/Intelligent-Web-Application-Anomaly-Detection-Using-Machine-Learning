"""
Session creation and closing.

Both the synthetic generator and the live Flask demo application go through
this module, so a session made by the generator and a session made by a real
browser click are built exactly the same way. That matters: if the two used
different rules, the model would be trained on data that does not match what
it later scores.

Session rules
-------------
* A session starts at a LOGIN_SUCCESS.
* Every activity updates `last_activity_at` and increments `activity_count`.
* A session ends on LOGOUT, or after 30 minutes with no activity.
"""

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.activity_types import ActivityType
from app.config import SESSION_IDLE_TIMEOUT_MINUTES
from app.models import Activity, Session, User, UserDevice


def _utc(dt: datetime) -> datetime:
    """
    Force a timestamp to be timezone-aware UTC.

    Every timestamp this project creates is aware UTC, but a value read back
    out of the database may not be: PostgreSQL's TIMESTAMPTZ preserves the
    timezone, SQLite has no timezone support and returns a naive value.
    Comparing a naive and an aware datetime raises TypeError, so anything
    that came from the database is normalised here before being compared.
    """
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def start_session(
    db: DbSession,
    user: User,
    started_at: datetime,
    device: UserDevice | None = None,
    source: str = "generator",
) -> Session:
    """Open a new session for `user` at `started_at`."""
    session = Session(
        user_id=user.id,
        device_id=device.id if device else None,
        started_at=started_at,
        last_activity_at=started_at,
        is_active=True,
        activity_count=0,
        source=source,
    )
    db.add(session)
    db.flush()  # assigns session.id without committing yet
    return session


def record_activity(
    db: DbSession,
    session: Session,
    activity_type: ActivityType,
    timestamp: datetime,
    page_path: str | None = None,
    resource_name: str | None = None,
    bytes_transferred: int = 0,
    status_code: int = 200,
    device: UserDevice | None = None,
    extra: dict | None = None,
) -> Activity:
    """Append one activity to an open session and keep the session in step."""
    activity = Activity(
        user_id=session.user_id,
        session_id=session.id,
        device_id=device.id if device else session.device_id,
        activity_type=activity_type.value,
        timestamp=timestamp,
        page_path=page_path,
        resource_name=resource_name,
        bytes_transferred=bytes_transferred,
        status_code=status_code,
        extra=extra,
    )
    db.add(activity)

    # Guard against out-of-order arrivals: never move last_activity_at
    # backwards, or an idle-timeout sweep could close a session too early.
    if _utc(timestamp) > _utc(session.last_activity_at):
        session.last_activity_at = timestamp
    session.activity_count += 1

    return activity


def end_session(
    db: DbSession,
    session: Session,
    ended_at: datetime,
    reason: str = "logout",
) -> Session:
    """Close a session."""
    # A session can never end before its last recorded activity.
    session.ended_at = max(_utc(ended_at), _utc(session.last_activity_at))
    session.is_active = False
    session.end_reason = reason
    return session


def get_open_session(db: DbSession, user_id: int) -> Session | None:
    """Return the user's currently open session, if any."""
    stmt = (
        select(Session)
        .where(Session.user_id == user_id, Session.is_active.is_(True))
        .order_by(Session.started_at.desc())
        .limit(1)
    )
    return db.execute(stmt).scalar_one_or_none()


def close_idle_sessions(db: DbSession, now: datetime) -> int:
    """
    Close every open session whose last activity is older than the idle
    timeout. Returns how many sessions were closed.

    The live demo application calls this; in Phase 4 the FastAPI backend will
    run it on a timer.
    """
    cutoff = now - timedelta(minutes=SESSION_IDLE_TIMEOUT_MINUTES)
    stmt = select(Session).where(
        Session.is_active.is_(True), Session.last_activity_at < cutoff
    )
    stale = db.execute(stmt).scalars().all()

    for session in stale:
        # End the session at its last activity, not "now" - otherwise an
        # abandoned browser tab would look like a very long session.
        end_session(db, session, session.last_activity_at, reason="idle_timeout")

    return len(stale)
