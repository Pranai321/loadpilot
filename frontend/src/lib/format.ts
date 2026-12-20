import type { Decision } from "./types";

const USD = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });

/** Rates arrive as decimal strings, e.g. "1850.00". */
export function formatMoney(value: string | null): string {
  return value === null ? "—" : USD.format(Number(value));
}

/** A date-only value like "2026-01-15", shown without a timezone shift. */
export function formatDate(value: string): string {
  return new Date(`${value}T00:00:00`).toLocaleDateString(undefined, { dateStyle: "medium" });
}

export const DECISION_LABELS: Record<Decision, string> = {
  accept: "Accept",
  counter: "Counter",
  decline: "Decline",
};

export function errorMessage(err: unknown, fallback = "Something went wrong."): string {
  return err instanceof Error ? err.message : fallback;
}
