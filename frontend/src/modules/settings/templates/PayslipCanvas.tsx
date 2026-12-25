import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { parseApiError } from "../../../shared/api/errors";
import { CompanyLogo } from "../../../shared/components/CompanyLogo";
import {
  getPayslipPreviewData,
  type DocumentKind,
  type DocumentLayout,
  type PayslipPreview,
  type PreviewLine,
} from "../../payroll/api";
import { ColourField, NumberField, SignatureField, TextField, Toggle } from "./fields";
import type { TemplateDraft } from "./useTemplateDraft";

/** The blocks of a payslip in their standard order (app/core/document_layouts.py). */
export const PAYSLIP_BLOCKS = ["header", "details", "earnings", "deductions", "net_pay", "signature", "footer"] as const;
type Block = (typeof PAYSLIP_BLOCKS)[number];

const BLOCK_LABELS: Record<Block, string> = {
  header: "Header",
  details: "Employee details",
  earnings: "Earnings table",
  deductions: "Deductions table",
  net_pay: "Net pay",
  signature: "Signatory",
  footer: "Footer",
};

/** Which options each block's editor offers (only those the document kind has). */
const BLOCK_OPTIONS: Record<Block, string[]> = {
  header: ["show_logo", "logo_size", "show_address", "accent_color", "font_size"],
  details: [
    "show_designation",
    "show_department",
    "show_work_location",
    "show_date_of_joining",
    "show_pay_date",
    "show_tax_id",
    "show_bank_account",
    "show_statutory_ids",
  ],
  earnings: ["show_ytd"],
  deductions: ["show_ytd"],
  net_pay: ["show_net_in_words", "show_reimbursements", "show_employer_contributions"],
  signature: ["show_signature", "closing_salutation", "signer_name", "signer_title", "signature_image"],
  footer: ["footer_text"],
};

function codes(raw: unknown): string[] {
  return String(raw ?? "")
    .split(",")
    .map((c) => c.trim())
    .filter(Boolean);
}

interface Props {
  kind: DocumentKind;
  layout: DocumentLayout;
  edit: TemplateDraft;
  canEdit: boolean;
}

/** The live preview (S54, S55). Every figure is the server's (Rule 13): the screen only
 * lays out what `preview-data` returns for the saved options plus the unsaved draft.
 * Clicking a block opens that block's settings next to it. */
