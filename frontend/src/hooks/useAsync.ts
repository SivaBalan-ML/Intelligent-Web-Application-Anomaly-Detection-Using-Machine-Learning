import { useEffect, useRef, useState } from "react";
import { ApiError } from "../api/client";

interface AsyncState<T> {
  data: T | null;
  error: string | null;
  loading: boolean;
}

/**
 * Runs `fetcher` whenever `deps` changes, ignoring results from a stale
 * (superseded) call so fast filter/pagination changes can't race and show
 * the wrong page's data. `fetcher` itself is read from a ref rather than
 * being a dependency, since callers pass a fresh closure every render and
 * `deps` already says precisely when a re-fetch is warranted.
 */
export function useAsync<T>(fetcher: () => Promise<T>, deps: unknown[]): AsyncState<T> {
  const [state, setState] = useState<AsyncState<T>>({
    data: null,
    error: null,
    loading: true,
  });
  const requestId = useRef(0);
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;

  useEffect(() => {
    const id = ++requestId.current;
    setState((prev) => ({ ...prev, loading: true, error: null }));
    fetcherRef
      .current()
      .then((data) => {
        if (requestId.current === id) setState({ data, error: null, loading: false });
      })
      .catch((err: unknown) => {
        if (requestId.current === id) {
          const message =
            err instanceof ApiError
              ? err.message
              : "We cannot load this right now. Please check that the app’s server is running, then refresh the page.";
          setState({ data: null, error: message, loading: false });
        }
      });
    // `deps` is the caller-declared re-fetch signal; `fetcherRef` is stable.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  return state;
}
