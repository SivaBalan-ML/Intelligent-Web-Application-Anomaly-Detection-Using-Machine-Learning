"""
The SessionPlan - a description of one session before it is written to the
database.

Why this exists
---------------
There are two kinds of session to create: normal ones, and ones that have
been deliberately made unusual for a scenario. Both must be turned into
database rows in exactly the same way, or the "unusual" sessions would differ
from normal ones for uninteresting technical reasons instead of behavioural
ones.

So the flow is always:

    profile  ->  SessionPlan  ->  (scenario may edit the plan)  ->  database

A scenario only ever edits this plan. It describes behaviour ("download 47
files at 3 a.m. from a new device"), never numbers that the model will later
compute for itself.
"""

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class SessionPlan:
    """Everything needed to write one session and its activities."""

    start_time: datetime
    duration_minutes: float

    n_pages: int
    n_downloads: int

    #: How many wrong-password attempts happen before the successful login.
    n_failed_logins: int = 0

    #: Specific pages to visit, in order. None = choose from the user's usual pages.
    forced_pages: list[str] | None = None

    #: Fraction of page views that return 403/404 instead of 200.
    error_rate: float = 0.0

    #: True = evenly spaced actions (a script). False = human bursts and pauses.
    machine_like_timing: bool = False

    #: Prefer the largest files in the catalogue rather than typical ones.
    prefer_large_files: bool = False

    #: Index into the user's device list. None = their primary device.
    device_index: int | None = None

    #: Extra devices that appear part-way through the session.
    switch_to_device_indices: list[int] = field(default_factory=list)

    #: If False the session has no LOGOUT and is closed by idle timeout.
    include_logout: bool = True

    # ---- bookkeeping (not behaviour) ----
    #: Set when this session was produced by an anomaly scenario.
    scenario_code: str | None = None
    scenario_name: str | None = None
    scenario_note: str | None = None

    @property
    def is_anomalous(self) -> bool:
        return self.scenario_code is not None

    def mark(self, code: str, name: str, note: str) -> "SessionPlan":
        """Tag this plan as belonging to an anomaly scenario."""
        self.scenario_code = code
        self.scenario_name = name
        self.scenario_note = note
        return self
