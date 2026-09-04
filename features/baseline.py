"""
Baselines: what "normal" means, per user and for the population.

Robust statistics
-----------------
Baselines use the MEDIAN and the MAD (median absolute deviation), not the
mean and standard deviation. The reason is contamination resistance.

If a user's history already contains one 300-download session, the mean and
the standard deviation both jump. The inflated scale then makes the NEXT
unusual session look ordinary - the anomaly hides the anomaly. The median and
MAD are unaffected by up to 50% contamination, so a single bad session cannot
mask the one after it.

MAD is multiplied by 1.4826 so it estimates the same quantity as a standard
deviation for normally-distributed data, which keeps z-scores on the familiar
"sigma" scale.

Cold start
----------
A user with four sessions has a baseline made of noise. Rather than trusting
it or discarding the user, the statistics are shrunk towards the population:

    w    = n / (n + 10)
    stat = w * user_stat + (1 - w) * population_stat

At n = 0 the user is scored purely against the population; by n = 30 the
baseline is essentially personal. This is a James-Stein style estimator.
"""

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from features.spec import (
    BASELINED_FEATURES,
    HOUR_BUCKET_SIZE,
    MAD_TO_SIGMA,
    MIN_HISTORY_SESSIONS,
    N_HOUR_BUCKETS,
    RARITY_ALPHA,
    SHRINKAGE_K,
)


def median(values: list[float]) -> float:
    """Plain median, written out rather than imported so that the viva answer
    is "here is the code" rather than "the library does it"."""
    if not values:
        return 0.0
    ordered = sorted(values)
    n = len(ordered)
    mid = n // 2
    if n % 2 == 1:
        return float(ordered[mid])
    return float((ordered[mid - 1] + ordered[mid]) / 2.0)


def mad(values: list[float], center: float | None = None) -> float:
    """Median absolute deviation from the median."""
    if not values:
        return 0.0
    c = median(values) if center is None else center
    return median([abs(v - c) for v in values])


def robust_scale(values: list[float]) -> float:
    """MAD rescaled so it is comparable with a standard deviation."""
    return MAD_TO_SIGMA * mad(values)


def shrink(
    user_stat: float, population_stat: float, n: int, k: int = SHRINKAGE_K
) -> float:
    """
    Blend a user's own statistic towards the population statistic.

    n is how many prior sessions the user has. With k = 10 the weight
    reaches 0.5 at n = 10 and 0.75 at n = 30.
    """
    w = n / (n + k) if (n + k) > 0 else 0.0
    return w * user_stat + (1.0 - w) * population_stat


def hour_bucket(hour: int) -> int:
    """Which 4-hour block of the day an hour falls in (0-5)."""
    return int(hour) // HOUR_BUCKET_SIZE


def _utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


# ---------------------------------------------------------------------------
# Population baseline - a frozen artifact
# ---------------------------------------------------------------------------
@dataclass
class PopulationBaseline:
    """
    Population-wide medians and scales, used as the fallback for users
    without enough personal history.

    This is FITTED ONCE from a warm-up window at the start of the data and
    then frozen, exactly as it would be in production. Computing it across
    all data - including sessions that happen after the one being scored -
    would be a global information leak: subtler than a per-user one, but
    just as invalid.
    """

    centers: dict[str, float] = field(default_factory=dict)
    scales: dict[str, float] = field(default_factory=dict)
    n_sessions: int = 0
    sessions_per_day_center: float = 1.0
    sessions_per_day_scale: float = 1.0

    @classmethod
    def fit(cls, feature_rows: list[dict], sessions_per_day: list[float] | None = None):
        """Fit from Block A feature rows taken from the warm-up window."""
        centers, scales = {}, {}
        for name in BASELINED_FEATURES:
            values = [row[name] for row in feature_rows if name in row]
            centers[name] = median(values)
            scales[name] = robust_scale(values)

        spd = sessions_per_day or [1.0]
        return cls(
            centers=centers,
            scales=scales,
            n_sessions=len(feature_rows),
            sessions_per_day_center=median(spd),
            sessions_per_day_scale=robust_scale(spd),
        )

    def center(self, name: str) -> float:
        return self.centers.get(name, 0.0)

    def scale(self, name: str) -> float:
        return self.scales.get(name, 0.0)


