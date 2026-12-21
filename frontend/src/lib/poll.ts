/** How often the review queue, the open email and the dashboard refresh. */
export const REFRESH_MS = 3000;

interface PollOptions<T> {
  load: () => Promise<T>;
  onData: (data: T) => void;
  onError: (err: unknown) => void;
  /** Without it, `load` runs once. */
  refreshMs?: number;
}

/**
 * Runs `load` now, then again `refreshMs` after each response, so requests never overlap.
 * Returns a function that stops it and ignores a response that is still on its way.
 */
export function startPolling<T>({ load, onData, onError, refreshMs }: PollOptions<T>): () => void {
  let stopped = false;
  let timer: ReturnType<typeof setTimeout> | undefined;

  function scheduleNext() {
    if (!stopped && refreshMs !== undefined) timer = setTimeout(run, refreshMs);
  }

  function run() {
    load()
      .then(
        (data) => {
          if (!stopped) onData(data);
        },
        (err: unknown) => {
          if (!stopped) onError(err);
        },
      )
      .finally(scheduleNext);
  }

  run();
  return () => {
    stopped = true;
    clearTimeout(timer);
  };
}
