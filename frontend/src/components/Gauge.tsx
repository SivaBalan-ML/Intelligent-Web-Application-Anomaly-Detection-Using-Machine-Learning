import type { Band } from "../api/types";
import { LEVELS, outOf100 } from "../lib/plain";
import { CountUp } from "./CountUp";

const ARC = "M 20 110 A 90 90 0 0 1 200 110";

/**
 * The score is a rank, and the two "strange" bands are only the top fifth of
 * it. The dial gives them half its width so the needle's move can be seen.
 */
function dialPosition(score: number) {
  if (score <= 0.8) return (score / 0.8) * 0.5;
  if (score <= 0.95) return 0.5 + ((score - 0.8) / 0.15) * 0.25;
  return 0.75 + ((score - 0.95) / 0.05) * 0.25;
}

export function Gauge({ score, band }: { score: number; band: Band }) {
  const segment = (from: number, length: number, colour: string) => (
    <path
      d={ARC}
      pathLength={100}
      fill="none"
      stroke={colour}
      strokeWidth={18}
      strokeDasharray={`${length} 200`}
      strokeDashoffset={-from}
    />
  );

  return (
    <div className={`gauge gauge--${LEVELS[band].tone}`}>
      <svg viewBox="0 0 220 124" role="img" aria-label={`${LEVELS[band].word}: stranger than ${outOf100(score)} of 100 visits`}>
        {segment(0, 49.4, "var(--band-normal)")}
        {segment(50, 24.4, "#e9a51f")}
        {segment(75, 25, "var(--band-high)")}
        <g className="gauge__needle" style={{ rotate: `${-90 + dialPosition(score) * 180}deg` }}>
          <path d="M 106.5 110 L 110 32 L 113.5 110 Z" fill="var(--ink)" />
        </g>
        <circle cx="110" cy="110" r="9" fill="var(--ink)" />
      </svg>
      <p className="gauge__word">{LEVELS[band].word}</p>
      <p className="gauge__caption">
        Stranger than <strong><CountUp value={outOf100(score)} format={(n) => String(Math.round(n))} /></strong> of every 100 visits
      </p>
    </div>
  );
}
