import { useCallback, useEffect, useState } from "react";

import { errorMessage } from "./format";
import { startPolling } from "./poll";

export type Loaded<T> =
  | { status: "loading" }
  | { status: "error"; error: string }
  | { status: "ready"; data: T };

interface Result<T> {
  load: () => Promise<T>;
  value: Loaded<T>;
}

const LOADING = { status: "loading" } as const;

/**
 * Runs `load` and tracks its result. Pass a function from useCallback: a new function
 * means a new query and shows loading again. `reload` re-runs the same query and keeps
 * showing the old data until the new data arrives. With `refreshMs` the query also re-runs
 * in the background; if that fails, the old data stays and the next refresh tries again.
 */
export function useApiData<T>(
  load: () => Promise<T>,
  refreshMs?: number,
): [Loaded<T>, () => void] {
  const [version, setVersion] = useState(0);
  const [result, setResult] = useState<Result<T> | null>(null);

  useEffect(() => {
    return startPolling({
      load,
      refreshMs,
      onData: (data) => setResult({ load, value: { status: "ready", data } }),
      onError: (err) =>
        setResult((current) => {
          const hasData = current?.load === load && current.value.status === "ready";
          if (refreshMs !== undefined && hasData) return current;
          return { load, value: { status: "error", error: errorMessage(err) } };
        }),
    });
  }, [load, refreshMs, version]);

  const reload = useCallback(() => setVersion((count) => count + 1), []);
  return [result !== null && result.load === load ? result.value : LOADING, reload];
}
