"""
Final feature assembly - the pipeline that ties everything together.

THE ONE RULE THIS FILE EXISTS TO ENFORCE
----------------------------------------
A session's features may only use information that existed before that
session started.

There are two separate ways that rule could be broken, and each is handled
by a different mechanism.

1. PER-USER leakage - a session seeing its own future sessions.

   Enforced structurally, not by a filter. A filter is a line of code that
   can be written wrong and fails silently: leaked features produce no error,
   just flattering and invalid results. Instead, each user's sessions are
   walked in chronological order and a session joins the history only AFTER
   its features have been emitted:

       for session in chronological_order(user_sessions):
           features = extract(session, baseline)   # baseline has no idea
           emit(features)                          #   this session exists
           baseline.add_session(session)           # only now does it

   There is no code path by which a later session can enter the baseline
   early. `UserBaseline.assert_can_score` is a second, independent guard.

2. POPULATION leakage - the shared population baseline and page-transition
   model absorbing data recorded after the session being scored.

   Handled by fitting those once from an early warm-up window and FREEZING
   them (features/artifacts.py). They are passed in here, not recomputed.
   This is also exactly how production works: the population baseline ships
   inside the trained model bundle.

Scenario labels are never read anywhere in this file. They live in their own
table and exist only to evaluate the model in Phase 3.
"""

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.activity_types import ActivityType
from app.models import Activity, Session
from features.artifacts import PopulationArtifacts
from features.baseline import PopulationBaseline, UserBaseline
from features.context import SessionHistory, compute_context_block
from features.relative import (
    compute_novelty,
    compute_relative_block,
    compute_temporal_block,
)
from features.spec import (
    BASELINE_WINDOW_DAYS,
    BASELINE_WINDOW_SESSIONS,
    FEATURE_NAMES,
    WARMUP_DAYS,
    validate_feature_row,
)
from features.transitions import PageTransitionModel
from features.within_session import extract_within_session


def _utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------
def load_sessions_and_activities(db: DbSession, user_id: int | None = None):
    """
    Read closed sessions and their activities.

    Open sessions are skipped: without an `ended_at` there is no duration,
    and half a session is not a behavioural observation.
    """
    stmt = select(Session).where(
        Session.is_active.is_(False), Session.ended_at.isnot(None)
    )
    if user_id is not None:
        stmt = stmt.where(Session.user_id == user_id)

    sessions = db.execute(stmt).scalars().all()
    session_ids = [s.id for s in sessions]

    by_session: dict[int, list] = {sid: [] for sid in session_ids}
    if session_ids:
        # Chunked so a large dataset does not build one enormous IN clause.
        chunk = 5000
        for i in range(0, len(session_ids), chunk):
            batch = session_ids[i : i + chunk]
            rows = db.execute(
                select(Activity).where(Activity.session_id.in_(batch))
            ).scalars().all()
            for activity in rows:
                by_session[activity.session_id].append(activity)

    return sessions, by_session


def _page_sequence(activities: list) -> list[str]:
    """Pages viewed in this session, in order."""
    ordered = sorted(activities, key=lambda a: (_utc(a.timestamp), a.id))
    return [
        a.page_path
        for a in ordered
        if a.activity_type == ActivityType.PAGE_VIEW.value and a.page_path
    ]


# ---------------------------------------------------------------------------
# Fitting the frozen population artifacts
# ---------------------------------------------------------------------------
def fit_population_artifacts(db: DbSession, verbose: bool = False) -> PopulationArtifacts:
    """
    Fit the population baseline and page-transition model from a warm-up
    window at the START of the data.

    Only sessions that started before `earliest + WARMUP_DAYS` are used.
    Sessions after that cutoff are deliberately excluded, so a session
    recorded later can never influence the artifacts used to score it.

    The result is meant to be saved and reused. Refitting it on a growing
    dataset would reintroduce exactly the leak this exists to prevent.
    """
    sessions, activities_by_session = load_sessions_and_activities(db)
    if not sessions:
        raise ValueError("no closed sessions to fit population artifacts from")

    earliest = min(_utc(s.started_at) for s in sessions)
    cutoff = earliest + timedelta(days=WARMUP_DAYS)

    warmup = [s for s in sessions if _utc(s.started_at) < cutoff]
    if not warmup:
        warmup = list(sessions)

    warmup_rows = [
        extract_within_session(s, activities_by_session.get(s.id, [])) for s in warmup
    ]

    per_user_per_day: dict = {}
    for s in warmup:
        key = (s.user_id, _utc(s.started_at).date())
        per_user_per_day[key] = per_user_per_day.get(key, 0) + 1

    population = PopulationBaseline.fit(
        warmup_rows, sessions_per_day=[float(v) for v in per_user_per_day.values()]
    )
    transitions = PageTransitionModel().fit(
        [_page_sequence(activities_by_session.get(s.id, [])) for s in warmup]
    )

    if verbose:
        print(
            f"  fitted population on {len(warmup)} warm-up sessions "
            f"(< {cutoff.isoformat()}), {transitions.n_transitions} transitions"
        )

    return PopulationArtifacts(
        population=population,
        transitions=transitions,
        warmup_cutoff=cutoff,
        n_warmup_sessions=len(warmup),
        fitted_at=datetime.now(timezone.utc),
    )


