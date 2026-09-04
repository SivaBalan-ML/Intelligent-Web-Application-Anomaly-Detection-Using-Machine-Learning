"""
Query functions behind the API.

Kept separate from the routers so a route handler is just: call a query
function, hand the result to a Pydantic schema. All filtering and pagination
happens in SQL (LIMIT/OFFSET, WHERE), never by loading a table and slicing it
in Python - the one guarantee this module exists to keep.

No ML logic lives here. Everything under "anomaly" reads rows that
`scripts.evaluate_detector` already wrote to `anomaly_results` after scoring
with the frozen, trained Isolation Forest - the API does not load the model
or recompute a score.
"""

from __future__ import annotations

from sqlalchemy import Integer, and_, func, select
from sqlalchemy.orm import Session as DbSession

from app.models import (
    Activity,
    AnomalyResult,
    ScenarioLabel,
    Session,
    SessionFeature,
    User,
    UserDevice,
)
from features.spec import FEATURE_NAMES


# ---------------------------------------------------------------------------
# Shared building block: the most recent AnomalyResult row per session.
#
# A session can in principle be scored under more than one model_version (the
# table is designed to let a retrained model re-score old sessions so the two
# can be compared). Every read here wants "the current verdict", so it always
# takes the most recently scored row per session, not just any row.
# ---------------------------------------------------------------------------
def _latest_scores_subquery():
    ranked = (
        select(
            AnomalyResult.session_id.label("session_id"),
            AnomalyResult.model_version.label("model_version"),
            AnomalyResult.raw_score.label("raw_score"),
            AnomalyResult.anomaly_score.label("anomaly_score"),
            AnomalyResult.band.label("band"),
            AnomalyResult.prediction.label("prediction"),
            AnomalyResult.top_factors.label("top_factors"),
            AnomalyResult.scored_at.label("scored_at"),
            func.row_number()
            .over(
                partition_by=AnomalyResult.session_id,
                order_by=AnomalyResult.scored_at.desc(),
            )
            .label("rn"),
        )
    ).subquery("ranked_scores")

    return (
        select(
            ranked.c.session_id,
            ranked.c.model_version,
            ranked.c.raw_score,
            ranked.c.anomaly_score,
            ranked.c.band,
            ranked.c.prediction,
            ranked.c.top_factors,
            ranked.c.scored_at,
        )
        .where(ranked.c.rn == 1)
        .subquery("latest_scores")
    )


def _ground_truth_map(db: DbSession, session_ids: list[int]) -> dict[int, ScenarioLabel]:
    """Batch-fetch scenario labels for a page of sessions. Evaluation only."""
    if not session_ids:
        return {}
    rows = db.execute(
        select(ScenarioLabel).where(ScenarioLabel.session_id.in_(session_ids))
    ).scalars()
    return {row.session_id: row for row in rows}


def _label_dict(label: ScenarioLabel | None) -> dict | None:
    if label is None:
        return None
    return {
        "scenario_code": label.scenario_code,
        "scenario_name": label.scenario_name,
        "is_anomaly": label.is_anomaly,
        "note": label.note,
    }


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
def get_summary(db: DbSession) -> dict:
    total_users = db.execute(select(func.count(User.id))).scalar_one()
    total_sessions = db.execute(select(func.count(Session.id))).scalar_one()
    total_closed = db.execute(
        select(func.count(Session.id)).where(Session.is_active.is_(False))
    ).scalar_one()
    total_activities = db.execute(select(func.count(Activity.id))).scalar_one()

    # Most recently scored model version, if any.
    latest_version_row = db.execute(
        select(AnomalyResult.model_version)
        .order_by(AnomalyResult.scored_at.desc())
        .limit(1)
    ).first()
    model_version = latest_version_row[0] if latest_version_row else None

    total_scored = 0
    total_anomalies = 0
    band_counts: dict[str, int] = {}
    if model_version is not None:
        total_scored = db.execute(
            select(func.count(AnomalyResult.id)).where(
                AnomalyResult.model_version == model_version
            )
        ).scalar_one()
        rows = db.execute(
            select(AnomalyResult.band, func.count())
            .where(AnomalyResult.model_version == model_version)
            .group_by(AnomalyResult.band)
        ).all()
        band_counts = {band: count for band, count in rows}
        total_anomalies = sum(c for b, c in band_counts.items() if b != "NORMAL")

    anomaly_rate = (total_anomalies / total_scored) if total_scored else 0.0

    return {
        "total_users": total_users,
        "total_sessions": total_sessions,
        "total_closed_sessions": total_closed,
        "total_activities": total_activities,
        "total_scored_sessions": total_scored,
        "total_anomalies": total_anomalies,
        "anomaly_rate": anomaly_rate,
        "model_version": model_version,
        "band_counts": band_counts,
    }


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------
def list_sessions(
    db: DbSession,
    limit: int,
    offset: int,
    user_id: int | None = None,
    is_active: bool | None = None,
    persona: str | None = None,
) -> tuple[list[dict], int]:
    latest = _latest_scores_subquery()

    base = (
        select(
            Session,
            User.username,
            User.persona,
            latest.c.anomaly_score,
            latest.c.band,
        )
        .join(User, Session.user_id == User.id)
        .outerjoin(latest, latest.c.session_id == Session.id)
    )

    filters = []
    if user_id is not None:
        filters.append(Session.user_id == user_id)
    if is_active is not None:
        filters.append(Session.is_active == is_active)
    if persona is not None:
        filters.append(User.persona == persona)
    if filters:
        base = base.where(and_(*filters))

    total = db.execute(select(func.count()).select_from(base.subquery())).scalar_one()

    rows = db.execute(
        base.order_by(Session.started_at.desc()).limit(limit).offset(offset)
    ).all()

    items = [
        {
            "session_id": session.id,
            "user_id": session.user_id,
            "username": username,
            "persona": persona_val,
            "started_at": session.started_at,
            "ended_at": session.ended_at,
            "is_active": session.is_active,
            "duration_minutes": session.duration_minutes,
            "activity_count": session.activity_count,
            "source": session.source,
            "anomaly_score": anomaly_score,
            "band": band,
        }
        for session, username, persona_val, anomaly_score, band in rows
    ]
    return items, total


