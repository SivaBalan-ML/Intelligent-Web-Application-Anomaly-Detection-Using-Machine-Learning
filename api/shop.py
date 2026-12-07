"""
The practice shop - real clicks, checked while they happen.

Someone logs into the shop as one of the dataset's users and browses. Every
click arrives here as one activity and the visit is scored again with the saved
model (api/live.py). Visits are held in memory only: nothing is written to the
database, and restarting the server forgets them.

Two choices matter when reading a score, and the dashboard states both:

WARM START
    The model judges whole visits (about half an hour). A visit that is three
    clicks old looks unusual simply for being short. So a shop visit begins
    with the customer's own ordinary visit already in it, and the clicks made
    in the shop are added on top - the "someone else takes over the account"
    situation.

PRACTICE CLOCK
    A few seconds between real clicks stands for about a minute of shopping:
    each real gap is capped and then stretched (see `clock_gap`).

The shop's pages and files are the detector's own page and file names; only
their labels on screen are shop labels. The model has never seen other names.
"""

from __future__ import annotations

import itertools
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy.orm import Session as DbSession

from api import live
from app.activity_types import (
    PAGES,
    RESTRICTED_PAGES,
    STATUS_FORBIDDEN,
    STATUS_OK,
    STATUS_UNAUTHORIZED,
    ActivityType,
)
from app.models import User

#: The one password the practice shop accepts. Anything else is a failed login.
PRACTICE_PASSWORD = "shop123"

CLOCK_STRETCH = 12.0
LONGEST_REAL_GAP = 8.0   # seconds: stepping away does not make a day-long visit
SHORTEST_REAL_GAP = 0.2
MAX_CLICKS = 200
MAX_VISITS = 20

SIGNING_IN, SHOPPING, LEFT, BLOCKED = "signing_in", "shopping", "left", "blocked"
OPEN = (SIGNING_IN, SHOPPING)


class ShopError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def clock_gap(real_seconds: float) -> float:
    """Practice-clock seconds standing for a real pause between two clicks."""
    return min(max(real_seconds, SHORTEST_REAL_GAP), LONGEST_REAL_GAP) * CLOCK_STRETCH


@dataclass
class Visit:
    id: int
    person: live.Person
    started: datetime
    device: int | None
    usual: list[live.Event]          # the ordinary visit it begins with
    new_device: bool
    status: str = SIGNING_IN
    failed: list[live.Event] = field(default_factory=list)
    clicks: list[live.Event] = field(default_factory=list)
    last_click: float = 0.0
    changed_at: float = 0.0
    opened_at: str = ""
    scores: list[float] = field(default_factory=list)
    result: dict = field(default_factory=dict)

    def events(self) -> list[live.Event]:
        events = self.failed + self.usual + self.clicks
        if self.status == LEFT:
            events = events + [live.Event(self._end() + 30, ActivityType.LOGOUT, added=True)]
        return sorted(events, key=lambda e: e.at)

    def _end(self) -> float:
        return max((e.at for e in self.usual + self.clicks), default=0.0)

    def score(self) -> None:
        device = live.NEW_DEVICE_ID if self.new_device else self.device
        self.result = self.person.judge(self.started, self.events(), device)
        self.scores = (self.scores + [self.result["anomaly_score"]])[-40:]
        self.changed_at = time.monotonic()

    def view(self) -> dict:
        return {
            **self.result,
            "id": self.id,
            "status": self.status,
            "opened_at": self.opened_at,
            "new_device": self.new_device,
            "usual_actions": len(self.usual),
            "failed_logins": len(self.failed),
            "clicks": len(self.clicks),
            "scores": self.scores,
            "events": [e for e in self.result["events"] if e["added"]],
        }


