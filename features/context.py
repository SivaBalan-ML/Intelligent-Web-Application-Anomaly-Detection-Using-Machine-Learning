"""
Block D - cross-session context.

Eight of the twenty-five approved scenarios are not properties of a single
session at all. "Too many sessions today", "logged in again 4 minutes later",
"active from two devices at once" - none of these can be seen from inside one
session.

Rather than build a second model at a different time granularity, this module
computes a small amount of context ABOUT the user's recent history and
attaches it to the session row. The unit of analysis stays the session, one
feature vector, one model.

Point-in-time rules
-------------------
Two deliberately different cutoffs are used here, and the difference matters:

* Baseline STATISTICS (in baseline.py) use sessions that ENDED before this
  one started. You need a session's final counts, so a still-running session
  is unusable.

* Session COUNTS here use sessions that STARTED before this one started. You
  know a login happened as soon as it happens, even though the session has
  not finished.

Both only use what was knowable before the session began.

One honest consequence, worth stating rather than hiding: for a pair of
overlapping sessions, only the LATER one gets `concurrent_session_minutes`
above zero. When the first session begins, the second has not started, so a
real-time system genuinely cannot know about it. Detecting it on the earlier
session would require information from the future.
"""

import math
from datetime import datetime, timedelta, timezone

from features.baseline import median, robust_scale
from features.relative import robust_z
from features.spec import NO_PREVIOUS_SESSION_HOURS


def _utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


class SessionHistory:
    """
    A user's session start/end times, built up in chronological order.

    Separate from UserBaseline because it tracks a different thing: not
    "what does normal look like" but "what has recently happened".
    """

    def __init__(self):
        #: (started_at, ended_at, device_id) for every prior session.
        self._sessions: list[tuple[datetime, datetime, int | None]] = []

    def add(self, session) -> None:
        started = _utc(session.started_at)
        ended = _utc(session.ended_at) if session.ended_at else started
        self._sessions.append((started, ended, session.device_id))

    def _started_before(self, as_of: datetime) -> list[tuple]:
        return [s for s in self._sessions if s[0] < as_of]

    def n_sessions_in_window(self, as_of: datetime, hours: float = 24.0) -> int:
        """How many sessions this user started in the preceding `hours`."""
        cutoff = as_of - timedelta(hours=hours)
        return sum(1 for s in self._started_before(as_of) if s[0] >= cutoff)

    def hours_since_previous(self, as_of: datetime) -> float:
        """
        Hours since the user's previous session STARTED.

        Start-to-start is used rather than end-to-start because it is always
        well defined and never negative, even when sessions overlap.

        When there is no previous session at all, returns a documented
        sentinel of one week rather than 0 - a brand-new account has not
        just been active, it has never been active.
        """
        prior = self._started_before(as_of)
        if not prior:
            return NO_PREVIOUS_SESSION_HOURS
        latest_start = max(s[0] for s in prior)
        return max((as_of - latest_start).total_seconds() / 3600.0, 0.0)

    def distinct_devices_in_window(
        self, as_of: datetime, hours: float = 24.0, include: int | None = None
    ) -> int:
        """Distinct devices seen for this user in the preceding `hours`."""
        cutoff = as_of - timedelta(hours=hours)
        devices = {
            s[2]
            for s in self._started_before(as_of)
            if s[0] >= cutoff and s[2] is not None
        }
        if include is not None:
            devices.add(include)
        return len(devices)

    def overlap_minutes(self, started: datetime, ended: datetime) -> float:
        """
        Minutes this session overlaps with any EARLIER session of the same
        user that was still open when this one began.

        Only sessions that started earlier are considered - see the module
        docstring for why.
        """
        total = 0.0
        for prior_start, prior_end, _device in self._sessions:
            if prior_start >= started:
                continue  # started later - not knowable yet
            overlap_start = max(prior_start, started)
            overlap_end = min(prior_end, ended)
            if overlap_end > overlap_start:
                total += (overlap_end - overlap_start).total_seconds() / 60.0
        return total


def compute_context_block(
    session, history: SessionHistory, baseline, population
) -> dict:
    """Block D for one session."""
    started = _utc(session.started_at)
    ended = _utc(session.ended_at) if session.ended_at else started

    n_sessions_last_24h = history.n_sessions_in_window(started, hours=24.0)

    # How unusual today's session count is for this user, relative to their
    # own normal daily rhythm. A user who normally logs in once a day and
    # logs in nine times is far more remarkable than a power user doing the
    # same, which is exactly the per-user logic Block B applies to volume.
    daily_counts = baseline.daily_session_counts(started)
    if daily_counts:
        center = median(daily_counts)
        scale = robust_scale(daily_counts)
    else:
        center = population.sessions_per_day_center
        scale = population.sessions_per_day_scale

    # +1 counts the session being scored: if you have already started three
    # sessions today and this is the fourth, today's count is four.
    z_sessions_per_day = robust_z(n_sessions_last_24h + 1, center, scale)

    hours_since = history.hours_since_previous(started)

    is_new_device = (
        1.0
        if (session.device_id is not None and session.device_id not in baseline.seen_devices)
        else 0.0
    )

    return {
        "n_sessions_last_24h": float(n_sessions_last_24h),
        "z_sessions_per_day": float(z_sessions_per_day),
        # log1p because dormancy gaps are extremely skewed - most are hours,
        # a few are months, and the raw scale would be dominated by the tail.
        "log_hours_since_prev_session": float(math.log1p(hours_since)),
        "is_new_device": is_new_device,
        "n_distinct_devices_last_24h": float(
            history.distinct_devices_in_window(
                started, hours=24.0, include=session.device_id
            )
        ),
        "concurrent_session_minutes": float(history.overlap_minutes(started, ended)),
    }
