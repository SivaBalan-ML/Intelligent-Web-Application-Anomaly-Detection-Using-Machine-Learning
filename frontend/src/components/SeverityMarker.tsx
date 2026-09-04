import type { Band } from "../api/types";
import "./SeverityMarker.css";

const LABEL: Record<Band, string> = {
  NORMAL: "Normal",
  SLIGHTLY_UNUSUAL: "Slightly unusual",
  HIGHLY_UNUSUAL: "Highly unusual",
};

/**
 * The glyph shape encodes severity, not just color, so the signal survives
 * grayscale printing and isn't purely color-dependent for accessibility:
 * a flush dash for normal, a diamond for slight deviation, a filled square
 * for high deviation - escalating in geometric weight.
 */
function Glyph({ band }: { band: Band }) {
  if (band === "HIGHLY_UNUSUAL") {
    return (
      <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true">
        <rect x="0.5" y="0.5" width="9" height="9" />
      </svg>
    );
  }
  if (band === "SLIGHTLY_UNUSUAL") {
    return (
      <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true">
        <path d="M5 0.5 L9.5 5 L5 9.5 L0.5 5 Z" />
      </svg>
    );
  }
  return (
    <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true">
      <rect x="0.5" y="4" width="9" height="2" />
    </svg>
  );
}

export function SeverityMarker({
  band,
  showLabel = true,
}: {
  band: Band;
  showLabel?: boolean;
}) {
  return (
    <span
      className={`severity severity--${band.toLowerCase()}`}
      aria-label={LABEL[band]}
      title={LABEL[band]}
    >
      <Glyph band={band} />
      {showLabel && <span className="severity__label">{LABEL[band]}</span>}
    </span>
  );
}
