import { useEffect, useRef, useState } from "react";
import { parseApiError } from "../../../shared/api/errors";
import { previewDocumentTemplate, type DocumentKind, type DocumentLayout } from "../../payroll/api";
import { ColourField, NumberField, SignatureField, TextField, Toggle } from "./fields";
import type { TemplateDraft } from "./useTemplateDraft";

interface Props {
  kind: DocumentKind;
  layout: DocumentLayout;
  edit: TemplateDraft;
  canEdit: boolean;
}

/** A letter's wording, look and signature beside the real PDF it prints, redrawn from
 * the unsaved draft a moment after each change. */
export function LetterEditor({ kind, layout, edit, canEdit }: Props) {
  const [url, setUrl] = useState<string | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const lastText = useRef<{ key: string; el: HTMLTextAreaElement | HTMLInputElement } | null>(null);
  const urlRef = useRef<string | null>(null);
  const { optionChanges, draft, set } = edit;
  const has = (key: string) => key in kind.default_options;
  const field = { draft, set, readOnly: !canEdit };

  useEffect(() => {
    let cancelled = false;
    const timer = setTimeout(async () => {
      try {
        const blob = await previewDocumentTemplate(kind.kind, layout.layout, optionChanges);
        if (cancelled) return;
        const next = typeof URL.createObjectURL === "function" ? URL.createObjectURL(blob) : "blob:preview";
        if (urlRef.current && typeof URL.revokeObjectURL === "function") URL.revokeObjectURL(urlRef.current);
        urlRef.current = next;
        setUrl(next);
        setPreviewError(null);
      } catch (err) {
        if (!cancelled) setPreviewError(parseApiError(err).message);
      }
    }, 400);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [kind.kind, layout.layout, optionChanges]);

  function insertField(name: string) {
    const target = lastText.current ?? { key: "intro_text", el: null };
    const token = `{{ ${name} }}`;
    const current = String(draft[target.key] ?? "");
    const el = target.el;
    if (el && typeof el.selectionStart === "number") {
      const start = el.selectionStart ?? current.length;
      const end = el.selectionEnd ?? current.length;
      set(target.key, current.slice(0, start) + token + current.slice(end));
    } else {
      set(target.key, current + token);
    }
  }

  const remember = (key: string, el: HTMLTextAreaElement | HTMLInputElement) => {
    lastText.current = { key, el };
  };
  const panel = "rounded-lg border border-slate-200 bg-white p-4 mb-3";

  return (
    <div className="flex flex-col gap-4 xl:flex-row">
      <div aria-label="Letter options" className="w-full shrink-0 xl:w-[360px]">
        <section className={panel} aria-labelledby="opts-wording">
          <h3 id="opts-wording" className="mb-1 text-sm font-semibold text-slate-900">
            Wording
          </h3>
          <TextField name="title" {...field} onFocusField={remember} />
          <TextField name="intro_text" {...field} multiline onFocusField={remember} />
          <TextField name="closing_text" {...field} multiline onFocusField={remember} />
          {canEdit && kind.fields.length > 0 && (
            <div className="mt-2">
              <p className="mb-1.5 text-xs text-slate-500">
                Insert a field where the cursor is. The letter fills it in for each employee.
              </p>
              <div className="flex flex-wrap gap-1.5" role="group" aria-label="Merge fields">
                {kind.fields.map((f) => (
                  <button
                    key={f.name}
                    type="button"
                    title={`${f.description} (for example: ${f.sample})`}
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => insertField(f.name)}
                    className="rounded-full border border-indigo-200 bg-indigo-50 px-2 py-0.5 text-[11px] font-medium text-indigo-700 hover:bg-indigo-100"
                  >
                    {f.name}
                  </button>
                ))}
              </div>
            </div>
          )}
        </section>
        <section className={panel} aria-labelledby="opts-look">
          <h3 id="opts-look" className="mb-1 text-sm font-semibold text-slate-900">
            Look
          </h3>
          <Toggle name="show_logo" {...field} />
          <NumberField name="logo_size" {...field} min={32} max={160} step={4} unit="pt" />
          <Toggle name="show_address" {...field} />
          <ColourField name="accent_color" {...field} />
          {has("show_annual_column") && <Toggle name="show_annual_column" {...field} />}
          <TextField name="footer_text" {...field} />
        </section>
        <section className={panel} aria-labelledby="opts-signature">
          <h3 id="opts-signature" className="mb-1 text-sm font-semibold text-slate-900">
            Signature
          </h3>
          <Toggle name="show_signature" {...field} />
          {Boolean(draft.show_signature) && (
            <>
              <TextField name="closing_salutation" {...field} />
              <TextField name="signer_name" {...field} />
              <TextField name="signer_title" {...field} />
              <SignatureField {...field} onError={edit.setError} />
            </>
          )}
        </section>
      </div>
      <section aria-label="Preview" className="min-h-[520px] flex-1">
        {previewError ? (
          <p role="alert" className="rounded-md border border-red-200 bg-white px-4 py-3 text-sm text-red-700">
            {previewError}
          </p>
        ) : url ? (
          <iframe title="Template preview" src={url} className="h-[640px] w-full rounded-lg border border-slate-200 bg-white" />
        ) : (
          <p role="status" className="text-sm text-slate-400">
            Preparing the preview…
          </p>
        )}
      </section>
    </div>
  );
}
