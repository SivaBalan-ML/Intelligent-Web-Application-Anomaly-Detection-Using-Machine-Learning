"""
Read-only data-science views behind the Data, Detection and Evaluation pages.

Nothing here trains or re-scores. Descriptive statistics are computed from rows
already in the database, and the evaluation metrics reuse detector/evaluation.py
so the dashboard and the command-line report cannot drift apart.

Scenario labels are read only by `get_evaluation`, after scoring.
"""

from __future__ import annotations

from datetime import timedelta

import numpy as np
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session as DbSession

from api.queries import _latest_scores_subquery
from app.models import Activity, ScenarioLabel, Session, SessionFeature, User
from features.spec import (
    BASELINE_WINDOW_DAYS,
    BASELINE_WINDOW_SESSIONS,
    BLOCK_A,
    BLOCK_B,
    BLOCK_C,
    FEATURE_NAMES,
    Z_SOURCE,
)


def _block_of(name: str) -> str:
    if name in BLOCK_A:
        return "Within session"
    if name in BLOCK_B:
        return "Compared with own past"
    if name in BLOCK_C:
        return "Time of use"
    return "Recent context"


def _count(db: DbSession, stmt) -> int:
    return int(db.execute(stmt).scalar_one() or 0)


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------
def _validation_checks(db: DbSession) -> list[dict]:
    """Integrity checks run live against the stored records."""
    total_sessions = _count(db, select(func.count(Session.id)))
    total_activities = _count(db, select(func.count(Activity.id)))
    closed = _count(db, select(func.count(Session.id)).where(Session.is_active.is_(False)))

    wrong_user = _count(
        db,
        select(func.count(Activity.id))
        .join(Session, Activity.session_id == Session.id)
        .where(Activity.user_id != Session.user_id),
    )
    bad_end = _count(
        db,
        select(func.count(Session.id)).where(
            Session.ended_at.isnot(None), Session.ended_at < Session.started_at
        ),
    )
    outside = _count(
        db,
        select(func.count(Activity.id))
        .join(Session, Activity.session_id == Session.id)
        .where(
            or_(
                Activity.timestamp < Session.started_at,
                and_(Session.ended_at.isnot(None), Activity.timestamp > Session.ended_at),
            )
        ),
    )
    without_features = _count(
        db,
        select(func.count(Session.id))
        .outerjoin(SessionFeature, SessionFeature.session_id == Session.id)
        .where(Session.is_active.is_(False), SessionFeature.session_id.is_(None)),
    )

    return [
        {"name": "Each action belongs to its session's user", "checked": total_activities, "failed": wrong_user},
        {"name": "No session ends before it starts", "checked": total_sessions, "failed": bad_end},
        {"name": "Action times fall inside their session", "checked": total_activities, "failed": outside},
        {"name": "Every closed session has a feature row", "checked": closed, "failed": without_features},
    ]


def get_data_profile(db: DbSession) -> dict:
    day = func.date(Activity.timestamp)
    daily = db.execute(
        select(day, func.count(Activity.id)).group_by(day).order_by(day)
    ).all()

    by_type = db.execute(
        select(Activity.activity_type, func.count(Activity.id))
        .group_by(Activity.activity_type)
        .order_by(func.count(Activity.id).desc())
    ).all()

    user_counts = dict(
        db.execute(select(User.persona, func.count(User.id)).group_by(User.persona)).all()
    )
    session_stats = db.execute(
        select(User.persona, func.count(Session.id), func.avg(Session.activity_count))
        .join(Session, Session.user_id == User.id)
        .group_by(User.persona)
        .order_by(func.avg(Session.activity_count))
    ).all()
    personas = [
        {
            "persona": persona,
            "users": int(user_counts.get(persona, 0)),
            "sessions": int(sessions),
            "mean_actions": float(mean_actions or 0),
        }
        for persona, sessions, mean_actions in session_stats
    ]

    columns = [getattr(SessionFeature, name) for name in FEATURE_NAMES]
    rows = db.execute(select(*columns)).all()
    features = []
    if rows:
        matrix = np.array(rows, dtype=float)
        for index, name in enumerate(FEATURE_NAMES):
            col = matrix[:, index]
            features.append(
                {
                    "name": name,
                    "group": _block_of(name),
                    "mean": float(col.mean()),
                    "median": float(np.median(col)),
                    "std": float(col.std()),
                    "min": float(col.min()),
                    "max": float(col.max()),
                }
            )

    return {
        "daily_activity": [{"date": str(d), "count": int(c)} for d, c in daily],
        "activity_types": [{"type": t, "count": int(c)} for t, c in by_type],
        "personas": personas,
        "checks": _validation_checks(db),
        "features": features,
    }


