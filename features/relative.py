"""
Blocks B and C - how unusual this session is FOR THIS USER.

This module is the heart of the project. Block A says what the user did;
Block B says how far that sits from what they normally do.

The central example from the project brief:

    User A normally does 3-6 actions.  This session: 20.
        median ~4, MAD ~1  ->  z = (20 - 4) / (1.4826*1 + 0.5) ~ +8.0
        strongly unusual

    User B normally does 40-55 actions. This session: 70.
        median ~47, MAD ~5 ->  z = (70 - 47) / (1.4826*5 + 0.5) ~ +2.9
        noticeable, but far less extreme

Same absolute jump in raw count, very different verdicts - and no global
threshold appears anywhere.
"""

import math

from features.spec import (
    RECENT_WINDOW_DAYS,
    Z_CLIP,
    Z_EPSILON,
    Z_SOURCE,
)


def robust_z(value: float, center: float, scale: float) -> float:
    """
    Robust z-score: how many "sigma" from this user's own normal.

        z = (value - center) / (1.4826 * MAD + epsilon)

    `scale` already includes the 1.4826 factor (see baseline.robust_scale).

    Two guards, both of which matter in real data:

    * `Z_EPSILON` in the denominator. A user who downloads exactly 2 files
      every single session has MAD = 0. Without epsilon this is a division
      by zero.
    * Clipping to +/- 20. Even with epsilon, a near-zero scale can produce a
      z in the thousands. Isolation Forest picks split points uniformly
      between a feature's min and max, so one extreme value would waste
      almost the entire split budget of that dimension on empty space.
    """
    denominator = scale + Z_EPSILON
    if denominator <= 0:
        return 0.0
    z = (value - center) / denominator
    return max(-Z_CLIP, min(Z_CLIP, z))


def compute_relative_block(block_a: dict, baseline, as_of, population) -> dict:
    """Block B - one robust z-score per baselined quantity."""
    out = {}
    for z_name, source_name in Z_SOURCE.items():
        center, scale, _n = baseline.stats_for(source_name, as_of, population)
        out[z_name] = robust_z(block_a[source_name], center, scale)
    return out


def compute_temporal_block(session, baseline, as_of) -> dict:
    """
    Block C - when the session happened, relative to this user's habits.

    `hour_sin`/`hour_cos` encode the clock as a point on a circle. Feeding
    the raw hour would tell the model that 23:00 and 00:00 are 23 units
    apart when they are one hour apart.
    """
    hour = as_of.hour
    angle = 2 * math.pi * hour / 24.0

    # How unusual this part of the day is FOR THIS USER. A night-shift
    # worker has a high probability in the 00-04 bucket, so their 03:00
    # session scores near zero rarity - it is normal for them.
    hour_probability = baseline.hour_bucket_probability(hour, as_of)
    hour_rarity = 1.0 - hour_probability

    # Same idea for weekends.
    weekend_probability = baseline.weekend_probability(as_of)
    if as_of.weekday() >= 5:
        weekend_rarity = 1.0 - weekend_probability
    else:
        # A weekday session is not "weekend-unusual" at all.
        weekend_rarity = 0.0

    return {
        "hour_sin": math.sin(angle),
        "hour_cos": math.cos(angle),
        "hour_rarity_for_user": hour_rarity,
        "weekend_rarity_for_user": weekend_rarity,
        "schedule_shift_hours": _schedule_shift(baseline, as_of),
    }


def _schedule_shift(baseline, as_of) -> float:
    """
    How far the user's recent working hours have drifted from their
    long-term habit, in hours (0 to 12).

    This is what separates "one odd late-night login" (a single unusual
    hour) from "this person has moved to nights" (a sustained shift). It
    compares the circular mean hour over the last 7 days against the mean
    over the full baseline window.

    Returns 0.0 when either window is empty - with no history there is no
    shift to measure, and inventing one would be a fabricated signal.
    """
    recent = baseline.circular_mean_hour(as_of, within_days=RECENT_WINDOW_DAYS)
    longterm = baseline.circular_mean_hour(as_of, within_days=None)

    if recent is None or longterm is None:
        return 0.0

    return circular_hour_distance(recent, longterm)


def circular_hour_distance(a: float, b: float) -> float:
    """
    Distance between two hours on a 24-hour clock, so 23:00 and 01:00 are
    2 hours apart rather than 22. Maximum possible distance is 12.
    """
    diff = abs(a - b) % 24.0
    return min(diff, 24.0 - diff)


def compute_novelty(block_a_pages: list[str], baseline) -> float:
    """
    Fraction of this session's distinct pages the user has never opened.

    Kept here rather than in within_session.py because it needs the user's
    history, and everything that needs history lives on this side of the
    boundary.
    """
    distinct = {p for p in block_a_pages if p}
    if not distinct or not baseline.seen_pages:
        return 0.0
    return len(distinct - baseline.seen_pages) / len(distinct)
