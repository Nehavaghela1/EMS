export interface CheckboxOption {
  value: string;
  label: string;
  description?: string;
  disabled?: boolean;
}

export interface CheckboxGroupProps {
  options: CheckboxOption[];
  value: string[];
  onChange: (next: string[]) => void;
  columns?: 1 | 2 | 3 | 4;
  name?: string;
}

const GRID_COLS: Record<1 | 2 | 3 | 4, string> = {
  1: "grid-cols-1",
  2: "grid-cols-1 sm:grid-cols-2",
  3: "grid-cols-1 sm:grid-cols-2 lg:grid-cols-3",
  4: "grid-cols-1 sm:grid-cols-2 lg:grid-cols-4",
};

export function CheckboxGroup({
  options,
  value,
  onChange,
  columns = 2,
  name,
}: CheckboxGroupProps) {
  const toggleValue = (optValue: string) => {
    if (value.includes(optValue)) {
      onChange(value.filter((v) => v !== optValue));
    } else {
      onChange([...value, optValue]);
    }
  };

  return (
    <div className={`grid gap-3 ${GRID_COLS[columns]}`}>
      {options.map((opt) => {
        const checked = value.includes(opt.value);
        return (
          <label
            key={opt.value}
            className={`flex items-start gap-2 p-2 rounded-control border border-border bg-surface cursor-pointer hover:bg-surface-subtle transition-colors ${
              opt.disabled ? "opacity-50 cursor-not-allowed" : ""
            }`.trim()}
          >
            <input
              type="checkbox"
              name={name}
              value={opt.value}
              checked={checked}
              disabled={opt.disabled}
              onChange={() => toggleValue(opt.value)}
              className="mt-1 h-4 w-4 rounded-control accent-accent cursor-pointer"
            />
            <span className="flex flex-col">
              <span className="text-body text-text-primary">{opt.label}</span>
              {opt.description ? (
                <span className="text-caption text-text-muted">
                  {opt.description}
                </span>
              ) : null}
            </span>
          </label>
        );
      })}
    </div>
  );
}
