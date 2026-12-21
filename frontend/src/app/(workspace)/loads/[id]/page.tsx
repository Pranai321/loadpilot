"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useMemo, useState } from "react";

import { formatTime } from "@/components/EmailList";
import { Field } from "@/components/Field";
import { ErrorMessage, ListState } from "@/components/ListState";
import { OfferTable } from "@/components/OfferTable";
import { OfferStatus, SendToCarriersPanel } from "@/components/SendToCarriersPanel";
import { LoadStatusBadge } from "@/components/StatusBadge";
import { getLoad, getLoadOffers, listCarriers, listEmails, updateLoadStatus } from "@/lib/api";
import { errorMessage, formatDate, formatMoney } from "@/lib/format";
import { REFRESH_MS } from "@/lib/poll";
import type { LoadStatus } from "@/lib/types";
import { useApiData } from "@/lib/useApiData";

export default function LoadDetailPage() {
  const { id } = useParams<{ id: string }>();
  const loadId = Number(id);

  const fetchLoad = useCallback(() => getLoad(loadId), [loadId]);
  const fetchOffers = useCallback(() => listEmails({ loadId }), [loadId]);
  const [load, reloadLoad] = useApiData(fetchLoad);
  const [offers] = useApiData(fetchOffers);
  const fetchSent = useCallback(() => getLoadOffers(loadId).then((data) => data.offers), [loadId]);
  // Refreshes, so "Waiting to send..." turns into "Sent" by itself.
  const [sentOffers, reloadSentOffers] = useApiData(fetchSent, REFRESH_MS);
  // One request for every carrier name on this page.
  const [carriers] = useApiData(listCarriers);
  const carrierNames = useMemo(
    () =>
      new Map(carriers.status === "ready" ? carriers.data.map((c) => [c.id, c.name]) : []),
    [carriers],
  );

  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  async function changeStatus(status: LoadStatus) {
    setBusy(true);
    setActionError(null);
    try {
      await updateLoadStatus(loadId, status);
      reloadLoad();
    } catch (err) {
      setActionError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <Link href="/loads" className="text-sm font-semibold text-indigo-600 hover:text-indigo-800">
        ← Loads
      </Link>

      {load.status === "loading" && <p className="mt-6 text-sm text-slate-400">Loading…</p>}
      {load.status === "error" && <ErrorMessage message={load.error} className="mt-6" />}
      {load.status === "ready" && (
        <div className="card mt-4 p-6">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <h1 className="text-2xl font-extrabold tracking-tight text-slate-900">
                Load {load.data.reference_number}
              </h1>
              <p className="mt-1 text-sm text-slate-500">
                {load.data.origin} → {load.data.destination}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <LoadStatusBadge status={load.data.status} />
              {load.data.status === "covered" && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => changeStatus("delivered")}
                  className="btn-primary"
                >
                  Mark delivered
                </button>
              )}
              {load.data.status === "open" && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => changeStatus("cancelled")}
                  className="btn-danger"
                >
                  Cancel load
                </button>
              )}
            </div>
          </div>
          {actionError && <ErrorMessage message={actionError} className="mt-4" />}
          <dl className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Field label="Pickup date">{formatDate(load.data.pickup_date)}</Field>
            <Field label="Posted rate">{formatMoney(load.data.posted_rate)}</Field>
            <Field label="Max rate">{formatMoney(load.data.max_rate)}</Field>
            <Field label="Carrier">
              {load.data.carrier_id === null ? (
                "—"
              ) : (
                <Link
                  href={`/carriers/${load.data.carrier_id}`}
                  className="font-semibold text-indigo-600 hover:text-indigo-800"
                >
                  {carrierNames.get(load.data.carrier_id) ?? `Carrier #${load.data.carrier_id}`}
                </Link>
              )}
            </Field>
          </dl>
        </div>
      )}

      {load.status === "ready" && load.data.status === "open" && (
        <div className="mt-6">
          <SendToCarriersPanel loadId={loadId} onSent={reloadSentOffers} />
        </div>
      )}

      <h2 className="mt-8 text-sm font-bold uppercase tracking-wide text-slate-400">
        Offers sent
      </h2>
      <div className="card mt-3 overflow-hidden">
        <ListState state={sentOffers} empty="This load was not emailed to any carrier yet.">
          {(items) => (
            <ul className="divide-y divide-slate-100">
              {items.map((offer) => (
                <li
                  key={offer.carrier_id}
                  className="flex flex-wrap items-center gap-x-6 gap-y-1 px-5 py-4 text-sm"
                >
                  <Link
                    href={`/carriers/${offer.carrier_id}`}
                    className="w-40 font-semibold text-slate-900 hover:text-indigo-600"
                  >
                    {offer.carrier_name}
                  </Link>
                  <span className="min-w-0 flex-1 truncate text-slate-500">{offer.to_email}</span>
                  <span className="w-24 text-right tabular-nums text-slate-700">
                    {formatMoney(offer.rate)}
                  </span>
                  <span className="w-full text-right sm:w-72">
                    <OfferStatus offer={offer} />
                    {offer.sent_at && (
                      <span className="text-slate-400"> · {formatTime(offer.sent_at)}</span>
                    )}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </ListState>
      </div>

      <h2 className="mt-8 text-sm font-bold uppercase tracking-wide text-slate-400">Offers</h2>
      <div className="card mt-3 overflow-hidden">
        <ListState state={offers} empty="No offers on this load yet.">
          {(items) => <OfferTable offers={items} carrierNames={carrierNames} />}
        </ListState>
      </div>
    </>
  );
}
