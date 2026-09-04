import "./ScoreScale.css";

const THRESHOLDS = [
  { at: 0.8, label: "0.80" },
  { at: 0.95, label: "0.95" },
];

/**
 * A printed-instrument style 0-1 axis for `anomaly_score`, with the two
 * band cutoffs (0.80 / 0.95, see scripts/evaluate_detector.py) marked as
 * fixed ticks. Showing the actual cutoffs next to the actual score makes
 * the banding mechanism legible instead of hiding it behind a color chip.
 */
export function ScoreScale({ score, compact = false }: { score: number; compact?: boolean }) {
  const pct = Math.max(0, Math.min(1, score)) * 100;
  const severity =
    score >= 0.95 ? "highly_unusual" : score >= 0.8 ? "slightly_unusual" : "normal";

  return (
    <div className={`score-scale ${compact ? "score-scale--compact" : ""}`}>
      <div className="score-scale__track">
        <div className="score-scale__zone score-scale__zone--slight" style={{ left: "80%", width: "15%" }} />
        <div className="score-scale__zone score-scale__zone--high" style={{ left: "95%", width: "5%" }} />
        {THRESHOLDS.map((t) => (
          <div key={t.at} className="score-scale__threshold" style={{ left: `${t.at * 100}%` }} />
        ))}
        <div
          className={`score-scale__needle score-scale__needle--${severity}`}
          style={{ left: `${pct}%` }}
        />
      </div>
      {!compact && (
        <div className="score-scale__axis">
          <span style={{ left: "0%" }}>0.00</span>
          <span style={{ left: "80%" }}>0.80</span>
          <span style={{ left: "95%" }}>0.95</span>
          <span style={{ left: "100%" }}>1.00</span>
        </div>
      )}
    </div>
  );
}
