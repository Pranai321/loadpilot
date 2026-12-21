"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback } from "react";

import { AddEmailForm } from "@/components/AddEmailForm";
import { EmailDetail } from "@/components/EmailDetail";
import { EmailList } from "@/components/EmailList";
import { STATUS_LABELS } from "@/components/StatusBadge";
import { listEmails } from "@/lib/api";
import { REFRESH_MS } from "@/lib/poll";
import type { EmailStatus } from "@/lib/types";
import { useApiData } from "@/lib/useApiData";

type Tab = EmailStatus | "all";

const TABS: { value: Tab; label: string }[] = [
  { value: "needs_review", label: STATUS_LABELS.needs_review },
  { value: "drafted", label: STATUS_LABELS.drafted },
  { value: "pending", label: STATUS_LABELS.pending },
  { value: "auto_replied", label: STATUS_LABELS.auto_replied },
  { value: "approved", label: STATUS_LABELS.approved },
  { value: "rejected", label: STATUS_LABELS.rejected },
  { value: "all", label: "All" },
];

const DEFAULT_TAB: Tab = "needs_review";

function parseTab(value: string | null): Tab {
  return TABS.find((tab) => tab.value === value)?.value ?? DEFAULT_TAB;
}

function parseEmailId(value: string | null): number | null {
  const id = Number(value);
  return value !== null && Number.isInteger(id) && id > 0 ? id : null;
}

// useSearchParams needs a Suspense boundary in Next.js.
export default function EmailsPage() {
  return (
    <Suspense>
      <ReviewQueue />
    </Suspense>
  );
}

function ReviewQueue() {
  const router = useRouter();
  const searchParams = useSearchParams();
  // The tab and the open email live in the URL (?status=&email=), so links can open them.
  const tab = parseTab(searchParams.get("status"));
  const selectedId = parseEmailId(searchParams.get("email"));
  const loadEmails = useCallback(
    () => listEmails({ status: tab === "all" ? undefined : tab }),
    [tab],
  );
  // The list refreshes by itself; reloadList also runs right after every action.
  const [emails, reloadList] = useApiData(loadEmails, REFRESH_MS);

  function showInUrl(nextTab: Tab, nextEmailId: number | null) {
    const query = new URLSearchParams({ status: nextTab });
    if (nextEmailId !== null) query.set("email", String(nextEmailId));
    router.replace(`/emails?${query.toString()}`, { scroll: false });
  }

  function handleAdded(id: number) {
    // A new email is pending; show it in the Pending tab.
    showInUrl("pending", id);
    reloadList();
  }

  return (
    <>
      <h1 className="text-2xl font-extrabold tracking-tight text-slate-900">Review queue</h1>

      <nav className="mt-4 flex flex-wrap gap-2">
        {TABS.map(({ value, label }) => (
          <button
            key={value}
            type="button"
            onClick={() => showInUrl(value, selectedId)}
            className={`rounded-full px-4 py-1.5 text-sm font-semibold transition ${
              tab === value
                ? "bg-linear-to-r from-[#4F46E5] to-[#9333EA] text-white shadow-md shadow-indigo-200"
                : "bg-white text-slate-600 shadow-sm hover:text-slate-900"
            }`}
          >
            {label}
          </button>
        ))}
      </nav>

      <div className="mt-6 grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <div className="space-y-4">
          <div className="card overflow-hidden">
            {emails.status === "loading" ? (
              <p className="px-5 py-10 text-center text-sm text-slate-400">Loading…</p>
            ) : emails.status === "error" ? (
              <p className="px-5 py-4 text-sm text-red-700">{emails.error}</p>
            ) : (
              <EmailList
                emails={emails.data}
                selectedId={selectedId}
                onSelect={(id) => showInUrl(tab, id)}
              />
            )}
          </div>
          <AddEmailForm onAdded={handleAdded} />
        </div>

        <div>
          {selectedId === null ? (
            <div className="card p-10 text-center text-sm text-slate-400">
              Select an email to review it.
            </div>
          ) : (
            // The key starts a new component for each email: text typed for one never reaches another.
            <EmailDetail key={selectedId} emailId={selectedId} onChanged={reloadList} />
          )}
        </div>
      </div>
    </>
  );
}
