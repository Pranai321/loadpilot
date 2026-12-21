import { useCallback, useState } from "react";

import { getLoadOffers, listCarriers, sendLoadOffers } from "@/lib/api";
import { errorMessage } from "@/lib/format";
import { REFRESH_MS } from "@/lib/poll";
import type { CarrierRead, LoadOfferRead, LoadOffersQueued } from "@/lib/types";
import { useApiData } from "@/lib/useApiData";

import { ErrorMessage } from "./ListState";
import { OptedOutBadge } from "./StatusBadge";

interface SendToCarriersPanelProps {
  loadId: number;
  /** Shows a Skip button, and closes the panel after the result is read. */
  onClose?: () => void;
  /** Called after offers were queued, so the page can show them. */
  onSent?: () => void;
}

/** What happened to the offer this carrier already got. */
export function OfferStatus({ offer }: { offer: LoadOfferRead }) {
  if (offer.status === "failed") {
    return <span className="wrap-anywhere text-red-700">{offer.error}</span>;
  }
  if (offer.status === "sent") return <span className="text-emerald-700">Sent</span>;
  return (
    <span className="text-slate-500">
      {offer.status === "queued" ? "Waiting to send..." : "Sending..."}
    </span>
  );
}

function Result({
  result,
  carriers,
  onDone,
}: {
  result: LoadOffersQueued;
  carriers: CarrierRead[];
  onDone: () => void;
}) {
  const names = new Map(carriers.map((carrier) => [carrier.id, carrier.name]));
  const count = result.queued.length;
  return (
    <div className="space-y-3">
      <p className="text-sm text-slate-800">
        {count === 0
          ? "No offers were queued."
          : `Queued for ${count} ${count === 1 ? "carrier" : "carriers"}: ${result.queued
              .map((id) => names.get(id) ?? `#${id}`)
              .join(", ")}.`}
      </p>
      {result.skipped.length > 0 && (
        <ul className="space-y-1 text-sm text-slate-500">
          {result.skipped.map(({ carrier_id, reason }) => (
            <li key={carrier_id}>
              Skipped {names.get(carrier_id) ?? `#${carrier_id}`}: {reason}
            </li>
          ))}
        </ul>
      )}
      <button type="button" onClick={onDone} className="btn-primary">
        Done
      </button>
    </div>
  );
}

/** Choose the carriers that get an email offering the load. */
export function SendToCarriersPanel({ loadId, onClose, onSent }: SendToCarriersPanelProps) {
  const fetchOffers = useCallback(() => getLoadOffers(loadId), [loadId]);
  const [carriers] = useApiData(listCarriers);
  const [offers, reloadOffers] = useApiData(fetchOffers, REFRESH_MS);
  // Everyone is checked by default, also carriers that appear later.
  const [unchecked, setUnchecked] = useState<Set<number>>(new Set());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<LoadOffersQueued | null>(null);

  if (carriers.status !== "ready" || offers.status !== "ready") {
    const failed = carriers.status === "error" ? carriers : offers.status === "error" ? offers : null;
    return (
      <section className="card p-6">
        <h2 className="text-sm font-bold text-slate-900">Send to carriers</h2>
        {failed ? (
          <ErrorMessage message={failed.error} className="mt-3" />
        ) : (
          <p className="mt-3 text-sm text-slate-400">Loading…</p>
        )}
      </section>
    );
  }

  const offered = new Map(offers.data.offers.map((offer) => [offer.carrier_id, offer]));
  const selectable = carriers.data.filter(
    (carrier) => !carrier.opted_out && !offered.has(carrier.id),
  );
  const checked = selectable.filter((carrier) => !unchecked.has(carrier.id));
  const allChecked = selectable.length > 0 && checked.length === selectable.length;
  const sendingEnabled = offers.data.sending_enabled;

  function toggle(id: number) {
    const next = new Set(unchecked);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setUnchecked(next);
  }

  async function send() {
    setBusy(true);
    setError(null);
    try {
      setResult(await sendLoadOffers(loadId, checked.map((carrier) => carrier.id)));
      setUnchecked(new Set());
      reloadOffers();
      onSent?.();
    } catch (err) {
      setError(errorMessage(err, "Could not send the offers."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card space-y-4 p-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-bold text-slate-900">Send to carriers</h2>
        {result === null && selectable.length > 0 && (
          <button
            type="button"
            onClick={() =>
              setUnchecked(allChecked ? new Set(selectable.map((carrier) => carrier.id)) : new Set())
            }
            className="text-sm font-semibold text-indigo-600 hover:text-indigo-800"
          >
            {allChecked ? "Select none" : "Select all"}
          </button>
        )}
      </div>

      {result !== null ? (
        <Result
          result={result}
          carriers={carriers.data}
          onDone={() => {
            setResult(null);
            onClose?.();
          }}
        />
      ) : (
        <>
          {!sendingEnabled && (
            <p className="rounded-xl bg-amber-50 px-3 py-2 text-sm text-amber-800">
              Sending is off
            </p>
          )}
          {carriers.data.length === 0 ? (
            <p className="text-sm text-slate-400">No carriers yet.</p>
          ) : (
            <ul className="divide-y divide-slate-100 rounded-xl border border-slate-100">
              {carriers.data.map((carrier) => {
                const offer = offered.get(carrier.id);
                const disabled = carrier.opted_out || offer !== undefined;
                return (
                  <li key={carrier.id}>
                    <label
                      className={`flex items-center gap-3 px-4 py-3 text-sm ${
                        disabled ? "cursor-default" : "cursor-pointer hover:bg-slate-50"
                      }`}
                    >
                      <input
                        type="checkbox"
                        disabled={disabled}
                        checked={!disabled && !unchecked.has(carrier.id)}
                        onChange={() => toggle(carrier.id)}
                        className="h-4 w-4 shrink-0 accent-indigo-600"
                      />
                      <span className="min-w-0 flex-1">
                        <span
                          className={`block font-semibold ${disabled ? "text-slate-400" : "text-slate-900"}`}
                        >
                          {carrier.name}
                        </span>
                        <span className="block truncate text-xs text-slate-500">
                          MC {carrier.mc_number} · {carrier.email}
                        </span>
                      </span>
                      <span className="max-w-[45%] shrink-0 text-right text-xs">
                        {offer !== undefined ? (
                          <OfferStatus offer={offer} />
                        ) : (
                          carrier.opted_out && <OptedOutBadge />
                        )}
                      </span>
                    </label>
                  </li>
                );
              })}
            </ul>
          )}
          {error && <ErrorMessage message={error} />}
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={busy || !sendingEnabled || checked.length === 0}
              onClick={send}
              className="btn-primary"
            >
              {busy
                ? "Sending…"
                : `Send to ${checked.length} ${checked.length === 1 ? "carrier" : "carriers"}`}
            </button>
            {onClose && (
              <button type="button" disabled={busy} onClick={onClose} className="btn-secondary">
                Skip
              </button>
            )}
          </div>
        </>
      )}
    </section>
  );
}
