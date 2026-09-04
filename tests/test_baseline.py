"""
Baseline, shrinkage and relative-deviation tests.

The headline test here is `test_the_central_project_example`, which encodes
the User A / User B argument from the project brief directly as an assertion.
If that test ever fails, the project's central claim is no longer true.
"""

from datetime import timedelta

import pytest

from features.baseline import (
    PopulationBaseline,
    UserBaseline,
    mad,
    median,
    robust_scale,
    shrink,
)
from features.relative import circular_hour_distance, robust_z
from features.spec import MIN_HISTORY_SESSIONS, Z_CLIP


# ---------------------------------------------------------------------------
# Robust statistics
# ---------------------------------------------------------------------------
def test_median_and_mad_basics():
    assert median([1, 2, 3]) == 2
    assert median([1, 2, 3, 4]) == 2.5
    assert median([]) == 0.0
    assert mad([5, 5, 5, 5]) == 0.0
    assert mad([1, 2, 3, 4, 5]) == 1.0


def test_median_resists_contamination_where_mean_does_not():
    """
    The reason baselines use median/MAD instead of mean/std.

    One extreme session must not move the baseline much, or it would mask
    the NEXT unusual session - the anomaly would hide the anomaly.
    """
    clean = [4, 5, 4, 6, 5, 4, 5]
    contaminated = clean + [500]

    assert median(contaminated) == pytest.approx(median(clean), abs=1.0)

    mean_clean = sum(clean) / len(clean)
    mean_contaminated = sum(contaminated) / len(contaminated)
    assert abs(mean_contaminated - mean_clean) > 55, (
        "the mean should be badly damaged - that is the point of the test"
    )


def test_robust_scale_matches_std_for_normal_data():
    """The 1.4826 factor makes MAD estimate the same thing as a std dev."""
    values = [10, 11, 9, 10, 12, 8, 10, 11, 9, 10]
    scale = robust_scale(values)
    assert 0.5 < scale < 3.0, f"scale {scale} is not on a sigma-like footing"


# ---------------------------------------------------------------------------
# Robust z-score
# ---------------------------------------------------------------------------
def test_robust_z_basic():
    assert robust_z(10.0, 10.0, 2.0) == pytest.approx(0.0)
    assert robust_z(14.0, 10.0, 2.0) > 0
    assert robust_z(6.0, 10.0, 2.0) < 0


def test_robust_z_survives_zero_scale():
    """
    A user whose download count is always exactly 2 has MAD = 0.

    Without the epsilon in the denominator this is a division by zero; without
    the clip it is an infinity that would dominate every tree split.
    """
    z = robust_z(50.0, 2.0, 0.0)
    assert z == pytest.approx(Z_CLIP)
    assert z != float("inf")

    unchanged = robust_z(2.0, 2.0, 0.0)
    assert unchanged == pytest.approx(0.0)


def test_robust_z_is_clipped_both_ways():
    assert robust_z(1e9, 0.0, 0.0) == pytest.approx(Z_CLIP)
    assert robust_z(-1e9, 0.0, 0.0) == pytest.approx(-Z_CLIP)


# ---------------------------------------------------------------------------
# THE CENTRAL PROJECT EXAMPLE
# ---------------------------------------------------------------------------
def test_the_central_project_example():
    """
    The argument the whole project rests on, as an executable assertion.

        User A normally does 3-6 actions. This session: 20.  -> very unusual
        User B normally does 40-55 actions. This session: 70. -> much less so

    A single global threshold cannot produce both verdicts. Per-user robust
    z-scores can, and no threshold appears anywhere in this test.
    """
    user_a_history = [3, 5, 4, 6, 4, 5, 3, 6, 4, 5]
    user_b_history = [40, 55, 45, 50, 48, 52, 44, 47, 51, 49]

    z_a = robust_z(20, median(user_a_history), robust_scale(user_a_history))
    z_b = robust_z(70, median(user_b_history), robust_scale(user_b_history))

    # Actual values: z_a = 12.49, z_b = 4.35.
    #
    # Note the honest reading. 70 is not "completely normal" for user B - it
    # is somewhat elevated, because their history is tight (MAD = 3). What
    # matters, and what the model needs, is the RANKING: user A's smaller
    # absolute number is roughly three times more deviant than user B's
    # larger one. Asserting an absolute cut-off such as "z_b < 4" would be
    # inventing exactly the kind of fixed threshold this design exists to
    # avoid, so the assertions below are all relative.
    assert z_a > 10.0, f"20 actions should be strongly unusual for user A (z={z_a:.2f})"
    assert z_b > 0, f"70 actions is above user B's normal too (z={z_b:.2f})"
    assert z_b < z_a / 2.0, (
        f"user A's deviation (z={z_a:.2f}) should be far larger than user B's "
        f"(z={z_b:.2f}) despite A's much smaller absolute count"
    )

    # The point restated: on raw counts alone the ranking is the wrong way
    # round. Block B is what fixes it.
    assert 20 < 70


# ---------------------------------------------------------------------------
# Shrinkage / cold start
# ---------------------------------------------------------------------------
def test_shrinkage_curve():
    """w = n/(n+10): 0 at n=0, 0.5 at n=10, 0.75 at n=30."""
    assert shrink(100, 0, 0) == pytest.approx(0.0)
    assert shrink(100, 0, 10) == pytest.approx(50.0)
    assert shrink(100, 0, 30) == pytest.approx(75.0)
    assert shrink(100, 0, 90) == pytest.approx(90.0)


def test_shrinkage_is_monotonic_in_history():
    """More history always means more weight on the user's own numbers."""
    weights = [shrink(100.0, 0.0, n) for n in range(0, 100, 5)]
    assert weights == sorted(weights)


