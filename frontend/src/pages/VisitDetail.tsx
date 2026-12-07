import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { api } from "../api/client";
import { insights } from "../api/insights";
import { useAsync } from "../hooks/useAsync";
import { Details } from "../components/Level";
import { FeatureVector } from "../components/FeatureVector";
import { WhatChanged } from "../components/WhatChanged";
import { ErrorBlock, LoadingBlock } from "../components/StateBlock";
import { formatDateTime, formatDuration } from "../lib/format";
import { LEVELS, NO_CLEAR_REASON, outOf100, personName, reasons } from "../lib/plain";

export function VisitDetail() {
  const id = Number(useParams().sessionId);
  const navigate = useNavigate();
  const fromLink = useLocation().key !== "default";
  const result = useAsync(
    () => Promise.all([api.getSession(id), insights.comparison(id)]),
    [id],
  );

  const back = fromLink ? (
    <button className="back" onClick={() => navigate(-1)}>← Go back</button>
  ) : (
    <Link className="back" to="/anomalies">← All strange visits</Link>
  );

  if (result.loading) return <div>{back}<LoadingBlock label="Opening the visit" /></div>;
  if (result.error || !result.data) {
    return <div>{back}<ErrorBlock message={result.error ?? "Visit not found"} /></div>;
  }

  const [visit, comparison] = result.data;
  const level = visit.band ? LEVELS[visit.band] : null;
  const why = reasons(comparison, visit.features);
  const strange = visit.band !== null && visit.band !== "NORMAL";

  return (
    <div>
      {back}
      <header className="page-header">
        <div>
          <h1 className="page-header__title">{personName(visit.username)}’s visit</h1>
          <p className="page-header__subtitle">
            {formatDateTime(visit.started_at)} · stayed {formatDuration(visit.duration_minutes)} ·{" "}
            {visit.activity_count} clicks and actions
          </p>
        </div>
        <Link to={`/users/${visit.user_id}`} className="button page-header__aside">
          See this person’s other visits
        </Link>
      </header>

      <section className={`panel verdict verdict--${level?.tone ?? "normal"}`}>
        <div className="panel__body">
          <h2>{level?.sentence ?? "This visit has not been checked yet."}</h2>
          {visit.anomaly_score !== null && (
            <p>
              It is stranger than <strong>{outOf100(visit.anomaly_score)} out of every 100</strong> visits.
            </p>
          )}
        </div>
      </section>

      <div className="grid grid--wide-left">
        <section className="panel">
          <div className="panel__header">
            <h2 className="panel__title">{strange ? "Why it looks strange" : "What was different"}</h2>
          </div>
          <div className="panel__body">
            {why.length > 0 ? (
              <ul className="reasons">{why.map((r) => <li key={r}>{r}</li>)}</ul>
            ) : (
              <p>{strange ? NO_CLEAR_REASON : "Nothing important. It was much like this person’s other visits."}</p>
            )}
          </div>
        </section>
        <section className="panel">
          <div className="panel__header"><h2 className="panel__title">What should you do?</h2></div>
          <div className="panel__body">
            <p>
              {strange
                ? "Ask the person if this was really them. If they say no, ask them to change their password."
                : "Nothing. This visit does not need your attention."}
            </p>
            {strange && <p className="callout">Strange does not mean bad. There may be a good reason.</p>}
          </div>
        </section>
      </div>

      <Details title="Show technical details (for your teacher)">
        <WhatChanged sessionId={id} />
        {visit.anomaly_score !== null && (
          <p className="callout">
            Calibrated anomaly score: {visit.anomaly_score.toFixed(4)} · Session #{id}
          </p>
        )}
        {visit.features && (
          <section className="panel">
            <div className="panel__header"><h2 className="panel__title">All 32 features</h2></div>
            <div className="panel__body panel__body--flush"><FeatureVector features={visit.features} /></div>
          </section>
        )}
        {visit.ground_truth && (
          <div className="ground-truth">
            <strong>Test answer (the computer did not see this):</strong>{" "}
            {visit.ground_truth.scenario_code} {visit.ground_truth.scenario_name}
          </div>
        )}
      </Details>
    </div>
  );
}
