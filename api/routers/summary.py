from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session as DbSession

from api import queries
from api.dependencies import get_db
from api.schemas import SummaryResponse

router = APIRouter(prefix="/api", tags=["summary"])


@router.get("/summary", response_model=SummaryResponse)
def get_summary(db: DbSession = Depends(get_db)) -> SummaryResponse:
    return SummaryResponse(**queries.get_summary(db))
