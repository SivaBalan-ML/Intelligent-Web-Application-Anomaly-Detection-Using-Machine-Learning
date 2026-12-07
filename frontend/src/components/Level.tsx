import type { ReactNode } from "react";
import type { Band } from "../api/types";
import { LEVELS, outOf100 } from "../lib/plain";

export function LevelTag({ band }: { band: Band | null }) {
  if (!band) return <span className="badge">Not checked yet</span>;
  const level = LEVELS[band];
  return <span className={`tag tag--${level.tone}`}>{level.word}</span>;
}

/** A 0–100 bar with the number beside it. */
export function Meter({ score, band }: { score: number | null; band: Band | null }) {
  if (score === null || !band) return <span className="panel__note">—</span>;
  return (
    <span className="meter" title={`Stranger than ${outOf100(score)} of every 100 visits`}>
      <span className="meter__track">
        <span className={`meter__fill meter__fill--${LEVELS[band].tone}`} style={{ width: `${score * 100}%` }} />
      </span>
      <span className="meter__number">{outOf100(score)}</span>
    </span>
  );
}

/** Extra numbers for people who want them; closed unless asked for. */
export function Details({ title = "Show technical details", children }: { title?: string; children: ReactNode }) {
  return (
    <details className="more">
      <summary>{title}</summary>
      <div className="more__body">{children}</div>
    </details>
  );
}