class Shop:
    """All shop visits, newest last. One lock: FastAPI serves requests on threads."""

    def __init__(self):
        self._visits: OrderedDict[int, Visit] = OrderedDict()
        self._ids = itertools.count(1)
        self._lock = threading.RLock()

    def clear(self) -> None:
        with self._lock:
            self._visits.clear()

    def _get(self, visit_id: int) -> Visit:
        visit = self._visits.get(visit_id)
        if visit is None:
            raise ShopError(404, "That shop visit no longer exists. Please sign in again.")
        return visit

    def _new_visit(self, db: DbSession, models, user_id: int, new_device: bool) -> Visit:
        user = db.get(User, user_id)
        if user is None:
            raise ShopError(404, "There is no such customer.")
        try:
            person = live.Person(db, user, models)
        except LookupError as error:
            raise ShopError(404, "This customer has no earlier visits to compare with.") from error
        template = person.usual_template()
        events, device = person.replay(template)
        visit = Visit(
            id=next(self._ids),
            person=person,
            started=person.start_time(template),
            device=device,
            usual=[e for e in events if e.kind != ActivityType.LOGOUT],
            new_device=new_device,
            opened_at=datetime.now(timezone.utc).isoformat(),
        )
        self._visits[visit.id] = visit
        while len(self._visits) > MAX_VISITS:
            self._visits.popitem(last=False)
        return visit

    def login(self, db: DbSession, models, user_id: int, password: str, new_device: bool) -> dict:
        with self._lock:
            open_ones = [v for v in self._visits.values()
                         if v.person.user.id == user_id and v.status in OPEN]
            # Wrong passwords typed just before belong to the visit that follows them.
            visit = next((v for v in open_ones if v.status == SIGNING_IN), None)
            if visit is None:
                visit = self._new_visit(db, models, user_id, new_device)
            visit.new_device = new_device

            if password != PRACTICE_PASSWORD:
                if len(visit.failed) < MAX_CLICKS:
                    at = len(visit.failed) + 1.0
                    visit.failed.append(live.Event(
                        at, ActivityType.LOGIN_FAILED, status=STATUS_UNAUTHORIZED, added=True))
                visit.score()
                return {"ok": False, "visit": visit.view()}

            for other in open_ones:
                if other is not visit:
                    other.status = LEFT
            visit.status = SHOPPING
            visit.last_click = time.monotonic()
            visit.score()
            return {"ok": True, "visit": visit.view()}

    def click(self, visit_id: int, action: str, label: str | None = None) -> dict:
        with self._lock:
            visit = self._get(visit_id)
            if visit.status == BLOCKED:
                raise ShopError(409, "The site owner ended this visit.")
            if visit.status != SHOPPING:
                raise ShopError(409, "You are not signed in.")
            if len(visit.clicks) >= MAX_CLICKS:
                raise ShopError(409, "That is enough clicking for one visit. Please sign in again.")

            now = time.monotonic()
            at = visit._end() + clock_gap(now - visit.last_click)
            kind, _, name = action.partition(":")
            if kind == "page" and name in PAGES:
                status = STATUS_FORBIDDEN if name in RESTRICTED_PAGES else STATUS_OK
                event = live.Event(at, ActivityType.PAGE_VIEW, page=name, status=status,
                                   added=True, label=label)
            elif kind == "file" and name in live.FILE_SIZES:
                event = live.Event(at, ActivityType.DOWNLOAD, file=name,
                                   bytes=live.FILE_SIZES[name], added=True, label=label)
            else:
                raise ShopError(422, f"Unknown shop action: {action}")
            visit.clicks.append(event)
            visit.last_click = now
            visit.score()
            return visit.view()

    def finish(self, visit_id: int, status: str) -> dict:
        with self._lock:
            visit = self._get(visit_id)
            if visit.status in OPEN:
                visit.status = status
                if status == LEFT:
                    visit.score()  # signing out is one more action
                else:
                    visit.changed_at = time.monotonic()
            return visit.view()

    def visit(self, visit_id: int) -> dict:
        with self._lock:
            return self._get(visit_id).view()

    def visits(self) -> list[dict]:
        """Most recently active first."""
        with self._lock:
            ordered = sorted(self._visits.values(), key=lambda v: v.changed_at, reverse=True)
            return [v.view() for v in ordered]


shop = Shop()


def customers(db: DbSession) -> list[dict]:
    """Everyone who can be signed in as. The steady, well-known ones come first."""
    practice = {p["user_id"] for p in live.practice_people(db)}
    people = [
        {"user_id": u.id, "username": u.username, "persona": u.persona,
         "visits": n, "practice": u.id in practice}
        for u, n in live._people_with_history(db, 10) or live._people_with_history(db, 1)
    ]
    return sorted(people, key=lambda p: (not p["practice"], p["username"]))
