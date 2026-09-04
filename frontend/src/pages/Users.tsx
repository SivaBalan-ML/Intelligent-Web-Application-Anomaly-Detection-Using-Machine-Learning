import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { useAsync } from "../hooks/useAsync";
import { Pagination } from "../components/Pagination";
import { LoadingBlock, ErrorBlock, EmptyBlock } from "../components/StateBlock";
import { formatDate, titleCase } from "../lib/format";
import { clickableRowProps } from "../lib/a11y";

const LIMIT = 25;
const PERSONAS = ["light", "moderate", "heavy", "night_shift"];

export function Users() {
  const [persona, setPersona] = useState("");
  const [offset, setOffset] = useState(0);
  const navigate = useNavigate();

  const users = useAsync(
    () => api.listUsers({ limit: LIMIT, offset, persona: persona || undefined }),
    [persona, offset],
  );

  return (
    <div>
      <header className="page-header">
        <div>
          <h1 className="page-header__title">Users</h1>
          <p className="page-header__subtitle">
            Aggregate behavior per user. Scores here summarize a user's own session history &mdash;
            they are not a ranking against other users.
          </p>
        </div>
      </header>

      <div className="filter-bar">
        <div className="filter-field">
          <label className="type-label" htmlFor="f-persona">Persona</label>
          <select
            id="f-persona"
            value={persona}
            onChange={(e) => {
              setPersona(e.target.value);
              setOffset(0);
            }}
          >
            <option value="">Any</option>
            {PERSONAS.map((p) => (
              <option key={p} value={p}>
                {titleCase(p)}
              </option>
            ))}
          </select>
        </div>
        {persona && (
          <button
            className="filter-reset"
            onClick={() => {
              setPersona("");
              setOffset(0);
            }}
          >
            Clear filters
          </button>
        )}
      </div>

      {users.loading && <LoadingBlock label="Aggregating user history" />}
      {users.error && <ErrorBlock message={users.error} />}
      {users.data && users.data.items.length === 0 && <EmptyBlock message="No users match this filter." />}

      {users.data && users.data.items.length > 0 && (
        <>
          <div className="scroll-x">
            <table className="table table--clickable">
              <thead>
                <tr>
                  <th>User</th>
                  <th>Persona</th>
                  <th>Joined</th>
                  <th className="num">Sessions</th>
                  <th className="num">Mean score</th>
                  <th className="num">Max score</th>
                  <th className="num">Flagged</th>
                </tr>
              </thead>
              <tbody>
                {users.data.items.map((u) => (
                  <tr
                    key={u.user_id}
                    {...clickableRowProps(() => navigate(`/users/${u.user_id}`), `View user ${u.username} detail`)}
                  >
                    <td>
                      {u.username}
                      {u.is_demo && <span className="badge" style={{ marginLeft: "0.5rem" }}>demo</span>}
                    </td>
                    <td>{titleCase(u.persona)}</td>
                    <td>{formatDate(u.created_at)}</td>
                    <td className="num">{u.total_sessions.toLocaleString()}</td>
                    <td className="num">{u.mean_anomaly_score?.toFixed(3) ?? "—"}</td>
                    <td className="num">{u.max_anomaly_score?.toFixed(3) ?? "—"}</td>
                    <td className="num">{u.flagged_session_count.toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination total={users.data.total} limit={LIMIT} offset={offset} onOffsetChange={setOffset} />
        </>
      )}
    </div>
  );
}
