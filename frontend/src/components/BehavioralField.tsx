/**
 * The hero's figure - the product's central claim, drawn.
 *
 * Reads left to right in three stages: ordinary sessions moving inside a
 * baseline corridor (neutral ink), the current session tracking that
 * corridor (the indigo analytical accent - reserved for "being analyzed",
 * never for severity), and the point where it breaks out - marked with the
 * same filled square `SeverityMarker` uses for HIGHLY_UNUSUAL, in the same
 * severity accent colour.
 *
 * The space above the corridor is left open on purpose: that gap is the
 * deviation, and the "current session" annotation sits inside it rather
 * than below the axis, so the empty region reads as headroom being crossed
 * instead of as unused canvas.
 *
 * The traces are illustrative, not sampled from the API. That is deliberate:
 * mixing a real score into an invented shape would imply the whole figure is
 * data. Every real number on this page lives in a section of its own.
 *
 * Hidden from assistive tech - the surrounding prose and the HTML legend
 * already state the same thing in words.
 */
export function BehavioralField() {
  return (
    <svg
      className="behavioral-field"
      viewBox="0 0 960 230"
      preserveAspectRatio="xMidYMid meet"
      aria-hidden="true"
      focusable="false"
    >
      {/* The baseline corridor: where this user's ordinary sessions live.
          Tinted with the analytical accent rather than a plain neutral
          fill, since this whole band is the thing being analyzed. */}
      <rect x="0" y="140" width="960" height="60" fill="var(--ov-indigo-bg, var(--paper-raised))" />
      <line x1="0" y1="140" x2="960" y2="140" stroke="var(--rule-strong)" strokeWidth="1" opacity="0.6" />
      <line x1="0" y1="200" x2="960" y2="200" stroke="var(--rule-strong)" strokeWidth="1" opacity="0.6" />

      {/* Ordinary sessions - low amplitude, low contrast, all inside the corridor */}
      <g stroke="var(--ink)" strokeWidth="1" fill="none" opacity="0.24">
        <path d="M0,152 C110,147 230,156 350,149 C470,143 590,152 710,146 C830,141 900,149 960,144" />
        <path d="M0,161 C100,157 220,164 330,160 C450,157 570,164 690,159 C810,155 900,162 960,158" />
        <path d="M0,170 C120,164 240,176 360,169 C480,162 600,174 720,167 C840,161 900,171 960,166" />
        <path d="M0,179 C120,187 240,172 360,181 C480,189 600,175 720,183 C840,191 910,178 960,185" />
        <path d="M0,188 C130,194 260,181 390,190 C520,197 650,183 780,192 C860,187 920,194 960,189" />
        <path d="M0,195 C140,190 260,199 390,193 C520,188 640,197 760,192 C860,188 920,196 960,191" />
      </g>

      {/* The current session: inside the corridor, then out of it */}
      <path
        d="M0,180 C120,176 240,184 360,178 C450,174 495,170 540,161 C600,148 650,122 710,95 C770,68 840,50 895,40"
        fill="none"
        stroke="var(--ov-indigo, var(--ink-soft))"
        strokeWidth="2"
        opacity="0.85"
      />
      <g fill="var(--ov-indigo, var(--ink-soft))" opacity="0.85">
        {[
          [60, 179],
          [220, 182],
          [380, 177],
          [540, 161],
          [700, 99],
          [860, 47],
        ].map(([cx, cy]) => (
          <circle key={cx} cx={cx} cy={cy} r="3" />
        ))}
      </g>

      {/* The moment of deviation - the only saturated mark in the figure */}
      <line
        x1="895"
        y1="50"
        x2="895"
        y2="218"
        stroke="var(--rule-strong)"
        strokeWidth="1"
        strokeDasharray="2,4"
        opacity="0.6"
      />
      <rect x="890" y="35" width="10" height="10" fill="var(--band-high)" />

      {/* Time axis */}
      <line x1="0" y1="218" x2="960" y2="218" stroke="var(--rule)" strokeWidth="1" />
      <g stroke="var(--rule)" strokeWidth="1">
        {[0, 120, 240, 360, 480, 600, 720, 840, 960].map((x) => (
          <line key={x} x1={x} y1="215" x2={x} y2="221" />
        ))}
      </g>

      {/* Stage annotations. Hidden below the mobile breakpoint, where the SVG
          scales down far enough to make them unreadable - the HTML legend
          carries the same three stages there instead. */}
      <g className="behavioral-field__labels">
        <line x1="6" y1="140" x2="6" y2="200" stroke="var(--rule-strong)" strokeWidth="1" />
        <text x="6" y="130">Normal behavior</text>

        <text x="300" y="105" className="behavioral-field__label--current">
          Current session
        </text>
        <line
          x1="300"
          y1="113"
          x2="300"
          y2="175"
          stroke="var(--rule-strong)"
          strokeWidth="1"
          opacity="0.7"
        />

        <text x="906" y="24" textAnchor="end" className="behavioral-field__label--deviation">
          Deviation
        </text>
      </g>
    </svg>
  );
}
