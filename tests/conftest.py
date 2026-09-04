"""
Shared test fixtures.

The tests run against a temporary SQLite file rather than PostgreSQL. That is
deliberate: the test suite must work on any machine without needing database
credentials, and because everything goes through SQLAlchemy the models and
the generator behave identically either way.

To run the same tests against the real PostgreSQL database instead:

    TEST_DATABASE_URL=postgresql+psycopg://postgres:pw@localhost:5432/anomaly_test
"""

import os
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from data_generator.generator import SyntheticDataGenerator


@pytest.fixture(scope="session")
def engine(tmp_path_factory):
    """A database engine for the whole test session."""
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        db_file = tmp_path_factory.mktemp("db") / "test_anomaly.db"
        url = f"sqlite:///{db_file}"

    eng = create_engine(url, future=True)

    import app.models  # noqa: F401  (registers the tables)

    Base.metadata.drop_all(bind=eng)
    Base.metadata.create_all(bind=eng)
    yield eng
    eng.dispose()


@pytest.fixture
def db(engine):
    """A fresh, empty database session for each test."""
    import app.models  # noqa: F401

    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    Session = sessionmaker(bind=engine, expire_on_commit=False)
    session = Session()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture
def start_date():
    """A fixed start date so tests are reproducible."""
    return datetime(2026, 6, 1, tzinfo=timezone.utc)


@pytest.fixture
def generator(db, start_date):
    """A generator with a small population already created."""
    gen = SyntheticDataGenerator(db, seed=42)
    gen.create_users(12, start_date)
    db.commit()
    return gen


@pytest.fixture
def seeded(generator, db, start_date):
    """A generator with 14 days of normal history already produced."""
    generator.generate_normal_history(start_date, 14)
    db.commit()
    return generator


@pytest.fixture
def end_date(start_date):
    return start_date + timedelta(days=14)
