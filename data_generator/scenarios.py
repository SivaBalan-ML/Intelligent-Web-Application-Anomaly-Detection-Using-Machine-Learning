"""
The 25 approved behavioural anomaly scenarios.

IMPORTANT - these are DATA GENERATION scenarios, not detection code.

Phase 1 only creates the data. Nothing here decides whether something is an
anomaly; it just makes a user behave unusually and records in the answer key
(scenario_labels) what was done. Phase 3 will train Isolation Forest on this
data and we will then measure how many of these it can find.

Design rule
-----------
A scenario may only describe BEHAVIOUR - "download 47 files at 3 a.m. from a
new device". It must never set a number that the model will later calculate
for itself. That is why every scenario here returns SessionPlan objects and
nothing else: this module has no idea what features the model will use.

Each scenario has the same shape:

    def s01_...(gen, user, profile, base_time) -> list[SessionPlan]

Returning a list means a scenario can produce several sessions when the
unusual behaviour is spread across more than one login.
"""

from datetime import timedelta

from app.activity_types import COMMON_PAGES, PAGES, RESTRICTED_PAGES
from data_generator.session_plan import SessionPlan

# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------


def _base_plan(gen, profile, start_time) -> SessionPlan:
    """An ordinary session for this user, which a scenario then modifies."""
    return gen.build_normal_plan(profile, start_time)


def _shift_to_hour(when, hour: int):
    """Move a timestamp to a specific hour of the same day."""
    return when.replace(hour=hour % 24, minute=int(when.minute), second=0, microsecond=0)


# ---------------------------------------------------------------------------
# Volume family
# ---------------------------------------------------------------------------


def s01_activity_volume_spike(gen, user, profile, base_time):
    """Far more page views than this user normally makes."""
    plan = _base_plan(gen, profile, base_time)
    plan.n_pages = max(40, int(profile.pages_per_session * gen.rng.uniform(7, 11)))
    plan.duration_minutes = profile.session_minutes * 1.6
    return [plan.mark("S01", "Activity Volume Spike",
                      f"{plan.n_pages} page views vs usual ~{profile.pages_per_session:.0f}")]


def s02_excessive_downloads(gen, user, profile, base_time):
    """A burst of file downloads far beyond this user's normal."""
    plan = _base_plan(gen, profile, base_time)
    plan.n_downloads = max(30, int(profile.downloads_per_session * gen.rng.uniform(12, 20)))
    plan.duration_minutes = profile.session_minutes * 2.0
    return [plan.mark("S02", "Excessive Downloads",
                      f"{plan.n_downloads} downloads vs usual ~{profile.downloads_per_session:.1f}")]


def s03_excessive_unique_pages(gen, user, profile, base_time):
    """Visits a much wider variety of pages than usual - crawler-like breadth."""
    plan = _base_plan(gen, profile, base_time)
    # Walk the whole site repeatedly, so almost every view is a different page.
    sequence = []
    while len(sequence) < 120:
        sequence.extend(PAGES)
    plan.forced_pages = sequence[:120]
    plan.n_pages = 120
    plan.n_downloads = 0
    plan.duration_minutes = max(profile.session_minutes, 25)
    return [plan.mark("S03", "Excessive Unique Pages",
                      "120 page views covering the entire site")]


def s04_repeated_same_page(gen, user, profile, base_time):
    """Refreshes the same page over and over."""
    plan = _base_plan(gen, profile, base_time)
    page = str(gen.rng.choice(COMMON_PAGES))
    plan.n_pages = 90
    plan.forced_pages = [page] * 90
    plan.n_downloads = 0
    plan.duration_minutes = 12.0
    return [plan.mark("S04", "Repeated Same-Page Activity",
                      f"90 repeated views of {page}")]


