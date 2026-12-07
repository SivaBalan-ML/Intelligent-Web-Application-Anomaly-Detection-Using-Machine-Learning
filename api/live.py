"""
Live checking - score a visit that is happening now.

A practice visit is built in memory, turned into the same 32 features as every
stored session (features/assemble.py) and scored by the same saved Isolation
Forest. Nothing is written to the database, so the dataset and the evaluation
results never change because someone played with the live screens.

Each visit starts as a replay of one of the person's own ordinary visits.
"Actions" are then added on top of it. It is placed on the first weekday after
the stored data ends, so everything it is compared with is in its past.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from types import SimpleNamespace

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from api.insights import compare_with_usual
from api.queries import _latest_scores_subquery
from app.activity_types import (
    DOWNLOADABLE_FILES,
    PAGES,
    RESTRICTED_PAGES,
    STATUS_FORBIDDEN,
    STATUS_OK,
    STATUS_UNAUTHORIZED,
    ActivityType,
)
from app.models import Session, User
from detector.model import AnomalyDetector
from features.artifacts import PopulationArtifacts
from features.assemble import history_of, load_sessions_and_activities, new_session_features
from features.spec import FEATURE_NAMES
from scripts.evaluate_detector import _band

BIG_FILE = "database-backup.zip"
FILE_SIZES = dict(DOWNLOADABLE_FILES)
NEW_DEVICE_ID = -1
MAX_ACTIONS = 40

#: Things a visitor can be made to do on top of their ordinary visit.
TRICKS = ("wrong_password", "many_downloads", "big_file", "fast_pages", "admin", "long_stay")
#: Things about the visit itself rather than what is done during it.
SETTINGS = ("night", "new_device")


@dataclass(frozen=True)
class Event:
    at: float  # seconds after the visit started
    kind: ActivityType
    page: str | None = None
    file: str | None = None
    bytes: int = 0
    status: int = STATUS_OK
    added: bool = False  # added on top of the ordinary visit
    label: str | None = None  # what a person would call it; never a feature


@lru_cache(maxsize=1)
def load_models() -> tuple[PopulationArtifacts, AnomalyDetector]:
    artifacts = PopulationArtifacts.load()
    if artifacts is None:
        raise FileNotFoundError("no population artifacts - run `python -m scripts.build_features`")
    return artifacts, AnomalyDetector.load()


def _utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


# ---------------------------------------------------------------------------
# One person, ready to be checked against
# ---------------------------------------------------------------------------
class Person:
    def __init__(self, db: DbSession, user: User, models):
        self.artifacts, self.detector = models
        self.user = user
        self.sessions, self.activities = load_sessions_and_activities(db, user.id)
        if not self.sessions:
            raise LookupError(f"user {user.id} has no finished visits")
        self.sessions.sort(key=lambda s: (_utc(s.started_at), s.id))
        self.baseline, self.history = history_of(
            user.id, self.sessions, self.activities, self.artifacts
        )
        latest = _utc(db.execute(select(func.max(Session.started_at))).scalar_one())
        day = latest.date() + timedelta(days=1)
        while day.weekday() >= 5:
            day += timedelta(days=1)
        self.day = day

        scores = _latest_scores_subquery()
        self.ordinary_ids = set(
            db.execute(
                select(Session.id)
                .join(scores, scores.c.session_id == Session.id)
                .where(Session.user_id == user.id, scores.c.band == "NORMAL")
            ).scalars()
        )

    # -- building a visit --------------------------------------------------
    def ordinary_sessions(self) -> list:
        return [s for s in self.sessions if s.id in self.ordinary_ids] or self.sessions

    def replay(self, template) -> tuple[list[Event], int | None]:
        start = _utc(template.started_at)
        events = [
            Event(
                at=(_utc(a.timestamp) - start).total_seconds(),
                kind=ActivityType(a.activity_type),
                page=a.page_path,
                file=a.resource_name,
                bytes=a.bytes_transferred or 0,
                status=a.status_code,
            )
            for a in sorted(self.activities[template.id], key=lambda a: (_utc(a.timestamp), a.id))
        ]
        return events, template.device_id

    def usual_template(self):
        """The ordinary visit the detector is most comfortable with, among the recent ones."""
        recent = self.ordinary_sessions()[-12:]
        scores = self._scores([self._build(s, [], set())[1] for s in recent])  # one model call
        return recent[int(np.argmin(scores))]

    def usual_pages(self) -> list[str]:
        counts: dict[str, int] = {}
        for session in self.sessions:
            for a in self.activities[session.id]:
                if a.page_path:
                    counts[a.page_path] = counts.get(a.page_path, 0) + 1
        return sorted(counts, key=counts.get, reverse=True)[:6] or PAGES[:6]

    # -- checking it -------------------------------------------------------
    def _scores(self, rows: list[dict]) -> np.ndarray:
        names = self.detector.config.feature_names
        x = np.array([[float(row[n]) for n in names] for row in rows])
        return self.detector.anomaly_score(x, names)

    def _build(self, template, actions: list[str], settings: set[str]):
        """Put the visit together and compute its features. Returns (start, features, events)."""
        events, device_id = self.replay(template)
        events = add_actions(events, actions, self.usual_pages())

        started = self.start_time(template, 3 if "night" in settings else None)
        device = NEW_DEVICE_ID if "new_device" in settings else device_id
        return started, self._features(started, events, device), events

    def _features(self, started: datetime, events: list[Event], device: int | None) -> dict:
        """The 32 features of a visit made of `events`, not saved anywhere."""
        ended = started + timedelta(seconds=max((e.at for e in events), default=0.0))
        visit = SimpleNamespace(
            id=0, user_id=self.user.id, device_id=device, started_at=started, ended_at=ended
        )
        records = [
            SimpleNamespace(
                id=i, activity_type=e.kind.value, timestamp=started + timedelta(seconds=e.at),
                page_path=e.page, resource_name=e.file, bytes_transferred=e.bytes,
                status_code=e.status,
            )
            for i, e in enumerate(events)
        ]
        return new_session_features(visit, records, self.baseline, self.history, self.artifacts)

    def start_time(self, template, hour: int | None = None) -> datetime:
        """The practice day, at the time this person's ordinary visit began."""
        usual = _utc(template.started_at)
        return datetime(
            self.day.year, self.day.month, self.day.day,
            usual.hour if hour is None else hour, usual.minute, tzinfo=timezone.utc,
        )

    def check(self, template, actions: list[str], settings: set[str]) -> dict:
        return self._report(*self._build(template, actions, settings))

    def judge(self, started: datetime, events: list[Event], device: int | None) -> dict:
        """Score a visit whose events the caller has put together."""
        return self._report(started, self._features(started, events, device), events)

    def _report(self, started: datetime, row: dict, events: list[Event]) -> dict:
        score = float(self._scores([row])[0])
        earlier = self.baseline._window(started)
        return {
            "user_id": self.user.id,
            "username": self.user.username,
            "persona": self.user.persona,
            "duration_min": row["session_duration_min"],
            "activity_count": len(events),
            "hour": started.hour,
            "anomaly_score": score,
            "band": _band(score),
            "comparison": {
                "session_id": 0,
                "earlier_sessions": len(earlier),
                "changes": compare_with_usual(row, earlier),
            },
            "features": {n: float(row[n]) for n in FEATURE_NAMES},
            "events": [
                {
                    "minute": e.at / 60.0,
                    "type": e.kind.value,
                    "target": e.page or e.file,
                    "added": e.added,
                    "label": e.label,
                }
                for e in events
            ],
        }