# ---------------------------------------------------------------------------
# Detection
# ---------------------------------------------------------------------------
def get_score_profile(db: DbSession, bins: int = 30) -> dict:
    """
    Histogram and statistics use the RAW forest score. The 0-1 score is a
    percentile rank, so its histogram is flat by construction and says nothing.
    """
    latest = _latest_scores_subquery()
    rows = db.execute(
        select(latest.c.anomaly_score, latest.c.band, User.persona, latest.c.raw_score)
        .join(Session, Session.id == latest.c.session_id)
        .join(User, User.id == Session.user_id)
    ).all()
    if not rows:
        return {"total": 0, "histogram": [], "stats": None, "cuts": None, "personas": []}

    raw = np.array([r[3] for r in rows], dtype=float)
    counts, edges = np.histogram(raw, bins=bins)

    def _cut(bands: set[str]) -> float | None:
        values = [r[3] for r in rows if r[1] in bands]
        return float(min(values)) if values else None

    personas = []
    for persona in sorted({r[2] for r in rows}):
        mine = [r for r in rows if r[2] == persona]
        values = np.array([r[0] for r in mine], dtype=float)
        personas.append(
            {
                "persona": persona,
                "sessions": len(mine),
                "median": float(np.median(values)),
                "p90": float(np.percentile(values, 90)),
                "flagged_share": sum(r[1] != "NORMAL" for r in mine) / len(mine),
            }
        )

    return {
        "total": len(rows),
        "histogram": [
            {"from": float(edges[i]), "to": float(edges[i + 1]), "count": int(c)}
            for i, c in enumerate(counts)
        ],
        "stats": {
            "mean": float(raw.mean()),
            "median": float(np.median(raw)),
            "std": float(raw.std()),
            "p90": float(np.percentile(raw, 90)),
            "p95": float(np.percentile(raw, 95)),
        },
        "cuts": {
            "slight": _cut({"SLIGHTLY_UNUSUAL", "HIGHLY_UNUSUAL"}),
            "high": _cut({"HIGHLY_UNUSUAL"}),
        },
        "personas": personas,
    }


# ---------------------------------------------------------------------------
# What changed from this user's usual activity
# ---------------------------------------------------------------------------
_MEASURES = {
    "session_duration_min": ("Session length", "min"),
    "n_page_views": ("Pages viewed", ""),
    "n_distinct_pages": ("Different pages", ""),
    "n_downloads": ("Downloads", ""),
    "n_failed_logins": ("Failed logins", ""),
    "actions_per_min": ("Actions per minute", ""),
    "log_total_bytes": ("Data transferred", "MB"),
}


def _display(name: str, value: float) -> float:
    if name == "log_total_bytes":
        return float(np.expm1(value) / 1_000_000)
    return float(value)


def get_comparison(db: DbSession, session_id: int) -> dict | None:
    session = db.get(Session, session_id)
    current = db.get(SessionFeature, session_id) if session else None
    if session is None or current is None:
        return None

    # Same window as the feature pipeline: earlier sessions that had ENDED.
    earlier = db.execute(
        select(SessionFeature)
        .join(Session, Session.id == SessionFeature.session_id)
        .where(
            Session.user_id == session.user_id,
            Session.ended_at < session.started_at,
            Session.ended_at >= session.started_at - timedelta(days=BASELINE_WINDOW_DAYS),
        )
        .order_by(Session.started_at.desc())
        .limit(BASELINE_WINDOW_SESSIONS)
    ).scalars().all()

    changes = compare_with_usual(
        {name: getattr(current, name) for name in FEATURE_NAMES},
        [{source: getattr(r, source) for source in _MEASURES} for r in earlier],
    )
    return {"session_id": session_id, "earlier_sessions": len(earlier), "changes": changes}


def compare_with_usual(current: dict, earlier: list[dict]) -> list[dict]:
    """Each measure of this visit beside the median of the earlier ones, biggest change first."""
    changes = []
    for z_name, source in Z_SOURCE.items():
        label, unit = _MEASURES[source]
        usual = (
            _display(source, float(np.median([r[source] for r in earlier]))) if earlier else None
        )
        changes.append(
            {
                "measure": label,
                "unit": unit,
                "current": _display(source, current[source]),
                "usual": usual,
                "z": float(current[z_name]),
            }
        )
    changes.sort(key=lambda c: abs(c["z"]), reverse=True)
    return changes


# ---------------------------------------------------------------------------
# Evaluation (labels joined AFTER scoring)
# ---------------------------------------------------------------------------
def get_evaluation(db: DbSession) -> dict:
    from sklearn.metrics import roc_curve

    from detector.evaluation import per_scenario_ranking, precision_recall_at_k, ranking_metrics

    latest = _latest_scores_subquery()
    rows = db.execute(
        select(latest.c.session_id, latest.c.raw_score).order_by(latest.c.session_id)
    ).all()
    labels = db.execute(
        select(ScenarioLabel.session_id, ScenarioLabel.scenario_code, ScenarioLabel.scenario_name)
    ).all()

    session_ids = np.array([r[0] for r in rows], dtype=np.int64)
    scores = np.array([r[1] for r in rows], dtype=float)
    by_session = {sid: code for sid, code, _ in labels}
    names = {code: name for _, code, name in labels}
    y = np.array([1 if int(s) in by_session else 0 for s in session_ids], dtype=int)

    if len(rows) < 2 or y.sum() == 0 or y.sum() == len(y):
        return {"available": False, "total": len(rows), "labelled": int(y.sum())}

    rank = ranking_metrics(scores, y)
    top_k = []
    for k in (50, 100, int(y.sum()), 200):
        precision, recall = precision_recall_at_k(scores, y, k)
        top_k.append({"k": min(k, len(rows)), "precision": precision, "recall": recall})

    fpr, tpr, _ = roc_curve(y, scores)
    keep = np.unique(np.linspace(0, len(fpr) - 1, min(80, len(fpr))).astype(int))

    cases = [
        {
            "code": c["scenario"],
            "name": names[c["scenario"]],
            "sessions": c["n_sessions"],
            "mean_percentile": c["mean_percentile"],
        }
        for c in per_scenario_ranking(scores, session_ids, by_session, y)
    ]

    return {
        "available": True,
        "total": len(rows),
        "labelled": int(y.sum()),
        "roc_auc": rank.roc_auc,
        "average_precision": rank.average_precision,
        "base_rate": rank.base_rate,
        "top_k": top_k,
        "roc_curve": [{"fpr": float(fpr[i]), "tpr": float(tpr[i])} for i in keep],
        "cases": cases,
    }
