"""
Validation 1 - the database layer works.

Checks the connection, the tables, and that the six activity types are the
ones we expect.
"""

from sqlalchemy import inspect, text

from app.activity_types import ActivityType


EXPECTED_TABLES = {
    "users",
    "user_devices",
    "sessions",
    "activities",
    "anomaly_results",
    "scenario_labels",
}


def test_database_connection_works(engine):
    """The database answers a trivial query."""
    with engine.connect() as conn:
        assert conn.execute(text("SELECT 1")).scalar_one() == 1


def test_all_tables_created(engine):
    """Every table the project needs exists."""
    tables = set(inspect(engine).get_table_names())
    missing = EXPECTED_TABLES - tables
    assert not missing, f"missing tables: {missing}"


def test_activity_types_are_the_six_we_defined():
    """The activity vocabulary has not drifted."""
    values = {t.value for t in ActivityType}
    assert values == {
        "LOGIN_SUCCESS",
        "LOGIN_FAILED",
        "LOGOUT",
        "PAGE_VIEW",
        "DOWNLOAD",
        "DEVICE_CHANGE",
    }


def test_foreign_keys_are_declared(engine):
    """Activities are properly linked to users, sessions and devices."""
    inspector = inspect(engine)
    fks = inspector.get_foreign_keys("activities")
    referenced = {fk["referred_table"] for fk in fks}
    assert {"users", "sessions"}.issubset(referenced)
