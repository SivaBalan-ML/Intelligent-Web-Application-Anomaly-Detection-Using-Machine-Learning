"""
Block A - features measurable from a single session's own activities.

Nothing in this module looks at other sessions, at the user's history, or at
the future. Given the same list of activities it always returns the same
numbers, which is what makes these features trivially testable.

Two features here take a frozen artifact as an argument rather than computing
it from the session alone:

* `transition_rarity` needs the population page-transition matrix
* `frac_pages_new_to_user` needs the user's previously-seen page set

Both artifacts are built from past data only, by the caller in assemble.py.
"""

import math
from datetime import datetime, timezone

from app.activity_types import ERROR_STATUS_CODES, ActivityType


def _utc(dt: datetime) -> datetime:
    """Normalise a database timestamp to timezone-aware UTC."""
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def extract_within_session(
    session,
    activities: list,
    seen_pages: set[str] | None = None,
    transition_model=None,
) -> dict:
    """
    Compute Block A for one session.

    Parameters
    ----------
    session
        The Session row. Must be closed (`ended_at` set).
    activities
        Its activities. Sorted here defensively - never trust input order,
        because gap-based features would be silently wrong.
    seen_pages
        Pages this user visited in EARLIER sessions. None means no history,
        in which case `frac_pages_new_to_user` is 0.0 (see note below).
    transition_model
        A fitted PageTransitionModel, or None to skip `transition_rarity`.
    """
    acts = sorted(activities, key=lambda a: (_utc(a.timestamp), a.id))

    started = _utc(session.started_at)
    ended = _utc(session.ended_at) if session.ended_at else started
    duration_min = max((ended - started).total_seconds() / 60.0, 0.0)

    page_views = [a for a in acts if a.activity_type == ActivityType.PAGE_VIEW.value]
    downloads = [a for a in acts if a.activity_type == ActivityType.DOWNLOAD.value]
    failed = [a for a in acts if a.activity_type == ActivityType.LOGIN_FAILED.value]

    n_page_views = len(page_views)
    n_downloads = len(downloads)
    n_failed_logins = len(failed)
    total_events = len(acts)

    pages = [a.page_path for a in page_views if a.page_path]
    distinct_pages = set(pages)
    n_distinct_pages = len(distinct_pages)

    # --- rate -------------------------------------------------------------
    # Guard the denominator: a session lasting 10 seconds must not produce a
    # rate of thousands of actions per minute.
    actions_per_min = total_events / max(duration_min, 1.0)

    # --- timing regularity ------------------------------------------------
    # The coefficient of variation of the gaps between actions. A human
    # clicks in bursts and then pauses, so cv is high. A script fires at an
    # almost constant rate, so cv is near zero. Using cv rather than the raw
    # standard deviation makes this independent of how fast the actions are,
    # so it is not just a restatement of actions_per_min.
    cv_inter_event_gap = _coefficient_of_variation(
        [
            (_utc(acts[i + 1].timestamp) - _utc(acts[i].timestamp)).total_seconds()
            for i in range(len(acts) - 1)
        ]
    )

    # --- ratios -----------------------------------------------------------
    # How much repetition: 1.0 = every view was a different page,
    # high = the same few pages reloaded over and over.
    page_repeat_ratio = n_page_views / max(n_distinct_pages, 1)

    # Downloading without browsing first.
    downloads_per_page = n_downloads / max(n_page_views, 1)

    n_errors = sum(1 for a in acts if a.status_code in ERROR_STATUS_CODES)
    error_rate = n_errors / max(total_events, 1)

    # --- data volume ------------------------------------------------------
    # log1p because file sizes are extremely skewed: one 240 MB download
    # would otherwise dominate the whole feature's range.
    total_bytes = sum(a.bytes_transferred or 0 for a in acts)
    log_total_bytes = math.log1p(total_bytes)

    # --- novelty ----------------------------------------------------------
    # Fraction of this session's distinct pages the user has never opened
    # before. A user can visit only three pages and have never seen any of
    # them - that is different from visiting many pages (n_distinct_pages).
    #
    # For a user with no history at all this is 0.0, not 1.0. Every page is
    # technically new to them, but reporting 1.0 would make every first
    # session look maximally novel, which says nothing about behaviour.
    if seen_pages is None or not seen_pages:
        frac_pages_new_to_user = 0.0
    elif n_distinct_pages == 0:
        frac_pages_new_to_user = 0.0
    else:
        new_pages = distinct_pages - seen_pages
        frac_pages_new_to_user = len(new_pages) / n_distinct_pages

    # --- navigation rarity ------------------------------------------------
    transition_rarity = (
        transition_model.score_sequence(pages) if transition_model else 0.0
    )

    return {
        "session_duration_min": float(duration_min),
        "n_page_views": float(n_page_views),
        "n_distinct_pages": float(n_distinct_pages),
        "n_downloads": float(n_downloads),
        "n_failed_logins": float(n_failed_logins),
        "total_events": float(total_events),
        "actions_per_min": float(actions_per_min),
        "cv_inter_event_gap": float(cv_inter_event_gap),
        "page_repeat_ratio": float(page_repeat_ratio),
        "downloads_per_page": float(downloads_per_page),
        "error_rate": float(error_rate),
        "log_total_bytes": float(log_total_bytes),
        "frac_pages_new_to_user": float(frac_pages_new_to_user),
        "transition_rarity": float(transition_rarity),
    }


def _coefficient_of_variation(gaps: list[float]) -> float:
    """
    Standard deviation divided by the mean.

    Returns 0.0 when there are too few gaps to say anything, which is the
    same value a perfectly regular sequence produces. That is acceptable:
    a two-action session carries no timing information either way.
    """
    usable = [g for g in gaps if g >= 0]
    if len(usable) < 2:
        return 0.0

    mean = sum(usable) / len(usable)
    if mean <= 0:
        return 0.0

    variance = sum((g - mean) ** 2 for g in usable) / len(usable)
    return (variance ** 0.5) / mean
