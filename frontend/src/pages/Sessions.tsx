import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { useAsync } from "../hooks/useAsync";
import { LevelTag } from "../components/Level";
import { Pagination } from "../components/Pagination";
import { EmptyBlock, ErrorBlock, LoadingBlock } from "../components/StateBlock";
import { formatDateTime, formatDuration } from "../lib/format";
import { personName, personType } from "../lib/plain";

const LIMIT = 15;
const KINDS = ["", "light", "moderate", "heavy", "night_shift"];

export function Sessions() {
  const [kind, setKind] = useState("");
  const [offset, setOffset] = useState(0);
  const visits = useAsync(
    () => api.listSessions({ limit: LIMIT, offset, persona: kind || undefined }),
    [kind, offset],
  );

  return (
    <div>
      <header className="page-header">
        <div>
          <h1 className="page-header__title">All visits</h1>
          <p className="page-header__subtitle">Every time someone used the website, newest first.</p>
        </div>
      </header>

      <div className="chips" role="group" aria-label="Choose a kind of user">
        {KINDS.map((k) => (
          <button
            key={k || "all"}
            className="chip"
            aria-pressed={kind === k}
            onClick={() => {
              setKind(k);
              setOffset(0);
            }}
          >
            {k ? personType(k) : "Everyone"}
          </button>
        ))}
      </div>

      {visits.loading && <LoadingBlock label="Loading visits" />}
      {visits.error && <ErrorBlock message={visits.error} />}
      {visits.data?.items.length === 0 && <EmptyBlock message="No visits found." />}
      {visits.data && visits.data.items.length > 0 && (
        <>
          <div className="scroll-x">
            <table className="table table--cards">
              <thead>
                <tr>
                  <th>Person</th>
                  <th>When</th>
                  <th>Result</th>
                  <th><span className="sr-only">Open</span></th>
                  <th>Stayed</th>
                  <th className="num">Clicks and actions</th>
                </tr>
              </thead>
              <tbody>
                {visits.data.items.map((v) => (
                  <tr key={v.session_id}>
                    <td><strong>{personName(v.username)}</strong></td>
                    <td>{formatDateTime(v.started_at)}</td>
                    <td><LevelTag band={v.band} /></td>
                    <td><Link to={`/sessions/${v.session_id}`} className="button button--small">Open</Link></td>
                    <td data-label="Stayed">{formatDuration(v.duration_minutes)}</td>
                    <td className="num" data-label="Clicks and actions">{v.activity_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination total={visits.data.total} limit={LIMIT} offset={offset} onOffsetChange={setOffset} />
        </>
      )}
    </div>
  );
}
