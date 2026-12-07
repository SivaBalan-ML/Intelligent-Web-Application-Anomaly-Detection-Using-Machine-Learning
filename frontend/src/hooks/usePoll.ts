import { useEffect, useRef, useState } from "react";

/** Asks again every `ms` milliseconds, waiting for each answer before the next. */
export function usePoll<T>(fetcher: () => Promise<T>, ms: number) {
  const [data, setData] = useState<T | null>(null);
  const [failed, setFailed] = useState(false);
  const latest = useRef(fetcher);

  useEffect(() => {
    latest.current = fetcher;
  });

  useEffect(() => {
    let stopped = false;
    let timer = 0;
    const ask = async () => {
      try {
        const answer = await latest.current();
        if (stopped) return;
        setData(answer);
        setFailed(false);
      } catch {
        if (stopped) return;
        setFailed(true);
      }
      timer = window.setTimeout(ask, ms);
    };
    ask();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, [ms]);

  return { data, failed };
}
