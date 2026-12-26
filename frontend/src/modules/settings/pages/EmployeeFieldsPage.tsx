import { useEffect, useState, type DragEvent } from "react";
import { parseApiError } from "../../../shared/api/errors";
import { useCan } from "../../../app/useCan";
import {
  createCustomField,
  getEmployeeFields,
  updateCustomField,
  updateStandardField,
  writeFieldOrder,
  type CustomFieldType,
  type EmployeeField,
  type EmployeeFieldLayout,
} from "../../hr/api";
import { FieldSectionsEditor } from "../components/FieldSectionsEditor";

/**
 * Employee fields (work prompt 25): one row per field, grouped by section, with Shown
 * and Mandatory checkboxes, drag (or arrows) to reorder, and custom fields added at the
 * bottom. A protected field keeps its checkboxes, disabled, with the reason. A hidden
 * field is left out of the employee API itself, not only this screen.
 */

const TYPES: { value: CustomFieldType; label: string }[] = [
  { value: "text", label: "Text" },
  { value: "number", label: "Number" },
  { value: "date", label: "Date" },
  { value: "dropdown", label: "Dropdown" },
  { value: "checkbox", label: "Checkbox" },
  { value: "file", label: "File" },
];

const PROTECTED_REASON = "Always shown and required: the product relies on it.";

