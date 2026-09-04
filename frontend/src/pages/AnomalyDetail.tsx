import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api/client";
import { useAsync } from "../hooks/useAsync";
import { SeverityMarker } from "../components/SeverityMarker";
import { ScoreScale } from "../components/ScoreScale";
import { FeatureVector } from "../components/FeatureVector";
import { LoadingBlock, ErrorBlock } from "../components/StateBlock";
import { formatDateTime, titleCase } from "../lib/format";

export function AnomalyDetail() {
  const { sessionId } = useParams();
  const id = Number(sessionId);
  const navigate = useNavigate();
  const anomaly = useAsync(() => api.getAnomaly(id), [id]);

  if (anomaly.loading) return <LoadingBlock label={`Loading evaluation for #${sessionId}`} />;
  if (anomaly.error) return <ErrorBlock message={anomaly.error} />;
  if (!anomaly.data) return null;

  const a = anomaly.data;

  return (
    <div>
      <header className="page-header">
        <div>
          <button className="filter-reset" onClick={() => navigate(-1)} style={{ marginBottom: "0.75rem" }}>
            &larr; Back
          </button>
          <h1 className="page-header__title type-mono">Anomaly &mdash; Session #{a.session_id}</h1>
          <p className="page-header__subtitle">
            <Link to={`/users/${a.user_id}`}>{a.username}</Link> &middot; {titleCase(a.persona)} &middot; scored{" "}
            {formatDateTime(a.scored_at)}
          </p>
        </div>
        <div className="page-header__aside">
          <SeverityMarker band={a.band} />
        </div>
      </header>

      <div className="panel">
        <div className="panel__header">
          <span className="type-label">Model output</span>
          <span className="type-mono" style={{ fontSize: "0.75rem", color: "var(--ink-faint)" }}>
            {a.model_version}
          </span>
        </div>
        <div className="panel__body">
          <ScoreScale score={a.anomaly_score} />
          <div className="metric-row" style={{ marginTop: "1.5rem", marginBottom: 0 }}>
            <div className="metric">
              <div className="metric__value type-metric">{a.raw_score.toFixed(4)}</div>
              <div className="metric__label type-label">Raw isolation score</div>
            </div>
            <div className="metric">
              <div className="metric__value type-metric">{a.anomaly_score.toFixed(4)}</div>
              <div className="metric__label type-label">Calibrated (0&ndash;1)</div>
            </div>
            <div className="metric">
              <div className="metric__value type-metric">{a.prediction === 1 ? "Flagged" : "Normal"}</div>
              <div className="metric__label type-label">predict() verdict</div>
            </div>
          </div>
        </div>
      </div>

      <div className="panel">
        <div className="panel__header">
          <span className="type-label">Feature vector</span>
        </div>
        <div className="panel__body panel__body--flush">
          <FeatureVector features={a.features} />
        </div>
      </div>

      {a.ground_truth ? (
        <div className="ground-truth">
          <div className="ground-truth__flag">
            <svg width="12" height="12" viewBox="0 0 10 10" aria-hidden="true">
              <path d="M5 0.5 L9.5 5 L5 9.5 L0.5 5 Z" />
            </svg>
            <span className="type-label">Evaluation label &mdash; not seen by the model</span>
          </div>
          <div>
            <span className="ground-truth__code">{a.ground_truth.scenario_code}</span> &mdash;{" "}
            {a.ground_truth.scenario_name}
          </div>
          {a.ground_truth.note && (
            <div style={{ marginTop: "0.35rem", color: "var(--ink-faint)", fontSize: "0.8rem" }}>
              {a.ground_truth.note}
            </div>
          )}
        </div>
      ) : (
        <div className="ground-truth">
          <div className="ground-truth__flag">
            <svg width="12" height="12" viewBox="0 0 10 10" aria-hidden="true">
              <path d="M5 0.5 L9.5 5 L5 9.5 L0.5 5 Z" />
            </svg>
            <span className="type-label">No evaluation label &mdash; this session was ordinary user activity, not an injected test scenario</span>
          </div>
        </div>
      )}
    </div>
  );
}