# ---------------------------------------------------------------------------
# One session
# ---------------------------------------------------------------------------
def session_features(session, block_a: dict, pages: list[str], baseline, history, artifacts) -> dict:
    """
    The 32 features of one session, given only what came before it.

    Used by the batch pipeline below and by live checking, so the two cannot
    drift apart. Completes `block_a` in place and changes neither `baseline`
    nor `history`.
    """
    started = _utc(session.started_at)

    # Independent guard against out-of-order processing.
    baseline.assert_can_score(started)

    # These two need history, so they are computed here rather than from the
    # session alone.
    block_a["frac_pages_new_to_user"] = compute_novelty(pages, baseline)
    block_a["transition_rarity"] = artifacts.transitions.score_sequence(pages)

    row = {
        "session_id": session.id,
        "user_id": session.user_id,
        "is_cold_start": baseline.is_cold_start(started),
        "n_prior_sessions": baseline.n_prior_sessions(started),
        **block_a,
        **compute_relative_block(block_a, baseline, started, artifacts.population),
        **compute_temporal_block(session, baseline, started),
        **compute_context_block(session, history, baseline, artifacts.population),
    }
    validate_feature_row(row)
    return row


def history_of(user_id: int, sessions: list, activities_by_session: dict, artifacts):
    """
    Walk one user's finished sessions in time order.

    Returns the (baseline, history) a later session would be compared with.
    """
    baseline = UserBaseline(
        user_id, window_days=BASELINE_WINDOW_DAYS, window_sessions=BASELINE_WINDOW_SESSIONS
    )
    history = SessionHistory()
    for session in sorted(sessions, key=lambda s: (_utc(s.started_at), s.id)):
        acts = activities_by_session.get(session.id, [])
        pages = _page_sequence(acts)
        block_a = extract_within_session(session, acts)
        session_features(session, block_a, pages, baseline, history, artifacts)
        baseline.add_session(session, block_a, pages)
        history.add(session)
    return baseline, history


def new_session_features(session, activities: list, baseline, history, artifacts) -> dict:
    """Features of a session that is not part of the history yet."""
    block_a = extract_within_session(session, activities)
    return session_features(
        session, block_a, _page_sequence(activities), baseline, history, artifacts
    )


# ---------------------------------------------------------------------------
# The pipeline
# ---------------------------------------------------------------------------
def build_feature_matrix(
    db: DbSession,
    artifacts: PopulationArtifacts | None = None,
    verbose: bool = False,
) -> list[dict]:
    """
    Compute the full feature matrix for every closed session.

    `artifacts` should be the frozen population artifacts. If omitted they
    are fitted here for convenience, but a caller that rebuilds features more
    than once must fit them ONCE and pass the same object every time -
    otherwise new data would change the numbers produced for old sessions.

    Returns one dict per session: the 32 features plus metadata.
    """
    sessions, activities_by_session = load_sessions_and_activities(db)
    if not sessions:
        return []

    if artifacts is None:
        artifacts = fit_population_artifacts(db, verbose=verbose)

    # ---- Pass 1: Block A (needs no history) ----------------------------
    # frac_pages_new_to_user and transition_rarity are filled in during
    # pass 2, where the user's history and the frozen model are available.
    block_a_by_session: dict[int, dict] = {}
    pages_by_session: dict[int, list[str]] = {}

    for session in sessions:
        acts = activities_by_session.get(session.id, [])
        pages_by_session[session.id] = _page_sequence(acts)
        block_a_by_session[session.id] = extract_within_session(session, acts)

    if verbose:
        print(f"  pass 1: Block A for {len(sessions)} sessions")

    # ---- Pass 2: chronological walk, per user --------------------------
    by_user: dict[int, list] = {}
    for session in sessions:
        by_user.setdefault(session.user_id, []).append(session)

    rows: list[dict] = []

    for user_id, user_sessions in by_user.items():
        # Sort by (start, id). The id tiebreak keeps the order deterministic
        # when two sessions start in the same second.
        user_sessions.sort(key=lambda s: (_utc(s.started_at), s.id))

        baseline = UserBaseline(
            user_id,
            window_days=BASELINE_WINDOW_DAYS,
            window_sessions=BASELINE_WINDOW_SESSIONS,
        )
        history = SessionHistory()

        for session in user_sessions:
            block_a = dict(block_a_by_session[session.id])
            pages = pages_by_session[session.id]
            row = session_features(session, block_a, pages, baseline, history, artifacts)
            rows.append(row)

            # ---- ONLY NOW does this session become history --------------
            baseline.add_session(session, block_a, pages)
            history.add(session)

    if verbose:
        n_cold = sum(1 for r in rows if r["is_cold_start"])
        print(f"  pass 2: {len(rows)} feature rows ({n_cold} cold-start)")

    rows.sort(key=lambda r: r["session_id"])
    return rows


def to_dataframe(rows: list[dict]):
    """Feature rows as a pandas DataFrame with columns in spec order."""
    import pandas as pd

    if not rows:
        return pd.DataFrame(columns=["session_id", "user_id"] + FEATURE_NAMES)

    frame = pd.DataFrame(rows)
    ordered = ["session_id", "user_id", "is_cold_start", "n_prior_sessions"]
    return frame[ordered + FEATURE_NAMES]


def feature_matrix_only(rows: list[dict]):
    """
    Just the 32 numeric columns, in spec order - what Phase 3 will fit on.

    Metadata and labels are excluded here rather than dropped later, so there
    is one obvious place where the model's input is defined.
    """
    import numpy as np

    if not rows:
        return np.empty((0, len(FEATURE_NAMES)))
    return np.array([[float(r[name]) for name in FEATURE_NAMES] for r in rows])
