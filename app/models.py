"""
Database tables.

Six tables, and the reason each one exists:

    users            who uses the application
    user_devices     which machines/browsers an account has been seen on
    sessions         one continuous period of website usage
    activities       the individual recorded actions (the raw data)
    anomaly_results  where Phase 3 will write model scores (empty for now)
    scenario_labels  ground truth: which generated sessions were made unusual
                     on purpose, and by which scenario

`scenario_labels` is kept in its own table on purpose. It is the answer key.
Keeping it separate from `sessions` and `activities` makes it structurally
harder to accidentally feed the answers into the model later on.
"""

from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    """Current time, always timezone-aware UTC.

    Every timestamp in this project is stored in UTC. Converting to local
    time is the job of whatever displays the data. Mixing local and UTC
    timestamps would corrupt any time-of-day behaviour we measure later.
    """
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# users
# ---------------------------------------------------------------------------
class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    email: Mapped[str] = mapped_column(String(160), nullable=False)

    #: "light", "moderate", "heavy" or "night_shift".
    #: This is generator bookkeeping only - the ML model never sees it.
    persona: Mapped[str] = mapped_column(String(32), nullable=False, default="moderate")

    #: True for the handful of accounts used by the live Flask demo.
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    devices: Mapped[list["UserDevice"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    sessions: Mapped[list["Session"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<User {self.id} {self.username} ({self.persona})>"


# ---------------------------------------------------------------------------
# user_devices
# ---------------------------------------------------------------------------
class UserDevice(Base):
    """A device/browser an account has been seen on.

    Identified by a `fingerprint` string rather than anything personal. Two
    later scenarios depend on this table: "logged in from a device never seen
    before" and "the same account used from several devices at once".
    """

    __tablename__ = "user_devices"
    __table_args__ = (
        UniqueConstraint("user_id", "fingerprint", name="uq_user_device"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )

    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    device_type: Mapped[str] = mapped_column(String(32), nullable=False, default="desktop")
    user_agent: Mapped[str] = mapped_column(String(256), nullable=False, default="")

    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    #: True for the device the user normally works from.
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    user: Mapped["User"] = relationship(back_populates="devices")

    def __repr__(self) -> str:
        return f"<UserDevice {self.id} user={self.user_id} {self.fingerprint}>"


# ---------------------------------------------------------------------------
# sessions
# ---------------------------------------------------------------------------
class Session(Base):
    """One continuous period of website usage.

    Starts at login. Ends either when the user logs out, or when 30 minutes
    pass with no activity (see SESSION_IDLE_TIMEOUT_MINUTES in config.py).
    """

    __tablename__ = "sessions"
    __table_args__ = (
        Index("ix_sessions_user_started", "user_id", "started_at"),
        Index("ix_sessions_open", "is_active", "last_activity_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    device_id: Mapped[int | None] = mapped_column(
        ForeignKey("user_devices.id", ondelete="SET NULL"), nullable=True
    )

    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    #: Timestamp of the most recent activity. Kept here so that finding
    #: timed-out sessions does not require scanning the activities table.
    last_activity_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    #: "logout", "idle_timeout" or "generated".
    end_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)

    #: Denormalised counter, kept in step by SessionManager.
    activity_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    #: "generator" or "demo_app" - tells you where the row came from.
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="generator")

    user: Mapped["User"] = relationship(back_populates="sessions")
    activities: Mapped[list["Activity"]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )

    @property
    def duration_minutes(self) -> float:
        """Length of the session in minutes (0.0 while still open)."""
        if self.ended_at is None:
            return 0.0
        return (self.ended_at - self.started_at).total_seconds() / 60.0

    def __repr__(self) -> str:
        state = "open" if self.is_active else "closed"
        return f"<Session {self.id} user={self.user_id} {state} n={self.activity_count}>"


# ---------------------------------------------------------------------------
# activities
# ---------------------------------------------------------------------------
class Activity(Base):
    """One recorded action. This is the raw data the whole project rests on.

    The table is append-only: rows are never updated or deleted. That means
    any feature we invent later can always be recomputed from scratch.
    """

    __tablename__ = "activities"
    __table_args__ = (
        Index("ix_activities_user_time", "user_id", "timestamp"),
        Index("ix_activities_session_time", "session_id", "timestamp"),
    )

    # BIGINT on PostgreSQL, because this table grows fastest of all.
    # SQLite only auto-increments a plain INTEGER primary key, so the variant
    # keeps the test suite working without weakening the real schema.
    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    session_id: Mapped[int] = mapped_column(
        ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False
    )
    device_id: Mapped[int | None] = mapped_column(
        ForeignKey("user_devices.id", ondelete="SET NULL"), nullable=True
    )

    #: One of the six values in ActivityType. Stored as text for readability.
    activity_type: Mapped[str] = mapped_column(String(24), nullable=False, index=True)

    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    #: For PAGE_VIEW - which page. NULL for logins/logouts.
    page_path: Mapped[str | None] = mapped_column(String(128), nullable=True)

    #: For DOWNLOAD - which file.
    resource_name: Mapped[str | None] = mapped_column(String(128), nullable=True)

    #: For DOWNLOAD - file size. 0 for everything else.
    bytes_transferred: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)

    #: 200 normally; 401/403/404 when the request failed.
    status_code: Mapped[int] = mapped_column(Integer, nullable=False, default=200)

    #: Anything extra we may want later, without changing the schema.
    extra: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    session: Mapped["Session"] = relationship(back_populates="activities")

    def __repr__(self) -> str:
        return (
            f"<Activity {self.id} {self.activity_type} "
            f"user={self.user_id} session={self.session_id}>"
        )


# ---------------------------------------------------------------------------
# anomaly_results  (schema only - nothing writes to this table in Phase 1)
# ---------------------------------------------------------------------------
class AnomalyResult(Base):
    """Where the Phase 3 model will write one score per session.

    Created now so the schema is complete and the relationships are visible,
    but deliberately left empty: Phase 1 does no anomaly detection.

    There can be several rows per session - one per model version - so that a
    retrained model can re-score old sessions and the two can be compared.
    """

    __tablename__ = "anomaly_results"
    __table_args__ = (
        UniqueConstraint("session_id", "model_version", name="uq_session_model"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int] = mapped_column(
        ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )

    model_version: Mapped[str] = mapped_column(String(32), nullable=False, default="none")

    #: Raw output of the model (Isolation Forest score_samples).
    raw_score: Mapped[float | None] = mapped_column(Float, nullable=True)

    #: The same score rescaled to 0.0 - 1.0 for display.
    anomaly_score: Mapped[float | None] = mapped_column(Float, nullable=True)

    #: "NORMAL", "SLIGHTLY_UNUSUAL" or "HIGHLY_UNUSUAL".
    #: Threshold-free display banding of anomaly_score - NOT the model's own
    #: verdict. See `prediction` below for that.
    band: Mapped[str | None] = mapped_column(String(24), nullable=True)

    #: sklearn IsolationForest.predict() verdict: 1 = anomaly, 0 = normal.
    #: This is the ONLY field here that depends on `contamination` - see
    #: detector/model.py and docs/DETECTOR.md. Kept distinct from `band`,
    #: which is a separate, arbitrary display cut-off on anomaly_score.
    prediction: Mapped[int | None] = mapped_column(Integer, nullable=True)

    #: Which behaviours pushed the score up, for the dashboard explanation.
    top_factors: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    scored_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


# ---------------------------------------------------------------------------
# scenario_labels  (the answer key)
# ---------------------------------------------------------------------------
class ScenarioLabel(Base):
    """Records which generated sessions were deliberately made unusual.

    Used ONLY to score the model in Phase 3. The model is never trained on
    this table - Isolation Forest learns without labels.
    """

    __tablename__ = "scenario_labels"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int] = mapped_column(
        ForeignKey("sessions.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )

    is_anomaly: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    #: "S01" .. "S25"
    scenario_code: Mapped[str] = mapped_column(String(8), nullable=False, index=True)
    scenario_name: Mapped[str] = mapped_column(String(64), nullable=False)

    #: Free-text note describing what was injected, e.g. "47 downloads at 03:14".
    note: Mapped[str | None] = mapped_column(String(256), nullable=True)

    def __repr__(self) -> str:
        return f"<ScenarioLabel session={self.session_id} {self.scenario_code}>"


# ---------------------------------------------------------------------------
# session_features  (Phase 2)
# ---------------------------------------------------------------------------
class SessionFeature(Base):
    """
    The computed feature vector for one session.

    Stored with NAMED COLUMNS rather than a JSON blob so the table can be
    queried and inspected in plain SQL during a demo, and so the database
    itself type-checks the values.

    `is_cold_start` and `n_prior_sessions` are stored here for the dashboard
    to display, but they are NOT part of the model's input vector - see
    features/spec.py METADATA_FIELDS. Feeding `is_cold_start` to the model
    would let it learn "new users are different", which is circular.

    Scenario labels are deliberately absent from this table.
    """

    __tablename__ = "session_features"

    session_id: Mapped[int] = mapped_column(
        ForeignKey("sessions.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )

    feature_spec_version: Mapped[str] = mapped_column(
        String(16), nullable=False, default="2.0.0"
    )
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    # -- metadata (not model input) --
    is_cold_start: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    n_prior_sessions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # -- Block A: within-session (14) --
    session_duration_min: Mapped[float] = mapped_column(Float, nullable=False)
    n_page_views: Mapped[float] = mapped_column(Float, nullable=False)
    n_distinct_pages: Mapped[float] = mapped_column(Float, nullable=False)
    n_downloads: Mapped[float] = mapped_column(Float, nullable=False)
    n_failed_logins: Mapped[float] = mapped_column(Float, nullable=False)
    total_events: Mapped[float] = mapped_column(Float, nullable=False)
    actions_per_min: Mapped[float] = mapped_column(Float, nullable=False)
    cv_inter_event_gap: Mapped[float] = mapped_column(Float, nullable=False)
    page_repeat_ratio: Mapped[float] = mapped_column(Float, nullable=False)
    downloads_per_page: Mapped[float] = mapped_column(Float, nullable=False)
    error_rate: Mapped[float] = mapped_column(Float, nullable=False)
    log_total_bytes: Mapped[float] = mapped_column(Float, nullable=False)
    frac_pages_new_to_user: Mapped[float] = mapped_column(Float, nullable=False)
    transition_rarity: Mapped[float] = mapped_column(Float, nullable=False)

    # -- Block B: per-user relative deviation (7) --
    z_duration: Mapped[float] = mapped_column(Float, nullable=False)
    z_page_views: Mapped[float] = mapped_column(Float, nullable=False)
    z_distinct_pages: Mapped[float] = mapped_column(Float, nullable=False)
    z_downloads: Mapped[float] = mapped_column(Float, nullable=False)
    z_failed_logins: Mapped[float] = mapped_column(Float, nullable=False)
    z_actions_per_min: Mapped[float] = mapped_column(Float, nullable=False)
    z_total_bytes: Mapped[float] = mapped_column(Float, nullable=False)

    # -- Block C: temporal (5) --
    hour_sin: Mapped[float] = mapped_column(Float, nullable=False)
    hour_cos: Mapped[float] = mapped_column(Float, nullable=False)
    hour_rarity_for_user: Mapped[float] = mapped_column(Float, nullable=False)
    weekend_rarity_for_user: Mapped[float] = mapped_column(Float, nullable=False)
    schedule_shift_hours: Mapped[float] = mapped_column(Float, nullable=False)

    # -- Block D: cross-session context (6) --
    n_sessions_last_24h: Mapped[float] = mapped_column(Float, nullable=False)
    z_sessions_per_day: Mapped[float] = mapped_column(Float, nullable=False)
    log_hours_since_prev_session: Mapped[float] = mapped_column(Float, nullable=False)
    is_new_device: Mapped[float] = mapped_column(Float, nullable=False)
    n_distinct_devices_last_24h: Mapped[float] = mapped_column(Float, nullable=False)
    concurrent_session_minutes: Mapped[float] = mapped_column(Float, nullable=False)

    def __repr__(self) -> str:
        return f"<SessionFeature session={self.session_id} user={self.user_id}>"
