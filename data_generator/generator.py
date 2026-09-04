"""
The synthetic activity generator.

Produces a realistic history of users, devices, sessions and activities and
writes it to the database.

How it works
------------
1. Create users, each with a persona and their own jitter (personas.py).
2. Give each user one or more devices.
3. For every day in the period, for every user, decide how many sessions they
   have (Poisson) and when they start (inside that user's working hours).
4. Turn each session into a SessionPlan, then into database rows.
5. Some sessions are replaced by anomaly scenarios (scenarios.py).

Realism notes
-------------
* Gaps between actions are drawn from a log-normal distribution, so a real
  session is bursts of clicking separated by reading pauses - not evenly
  spaced actions. This matters, because "evenly spaced" is itself one of the
  behaviours we later want to detect.
* Page choice uses a simple navigation model: users mostly move to a related
  page rather than jumping randomly around the site.
"""

from datetime import datetime, timedelta, timezone

import numpy as np
from sqlalchemy.orm import Session as DbSession

from app.activity_types import (
    COMMON_PAGES,
    DOWNLOADABLE_FILES,
    ERROR_STATUS_CODES,
    STATUS_FORBIDDEN,
    STATUS_NOT_FOUND,
    STATUS_OK,
    STATUS_UNAUTHORIZED,
    ActivityType,
)
from app.models import ScenarioLabel, User, UserDevice
from app.session_manager import end_session, record_activity, start_session
from data_generator.personas import (
    UserProfile,
    assign_personas,
    build_user_profile,
)
from data_generator.session_plan import SessionPlan

DEVICE_TYPES = ["desktop", "laptop", "mobile", "tablet"]
USER_AGENTS = {
    "desktop": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/121.0",
    "laptop": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_2) Safari/17.2",
    "mobile": "Mozilla/5.0 (Linux; Android 14) Chrome/121.0 Mobile",
    "tablet": "Mozilla/5.0 (iPad; CPU OS 17_2) Safari/17.2",
}


