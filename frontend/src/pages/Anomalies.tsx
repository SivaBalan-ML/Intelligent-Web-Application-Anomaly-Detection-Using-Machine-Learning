import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type { Band } from "../api/types";
import { useAsync } from "../hooks/useAsync";
import { LevelTag, Meter } from "../components/Level";
import { Pagination } from "../components/Pagination";
import { EmptyBlock, ErrorBlock, LoadingBlock } from "../components/StateBlock";
import { formatDateTime } from "../lib/format";
import { personName, personType } from "../lib/plain";

const LIMIT = 15;
const CHOICES = [
  { value: "HIGHLY_UNUSUAL", label: "Very strange" },
  { value: "SLIGHTLY_UNUSUAL", label: "A bit strange" },
  { value: "NORMAL", label: "Normal" },
  { value: "ALL", label: "Everything" },
];

export function Anomalies() {
  const [params, setParams] = useSearchParams();
  const level = params.get("level") ?? "HIGHLY_UNUSUAL";
  const [offset, setOffset] = useState(0);
  const visits = useAsync(
    () => api.listAnomalies({ limit: LIMIT, offset, band: level === "ALL" ? undefined : (level as Band) }),
    [level, offset],
  );

  return (
    <div>
      <header className="page-header">
        <div>
          <h1 className="page-header__title">Strange visits</h1>
          <p className="page-header__subtitle">
            The strangest ones are at the top. Press “See why” on any visit.
          </p>
        </div>
      </header>

      <div className="chips" role="group" aria-label="Choose which visits to show">
        {CHOICES.map((c) => (
          <button
            key={c.value}
            className="chip"
            aria-pressed={level === c.value}
            onClick={() => {
              setOffset(0);
              setParams({ level: c.value }, { replace: true });
            }}
          >
            {c.label}
          </button>
        ))}
      </div>

      {visits.loading && <LoadingBlock label="Loading visits" />}
      {visits.error && <ErrorBlock message={visits.error} />}
      {visits.data?.items.length === 0 && <EmptyBlock message="There are no visits of this kind." />}
      {visits.data && visits.data.items.length > 0 && (
        <>
          <div className="scroll-x">
            <table className="table table--cards">
              <thead>
                <tr>
                  <th>Person</th>
                  <th>When</th>
                  <th>Result</th>
                  <th>How strange (0–100)</th>
                  <th><span className="sr-only">Open</span></th>
                  <th>Kind of user</th>
                </tr>
              </thead>
              <tbody>
                {visits.data.items.map((v) => (
                  <tr key={v.session_id}>
                    <td><strong>{personName(v.username)}</strong></td>
                    <td>{formatDateTime(v.started_at)}</td>
                    <td><LevelTag band={v.band} /></td>
                    <td data-label="How strange"><Meter score={v.anomaly_score} band={v.band} /></td>
                    <td><Link to={`/anomalies/${v.session_id}`} className="button button--small">See why</Link></td>
                    <td>{personType(v.persona)}</td>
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