# ---------------------------------------------------------------------------
# Actions added to a visit
# ---------------------------------------------------------------------------
def _page(at: float, path: str) -> Event:
    status = STATUS_FORBIDDEN if path in RESTRICTED_PAGES else STATUS_OK
    return Event(at, ActivityType.PAGE_VIEW, page=path, status=status, added=True)


def _download(at: float, name: str) -> Event:
    return Event(at, ActivityType.DOWNLOAD, file=name, bytes=FILE_SIZES[name], added=True)


def add_actions(events: list[Event], actions: list[str], usual_pages: list[str]) -> list[Event]:
    """
    Append actions to a visit, in the order given.

    An action is a trick name, "page:<path>" or "file:<name>". A logout, if the
    visit has one, stays at the end.
    """
    body = [e for e in events if e.kind != ActivityType.LOGOUT]
    logout = next((e for e in events if e.kind == ActivityType.LOGOUT), None)
    end = max((e.at for e in body), default=0.0)

    for action in actions[:MAX_ACTIONS]:
        new: list[Event] = []
        if action.startswith("page:") and action[5:] in PAGES:
            new = [_page(end + 60, action[5:])]
        elif action.startswith("file:") and action[5:] in FILE_SIZES:
            new = [_download(end + 30, action[5:])]
        elif action == "wrong_password":
            new = [
                Event(end + 5 * i, ActivityType.LOGIN_FAILED, status=STATUS_UNAUTHORIZED, added=True)
                for i in range(1, 9)
            ]
        elif action == "many_downloads":
            small = [name for name, size in DOWNLOADABLE_FILES if size < 10_000_000]
            new = [_download(end + 8 * i, small[i % len(small)]) for i in range(1, 16)]
        elif action == "big_file":
            new = [_download(end + 20, BIG_FILE)]
        elif action == "fast_pages":
            new = [_page(end + i, PAGES[i % (len(PAGES) - 2)]) for i in range(1, 61)]
        elif action == "admin":
            new = [_page(end + 20 * i, RESTRICTED_PAGES[i % 2]) for i in range(1, 7)]
        elif action == "long_stay":
            new = [_page(end + 360 * i, usual_pages[i % len(usual_pages)]) for i in range(1, 41)]
        if new:
            body.extend(new)
            end = new[-1].at

    if logout is not None:
        body.append(replace(logout, at=end + 30))
    return body


