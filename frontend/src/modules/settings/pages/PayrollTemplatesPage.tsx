import { useCallback, useEffect, useMemo, useRef, useState, type FocusEvent } from "react";
import { Link } from "react-router-dom";
import { PageHeader } from "../../../shared/components/PageHeader";
import { ConfirmDialog } from "../../../shared/components/ConfirmDialog";
import { parseApiError } from "../../../shared/api/errors";
import { useCanEdit } from "../../../app/useCanEdit";
import {
  listDocumentTemplates,
  previewDocumentTemplate,
  resetDocumentTemplate,
  saveDocumentTemplate,
  setDefaultDocumentTemplate,
  setDocumentEnabled,
  type DocumentKind,
  type DocumentLayout,
  type DocumentOptions,
} from "../../payroll/api";
import { triggerBlobDownload } from "../../payroll/utils";

/**
 * Settings → Payroll → Payslip and letter templates. Every payroll PDF (the payslip,
 * the final settlement payslip, the salary certificate, revision and bonus letters)
 * has a few layouts; HR picks the default one and adjusts what it shows. The preview
 * is the real PDF the server prints, for a made-up employee, with the unsaved changes.
 */

const LABELS: Record<string, string> = {
  show_logo: "Company logo",
  logo_size: "Logo size",
  show_address: "Company address",
  accent_color: "Accent colour",
  footer_text: "Footer note",
  show_signature: "Signature block",
  signature_image: "Signature image",
  closing_salutation: "Closing salutation",
  signer_name: "Signed by (name)",
  signer_title: "Signed by (title)",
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

const LOOK_KEYS = ["show_logo", "logo_size", "show_address", "accent_color", "footer_text"];
const SIGNATURE_KEYS = ["show_signature", "signature_image", "closing_salutation", "signer_name", "signer_title"];
const WORDING_KEYS = ["title", "intro_text", "closing_text"];
const MAX_SIGNATURE_BYTES = 250 * 1024;

/** The options that differ from what is saved: the only ones sent to the server. */
function changedOptions(saved: DocumentOptions, draft: DocumentOptions): DocumentOptions {
  const out: DocumentOptions = {};
  for (const [key, value] of Object.entries(draft)) {
    if (saved[key] !== value) out[key] = value;
  }
  return out;
}

function LayoutPreview({ kind, layout, label, optionsKey }: { kind: string; layout: string; label: string; optionsKey: string }) {
  const [url, setUrl] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    let objectUrl: string | null = null;
    setLoading(true);
    setError(null);
    setUrl(null);
    previewDocumentTemplate(kind, layout, {})
      .then((blob) => {
        if (cancelled) return;
        objectUrl = typeof URL.createObjectURL === "function" ? URL.createObjectURL(blob) : "blob:preview";
        setUrl(objectUrl);
      })
      .catch((err) => {
        if (cancelled) return;
        setError(parseApiError(err).message || "Preview unavailable");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
      if (objectUrl && typeof URL.revokeObjectURL === "function") {
        URL.revokeObjectURL(objectUrl);
      }
    };
  }, [kind, layout, optionsKey]);

  if (loading) {
    return (
      <div
        role="status"
        aria-label={`Loading ${label} preview`}
        className="h-36 rounded-md border border-slate-200 bg-slate-50 flex items-center justify-center text-xs text-slate-500 animate-pulse"
      >
        Loading preview…
      </div>
    );
  }
  if (error || !url) {
    return (
      <div
        role="alert"
        className="h-36 rounded-md border border-red-200 bg-red-50 p-3 flex items-center justify-center text-center text-xs text-red-700"
      >
        {error ?? "Preview unavailable"}
      </div>
    );
  }
  return (
    <iframe
      src={url}
      title={`${label} preview`}
      className="h-36 w-full rounded-md border border-slate-200 bg-white"
    />
  );
}

