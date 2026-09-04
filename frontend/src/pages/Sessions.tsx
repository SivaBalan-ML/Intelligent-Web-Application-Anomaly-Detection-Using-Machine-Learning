import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { useAsync } from "../hooks/useAsync";
import { SeverityMarker } from "../components/SeverityMarker";
import { Pagination } from "../components/Pagination";
import { LoadingBlock, ErrorBlock, EmptyBlock } from "../components/StateBlock";
import { formatDateTime, formatDuration, titleCase } from "../lib/format";
import { clickableRowProps } from "../lib/a11y";

const LIMIT = 25;
const PERSONAS = ["light", "moderate", "heavy", "night_shift"];

export function Sessions() {
  const [userId, setUserId] = useState("");
  const [isActive, setIsActive] = useState("");
  const [persona, setPersona] = useState("");
  const [offset, setOffset] = useState(0);
  const navigate = useNavigate();

  const sessions = useAsync(
    () =>
      api.listSessions({
        limit: LIMIT,
        offset,
        user_id: userId ? Number(userId) : undefined,
        is_active: isActive ? isActive === "true" : undefined,
        persona: persona || undefined,
      }),
    [userId, isActive, persona, offset],
  );

  function updateFilter(setter: (v: string) => void, value: string) {
    setter(value);
    setOffset(0);
  }

  const hasFilters = userId || isActive || persona;

  return (
    <div>
      <header className="page-header">
        <div>
          <h1 className="page-header__title">Sessions</h1>
          <p className="page-header__subtitle">
            Every recorded session, scored or not. Click a row for its full feature vector.
          </p>
        </div>
      </header>

      <div className="filter-bar">
        <div className="filter-field">
          <label className="type-label" htmlFor="f-user">User ID</label>
          <input
            id="f-user"
            type="number"
            placeholder="any"
            value={userId}
            onChange={(e) => updateFilter(setUserId, e.target.value)}
          />
        </div>
        <div className="filter-field">
          <label className="type-label" htmlFor="f-active">Status</label>
          <select id="f-active" value={isActive} onChange={(e) => updateFilter(setIsActive, e.target.value)}>
            <option value="">Any</option>
            <option value="true">Active</option>
            <option value="false">Closed</option>
          </select>
        </div>
        <div className="filter-field">
          <label className="type-label" htmlFor="f-persona">Persona</label>
          <select id="f-persona" value={persona} onChange={(e) => updateFilter(setPersona, e.target.value)}>
            <option value="">Any</option>
            {PERSONAS.map((p) => (
              <option key={p} value={p}>
                {titleCase(p)}
              </option>
            ))}
          </select>
        </div>
        {hasFilters && (
          <button
            className="filter-reset"
            onClick={() => {
              setUserId("");
              setIsActive("");
              setPersona("");
              setOffset(0);
            }}
          >
            Clear filters
          </button>
        )}
      </div>

      {sessions.loading && <LoadingBlock label="Querying sessions" />}
      {sessions.error && <ErrorBlock message={sessions.error} />}
      {sessions.data && sessions.data.items.length === 0 && (
        <EmptyBlock message="No sessions match these filters." />
      )}

      {sessions.data && sessions.data.items.length > 0 && (
        <>
          <div className="scroll-x">
            <table className="table table--clickable">
              <thead>
                <tr>
                  <th>Session</th>
                  <th>User</th>
                  <th>Persona</th>
                  <th>Started</th>
                  <th>Status</th>
                  <th className="num">Duration</th>
                  <th className="num">Activities</th>
                  <th>Source</th>
                  <th className="num">Score</th>
                </tr>
              </thead>
              <tbody>
                {sessions.data.items.map((s) => (
                  <tr
                    key={s.session_id}
                    {...clickableRowProps(
                      () => navigate(`/sessions/${s.session_id}`),
                      `View session ${s.session_id} detail`,
                    )}
                  >
                    <td className="type-mono">#{s.session_id}</td>
                    <td>{s.username}</td>
                    <td>{titleCase(s.persona)}</td>
                    <td>{formatDateTime(s.started_at)}</td>
                    <td>{s.is_active ? "Active" : "Closed"}</td>
                    <td className="num">{formatDuration(s.duration_minutes)}</td>
                    <td className="num">{s.activity_count.toLocaleString()}</td>
                    <td>{s.source}</td>
                    <td className="num">
                      {s.band ? <SeverityMarker band={s.band} showLabel={false} /> : <span className="type-label">unscored</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination total={sessions.data.total} limit={LIMIT} offset={offset} onOffsetChange={setOffset} />
        </>
      )}
    </div>
  );
}
