import { useState } from "react";
import { parseApiError } from "../../../shared/api/errors";
import { writeFieldSections, type FieldSection } from "../../hr/api";

/**
 * Rename, add, reorder or remove the profile field sections (package 25 phase 3, finding 23).
 * Admin persona (hr.employee_fields, configure). Everything is saved together; the server
 * refuses removing a section that still has fields, and that message is shown as it comes.
 */
export function FieldSectionsEditor({
  sections,
  onSaved,
}: {
  sections: FieldSection[];
  onSaved: () => Promise<void> | void;
}) {
  const [open, setOpen] = useState(false);
  const [rows, setRows] = useState<{ key: string | null; name: string }[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function start() {
    setRows([...sections].sort((a, b) => a.display_order - b.display_order).map((s) => ({ key: s.key, name: s.name })));
    setError(null);
    setOpen(true);
  }

  function move(i: number, by: -1 | 1) {
    const next = [...rows];
    const j = i + by;
    if (j < 0 || j >= next.length) return;
    [next[i], next[j]] = [next[j], next[i]];
    setRows(next);
  }

  async function save() {
    const clean = rows.map((r) => ({ ...r, name: r.name.trim() }));
    if (clean.some((r) => !r.name)) {
      setError("Every section needs a name.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await writeFieldSections(clean.map((r) => (r.key ? { key: r.key, name: r.name } : { name: r.name })));
      setOpen(false);
      await onSaved();
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  if (!open) {
    return (
      <div className="mb-6">
        <button type="button" className="btn btn-sm btn-outline" onClick={start}>
          Edit sections
        </button>
      </div>
    );
  }

  return (
    <section aria-label="Field sections" className="mb-6 rounded-xl border border-slate-200 p-4 flex flex-col gap-3">
      <h2 className="text-sm font-semibold text-slate-900">Sections</h2>
      {error && (
        <p role="alert" className="text-sm text-red-700">
          {error}
        </p>
      )}
      <ol className="flex flex-col gap-2">
        {rows.map((r, i) => (
          <li key={r.key ?? `new-${i}`} className="flex items-center gap-2">
            <label className="sr-only" htmlFor={`section-name-${i}`}>
              Section {i + 1} name
            </label>
            <input
              id={`section-name-${i}`}
              className="flex-1 rounded-md border border-slate-300 px-3 py-1.5 text-sm"
              value={r.name}
              maxLength={100}
              onChange={(e) => setRows(rows.map((x, k) => (k === i ? { ...x, name: e.target.value } : x)))}
            />
            <button type="button" className="btn btn-sm btn-ghost" aria-label={`Move ${r.name} up`} onClick={() => move(i, -1)} disabled={i === 0}>
              ↑
            </button>
            <button
              type="button"
              className="btn btn-sm btn-ghost"
              aria-label={`Move ${r.name} down`}
              onClick={() => move(i, 1)}
              disabled={i === rows.length - 1}
            >
              ↓
            </button>
            <button
              type="button"
              className="btn btn-sm btn-ghost"
              aria-label={`Remove ${r.name}`}
              onClick={() => setRows(rows.filter((_, k) => k !== i))}
              disabled={rows.length === 1}
            >
              Remove
            </button>
          </li>
        ))}
      </ol>
      <div className="flex gap-2">
        <button type="button" className="btn btn-sm btn-outline" onClick={() => setRows([...rows, { key: null, name: "" }])}>
          Add section
        </button>
        <span className="flex-1" />
        <button type="button" className="btn btn-sm btn-ghost" data-esc-back onClick={() => setOpen(false)} disabled={busy}>
          Cancel
        </button>
        <button type="button" className="btn btn-sm btn-primary" onClick={() => void save()} disabled={busy}>
          {busy ? "Saving…" : "Save sections"}
        </button>
      </div>
    </section>
  );
}
