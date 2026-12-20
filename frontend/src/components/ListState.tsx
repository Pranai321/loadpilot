import type { ReactNode } from "react";

import type { Loaded } from "@/lib/useApiData";

interface ListStateProps<T> {
  state: Loaded<T[]>;
  empty: string;
  children: (items: T[]) => ReactNode;
}

/** Shows loading, an inline error or an empty message; otherwise renders the list. */
export function ListState<T>({ state, empty, children }: ListStateProps<T>) {
  if (state.status === "loading") {
    return <p className="px-5 py-10 text-center text-sm text-slate-400">Loading…</p>;
  }
  if (state.status === "error") {
    return <ErrorMessage message={state.error} className="m-5" />;
  }
  if (state.data.length === 0) {
    return <p className="px-5 py-10 text-center text-sm text-slate-400">{empty}</p>;
  }
  return <>{children(state.data)}</>;
}

export function ErrorMessage({ message, className = "" }: { message: string; className?: string }) {
  return (
    <p
      className={`whitespace-pre-line rounded-xl bg-red-50 px-3 py-2 text-sm text-red-700 ${className}`}
    >
      {message}
    </p>
  );
}