def s05_unusual_data_volume(gen, user, profile, base_time):
    """Normal number of downloads, but enormous files."""
    plan = _base_plan(gen, profile, base_time)
    plan.n_downloads = max(3, int(profile.downloads_per_session))
    plan.prefer_large_files = True
    return [plan.mark("S05", "Unusual Data Volume",
                      f"{plan.n_downloads} downloads of very large files")]


# ---------------------------------------------------------------------------
# Rate family
# ---------------------------------------------------------------------------


def s06_rapid_activity_burst(gen, user, profile, base_time):
    """A very large number of actions crammed into a few minutes."""
    plan = _base_plan(gen, profile, base_time)
    plan.n_pages = 150
    plan.n_downloads = 10
    plan.duration_minutes = 4.0
    return [plan.mark("S06", "Rapid Activity Burst",
                      "160 actions in 4 minutes")]


def s07_machine_like_timing(gen, user, profile, base_time):
    """
    Actions at an almost constant interval.

    A human clicks in bursts and then pauses to read. A script does not.
    The total volume here is unremarkable - only the regularity is odd.
    """
    plan = _base_plan(gen, profile, base_time)
    plan.n_pages = 60
    plan.n_downloads = 5
    plan.duration_minutes = 15.0
    plan.machine_like_timing = True
    return [plan.mark("S07", "Machine-Like Regular Timing",
                      "65 actions at near-constant ~14s intervals")]


# ---------------------------------------------------------------------------
# Duration and authentication
# ---------------------------------------------------------------------------


def s08_unusually_long_session(gen, user, profile, base_time):
    """Stays logged in far longer than normal, at ordinary activity levels."""
    plan = _base_plan(gen, profile, base_time)
    plan.duration_minutes = profile.session_minutes * gen.rng.uniform(8, 12)
    plan.n_pages = int(profile.pages_per_session * 1.4)
    plan.include_logout = False  # ends by idle timeout
    return [plan.mark("S08", "Unusually Long Session",
                      f"{plan.duration_minutes:.0f} min vs usual ~{profile.session_minutes:.0f} min")]


def s09_excessive_failed_logins(gen, user, profile, base_time):
    """Many wrong-password attempts before finally getting in."""
    plan = _base_plan(gen, profile, base_time)
    plan.n_failed_logins = int(gen.rng.integers(18, 40))
    plan.n_pages = max(2, int(profile.pages_per_session * 0.3))
    return [plan.mark("S09", "Excessive Failed Logins",
                      f"{plan.n_failed_logins} failed attempts before success")]


def s10_repeated_login_logout(gen, user, profile, base_time):
    """
    Logs in and straight back out, several times in a row.

    Different from 'too many sessions' (S11) because every session here is
    almost empty - it is a churn pattern, not heavy use.
    """
    plans = []
    clock = base_time
    n = int(gen.rng.integers(6, 10))
    for _ in range(n):
        plan = SessionPlan(
            start_time=clock,
            duration_minutes=float(gen.rng.uniform(0.4, 2.0)),
            n_pages=int(gen.rng.integers(0, 2)),
            n_downloads=0,
            include_logout=True,
        )
        plans.append(plan)
        clock += timedelta(minutes=float(gen.rng.uniform(3, 8)))

    plans[0].mark("S10", "Repeated Login-Logout",
                  f"{n} sessions under 2 minutes each, within ~1 hour")
    for p in plans[1:]:
        p.mark("S10", "Repeated Login-Logout", "part of the same login-logout burst")
    return plans


def s11_too_many_sessions(gen, user, profile, base_time):
    """Many normal-length sessions in a single day."""
    plans = []
    clock = _shift_to_hour(base_time, profile.active_hours[0])
    n = int(gen.rng.integers(9, 14))
    for _ in range(n):
        plan = _base_plan(gen, profile, clock)
        plans.append(plan)
        clock += timedelta(minutes=float(gen.rng.uniform(25, 50)))

    plans[0].mark("S11", "Too Many Sessions",
                  f"{n} sessions in one day vs usual ~{profile.sessions_per_day:.1f}")
    for p in plans[1:]:
        p.mark("S11", "Too Many Sessions", "part of the same day's session burst")
    return plans


