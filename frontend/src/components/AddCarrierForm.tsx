import { type FormEvent, useState } from "react";

import { createCarrier } from "@/lib/api";
import { errorMessage } from "@/lib/format";
import type { CarrierCreate } from "@/lib/types";

import { FormInput } from "./FormInput";
import { ErrorMessage } from "./ListState";

const EMPTY: CarrierCreate = { name: "", mc_number: "", email: "" };

export function AddCarrierForm({ onCreated, onClose }: { onCreated: () => void; onClose: () => void }) {
  const [fields, setFields] = useState<CarrierCreate>(EMPTY);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await createCarrier(fields);
      setFields(EMPTY);
      onCreated();
      onClose();
    } catch (err) {
      // 409 duplicate MC number and 422 validation errors arrive as readable messages.
      setError(errorMessage(err, "Could not add the carrier."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} className="card space-y-4 p-6">
      <h2 className="text-sm font-bold text-slate-900">Add carrier</h2>
      <div className="grid gap-3 sm:grid-cols-3">
        <FormInput
          label="Name"
          value={fields.name}
          onChange={(value) => setFields({ ...fields, name: value })}
        />
        <FormInput
          label="MC number"
          value={fields.mc_number}
          onChange={(value) => setFields({ ...fields, mc_number: value })}
        />
        <FormInput
          label="Email"
          type="email"
          value={fields.email}
          onChange={(value) => setFields({ ...fields, email: value })}
        />
      </div>
      {error && <ErrorMessage message={error} />}
      <div className="flex gap-2">
        <button type="submit" disabled={busy} className="btn-primary">
          {busy ? "Adding…" : "Add carrier"}
        </button>
        <button type="button" onClick={onClose} className="btn-secondary">
          Cancel
        </button>
      </div>
    </form>
  );
}
