import { type FormEvent, useState } from "react";

import { createEmail } from "@/lib/api";

const EMPTY = { from_email: "", subject: "", body: "" };

export function AddEmailForm({ onAdded }: { onAdded: (id: number) => void }) {
  const [open, setOpen] = useState(false);
  const [fields, setFields] = useState(EMPTY);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const email = await createEmail(fields);
      setFields(EMPTY);
      setOpen(false);
      onAdded(email.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not add the email.");
    } finally {
      setBusy(false);
    }
  }

  if (!open) {
    return (
      <button type="button" onClick={() => setOpen(true)} className="btn-secondary w-full">
        + Add test email
      </button>
    );
  }

  return (
    <form onSubmit={handleSubmit} className="card space-y-3 p-5">
      <h2 className="text-sm font-bold text-slate-900">Add test email</h2>
      <input
        type="email"
        required
        placeholder="From (carrier email)"
        value={fields.from_email}
        onChange={(event) => setFields({ ...fields, from_email: event.target.value })}
        className="input"
      />
      <input
        placeholder="Subject"
        value={fields.subject}
        onChange={(event) => setFields({ ...fields, subject: event.target.value })}
        className="input"
      />
      <textarea
        required
        rows={4}
        placeholder="Body"
        value={fields.body}
        onChange={(event) => setFields({ ...fields, body: event.target.value })}
        className="input"
      />
      {error && (
        <p className="whitespace-pre-line rounded-xl bg-red-50 px-3 py-2 text-sm text-red-700">
          {error}
        </p>
      )}
      <div className="flex gap-2">
        <button type="submit" disabled={busy} className="btn-primary">
          {busy ? "Adding…" : "Add email"}
        </button>
        <button type="button" onClick={() => setOpen(false)} className="btn-secondary">
          Cancel
        </button>
      </div>
    </form>
  );
}
