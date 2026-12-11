import { useEffect, useState } from "react";
import { PageHeader } from "../../../shared/components/PageHeader";
import { parseApiError } from "../../../shared/api/errors";
import {
  downloadExport,
  downloadImportTemplate,
  importFile,
  listImportForms,
  type ImportForm,
  type ImportResult,
} from "../../platform/api";

/**
 * Import and export (phase 6, package 6.6). One screen for every form the engine knows:
 * download the template, fill it in, upload it. Rows that fail are listed with their
 * line number and reasons; every other row is imported. Who may import or export each
 * form is set on the Roles and permissions screen.
 */

export function ImportExportPage() {
  const [forms, setForms] = useState<ImportForm[] | null>(null);
  const [files, setFiles] = useState<Record<string, File | null>>({});
  const [results, setResults] = useState<Record<string, ImportResult>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    listImportForms()
      .then(setForms)
      .catch((err: unknown) => setError(parseApiError(err).message));
  }, []);

  async function run(form: string) {
    const file = files[form];
    if (!file) return;
    setBusy(form);
    setError(null);
    try {
      const result = await importFile(form, file);
      setResults((r) => ({ ...r, [form]: result }));
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(null);
    }
  }

  function download(fn: () => Promise<void>) {
    setError(null);
    fn().catch((err: unknown) => setError(parseApiError(err).message));
  }

  return (
    <div className="flex flex-col h-full bg-white">
      <div className="sticky top-0 z-10 bg-white border-b border-slate-200">
        <PageHeader title="Import and export" />
      </div>
      <div className="px-8 py-6 flex-1 overflow-auto max-w-4xl">
        {error && (
          <p role="alert" className="mb-4 text-sm text-red-700 border border-red-200 rounded-md px-4 py-3">
            {error}
          </p>
        )}
        <p className="mb-6 text-sm text-slate-500">
          Download a template, fill it in, and upload it as CSV (UTF-8, up to 1,000 rows). Rows with
          problems are listed below and not imported; every other row is.
        </p>
        {forms === null
          ? !error && <p className="text-slate-400">Loading…</p>
          : forms.map((form) => {
              const result = results[form.key];
              const id = `ie-${form.key}`;
              return (
                <section key={form.key} aria-labelledby={id} className="mb-8 border-b border-slate-200 pb-6">
                  <h2 id={id} className="text-base font-semibold text-slate-900">
                    {form.label}
                  </h2>
                  {form.note && <p className="text-sm text-slate-500 mt-1">{form.note}</p>}
                  <details className="mt-2 text-sm text-slate-600">
                    <summary className="cursor-pointer">Columns</summary>
                    <ul className="mt-2 list-disc pl-5">
                      {form.columns.map((c) => (
                        <li key={c.name}>
                          <code>{c.name}</code>
                          {c.required ? " (required)" : ""}
                          {c.hint ? ` — ${c.hint}` : ""}
                        </li>
                      ))}
                    </ul>
                  </details>
                  <div className="mt-3 flex flex-wrap items-center gap-3">
                    {form.can_import && (
                      <>
                        <button
                          type="button"
                          onClick={() => download(() => downloadImportTemplate(form.key))}
                          className="px-3 py-2 border border-slate-300 rounded-md text-sm"
                        >
                          Download {form.label.toLowerCase()} template
                        </button>
                        <label className="text-sm text-slate-700">
                          <span className="sr-only">{form.label} file</span>
                          <input
                            type="file"
                            accept=".csv,text/csv"
                            aria-label={`${form.label} file`}
                            onChange={(e) => setFiles((f) => ({ ...f, [form.key]: e.target.files?.[0] ?? null }))}
                          />
                        </label>
                        <button
                          type="button"
                          disabled={!files[form.key] || busy !== null}
                          onClick={() => run(form.key)}
                          className="px-3 py-2 bg-indigo-600 text-white text-sm font-medium rounded-md disabled:opacity-50"
                        >
                          {busy === form.key ? "Importing…" : `Import ${form.label.toLowerCase()}`}
                        </button>
                      </>
                    )}
                    {form.can_export && (
                      <button
                        type="button"
                        onClick={() => download(() => downloadExport(form.key))}
                        className="px-3 py-2 border border-slate-300 rounded-md text-sm"
                      >
                        Export {form.label.toLowerCase()}
                      </button>
                    )}
                  </div>
                  {result && (
                    <div role="status" className="mt-4 text-sm">
                      <p className="text-slate-800">
                        {result.imported} of {result.rows} rows imported
                        {result.failed.length ? `, ${result.failed.length} not imported` : ""}.
                      </p>
                      {result.failed.length > 0 && (
                        <table className="mt-2 w-full text-left border-t border-slate-200">
                          <thead className="text-slate-500">
                            <tr>
                              <th className="py-1 pr-4 font-medium">Line</th>
                              <th className="py-1 font-medium">Problem</th>
                            </tr>
                          </thead>
                          <tbody>
                            {result.failed.map((f) => (
                              <tr key={f.row} className="border-t border-slate-100">
                                <td className="py-1 pr-4">{f.row}</td>
                                <td className="py-1">{f.errors.join("; ")}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      )}
                    </div>
                  )}
                </section>
              );
            })}
      </div>
    </div>
  );
}
