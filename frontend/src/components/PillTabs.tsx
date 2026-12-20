interface PillTabsProps<T extends string> {
  tabs: { value: T; label: string }[];
  active: T;
  onSelect: (value: T) => void;
}

export function PillTabs<T extends string>({ tabs, active, onSelect }: PillTabsProps<T>) {
  return (
    <nav className="flex flex-wrap gap-2">
      {tabs.map(({ value, label }) => (
        <button
          key={value}
          type="button"
          onClick={() => onSelect(value)}
          className={`rounded-full px-4 py-1.5 text-sm font-semibold transition ${
            active === value
              ? "bg-linear-to-r from-[#4F46E5] to-[#9333EA] text-white shadow-md shadow-indigo-200"
              : "bg-white text-slate-600 shadow-sm hover:text-slate-900"
          }`}
        >
          {label}
        </button>
      ))}
    </nav>
  );
}
