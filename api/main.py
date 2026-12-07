"""
The FastAPI application.

    python -m uvicorn api.main:app --reload --port 8000

Serves what Phases 1-3 already computed and stored in the database: users,
sessions, activities counts, and the persisted Isolation Forest scores.
Training happens offline in `scripts.train_detector`. The /api/live and
/api/shop routes score practice visits in memory with that saved model; the API
never writes to the database.
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import API_CORS_ORIGINS
from app.database import check_connection
from api.routers import anomalies, insights, live, sessions, shop, summary, users
from api.schemas import HealthResponse

app = FastAPI(
    title="Anomaly Detection API",
    description=(
        "Read-only API over the web-application behavioural anomaly detection "
        "system. Detects behavioural DEVIATION from a user's own baseline - "
        "not attacks, malware, or intrusions."
    ),
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=API_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST"],  # POST: the practice shop only
    allow_headers=["*"],
)

app.include_router(summary.router)
app.include_router(sessions.router)
app.include_router(anomalies.router)
app.include_router(users.router)
app.include_router(insights.router)
app.include_router(live.router)
app.include_router(shop.router)


@app.get("/health", response_model=HealthResponse, tags=["health"])
def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        database="connected" if check_connection() else "unreachable",
    )
