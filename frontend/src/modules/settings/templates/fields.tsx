import type { FocusEvent } from "react";
import type { DocumentOptions } from "../../payroll/api";

/** What each template option is called on screen. Payslip options are catalogue
 * settings (`payslip_template.<option>`, see PAYSLIP_TEMPLATE_SETTINGS_KEYS). */
export const LABELS: Record<string, string> = {
  show_logo: "Company logo",
  logo_size: "Logo height",
  show_address: "Company address",
  accent_color: "Accent colour",
  font_size: "Type size",
  footer_text: "Footer text",
  show_signature: "Signature block",
  signature_image: "Signature image",
  closing_salutation: "Closing line",
  signer_name: "Signatory name",
  signer_title: "Signatory title",
  show_designation: "Designation",
  show_department: "Department",
  show_work_location: "Work location",
  show_date_of_joining: "Date of joining",
  show_pay_date: "Pay date",
  show_tax_id: "Tax number (masked)",
  show_statutory_ids: "Statutory numbers (e.g. UAN, PF, ESI)",
  show_bank_account: "Bank account (masked)",
  show_ytd: "Year-to-date column",
  show_employer_contributions: "Employer contributions",
  show_net_in_words: "Net pay in words",
  show_reimbursements: "Reimbursements",
  show_annual_column: "Annual amounts column",
  title: "Document title",
  intro_text: "Opening paragraph",
  closing_text: "Closing paragraph",
};

export const MAX_SIGNATURE_BYTES = 250 * 1024;

interface FieldProps {
  name: string;
  draft: DocumentOptions;
  set: (key: string, value: DocumentOptions[string]) => void;
  readOnly: boolean;
}

export function Toggle({ name, draft, set, readOnly }: FieldProps) {
  const id = `opt-${name}`;
  const checked = Boolean(draft[name]);
  return (
    <div className="flex items-center justify-between gap-3 py-1.5">
      <label htmlFor={id} className="text-sm text-slate-700">
        {LABELS[name] ?? name}
      </label>
      {readOnly ? (
        <span id={id} className="text-xs text-slate-500">{checked ? "Shown" : "Hidden"}</span>
      ) : (
        <button
          id={id}
          type="button"
          role="switch"
          aria-checked={checked}
          onClick={() => set(name, !checked)}
          className={`relative inline-flex h-5 w-9 shrink-0 rounded-full border-2 border-transparent transition-colors ${
            checked ? "bg-indigo-600" : "bg-slate-300"
          }`}
        >
          <span
            className={`inline-block h-4 w-4 rounded-full bg-white shadow transition ${checked ? "translate-x-4" : "translate-x-0"}`}
          />
        </button>
      )}
    </div>
  );
}

export function TextField({
  name,
  draft,
  set,
  readOnly,
  multiline = false,
  onFocusField,
}: FieldProps & {
  multiline?: boolean;
  onFocusField?: (key: string, el: HTMLTextAreaElement | HTMLInputElement) => void;
}) {
  const id = `opt-${name}`;
  const common = {
    id,
    value: String(draft[name] ?? ""),
    readOnly,
    onFocus: (e: FocusEvent<HTMLTextAreaElement | HTMLInputElement>) => onFocusField?.(name, e.currentTarget),
    className: "mt-1 w-full border border-slate-300 rounded-md px-2.5 py-1.5 text-sm read-only:bg-slate-50",
  };
  return (
    <div className="py-1.5">
      <label htmlFor={id} className="block text-sm text-slate-700">
        {LABELS[name] ?? name}
      </label>
      {multiline ? (
        <textarea {...common} rows={4} onChange={(e) => set(name, e.target.value)} />
      ) : (
        <input {...common} type="text" onChange={(e) => set(name, e.target.value)} />
      )}
    </div>
  );
}

export function NumberField({
  name,
  draft,
  set,
  readOnly,
  min,
  max,
  step,
  unit,
}: FieldProps & { min: number; max: number; step: number; unit: string }) {
  const id = `opt-${name}`;
  const value = Number(draft[name] ?? min);
  return (
    <div className="py-1.5">
      <label htmlFor={id} className="flex justify-between text-sm text-slate-700">
        <span>{LABELS[name] ?? name}</span>
        <span className="text-slate-500">
          {String(draft[name] ?? "")} {unit}
        </span>
      </label>
      {!readOnly && (
        <input
          id={id}
          type="range"
          min={min}
          max={max}
          step={step}
          value={value}
          onChange={(e) => set(name, name === "font_size" ? e.target.value : Number(e.target.value))}
          className="w-full"
        />
      )}
    </div>
  );
}

export function ColourField({ name, draft, set, readOnly }: FieldProps) {
  const id = `opt-${name}`;
  return (
    <div className="flex items-center justify-between py-1.5">
      <label htmlFor={id} className="text-sm text-slate-700">
        {LABELS[name] ?? name}
      </label>
      <input
        id={id}
        type="color"
        disabled={readOnly}
        value={String(draft[name] ?? "#2563eb")}
        onChange={(e) => set(name, e.target.value)}
        className="h-8 w-12 cursor-pointer rounded border border-slate-300"
      />
    </div>
  );
}

/** A PNG or JPEG signature, read as a data URL; anything else is refused before it is sent. */
export function SignatureField({
  draft,
  set,
  readOnly,
  onError,
}: Omit<FieldProps, "name"> & { onError: (message: string | null) => void }) {
  function onFile(file: File | undefined) {
    if (!file) return;
    if (!["image/png", "image/jpeg"].includes(file.type)) {
      onError("The signature must be a PNG or JPEG image.");
      return;
    }
    if (file.size > MAX_SIGNATURE_BYTES) {
      onError("The signature image must be 250 KB or smaller.");
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      onError(null);
      set("signature_image", String(reader.result));
    };
    reader.readAsDataURL(file);
  }
  return (
    <div className="py-1.5">
      <label htmlFor="opt-signature_image" className="block text-sm text-slate-700">
        {LABELS.signature_image}
      </label>
      {draft.signature_image ? (
        <div className="mt-1 flex items-center gap-3">
          <img
            src={String(draft.signature_image)}
            alt="Signature"
            className="h-12 max-w-[160px] rounded border border-slate-200 bg-white object-contain"
          />
          {!readOnly && (
            <button type="button" onClick={() => set("signature_image", null)} className="text-xs text-red-600 hover:underline">
              Remove
            </button>
          )}
        </div>
      ) : (
        <p className="text-xs text-slate-500">PNG or JPEG, up to 250 KB.</p>
      )}
      {!readOnly && (
        <input
          id="opt-signature_image"
          type="file"
          accept="image/png,image/jpeg"
          onChange={(e) => {
            onFile(e.target.files?.[0]);
            e.target.value = "";
          }}
          className="mt-1 block w-full text-xs"
        />
      )}
    </div>
  );
}
