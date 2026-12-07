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
from sqlalchemy import func, select

from api.dependencies import get_db
from api.main import app
from api.routers.live import get_models
from api.shop import PRACTICE_PASSWORD, clock_gap, shop
from app.models import Activity, AnomalyResult, ScenarioLabel, Session, SessionFeature
from detector.dataset import load_model_input
from detector.model import AnomalyDetector, DetectorConfig
from features.assemble import (
    build_feature_matrix,
    fit_population_artifacts,
    history_of,
    load_sessions_and_activities,
    new_session_features,
)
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


# ---------------------------------------------------------------------------
# Data-science views
# ---------------------------------------------------------------------------
def test_data_profile_counts_and_checks(client, scored_db, db):
    body = client.get("/api/data-profile").json()
    assert len(body["features"]) == len(FEATURE_NAMES)
    total = sum(d["count"] for d in body["daily_activity"])
    assert total == sum(t["count"] for t in body["activity_types"])
    assert all(c["failed"] == 0 for c in body["checks"])


def test_score_profile_histogram_covers_every_session(client, scored_db):
    body = client.get("/api/score-profile").json()
    assert sum(b["count"] for b in body["histogram"]) == scored_db["n_sessions"]


def test_comparison_only_uses_earlier_sessions(client, scored_db, db):
    first = db.execute(select(Session).order_by(Session.started_at)).scalars().first()
    body = client.get(f"/api/sessions/{first.id}/comparison").json()
    assert body["earlier_sessions"] == 0
    assert all(c["usual"] is None for c in body["changes"])


def test_evaluation_reports_the_labelled_case(client, scored_db):
    body = client.get("/api/evaluation").json()
    assert body["available"] is True
    assert body["labelled"] == 1
    assert [c["code"] for c in body["cases"]] == ["S01"]


# ---------------------------------------------------------------------------
# Live checking
# ---------------------------------------------------------------------------
@pytest.fixture
def live_client(client, scored_db, db):
    """The API with a small detector trained on the test data."""
    data = load_model_input(db)
    detector = AnomalyDetector(DetectorConfig(random_seed=42)).fit(data.X, FEATURE_NAMES)
    models = (fit_population_artifacts(db), detector)
    app.dependency_overrides[get_models] = lambda: models
    return client


def _row_counts(db):
    return [db.execute(select(func.count()).select_from(m)).scalar_one() for m in (Session, Activity, AnomalyResult)]


def test_live_features_match_the_batch_pipeline(db, scored_db):
    """Live checking must see a past visit exactly as the batch pipeline did."""
    artifacts = fit_population_artifacts(db)
    stored = {r["session_id"]: r for r in build_feature_matrix(db, artifacts=artifacts)}
    sessions, activities = load_sessions_and_activities(db)
    target = max(sessions, key=lambda s: (s.started_at, s.id))
    earlier = [s for s in sessions if s.user_id == target.user_id and s.id != target.id]

    baseline, history = history_of(target.user_id, earlier, activities, artifacts)
    row = new_session_features(target, activities[target.id], baseline, history, artifacts)

    for name in FEATURE_NAMES:
        assert row[name] == pytest.approx(stored[target.id][name]), name


def test_live_try_adds_actions_without_saving_anything(live_client, db):
    person = live_client.get("/api/live/people").json()[0]
    before = _row_counts(db)

    plain = live_client.get("/api/live/try", params={"user_id": person["user_id"]}).json()
    tricked = live_client.get(
        "/api/live/try",
        params={"user_id": person["user_id"], "do": ["wrong_password", "file:q1-report.pdf"]},
    ).json()

    assert tricked["activity_count"] == plain["activity_count"] + 9
    assert tricked["features"]["n_failed_logins"] == plain["features"]["n_failed_logins"] + 8
    assert sum(e["added"] for e in tricked["events"]) == 9
    assert 0.0 <= tricked["anomaly_score"] <= 1.0
    assert _row_counts(db) == before


def test_live_visitor_is_checked_and_not_saved(live_client, db):
    before = _row_counts(db)
    body = live_client.get("/api/live/visit").json()
    assert body["band"] in {"NORMAL", "SLIGHTLY_UNUSUAL", "HIGHLY_UNUSUAL"}
    assert set(body["features"]) == set(FEATURE_NAMES)
    assert _row_counts(db) == before


def test_live_try_unknown_user_returns_404(live_client):
    assert live_client.get("/api/live/try", params={"user_id": 999999999}).status_code == 404


# ---------------------------------------------------------------------------
# Practice shop
# ---------------------------------------------------------------------------
@pytest.fixture
def shop_client(live_client):
    shop.clear()
    yield live_client
    shop.clear()


def _sign_in(client, password=PRACTICE_PASSWORD, **extra):
    user_id = client.get("/api/shop/customers").json()[0]["user_id"]
    return client.post("/api/shop/login", json={"user_id": user_id, "password": password, **extra}).json()


def test_shop_clicks_are_added_to_the_visit_and_not_saved(shop_client, db):
    before = _row_counts(db)
    visit = _sign_in(shop_client)["visit"]
    url = f"/api/shop/visits/{visit['id']}/click"
    shop_client.post(url, json={"action": "page:/search", "label": "Searched: trail"})
    body = shop_client.post(url, json={"action": "file:database-backup.zip"}).json()

    assert body["status"] == "shopping"
    assert [e["target"] for e in body["events"]] == ["/search", "database-backup.zip"]
    assert [e["label"] for e in body["events"]] == ["Searched: trail", None]
    assert body["activity_count"] == body["usual_actions"] + 2
    assert len(body["scores"]) == 3
    assert shop_client.get("/api/shop/visits").json()[0]["id"] == visit["id"]
    assert _row_counts(db) == before


def test_shop_wrong_password_joins_the_visit_that_follows(shop_client):
    wrong = _sign_in(shop_client, password="guess")
    assert wrong["ok"] is False and wrong["visit"]["status"] == "signing_in"
    right = _sign_in(shop_client)
    assert right["visit"]["id"] == wrong["visit"]["id"]
    assert right["visit"]["features"]["n_failed_logins"] >= 1


def test_shop_owner_can_end_a_visit(shop_client):
    visit_id = _sign_in(shop_client)["visit"]["id"]
    assert shop_client.post(f"/api/shop/visits/{visit_id}/block").json()["status"] == "blocked"
    refused = shop_client.post(f"/api/shop/visits/{visit_id}/click", json={"action": "page:/search"})
    assert refused.status_code == 409


def test_shop_rejects_unknown_actions_and_visits(shop_client):
    visit_id = _sign_in(shop_client)["visit"]["id"]
    assert shop_client.post(f"/api/shop/visits/{visit_id}/click", json={"action": "page:/nowhere"}).status_code == 422
    assert shop_client.get("/api/shop/visits/999999").status_code == 404


def test_shop_clock_is_stretched_and_capped():
    assert clock_gap(5) == 60
    assert clock_gap(3600) == clock_gap(8)
    assert clock_gap(0) > 0


def test_cors_allows_the_shop_to_post(client):
    resp = client.options(
        "/api/shop/login",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"},
    )
    assert resp.status_code == 200
