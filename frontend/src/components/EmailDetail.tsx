import { type ReactNode, useEffect, useState } from "react";

import { approveEmail, getEmail, processEmail, rejectEmail } from "@/lib/api";
import type { EmailDetail as EmailDetailData } from "@/lib/types";

import { formatTime } from "./EmailList";
import { StatusBadge } from "./StatusBadge";

interface EmailDetailProps {
  emailId: number;
  onChanged: () => void;
}

const REVIEWABLE = new Set(["drafted", "needs_review"]);

function errorMessage(err: unknown): string {
  return err instanceof Error ? err.message : "Something went wrong.";
}

function money(value: string | null): string {
  return value === null ? "—" : `$${value}`;
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <dt className="text-xs font-semibold uppercase tracking-wide text-slate-400">{label}</dt>
      <dd className="mt-0.5 text-sm text-slate-800">{children}</dd>
    </div>
  );
}

export function EmailDetail({ emailId, onChanged }: EmailDetailProps) {
  const [email, setEmail] = useState<EmailDetailData | null>(null);
  const [draft, setDraft] = useState("");
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // The parent remounts this component (key=emailId) when the selection changes.
  useEffect(() => {
    let cancelled = false;
    getEmail(emailId)
      .then((loaded) => {
        if (cancelled) return;
        setEmail(loaded);
        setDraft(loaded.draft_reply ?? "");
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(errorMessage(err));
      });
    return () => {
      cancelled = true;
    };
  }, [emailId]);

  async function run(action: () => Promise<EmailDetailData>) {
    setBusy(true);
    setError(null);
    try {
      const updated = await action();
      setEmail(updated);
      setDraft(updated.draft_reply ?? "");
      setRejecting(false);
      setReason("");
      onChanged();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  if (email === null) {
    return (
      <div className="card p-8 text-sm text-slate-400">
        {error ? <p className="text-red-700">{error}</p> : "Loading…"}
      </div>
    );
  }

  const reviewable = REVIEWABLE.has(email.status);
  const replyText = draft.trim() || undefined;

  return (
    <div className="card divide-y divide-slate-100">
      <section className="p-6">
        <div className="flex items-start justify-between gap-4">
          <div className="min-w-0">
            <h2 className="truncate text-lg font-bold text-slate-900">
              {email.subject || "(no subject)"}
            </h2>
            <p className="mt-0.5 text-sm text-slate-500">
              {email.from_email} · {formatTime(email.received_at)}
            </p>
          </div>
          <StatusBadge status={email.status} />
        </div>
        <p className="mt-4 whitespace-pre-wrap rounded-xl bg-slate-50 p-4 text-sm text-slate-800">
          {email.body}
        </p>
      </section>

      <section className="p-6">
        <h3 className="text-sm font-bold text-slate-900">Agent result</h3>
        <dl className="mt-3 grid grid-cols-2 gap-4 sm:grid-cols-3">
          <Field label="Decision">
            <span className="capitalize">{email.decision ?? "—"}</span>
          </Field>
          <Field label="Offered rate">{money(email.offered_rate)}</Field>
          <Field label="Counter rate">{money(email.counter_rate)}</Field>
        </dl>
        {email.review_reason && (
          <p className="mt-4 rounded-xl bg-amber-50 px-3 py-2 text-sm text-amber-800">
            <span className="font-semibold">Review reason:</span> {email.review_reason}
          </p>
        )}
        {email.rejection_reason && (
          <p className="mt-3 rounded-xl bg-red-50 px-3 py-2 text-sm text-red-700">
            <span className="font-semibold">Rejection reason:</span> {email.rejection_reason}
          </p>
        )}
        {email.reviewed_at && (
          <p className="mt-3 text-xs text-slate-400">
            Reviewed {formatTime(email.reviewed_at)}
            {email.reviewed_by_user_id !== null && ` by user #${email.reviewed_by_user_id}`}
          </p>
        )}
      </section>

      <section className="p-6">
        <h3 className="text-sm font-bold text-slate-900">LLM calls</h3>
        {email.llm_calls.length === 0 ? (
          <p className="mt-2 text-sm text-slate-400">None yet.</p>
        ) : (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-xs uppercase tracking-wide text-slate-400">
                <tr>
                  <th className="pb-2 font-semibold">Model</th>
                  <th className="pb-2 font-semibold">Attempt</th>
                  <th className="pb-2 font-semibold">Latency</th>
                  <th className="pb-2 font-semibold">Tokens in / out</th>
                  <th className="pb-2 font-semibold">Outcome</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-slate-700">
                {email.llm_calls.map((call) => (
                  <tr key={call.id}>
                    <td className="py-2">{call.model}</td>
                    <td className="py-2">{call.attempt}</td>
                    <td className="py-2">{call.latency_ms} ms</td>
                    <td className="py-2">
                      {call.input_tokens ?? "—"} / {call.output_tokens ?? "—"}
                    </td>
                    <td className="py-2" title={call.error_message ?? undefined}>
                      <span
                        className={
                          call.outcome === "valid" ? "text-emerald-700" : "text-red-700"
                        }
                      >
                        {call.outcome}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="space-y-4 p-6">
        <label className="block">
          <span className="text-sm font-bold text-slate-900">Draft reply</span>
          <textarea
            rows={6}
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            disabled={!reviewable || busy}
            placeholder={reviewable ? "Write or edit the reply before approving." : "No draft."}
            className="input mt-2 disabled:bg-slate-50 disabled:text-slate-500"
          />
        </label>

        {error && (
          <p className="whitespace-pre-line rounded-xl bg-red-50 px-3 py-2 text-sm text-red-700">
            {error}
          </p>
        )}

        {rejecting ? (
          <div className="space-y-3 rounded-xl border border-red-100 bg-red-50/40 p-4">
            <label className="block">
              <span className="text-sm font-semibold text-slate-700">Why reject this draft?</span>
              <input
                autoFocus
                value={reason}
                onChange={(event) => setReason(event.target.value)}
                className="input mt-1"
              />
            </label>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={busy || reason.trim() === ""}
                onClick={() => run(() => rejectEmail(email.id, reason.trim()))}
                className="btn-danger"
              >
                Confirm reject
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => setRejecting(false)}
                className="btn-secondary"
              >
                Cancel
              </button>
            </div>
          </div>
        ) : (
          <div className="flex flex-wrap gap-2">
            {email.status === "pending" && (
              <button
                type="button"
                disabled={busy}
                onClick={() => run(() => processEmail(email.id))}
                className="btn-primary"
              >
                {busy ? "Processing…" : "Process"}
              </button>
            )}
            {reviewable && (
              <>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => run(() => approveEmail(email.id, replyText))}
                  className="btn-primary"
                >
                  Approve
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => setRejecting(true)}
                  className="btn-danger"
                >
                  Reject
                </button>
              </>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