def s12_overlapping_sessions(gen, user, profile, base_time):
    """
    The same account active from two devices at the same time.

    The second session starts while the first is still running.
    """
    gen.add_unknown_device(user, base_time)
    n_devices = len(gen.devices[user.id])

    first = _base_plan(gen, profile, base_time)
    first.duration_minutes = 45.0
    first.device_index = 0

    second = _base_plan(gen, profile, base_time + timedelta(minutes=12))
    second.duration_minutes = 30.0
    second.device_index = n_devices - 1  # the brand-new device

    first.mark("S12", "Overlapping Sessions",
               "two sessions active at once from different devices")
    second.mark("S12", "Overlapping Sessions",
                "concurrent second session from a new device")
    return [first, second]


def s13_activity_after_long_inactivity(gen, user, profile, base_time):
    """A dormant account wakes up and immediately does a lot."""
    plan = _base_plan(gen, profile, base_time)
    plan.n_pages = int(profile.pages_per_session * 4)
    plan.n_downloads = max(12, int(profile.downloads_per_session * 6))
    plan.duration_minutes = profile.session_minutes * 2.5
    return [plan.mark("S13", "Sudden Activity After Long Inactivity",
                      "large burst after a long dormant period")]


# ---------------------------------------------------------------------------
# Temporal family
# ---------------------------------------------------------------------------


def s14_unusual_login_time(gen, user, profile, base_time):
    """
    Logs in at an hour this particular user never uses.

    Note this is relative to the user: 03:00 is chosen for a day-shift user,
    but for a night_shift user the odd hour is the middle of the afternoon.
    """
    if profile.is_active_hour(3):
        odd_hour = 14  # night-shift user active in the afternoon
    else:
        odd_hour = 3   # day user active in the small hours

    plan = _base_plan(gen, profile, _shift_to_hour(base_time, odd_hour))
    return [plan.mark("S14", "Unusual Login Time",
                      f"login at {odd_hour:02d}:00, outside this user's normal hours")]


def s15_unexpected_weekend_activity(gen, user, profile, base_time):
    """Heavy activity on a weekend for a user who rarely works weekends."""
    # Move base_time forward to the next Saturday.
    days_ahead = (5 - base_time.weekday()) % 7
    saturday = base_time + timedelta(days=days_ahead)

    plan = _base_plan(gen, profile, _shift_to_hour(saturday, profile.active_hours[0]))
    plan.n_pages = int(profile.pages_per_session * 2.5)
    plan.n_downloads = int(profile.downloads_per_session * 3) + 3
    return [plan.mark("S15", "Unexpected Weekend Activity",
                      "high-volume Saturday session for a weekday-only user")]


def s16_sudden_schedule_change(gen, user, profile, base_time):
    """
    The user's whole working pattern shifts.

    Spread over several consecutive days, because a single odd-hour login is
    S14 - this scenario is about a sustained change.
    """
    plans = []
    shift = 9  # hours later than usual
    for day in range(5):
        when = base_time + timedelta(days=day)
        new_hour = (profile.active_hours[0] + shift) % 24
        plan = _base_plan(gen, profile, _shift_to_hour(when, new_hour))
        plans.append(plan)

    plans[0].mark("S16", "Sudden Change in Working Hours",
                  f"working window moved {shift}h later for 5 consecutive days")
    for p in plans[1:]:
        p.mark("S16", "Sudden Change in Working Hours", "continued shifted schedule")
    return plans


# ---------------------------------------------------------------------------
# Device family
# ---------------------------------------------------------------------------


def s17_new_device(gen, user, profile, base_time):
    """Account appears on a device it has never been seen on."""
    gen.add_unknown_device(user, base_time)
    plan = _base_plan(gen, profile, base_time)
    plan.device_index = len(gen.devices[user.id]) - 1
    return [plan.mark("S17", "New Device Usage",
                      "session from a device never used by this account before")]