class SyntheticDataGenerator:
    """Creates users and their activity history."""

    def __init__(self, db: DbSession, seed: int = 42):
        self.db = db
        self.rng = np.random.default_rng(seed)
        self.users: list[User] = []
        self.profiles: dict[int, UserProfile] = {}
        self.devices: dict[int, list[UserDevice]] = {}

        # Counters reported at the end of a run.
        self.stats = {
            "users": 0,
            "devices": 0,
            "sessions": 0,
            "activities": 0,
            "anomalous_sessions": 0,
        }

    # ------------------------------------------------------------------
    # Step 1 - users and devices
    # ------------------------------------------------------------------
    def create_users(self, n_users: int, start_date: datetime) -> list[User]:
        """Create `n_users` users with personas, profiles and devices."""
        personas = assign_personas(self.rng, n_users)

        for i, persona in enumerate(personas, start=1):
            username = f"user_{i:03d}"
            user = User(
                username=username,
                email=f"{username}@example-corp.test",
                persona=persona.name,
                is_demo=False,
                created_at=start_date,
            )
            self.db.add(user)
            self.db.flush()

            profile = build_user_profile(self.rng, username, persona)
            self.profiles[user.id] = profile
            self.users.append(user)

            self._create_devices(user, profile, start_date)

        self.stats["users"] = len(self.users)
        return self.users

    def _create_devices(
        self, user: User, profile: UserProfile, start_date: datetime
    ) -> None:
        """Give a user their normal set of devices."""
        device_list: list[UserDevice] = []

        for n in range(profile.n_devices):
            device_type = (
                "desktop" if n == 0 else str(self.rng.choice(DEVICE_TYPES[1:]))
            )
            device = UserDevice(
                user_id=user.id,
                fingerprint=f"fp_{user.id:04d}_{n}",
                device_type=device_type,
                user_agent=USER_AGENTS[device_type],
                first_seen_at=start_date,
                last_seen_at=start_date,
                is_primary=(n == 0),
            )
            self.db.add(device)
            device_list.append(device)

        self.db.flush()
        self.devices[user.id] = device_list
        self.stats["devices"] += len(device_list)

    def add_unknown_device(self, user: User, when: datetime) -> UserDevice:
        """
        Add a device this user has never used before.

        Used by the "new device" and "multiple devices" scenarios. It is
        appended to the user's device list so later sessions can reference it.
        """
        existing = self.devices[user.id]
        device_type = str(self.rng.choice(DEVICE_TYPES))
        device = UserDevice(
            user_id=user.id,
            fingerprint=f"fp_{user.id:04d}_new{len(existing)}",
            device_type=device_type,
            user_agent=USER_AGENTS[device_type],
            first_seen_at=when,
            last_seen_at=when,
            is_primary=False,
        )
        self.db.add(device)
        self.db.flush()
        existing.append(device)
        self.stats["devices"] += 1
        return device

    # ------------------------------------------------------------------
    # Step 2 - deciding when sessions happen
    # ------------------------------------------------------------------
    def sessions_for_day(self, profile: UserProfile, day: datetime) -> int:
        """How many sessions this user has on this day."""
        rate = profile.sessions_per_day

        # Weekends are quieter for most personas.
        if day.weekday() >= 5:
            rate *= profile.weekend_activity

        return int(self.rng.poisson(max(rate, 0.01)))

    def pick_start_time(self, profile: UserProfile, day: datetime) -> datetime:
        """Choose a login time inside this user's normal working window."""
        start_h, end_h = profile.active_hours

        if start_h <= end_h:
            hour = int(self.rng.integers(start_h, max(start_h + 1, end_h)))
            day_offset = 0
        else:
            # Window wraps past midnight, e.g. 22:00 -> 06:00.
            span = (24 - start_h) + end_h
            step = int(self.rng.integers(0, max(span, 1)))
            hour = (start_h + step) % 24
            day_offset = 1 if hour < start_h else 0

        minute = int(self.rng.integers(0, 60))
        second = int(self.rng.integers(0, 60))

        return day.replace(
            hour=hour, minute=minute, second=second, microsecond=0
        ) + timedelta(days=day_offset)

    def build_normal_plan(
        self, profile: UserProfile, start_time: datetime
    ) -> SessionPlan:
        """Describe one ordinary session for this user."""
        n_pages = max(1, int(self.rng.poisson(profile.pages_per_session)))
        n_downloads = int(self.rng.poisson(profile.downloads_per_session))

        # Session length varies around the user's own average.
        duration = float(
            max(1.0, self.rng.normal(profile.session_minutes, profile.session_minutes * 0.3))
        )

        n_failed = 1 if self.rng.random() < profile.failed_login_rate else 0

        return SessionPlan(
            start_time=start_time,
            duration_minutes=duration,
            n_pages=n_pages,
            n_downloads=n_downloads,
            n_failed_logins=n_failed,
            # Most sessions end with a proper logout; some are just abandoned.
            include_logout=bool(self.rng.random() < 0.8),
        )

    # ------------------------------------------------------------------
    # Step 3 - turning a plan into database rows
    # ------------------------------------------------------------------
    def materialise(self, user: User, plan: SessionPlan) -> int:
        """
        Write one SessionPlan to the database as a session plus its
        activities. Returns the session id.

        Normal and anomalous sessions both come through here, so they are
        built by identical code.
        """
        profile = self.profiles[user.id]
        devices = self.devices[user.id]

        index = plan.device_index if plan.device_index is not None else 0
        device = devices[min(index, len(devices) - 1)]

        session = start_session(
            self.db, user, plan.start_time, device=device, source="generator"
        )

        clock = plan.start_time

        # --- failed logins before the successful one ---
        for _ in range(plan.n_failed_logins):
            record_activity(
                self.db,
                session,
                ActivityType.LOGIN_FAILED,
                clock,
                status_code=STATUS_UNAUTHORIZED,
                device=device,
            )
            clock += timedelta(seconds=float(self.rng.uniform(2, 15)))

        # --- successful login ---
        record_activity(
            self.db, session, ActivityType.LOGIN_SUCCESS, clock, device=device
        )

        # --- the body of the session ---
        n_actions = plan.n_pages + plan.n_downloads
        gaps = self._make_gaps(n_actions, plan)

        # Interleave page views and downloads randomly.
        action_kinds = ["page"] * plan.n_pages + ["download"] * plan.n_downloads
        self.rng.shuffle(action_kinds)

        page_sequence = self._make_page_sequence(profile, plan)
        page_cursor = 0
        current_device = device

        for i, kind in enumerate(action_kinds):
            clock += timedelta(seconds=float(gaps[i]))

            # Some scenarios switch device part-way through the session.
            if plan.switch_to_device_indices and i > 0 and i % 5 == 0:
                idx = plan.switch_to_device_indices[
                    (i // 5 - 1) % len(plan.switch_to_device_indices)
                ]
                if idx < len(devices):
                    current_device = devices[idx]
                    record_activity(
                        self.db,
                        session,
                        ActivityType.DEVICE_CHANGE,
                        clock,
                        device=current_device,
                        extra={"fingerprint": current_device.fingerprint},
                    )

            if kind == "page":
                page = page_sequence[page_cursor % len(page_sequence)]
                page_cursor += 1

                status = STATUS_OK
                if self.rng.random() < plan.error_rate:
                    status = int(
                        self.rng.choice([STATUS_FORBIDDEN, STATUS_NOT_FOUND])
                    )

                record_activity(
                    self.db,
                    session,
                    ActivityType.PAGE_VIEW,
                    clock,
                    page_path=page,
                    status_code=status,
                    device=current_device,
                )
            else:
                filename, size = self._pick_file(plan)
                record_activity(
                    self.db,
                    session,
                    ActivityType.DOWNLOAD,
                    clock,
                    resource_name=filename,
                    bytes_transferred=size,
                    device=current_device,
                )

        # --- close the session ---
        end_time = max(
            clock, plan.start_time + timedelta(minutes=plan.duration_minutes)
        )

        if plan.include_logout:
            end_time += timedelta(seconds=float(self.rng.uniform(1, 20)))
            record_activity(
                self.db, session, ActivityType.LOGOUT, end_time, device=current_device
            )
            end_session(self.db, session, end_time, reason="logout")
        else:
            end_session(self.db, session, end_time, reason="idle_timeout")

        device.last_seen_at = end_time

        # --- record the answer key if this was a scenario ---
        if plan.is_anomalous:
            self.db.add(
                ScenarioLabel(
                    session_id=session.id,
                    is_anomaly=True,
                    scenario_code=plan.scenario_code,
                    scenario_name=plan.scenario_name,
                    note=plan.scenario_note,
                )
            )
            self.stats["anomalous_sessions"] += 1

        self.stats["sessions"] += 1
        self.stats["activities"] += session.activity_count

        return session.id

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _make_gaps(self, n_actions: int, plan: SessionPlan) -> np.ndarray:
        """
        Seconds between consecutive actions.

        Humans are irregular - short bursts of clicks, then a pause to read.
        A log-normal distribution reproduces that shape well. A script, by
        contrast, fires at an almost constant rate, which is what
        `machine_like_timing` produces.
        """
        if n_actions <= 0:
            return np.array([])

        total_seconds = max(plan.duration_minutes * 60.0, float(n_actions))
        mean_gap = total_seconds / n_actions

        if plan.machine_like_timing:
            # Very small variation around the mean - the signature of a script.
            gaps = self.rng.normal(mean_gap, mean_gap * 0.02, n_actions)
            return np.clip(gaps, 0.05, None)

        # sigma=0.9 gives realistic bursty behaviour.
        sigma = 0.9
        mu = np.log(max(mean_gap, 0.1)) - (sigma**2) / 2  # keeps the mean at mean_gap
        gaps = self.rng.lognormal(mu, sigma, n_actions)
        return np.clip(gaps, 0.2, None)

    def _make_page_sequence(
        self, profile: UserProfile, plan: SessionPlan
    ) -> list[str]:
        """
        Choose which pages get visited, in order.

        If the scenario forced a specific list, use it. Otherwise walk the
        user's usual pages, mostly moving to a nearby page rather than
        jumping randomly - which is roughly how people browse.
        """
        if plan.forced_pages:
            return plan.forced_pages

        pool = profile.preferred_pages or COMMON_PAGES
        if not pool:
            pool = COMMON_PAGES

        sequence: list[str] = []
        cursor = int(self.rng.integers(0, len(pool)))

        for _ in range(max(plan.n_pages, 1)):
            sequence.append(pool[cursor])
            if self.rng.random() < 0.65:
                # Move to a neighbouring page.
                cursor = (cursor + int(self.rng.integers(-1, 2))) % len(pool)
            else:
                # Occasionally jump somewhere else entirely.
                cursor = int(self.rng.integers(0, len(pool)))

        return sequence

    def _pick_file(self, plan: SessionPlan) -> tuple[str, int]:
        """Choose a file to download."""
        if plan.prefer_large_files:
            # The two largest files in the catalogue.
            candidates = sorted(DOWNLOADABLE_FILES, key=lambda f: -f[1])[:3]
        else:
            # Ordinary files - exclude the very large ones.
            candidates = [f for f in DOWNLOADABLE_FILES if f[1] < 10_000_000]

        idx = int(self.rng.integers(0, len(candidates)))
        filename, typical_size = candidates[idx]

        # Real file sizes vary a little between downloads.
        size = int(typical_size * float(self.rng.uniform(0.9, 1.1)))
        return filename, size

    # ------------------------------------------------------------------
    # Step 4 - the main loop
    # ------------------------------------------------------------------
    def generate_normal_history(
        self, start_date: datetime, n_days: int
    ) -> None:
        """Generate ordinary day-to-day activity for every user."""
        for day_offset in range(n_days):
            day = start_date + timedelta(days=day_offset)

            for user in self.users:
                profile = self.profiles[user.id]
                n_sessions = self.sessions_for_day(profile, day)

                for _ in range(n_sessions):
                    start_time = self.pick_start_time(profile, day)
                    plan = self.build_normal_plan(profile, start_time)
                    self.materialise(user, plan)

            # Commit once per day to keep memory usage flat.
            self.db.commit()


def utc_day(dt: datetime) -> datetime:
    """Midnight UTC on the day of `dt`."""
    return dt.replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=timezone.utc)