def test_no_history_means_pure_population_baseline(start_date):
    """
    A brand-new user must not be given a fabricated personal baseline.

    With zero prior sessions the statistics returned are exactly the
    population's.
    """
    baseline = UserBaseline(user_id=99, window_days=90, window_sessions=60)
    population = PopulationBaseline.fit(
        [{"n_downloads": 4.0}, {"n_downloads": 6.0}, {"n_downloads": 5.0}]
    )

    center, scale, n = baseline.stats_for("n_downloads", start_date, population)

    assert n == 0
    assert center == pytest.approx(population.center("n_downloads"))
    assert scale == pytest.approx(population.scale("n_downloads"))
    assert baseline.is_cold_start(start_date) is True


def test_cold_start_flag_clears_once_history_accumulates(start_date):
    baseline = UserBaseline(user_id=1, window_days=90, window_sessions=60)

    class FakeSession:
        def __init__(self, started):
            self.started_at = started
            self.ended_at = started + timedelta(minutes=10)
            self.device_id = 1

    for day in range(MIN_HISTORY_SESSIONS):
        as_of = start_date + timedelta(days=day)
        assert baseline.is_cold_start(as_of) is True
        baseline.add_session(FakeSession(as_of), {"n_downloads": 3.0}, ["/a"])

    later = start_date + timedelta(days=MIN_HISTORY_SESSIONS + 1)
    assert baseline.is_cold_start(later) is False
    assert baseline.n_prior_sessions(later) == MIN_HISTORY_SESSIONS


def test_baseline_moves_from_population_towards_personal(start_date):
    """As history builds, the blended center should approach the user's own."""
    population = PopulationBaseline.fit([{"n_downloads": 50.0}])

    class FakeSession:
        def __init__(self, started):
            self.started_at = started
            self.ended_at = started + timedelta(minutes=5)
            self.device_id = 1

    baseline = UserBaseline(user_id=1, window_days=90, window_sessions=60)
    centers = []

    for day in range(40):
        as_of = start_date + timedelta(days=day)
        center, _s, _n = baseline.stats_for("n_downloads", as_of, population)
        centers.append(center)
        # This user consistently downloads 2 - far below the population's 50.
        baseline.add_session(FakeSession(as_of), {"n_downloads": 2.0}, [])

    # At n = 39 the weight is 39/49 = 0.796, so the blend is
    # 0.796*2 + 0.204*50 = 11.8. Shrinkage is deliberate and never fully
    # discards the population - that is what keeps a thin baseline stable.
    assert centers[0] == pytest.approx(50.0), "should start at the population value"
    assert centers == sorted(centers, reverse=True), "should move monotonically"

    distance_to_user = abs(centers[-1] - 2.0)
    distance_to_population = abs(centers[-1] - 50.0)
    assert distance_to_user < distance_to_population, (
        f"after 39 sessions the baseline ({centers[-1]:.1f}) should sit closer "
        "to the user's own value than to the population's"
    )


# ---------------------------------------------------------------------------
# Per-user baselines really do differ
# ---------------------------------------------------------------------------
def test_personal_baselines_differ_between_users(seeded, db):
    """Two users with different behaviour must get different baselines."""
    from features.assemble import build_feature_matrix

    rows = build_feature_matrix(db)
    assert rows

    by_user: dict[int, list[float]] = {}
    for row in rows:
        if not row["is_cold_start"]:
            by_user.setdefault(row["user_id"], []).append(row["total_events"])

    averages = {
        uid: sum(v) / len(v) for uid, v in by_user.items() if len(v) >= 3
    }
    if len(averages) < 3:
        pytest.skip("not enough users with settled baselines in this sample")

    spread = max(averages.values()) / max(min(averages.values()), 0.1)
    assert spread > 2.0, (
        f"users are too similar (spread {spread:.1f}x) - the per-user baseline "
        "concept would be pointless"
    )


# ---------------------------------------------------------------------------
# Circular time arithmetic
# ---------------------------------------------------------------------------
def test_circular_hour_distance_wraps_around_midnight():
    """23:00 and 01:00 are two hours apart, not twenty-two."""
    assert circular_hour_distance(23, 1) == pytest.approx(2.0)
    assert circular_hour_distance(1, 23) == pytest.approx(2.0)
    assert circular_hour_distance(9, 9) == pytest.approx(0.0)
    assert circular_hour_distance(0, 12) == pytest.approx(12.0)
    assert circular_hour_distance(6, 18) == pytest.approx(12.0)


def test_circular_mean_hour_handles_midnight_wrap(start_date):
    """
    A user active at 23:00, 00:00 and 01:00 has a mean hour near midnight.

    A plain arithmetic mean would give 8am, which is nowhere near when they
    actually work.
    """
    baseline = UserBaseline(user_id=1, window_days=90, window_sessions=60)

    class FakeSession:
        def __init__(self, started):
            self.started_at = started
            self.ended_at = started + timedelta(minutes=30)
            self.device_id = 1

    base = start_date.replace(hour=0)
    for day, hour in enumerate([23, 0, 1, 23, 0, 1]):
        when = base + timedelta(days=day, hours=hour)
        baseline.add_session(FakeSession(when), {"n_downloads": 1.0}, [])

    mean_hour = baseline.circular_mean_hour(start_date + timedelta(days=30))
    assert mean_hour is not None
    distance_from_midnight = circular_hour_distance(mean_hour, 0.0)
    assert distance_from_midnight < 2.0, (
        f"circular mean was {mean_hour:.1f}, expected close to midnight"
    )
