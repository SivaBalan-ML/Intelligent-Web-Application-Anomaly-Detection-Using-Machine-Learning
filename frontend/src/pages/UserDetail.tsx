import { useNavigate, useParams } from "react-router-dom";
import { api } from "../api/client";
import { useAsync } from "../hooks/useAsync";
import { SeverityMarker } from "../components/SeverityMarker";
import { SessionTimeline } from "../components/SessionTimeline";
import { LoadingBlock, ErrorBlock } from "../components/StateBlock";
import { formatDate, formatDateTime, formatDuration, titleCase } from "../lib/format";
import { clickableRowProps } from "../lib/a11y";

export function UserDetail() {
  const { userId } = useParams();
  const id = Number(userId);
  const navigate = useNavigate();
  const user = useAsync(() => api.getUser(id, { recent_limit: 20 }), [id]);

  if (user.loading) return <LoadingBlock label={`Loading user #${userId}`} />;
  if (user.error) return <ErrorBlock message={user.error} />;
  if (!user.data) return null;

  const u = user.data;

  return (
    <div>
      <header className="page-header">
        <div>
          <button className="filter-reset" onClick={() => navigate(-1)} style={{ marginBottom: "0.75rem" }}>
            &larr; Back
          </button>
          <h1 className="page-header__title">
            {u.username}
            {u.is_demo && <span className="badge" style={{ marginLeft: "0.75rem", verticalAlign: "middle" }}>demo</span>}
          </h1>
          <p className="page-header__subtitle">
            {titleCase(u.persona)} persona &middot; joined {formatDate(u.created_at)} &middot; {u.n_devices} device
            {u.n_devices === 1 ? "" : "s"} seen
          </p>
        </div>
      </header>

      <div className="metric-row">
        <div className="metric">
          <div className="metric__value type-metric">{u.total_sessions.toLocaleString()}</div>
          <div className="metric__label type-label">Total sessions</div>
        </div>
        <div className="metric">
          <div className="metric__value type-metric">{u.mean_anomaly_score?.toFixed(3) ?? "—"}</div>
          <div className="metric__label type-label">Mean anomaly score</div>
        </div>
        <div className="metric">
          <div className="metric__value type-metric">{u.max_anomaly_score?.toFixed(3) ?? "—"}</div>
          <div className="metric__label type-label">Max anomaly score</div>
        </div>
        <div className="metric">
          <div className="metric__value type-metric metric__value--accent">{u.flagged_session_count}</div>
          <div className="metric__label type-label">Flagged sessions</div>
        </div>
      </div>

      <div className="panel">
        <div className="panel__header">
          <span className="type-label">Session timeline</span>
        </div>
        <div className="panel__body">
          <SessionTimeline sessions={u.recent_sessions} />
        </div>
      </div>

      <div className="panel">
        <div className="panel__header">
          <span className="type-label">Recent sessions</span>
        </div>
        <div className="panel__body panel__body--flush scroll-x">
          <table className="table table--clickable">
            <thead>
              <tr>
                <th>Session</th>
                <th>Started</th>
                <th className="num">Duration</th>
                <th className="num">Activities</th>
                <th>Severity</th>
                <th className="num">Score</th>
              </tr>
            </thead>
            <tbody>
              {u.recent_sessions.map((s) => (
                <tr
                  key={s.session_id}
                  {...clickableRowProps(() => navigate(`/sessions/${s.session_id}`), `View session ${s.session_id} detail`)}
                >
                  <td className="type-mono">#{s.session_id}</td>
                  <td>{formatDateTime(s.started_at)}</td>
                  <td className="num">{formatDuration(s.duration_minutes)}</td>
                  <td className="num">{s.activity_count.toLocaleString()}</td>
                  <td>{s.band ? <SeverityMarker band={s.band} showLabel={false} /> : <span className="type-label">unscored</span>}</td>
                  <td className="num">{s.anomaly_score?.toFixed(3) ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
