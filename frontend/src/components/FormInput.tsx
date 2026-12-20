interface FormInputProps {
  label: string;
  value: string;
  onChange: (value: string) => void;
  type?: "text" | "date" | "number" | "email";
}

export function FormInput({ label, value, onChange, type = "text" }: FormInputProps) {
  return (
    <label className="block">
      <span className="text-sm font-semibold text-slate-700">{label}</span>
      <input
        type={type}
        required
        step={type === "number" ? "0.01" : undefined}
        min={type === "number" ? "0.01" : undefined}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className="input mt-1"
      />
    </label>
  );
}
