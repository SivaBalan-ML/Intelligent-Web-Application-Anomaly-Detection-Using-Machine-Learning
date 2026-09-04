"""
Phase 4 - read-only REST API over the existing PostgreSQL data.

This package exposes what Phases 1-3 already computed and stored: sessions,
activities, users, and the persisted Isolation Forest scores in
`anomaly_results`. It does not run the detector or the feature pipeline -
those already wrote their results to the database, and the API's job is to
serve them to the future React dashboard.

Nothing here retrains anything or touches a scenario label except to display
it, clearly separated, on evaluation-relevant endpoints.
"""
