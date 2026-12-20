import type { EmailStatus } from "@/lib/types";

const STYLES: Record<EmailStatus, string> = {
  needs_review: "bg-amber-100 text-amber-800",
  drafted: "bg-blue-100 text-blue-800",
  pending: "bg-slate-100 text-slate-700",
  approved: "bg-emerald-100 text-emerald-800",
  rejected: "bg-red-100 text-red-700",
};

export const STATUS_LABELS: Record<EmailStatus, string> = {
  needs_review: "Needs review",
  drafted: "Drafted",
  pending: "Pending",
  approved: "Approved",
  rejected: "Rejected",
};

export function StatusBadge({ status }: { status: EmailStatus }) {
  return (
    <span
      className={`inline-flex shrink-0 items-center rounded-full px-2.5 py-0.5 text-xs font-semibold ${STYLES[status]}`}
    >
      {STATUS_LABELS[status]}
    </span>
  );
}
