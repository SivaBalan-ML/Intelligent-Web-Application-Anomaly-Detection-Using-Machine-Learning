"""
Pydantic response schemas.

Every schema that can show a model score also has the option to show a
`ground_truth` block. The two are kept in separate nested objects on purpose:

    score        - what the detector produced (unsupervised, no label used)
    ground_truth - the scenario label, present ONLY for evaluation/demo

Nesting them separately - rather than flattening scenario_code alongside
raw_score - keeps it visually and structurally obvious, at the one place the
API touches labels, that the label is an answer key and not something the
model saw.
"""

from datetime import datetime
from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


# ---------------------------------------------------------------------------
# Generic pagination envelope
# ---------------------------------------------------------------------------
class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------
class HealthResponse(BaseModel):
    status: str
    database: str


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
class SummaryResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    total_users: int
    total_sessions: int
    total_closed_sessions: int
    total_activities: int
    total_scored_sessions: int
    total_anomalies: int
    anomaly_rate: float = Field(
        description="total_anomalies / total_scored_sessions"
    )
    model_version: str | None = Field(
        default=None, description="model_version of the most recently scored batch"
    )
    band_counts: dict[str, int] = Field(
        default_factory=dict,
        description="count of scored sessions per band (NORMAL / SLIGHTLY_UNUSUAL / HIGHLY_UNUSUAL)",
    )


# ---------------------------------------------------------------------------
# Ground truth (evaluation only - never model input)
# ---------------------------------------------------------------------------
class GroundTruthLabel(BaseModel):
    """
    The scenario answer key for one session. Present only on sessions the
    data generator deliberately made unusual. This is diagnostic / evaluation
    information - the detector never sees it.
    """

    scenario_code: str
    scenario_name: str
    is_anomaly: bool
    note: str | None = None


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------
class SessionListItem(BaseModel):
    session_id: int
    user_id: int
    username: str
    persona: str
    started_at: datetime
    ended_at: datetime | None
    is_active: bool
    duration_minutes: float
    activity_count: int
    source: str
    anomaly_score: float | None = Field(
        default=None, description="0..1 calibrated score, if this session has been scored"
    )
    band: str | None = None


class SessionDetail(SessionListItem):
    end_reason: str | None
    device_id: int | None
    features: dict[str, float] | None = Field(
        default=None,
        description="the 32-feature vector actually used by the detector, if computed",
    )
    is_cold_start: bool | None = None
    n_prior_sessions: int | None = None
    ground_truth: GroundTruthLabel | None = None


# ---------------------------------------------------------------------------
# Anomalies
# ---------------------------------------------------------------------------
class AnomalyListItem(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    session_id: int
    user_id: int
    username: str
    persona: str
    started_at: datetime
    scored_at: datetime
    model_version: str
    raw_score: float
    anomaly_score: float
    band: str
    prediction: int = Field(description="1 = flagged anomaly, 0 = normal (uses `contamination`)")
    ground_truth: GroundTruthLabel | None = Field(
        default=None,
        description="present only when this session was deliberately made unusual "
        "by the data generator; evaluation/demo information, not model input",
    )


class AnomalyDetail(AnomalyListItem):
    features: dict[str, float] = Field(
        description="the exact feature vector the detector scored"
    )
    top_factors: dict | None = None


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------
class UserListItem(BaseModel):
    user_id: int
    username: str
    persona: str
    is_demo: bool
    created_at: datetime
    total_sessions: int
    mean_anomaly_score: float | None = None
    max_anomaly_score: float | None = None
    flagged_session_count: int = Field(
        description="sessions with band != NORMAL"
    )


class RecentSession(BaseModel):
    session_id: int
    started_at: datetime
    ended_at: datetime | None
    duration_minutes: float
    activity_count: int
    anomaly_score: float | None = None
    band: str | None = None


class UserDetail(UserListItem):
    n_devices: int
    recent_sessions: list[RecentSession]
