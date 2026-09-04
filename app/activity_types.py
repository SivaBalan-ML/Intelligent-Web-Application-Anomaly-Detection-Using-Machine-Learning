"""
What an "activity" is in this project.

An ACTIVITY is one recorded thing a user did in the web application at one
point in time. It is the smallest unit of data we store. Everything else in
the project is built on top of activities:

    activity  ->  session  ->  user behaviour baseline  ->  anomaly score

A session is one continuous period of website usage (login until logout, or
until 30 minutes pass with no activity). Activities belong to a session, and
sessions belong to a user.
"""

import enum


class ActivityType(str, enum.Enum):
    """
    The six kinds of activity the system records.

    Inheriting from `str` means the value is stored in PostgreSQL as readable
    text ("PAGE_VIEW") rather than an opaque number, which makes the database
    easy to inspect by hand during a demo.
    """

    LOGIN_SUCCESS = "LOGIN_SUCCESS"   # user signed in successfully
    LOGIN_FAILED = "LOGIN_FAILED"     # wrong password / rejected sign-in
    LOGOUT = "LOGOUT"                 # user signed out explicitly
    PAGE_VIEW = "PAGE_VIEW"           # user opened a page
    DOWNLOAD = "DOWNLOAD"             # user downloaded a file
    DEVICE_CHANGE = "DEVICE_CHANGE"   # activity seen from a different device


#: Activity types that count as "the user did something in the application".
#: Used when measuring how busy a session was.
CONTENT_ACTIVITY_TYPES = {ActivityType.PAGE_VIEW, ActivityType.DOWNLOAD}


# ---------------------------------------------------------------------------
# The page vocabulary of the monitored application
# ---------------------------------------------------------------------------
# Keeping the set of pages small and fixed is a deliberate simplification.
# It lets us later measure things like "how many pages did this user visit
# that they had never visited before" without needing a huge page dictionary.

PAGES = [
    "/dashboard",
    "/documents",
    "/documents/finance",
    "/documents/hr",
    "/documents/engineering",
    "/reports",
    "/reports/monthly",
    "/reports/annual",
    "/profile",
    "/settings",
    "/search",
    "/notifications",
    "/admin",            # rarely visited by normal users
    "/admin/exports",    # rarely visited by normal users
]

#: Pages a normal, non-administrative user almost never opens.
RESTRICTED_PAGES = ["/admin", "/admin/exports"]

#: Pages that normal users move between most of the time.
COMMON_PAGES = [p for p in PAGES if p not in RESTRICTED_PAGES]


# ---------------------------------------------------------------------------
# Downloadable files
# ---------------------------------------------------------------------------
# (filename, typical size in bytes). Sizes matter because "3 downloads" of
# 20 KB each is very different behaviour from "3 downloads" of 500 MB each.

DOWNLOADABLE_FILES = [
    ("employee-handbook.pdf", 420_000),
    ("q1-report.pdf", 1_200_000),
    ("q2-report.pdf", 1_250_000),
    ("q3-report.pdf", 1_180_000),
    ("annual-summary.xlsx", 2_400_000),
    ("payroll-register.xlsx", 3_100_000),
    ("customer-list.csv", 850_000),
    ("architecture-notes.docx", 310_000),
    ("meeting-minutes.docx", 95_000),
    ("budget-forecast.xlsx", 1_700_000),
    ("training-video.mp4", 88_000_000),
    ("database-backup.zip", 240_000_000),
]


# ---------------------------------------------------------------------------
# HTTP status codes we record
# ---------------------------------------------------------------------------
STATUS_OK = 200
STATUS_FORBIDDEN = 403      # user tried to open something they may not open
STATUS_NOT_FOUND = 404      # user requested a page that does not exist
STATUS_UNAUTHORIZED = 401   # failed login

#: Status codes that represent a failed request.
ERROR_STATUS_CODES = {STATUS_UNAUTHORIZED, STATUS_FORBIDDEN, STATUS_NOT_FOUND}
