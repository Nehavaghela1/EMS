import { useId, useState } from "react";
import type { SettingValue } from "../../identity/api";
import { CheckboxGroup, Select, Toggle } from "../../../shared/ui";
import type { EngineSetting } from "./api";
import { choiceLabel, MONTHS, WEEKDAYS } from "./format";

const CUSTOM = "__custom__";
const INPUT =
  "w-full rounded-control border border-border bg-surface px-3 py-2 text-body text-text-primary focus:outline-none focus:ring-2 focus:ring-accent/20 focus:border-accent disabled:opacity-50";

type InputSetting = Pick<
  EngineSetting,
  "key" | "label" | "type" | "choices" | "choice_labels" | "allow_custom" | "minimum" | "maximum"
>;

export interface SettingValueInputProps {
  setting: InputSetting;
  value: SettingValue;
  onChange: (next: SettingValue) => void;
  disabled?: boolean;
  /** Visible label is the row's; this names the control for screen readers. */
  ariaLabel?: string;
}

/** One control per setting type. It only edits; the server checks every value. */
export function SettingValueInput({ setting, value, onChange, disabled = false, ariaLabel }: SettingValueInputProps) {
  const id = useId();
  const label = ariaLabel ?? setting.label;
  const isKnownChoice = setting.choices.includes(String(value));
  const [customMode, setCustomMode] = useState(setting.allow_custom && !isKnownChoice && value !== "");

  switch (setting.type) {
    case "boolean":
      return <Toggle checked={Boolean(value)} onChange={onChange} label={label} disabled={disabled} />;
    case "choice":
      return (
        <div className="flex flex-col gap-2">
          <Select
            aria-label={label}
            value={customMode ? CUSTOM : String(value)}
            disabled={disabled}
            onChange={(e) => {
              if (e.target.value === CUSTOM) {
                setCustomMode(true);
                onChange("");
              } else {
                setCustomMode(false);
                onChange(e.target.value);
              }
            }}
          >
            {setting.choices.map((c) => (
              <option key={c} value={c}>
                {choiceLabel(setting, c)}
              </option>
            ))}
            {setting.allow_custom && <option value={CUSTOM}>Custom value…</option>}
          </Select>
          {customMode && (
            <input
              className={INPUT}
              inputMode="numeric"
              aria-label={`${label}, custom value`}
              placeholder="Type a value"
              value={String(value)}
              disabled={disabled}
              onChange={(e) => onChange(e.target.value)}
            />
          )}
        </div>
      );
    case "choices":
      return (
        <CheckboxGroup
          name={`${id}-${setting.key}`}
          columns={2}
          options={setting.choices.map((c) => ({ value: c, label: choiceLabel(setting, c), disabled }))}
          value={Array.isArray(value) ? value.map(String) : []}
          onChange={(next) => onChange(next)}
        />
      );
    case "weekdays": {
      const days = Array.isArray(value) ? (value as number[]) : [];
      return (
        <CheckboxGroup
          name={`${id}-${setting.key}`}
          columns={4}
          options={WEEKDAYS.map((d, i) => ({ value: String(i + 1), label: d, disabled }))}
          value={days.map(String)}
          onChange={(next) => onChange(next.map(Number).sort((a, b) => a - b))}
        />
      );
    }
    case "integer":
      if (setting.key === "leave.year_start_month") {
        return (
          <Select
            aria-label={label}
            value={String(value)}
            disabled={disabled}
            onChange={(e) => onChange(Number(e.target.value))}
          >
            {MONTHS.map((m, i) => (
              <option key={m} value={i + 1}>
                {m}
              </option>
            ))}
          </Select>
        );
      }
      return (
        <input
          type="number"
          className={INPUT}
          aria-label={label}
          min={setting.minimum ?? undefined}
          max={setting.maximum ?? undefined}
          step={1}
          value={value === "" ? "" : String(value)}
          disabled={disabled}
          onChange={(e) => onChange(e.target.value === "" ? "" : Number(e.target.value))}
        />
      );
    case "decimal":
      return (
        <input
          type="number"
          className={INPUT}
          aria-label={label}
          min={setting.minimum ?? undefined}
          max={setting.maximum ?? undefined}
          step="0.01"
          value={String(value)}
          disabled={disabled}
          onChange={(e) => onChange(e.target.value)}
        />
      );
    case "date":
      return (
        <input
          type="date"
          className={INPUT}
          aria-label={label}
          value={String(value ?? "")}
          disabled={disabled}
          onChange={(e) => onChange(e.target.value)}
        />
      );
    default:
      return (
        <input
          className={INPUT}
          aria-label={label}
          value={String(value ?? "")}
          disabled={disabled}
          onChange={(e) => onChange(e.target.value)}
        />
      );
  }
}

/** OverrideField keeps its draft as text; these convert a setting value to and from it. */
export function toDraft(_setting: InputSetting, value: SettingValue | null | undefined): string {
  if (value === null || value === undefined) return "";
  if (Array.isArray(value)) return value.join(",");
  return String(value);
}

export function fromDraft(setting: InputSetting, draft: string): SettingValue {
  switch (setting.type) {
    case "boolean":
      return draft === "true";
    case "integer":
      return draft === "" ? "" : Number(draft);
    case "weekdays":
      return draft
        ? draft
            .split(",")
            .map(Number)
            .filter((n) => !Number.isNaN(n))
        : [];
    case "choices":
      return draft ? draft.split(",") : [];
    default:
      return draft;
  }
}
