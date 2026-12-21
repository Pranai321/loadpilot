import type { EmailStatus, LoadStatus } from "@/lib/types";

const STYLES: Record<EmailStatus, string> = {
  needs_review: "bg-amber-100 text-amber-800",
  drafted: "bg-blue-100 text-blue-800",
  pending: "bg-slate-100 text-slate-700",
  approved: "bg-emerald-100 text-emerald-800",
  rejected: "bg-red-100 text-red-700",
  auto_replied: "bg-violet-100 text-violet-800",
};

export const STATUS_LABELS: Record<EmailStatus, string> = {
  needs_review: "Needs review",
  drafted: "Drafted",
  pending: "Pending",
  approved: "Approved",
  rejected: "Rejected",
  auto_replied: "Auto-replied",
};

/** The carrier replied STOP to a load offer. */
export function OptedOutBadge({ className = "" }: { className?: string }) {
  return (
    <span
      className={`inline-flex shrink-0 items-center rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-semibold text-slate-600 ${className}`}
    >
      Opted out
    </span>
  );
}

export function StatusBadge({ status }: { status: EmailStatus }) {
  return (
    <span
      className={`inline-flex shrink-0 items-center rounded-full px-2.5 py-0.5 text-xs font-semibold ${STYLES[status]}`}
    >
      {STATUS_LABELS[status]}
    </span>
  );
}

const LOAD_STYLES: Record<LoadStatus, string> = {
  open: "bg-blue-100 text-blue-800",
  covered: "bg-indigo-100 text-indigo-800",
  delivered: "bg-emerald-100 text-emerald-800",
  cancelled: "bg-slate-100 text-slate-600",
};

// The backend calls a load with a carrier "covered"; brokers say "booked".
export const LOAD_STATUS_LABELS: Record<LoadStatus, string> = {
  open: "Open",
  covered: "Booked",
  delivered: "Delivered",
  cancelled: "Cancelled",
};

export function LoadStatusBadge({ status }: { status: LoadStatus }) {
  return (
    <span
      className={`inline-flex shrink-0 items-center rounded-full px-2.5 py-0.5 text-xs font-semibold ${LOAD_STYLES[status]}`}
    >
      {LOAD_STATUS_LABELS[status]}
    </span>
  );
}
