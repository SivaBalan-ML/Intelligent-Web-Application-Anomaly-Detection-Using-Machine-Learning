from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session as DbSession

from api import insights
from api.dependencies import get_db

router = APIRouter(prefix="/api", tags=["insights"])


@router.get("/data-profile")
def data_profile(db: DbSession = Depends(get_db)) -> dict:
    return insights.get_data_profile(db)


@router.get("/score-profile")
def score_profile(db: DbSession = Depends(get_db)) -> dict:
    return insights.get_score_profile(db)


@router.get("/evaluation")
def evaluation(db: DbSession = Depends(get_db)) -> dict:
    return insights.get_evaluation(db)


@router.get("/sessions/{session_id}/comparison")
def comparison(session_id: int, db: DbSession = Depends(get_db)) -> dict:
    result = insights.get_comparison(db, session_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"no features for session {session_id}")
    return result
