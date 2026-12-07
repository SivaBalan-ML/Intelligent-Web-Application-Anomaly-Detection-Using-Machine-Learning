import { useNavigate } from "react-router-dom";
import type { RecentSession } from "../api/types";
import { formatDateTime } from "../lib/format";
import { LEVELS } from "../lib/plain";
import "./SessionTimeline.css";

function markerColor(session: RecentSession): string {
  if (session.band === "HIGHLY_UNUSUAL") return "var(--band-high)";
  if (session.band === "SLIGHTLY_UNUSUAL") return "var(--band-slight)";
  if (session.band === "NORMAL") return "var(--band-normal)";
  return "var(--rule-strong)";
}

/**
 * A left-to-right walk through one user's recent sessions - the visual
 * analogue of "compared against their own baseline": each mark is only
 * meaningful relative to its neighbours on this same axis, not to other
 * users' timelines.
 */
export function SessionTimeline({ sessions }: { sessions: RecentSession[] }) {
  const navigate = useNavigate();
  const chronological = [...sessions].sort(
    (a, b) => new Date(a.started_at).getTime() - new Date(b.started_at).getTime(),
  );

  if (chronological.length === 0) {
    return <div className="type-label">No visits yet.</div>;
  }

  return (
    <div className="timeline">
      <div className="timeline__axis" />
      <div className="timeline__marks">
        {chronological.map((s) => {
          const radius = s.anomaly_score != null ? 3 + s.anomaly_score * 4.5 : 3;
          return (
            <button
              key={s.session_id}
              className="timeline__mark"
              title={`${formatDateTime(s.started_at)} · ${s.band ? LEVELS[s.band].word : "Not checked"}`}
              onClick={() => navigate(`/sessions/${s.session_id}`)}
            >
              <svg width="16" height="16" viewBox="0 0 16 16">
                <circle cx="8" cy="8" r={radius} fill={markerColor(s)} />
              </svg>
            </button>
          );
        })}
      </div>
      <div className="timeline__labels">
        <span>{formatDateTime(chronological[0].started_at)}</span>
        <span>{formatDateTime(chronological[chronological.length - 1].started_at)}</span>
      </div>
    </div>
  );
}