export function PayslipCanvas({ kind, layout, edit, canEdit }: Props) {
  const [preview, setPreview] = useState<PayslipPreview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [attempt, setAttempt] = useState(0);
  const [open, setOpen] = useState<Block | null>(null);
  const popover = useRef<HTMLDivElement | null>(null);
  const { optionChanges } = edit;

  // An opened block's settings take the focus on their first control; Escape closes
  // them and gives the focus back to the block.
  useEffect(() => {
    if (!open) return;
    const box = popover.current;
    (
      box?.querySelector<HTMLElement>("[role=switch], input, textarea, select") ??
      box?.querySelector<HTMLElement>("button")
    )?.focus();
  }, [open]);

  function close() {
    const block = open;
    setOpen(null);
    if (block) {
      requestAnimationFrame(() =>
        document.querySelector<HTMLElement>(`[data-block="${block}"]`)?.focus(),
      );
    }
  }

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    const timer = setTimeout(() => {
      getPayslipPreviewData(kind.kind, layout.layout, optionChanges)
        .then((data) => {
          if (cancelled) return;
          setPreview(data);
          setError(null);
        })
        .catch((err) => !cancelled && setError(parseApiError(err).message))
        .finally(() => !cancelled && setLoading(false));
    }, 250);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [kind.kind, layout.layout, optionChanges, attempt]);

  if (!preview) {
    return error ? (
      <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700">
        <p>The preview could not be drawn: {error}</p>
        <button type="button" onClick={() => setAttempt((n) => n + 1)} className="mt-2 underline">
          Try again
        </button>
      </div>
    ) : (
      <p role="status" className="text-sm text-slate-500">
        Drawing the preview…
      </p>
    );
  }

  const o = preview.options;
  const has = (key: string) => key in kind.default_options;
  const accent = String(o.accent_color ?? "#2563eb");
  const shown = new Set(preview.blocks);
  const hiddenBlocks = PAYSLIP_BLOCKS.filter((b) => !shown.has(b));

  function setBlocks(next: Set<string>) {
    edit.set("blocks", PAYSLIP_BLOCKS.filter((b) => next.has(b)));
  }

  function move(block: Block, by: -1 | 1) {
    const order = [...preview!.blocks];
    const i = order.indexOf(block);
    const j = i + by;
    if (i < 0 || j < 0 || j >= order.length) return;
    [order[i], order[j]] = [order[j], order[i]];
    edit.set("block_order", order.join(","));
  }

  function toggleComponent(code: string) {
    const current = codes(edit.draft.hidden_components);
    const next = current.includes(code) ? current.filter((c) => c !== code) : [...current, code];
    edit.set("hidden_components", next.join(","));
  }

  function editor(block: Block) {
    const field = { draft: edit.draft, set: edit.set, readOnly: !canEdit };
    const index = preview!.blocks.indexOf(block);
    const keys = BLOCK_OPTIONS[block].filter(has);
    const kindOf = block === "earnings" ? "earning" : block === "deductions" ? "deduction" : null;
    return (
      <div
        ref={popover}
        role="dialog"
        aria-labelledby={`block-${block}-title`}
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            e.stopPropagation();
            close();
          }
        }}
        className="my-2 rounded-lg border border-indigo-200 bg-white p-3 shadow-lg text-left"
      >
        <div className="flex items-center justify-between">
          <h4 id={`block-${block}-title`} className="text-sm font-semibold text-slate-900">
            {BLOCK_LABELS[block]} settings
          </h4>
          <button type="button" onClick={close} className="text-xs text-slate-500 underline">
            Done
          </button>
        </div>
        {keys.map((key) =>
          key === "logo_size" ? (
            <NumberField key={key} name={key} {...field} min={32} max={160} step={4} unit="pt" />
          ) : key === "font_size" ? (
            <NumberField key={key} name={key} {...field} min={7} max={12} step={0.5} unit="pt" />
          ) : key === "accent_color" ? (
            <ColourField key={key} name={key} {...field} />
          ) : key === "signature_image" ? (
            <SignatureField key={key} {...field} onError={edit.setError} />
          ) : key.startsWith("show_") ? (
            <Toggle key={key} name={key} {...field} />
          ) : (
            <TextField key={key} name={key} {...field} />
          ),
        )}
        {kindOf && (
          <fieldset className="mt-2">
            <legend className="text-xs font-medium text-slate-600">Components printed</legend>
            {preview!.components
              .filter((c) => c.type === kindOf)
              .map((c) => (
                <label key={c.code} className="flex items-center gap-2 py-0.5 text-sm text-slate-700">
                  <input
                    type="checkbox"
                    checked={c.shown}
                    disabled={!canEdit}
                    onChange={() => toggleComponent(c.code)}
                  />
                  {c.name} <span className="text-xs text-slate-400">({c.code})</span>
                </label>
              ))}
            <p className="text-xs text-slate-500">Totals and net pay stay the run's own figures.</p>
          </fieldset>
        )}
        {canEdit && (
          <div className="mt-3 flex flex-wrap gap-2 border-t border-slate-100 pt-2">
            {index > 0 && (
              <button type="button" onClick={() => move(block, -1)} className="rounded border px-2 py-1 text-xs">
                Move up
              </button>
            )}
            {index < preview!.blocks.length - 1 && (
              <button type="button" onClick={() => move(block, 1)} className="rounded border px-2 py-1 text-xs">
                Move down
              </button>
            )}
            <button
              type="button"
              onClick={() => {
                const next = new Set(shown);
                next.delete(block);
                setBlocks(next);
                setOpen(null);
              }}
              className="rounded border border-red-200 px-2 py-1 text-xs text-red-700"
            >
              Leave this block off
            </button>
          </div>
        )}
      </div>
    );
  }

  function region(block: Block, body: ReactNode) {
    const label = BLOCK_LABELS[block];
    const activate = () => setOpen(open === block ? null : block);
    return (
      <div key={block} className="relative">
        <div
          role="button"
          data-block={block}
          tabIndex={0}
          aria-label={canEdit ? `Edit ${label.toLowerCase()}` : `View ${label.toLowerCase()} settings`}
          aria-expanded={open === block}
          onClick={activate}
          onKeyDown={(e: KeyboardEvent) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              activate();
            }
          }}
          className={`cursor-pointer rounded px-1 py-1 outline-none ring-indigo-300 hover:ring-2 focus:ring-2 ${
            open === block ? "ring-2" : ""
          }`}
        >
          {body}
        </div>
        {open === block && editor(block)}
      </div>
    );
  }

  const table = (heading: string, lines: PreviewLine[], label: string, total: string, ytd: string | null) => (
    <table className="w-full border-collapse">
      <thead>
        <tr style={{ color: accent }} className="text-left uppercase">
          <th className="py-1 font-semibold">{heading}</th>
          <th className="py-1 text-right font-semibold">Amount</th>
          {preview.show_ytd && <th className="py-1 text-right font-semibold">YTD</th>}
        </tr>
      </thead>
      <tbody>
        {lines.map((line) => (
          <tr key={line.name} className="border-t border-slate-100">
            <td className="py-0.5">{line.name}</td>
            <td className="py-0.5 text-right">{line.amount}</td>
            {preview.show_ytd && <td className="py-0.5 text-right">{line.ytd ?? ""}</td>}
          </tr>
        ))}
        <tr className="border-t border-slate-300 font-semibold">
          <td className="py-1">{label}</td>
          <td className="py-1 text-right">{total}</td>
          {preview.show_ytd && <td className="py-1 text-right">{ytd ?? ""}</td>}
        </tr>
      </tbody>
    </table>
  );

  const bodies: Record<Block, () => ReactNode> = {
    header: () => (
      <div>
        <div className="flex items-start justify-between gap-4 border-b pb-2" style={{ borderColor: accent }}>
          <div>
            <p className="text-base font-bold text-slate-900">{preview.company_name}</p>
            {preview.address_lines.map((line) => (
              <p key={line} className="text-slate-500">
                {line}
              </p>
            ))}
          </div>
          {o.show_logo && preview.has_logo && (
            <span aria-label="Company logo">
              <CompanyLogo name={preview.company_name} size={Math.round(Number(o.logo_size ?? 56) / 2)} />
            </span>
          )}
        </div>
        <p className="mt-2 text-sm font-semibold text-slate-900">{preview.title}</p>
      </div>
    ),
    details: () => (
      <div>
        <dl className="grid grid-cols-2 gap-x-4 gap-y-0.5">
          {preview.details.map((d) => (
            <div key={d.label} className="flex gap-2">
              <dt className="text-slate-500">{d.label}</dt>
              <dd className="font-semibold text-slate-800">{d.value}</dd>
            </div>
          ))}
        </dl>
        {preview.days_line && <p className="mt-1 text-slate-500">{preview.days_line}</p>}
      </div>
    ),
    earnings: () => table("Earnings", preview.earnings, "Gross Earnings", preview.gross_total, preview.gross_ytd),
    deductions: () =>
      table("Deductions", preview.deductions, "Total Deductions", preview.deductions_total, preview.deductions_ytd),
    net_pay: () => (
      <div>
        {preview.summary_rows.map((r) => (
          <p key={r.label} className="flex justify-between">
            <span>{r.label}</span>
            <span>{r.value}</span>
          </p>
        ))}
        {preview.reimbursements && <p>Reimbursements paid with this salary: {preview.reimbursements}</p>}
        <div className="mt-1 flex items-center justify-between rounded px-2 py-1.5" style={{ background: `${accent}14` }}>
          <span className="font-semibold">
            {preview.net_label} <span className="text-slate-500">({preview.net_formula})</span>
          </span>
          <span className="text-sm font-bold">{preview.net_pay}</span>
        </div>
        {preview.net_words && <p className="mt-0.5 text-slate-500">{preview.net_words}</p>}
        {preview.employer_contributions.length > 0 && (
          <div className="mt-2">
            <p className="font-semibold">Benefits paid by the employer</p>
            {preview.employer_contributions.map((c) => (
              <p key={c.name} className="flex justify-between">
                <span>{c.name}</span>
                <span>{c.amount}</span>
              </p>
            ))}
          </div>
        )}
      </div>
    ),
    signature: () =>
      o.show_signature ? (
        <div className="text-right">
          {o.closing_salutation && <p>{String(o.closing_salutation)}</p>}
          <p className="mt-4 font-semibold">{String(o.signer_name || "Authorised signatory")}</p>
          {o.signer_title && <p className="text-slate-500">{String(o.signer_title)}</p>}
        </div>
      ) : (
        <p className="text-slate-400">Signatory block (switched off)</p>
      ),
    footer: () => <p className="text-center text-slate-500">{String(o.footer_text || "Footer (empty)")}</p>,
  };

  return (
    <div>
      <div className="mb-2 flex items-center justify-between text-xs text-slate-500">
        <span>Sample employee and amounts, in your company's letterhead, components and currency.</span>
        {loading && <span role="status">Updating…</span>}
      </div>
      {error && (
        <p role="alert" className="mb-2 rounded border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
          {error}
        </p>
      )}
      <article
        aria-label="Payslip preview"
        className="space-y-3 rounded-lg border border-slate-200 bg-white p-6 shadow-sm"
        style={{ fontSize: `${Number(o.font_size ?? 8.5) + 3.5}px` }}
      >
        {preview.blocks.filter((b): b is Block => b in bodies).map((block) => region(block, bodies[block]()))}
      </article>
      {canEdit && hiddenBlocks.length > 0 && (
        <div className="mt-3 flex flex-wrap items-center gap-2 text-xs" aria-label="Blocks left off">
          <span className="text-slate-500">Left off:</span>
          {hiddenBlocks.map((b) => (
            <button
              key={b}
              type="button"
              onClick={() => setBlocks(new Set([...shown, b]))}
              className="rounded-full border border-slate-300 px-2 py-0.5 text-slate-700 hover:bg-slate-50"
            >
              Put back {BLOCK_LABELS[b].toLowerCase()}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
