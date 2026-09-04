"""
Validation 4 - the Flask demo application really records activity.

These tests drive the demo site the way a browser would (log in, view pages,
download a file, log out) and then check that the correct rows appeared in
the database.

This is what proves the demo site and the synthetic generator write the same
kind of data - the whole point of routing both through session_manager.
"""

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.activity_types import ActivityType
from app.models import Activity, Session, User


@pytest.fixture
def client(engine, monkeypatch):
    """A Flask test client wired to the test database."""
    import app.database as database_module
    import demo_app.app as demo_module

    TestSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    # Point the demo app's session factory at the test database.
    monkeypatch.setattr(database_module, "SessionLocal", TestSession)
    monkeypatch.setattr(database_module, "engine", engine)

    from app.database import Base

    import app.models  # noqa: F401

    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    demo_module.ensure_demo_users()

    demo_module.flask_app.config["TESTING"] = True
    with demo_module.flask_app.test_client() as test_client:
        yield test_client


@pytest.fixture
def read_db(engine):
    """A read-only session for checking what the demo app wrote."""
    TestSession = sessionmaker(bind=engine, expire_on_commit=False)
    session = TestSession()
    try:
        yield session
    finally:
        session.close()


def _count(read_db, activity_type) -> int:
    return read_db.execute(
        select(func.count(Activity.id)).where(
            Activity.activity_type == activity_type.value
        )
    ).scalar_one()


def test_demo_users_are_created(client, read_db):
    users = read_db.execute(
        select(User).where(User.is_demo.is_(True))
    ).scalars().all()
    assert len(users) == 3
    assert {u.username for u in users} == {"demo_alice", "demo_bob", "demo_carol"}


def test_successful_login_creates_a_session_and_activity(client, read_db):
    response = client.post(
        "/login",
        data={"username": "demo_alice", "password": "anything"},
        follow_redirects=False,
    )
    assert response.status_code == 302

    session = read_db.execute(select(Session)).scalars().one()
    assert session.is_active is True
    assert session.source == "demo_app"

    assert _count(read_db, ActivityType.LOGIN_SUCCESS) == 1


def test_failed_login_is_recorded(client, read_db):
    client.post(
        "/login", data={"username": "demo_alice", "password": "wrongpassword"}
    )

    assert _count(read_db, ActivityType.LOGIN_FAILED) == 1
    assert _count(read_db, ActivityType.LOGIN_SUCCESS) == 0

    activity = read_db.execute(select(Activity)).scalars().one()
    assert activity.status_code == 401


def test_page_views_and_downloads_are_recorded(client, read_db):
    client.post("/login", data={"username": "demo_bob", "password": "pw"})

    client.get("/page/dashboard")
    client.get("/page/documents")
    client.get("/page/reports")
    client.get("/download/q1-report.pdf")

    assert _count(read_db, ActivityType.PAGE_VIEW) == 3
    assert _count(read_db, ActivityType.DOWNLOAD) == 1

    download = read_db.execute(
        select(Activity).where(
            Activity.activity_type == ActivityType.DOWNLOAD.value
        )
    ).scalars().one()
    assert download.resource_name == "q1-report.pdf"
    assert download.bytes_transferred > 0

    pages = read_db.execute(
        select(Activity.page_path).where(
            Activity.activity_type == ActivityType.PAGE_VIEW.value
        )
    ).scalars().all()
    assert set(pages) == {"/dashboard", "/documents", "/reports"}


def test_logout_closes_the_session(client, read_db):
    client.post("/login", data={"username": "demo_carol", "password": "pw"})
    client.get("/page/dashboard")
    client.get("/logout")

    session = read_db.execute(select(Session)).scalars().one()
    assert session.is_active is False
    assert session.end_reason == "logout"
    assert session.ended_at is not None

    assert _count(read_db, ActivityType.LOGOUT) == 1


def test_activities_link_to_the_right_user_and_session(client, read_db):
    client.post("/login", data={"username": "demo_alice", "password": "pw"})
    client.get("/page/dashboard")
    client.get("/download/meeting-minutes.docx")
    client.get("/logout")

    alice = read_db.execute(
        select(User).where(User.username == "demo_alice")
    ).scalars().one()
    session = read_db.execute(select(Session)).scalars().one()

    activities = read_db.execute(select(Activity)).scalars().all()
    assert len(activities) == 4  # login, page view, download, logout

    for activity in activities:
        assert activity.user_id == alice.id
        assert activity.session_id == session.id
        assert activity.device_id is not None


def test_pages_require_login(client, read_db):
    """An anonymous visitor is redirected and nothing is recorded."""
    response = client.get("/page/dashboard", follow_redirects=False)
    assert response.status_code == 302

    assert read_db.execute(select(func.count(Activity.id))).scalar_one() == 0
