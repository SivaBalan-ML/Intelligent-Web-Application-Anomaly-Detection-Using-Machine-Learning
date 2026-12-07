from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session as DbSession

from api import live
from api.dependencies import get_db

router = APIRouter(prefix="/api/live", tags=["live"])


def get_models():
    try:
        return live.load_models()
    except FileNotFoundError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@router.get("/people")
def people(db: DbSession = Depends(get_db)) -> list[dict]:
    return live.practice_people(db)


@router.get("/visit")
def visit(db: DbSession = Depends(get_db), models=Depends(get_models)) -> dict:
    """A made-up practice visitor, checked now. Nothing is saved."""
    try:
        return live.random_visit(db, models)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get("/try")
def try_visit(
    user_id: int,
    do: list[str] = Query(default=[]),
    night: bool = False,
    new_device: bool = False,
    db: DbSession = Depends(get_db),
    models=Depends(get_models),
) -> dict:
    """One person's ordinary visit with extra actions added, checked now."""
    settings = {name for name, on in (("night", night), ("new_device", new_device)) if on}
    try:
        return live.try_visit(db, models, user_id, do, settings)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
