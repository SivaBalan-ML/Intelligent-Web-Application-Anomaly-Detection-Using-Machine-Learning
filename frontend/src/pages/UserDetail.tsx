import { Link, useParams } from "react-router-dom";
import { api } from "../api/client";
import { useAsync } from "../hooks/useAsync";
import { LevelTag } from "../components/Level";
import { SessionTimeline } from "../components/SessionTimeline";
import { ErrorBlock, LoadingBlock } from "../components/StateBlock";
import { formatDateTime, formatDuration } from "../lib/format";
import { personName, personType } from "../lib/plain";

export function UserDetail() {
  const id = Number(useParams().userId);
  const user = useAsync(() => api.getUser(id, { recent_limit: 20 }), [id]);
  const back = <Link className="back" to="/users">← All people</Link>;

  if (user.loading) return <div>{back}<LoadingBlock label="Opening this person" /></div>;
  if (user.error || !user.data) {
    return <div>{back}<ErrorBlock message={user.error ?? "Person not found"} /></div>;
  }
  const u = user.data;

  return (
    <div>
      {back}
      <header className="page-header">
        <div>
          <h1 className="page-header__title">{personName(u.username)}</h1>
          <p className="page-header__subtitle">
            {personType(u.persona)} · has used {u.n_devices} {u.n_devices === 1 ? "device" : "devices"}
          </p>
        </div>
      </header>

      <div className="metric-row">
        <div className="metric">
          <span className="metric__value">{u.total_sessions}</span>
          <span className="type-label">Visits in total</span>
        </div>
        <div className="metric">
          <span className="metric__value metric__value--accent">{u.flagged_session_count}</span>
          <span className="type-label">Strange visits</span>
        </div>
      </div>

      <section className="panel">
        <div className="panel__header">
          <h2 className="panel__title">Last {u.recent_sessions.length} visits, oldest to newest</h2>
          <span className="panel__note">Each dot is a visit. Bigger means stranger. Tap a dot to open it.</span>
        </div>
        <div className="panel__body"><SessionTimeline sessions={u.recent_sessions} /></div>
      </section>

      <div className="scroll-x">
        <table className="table table--cards">
          <thead>
            <tr>
              <th>When</th>
              <th>Result</th>
              <th><span className="sr-only">Open</span></th>
              <th>Stayed</th>
              <th className="num">Clicks and actions</th>
            </tr>
          </thead>
          <tbody>
            {u.recent_sessions.map((s) => (
              <tr key={s.session_id}>
                <td>{formatDateTime(s.started_at)}</td>
                <td><LevelTag band={s.band} /></td>
                <td><Link to={`/sessions/${s.session_id}`} className="button button--small">Open</Link></td>
                <td data-label="Stayed">{formatDuration(s.duration_minutes)}</td>
                <td className="num" data-label="Clicks and actions">{s.activity_count}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
