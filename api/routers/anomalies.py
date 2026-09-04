from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session as DbSession

from api import queries
from api.dependencies import get_db
from api.schemas import AnomalyDetail, AnomalyListItem, Page

router = APIRouter(prefix="/api/anomalies", tags=["anomalies"])


@router.get("", response_model=Page[AnomalyListItem])
def list_anomalies(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    band: str | None = Query(
        None, description="NORMAL, SLIGHTLY_UNUSUAL or HIGHLY_UNUSUAL"
    ),
    min_score: float | None = Query(None, ge=0.0, le=1.0),
    model_version: str | None = Query(None),
    user_id: int | None = Query(None),
    db: DbSession = Depends(get_db),
) -> Page[AnomalyListItem]:
    items, total = queries.list_anomalies(
        db,
        limit=limit,
        offset=offset,
        band=band,
        min_score=min_score,
        model_version=model_version,
        user_id=user_id,
    )
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.get("/{session_id}", response_model=AnomalyDetail)
def get_anomaly(session_id: int, db: DbSession = Depends(get_db)) -> AnomalyDetail:
    row = queries.get_anomaly_detail(db, session_id)
    if row is None:
        raise HTTPException(
            status_code=404, detail=f"no anomaly score for session {session_id}"
        )
    return AnomalyDetail(**row)
