import { Link, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import type { AnomalyListItem } from "../api/types";
import { useAsync } from "../hooks/useAsync";
import { BandDistribution } from "../components/BandDistribution";
import { BehavioralField } from "../components/BehavioralField";
import { DetectionPipeline } from "../components/DetectionPipeline";
import { SeverityMarker } from "../components/SeverityMarker";
import { ScoreScale } from "../components/ScoreScale";
import { LoadingBlock, ErrorBlock, EmptyBlock } from "../components/StateBlock";
import { formatCount, formatDateTime, formatPercent } from "../lib/format";
import { clickableRowProps } from "../lib/a11y";
import "./Overview.css";

/** The API caps a page at 200; that is the widest single sample available. */
const SAMPLE_SIZE = 200;
const RECENT_SHOWN = 6;
const SCENARIOS_SHOWN = 12;

interface Capability {
  label: string;
  tone: "indigo" | "high";
  /** A real route, for the three capabilities that have a dedicated page. */
  to?: string;
  /** A same-page anchor, for the three that live in an Overview section. */
  href?: string;
}

/**
 * Every entry is a real link - three to their own page, three to the
 * Overview section that actually covers them. None of these are inert
 * labels standing in for functionality that doesn't exist.
 */
const CAPABILITIES: Capability[] = [
  { label: "Behavioral Baselines", tone: "indigo", href: "#how-it-works" },
  { label: "Session Analysis", tone: "indigo", to: "/sessions" },
  { label: "User Profiles", tone: "indigo", to: "/users" },
  { label: "Anomaly Scoring", tone: "high", to: "/anomalies" },
  { label: "Detection History", tone: "high", href: "#recent-detections" },
  { label: "Behavioral Deviations", tone: "high", href: "#deviations" },
];

interface ScenarioTally {
  code: string;
  name: string;
  count: number;
  topScore: number;
}

/**
 * Groups the sampled detections by their scenario label.
 *
 * The label is evaluation ground truth, never a model input - so this is a
 * summary of what the detector surfaced, checked against the answer key
 * afterwards. It is not a list of things the model was told to look for.
 */
function tallyScenarios(items: AnomalyListItem[]): ScenarioTally[] {
  const byCode = new Map<string, ScenarioTally>();
  for (const item of items) {
    if (!item.ground_truth) continue;
    const { scenario_code, scenario_name } = item.ground_truth;
    const existing = byCode.get(scenario_code);
    if (existing) {
      existing.count += 1;
      existing.topScore = Math.max(existing.topScore, item.anomaly_score);
    } else {
      byCode.set(scenario_code, {
        code: scenario_code,
        name: scenario_name,
        count: 1,
        topScore: item.anomaly_score,
      });
    }
  }
  return [...byCode.values()].sort((a, b) => b.count - a.count || a.code.localeCompare(b.code));
}

/** Most recently started sessions among the sampled detections. */
function mostRecent(items: AnomalyListItem[]): AnomalyListItem[] {
  return [...items]
    .filter((item) => item.band !== "NORMAL")
    .sort((a, b) => new Date(b.started_at).getTime() - new Date(a.started_at).getTime())
    .slice(0, RECENT_SHOWN);
}

export function Overview() {
  const summary = useAsync(() => api.summary(), []);
  // One sample serves both the recent-detection list and the scenario tally.
  const sample = useAsync(() => api.listAnomalies({ limit: SAMPLE_SIZE, offset: 0 }), []);
  const navigate = useNavigate();

  const items = sample.data?.items ?? [];
  const recent = mostRecent(items);
  const scenarios = tallyScenarios(items);

  return (
    <div className="overview">
      {/* ---------------------------------------------------------------- */}
      {/* 1 — Hero                                                         */}
      {/* ---------------------------------------------------------------- */}
      <section className="hero">
        <div className="hero__content">
          <span className="type-label hero__eyebrow">
            <i className="hero__eyebrow-dot" />
            Web application behavioral anomaly detection
          </span>
          <h1 className="hero__title">
            Behavior that <span className="hero__highlight">breaks</span> from a user's own
            baseline.
          </h1>
          <p className="hero__lede">
            Deviance learns what ordinary looks like for each person using an application, then
            scores every session against that person's own history. A quiet user doing twice their
            usual work is worth a look. A heavy user doing the same is not. No fixed thresholds, no
            comparison between users.
          </p>
          <div className="hero__actions">
            <Link to="/anomalies" className="btn btn--primary">
              Explore anomalies
            </Link>
            <Link to="/sessions" className="btn btn--outline">
              Browse sessions
            </Link>
          </div>

          <nav className="capability-strip" aria-label="Deviance capabilities">
            {CAPABILITIES.map((c) =>
              c.to ? (
                <Link key={c.label} to={c.to} className="capability-strip__item">
                  <i className={`capability-strip__dot capability-strip__dot--${c.tone}`} />
                  {c.label}
                </Link>
              ) : (
                <a key={c.label} href={c.href} className="capability-strip__item">
                  <i className={`capability-strip__dot capability-strip__dot--${c.tone}`} />
                  {c.label}
                </a>
              ),
            )}
          </nav>
        </div>

        <div className="product-window">
          <div className="product-window__chrome">
            <span className="product-window__dots" aria-hidden="true">
              <i className="product-window__dot product-window__dot--normal" />
              <i className="product-window__dot product-window__dot--slight" />
              <i className="product-window__dot product-window__dot--high" />
            </span>
            <span className="product-window__path type-mono">
              deviance / overview / behavioral&#8209;field
            </span>
            {summary.data?.model_version && (
              <span className="product-window__tag type-mono">{summary.data.model_version}</span>
            )}
          </div>

          <div className="product-window__body">
            <figure className="hero__figure">
              <BehavioralField />
              <figcaption className="hero__legend">
                <span className="hero__legend-item type-label">
                  <i className="hero__swatch hero__swatch--normal" /> Normal behavior
                </span>
                <span className="hero__legend-item type-label">
                  <i className="hero__swatch hero__swatch--current" /> Current session
                </span>
                <span className="hero__legend-item type-label">
                  <i className="hero__swatch hero__swatch--deviation" /> Deviation
                </span>
              </figcaption>
            </figure>

            <aside className="product-window__aside band--invert">
              <span className="type-label">Live detection</span>
              <div className="product-window__stat">
                <span className="product-window__stat-value type-metric">
                  {summary.data ? formatCount(summary.data.total_anomalies) : "—"}
                </span>
                <span className="type-label">Flagged anomalies</span>
              </div>
              <div className="product-window__stat">
                <span className="product-window__stat-value type-metric">
                  {summary.data ? formatPercent(summary.data.anomaly_rate) : "—"}
                </span>
                <span className="type-label">Anomaly rate</span>
              </div>
              {summary.data && (
                <div className="product-window__preview">
                  <BandDistribution counts={summary.data.band_counts} compact />
                </div>
              )}
            </aside>
          </div>
        </div>
      </section>

      {/* ---------------------------------------------------------------- */}
      {/* 2 — Product snapshot                                             */}
      {/* ---------------------------------------------------------------- */}
      <section className="section">
        <div className="section__head">
          <h2 className="section__title">What Deviance is watching</h2>
          <p className="section__note">Live figures from the running system.</p>
        </div>

        {summary.loading && <LoadingBlock label="Loading summary" />}
        {summary.error && <ErrorBlock message={summary.error} />}

        {summary.data && (
          <div className="snapshot">
            <div className="snapshot__cell">
              <span className="snapshot__value type-metric">
                {formatCount(summary.data.total_users)}
              </span>
              <span className="snapshot__label type-label">Users</span>
              <p className="snapshot__note">
                Each one carries an independently maintained behavioral baseline.
              </p>
            </div>
            <div className="snapshot__cell">
              <span className="snapshot__value type-metric">
                {formatCount(summary.data.total_sessions)}
              </span>
              <span className="snapshot__label type-label">Sessions</span>
              <p className="snapshot__note">
                Reconstructed from the raw activity stream and closed on idle timeout.
              </p>
            </div>
            <div className="snapshot__cell">
              <span className="snapshot__value type-metric">
                {formatCount(summary.data.total_activities)}
              </span>
              <span className="snapshot__label type-label">Activities</span>
              <p className="snapshot__note">
                Page views, downloads, failed logins and the timing between them.
              </p>
            </div>
            <div className="snapshot__cell">
              <span className="snapshot__value type-metric">
                {formatCount(summary.data.total_scored_sessions)}
              </span>
              <span className="snapshot__label type-label">Scored sessions</span>
              <p className="snapshot__note">
                Scored offline against a frozen model artifact, never re-fit per session.
              </p>
            </div>
          </div>
        )}
      </section>

      {/* ---------------------------------------------------------------- */}
      {/* 3 — Detection output                                             */}
      {/* ---------------------------------------------------------------- */}
      {summary.data && (
        <section className="band band--invert">
          <div className="section__head">
            <h2 className="section__title">What it found</h2>
            {summary.data.model_version && (
              <p className="section__note type-mono">{summary.data.model_version}</p>
            )}
          </div>

          <div className="verdict">
            <div className="verdict__figure">
              <span className="verdict__value type-metric">
                {formatCount(summary.data.total_anomalies)}
              </span>
              <span className="verdict__label type-label">Flagged anomalies</span>
            </div>
            <div className="verdict__figure">
              <span className="verdict__value type-metric">
                {formatPercent(summary.data.anomaly_rate)}
              </span>
              <span className="verdict__label type-label">Anomaly rate</span>
            </div>
            <p className="verdict__note">
              A flag is an invitation to look, not a verdict. It says this session sits far from
              what this particular user normally does &mdash; nothing about intent.
            </p>
          </div>

          <div className="verdict__bands">
            <span className="type-label verdict__bands-label">Band distribution</span>
            <BandDistribution counts={summary.data.band_counts} />
          </div>
        </section>
      )}

      {/* ---------------------------------------------------------------- */}
      {/* 4 — How it works                                                 */}
      {/* ---------------------------------------------------------------- */}
      <section className="section" id="how-it-works">
        <div className="section__head">
          <h2 className="section__title">How a score is produced</h2>
          <p className="section__note">Every session takes the same five steps.</p>
        </div>
        <DetectionPipeline modelVersion={summary.data?.model_version} />
      </section>

      {/* ---------------------------------------------------------------- */}
      {/* 5 — Recent detections                                            */}
      {/* ---------------------------------------------------------------- */}
      <section className="section" id="recent-detections">
        <div className="section__head">
          <h2 className="section__title">Recent detections</h2>
          <p className="section__note">
            The latest sessions among the {SAMPLE_SIZE} highest-scoring in the corpus.
          </p>
        </div>

        {sample.loading && <LoadingBlock label="Loading detections" />}
        {sample.error && <ErrorBlock message={sample.error} />}
        {sample.data && recent.length === 0 && (
          <EmptyBlock message="No sessions have been scored yet. Run scripts/evaluate_detector.py." />
        )}

        {recent.length > 0 && (
          <div className="scroll-x">
            <table className="table table--clickable">
              <thead>
                <tr>
                  <th>Session</th>
                  <th>User</th>
                  <th>Started</th>
                  <th>Severity</th>
                  <th className="col-scale" style={{ width: "12rem" }}>
                    Score
                  </th>
                  <th className="num">Anomaly score</th>
                </tr>
              </thead>
              <tbody>
                {recent.map((a) => (
                  <tr
                    key={a.session_id}
                    {...clickableRowProps(
                      () => navigate(`/sessions/${a.session_id}`),
                      `View session ${a.session_id} detail`,
                    )}
                  >
                    <td className="type-mono">#{a.session_id}</td>
                    <td>
                      {a.username} <span className="type-label">{a.persona}</span>
                    </td>
                    <td>{formatDateTime(a.started_at)}</td>
                    <td>
                      <SeverityMarker band={a.band} showLabel={false} />
                    </td>
                    <td className="col-scale">
                      <ScoreScale score={a.anomaly_score} compact />
                    </td>
                    <td className="num">{a.anomaly_score.toFixed(3)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* ---------------------------------------------------------------- */}
      {/* 6 — Deviation types surfaced                                     */}
      {/* ---------------------------------------------------------------- */}
      {scenarios.length > 0 && (
        <section className="section" id="deviations">
          <div className="section__head">
            <h2 className="section__title">Deviations it surfaced</h2>
            <p className="section__note">
              Ground-truth labels attached by the data generator, matched to the detector's
              highest-scoring sessions <em>after</em> scoring. The model never saw them.
            </p>
          </div>

          <ul className="scenarios">
            {scenarios.slice(0, SCENARIOS_SHOWN).map((s) => (
              <li className="scenario" key={s.code}>
                <span className="scenario__code type-mono">{s.code}</span>
                <span className="scenario__name">{s.name}</span>
                <span className="scenario__count type-mono">
                  {s.count}
                  <span className="scenario__count-unit"> sessions</span>
                </span>
              </li>
            ))}
          </ul>

          {scenarios.length > SCENARIOS_SHOWN && (
            <p className="section__note scenarios__more">
              + {scenarios.length - SCENARIOS_SHOWN} further deviation types in this sample.
            </p>
          )}
        </section>
      )}
    </div>
  );
}
