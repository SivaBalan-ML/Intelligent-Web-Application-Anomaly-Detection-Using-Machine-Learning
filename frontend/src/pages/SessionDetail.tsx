import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api/client";
import { useAsync } from "../hooks/useAsync";
import { SeverityMarker } from "../components/SeverityMarker";
import { ScoreScale } from "../components/ScoreScale";
import { FeatureVector } from "../components/FeatureVector";
import { LoadingBlock, ErrorBlock } from "../components/StateBlock";
import { formatDateTime, formatDuration, titleCase } from "../lib/format";

export function SessionDetail() {
  const { sessionId } = useParams();
  const id = Number(sessionId);
  const navigate = useNavigate();
  const session = useAsync(() => api.getSession(id), [id]);

  if (session.loading) return <LoadingBlock label={`Loading session #${sessionId}`} />;
  if (session.error) return <ErrorBlock message={session.error} />;
  if (!session.data) return null;

  const s = session.data;

  return (
    <div>
      <header className="page-header">
        <div>
          <button className="filter-reset" onClick={() => navigate(-1)} style={{ marginBottom: "0.75rem" }}>
            &larr; Back
          </button>
          <h1 className="page-header__title type-mono">Session #{s.session_id}</h1>
          <p className="page-header__subtitle">
            <Link to={`/users/${s.user_id}`}>{s.username}</Link> &middot; {titleCase(s.persona)} &middot;{" "}
            {formatDateTime(s.started_at)}
          </p>
        </div>
        <div className="page-header__aside">
          {s.band ? <SeverityMarker band={s.band} /> : <span className="type-label">Not yet scored</span>}
        </div>
      </header>

      <div className="metric-row">
        <div className="metric">
          <div className="metric__value type-metric">{s.is_active ? "Active" : "Closed"}</div>
          <div className="metric__label type-label">Status{s.end_reason ? ` — ${s.end_reason}` : ""}</div>
        </div>
        <div className="metric">
          <div className="metric__value type-metric">{formatDuration(s.duration_minutes)}</div>
          <div className="metric__label type-label">Duration</div>
        </div>
        <div className="metric">
          <div className="metric__value type-metric">{s.activity_count.toLocaleString()}</div>
          <div className="metric__label type-label">Activities</div>
        </div>
        <div className="metric">
          <div className="metric__value type-metric">{s.source}</div>
          <div className="metric__label type-label">Source</div>
        </div>
        <div className="metric">
          <div className="metric__value type-metric">{s.n_prior_sessions ?? "—"}</div>
          <div className="metric__label type-label">{s.is_cold_start ? "Cold start" : "Prior sessions"}</div>
        </div>
      </div>

      {s.anomaly_score !== null && (
        <div className="panel">
          <div className="panel__header">
            <span className="type-label">Anomaly score</span>
            <Link to={`/anomalies/${s.session_id}`} className="type-label" style={{ textDecoration: "underline" }}>
              View full evaluation &rarr;
            </Link>
          </div>
          <div className="panel__body">
            <ScoreScale score={s.anomaly_score} />
          </div>
        </div>
      )}

      {s.features && (
        <div className="panel">
          <div className="panel__header">
            <span className="type-label">Feature vector at scoring time</span>
          </div>
          <div className="panel__body panel__body--flush">
            <FeatureVector features={s.features} />
          </div>
        </div>
      )}

      {s.ground_truth && (
        <div className="ground-truth">
          <div className="ground-truth__flag">
            <svg width="12" height="12" viewBox="0 0 10 10" aria-hidden="true">
              <path d="M5 0.5 L9.5 5 L5 9.5 L0.5 5 Z" />
            </svg>
            <span className="type-label">Evaluation label &mdash; not seen by the model</span>
          </div>
          <div>
            <span className="ground-truth__code">{s.ground_truth.scenario_code}</span> &mdash;{" "}
            {s.ground_truth.scenario_name}
          </div>
          {s.ground_truth.note && (
            <div style={{ marginTop: "0.35rem", color: "var(--ink-faint)", fontSize: "0.8rem" }}>
              {s.ground_truth.note}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
