import { useEffect, useState } from "react";

const DURATION = 900;

/** Counts a figure up from zero once, then shows exactly `value`. */
export function CountUp({ value, format }: { value: number; format: (n: number) => string }) {
  const [progress, setProgress] = useState(() =>
    document.hidden || window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 1 : 0,
  );

  useEffect(() => {
    let frame = 0;
    const start = performance.now();
    const step = (now: number) => {
      const t = Math.min(1, Math.max(0, (now - start) / DURATION));
      setProgress(t);
      if (t < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    // Frames pause in background tabs; never leave a half-counted number behind.
    const done = window.setTimeout(() => setProgress(1), DURATION + 200);
    return () => {
      cancelAnimationFrame(frame);
      window.clearTimeout(done);
    };
  }, []);

  const eased = 1 - (1 - progress) ** 3;
  const whole = Number.isInteger(value);
  const shown = progress >= 1 ? value : whole ? Math.round(value * eased) : value * eased;
  return <span aria-label={format(value)}>{format(shown)}</span>;
}