# ---------------------------------------------------------------------------
# Per-user baseline - built incrementally, in time order
# ---------------------------------------------------------------------------
class UserBaseline:
    """
    One user's rolling picture of their own normal behaviour.

    Point-in-time correctness is enforced by construction, not by a filter.
    The caller computes a session's features FIRST, then calls `add_session`.
    A session therefore cannot appear in the history used to score it, and no
    session can ever see a later one - there is simply no code path by which
    a future session could enter this object early.

    `assert_can_score` is a second, independent guard in case the caller gets
    that ordering wrong.
    """

    def __init__(self, user_id: int, window_days: int, window_sessions: int):
        self.user_id = user_id
        self.window_days = window_days
        self.window_sessions = window_sessions

        #: (ended_at, started_at, {feature: value}) for completed sessions.
        self._history: list[tuple[datetime, datetime, dict]] = []
        #: Session start times, used for hour/weekend rarity and session counts.
        self._start_times: list[datetime] = []
        #: Every page this user has opened, in earlier sessions.
        self.seen_pages: set[str] = set()
        #: Device ids this user has been seen on before.
        self.seen_devices: set[int] = set()
        #: The latest session start folded in, used to detect ordering bugs.
        self._latest_added: datetime | None = None

    # -- guards -----------------------------------------------------------
    def assert_can_score(self, session_started_at: datetime) -> None:
        """
        Fail loudly if the caller tries to score a session older than one
        already folded into the history.

        Feature leakage produces no error of its own - the numbers simply
        come out flattering and wrong. This turns a silent correctness bug
        into a crash.
        """
        started = _utc(session_started_at)
        if self._latest_added is not None and started < self._latest_added:
            raise ValueError(
                f"out-of-order scoring for user {self.user_id}: session starting "
                f"{started.isoformat()} came after {self._latest_added.isoformat()} "
                "was already added to the baseline. Sessions must be processed in "
                "chronological order or the baseline would contain future data."
            )

    # -- reading the baseline ---------------------------------------------
    def _window(self, as_of: datetime) -> list[dict]:
        """
        Completed sessions available before `as_of`.

        A session must have ENDED before the one being scored STARTED. Using
        "started before" instead would let an overlapping, still-running
        session contribute counts it has not finished accumulating.
        """
        cutoff = as_of - timedelta(days=self.window_days)
        usable = [
            feats
            for ended, _started, feats in self._history
            if ended < as_of and ended >= cutoff
        ]
        return usable[-self.window_sessions :]

    def n_prior_sessions(self, as_of: datetime) -> int:
        return len(self._window(_utc(as_of)))

    def is_cold_start(self, as_of: datetime) -> bool:
        return self.n_prior_sessions(as_of) < MIN_HISTORY_SESSIONS

    def stats_for(
        self, name: str, as_of: datetime, population: PopulationBaseline
    ) -> tuple[float, float, int]:
        """
        Return (center, scale, n) for one baselined quantity.

        Both statistics are shrunk towards the population according to how
        much personal history exists.
        """
        window = self._window(_utc(as_of))
        n = len(window)

        if n == 0:
            return population.center(name), population.scale(name), 0

        values = [row[name] for row in window if name in row]
        if not values:
            return population.center(name), population.scale(name), 0

        user_center = median(values)
        user_scale = robust_scale(values)

        return (
            shrink(user_center, population.center(name), n),
            shrink(user_scale, population.scale(name), n),
            n,
        )

    # -- temporal habits --------------------------------------------------
    def hour_bucket_probability(self, hour: int, as_of: datetime) -> float:
        """
        How often this user is normally active in this part of the day.

        Laplace-smoothed, so a user with no history in a bucket gets a small
        positive probability rather than a hard zero.

        This is deliberately PER USER. A global "night is suspicious" rule
        would flag every night-shift worker on every shift they ever work.
        """
        as_of = _utc(as_of)
        prior = [t for t in self._start_times if t < as_of]
        counts = [0] * N_HOUR_BUCKETS
        for t in prior:
            counts[hour_bucket(t.hour)] += 1

        target = hour_bucket(hour)
        total = len(prior)
        return (counts[target] + RARITY_ALPHA) / (total + RARITY_ALPHA * N_HOUR_BUCKETS)

    def weekend_probability(self, as_of: datetime) -> float:
        """How much of this user's normal activity happens at weekends."""
        as_of = _utc(as_of)
        prior = [t for t in self._start_times if t < as_of]
        n_weekend = sum(1 for t in prior if t.weekday() >= 5)
        return (n_weekend + RARITY_ALPHA) / (len(prior) + RARITY_ALPHA * 2)

    def circular_mean_hour(
        self, as_of: datetime, within_days: int | None = None
    ) -> float | None:
        """
        The user's average active hour, computed on a circle.

        A plain arithmetic mean of [23, 0, 1] gives 8, which is nonsense.
        Averaging the hours as points on a 24-hour circle gives 0, which is
        correct. Returns None when there is no history to average.
        """
        as_of = _utc(as_of)
        times = [t for t in self._start_times if t < as_of]
        if within_days is not None:
            cutoff = as_of - timedelta(days=within_days)
            times = [t for t in times if t >= cutoff]
        if not times:
            return None

        angles = [2 * math.pi * t.hour / 24.0 for t in times]
        x = sum(math.cos(a) for a in angles) / len(angles)
        y = sum(math.sin(a) for a in angles) / len(angles)
        if abs(x) < 1e-12 and abs(y) < 1e-12:
            return None

        mean_angle = math.atan2(y, x)
        return (mean_angle * 24.0 / (2 * math.pi)) % 24.0

    def daily_session_counts(self, as_of: datetime) -> list[float]:
        """How many sessions this user had on each prior day."""
        as_of = _utc(as_of)
        per_day: dict = {}
        for t in self._start_times:
            if t < as_of:
                per_day[t.date()] = per_day.get(t.date(), 0) + 1
        return [float(v) for v in per_day.values()]

    # -- writing to the baseline ------------------------------------------
    def add_session(self, session, block_a: dict, pages: list[str]) -> None:
        """
        Fold a session into the history.

        MUST be called only after that session's features have been emitted.
        """
        started = _utc(session.started_at)
        ended = _utc(session.ended_at) if session.ended_at else started

        self._history.append((ended, started, dict(block_a)))
        self._start_times.append(started)
        self.seen_pages.update(p for p in pages if p)
        if session.device_id is not None:
            self.seen_devices.add(session.device_id)

        if self._latest_added is None or started > self._latest_added:
            self._latest_added = started
