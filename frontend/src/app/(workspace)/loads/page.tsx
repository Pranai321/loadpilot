"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useState } from "react";

import { ListState } from "@/components/ListState";
import { NewLoadForm } from "@/components/NewLoadForm";
import { PillTabs } from "@/components/PillTabs";
import { LOAD_STATUS_LABELS, LoadStatusBadge } from "@/components/StatusBadge";
import { listLoads } from "@/lib/api";
import { formatDate, formatMoney } from "@/lib/format";
import type { LoadStatus } from "@/lib/types";
import { useApiData } from "@/lib/useApiData";

type Tab = LoadStatus | "all";

const TABS: { value: Tab; label: string }[] = [
  { value: "all", label: "All" },
  { value: "open", label: LOAD_STATUS_LABELS.open },
  { value: "covered", label: LOAD_STATUS_LABELS.covered },
  { value: "delivered", label: LOAD_STATUS_LABELS.delivered },
  { value: "cancelled", label: LOAD_STATUS_LABELS.cancelled },
];

function parseTab(value: string | null): Tab {
  return TABS.find((tab) => tab.value === value)?.value ?? "all";
}

// useSearchParams needs a Suspense boundary in Next.js.
export default function LoadsPage() {
  return (
    <Suspense>
      <Loads />
    </Suspense>
  );
}

function Loads() {
  const router = useRouter();
  const searchParams = useSearchParams();
  // The status filter lives in the URL (?status=), so dashboard links can open it.
  const tab = parseTab(searchParams.get("status"));
  const [formOpen, setFormOpen] = useState(false);
  const loadLoads = useCallback(
    () => listLoads({ status: tab === "all" ? undefined : tab }),
    [tab],
  );
  const [loads, reload] = useApiData(loadLoads);

  function selectTab(next: Tab) {
    router.replace(next === "all" ? "/loads" : `/loads?status=${next}`, { scroll: false });
  }

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-2xl font-extrabold tracking-tight text-slate-900">Loads</h1>
        {!formOpen && (
          <button type="button" onClick={() => setFormOpen(true)} className="btn-primary">
            + New load
          </button>
        )}
      </div>

      {formOpen && (
        <div className="mt-4">
          <NewLoadForm onCreated={reload} onClose={() => setFormOpen(false)} />
        </div>
      )}

      <div className="mt-4">
        <PillTabs tabs={TABS} active={tab} onSelect={selectTab} />
      </div>

      <div className="card mt-6 overflow-hidden">
        <ListState state={loads} empty="No loads here.">
          {(items) => (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-100 text-xs font-semibold uppercase tracking-wide text-slate-400">
                  <tr>
                    <th className="px-5 py-3">Reference</th>
                    <th className="px-5 py-3">Route</th>
                    <th className="px-5 py-3">Pickup</th>
                    <th className="px-5 py-3 text-right">Posted</th>
                    <th className="px-5 py-3 text-right">Max</th>
                    <th className="px-5 py-3">Status</th>
                    <th className="px-5 py-3 text-right">Offers</th>
                    <th className="px-5 py-3">Carrier</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {items.map((load) => (
                    <tr
                      key={load.id}
                      onClick={() => router.push(`/loads/${load.id}`)}
                      className="cursor-pointer transition hover:bg-slate-50"
                    >
                      <td className="px-5 py-3 font-semibold text-slate-900">
                        <Link href={`/loads/${load.id}`} className="hover:text-indigo-600">
                          {load.reference_number}
                        </Link>
                      </td>
                      <td className="px-5 py-3 text-slate-700">
                        {load.origin} → {load.destination}
                      </td>
                      <td className="px-5 py-3 text-slate-600">{formatDate(load.pickup_date)}</td>
                      <td className="px-5 py-3 text-right tabular-nums">
                        {formatMoney(load.posted_rate)}
                      </td>
                      <td className="px-5 py-3 text-right tabular-nums">
                        {formatMoney(load.max_rate)}
                      </td>
                      <td className="px-5 py-3">
                        <LoadStatusBadge status={load.status} />
                      </td>
                      <td className="px-5 py-3 text-right tabular-nums">{load.offer_count}</td>
                      <td className="px-5 py-3 text-slate-700">{load.carrier_name ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </ListState>
      </div>
    </>
  );
}
