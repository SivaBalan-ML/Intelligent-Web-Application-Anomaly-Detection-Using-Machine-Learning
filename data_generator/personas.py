"""
User personas.

The whole project rests on one idea: different users have different normal
behaviour. If every generated user behaved the same way, a single fixed
threshold would be enough and there would be no reason to use machine
learning at all.

So the generator builds four kinds of user:

    light        reads a few pages, downloads almost nothing
    moderate     ordinary office worker
    heavy        analyst / power user, high volume every day
    night_shift  normal volume, but works at night

`night_shift` exists for a specific reason. It is what stops the project
becoming "activity at 3 a.m. is suspicious". For a night-shift user 3 a.m. is
completely normal, and the system has to learn that from their own history.

On top of the persona, every individual user gets their own random jitter, so
two "moderate" users are similar but not identical.
"""

from dataclasses import dataclass, field


@dataclass
class Persona:
    """The behavioural profile of one class of user."""

    name: str
    share: float                    # fraction of the user population

    sessions_per_day: float         # average number of logins per day
    pages_per_session: float        # average pages viewed in a session
    downloads_per_session: float    # average files downloaded in a session
    session_minutes: float          # average session length

    active_hours: tuple[int, int]   # (start hour, end hour) in UTC, 24h clock
    weekend_activity: float         # 0.0 = never works weekends, 1.0 = same as weekday

    failed_login_rate: float = 0.03  # chance a login attempt is mistyped
    n_devices: int = 1               # how many devices this user normally uses

    #: Pages this persona actually uses. Empty list = all common pages.
    preferred_pages: list[str] = field(default_factory=list)


PERSONAS: list[Persona] = [
    Persona(
        name="light",
        share=0.40,
        sessions_per_day=0.7,
        pages_per_session=4,
        downloads_per_session=0.4,
        session_minutes=8,
        active_hours=(9, 17),
        weekend_activity=0.05,
        n_devices=1,
        preferred_pages=["/dashboard", "/documents", "/profile", "/notifications"],
    ),
    Persona(
        name="moderate",
        share=0.35,
        sessions_per_day=1.8,
        pages_per_session=14,
        downloads_per_session=2.0,
        session_minutes=22,
        active_hours=(8, 18),
        weekend_activity=0.12,
        n_devices=2,
        preferred_pages=[],  # uses the whole application
    ),
    Persona(
        name="heavy",
        share=0.18,
        sessions_per_day=3.2,
        pages_per_session=45,
        downloads_per_session=8.0,
        session_minutes=55,
        active_hours=(7, 20),
        weekend_activity=0.35,
        n_devices=2,
        preferred_pages=[],
    ),
    Persona(
        name="night_shift",
        share=0.07,
        sessions_per_day=1.2,
        pages_per_session=18,
        downloads_per_session=2.5,
        session_minutes=30,
        active_hours=(22, 6),   # wraps past midnight
        weekend_activity=0.45,
        n_devices=1,
        preferred_pages=[],
    ),
]


PERSONAS_BY_NAME = {p.name: p for p in PERSONAS}


@dataclass
class UserProfile:
    """
    One individual user's own normal behaviour.

    Built from a persona plus per-user jitter, so users inside the same
    persona are similar but not identical. This is what the ML model will
    later have to learn from each user's history.
    """

    username: str
    persona_name: str

    sessions_per_day: float
    pages_per_session: float
    downloads_per_session: float
    session_minutes: float
    active_hours: tuple[int, int]
    weekend_activity: float
    failed_login_rate: float
    n_devices: int
    preferred_pages: list[str]

    def is_active_hour(self, hour: int) -> bool:
        """True if `hour` falls inside this user's normal working window."""
        start, end = self.active_hours
        if start <= end:
            return start <= hour < end
        # Window wraps past midnight, e.g. 22:00 -> 06:00
        return hour >= start or hour < end


def build_user_profile(rng, username: str, persona: Persona) -> UserProfile:
    """
    Create one user's profile by applying random jitter to a persona.

    Multiplying by a value drawn from `uniform(0.75, 1.25)` means each user
    sits within about +/- 25% of their persona's averages.
    """

    def jitter(value: float, spread: float = 0.25) -> float:
        return float(value * rng.uniform(1 - spread, 1 + spread))

    # Shift the working window by up to an hour in either direction.
    shift = int(rng.integers(-1, 2))
    start, end = persona.active_hours
    active_hours = ((start + shift) % 24, (end + shift) % 24)

    return UserProfile(
        username=username,
        persona_name=persona.name,
        sessions_per_day=max(0.2, jitter(persona.sessions_per_day)),
        pages_per_session=max(1.0, jitter(persona.pages_per_session)),
        downloads_per_session=max(0.0, jitter(persona.downloads_per_session)),
        session_minutes=max(2.0, jitter(persona.session_minutes)),
        active_hours=active_hours,
        weekend_activity=persona.weekend_activity,
        failed_login_rate=persona.failed_login_rate,
        n_devices=persona.n_devices,
        preferred_pages=list(persona.preferred_pages),
    )


def assign_personas(rng, n_users: int) -> list[Persona]:
    """Pick a persona for each of `n_users`, following the declared shares."""
    names = [p.name for p in PERSONAS]
    weights = [p.share for p in PERSONAS]
    total = sum(weights)
    probabilities = [w / total for w in weights]

    chosen = rng.choice(names, size=n_users, p=probabilities)
    return [PERSONAS_BY_NAME[name] for name in chosen]
