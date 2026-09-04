from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session as DbSession

from api import queries
from api.dependencies import get_db
from api.schemas import Page, SessionDetail, SessionListItem

router = APIRouter(prefix="/api/sessions", tags=["sessions"])


@router.get("", response_model=Page[SessionListItem])
def list_sessions(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user_id: int | None = Query(None),
    is_active: bool | None = Query(None),
    persona: str | None = Query(None),
    db: DbSession = Depends(get_db),
) -> Page[SessionListItem]:
    items, total = queries.list_sessions(
        db, limit=limit, offset=offset, user_id=user_id, is_active=is_active, persona=persona
    )
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.get("/{session_id}", response_model=SessionDetail)
def get_session(session_id: int, db: DbSession = Depends(get_db)) -> SessionDetail:
    row = queries.get_session_detail(db, session_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"session {session_id} not found")
    return SessionDetail(**row)
