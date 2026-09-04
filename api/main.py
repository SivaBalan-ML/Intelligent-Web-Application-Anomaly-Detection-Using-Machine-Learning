"""
The FastAPI application.

    python -m uvicorn api.main:app --reload --port 8000

Serves what Phases 1-3 already computed and stored in PostgreSQL: users,
sessions, activities counts, and the persisted Isolation Forest scores. This
process never trains or scores anything itself - `scripts.train_detector` and
`scripts.evaluate_detector` do that offline, and this API only reads their
output.
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import API_CORS_ORIGINS
from app.database import check_connection
from api.routers import anomalies, sessions, summary, users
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
    allow_methods=["GET"],
    allow_headers=["*"],
)

app.include_router(summary.router)
app.include_router(sessions.router)
app.include_router(anomalies.router)
app.include_router(users.router)


@app.get("/health", response_model=HealthResponse, tags=["health"])
def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        database="connected" if check_connection() else "unreachable",
    )
