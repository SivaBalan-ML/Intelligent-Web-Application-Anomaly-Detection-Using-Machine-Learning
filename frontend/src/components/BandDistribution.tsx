import type { Band } from "../api/types";
import { SeverityMarker } from "./SeverityMarker";
import "./BandDistribution.css";

const ORDER: Band[] = ["NORMAL", "SLIGHTLY_UNUSUAL", "HIGHLY_UNUSUAL"];

export function BandDistribution({
  counts,
  compact = false,
}: {
  counts: Record<string, number>;
  /** Bar only, no legend - for use as a preview inside a smaller panel. */
  compact?: boolean;
}) {
  const total = ORDER.reduce((sum, band) => sum + (counts[band] ?? 0), 0);

  if (total === 0) {
    return <div className="type-label">No scored sessions yet.</div>;
  }

  const bar = (
    <div className={`band-dist__bar ${compact ? "band-dist__bar--compact" : ""}`}>
      {ORDER.map((band) => {
        const n = counts[band] ?? 0;
        if (n === 0) return null;
        return (
          <div
            key={band}
            className={`band-dist__segment band-dist__segment--${band.toLowerCase()}`}
            style={{ width: `${(n / total) * 100}%` }}
            title={`${band}: ${n}`}
          />
        );
      })}
    </div>
  );

  if (compact) {
    return <div className="band-dist band-dist--compact">{bar}</div>;
  }

  return (
    <div className="band-dist">
      {bar}
      <div className="band-dist__legend">
        {ORDER.map((band) => (
          <div key={band} className="band-dist__legend-item">
            <SeverityMarker band={band} />
            <span className="type-mono band-dist__count">
              {(counts[band] ?? 0).toLocaleString()}
            </span>
            <span className="band-dist__pct">
              {(((counts[band] ?? 0) / total) * 100).toFixed(1)}%
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}