def get_session_detail(db: DbSession, session_id: int) -> dict | None:
    latest = _latest_scores_subquery()

    row = db.execute(
        select(
            Session,
            User.username,
            User.persona,
            latest.c.anomaly_score,
            latest.c.band,
        )
        .join(User, Session.user_id == User.id)
        .outerjoin(latest, latest.c.session_id == Session.id)
        .where(Session.id == session_id)
    ).first()
    if row is None:
        return None
    session, username, persona, anomaly_score, band = row

    feature_row = db.execute(
        select(SessionFeature).where(SessionFeature.session_id == session_id)
    ).scalar_one_or_none()
    features = None
    is_cold_start = None
    n_prior_sessions = None
    if feature_row is not None:
        features = {name: getattr(feature_row, name) for name in FEATURE_NAMES}
        is_cold_start = feature_row.is_cold_start
        n_prior_sessions = feature_row.n_prior_sessions

    label = db.execute(
        select(ScenarioLabel).where(ScenarioLabel.session_id == session_id)
    ).scalar_one_or_none()

    return {
        "session_id": session.id,
        "user_id": session.user_id,
        "username": username,
        "persona": persona,
        "started_at": session.started_at,
        "ended_at": session.ended_at,
        "is_active": session.is_active,
        "duration_minutes": session.duration_minutes,
        "activity_count": session.activity_count,
        "source": session.source,
        "anomaly_score": anomaly_score,
        "band": band,
        "end_reason": session.end_reason,
        "device_id": session.device_id,
        "features": features,
        "is_cold_start": is_cold_start,
        "n_prior_sessions": n_prior_sessions,
        "ground_truth": _label_dict(label),
    }


# ---------------------------------------------------------------------------
# Anomalies
# ---------------------------------------------------------------------------
def list_anomalies(
    db: DbSession,
    limit: int,
    offset: int,
    band: str | None = None,
    min_score: float | None = None,
    model_version: str | None = None,
    user_id: int | None = None,
) -> tuple[list[dict], int]:
    latest = _latest_scores_subquery()

    base = (
        select(
            Session,
            User.username,
            User.persona,
            latest.c.model_version,
            latest.c.raw_score,
            latest.c.anomaly_score,
            latest.c.band,
            latest.c.prediction,
            latest.c.scored_at,
        )
        .join(User, Session.user_id == User.id)
        .join(latest, latest.c.session_id == Session.id)  # inner: scored sessions only
    )

    filters = []
    if band is not None:
        filters.append(latest.c.band == band)
    if min_score is not None:
        filters.append(latest.c.anomaly_score >= min_score)
    if model_version is not None:
        filters.append(latest.c.model_version == model_version)
    if user_id is not None:
        filters.append(Session.user_id == user_id)
    if filters:
        base = base.where(and_(*filters))

    total = db.execute(select(func.count()).select_from(base.subquery())).scalar_one()

    rows = db.execute(
        base.order_by(latest.c.anomaly_score.desc()).limit(limit).offset(offset)
    ).all()

    session_ids = [r[0].id for r in rows]
    labels = _ground_truth_map(db, session_ids)

    items = []
    for session, username, persona, mv, raw_score, anomaly_score, band_, prediction, scored_at in rows:
        items.append(
            {
                "session_id": session.id,
                "user_id": session.user_id,
                "username": username,
                "persona": persona,
                "started_at": session.started_at,
                "scored_at": scored_at,
                "model_version": mv,
                "raw_score": raw_score,
                "anomaly_score": anomaly_score,
                "band": band_,
                "prediction": prediction,
                "ground_truth": _label_dict(labels.get(session.id)),
            }
        )
    return items, total


