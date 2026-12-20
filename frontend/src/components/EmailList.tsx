import type { EmailRead } from "@/lib/types";

import { StatusBadge } from "./StatusBadge";

interface EmailListProps {
  emails: EmailRead[];
  selectedId: number | null;
  onSelect: (id: number) => void;
}

export function formatTime(value: string): string {
  return new Date(value).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function EmailList({ emails, selectedId, onSelect }: EmailListProps) {
  if (emails.length === 0) {
    return <p className="px-5 py-10 text-center text-sm text-slate-400">No emails here.</p>;
  }

  return (
    <ul className="divide-y divide-slate-100">
      {emails.map((email) => {
        const selected = email.id === selectedId;
        return (
          <li key={email.id}>
            <button
              type="button"
              onClick={() => onSelect(email.id)}
              className={`w-full px-5 py-4 text-left transition ${
                selected ? "bg-indigo-50" : "hover:bg-slate-50"
              }`}
            >
              <div className="flex items-center justify-between gap-3">
                <span className="truncate text-sm font-semibold text-slate-900">
                  {email.from_email}
                </span>
                <StatusBadge status={email.status} />
              </div>
              <p className="mt-1 truncate text-sm text-slate-600">
                {email.subject || "(no subject)"}
              </p>
              <p className="mt-1 text-xs text-slate-400">{formatTime(email.received_at)}</p>
            </button>
          </li>
        );
      })}
    </ul>
  );
}
