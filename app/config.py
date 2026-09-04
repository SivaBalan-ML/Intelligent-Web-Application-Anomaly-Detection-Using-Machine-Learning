"""
Central configuration.

Everything that might change between machines (database password, ports,
random seed) is read from the .env file so that no secret is ever written
into the source code.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# Project root = the folder that contains this "app" package's parent.
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Load .env from the project root (does nothing if the file is absent).
load_dotenv(PROJECT_ROOT / ".env")


# --------------------------------------------------------------------------
# Database
# --------------------------------------------------------------------------
# PostgreSQL is the real target. We fall back to a local SQLite file only so
# that the test suite can run on a machine where PostgreSQL is not configured
# yet - the SQLAlchemy models are identical either way.
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://postgres:postgres@localhost:5432/anomaly_db",
)

SQL_ECHO = os.getenv("SQL_ECHO", "0") == "1"


# --------------------------------------------------------------------------
# Synthetic data generation
# --------------------------------------------------------------------------
RANDOM_SEED = int(os.getenv("RANDOM_SEED", "42"))

# How much history to generate by default.
DEFAULT_N_USERS = 60
DEFAULT_N_DAYS = 45

# A session is closed automatically after this many minutes without activity.
SESSION_IDLE_TIMEOUT_MINUTES = 30


# --------------------------------------------------------------------------
# Demo web application
# --------------------------------------------------------------------------
DEMO_APP_PORT = int(os.getenv("DEMO_APP_PORT", "5001"))
DEMO_APP_SECRET = os.getenv("DEMO_APP_SECRET", "dev-only-not-a-real-secret")


# --------------------------------------------------------------------------
# Phase 4: FastAPI backend
# --------------------------------------------------------------------------
API_PORT = int(os.getenv("API_PORT", "8000"))

#: Origins the dashboard is allowed to call the API from. Comma-separated in
#: .env. Defaults cover the two most common local Vite/CRA dev server ports,
#: since the React frontend does not exist yet and its real origin is unknown.
API_CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "API_CORS_ORIGINS", "http://localhost:5173,http://localhost:3000"
    ).split(",")
    if origin.strip()
]


def describe() -> str:
    """Human-readable config summary - handy when debugging setup problems."""
    # Hide the password when printing the connection string.
    safe_url = DATABASE_URL
    if "@" in safe_url and "//" in safe_url:
        scheme, rest = safe_url.split("//", 1)
        if "@" in rest:
            creds, host = rest.split("@", 1)
            user = creds.split(":", 1)[0]
            safe_url = f"{scheme}//{user}:****@{host}"

    return (
        f"PROJECT_ROOT = {PROJECT_ROOT}\n"
        f"DATABASE_URL = {safe_url}\n"
        f"RANDOM_SEED  = {RANDOM_SEED}\n"
        f"SQL_ECHO     = {SQL_ECHO}"
    )
