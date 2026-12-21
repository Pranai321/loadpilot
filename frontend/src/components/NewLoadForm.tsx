import { type FormEvent, useState } from "react";

import { createLoad } from "@/lib/api";
import { errorMessage } from "@/lib/format";
import type { LoadCreate } from "@/lib/types";

import { FormInput } from "./FormInput";
import { ErrorMessage } from "./ListState";
import { SendToCarriersPanel } from "./SendToCarriersPanel";

const EMPTY: LoadCreate = {
  reference_number: "",
  origin: "",
  destination: "",
  pickup_date: "",
  posted_rate: "",
  max_rate: "",
};

export function NewLoadForm({ onCreated, onClose }: { onCreated: () => void; onClose: () => void }) {
  const [fields, setFields] = useState<LoadCreate>(EMPTY);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // After the load is created, the form becomes the panel that offers it to carriers.
  const [createdId, setCreatedId] = useState<number | null>(null);

  function setField(name: keyof LoadCreate, value: string) {
    setFields({ ...fields, [name]: value });
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const load = await createLoad(fields);
      setFields(EMPTY);
      onCreated();
      setCreatedId(load.id);
    } catch (err) {
      // 409 duplicate reference and 422 validation errors arrive as readable messages.
      setError(errorMessage(err, "Could not create the load."));
    } finally {
      setBusy(false);
    }
  }

  if (createdId !== null) {
    return <SendToCarriersPanel loadId={createdId} onClose={onClose} />;
  }

  return (
    <form onSubmit={handleSubmit} className="card space-y-4 p-6">
      <h2 className="text-sm font-bold text-slate-900">New load</h2>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        <FormInput
          label="Reference number"
          value={fields.reference_number}
          onChange={(value) => setField("reference_number", value)}
        />
        <FormInput
          label="Origin"
          value={fields.origin}
          onChange={(value) => setField("origin", value)}
        />
        <FormInput
          label="Destination"
          value={fields.destination}
          onChange={(value) => setField("destination", value)}
        />
        <FormInput
          label="Pickup date"
          type="date"
          value={fields.pickup_date}
          onChange={(value) => setField("pickup_date", value)}
        />
        <FormInput
          label="Posted rate ($)"
          type="number"
          value={fields.posted_rate}
          onChange={(value) => setField("posted_rate", value)}
        />
        <FormInput
          label="Max rate ($)"
          type="number"
          value={fields.max_rate}
          onChange={(value) => setField("max_rate", value)}
        />
      </div>
      {error && <ErrorMessage message={error} />}
      <div className="flex gap-2">
        <button type="submit" disabled={busy} className="btn-primary">
          {busy ? "Creating…" : "Create load"}
        </button>
        <button type="button" onClick={onClose} className="btn-secondary">
          Cancel
        </button>
      </div>
    </form>
  );
}
