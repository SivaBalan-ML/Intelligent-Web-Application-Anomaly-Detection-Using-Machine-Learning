import { useEffect, useState } from "react";
import { live, type LiveVisitor } from "../api/live";

const EVERY_MS = 3500;
const KEEP = 40;

export interface Arrival extends LiveVisitor {
  key: number;
  arrived: string;
}

interface Watch {
  visitors: Arrival[]; // newest first
  checked: number;
  slight: number;
  high: number;
}

/** Kept outside the component so the watch carries on after visiting another page. */
let memory: Watch = { visitors: [], checked: 0, slight: 0, high: 0 };
let nextKey = 1;

function remember(visitor: LiveVisitor): Watch {
  const arrival = {
    ...visitor,
    key: nextKey++,
    arrived: new Date().toLocaleTimeString("en-US"),
  };
  memory = {
    visitors: [arrival, ...memory.visitors].slice(0, KEEP),
    checked: memory.checked + 1,
    slight: memory.slight + (visitor.band === "SLIGHTLY_UNUSUAL" ? 1 : 0),
    high: memory.high + (visitor.band === "HIGHLY_UNUSUAL" ? 1 : 0),
  };
  return memory;
}

export function useLiveVisitors(paused: boolean) {
  const [watch, setWatch] = useState(memory);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (paused) return;
    let stopped = false;
    let timer = 0;
    const next = async () => {
      try {
        const visitor = await live.visit();
        if (stopped) return;
        setWatch(remember(visitor));
        setError(null);
      } catch {
        if (stopped) return;
        setError("The live watch cannot reach the app’s server. It will keep trying.");
      }
      timer = window.setTimeout(next, EVERY_MS);
    };
    next();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, [paused]);

  return { ...watch, error };
}