export function PayrollTemplatesPage() {
  // Edit, Set as default, Enable now / Switch off: payroll.documents configure company.
  const { canConfigure: canEdit } = useCanEdit("payroll.documents", "company");
  const [kinds, setKinds] = useState<DocumentKind[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [editing, setEditing] = useState<{ kind: string; layout: string } | null>(null);
  const [selected, setSelected] = useState<string | null>(null);

  const reload = useCallback(async () => {
    try {
      setKinds(await listDocumentTemplates());
    } catch (err) {
      setError(parseApiError(err).message);
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  function replaceKind(updated: DocumentKind) {
    setKinds((prev) => (prev ? prev.map((k) => (k.kind === updated.kind ? updated : k)) : prev));
  }

  async function makeDefault(kind: DocumentKind, layout: DocumentLayout) {
    setBusy(`${kind.kind}:${layout.layout}`);
    setError(null);
    setStatus(null);
    try {
      replaceKind(await setDefaultDocumentTemplate(kind.kind, layout.layout));
      setStatus(`${layout.label} is now the default ${kind.label.toLowerCase()}.`);
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(null);
    }
  }

  async function switchLetter(kind: DocumentKind, enabled: boolean) {
    setBusy(`enable:${kind.kind}`);
    setError(null);
    setStatus(null);
    try {
      replaceKind(await setDocumentEnabled(kind.kind, enabled));
      setStatus(enabled ? `${kind.label} is switched on.` : `${kind.label} is switched off.`);
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(null);
    }
  }

  async function quickPreview(kind: DocumentKind, layout: DocumentLayout) {
    setBusy(`preview:${kind.kind}:${layout.layout}`);
    setError(null);
    try {
      const blob = await previewDocumentTemplate(kind.kind, layout.layout, {});
      const url = URL.createObjectURL(blob);
      window.open(url, "_blank", "noopener");
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(null);
    }
  }

  const editingKind = editing && kinds?.find((k) => k.kind === editing.kind);
  const editingLayout = editingKind?.layouts.find((l) => l.layout === editing?.layout);
  const current = kinds?.find((k) => k.kind === selected) ?? kinds?.[0] ?? null;

  const groups: { title: string; group: DocumentKind["group"] }[] = [
    { title: "Payslip", group: "payslip" },
    { title: "Letter templates", group: "letter" },
  ];

  return (
    <div className="flex flex-col h-full bg-white">
      <PageHeader title="Payslip and letter templates" />
      <div className="px-8 py-6 flex-1 overflow-auto">
        {error && (
          <p role="alert" className="mb-4 text-sm text-red-700 border border-red-200 rounded-md px-4 py-3">
            {error}
          </p>
        )}
        {status && (
          <p role="status" className="mb-4 text-sm text-slate-700 border border-slate-200 rounded-md px-4 py-3">
            {status}
          </p>
        )}
        {!kinds || !current ? (
          !error && <p className="text-slate-400">Loading templates…</p>
        ) : (
          <div className="flex flex-col md:flex-row gap-6">
            <nav aria-label="Template types" className="md:w-60 shrink-0 rounded-xl border border-slate-200 bg-slate-50/60 p-3 self-start">
              {groups.map((g) => (
                <div key={g.group} className="mb-3 last:mb-0">
                  <p className="px-2 pb-1 text-[11px] font-semibold uppercase tracking-wide text-slate-500">{g.title}</p>
                  <ul className="list-none p-0 m-0 space-y-1">
                    {kinds
                      .filter((k) => k.group === g.group)
                      .map((k) => (
                        <li key={k.kind}>
                          <button
                            type="button"
                            onClick={() => setSelected(k.kind)}
                            aria-current={k.kind === current.kind ? "page" : undefined}
                            className={`w-full text-left rounded-md px-3 py-2 text-sm flex items-center justify-between gap-2 ${
                              k.kind === current.kind
                                ? "bg-white font-semibold text-indigo-700 shadow-sm ring-1 ring-indigo-200"
                                : "text-slate-700 hover:bg-white"
                            }`}
                          >
                            <span>{k.label}</span>
                            {k.enabled === false && (
                              <span className="text-[10px] font-medium rounded bg-slate-200 px-1.5 py-0.5 text-slate-600">Off</span>
                            )}
                          </button>
                        </li>
                      ))}
                  </ul>
                </div>
              ))}
            </nav>

            <section aria-labelledby="kind-title" className="flex-1 min-w-0">
              <div className="flex flex-wrap items-start justify-between gap-2 mb-4">
                <div>
                  <h2 id="kind-title" className="text-lg font-semibold text-slate-900">
                    {current.label}
                  </h2>
                  <p className="text-sm text-slate-500">{current.description}</p>
                </div>
                {current.employee_download !== null && (
                  <Link
                    to="/settings/payroll-portal"
                    className={`text-xs font-medium rounded-full px-3 py-1 border ${
                      current.employee_download
                        ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                        : "border-slate-200 bg-white text-slate-500"
                    }`}
                  >
                    {current.employee_download ? "Employees can download" : "HR only"}
                  </Link>
                )}
              </div>

              {current.enabled === false && (
                <div
                  role="note"
                  className="mb-5 rounded-xl border border-amber-200 bg-amber-50 px-5 py-4 flex flex-wrap items-center justify-between gap-3"
                >
                  <div>
                    <p className="text-sm font-semibold text-amber-900">{current.label} is switched off</p>
                    <p className="text-sm text-amber-800">
                      While it is off, HR cannot issue it and employees cannot download it.
                    </p>
                  </div>
                  {canEdit && (
                    <button
                      type="button"
                      onClick={() => void switchLetter(current, true)}
                      disabled={busy === `enable:${current.kind}`}
                      className="px-4 py-2 text-sm font-medium rounded-md bg-indigo-600 text-white hover:bg-indigo-700 disabled:opacity-50"
                    >
                      Enable now
                    </button>
                  )}
                </div>
              )}
              {current.enabled === true && (
                <p className="mb-5 text-sm text-slate-600">
                  This letter is switched on. Who may download it themselves is set in{" "}
                  <Link to="/settings/payroll-portal" className="text-indigo-700 underline">
                    Employee payroll portal
                  </Link>
                  .{" "}
                  {canEdit && (
                    <button
                      type="button"
                      onClick={() => void switchLetter(current, false)}
                      disabled={busy === `enable:${current.kind}`}
                      className="text-slate-500 underline hover:text-slate-700 disabled:opacity-50"
                    >
                      Switch off
                    </button>
                  )}
                </p>
              )}

              <ul className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-4" aria-label={`${current.label} layouts`}>
                {current.layouts.map((layout) => (
                  <li
                    key={layout.layout}
                    aria-label={layout.label}
                    className={`relative rounded-lg border bg-white p-3 shadow-sm ${
                      layout.is_default ? "border-indigo-400 ring-1 ring-indigo-200" : "border-slate-200"
                    }`}
                  >
                    {layout.is_default && (
                      <span className="absolute right-3 top-3 z-10 rounded-full bg-indigo-600 px-2 py-0.5 text-[11px] font-semibold text-white">
                        Default
                      </span>
                    )}
                    <LayoutPreview
                      kind={current.kind}
                      layout={layout.layout}
                      label={layout.label}
                      optionsKey={JSON.stringify(layout.options)}
                    />
                    <div className="mt-3 flex items-center gap-2">
                      <h4 className="text-sm font-semibold text-slate-900">{layout.label}</h4>
                      {layout.is_custom && (
                        <span className="rounded bg-amber-50 px-1.5 py-0.5 text-[11px] font-medium text-amber-700">
                          Customised
                        </span>
                      )}
                    </div>
                    <p className="text-xs text-slate-500 min-h-[2rem]">{layout.description}</p>
                    <div className="mt-3 flex flex-wrap gap-2">
                      {canEdit && (
                        <button
                          type="button"
                          onClick={() => setEditing({ kind: current.kind, layout: layout.layout })}
                          aria-label={`Edit ${current.label} – ${layout.label}`}
                          className="px-3 py-1.5 text-xs font-medium rounded-md bg-indigo-600 text-white hover:bg-indigo-700"
                        >
                          Edit
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => void quickPreview(current, layout)}
                        disabled={busy === `preview:${current.kind}:${layout.layout}`}
                        aria-label={`Preview ${current.label} – ${layout.label}`}
                        className="px-3 py-1.5 text-xs font-medium rounded-md border border-slate-300 text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                      >
                        Preview
                      </button>
                      {canEdit && !layout.is_default && (
                        <button
                          type="button"
                          onClick={() => void makeDefault(current, layout)}
                          disabled={busy === `${current.kind}:${layout.layout}`}
                          aria-label={`Set ${layout.label} as default ${current.label}`}
                          className="px-3 py-1.5 text-xs font-medium rounded-md border border-slate-300 text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                        >
                          Set as default
                        </button>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            </section>
          </div>
        )}
      </div>
      {editingKind && editingLayout && (
        <TemplateEditor
          kind={editingKind}
          layout={editingLayout}
          onSaved={(updated, message) => {
            replaceKind(updated);
            setStatus(message);
          }}
          onClose={() => setEditing(null)}
        />
      )}
    </div>
  );
}

interface EditorProps {
  kind: DocumentKind;
  layout: DocumentLayout;
  onSaved: (updated: DocumentKind, message: string) => void;
  onClose: () => void;
}

function TemplateEditor({ kind, layout, onSaved, onClose }: EditorProps) {
  const [draft, setDraft] = useState<DocumentOptions>(layout.options);
  const [saved, setSaved] = useState<DocumentOptions>(layout.options);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [confirm, setConfirm] = useState<"reset" | "close" | null>(null);
  const lastText = useRef<{ key: string; el: HTMLTextAreaElement | HTMLInputElement } | null>(null);
  const urlRef = useRef<string | null>(null);

  const keys = Object.keys(kind.default_options);
  const has = (key: string) => keys.includes(key);
  const showKeys = keys.filter((k) => k.startsWith("show_") && !LOOK_KEYS.includes(k) && !SIGNATURE_KEYS.includes(k));
  const changes = useMemo(() => changedOptions(saved, draft), [saved, draft]);
  const dirty = Object.keys(changes).length > 0;

  // The preview follows the draft, a moment after the last change.
  useEffect(() => {
    let cancelled = false;
    const timer = setTimeout(async () => {
      setPreviewing(true);
      try {
        const blob = await previewDocumentTemplate(kind.kind, layout.layout, changes);
        if (cancelled) return;
        const url = URL.createObjectURL(blob);
        if (urlRef.current) URL.revokeObjectURL(urlRef.current);
        urlRef.current = url;
        setPreviewUrl(url);
        setPreviewError(null);
      } catch (err) {
        if (!cancelled) setPreviewError(parseApiError(err).message);
      } finally {
        if (!cancelled) setPreviewing(false);
      }
    }, 500);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [kind.kind, layout.layout, changes]);

  useEffect(
    () => () => {
      if (urlRef.current) URL.revokeObjectURL(urlRef.current);
    },
    [],
  );

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape" && !confirm) requestClose();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  function set(key: string, value: string | number | boolean | null) {
    setDraft((prev) => ({ ...prev, [key]: value }));
  }

  function requestClose() {
    if (dirty) setConfirm("close");
    else onClose();
  }

  async function save() {
    setSaving(true);
    setError(null);
    try {
      const updated = await saveDocumentTemplate(kind.kind, layout.layout, changes);
      const fresh = updated.layouts.find((l) => l.layout === layout.layout);
      if (fresh) {
        setSaved(fresh.options);
        setDraft(fresh.options);
      }
      onSaved(updated, `${kind.label} – ${layout.label} saved.`);
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setSaving(false);
    }
  }

  async function reset() {
    setConfirm(null);
    setSaving(true);
    setError(null);
    try {
      const updated = await resetDocumentTemplate(kind.kind, layout.layout);
      const fresh = updated.layouts.find((l) => l.layout === layout.layout);
      if (fresh) {
        setSaved(fresh.options);
        setDraft(fresh.options);
      }
      onSaved(updated, `${kind.label} – ${layout.label} is back to its original settings.`);
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setSaving(false);
    }
  }

  async function downloadPreview() {
    setError(null);
    try {
      const blob = await previewDocumentTemplate(kind.kind, layout.layout, changes);
      triggerBlobDownload(blob, `${kind.label} – ${layout.label} (sample).pdf`);
    } catch (err) {
      setError(parseApiError(err).message);
    }
  }

  function insertField(name: string) {
    const target = lastText.current ?? { key: "intro_text", el: null as unknown as HTMLTextAreaElement };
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

  function onSignatureFile(file: File | undefined) {
    if (!file) return;
    if (!["image/png", "image/jpeg"].includes(file.type)) {
      setError("The signature must be a PNG or JPEG image.");
      return;
    }
    if (file.size > MAX_SIGNATURE_BYTES) {
      setError("The signature image must be 250 KB or smaller.");
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      setError(null);
      set("signature_image", String(reader.result));
    };
    reader.readAsDataURL(file);
  }

  function toggle(key: string) {
    const id = `opt-${key}`;
    const checked = Boolean(draft[key]);
    return (
      <div key={key} className="flex items-center justify-between py-1.5">
        <label htmlFor={id} className="text-sm text-slate-700">
          {LABELS[key] ?? key}
        </label>
        <button
          id={id}
          type="button"
          role="switch"
          aria-checked={checked}
          onClick={() => set(key, !checked)}
          className={`relative inline-flex h-5 w-9 shrink-0 rounded-full border-2 border-transparent transition-colors ${
            checked ? "bg-indigo-600" : "bg-slate-300"
          }`}
        >
          <span
            className={`inline-block h-4 w-4 rounded-full bg-white shadow transition ${checked ? "translate-x-4" : "translate-x-0"}`}
          />
        </button>
      </div>
    );
  }

  function textInput(key: string, multiline = false) {
    const id = `opt-${key}`;
    const common = {
      id,
      value: String(draft[key] ?? ""),
      onFocus: (e: FocusEvent<HTMLTextAreaElement | HTMLInputElement>) => {
        lastText.current = { key, el: e.currentTarget };
      },
      className: "mt-1 w-full border border-slate-300 rounded-md px-2.5 py-1.5 text-sm",
    };
    return (
      <div key={key} className="py-1.5">
        <label htmlFor={id} className="block text-sm text-slate-700">
          {LABELS[key] ?? key}
        </label>
        {multiline ? (
          <textarea {...common} rows={4} onChange={(e) => set(key, e.target.value)} />
        ) : (
          <input {...common} type="text" onChange={(e) => set(key, e.target.value)} />
        )}
      </div>
    );
  }

  const panel = "rounded-lg border border-slate-200 bg-white p-4 mb-4";

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="template-editor-title"
      className="fixed inset-0 z-[100] w-screen h-screen flex flex-col bg-slate-100"
    >
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-white px-6 py-3">
        <div>
          <h2 id="template-editor-title" className="text-base font-semibold text-slate-900">
            {kind.label} – {layout.label}
          </h2>
          <p className="text-xs text-slate-500">
            {dirty ? "Unsaved changes. The preview shows them." : "All changes saved."}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => setConfirm("reset")}
            disabled={saving || (!layout.is_custom && !dirty)}
            className="px-3 py-2 text-sm rounded-md border border-slate-300 text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            Reset to original
          </button>
          <button
            type="button"
            onClick={() => void downloadPreview()}
            className="px-3 py-2 text-sm rounded-md border border-slate-300 text-slate-700 hover:bg-slate-50"
          >
            Download sample
          </button>
          <button
            type="button"
            onClick={requestClose}
            className="px-3 py-2 text-sm rounded-md border border-slate-300 text-slate-700 hover:bg-slate-50"
          >
            Close
          </button>
          <button
            type="button"
            onClick={() => void save()}
            disabled={!dirty || saving}
            className="px-4 py-2 text-sm font-medium rounded-md bg-indigo-600 text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            {saving ? "Saving…" : "Save"}
          </button>
        </div>
      </header>
      {error && (
        <p role="alert" className="mx-6 mt-3 text-sm text-red-700 border border-red-200 bg-white rounded-md px-4 py-2">
          {error}
        </p>
      )}
      <div className="flex flex-1 min-h-0 flex-col lg:flex-row">
        <aside aria-label="Template options" className="w-full lg:w-[380px] shrink-0 overflow-auto p-4">
          <section className={panel} aria-labelledby="opts-look">
            <h3 id="opts-look" className="text-sm font-semibold text-slate-900 mb-1">
              Look
            </h3>
            {has("show_logo") && toggle("show_logo")}
            {has("logo_size") && (
              <div className="py-1.5">
                <label htmlFor="opt-logo_size" className="flex justify-between text-sm text-slate-700">
                  <span>{LABELS.logo_size}</span>
                  <span className="text-slate-500">{String(draft.logo_size)} pt</span>
                </label>
                <input
                  id="opt-logo_size"
                  type="range"
                  min={32}
                  max={160}
                  step={4}
                  value={Number(draft.logo_size ?? 56)}
                  disabled={!draft.show_logo}
                  onChange={(e) => set("logo_size", Number(e.target.value))}
                  className="w-full"
                />
              </div>
            )}
            {has("show_address") && toggle("show_address")}
            {has("accent_color") && (
              <div className="flex items-center justify-between py-1.5">
                <label htmlFor="opt-accent_color" className="text-sm text-slate-700">
                  {LABELS.accent_color}
                </label>
                <input
                  id="opt-accent_color"
                  type="color"
                  value={String(draft.accent_color ?? "#2563eb")}
                  onChange={(e) => set("accent_color", e.target.value)}
                  className="h-8 w-12 cursor-pointer rounded border border-slate-300"
                />
              </div>
            )}
            {has("footer_text") && textInput("footer_text")}
          </section>

          {showKeys.length > 0 && (
            <section className={panel} aria-labelledby="opts-show">
              <h3 id="opts-show" className="text-sm font-semibold text-slate-900 mb-1">
                What it shows
              </h3>
              {showKeys.map((k) => toggle(k))}
              {(has("show_tax_id") || has("show_bank_account")) && (
                <p className="mt-2 text-xs text-slate-500">
                  Tax numbers and bank accounts always print masked: only the last digits show.
                </p>
              )}
            </section>
          )}

          {WORDING_KEYS.some(has) && (
            <section className={panel} aria-labelledby="opts-wording">
              <h3 id="opts-wording" className="text-sm font-semibold text-slate-900 mb-1">
                Wording
              </h3>
              {has("title") && textInput("title")}
              {has("intro_text") && textInput("intro_text", true)}
              {has("closing_text") && textInput("closing_text", true)}
              {kind.fields.length > 0 && (
                <div className="mt-2">
                  <p className="text-xs text-slate-500 mb-1.5">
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
          )}

          {has("show_signature") && (
            <section className={panel} aria-labelledby="opts-signature">
              <h3 id="opts-signature" className="text-sm font-semibold text-slate-900 mb-1">
                Signature
              </h3>
              {toggle("show_signature")}
              {Boolean(draft.show_signature) && (
                <>
                  {has("closing_salutation") && textInput("closing_salutation")}
                  {has("signer_name") && textInput("signer_name")}
                  {has("signer_title") && textInput("signer_title")}
                  {has("signature_image") && (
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
                          <button
                            type="button"
                            onClick={() => set("signature_image", null)}
                            className="text-xs text-red-600 hover:underline"
                          >
                            Remove
                          </button>
                        </div>
                      ) : (
                        <p className="text-xs text-slate-500">PNG or JPEG, up to 250 KB.</p>
                      )}
                      <input
                        id="opt-signature_image"
                        type="file"
                        accept="image/png,image/jpeg"
                        onChange={(e) => {
                          onSignatureFile(e.target.files?.[0]);
                          e.target.value = "";
                        }}
                        className="mt-1 block w-full text-xs"
                      />
                    </div>
                  )}
                </>
              )}
            </section>
          )}
        </aside>
        <section aria-label="Preview" className="relative flex-1 min-h-[480px] p-4">
          {previewing && (
            <span className="absolute right-6 top-6 z-10 rounded bg-white/90 px-2 py-1 text-xs text-slate-500 shadow">
              Updating preview…
            </span>
          )}
          {previewError ? (
            <p role="alert" className="text-sm text-red-700 border border-red-200 bg-white rounded-md px-4 py-3">
              {previewError}
            </p>
          ) : previewUrl ? (
            <iframe
              title="Template preview"
              src={previewUrl}
              className="h-full w-full rounded-lg border border-slate-200 bg-white shadow-sm"
            />
          ) : (
            <p className="text-sm text-slate-400">Preparing the preview…</p>
          )}
        </section>
      </div>
      <ConfirmDialog
        open={confirm === "reset"}
        title="Reset to the original?"
        message={`Every change to ${kind.label} – ${layout.label} goes back to the product's original settings. Whether it is the default stays as it is.`}
        confirmLabel="Reset"
        danger
        busy={saving}
        onConfirm={() => void reset()}
        onCancel={() => setConfirm(null)}
      />
      <ConfirmDialog
        open={confirm === "close"}
        title="Close without saving?"
        message="Your changes to this template have not been saved."
        confirmLabel="Close without saving"
        danger
        onConfirm={() => {
          setConfirm(null);
          onClose();
        }}
        onCancel={() => setConfirm(null)}
      />
    </div>
  );
}
