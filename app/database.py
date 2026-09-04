"""
Database connection and session handling.

One engine is created for the whole application. SQLAlchemy's Session is the
object we use to talk to the database; `session_scope()` makes sure every
session is committed on success and rolled back on error.
"""

from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import DATABASE_URL, SQL_ECHO


class Base(DeclarativeBase):
    """Parent class for every table in app/models.py."""


# `pool_pre_ping` makes SQLAlchemy check a pooled connection is still alive
# before handing it out. Without it, a connection that PostgreSQL closed while
# idle causes a confusing error on the next query.
engine = create_engine(
    DATABASE_URL,
    echo=SQL_ECHO,
    pool_pre_ping=True,
    future=True,
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@contextmanager
def session_scope():
    """
    Use like:

        with session_scope() as db:
            db.add(user)

    Commits at the end of the block, rolls back if an exception escapes.
    """
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def check_connection() -> bool:
    """Return True if the database answers a trivial query."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def create_all_tables() -> None:
    """Create every table that does not exist yet."""
    # Importing models registers them on Base.metadata before create_all runs.
    import app.models  # noqa: F401

    Base.metadata.create_all(bind=engine)


def drop_all_tables() -> None:
    """Drop every table. Used by scripts/reset_db.py and by the tests."""
    import app.models  # noqa: F401

    Base.metadata.drop_all(bind=engine)
