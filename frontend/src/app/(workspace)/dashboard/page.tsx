"use client";

import Link from "next/link";

import { formatTime } from "@/components/EmailList";
import { ErrorMessage } from "@/components/ListState";
import { reviewQueueHref } from "@/components/OfferTable";
import { LOAD_STATUS_LABELS, STATUS_LABELS, StatusBadge } from "@/components/StatusBadge";
import { getDashboardSummary } from "@/lib/api";
import { DECISION_LABELS, formatMoney } from "@/lib/format";
import { REFRESH_MS } from "@/lib/poll";
import type { ActivityItem, DashboardSummary } from "@/lib/types";
import { useApiData } from "@/lib/useApiData";

interface StatCardProps {
  label: string;
  hint?: string;
  value: number | null;
  href: string;
}

function StatCard({ label, hint, value, href }: StatCardProps) {
  return (
    <Link href={href} className="card block p-5 transition hover:shadow-lg hover:shadow-indigo-100">
      <p className="text-sm font-semibold text-slate-500">{label}</p>
      {hint && <p className="text-xs text-slate-400">{hint}</p>}
      <p className="mt-2 bg-linear-to-r from-[#4F46E5] to-[#9333EA] bg-clip-text text-3xl font-extrabold tracking-tight text-transparent">
        {value ?? "–"}
      </p>
    </Link>
  );
}

function loadCards(summary: DashboardSummary | null): StatCardProps[] {
  const loads = summary?.loads;
  return [
    { label: "Total", value: loads?.total ?? null, href: "/loads" },
    { label: LOAD_STATUS_LABELS.open, value: loads?.open ?? null, href: "/loads?status=open" },
    {
      label: LOAD_STATUS_LABELS.covered,
      value: loads?.covered ?? null,
      href: "/loads?status=covered",
    },
    {
      label: LOAD_STATUS_LABELS.delivered,
      value: loads?.delivered ?? null,
      href: "/loads?status=delivered",
    },
  ];
}

function offerCards(summary: DashboardSummary | null): StatCardProps[] {
  const offers = summary?.offers;
  return [
    {
      label: STATUS_LABELS.needs_review,
      value: offers?.needs_review ?? null,
      href: "/emails?status=needs_review",
    },
    {
      label: STATUS_LABELS.drafted,
      hint: "Awaiting approval",
      value: offers?.drafted ?? null,
      href: "/emails?status=drafted",
    },
    {
      label: STATUS_LABELS.auto_replied,
      hint: "Counters sent",
      value: offers?.auto_replied ?? null,
      href: "/emails?status=auto_replied",
    },
    {
      label: STATUS_LABELS.approved,
      value: offers?.approved ?? null,
      href: "/emails?status=approved",
    },
    {
      label: STATUS_LABELS.rejected,
      value: offers?.rejected ?? null,
      href: "/emails?status=rejected",
    },
  ];
}

function ActivityRow({ item }: { item: ActivityItem }) {
  return (
    <li>
      <Link
        href={reviewQueueHref(item)}
        className="flex flex-wrap items-center gap-x-6 gap-y-1 px-5 py-4 transition hover:bg-slate-50"
      >
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-semibold text-slate-900">
            {item.carrier_name ?? item.from_email}
          </p>
          <p className="truncate text-sm text-slate-500">
            {item.load_reference_number ? `Load ${item.load_reference_number}` : "No load"}
          </p>
        </div>
        <span className="w-24 text-right text-sm tabular-nums text-slate-700">
          {formatMoney(item.offered_rate)}
        </span>
        <span className="w-20 text-sm text-slate-600">
          {item.decision ? DECISION_LABELS[item.decision] : "—"}
        </span>
        <span className="w-28">
          <StatusBadge status={item.status} />
        </span>
        <span className="w-40 text-right text-xs text-slate-400">
          {formatTime(item.received_at)}
        </span>
      </Link>
    </li>
  );
}

export default function DashboardPage() {
  const [summary] = useApiData(getDashboardSummary, REFRESH_MS);
  const data = summary.status === "ready" ? summary.data : null;

  return (
    <>
      <h1 className="text-2xl font-extrabold tracking-tight text-slate-900">Dashboard</h1>
      {summary.status === "error" && <ErrorMessage message={summary.error} className="mt-4" />}

      <h2 className="mt-6 text-sm font-bold uppercase tracking-wide text-slate-400">Loads</h2>
      <div className="mt-3 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {loadCards(data).map((card) => (
          <StatCard key={card.label} {...card} />
        ))}
      </div>

      <h2 className="mt-8 text-sm font-bold uppercase tracking-wide text-slate-400">Offers</h2>
      <div className="mt-3 grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        {offerCards(data).map((card) => (
          <StatCard key={card.label} {...card} />
        ))}
      </div>

      <h2 className="mt-8 text-sm font-bold uppercase tracking-wide text-slate-400">
        Latest activity
      </h2>
      <div className="card mt-3 overflow-hidden">
        {summary.status === "loading" ? (
          <p className="px-5 py-10 text-center text-sm text-slate-400">Loading…</p>
        ) : summary.status === "error" ? (
          <p className="px-5 py-10 text-center text-sm text-slate-400">No activity to show.</p>
        ) : summary.data.recent_activity.length === 0 ? (
          <p className="px-5 py-10 text-center text-sm text-slate-400">No emails yet.</p>
        ) : (
          <ul className="divide-y divide-slate-100">
            {summary.data.recent_activity.map((item) => (
              <ActivityRow key={item.id} item={item} />
            ))}
          </ul>
        )}
      </div>
    </>
  );
}
