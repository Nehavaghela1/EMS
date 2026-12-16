export interface RadioOption {
  value: string;
  label: string;
  description?: string;
  disabled?: boolean;
}

export interface RadioGroupProps {
  options: RadioOption[];
  value: string;
  onChange: (next: string) => void;
  name: string;
  direction?: "row" | "column";
}

export function RadioGroup({
  options,
  value,
  onChange,
  name,
  direction = "column",
}: RadioGroupProps) {
  return (
    <div
      role="radiogroup"
      className={`flex ${
        direction === "row" ? "flex-wrap gap-3" : "flex-col gap-2"
      }`}
    >
      {options.map((opt) => {
        const checked = value === opt.value;
        return (
          <label
            key={opt.value}
            className={`flex items-start gap-2 p-2 rounded-control border cursor-pointer transition-colors ${
              checked
                ? "border-accent bg-accent-bg"
                : "border-border bg-surface hover:bg-surface-subtle"
            } ${opt.disabled ? "opacity-50 cursor-not-allowed" : ""}`.trim()}
          >
            <input
              type="radio"
              name={name}
              value={opt.value}
              checked={checked}
              disabled={opt.disabled}
              onChange={() => onChange(opt.value)}
              className="mt-1 h-4 w-4 accent-accent cursor-pointer"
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
