/**
 * Small hand-built charts. SVG draws the shapes; all text stays in HTML so it
 * never stretches with the plot.
 */
import "./charts.css";

export interface Datum {
  label: string;
  value: number;
  /** Optional right-hand text; defaults to the formatted value. */
  text?: string;
  tone?: "data" | "normal" | "slight" | "high";
}

const fmt = (n: number) => n.toLocaleString("en-US");

export function AreaChart({ points, unit }: { points: { label: string; value: number }[]; unit: string }) {
  if (points.length < 2) return <p className="panel__note">Not enough days to draw a trend.</p>;
  const max = Math.max(...points.map((p) => p.value), 1);
  const xy = points.map((p, i) => [(i / (points.length - 1)) * 1000, 200 - (p.value / max) * 190]);
  const line = xy.map(([x, y], i) => `${i ? "L" : "M"}${x},${y}`).join(" ");
  return (
    <figure className="area">
      <div className="area__peak">{fmt(max)} {unit} on the busiest day</div>
      <svg viewBox="0 0 1000 200" preserveAspectRatio="none" role="img"
        aria-label={`${unit} per day, ${points[0].label} to ${points[points.length - 1].label}`}>
        {[10, 73, 136].map((y) => (
          <line key={y} x1="0" x2="1000" y1={y} y2={y} className="area__grid" />
        ))}
        <path d={`${line} L1000,200 L0,200 Z`} className="area__fill" />
        <path d={line} className="area__line" />
        {points.map((p, i) => (
          <rect key={p.label} x={xy[i][0] - 500 / points.length} width={1000 / points.length}
            y="0" height="200" className="area__hit">
            <title>{`${p.label}: ${fmt(p.value)} ${unit}`}</title>
          </rect>
        ))}
      </svg>
      <figcaption className="axis">
        <span>{points[0].label}</span>
        <span>{points[Math.floor(points.length / 2)].label}</span>
        <span>{points[points.length - 1].label}</span>
      </figcaption>
    </figure>
  );
}

export function Bars({ data, max }: { data: Datum[]; max?: number }) {
  const top = max ?? Math.max(...data.map((d) => d.value), 1);
  return (
    <ul className="bars">
      {data.map((d) => (
        <li key={d.label} className="bars__row">
          <span className="bars__label">{d.label}</span>
          <span className="bars__value">{d.text ?? fmt(d.value)}</span>
          <span className="bars__track">
            <span className={`bars__fill bars__fill--${d.tone ?? "data"}`}
              style={{ width: `${Math.max(0, Math.min(1, d.value / top)) * 100}%` }} />
          </span>
        </li>
      ))}
    </ul>
  );
}

export function Histogram({
  bins,
  cuts,
}: {
  bins: { from: number; to: number; count: number }[];
  cuts: { slight: number | null; high: number | null } | null;
}) {
  const max = Math.max(...bins.map((b) => b.count), 1);
  return (
    <figure className="histo">
      <div className="histo__bars" role="img" aria-label="Number of sessions in each raw anomaly score range">
        {bins.map((b) => {
          const mid = (b.from + b.to) / 2;
          const tone = mid >= (cuts?.high ?? Infinity) ? "high" : mid >= (cuts?.slight ?? Infinity) ? "slight" : "normal";
          return (
            <span key={b.from} className="histo__slot"
              title={`${fmt(b.count)} visits`}>
              <span className={`histo__bar histo__bar--${tone}`}
                style={{ height: `${(b.count / max) * 100}%`, minHeight: b.count ? 3 : 0 }} />
            </span>
          );
        })}
      </div>
      <figcaption className="axis">
        <span>Normal</span>
        <span>Tallest bar: {fmt(max)} visits</span>
        <span>Strange</span>
      </figcaption>
    </figure>
  );
}

export function RocChart({ points }: { points: { fpr: number; tpr: number }[] }) {
  const line = points.map((p, i) => `${i ? "L" : "M"}${p.fpr * 300},${300 - p.tpr * 300}`).join(" ");
  return (
    <figure className="roc">
      <svg viewBox="-2 -2 304 304" role="img" aria-label="ROC curve compared with random guessing">
        <rect x="0" y="0" width="300" height="300" className="roc__frame" />
        <line x1="0" y1="300" x2="300" y2="0" className="roc__guess" />
        <path d={`${line} L300,300 Z`} className="roc__fill" />
        <path d={line} className="roc__line" />
      </svg>
      <figcaption className="axis">
        <span>Up: true positive rate · Right: false positive rate</span>
        <span>Dashed line = guessing</span>
      </figcaption>
    </figure>
  );
}
