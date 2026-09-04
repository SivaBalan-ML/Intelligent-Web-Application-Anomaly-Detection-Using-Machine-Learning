"""
FastAPI dependencies.

`get_db` yields one SQLAlchemy session per request and always closes it, the
same `SessionLocal` used by every script and by the demo app - one engine,
one connection pool, for the whole project.

Read-only endpoints do not need a commit. `session_scope()` (app/database.py)
commits on exit, which is right for the generator and demo app but would be
pointless overhead on every GET here; closing the session is enough to return
its connection to the pool.
"""

from collections.abc import Generator

from sqlalchemy.orm import Session as DbSession

from app.database import SessionLocal


def get_db() -> Generator[DbSession, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
