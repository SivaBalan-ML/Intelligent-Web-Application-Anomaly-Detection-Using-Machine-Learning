from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session as DbSession

from api import shop as practice_shop
from api.dependencies import get_db
from api.routers.live import get_models

router = APIRouter(prefix="/api/shop", tags=["practice shop"])


class Login(BaseModel):
    user_id: int
    password: str = Field(max_length=64)
    new_device: bool = False


class Click(BaseModel):
    action: str = Field(max_length=80)
    label: str | None = Field(default=None, max_length=80)  # shown on the dashboard


def _answer(work):
    try:
        return work()
    except practice_shop.ShopError as error:
        raise HTTPException(status_code=error.status, detail=str(error)) from error


@router.get("/customers")
def customers(db: DbSession = Depends(get_db)) -> list[dict]:
    return practice_shop.customers(db)


@router.post("/login")
def login(body: Login, db: DbSession = Depends(get_db), models=Depends(get_models)) -> dict:
    return _answer(lambda: practice_shop.shop.login(db, models, body.user_id, body.password, body.new_device))


@router.get("/visits")
def visits() -> list[dict]:
    return practice_shop.shop.visits()


@router.get("/visits/{visit_id}")
def visit(visit_id: int) -> dict:
    return _answer(lambda: practice_shop.shop.visit(visit_id))


@router.post("/visits/{visit_id}/click")
def click(visit_id: int, body: Click) -> dict:
    return _answer(lambda: practice_shop.shop.click(visit_id, body.action, body.label))


@router.post("/visits/{visit_id}/logout")
def logout(visit_id: int) -> dict:
    return _answer(lambda: practice_shop.shop.finish(visit_id, practice_shop.LEFT))


@router.post("/visits/{visit_id}/block")
def block(visit_id: int) -> dict:
    """The site owner ends a visit from the dashboard."""
    return _answer(lambda: practice_shop.shop.finish(visit_id, practice_shop.BLOCKED))
