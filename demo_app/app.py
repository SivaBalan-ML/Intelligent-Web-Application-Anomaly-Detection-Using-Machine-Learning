"""
The demo web application - the site being monitored.

This is a small, ordinary document portal. It is deliberately NOT part of the
anomaly detection system; it is the thing the anomaly detection system
watches. Every action a visitor takes is written to the same `activities`
table the synthetic generator writes to, using the same session rules, so
data from a real browser click is indistinguishable in shape from generated
data.

Run it with:

    python -m demo_app.app

then open http://localhost:5001
"""

from datetime import datetime, timezone

from flask import (
    Flask,
    redirect,
    render_template,
    request,
    session as flask_session,
    url_for,
)
from sqlalchemy import select

from app.activity_types import (
    COMMON_PAGES,
    DOWNLOADABLE_FILES,
    STATUS_UNAUTHORIZED,
    ActivityType,
)
from app.config import DEMO_APP_PORT, DEMO_APP_SECRET
from app.database import create_all_tables, session_scope
from app.models import User, UserDevice
from app.session_manager import (
    close_idle_sessions,
    end_session,
    get_open_session,
    record_activity,
    start_session,
)

flask_app = Flask(__name__)
flask_app.secret_key = DEMO_APP_SECRET

# Any password works except this one, which is used to demonstrate a
# failed login. This is a demo app - it has no real authentication, and
# that is a deliberate Phase 1 decision, not an oversight.
WRONG_PASSWORD = "wrongpassword"

DEMO_USERNAMES = ["demo_alice", "demo_bob", "demo_carol"]


# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------
def ensure_demo_users() -> None:
    """Create the three demo accounts if they do not exist yet."""
    create_all_tables()

    with session_scope() as db:
        for name in DEMO_USERNAMES:
            existing = db.execute(
                select(User).where(User.username == name)
            ).scalar_one_or_none()
            if existing:
                continue

            user = User(
                username=name,
                email=f"{name}@example-corp.test",
                persona="moderate",
                is_demo=True,
            )
            db.add(user)
            db.flush()

            db.add(
                UserDevice(
                    user_id=user.id,
                    fingerprint=f"fp_demo_{user.id}",
                    device_type="desktop",
                    user_agent="demo-browser",
                    is_primary=True,
                )
            )


def _device_for(db, user: User) -> UserDevice:
    """
    Return the device this browser is using, creating it if new.

    The fingerprint is a hash of the browser's User-Agent header. It is a
    simplification - a real system would use a proper fingerprinting library -
    but it is enough to demonstrate 'this account appeared on a new device'.
    """
    user_agent = request.headers.get("User-Agent", "unknown")
    fingerprint = f"fp_ua_{abs(hash(user_agent)) % 100000:05d}"

    device = db.execute(
        select(UserDevice).where(
            UserDevice.user_id == user.id, UserDevice.fingerprint == fingerprint
        )
    ).scalar_one_or_none()

    if device is None:
        device = UserDevice(
            user_id=user.id,
            fingerprint=fingerprint,
            device_type="desktop",
            user_agent=user_agent[:256],
            is_primary=False,
        )
        db.add(device)
        db.flush()

    device.last_seen_at = datetime.now(timezone.utc)
    return device


def _log(activity_type: ActivityType, **kwargs) -> None:
    """Record one activity against the visitor's open session."""
    user_id = flask_session.get("user_id")
    if user_id is None:
        return

    with session_scope() as db:
        user = db.get(User, user_id)
        if user is None:
            return

        open_session = get_open_session(db, user.id)
        if open_session is None:
            return

        record_activity(
            db,
            open_session,
            activity_type,
            datetime.now(timezone.utc),
            device=_device_for(db, user),
            **kwargs,
        )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@flask_app.route("/")
def index():
    if "user_id" not in flask_session:
        return redirect(url_for("login"))
    return redirect(url_for("page", path="dashboard"))


@flask_app.route("/login", methods=["GET", "POST"])
def login():
    error = None

    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""

        with session_scope() as db:
            user = db.execute(
                select(User).where(User.username == username)
            ).scalar_one_or_none()

            if user is None:
                error = "Unknown user. Try demo_alice, demo_bob or demo_carol."
            elif password == WRONG_PASSWORD:
                # Failed logins still need recording - they are one of the
                # behaviours the system watches. They are attached to a
                # session so the schema stays consistent.
                device = _device_for(db, user)
                open_session = get_open_session(db, user.id)
                if open_session is None:
                    open_session = start_session(
                        db,
                        user,
                        datetime.now(timezone.utc),
                        device=device,
                        source="demo_app",
                    )
                record_activity(
                    db,
                    open_session,
                    ActivityType.LOGIN_FAILED,
                    datetime.now(timezone.utc),
                    status_code=STATUS_UNAUTHORIZED,
                    device=device,
                )
                error = "Incorrect password."
            else:
                device = _device_for(db, user)
                now = datetime.now(timezone.utc)

                open_session = get_open_session(db, user.id)
                if open_session is None:
                    open_session = start_session(
                        db, user, now, device=device, source="demo_app"
                    )

                record_activity(
                    db,
                    open_session,
                    ActivityType.LOGIN_SUCCESS,
                    now,
                    device=device,
                )

                flask_session["user_id"] = user.id
                flask_session["username"] = user.username
                return redirect(url_for("page", path="dashboard"))

    return render_template("login.html", error=error, demo_users=DEMO_USERNAMES)


@flask_app.route("/logout")
def logout():
    user_id = flask_session.get("user_id")

    if user_id is not None:
        with session_scope() as db:
            user = db.get(User, user_id)
            open_session = get_open_session(db, user_id) if user else None
            if user and open_session:
                now = datetime.now(timezone.utc)
                record_activity(
                    db,
                    open_session,
                    ActivityType.LOGOUT,
                    now,
                    device=_device_for(db, user),
                )
                end_session(db, open_session, now, reason="logout")

    flask_session.clear()
    return redirect(url_for("login"))


@flask_app.route("/page/<path:path>")
def page(path):
    """A generic page view. Every page in the site goes through here."""
    if "user_id" not in flask_session:
        return redirect(url_for("login"))

    page_path = "/" + path
    _log(ActivityType.PAGE_VIEW, page_path=page_path)

    return render_template(
        "page.html",
        username=flask_session.get("username"),
        page_path=page_path,
        pages=COMMON_PAGES,
        files=DOWNLOADABLE_FILES,
    )


@flask_app.route("/download/<filename>")
def download(filename):
    """Pretend to download a file, and record it."""
    if "user_id" not in flask_session:
        return redirect(url_for("login"))

    size = next((s for f, s in DOWNLOADABLE_FILES if f == filename), 100_000)
    _log(ActivityType.DOWNLOAD, resource_name=filename, bytes_transferred=size)

    return render_template(
        "downloaded.html",
        username=flask_session.get("username"),
        filename=filename,
        size=size,
    )


@flask_app.route("/health")
def health():
    """Simple check that the app is up and the database is reachable."""
    with session_scope() as db:
        closed = close_idle_sessions(db, datetime.now(timezone.utc))
    return {"status": "ok", "idle_sessions_closed": closed}


def main() -> None:
    ensure_demo_users()
    print("=" * 58)
    print("  Demo web application")
    print(f"  http://localhost:{DEMO_APP_PORT}")
    print(f"  Demo accounts: {', '.join(DEMO_USERNAMES)}")
    print("  Any password works. Type 'wrongpassword' to record a failed login.")
    print("=" * 58)
    flask_app.run(host="127.0.0.1", port=DEMO_APP_PORT, debug=False)


if __name__ == "__main__":
    main()
