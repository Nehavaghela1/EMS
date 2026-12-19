import { useEffect, useState } from "react";
import { parseApiError } from "../../../shared/api/errors";
import { useCan } from "../../../app/useCan";
import {
  addChecklistItem,
  listChecklistItems,
  listDepartments,
  removeChecklistItem,
  type ChecklistItem,
  type ClearanceFunction,
  type Department,
} from "../../hr/api";
import {
  listSuppressedChecklistItems,
  suppressChecklistItem,
  unsuppressChecklistItem,
} from "../../hr/assetApi";

/**
 * Exit clearance checklist (phase 6, offboarding). The items each clearance (IT, finance,
 * HR) must tick for a leaving employee before it can be signed off. A clearance with no
 * items stays a plain sign-off.
 */

const FUNCTIONS: { key: ClearanceFunction; label: string; example: string }[] = [
  { key: "it", label: "IT", example: "Laptop returned" },
  { key: "finance", label: "Finance", example: "Salary advance settled" },
  { key: "hr", label: "HR", example: "Exit interview done" },
];

export function ClearanceChecklistPage() {
  // Adding and removing an item both need configure on hr.clearance_checklist (company).
  const canConfigure = useCan("hr.clearance_checklist", "configure", "company");
  const [items, setItems] = useState<ChecklistItem[] | null>(null);
  const [departments, setDepartments] = useState<Department[]>([]);
  const [departmentId, setDepartmentId] = useState<string>("");
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);

  // A department may switch off a company-wide item for itself (package 6): the item stays
  // for every other department. Switching needs operate on hr.employees (company).
  const canSuppress = useCan("hr.employees", "operate", "company");
  const [switchedOff, setSwitchedOff] = useState<ChecklistItem[]>([]);

  async function reload(deptId: string = departmentId) {
    setItems(await listChecklistItems(deptId || null));
    if (deptId) {
      const [ids, companyWide] = await Promise.all([
        listSuppressedChecklistItems(deptId),
        listChecklistItems(null),
      ]);
      const off = new Set(ids);
      setSwitchedOff(companyWide.filter((i) => off.has(i.id)));
    } else {
      setSwitchedOff([]);
    }
  }

  useEffect(() => {
    listDepartments()
      .then((page) => setDepartments(page.items))
      .catch(() => {});
  }, []);

  useEffect(() => {
    reload(departmentId).catch((err: unknown) => setError(parseApiError(err).message));
  }, [departmentId]);

  async function act(fn: () => Promise<unknown>) {
    setError(null);
    try {
      await fn();
      await reload();
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    }
  }

  return (
    <div className="flex flex-col h-full bg-white">
      <div className="sticky top-0 z-10 bg-white border-b border-slate-200">
      </div>
      <div className="px-8 py-6 flex-1 overflow-auto max-w-3xl">
        {error && (
          <p role="alert" className="mb-4 text-sm text-red-700 border border-red-200 rounded-md px-4 py-3">
            {error}
          </p>
        )}
        <p className="mb-6 text-sm text-slate-500">
          When someone leaves, IT, Finance and HR each sign off their part of the exit. The items
          you add here become that team's checklist on the leaving employee's clearance screen
          (Exits &rarr; Clearance): every item must be ticked before that team can sign off. A team
          with no items just signs off.
        </p>
        <div className="mb-6 flex items-center gap-3">
          <label htmlFor="clearance-dept" className="text-sm font-medium text-slate-700">
            Scope
          </label>
          <select
            id="clearance-dept"
            value={departmentId}
            onChange={(e) => setDepartmentId(e.target.value)}
            className="border border-slate-300 rounded-md px-3 py-1.5 text-sm bg-white"
          >
            <option value="">Company-wide (all departments)</option>
            {departments.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
          </select>
        </div>
        {items === null
          ? !error && <p className="text-slate-400">Loading…</p>
          : FUNCTIONS.map((f) => {
              const mine = items.filter((i) => i.function === f.key);
              const draft = drafts[f.key] ?? "";
              return (
                <section key={f.key} aria-labelledby={`cl-${f.key}`} className="mb-8">
                  <h2 id={`cl-${f.key}`} className="text-base font-semibold text-slate-900 mb-2">
                    {f.label} clearance
                  </h2>
                  {mine.length === 0 ? (
                    <p className="text-sm text-slate-500 mb-2">No items: a plain sign-off.</p>
                  ) : (
                    <ul className="mb-2 divide-y divide-slate-100 border-y border-slate-200">
                      {mine.map((i) => (
                        <li key={i.id} className="py-2 flex items-center justify-between text-sm">
                          <span className="flex items-center gap-2">
                            <span>{i.label}</span>
                            {i.inherited && (
                              <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-medium text-slate-600">
                                Inherited
                              </span>
                            )}
                          </span>
                          {i.inherited ? (
                            canSuppress ? (
                              <button
                                type="button"
                                aria-label={`Switch off ${i.label} for this department`}
                                onClick={() => act(() => suppressChecklistItem(i.id, departmentId))}
                                className="text-slate-500 hover:underline"
                              >
                                Switch off here
                              </button>
                            ) : (
                              <span className="text-xs text-slate-400">Company-wide</span>
                            )
                          ) : (
                            canConfigure && (
                            <button
                              type="button"
                              aria-label={`Remove ${i.label}`}
                              onClick={() => act(() => removeChecklistItem(i.id))}
                              className="text-slate-500 hover:underline"
                            >
                              Remove
                            </button>
                            )
                          )}
                        </li>
                      ))}
                    </ul>
                  )}
                  {switchedOff.some((i) => i.function === f.key) && (
                    <div className="mb-2">
                      <p className="text-xs text-slate-500 mb-1">Switched off for this department</p>
                      <ul className="divide-y divide-slate-100 border-y border-slate-200">
                        {switchedOff
                          .filter((i) => i.function === f.key)
                          .map((i) => (
                            <li key={i.id} className="py-2 flex items-center justify-between text-sm text-slate-400">
                              <span className="line-through">{i.label}</span>
                              {canSuppress && (
                                <button
                                  type="button"
                                  aria-label={`Switch ${i.label} back on for this department`}
                                  onClick={() => act(() => unsuppressChecklistItem(i.id, departmentId))}
                                  className="text-slate-500 hover:underline"
                                >
                                  Switch back on
                                </button>
                              )}
                            </li>
                          ))}
                      </ul>
                    </div>
                  )}
                  {canConfigure && (
                  <div className="flex gap-2">
                    <input
                      aria-label={`New ${f.label} item`}
                      value={draft}
                      maxLength={200}
                      onChange={(e) => setDrafts((d) => ({ ...d, [f.key]: e.target.value }))}
                      placeholder={`For example: ${f.example}`}
                      className="flex-1 border border-slate-300 rounded-md px-3 py-2 text-sm"
                    />
                    <button
                      type="button"
                      disabled={!draft.trim()}
                      onClick={() =>
                        act(async () => {
                          await addChecklistItem(f.key, draft.trim(), departmentId || null);
                          setDrafts((d) => ({ ...d, [f.key]: "" }));
                        })
                      }
                      className="px-3 py-2 bg-indigo-600 text-white text-sm rounded-md disabled:opacity-50"
                    >
                      Add to {f.label}
                    </button>
                  </div>
                  )}
                </section>
              );
            })}
      </div>
    </div>
  );
}
