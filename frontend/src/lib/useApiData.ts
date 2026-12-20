import { useCallback, useEffect, useState } from "react";

import { errorMessage } from "./format";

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
 * showing the old data until the new data arrives.
 */
export function useApiData<T>(load: () => Promise<T>): [Loaded<T>, () => void] {
  const [version, setVersion] = useState(0);
  const [result, setResult] = useState<Result<T> | null>(null);

  useEffect(() => {
    let cancelled = false;
    load().then(
      (data) => {
        if (!cancelled) setResult({ load, value: { status: "ready", data } });
      },
      (err: unknown) => {
        if (!cancelled) setResult({ load, value: { status: "error", error: errorMessage(err) } });
      },
    );
    return () => {
      cancelled = true;
    };
  }, [load, version]);

  const reload = useCallback(() => setVersion((count) => count + 1), []);
  return [result !== null && result.load === load ? result.value : LOADING, reload];
}