def s18_multiple_devices(gen, user, profile, base_time):
    """The account hops between several devices inside one session."""
    for _ in range(3):
        gen.add_unknown_device(user, base_time)

    total = len(gen.devices[user.id])
    plan = _base_plan(gen, profile, base_time)
    plan.n_pages = max(25, plan.n_pages)
    plan.device_index = 0
    plan.switch_to_device_indices = list(range(total - 3, total))
    return [plan.mark("S18", "Multiple Device Usage",
                      "activity from 4 different devices within one session")]


# ---------------------------------------------------------------------------
# Ratio family
# ---------------------------------------------------------------------------


def s19_download_to_browse_ratio(gen, user, profile, base_time):
    """
    Downloads without browsing.

    The number of downloads on its own is not extreme - what is odd is that
    the user went straight to the files without looking at any pages first.
    """
    plan = _base_plan(gen, profile, base_time)
    plan.n_pages = 2
    plan.n_downloads = max(10, int(profile.downloads_per_session * 4))
    plan.duration_minutes = 6.0
    return [plan.mark("S19", "Download-to-Browse Ratio Anomaly",
                      f"{plan.n_downloads} downloads after only 2 page views")]


def s20_access_failure_spike(gen, user, profile, base_time):
    """A large share of requests come back 403 or 404."""
    plan = _base_plan(gen, profile, base_time)
    plan.n_pages = 45
    plan.error_rate = 0.55
    plan.n_downloads = 0
    return [plan.mark("S20", "Access Failure Rate Spike",
                      "~55% of page requests returned 403/404")]


# ---------------------------------------------------------------------------
# Novelty family
# ---------------------------------------------------------------------------


def s21_first_time_section(gen, user, profile, base_time):
    """The user opens parts of the application they have never touched."""
    unseen = [p for p in PAGES if p not in (profile.preferred_pages or PAGES)]
    if not unseen:
        unseen = RESTRICTED_PAGES

    sequence = []
    while len(sequence) < 15:
        sequence.extend(unseen)

    plan = _base_plan(gen, profile, base_time)
    plan.forced_pages = sequence[:15]
    plan.n_pages = 15
    return [plan.mark("S21", "First-Time Section Access",
                      "15 views of sections this user has never opened")]


def s22_rare_navigation_path(gen, user, profile, base_time):
    """
    An unusual route through the site.

    A normal user reaches the export page by going dashboard -> documents ->
    reports. Here the user lands straight on the admin export page and works
    backwards, which is a rare ordering even though every individual page is
    a legitimate one.
    """
    plan = _base_plan(gen, profile, base_time)
    plan.forced_pages = [
        "/admin/exports",
        "/admin",
        "/documents/finance",
        "/admin/exports",
        "/reports/annual",
        "/admin/exports",
        "/documents/hr",
        "/admin",
    ]
    plan.n_pages = len(plan.forced_pages)
    plan.n_downloads = 2
    return [plan.mark("S22", "Rare Navigation Path",
                      "entered directly at /admin/exports and moved backwards")]


# ---------------------------------------------------------------------------
# Composite family - the two that matter most
# ---------------------------------------------------------------------------


def s23_multi_behaviour_deviation(gen, user, profile, base_time):
    """
    Four behaviours all moderately unusual at once (roughly 2.5x normal).

    Each one on its own might just about pass as a busy day. Together they
    are clearly odd.
    """
    plan = _base_plan(gen, profile, base_time)
    plan.n_pages = int(profile.pages_per_session * 2.5)
    plan.n_downloads = int(profile.downloads_per_session * 2.5) + 2
    plan.duration_minutes = profile.session_minutes * 2.5
    plan.start_time = _shift_to_hour(base_time, (profile.active_hours[1] + 2) % 24)
    return [plan.mark("S23", "Multi-Behaviour Deviation",
                      "pages, downloads, duration and hour all ~2.5x/off normal")]


