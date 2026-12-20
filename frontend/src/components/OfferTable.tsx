import Link from "next/link";

import { DECISION_LABELS, formatMoney } from "@/lib/format";
import type { EmailRead } from "@/lib/types";

import { formatTime } from "./EmailList";
import { StatusBadge } from "./StatusBadge";

interface OfferTableProps {
  offers: EmailRead[];
  /** Carrier names by id; an offer without a known carrier shows its sender. */
  carrierNames: Map<number, string>;
}

export function reviewQueueHref(email: { id: number; status: string }): string {
  return `/emails?status=${email.status}&email=${email.id}`;
}

export function OfferTable({ offers, carrierNames }: OfferTableProps) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead className="border-b border-slate-100 text-xs font-semibold uppercase tracking-wide text-slate-400">
          <tr>
            <th className="px-5 py-3">Carrier / sender</th>
            <th className="px-5 py-3">Received</th>
            <th className="px-5 py-3 text-right">Offered</th>
            <th className="px-5 py-3">Decision</th>
            <th className="px-5 py-3 text-right">Counter</th>
            <th className="px-5 py-3">Status</th>
            <th className="px-5 py-3" />
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {offers.map((offer) => (
            <tr key={offer.id} className="hover:bg-slate-50">
              <td className="px-5 py-3 font-semibold text-slate-900">
                {(offer.carrier_id !== null && carrierNames.get(offer.carrier_id)) ||
                  offer.from_email}
              </td>
              <td className="px-5 py-3 text-slate-500">{formatTime(offer.received_at)}</td>
              <td className="px-5 py-3 text-right tabular-nums">
                {formatMoney(offer.offered_rate)}
              </td>
              <td className="px-5 py-3">
                {offer.decision ? DECISION_LABELS[offer.decision] : "—"}
              </td>
              <td className="px-5 py-3 text-right tabular-nums">
                {formatMoney(offer.counter_rate)}
              </td>
              <td className="px-5 py-3">
                <StatusBadge status={offer.status} />
              </td>
              <td className="px-5 py-3 text-right">
                <Link
                  href={reviewQueueHref(offer)}
                  className="font-semibold text-indigo-600 hover:text-indigo-800"
                >
                  Open
                </Link>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