def get_anomaly_detail(db: DbSession, session_id: int) -> dict | None:
    latest = _latest_scores_subquery()

    row = db.execute(
        select(
            Session,
            User.username,
            User.persona,
            latest.c.model_version,
            latest.c.raw_score,
            latest.c.anomaly_score,
            latest.c.band,
            latest.c.prediction,
            latest.c.top_factors,
            latest.c.scored_at,
        )
        .join(User, Session.user_id == User.id)
        .join(latest, latest.c.session_id == Session.id)
        .where(Session.id == session_id)
    ).first()
    if row is None:
        return None
    (
        session,
        username,
        persona,
        mv,
        raw_score,
        anomaly_score,
        band,
        prediction,
        top_factors,
        scored_at,
    ) = row

    feature_row = db.execute(
        select(SessionFeature).where(SessionFeature.session_id == session_id)
    ).scalar_one_or_none()
    features = {name: getattr(feature_row, name) for name in FEATURE_NAMES} if feature_row else {}

    label = db.execute(
        select(ScenarioLabel).where(ScenarioLabel.session_id == session_id)
    ).scalar_one_or_none()

    return {
        "session_id": session.id,
        "user_id": session.user_id,
        "username": username,
        "persona": persona,
        "started_at": session.started_at,
        "scored_at": scored_at,
        "model_version": mv,
        "raw_score": raw_score,
        "anomaly_score": anomaly_score,
        "band": band,
        "prediction": prediction,
        "features": features,
        "top_factors": top_factors,
        "ground_truth": _label_dict(label),
    }


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------
def list_users(
    db: DbSession,
    limit: int,
    offset: int,
    persona: str | None = None,
) -> tuple[list[dict], int]:
    latest = _latest_scores_subquery()

    base = select(User)
    if persona is not None:
        base = base.where(User.persona == persona)

    total = db.execute(select(func.count()).select_from(base.subquery())).scalar_one()

    users = db.execute(
        base.order_by(User.id).limit(limit).offset(offset)
    ).scalars().all()
    user_ids = [u.id for u in users]

    # Aggregate stats scoped to just this page's users - never the whole table.
    session_counts = dict(
        db.execute(
            select(Session.user_id, func.count(Session.id))
            .where(Session.user_id.in_(user_ids))
            .group_by(Session.user_id)
        ).all()
    ) if user_ids else {}

    score_stats: dict[int, tuple[float | None, float | None, int]] = {}
    if user_ids:
        rows = db.execute(
            select(
                Session.user_id,
                func.avg(latest.c.anomaly_score),
                func.max(latest.c.anomaly_score),
                func.sum(func.cast(latest.c.band != "NORMAL", Integer)),
            )
            .join(latest, latest.c.session_id == Session.id)
            .where(Session.user_id.in_(user_ids))
            .group_by(Session.user_id)
        ).all()
        for uid, mean_s, max_s, flagged in rows:
            score_stats[uid] = (mean_s, max_s, int(flagged or 0))

    items = []
    for user in users:
        mean_s, max_s, flagged = score_stats.get(user.id, (None, None, 0))
        items.append(
            {
                "user_id": user.id,
                "username": user.username,
                "persona": user.persona,
                "is_demo": user.is_demo,
                "created_at": user.created_at,
                "total_sessions": session_counts.get(user.id, 0),
                "mean_anomaly_score": float(mean_s) if mean_s is not None else None,
                "max_anomaly_score": float(max_s) if max_s is not None else None,
                "flagged_session_count": flagged,
            }
        )
    return items, total


def get_user_detail(db: DbSession, user_id: int, recent_limit: int = 10) -> dict | None:
    user = db.execute(select(User).where(User.id == user_id)).scalar_one_or_none()
    if user is None:
        return None

    total_sessions = db.execute(
        select(func.count(Session.id)).where(Session.user_id == user_id)
    ).scalar_one()
    n_devices = db.execute(
        select(func.count(UserDevice.id)).where(UserDevice.user_id == user_id)
    ).scalar_one()

    latest = _latest_scores_subquery()

    agg = db.execute(
        select(
            func.avg(latest.c.anomaly_score),
            func.max(latest.c.anomaly_score),
            func.sum(func.cast(latest.c.band != "NORMAL", Integer)),
        )
        .join(Session, Session.id == latest.c.session_id)
        .where(Session.user_id == user_id)
    ).first()
    mean_s, max_s, flagged = agg if agg else (None, None, 0)

    recent_rows = db.execute(
        select(Session, latest.c.anomaly_score, latest.c.band)
        .outerjoin(latest, latest.c.session_id == Session.id)
        .where(Session.user_id == user_id)
        .order_by(Session.started_at.desc())
        .limit(recent_limit)
    ).all()

    recent_sessions = [
        {
            "session_id": s.id,
            "started_at": s.started_at,
            "ended_at": s.ended_at,
            "duration_minutes": s.duration_minutes,
            "activity_count": s.activity_count,
            "anomaly_score": score,
            "band": band,
        }
        for s, score, band in recent_rows
    ]

    return {
        "user_id": user.id,
        "username": user.username,
        "persona": user.persona,
        "is_demo": user.is_demo,
        "created_at": user.created_at,
        "total_sessions": total_sessions,
        "mean_anomaly_score": float(mean_s) if mean_s is not None else None,
        "max_anomaly_score": float(max_s) if max_s is not None else None,
        "flagged_session_count": int(flagged or 0),
        "n_devices": n_devices,
        "recent_sessions": recent_sessions,
    }
