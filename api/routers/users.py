from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session as DbSession

from api import queries
from api.dependencies import get_db
from api.schemas import Page, UserDetail, UserListItem

router = APIRouter(prefix="/api/users", tags=["users"])


@router.get("", response_model=Page[UserListItem])
def list_users(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    persona: str | None = Query(None),
    db: DbSession = Depends(get_db),
) -> Page[UserListItem]:
    items, total = queries.list_users(db, limit=limit, offset=offset, persona=persona)
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.get("/{user_id}", response_model=UserDetail)
def get_user(
    user_id: int,
    recent_limit: int = Query(10, ge=1, le=100),
    db: DbSession = Depends(get_db),
) -> UserDetail:
    row = queries.get_user_detail(db, user_id, recent_limit=recent_limit)
    if row is None:
        raise HTTPException(status_code=404, detail=f"user {user_id} not found")
    return UserDetail(**row)