def s24_low_and_slow(gen, user, profile, base_time):
    """
    THE most important scenario in the project.

    Six behaviours each only slightly unusual - about 1.4x normal. No single
    number would trip any sensible threshold. Only looking at all of them
    together reveals that the combination is rare.

    This is the case a simple if/else rule cannot catch and a multivariate
    model can, which is the core justification for using ML here.
    """
    gen.add_unknown_device(user, base_time)

    plan = _base_plan(gen, profile, base_time)
    plan.n_pages = int(profile.pages_per_session * 1.4) + 1
    plan.n_downloads = int(profile.downloads_per_session * 1.4) + 1
    plan.duration_minutes = profile.session_minutes * 1.45
    plan.error_rate = 0.08
    plan.start_time = _shift_to_hour(base_time, (profile.active_hours[0] - 2) % 24)
    plan.device_index = len(gen.devices[user.id]) - 1  # slightly unfamiliar device
    return [plan.mark("S24", "Low-and-Slow Composite",
                      "six behaviours each only ~1.4x normal; none individually alarming")]


# ---------------------------------------------------------------------------
# Cold start
# ---------------------------------------------------------------------------


def s25_cold_start_deviation(gen, user, profile, base_time):
    """
    A brand-new account that immediately behaves like a heavy user.

    There is no personal history to compare against, so this session can only
    be judged against the population. It exists to exercise that code path.
    """
    plan = _base_plan(gen, profile, base_time)
    plan.n_pages = 85
    plan.n_downloads = 22
    plan.duration_minutes = 70.0
    return [plan.mark("S25", "Cold-Start Population Deviation",
                      "new account with no history behaving like a heavy user")]


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

#: code -> (human name, function)
SCENARIOS = {
    "S01": ("Activity Volume Spike", s01_activity_volume_spike),
    "S02": ("Excessive Downloads", s02_excessive_downloads),
    "S03": ("Excessive Unique Pages", s03_excessive_unique_pages),
    "S04": ("Repeated Same-Page Activity", s04_repeated_same_page),
    "S05": ("Unusual Data Volume", s05_unusual_data_volume),
    "S06": ("Rapid Activity Burst", s06_rapid_activity_burst),
    "S07": ("Machine-Like Regular Timing", s07_machine_like_timing),
    "S08": ("Unusually Long Session", s08_unusually_long_session),
    "S09": ("Excessive Failed Logins", s09_excessive_failed_logins),
    "S10": ("Repeated Login-Logout", s10_repeated_login_logout),
    "S11": ("Too Many Sessions", s11_too_many_sessions),
    "S12": ("Overlapping Sessions", s12_overlapping_sessions),
    "S13": ("Sudden Activity After Long Inactivity", s13_activity_after_long_inactivity),
    "S14": ("Unusual Login Time", s14_unusual_login_time),
    "S15": ("Unexpected Weekend Activity", s15_unexpected_weekend_activity),
    "S16": ("Sudden Change in Working Hours", s16_sudden_schedule_change),
    "S17": ("New Device Usage", s17_new_device),
    "S18": ("Multiple Device Usage", s18_multiple_devices),
    "S19": ("Download-to-Browse Ratio Anomaly", s19_download_to_browse_ratio),
    "S20": ("Access Failure Rate Spike", s20_access_failure_spike),
    "S21": ("First-Time Section Access", s21_first_time_section),
    "S22": ("Rare Navigation Path", s22_rare_navigation_path),
    "S23": ("Multi-Behaviour Deviation", s23_multi_behaviour_deviation),
    "S24": ("Low-and-Slow Composite", s24_low_and_slow),
    "S25": ("Cold-Start Population Deviation", s25_cold_start_deviation),
}

#: Scenarios that need a brand-new user with no history.
COLD_START_SCENARIOS = {"S25"}

ALL_SCENARIO_CODES = sorted(SCENARIOS.keys())