export function EmployeeFieldsPage() {
  const canEdit = useCan("hr.employee_fields", "configure", "company");
  const [layout, setLayout] = useState<EmployeeFieldLayout | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [dragKey, setDragKey] = useState<string | null>(null);
  const [draft, setDraft] = useState({ label: "", type: "text" as CustomFieldType, options: "", section: "basic", mandatory: false });

  async function reload() {
    setLayout(await getEmployeeFields());
  }

  useEffect(() => {
    reload().catch((err: unknown) => setError(parseApiError(err).message));
  }, []);

  async function act(fn: () => Promise<unknown>) {
    setError(null);
    try {
      await fn();
      await reload();
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    }
  }

  const ref = (f: EmployeeField) => (f.kind === "custom" ? (f.id as string) : f.key);

  function setShown(f: EmployeeField, shown: boolean) {
    void act(() =>
      f.kind === "custom"
        ? updateCustomField(f.id as string, { is_active: shown })
        : updateStandardField(f.key, shown ? { visible: true } : { visible: false, mandatory: false }),
    );
  }

  function setMandatory(f: EmployeeField, mandatory: boolean) {
    void act(() =>
      f.kind === "custom"
        ? updateCustomField(f.id as string, { mandatory })
        : updateStandardField(f.key, { mandatory }),
    );
  }

  /** Move a field to `section`, before the field `beforeKey` (or to the section's end). */
  function moveTo(fieldKey: string, section: string, beforeKey: string | null) {
    if (!layout) return;
    const moving = layout.fields.find((f) => ref(f) === fieldKey);
    if (!moving) return;
    const rest = layout.fields.filter((f) => ref(f) !== fieldKey);
    const placed = { ...moving, section };
    const at = beforeKey ? rest.findIndex((f) => ref(f) === beforeKey) : -1;
    if (at >= 0) rest.splice(at, 0, placed);
    else {
      const lastInSection = rest.map((f) => f.section).lastIndexOf(section);
      rest.splice(lastInSection + 1, 0, placed);
    }
    void act(() =>
      writeFieldOrder(rest.map((f) => ({ kind: f.kind, key: f.kind === "custom" ? (f.id as string) : f.key, section: f.section }))),
    );
  }

  function step(f: EmployeeField, delta: -1 | 1) {
    if (!layout) return;
    const same = layout.fields.filter((x) => x.section === f.section);
    const i = same.findIndex((x) => ref(x) === ref(f));
    const target = same[i + delta];
    if (!target) return;
    const after = delta === 1 ? same[i + 2] : target;
    moveTo(ref(f), f.section, after ? ref(after) : null);
  }

  function onDrop(e: DragEvent<HTMLElement>, section: string, beforeKey: string | null) {
    e.preventDefault();
    if (dragKey && dragKey !== beforeKey) moveTo(dragKey, section, beforeKey);
    setDragKey(null);
  }

  const customCount = layout?.fields.filter((f) => f.kind === "custom").length ?? 0;
  const optionList = draft.options.split(",").map((o) => o.trim()).filter(Boolean);
  const canAdd = draft.label.trim() !== "" && (draft.type !== "dropdown" || optionList.length > 0);

  return (
    <div className="flex flex-col h-full bg-white">
      <div className="sticky top-0 z-10 bg-white border-b border-slate-200">
      </div>
      <div className="px-8 py-6 flex-1 overflow-auto max-w-4xl">
        {error && (
          <p role="alert" className="mb-4 text-sm text-red-700 border border-red-200 rounded-md px-4 py-3">
            {error}
          </p>
        )}
        <p className="mb-6 text-sm text-slate-500">
          Choose which fields your company uses and which are required. A hidden field is not
          sent to anyone. Who may see which field is not set here.
        </p>
        {canEdit && layout && <FieldSectionsEditor sections={layout.sections} onSaved={reload} />}
        {layout === null
          ? !error && <p className="text-slate-400">Loading…</p>
          : layout.sections.map((s) => {
              const fields = layout.fields.filter((f) => f.section === s.key);
              return (
                <section
                  key={s.key}
                  aria-labelledby={`sec-${s.key}`}
                  className="mb-6 rounded-xl border border-slate-200 bg-white shadow-sm overflow-hidden"
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={(e) => onDrop(e, s.key, null)}
                >
                  <h2 id={`sec-${s.key}`} className="text-sm font-semibold text-slate-900 px-5 py-3 bg-slate-50 border-b border-slate-200">
                    {s.name}
                  </h2>
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="text-left text-xs font-medium uppercase tracking-wide text-slate-500 border-b border-slate-100">
                        <th className="py-2.5 px-5 font-medium">Field</th>
                        <th className="py-2.5 px-3 font-medium w-24">Shown</th>
                        <th className="py-2.5 px-3 font-medium w-24">Mandatory</th>
                        <th className="py-2.5 px-4 w-20" />
                      </tr>
                    </thead>
                    <tbody>
                      {fields.map((f, i) => (
                        <tr
                          key={ref(f)}
                          draggable={canEdit && !f.protected}
                          onDragStart={() => setDragKey(ref(f))}
                          onDragOver={(e) => e.preventDefault()}
                          onDrop={(e) => {
                            e.stopPropagation();
                            onDrop(e, s.key, ref(f));
                          }}
                          className="border-t border-slate-100"
                        >
                          <td className="py-2">
                            {f.label}
                            {f.kind === "custom" && (
                              <span className="ml-2 text-xs text-slate-400">
                                {TYPES.find((t) => t.value === f.field_type)?.label}
                              </span>
                            )}
                            {f.protected && <p className="text-xs text-slate-400">{PROTECTED_REASON}</p>}
                          </td>
                          <td>
                            <input
                              type="checkbox"
                              aria-label={`Show ${f.label}`}
                              checked={f.visible}
                              disabled={!canEdit || f.protected}
                              onChange={(e) => setShown(f, e.target.checked)}
                            />
                          </td>
                          <td>
                            <input
                              type="checkbox"
                              aria-label={`${f.label} is mandatory`}
                              checked={f.mandatory}
                              disabled={!canEdit || f.protected || !f.visible}
                              onChange={(e) => setMandatory(f, e.target.checked)}
                            />
                          </td>
                          <td className="text-right">
                            {canEdit && !f.protected && (
                              <>
                                <button type="button" aria-label={`Move ${f.label} up`} disabled={i === 0} onClick={() => step(f, -1)} className="px-1 text-slate-500 disabled:opacity-30">
                                  ↑
                                </button>
                                <button type="button" aria-label={`Move ${f.label} down`} disabled={i === fields.length - 1} onClick={() => step(f, 1)} className="px-1 text-slate-500 disabled:opacity-30">
                                  ↓
                                </button>
                              </>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </section>
              );
            })}
        {canEdit && layout !== null && (
          <form
            aria-label="Add a custom field"
            className="mt-2 border-t border-slate-200 pt-4 flex flex-wrap items-end gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (!canAdd) return;
              void act(async () => {
                await createCustomField({
                  label: draft.label.trim(),
                  field_type: draft.type,
                  section: draft.section,
                  mandatory: draft.mandatory,
                  ...(draft.type === "dropdown" ? { options: optionList } : {}),
                });
                setDraft((d) => ({ ...d, label: "", options: "", mandatory: false }));
              });
            }}
          >
            <input
              aria-label="New field label"
              value={draft.label}
              maxLength={100}
              onChange={(e) => setDraft((d) => ({ ...d, label: e.target.value }))}
              placeholder="For example: Union membership number"
              className="flex-1 min-w-48 border border-slate-300 rounded-md px-3 py-2 text-sm"
            />
            <select aria-label="Field type" value={draft.type} onChange={(e) => setDraft((d) => ({ ...d, type: e.target.value as CustomFieldType }))} className="border border-slate-300 rounded-md px-3 py-2 text-sm">
              {TYPES.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.label}
                </option>
              ))}
            </select>
            {draft.type === "dropdown" && (
              <input
                aria-label="Options, separated by commas"
                value={draft.options}
                onChange={(e) => setDraft((d) => ({ ...d, options: e.target.value }))}
                placeholder="A+, B+, O+"
                className="border border-slate-300 rounded-md px-3 py-2 text-sm"
              />
            )}
            <select aria-label="Section" value={draft.section} onChange={(e) => setDraft((d) => ({ ...d, section: e.target.value }))} className="border border-slate-300 rounded-md px-3 py-2 text-sm">
              {layout.sections.map((s) => (
                <option key={s.key} value={s.key}>
                  {s.name}
                </option>
              ))}
            </select>
            <label className="text-sm flex items-center gap-1">
              <input type="checkbox" checked={draft.mandatory} onChange={(e) => setDraft((d) => ({ ...d, mandatory: e.target.checked }))} />
              Mandatory
            </label>
            <button type="submit" disabled={!canAdd || customCount >= layout.custom_field_limit} className="px-3 py-2 bg-indigo-600 text-white text-sm rounded-md disabled:opacity-50">
              + Add a field
            </button>
            <span className="w-full text-xs text-slate-500">
              {customCount} of {layout.custom_field_limit} custom fields used.
            </span>
          </form>
        )}
      </div>
    </div>
  );
}
