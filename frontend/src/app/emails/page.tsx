"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { AddEmailForm } from "@/components/AddEmailForm";
import { EmailDetail } from "@/components/EmailDetail";
import { EmailList } from "@/components/EmailList";
import { STATUS_LABELS } from "@/components/StatusBadge";
import { Wordmark } from "@/components/Wordmark";
import { getToken, listEmails, logout, me, onUnauthorized } from "@/lib/api";
import type { EmailRead, EmailStatus } from "@/lib/types";

type Tab = EmailStatus | "all";

const TABS: { value: Tab; label: string }[] = [
  { value: "needs_review", label: STATUS_LABELS.needs_review },
  { value: "drafted", label: STATUS_LABELS.drafted },
  { value: "pending", label: STATUS_LABELS.pending },
  { value: "approved", label: STATUS_LABELS.approved },
  { value: "rejected", label: STATUS_LABELS.rejected },
  { value: "all", label: "All" },
];

export default function EmailsPage() {
  const router = useRouter();
  const [userEmail, setUserEmail] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("needs_review");
  const [emails, setEmails] = useState<EmailRead[]>([]);
  const [listError, setListError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  // Bumped after every action, to reload the list.
  const [reloadCount, setReloadCount] = useState(0);
  const reloadList = () => setReloadCount((count) => count + 1);

  // Any 401 from the API clears the token; send the user back to login.
  useEffect(() => onUnauthorized(() => router.replace("/login")), [router]);

  useEffect(() => {
    if (!getToken()) {
      router.replace("/login");
      return;
    }
    me()
      .then((user) => setUserEmail(user.email))
      .catch(() => undefined);
  }, [router]);

  useEffect(() => {
    if (!getToken()) return;
    let cancelled = false;
    listEmails(tab === "all" ? undefined : tab)
      .then((loaded) => {
        if (cancelled) return;
        setEmails(loaded);
        setListError(null);
      })
      .catch((err: unknown) => {
        if (!cancelled) setListError(err instanceof Error ? err.message : "Could not load emails.");
      });
    return () => {
      cancelled = true;
    };
  }, [tab, reloadCount]);

  function handleLogout() {
    logout();
    router.replace("/login");
  }

  function handleAdded(id: number) {
    // A new email is pending; show it in the Pending tab.
    setSelectedId(id);
    setTab("pending");
    reloadList();
  }

  return (
    <div className="min-h-screen">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-6 py-4">
          <Wordmark className="text-2xl" />
          <div className="flex items-center gap-4">
            {userEmail && <span className="text-sm text-slate-500">{userEmail}</span>}
            <button type="button" onClick={handleLogout} className="btn-secondary">
              Log out
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-6 py-8">
        <h1 className="text-2xl font-extrabold tracking-tight text-slate-900">Review queue</h1>

        <nav className="mt-4 flex flex-wrap gap-2">
          {TABS.map(({ value, label }) => (
            <button
              key={value}
              type="button"
              onClick={() => setTab(value)}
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
              {listError ? (
                <p className="px-5 py-4 text-sm text-red-700">{listError}</p>
              ) : (
                <EmailList emails={emails} selectedId={selectedId} onSelect={setSelectedId} />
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
              <EmailDetail
                key={selectedId}
                emailId={selectedId}
                onChanged={reloadList}
              />
            )}
          </div>
        </div>
      </main>
    </div>
  );
}
