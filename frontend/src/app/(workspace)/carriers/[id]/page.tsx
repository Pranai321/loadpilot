"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useMemo, useState } from "react";

import { Field } from "@/components/Field";
import { ErrorMessage, ListState } from "@/components/ListState";
import { OfferTable } from "@/components/OfferTable";
import { LoadStatusBadge, OptedOutBadge } from "@/components/StatusBadge";
import { getCarrier, listEmails, listLoads, undoOptOut } from "@/lib/api";
import { errorMessage, formatDate, formatMoney } from "@/lib/format";
import { useApiData } from "@/lib/useApiData";

export default function CarrierDetailPage() {
  const { id } = useParams<{ id: string }>();
  const carrierId = Number(id);

  const fetchCarrier = useCallback(() => getCarrier(carrierId), [carrierId]);
  const fetchOffers = useCallback(() => listEmails({ carrierId }), [carrierId]);
  const fetchLoads = useCallback(() => listLoads({ carrierId }), [carrierId]);
  const [carrier, reloadCarrier] = useApiData(fetchCarrier);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  async function handleUndoOptOut() {
    setBusy(true);
    setActionError(null);
    try {
      await undoOptOut(carrierId);
      reloadCarrier();
    } catch (err) {
      setActionError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }
  const [offers] = useApiData(fetchOffers);
  const [loads] = useApiData(fetchLoads);
  const carrierNames = useMemo(
    () => new Map(carrier.status === "ready" ? [[carrier.data.id, carrier.data.name]] : []),
    [carrier],
  );

  return (
    <>
      <Link href="/carriers" className="text-sm font-semibold text-indigo-600 hover:text-indigo-800">
        ← Carriers
      </Link>

      {carrier.status === "loading" && <p className="mt-6 text-sm text-slate-400">Loading…</p>}
      {carrier.status === "error" && <ErrorMessage message={carrier.error} className="mt-6" />}
      {carrier.status === "ready" && (
        <div className="card mt-4 p-6">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <h1 className="text-2xl font-extrabold tracking-tight text-slate-900">
              {carrier.data.name}
            </h1>
            {carrier.data.opted_out && (
              <div className="flex flex-wrap items-center gap-2">
                <OptedOutBadge />
                <button
                  type="button"
                  disabled={busy}
                  onClick={handleUndoOptOut}
                  className="btn-secondary"
                >
                  Undo opt-out
                </button>
              </div>
            )}
          </div>
          {carrier.data.opted_out && (
            <p className="mt-2 text-sm text-slate-500">
              This carrier replied STOP and gets no load offers. Undo only if they asked for offers
              again.
            </p>
          )}
          {actionError && <ErrorMessage message={actionError} className="mt-4" />}
          <dl className="mt-6 grid gap-4 sm:grid-cols-2">
            <Field label="MC number">{carrier.data.mc_number}</Field>
            <Field label="Email">{carrier.data.email}</Field>
          </dl>
        </div>
      )}

      <h2 className="mt-8 text-sm font-bold uppercase tracking-wide text-slate-400">
        Booked loads
      </h2>
      <div className="card mt-3 overflow-hidden">
        <ListState state={loads} empty="No loads booked with this carrier.">
          {(items) => (
            <ul className="divide-y divide-slate-100">
              {items.map((load) => (
                <li key={load.id}>
                  <Link
                    href={`/loads/${load.id}`}
                    className="flex flex-wrap items-center gap-x-6 gap-y-1 px-5 py-4 transition hover:bg-slate-50"
                  >
                    <span className="w-28 text-sm font-semibold text-slate-900">
                      {load.reference_number}
                    </span>
                    <span className="min-w-0 flex-1 truncate text-sm text-slate-700">
                      {load.origin} → {load.destination}
                    </span>
                    <span className="text-sm text-slate-500">{formatDate(load.pickup_date)}</span>
                    <span className="w-24 text-right text-sm tabular-nums">
                      {formatMoney(load.posted_rate)}
                    </span>
                    <LoadStatusBadge status={load.status} />
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </ListState>
      </div>

      <h2 className="mt-8 text-sm font-bold uppercase tracking-wide text-slate-400">Offers</h2>
      <div className="card mt-3 overflow-hidden">
        <ListState state={offers} empty="No offers from this carrier yet.">
          {(items) => <OfferTable offers={items} carrierNames={carrierNames} />}
        </ListState>
      </div>
    </>
  );
}