# ---------------------------------------------------------------------------
# What the two live screens ask for
# ---------------------------------------------------------------------------
def _people_with_history(db: DbSession, minimum: int) -> list[tuple[User, int]]:
    rows = db.execute(
        select(User, func.count(Session.id))
        .join(Session, Session.user_id == User.id)
        .where(Session.is_active.is_(False), User.is_demo.is_(False))
        .group_by(User.id)
        .having(func.count(Session.id) >= minimum)
        .order_by(User.id)
    ).all()
    return [(user, int(n)) for user, n in rows]


def practice_people(db: DbSession, minimum: int = 30) -> list[dict]:
    """One steady, well-known person of each kind to practise with."""
    scores = _latest_scores_subquery()
    flagged = dict(
        db.execute(
            select(Session.user_id, func.count(Session.id))
            .join(scores, scores.c.session_id == Session.id)
            .where(scores.c.band != "NORMAL")
            .group_by(Session.user_id)
        ).all()
    )
    candidates = _people_with_history(db, minimum) or _people_with_history(db, 1)

    chosen: dict[str, tuple[User, int]] = {}
    for user, n in sorted(candidates, key=lambda c: flagged.get(c[0].id, 0) / c[1]):
        chosen.setdefault(user.persona, (user, n))

    order = ["moderate", "heavy", "night_shift", "light"]
    picked = sorted(chosen.values(), key=lambda c: order.index(c[0].persona) if c[0].persona in order else 9)
    return [
        {"user_id": u.id, "username": u.username, "persona": u.persona, "visits": n}
        for u, n in picked[:3]
    ]


def try_visit(db: DbSession, models, user_id: int, actions: list[str], settings: set[str]) -> dict:
    user = db.get(User, user_id)
    if user is None:
        raise LookupError(f"no user {user_id}")
    person = Person(db, user, models)
    result = person.check(person.usual_template(), actions, settings)
    result["pages"] = person.usual_pages()
    return result


def random_visit(db: DbSession, models, rng: random.Random | None = None) -> dict:
    """A practice visitor made up on the spot. About one in three misbehaves."""
    rng = rng or random.Random()
    candidates = _people_with_history(db, 12) or _people_with_history(db, 1)
    if not candidates:
        raise LookupError("there are no users with finished visits")
    user, _ = rng.choice(candidates)
    person = Person(db, user, models)
    template = rng.choice(person.ordinary_sessions()[-20:])

    staged: list[str] = []
    if rng.random() < 0.35:
        staged = rng.sample(TRICKS + SETTINGS, rng.choice([1, 1, 2]))
    result = person.check(
        template,
        [s for s in staged if s in TRICKS],
        {s for s in staged if s in SETTINGS},
    )
    result["staged"] = staged
    return result
