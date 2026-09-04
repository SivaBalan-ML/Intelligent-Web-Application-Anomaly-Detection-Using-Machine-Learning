"""
Phase 4 - API tests.

Runs against the same temporary SQLite database as every other test (see
conftest.py). The FastAPI `get_db` dependency is overridden to hand out the
test fixture's session instead of opening a real connection to PostgreSQL,
exactly the substitution FastAPI's dependency-override mechanism exists for.

Data flows through the real pipeline before the API ever sees it: the
generator produces sessions, `build_feature_matrix` computes features, and a
real (tiny, fast) Isolation Forest is trained and used to write
`anomaly_results` - the API layer is tested end to end, not against
hand-built rows that skip the parts it actually depends on.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from api.dependencies import get_db
from api.main import app
from app.models import AnomalyResult, ScenarioLabel, Session, SessionFeature
from detector.dataset import load_model_input
from detector.model import AnomalyDetector, DetectorConfig
from features.assemble import build_feature_matrix, fit_population_artifacts
from features.spec import FEATURE_NAMES


@pytest.fixture
def scored_db(seeded, db):
    """
    The seeded fixture (12 users, 14 days of normal history) taken all the
    way through feature extraction, detector training, and scoring - so the
    API has real session_features and anomaly_results rows to read, and one
    scenario label to exercise the ground-truth path.
    """
    artifacts = fit_population_artifacts(db)
    rows = build_feature_matrix(db, artifacts=artifacts)
    assert rows, "seeded fixture produced no sessions - check conftest"

    db.add_all(
        [
            SessionFeature(
                session_id=r["session_id"],
                user_id=r["user_id"],
                is_cold_start=bool(r["is_cold_start"]),
                n_prior_sessions=int(r["n_prior_sessions"]),
                **{name: float(r[name]) for name in FEATURE_NAMES},
            )
            for r in rows
        ]
    )
    db.commit()

    # Label one session as a scenario anomaly, purely to exercise the
    # ground-truth field on the API - this is not read by the detector.
    labelled_session_id = rows[0]["session_id"]
    db.add(
        ScenarioLabel(
            session_id=labelled_session_id,
            is_anomaly=True,
            scenario_code="S01",
            scenario_name="Activity Volume Spike",
            note="test fixture label",
        )
    )
    db.commit()

    data = load_model_input(db)
    detector = AnomalyDetector(DetectorConfig(random_seed=42)).fit(data.X, FEATURE_NAMES)
    raw = detector.raw_score(data.X, FEATURE_NAMES)
    norm = detector.anomaly_score(data.X, FEATURE_NAMES)
    pred = detector.predict(data.X, FEATURE_NAMES)

    def band(score01: float) -> str:
        if score01 >= 0.95:
            return "HIGHLY_UNUSUAL"
        if score01 >= 0.80:
            return "SLIGHTLY_UNUSUAL"
        return "NORMAL"

    version = f"iforest-{detector.config.feature_spec_version}"
    db.add_all(
        [
            AnomalyResult(
                session_id=int(sid),
                model_version=version,
                raw_score=float(raw[i]),
                anomaly_score=float(norm[i]),
                band=band(float(norm[i])),
                prediction=int(pred[i]),
            )
            for i, sid in enumerate(data.session_ids)
        ]
    )
    db.commit()

    return {
        "labelled_session_id": labelled_session_id,
        "n_sessions": len(rows),
        "model_version": version,
    }


@pytest.fixture
def client(db):
    """A TestClient wired to the SQLite test session instead of PostgreSQL."""

    def override_get_db():
        yield db

    app.dependency_overrides[get_db] = override_get_db
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------
def test_health_returns_200(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
def test_summary_matches_database_counts(client, scored_db, db):
    resp = client.get("/api/summary")
    assert resp.status_code == 200
    body = resp.json()

    n_users = len(db.execute(select(Session.user_id).distinct()).all())
    n_sessions = db.execute(select(Session)).scalars().all()

    assert body["total_sessions"] == len(n_sessions)
    assert body["total_users"] >= n_users
    assert body["total_scored_sessions"] == scored_db["n_sessions"]
    assert body["model_version"] == scored_db["model_version"]
    assert 0.0 <= body["anomaly_rate"] <= 1.0
    assert set(body["band_counts"]) <= {"NORMAL", "SLIGHTLY_UNUSUAL", "HIGHLY_UNUSUAL"}


def test_summary_with_no_data_does_not_crash(client, db):
    """An empty database (no sessions scored yet) must return zeros, not 500."""
    resp = client.get("/api/summary")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total_sessions"] == 0
    assert body["total_scored_sessions"] == 0
    assert body["anomaly_rate"] == 0.0
    assert body["model_version"] is None


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------
def test_list_sessions_is_paginated(client, scored_db):
    resp = client.get("/api/sessions", params={"limit": 5, "offset": 0})
    assert resp.status_code == 200
    body = resp.json()
    assert body["limit"] == 5
    assert body["offset"] == 0
    assert len(body["items"]) <= 5
    assert body["total"] == scored_db["n_sessions"]


def test_list_sessions_filters_by_user_id(client, scored_db, db):
    any_session = db.execute(select(Session)).scalars().first()
    resp = client.get("/api/sessions", params={"user_id": any_session.user_id})
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] > 0
    assert all(item["user_id"] == any_session.user_id for item in body["items"])


def test_session_detail_has_features_and_score(client, scored_db):
    sid = scored_db["labelled_session_id"]
    resp = client.get(f"/api/sessions/{sid}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["session_id"] == sid
    assert body["features"] is not None
    assert set(body["features"]) == set(FEATURE_NAMES)
    assert body["anomaly_score"] is not None
    # This session was labelled in the fixture - ground truth must show it,
    # clearly separated from the score fields.
    assert body["ground_truth"]["scenario_code"] == "S01"


def test_session_detail_404_for_missing_session(client, scored_db):
    resp = client.get("/api/sessions/999999999")
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Anomalies
# ---------------------------------------------------------------------------
def test_list_anomalies_only_returns_scored_sessions(client, scored_db, db):
    resp = client.get("/api/anomalies", params={"limit": 200})
    assert resp.status_code == 200
    body = resp.json()
    n_scored = db.execute(select(AnomalyResult)).scalars().all()
    assert body["total"] == len(n_scored)
    for item in body["items"]:
        assert 0.0 <= item["anomaly_score"] <= 1.0
        assert item["prediction"] in (0, 1)


def test_list_anomalies_ordered_by_score_descending(client, scored_db):
    resp = client.get("/api/anomalies", params={"limit": 50})
    scores = [item["anomaly_score"] for item in resp.json()["items"]]
    assert scores == sorted(scores, reverse=True)


def test_list_anomalies_filters_by_band(client, scored_db):
    resp = client.get("/api/anomalies", params={"band": "NORMAL", "limit": 200})
    assert resp.status_code == 200
    for item in resp.json()["items"]:
        assert item["band"] == "NORMAL"


def test_anomaly_detail_separates_score_from_ground_truth(client, scored_db):
    sid = scored_db["labelled_session_id"]
    resp = client.get(f"/api/anomalies/{sid}")
    assert resp.status_code == 200
    body = resp.json()

    # Score fields come from the model; ground_truth is a distinct nested
    # object. Neither block leaks into the other's keys.
    assert "raw_score" in body and "anomaly_score" in body
    assert body["ground_truth"] is not None
    assert body["ground_truth"]["scenario_code"] == "S01"
    # scenario_code must appear ONLY inside the nested ground_truth object.
    assert "scenario_code" not in body
    assert "features" in body and len(body["features"]) == len(FEATURE_NAMES)


def test_anomaly_detail_404_for_unscored_session(client, scored_db, db):
    # Sessions without a session_features/anomaly_results row don't exist in
    # this fixture, so simulate "not found" with an id that cannot exist.
    resp = client.get("/api/anomalies/999999999")
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------
def test_list_users_includes_aggregate_stats(client, scored_db):
    resp = client.get("/api/users", params={"limit": 50})
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] > 0
    for item in body["items"]:
        assert item["total_sessions"] >= 0
        assert item["flagged_session_count"] >= 0


def test_list_users_filters_by_persona(client, scored_db):
    resp = client.get("/api/users", params={"persona": "heavy"})
    assert resp.status_code == 200
    for item in resp.json()["items"]:
        assert item["persona"] == "heavy"


def test_user_detail_has_recent_sessions(client, scored_db, db):
    any_user_id = db.execute(select(Session.user_id)).scalars().first()
    resp = client.get(f"/api/users/{any_user_id}", params={"recent_limit": 3})
    assert resp.status_code == 200
    body = resp.json()
    assert body["user_id"] == any_user_id
    assert len(body["recent_sessions"]) <= 3
    assert body["n_devices"] >= 1


def test_user_detail_404_for_missing_user(client, scored_db):
    resp = client.get("/api/users/999999999")
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# CORS
# ---------------------------------------------------------------------------
def test_cors_headers_present_for_allowed_origin(client, scored_db):
    resp = client.get("/api/summary", headers={"Origin": "http://localhost:5173"})
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"
