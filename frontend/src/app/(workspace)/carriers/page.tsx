"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { AddCarrierForm } from "@/components/AddCarrierForm";
import { ListState } from "@/components/ListState";
import { OptedOutBadge } from "@/components/StatusBadge";
import { listCarriers } from "@/lib/api";
import { useApiData } from "@/lib/useApiData";

export default function CarriersPage() {
  const router = useRouter();
  const [formOpen, setFormOpen] = useState(false);
  const [carriers, reload] = useApiData(listCarriers);

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-2xl font-extrabold tracking-tight text-slate-900">Carriers</h1>
        {!formOpen && (
          <button type="button" onClick={() => setFormOpen(true)} className="btn-primary">
            + Add carrier
          </button>
        )}
      </div>

      {formOpen && (
        <div className="mt-4">
          <AddCarrierForm onCreated={reload} onClose={() => setFormOpen(false)} />
        </div>
      )}

      <div className="card mt-6 overflow-hidden">
        <ListState state={carriers} empty="No carriers yet.">
          {(items) => (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-100 text-xs font-semibold uppercase tracking-wide text-slate-400">
                  <tr>
                    <th className="px-5 py-3">Name</th>
                    <th className="px-5 py-3">MC number</th>
                    <th className="px-5 py-3">Email</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {items.map((carrier) => (
                    <tr
                      key={carrier.id}
                      onClick={() => router.push(`/carriers/${carrier.id}`)}
                      className="cursor-pointer transition hover:bg-slate-50"
                    >
                      <td className="px-5 py-3 font-semibold text-slate-900">
                        <Link href={`/carriers/${carrier.id}`} className="hover:text-indigo-600">
                          {carrier.name}
                        </Link>
                        {carrier.opted_out && <OptedOutBadge className="ml-2" />}
                      </td>
                      <td className="px-5 py-3 text-slate-700">{carrier.mc_number}</td>
                      <td className="px-5 py-3 text-slate-700">{carrier.email}</td>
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
