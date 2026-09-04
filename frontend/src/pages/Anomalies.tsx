import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { useAsync } from "../hooks/useAsync";
import { SeverityMarker } from "../components/SeverityMarker";
import { ScoreScale } from "../components/ScoreScale";
import { Pagination } from "../components/Pagination";
import { LoadingBlock, ErrorBlock, EmptyBlock } from "../components/StateBlock";
import { formatDateTime } from "../lib/format";
import { clickableRowProps } from "../lib/a11y";

const LIMIT = 25;
const BANDS = ["NORMAL", "SLIGHTLY_UNUSUAL", "HIGHLY_UNUSUAL"];

export function Anomalies() {
  const [band, setBand] = useState("");
  const [minScore, setMinScore] = useState("");
  const [userId, setUserId] = useState("");
  const [offset, setOffset] = useState(0);
  const navigate = useNavigate();

  const anomalies = useAsync(
    () =>
      api.listAnomalies({
        limit: LIMIT,
        offset,
        band: band || undefined,
        min_score: minScore ? Number(minScore) : undefined,
        user_id: userId ? Number(userId) : undefined,
      }),
    [band, minScore, userId, offset],
  );

  function updateFilter(setter: (v: string) => void, value: string) {
    setter(value);
    setOffset(0);
  }

  const hasFilters = band || minScore || userId;

  return (
    <div>
      <header className="page-header">
        <div>
          <h1 className="page-header__title">Anomalies</h1>
          <p className="page-header__subtitle">
            Sessions ranked by anomaly score, highest first. The ground truth column is answer-key
            information from the synthetic data generator &mdash; the detector never uses it.
          </p>
        </div>
      </header>

      <div className="filter-bar">
        <div className="filter-field">
          <label className="type-label" htmlFor="f-band">Band</label>
          <select id="f-band" value={band} onChange={(e) => updateFilter(setBand, e.target.value)}>
            <option value="">Any</option>
            {BANDS.map((b) => (
              <option key={b} value={b}>
                {b.replace("_", " ")}
              </option>
            ))}
          </select>
        </div>
        <div className="filter-field">
          <label className="type-label" htmlFor="f-min">Min score</label>
          <input
            id="f-min"
            type="number"
            min={0}
            max={1}
            step={0.05}
            placeholder="0.00"
            value={minScore}
            onChange={(e) => updateFilter(setMinScore, e.target.value)}
          />
        </div>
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
        {hasFilters && (
          <button
            className="filter-reset"
            onClick={() => {
              setBand("");
              setMinScore("");
              setUserId("");
              setOffset(0);
            }}
          >
            Clear filters
          </button>
        )}
      </div>

      {anomalies.loading && <LoadingBlock label="Ranking sessions" />}
      {anomalies.error && <ErrorBlock message={anomalies.error} />}
      {anomalies.data && anomalies.data.items.length === 0 && (
        <EmptyBlock message="No scored sessions match these filters." />
      )}

      {anomalies.data && anomalies.data.items.length > 0 && (
        <>
          <div className="scroll-x">
            <table className="table table--clickable">
              <thead>
                <tr>
                  <th>Session</th>
                  <th>User</th>
                  <th>Scored</th>
                  <th>Severity</th>
                  <th style={{ width: "12rem" }}>Score</th>
                  <th className="num">Anomaly score</th>
                  <th className="num">Verdict</th>
                  <th>Ground truth</th>
                </tr>
              </thead>
              <tbody>
                {anomalies.data.items.map((a) => (
                  <tr
                    key={a.session_id}
                    {...clickableRowProps(
                      () => navigate(`/anomalies/${a.session_id}`),
                      `View anomaly detail for session ${a.session_id}`,
                    )}
                  >
                    <td className="type-mono">#{a.session_id}</td>
                    <td>{a.username}</td>
                    <td>{formatDateTime(a.scored_at)}</td>
                    <td>
                      <SeverityMarker band={a.band} showLabel={false} />
                    </td>
                    <td>
                      <ScoreScale score={a.anomaly_score} compact />
                    </td>
                    <td className="num">{a.anomaly_score.toFixed(3)}</td>
                    <td className="num">{a.prediction === 1 ? "Flagged" : "Normal"}</td>
                    <td className="hairline-left">
                      {a.ground_truth ? (
                        <span className="badge">{a.ground_truth.scenario_code}</span>
                      ) : (
                        <span className="type-label">&mdash;</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination total={anomalies.data.total} limit={LIMIT} offset={offset} onOffsetChange={setOffset} />
        </>
      )}
    </div>
  );
}
