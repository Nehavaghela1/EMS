import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { PageHeader } from "../../../shared/components/PageHeader";
import { parseApiError } from "../../../shared/api/errors";
import { featureText } from "./featureNames";
import {
  getPermissionMatrix,
  updatePermissionMatrix,
  type CompanyRole,
  type PermissionCell,
  type PermissionChange,
  type PermissionLevel,
  type PermissionMatrix,
  type PermissionRow,
  type PermissionScope,
} from "../../identity/api";

/**
 * Roles and permissions (package 1.9; redesigned in 10.1 at the owner's request).
 *
 * One role at a time: pick HR Admin, Manager or Employee at the top, then set what that
 * role may do on each feature, module by module, in plain words, and whose records
 * it reaches. The owner can always do everything, so the owner has no tab. Which
 * choices are editable comes from the server (your own role and the owner never are).
 * Whether an action needs approval is set on Settings → Approvals, not here.
 */

const LEVELS: PermissionLevel[] = ["none", "view", "operate", "configure"];
export const LEVEL_LABELS: Record<PermissionLevel, string> = {
  none: "No access",
  view: "View only",
  operate: "Add & edit",
  configure: "Set up",
};
export const SCOPE_LABELS: Record<PermissionScope, string> = {
  own: "Own records",
  team: "Their team",
  department: "Their department",
  location: "Their location",
  company: "Everyone",
};
const ROLE_LABELS: Record<CompanyRole, string> = {
  owner: "Owner",
  hr_admin: "HR Admin",
  manager: "Manager",
  employee: "Employee",
};
const AREAS: Record<string, { title: string; description: string }> = {
  company: { title: "Company", description: "Company profile, locations and company-wide settings." },
  identity: { title: "Users", description: "User accounts and the roles they hold." },
  hr: { title: "People", description: "Employee records, departments, documents and exits." },
  time_leave: { title: "Time and leave", description: "Attendance, shifts, holidays and leave." },
  payroll: { title: "Payroll", description: "Salaries, pay runs, payslips and reimbursements." },
  performance: { title: "Performance", description: "Appraisal cycles, goals, reviews and PIPs." },
  projects: { title: "Projects", description: "Projects, tasks, members and timesheets." },
  platform: { title: "Workplace", description: "Announcements, notifications, files, search and audit." },
};

type Draft = Record<string, PermissionChange>;

function cellId(key: string, role: CompanyRole): string {
  return `${key}:${role}`;
}

function grantLabel(level: PermissionLevel, scope: PermissionScope): string {
  return level === "none" ? LEVEL_LABELS.none : `${LEVEL_LABELS[level]} · ${SCOPE_LABELS[scope]}`;
}

export function RolesPermissionsPage() {
  const [matrix, setMatrix] = useState<PermissionMatrix | null>(null);
  const [draft, setDraft] = useState<Draft>({});
  const [searchParams] = useSearchParams();
  const [role, setRole] = useState<CompanyRole>("hr_admin");
  const [activeArea, setActiveArea] = useState<string>(() => searchParams.get("area") || "company");
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    getPermissionMatrix()
      .then(setMatrix)
      .catch((err: unknown) => setError(parseApiError(err).message));
  }, []);

  const changes = useMemo(() => Object.values(draft), [draft]);
  const roles = useMemo(() => (matrix?.roles ?? []).filter((r) => r !== "owner"), [matrix]);

  const areas = useMemo(() => {
    const grouped = new Map<string, PermissionRow[]>();
    for (const row of matrix?.rows ?? []) {
      grouped.set(row.area, [...(grouped.get(row.area) ?? []), row]);
    }
    return [...grouped.entries()];
  }, [matrix]);

  function current(key: string, cell: PermissionCell): PermissionChange {
    return draft[cellId(key, cell.role)] ?? { key, role: cell.role, level: cell.level, scope: cell.scope };
  }

  function edit(key: string, cell: PermissionCell, patch: Partial<PermissionChange>) {
    const next = { ...current(key, cell), ...patch };
    const id = cellId(key, cell.role);
    const unchanged = next.level === cell.level && (next.level === "none" || next.scope === cell.scope);
    setSaved(false);
    setDraft((d) => {
      const copy = { ...d };
      if (unchanged) delete copy[id];
      else copy[id] = next;
      return copy;
    });
  }

  async function save() {
    setSaving(true);
    setError(null);
    try {
      const updated = await updatePermissionMatrix(changes);
      setMatrix(updated);
      setDraft({});
      setSaved(true);
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    } finally {
      setSaving(false);
    }
  }

  const changesFor = (r: CompanyRole) => changes.filter((c) => c.role === r).length;

  return (
    <div className="flex flex-col h-full bg-white">
      <div className="sticky top-0 z-10 bg-white border-b border-slate-200">
        <PageHeader
          title="Roles and permissions"
          action={
            matrix?.can_edit ? (
              <button
                type="button"
                onClick={save}
                disabled={changes.length === 0 || saving}
                className="px-4 py-2 bg-indigo-600 text-white text-sm font-medium rounded-md hover:bg-indigo-700 disabled:opacity-50"
              >
                {saving
                  ? "Saving…"
                  : changes.length
                    ? `Save ${changes.length} change${changes.length > 1 ? "s" : ""}`
                    : "Save"}
              </button>
            ) : undefined
          }
        />
        <div role="tablist" aria-label="Role" className="flex gap-1 px-8">
          {roles.map((r) => (
            <button
              key={r}
              type="button"
              role="tab"
              aria-selected={role === r}
              onClick={() => setRole(r)}
              className={`px-4 py-2 text-sm border-b-2 ${
                role === r ? "border-indigo-600 text-indigo-700 font-medium" : "border-transparent text-slate-500"
              }`}
            >
              {ROLE_LABELS[r]}
              {changesFor(r) > 0 && <span className="text-xs text-indigo-600"> ({changesFor(r)})</span>}
            </button>
          ))}
        </div>
      </div>

      <div className="px-8 py-6 flex-1 overflow-auto">
        {matrix && (
          <p className="mb-6 text-sm text-slate-500">
            What a {ROLE_LABELS[role]} may do, and whose records. The owner can always do everything.
            {matrix.can_edit ? " You cannot change your own role." : " Only the owner can change this."} Whether
            something needs approval first is set on Settings → Approvals.
          </p>
        )}
        {error && (
          <p role="alert" className="mb-4 text-sm text-red-700 border border-red-200 rounded-md px-4 py-3">
            {error}
          </p>
        )}
        {saved && (
          <p role="status" className="mb-4 text-sm text-slate-700 border border-slate-200 rounded-md px-4 py-3">
            Permissions saved.
          </p>
        )}

        {!matrix
          ? !error && <p className="text-slate-400">Loading permissions…</p>
          : (
            <>
              <div className="flex flex-wrap gap-1.5 border-b border-slate-200 pb-3 mb-5" aria-label="Permission categories">
                {areas.map(([area]) => {
                  const selected = (areas.some(([a]) => a === activeArea) ? activeArea : areas[0]?.[0]) === area;
                  return (
                    <button
                      key={area}
                      type="button"
                      onClick={() => {
                        setActiveArea(area);
                        document.getElementById(`area-${area}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
                      }}
                      className={`px-3 py-1.5 rounded-md text-xs font-medium transition-colors ${
                        selected
                          ? "bg-indigo-600 text-white"
                          : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                      }`}
                    >
                      {AREAS[area]?.title ?? area}
                    </button>
                  );
                })}
              </div>
              {areas.map(([area, rows]) => {
                const isSelectedArea = (areas.some(([a]) => a === activeArea) ? activeArea : areas[0]?.[0]) === area;
                return (
                <section key={area} aria-labelledby={`area-${area}`} className={isSelectedArea ? "mb-8" : "hidden"}>
                <h2 id={`area-${area}`} className="text-base font-semibold text-slate-900">
                  {AREAS[area]?.title ?? area}
                </h2>
                <p className="text-sm text-slate-500 mb-3">{AREAS[area]?.description ?? ""}</p>
                <table className="w-full table-fixed text-left text-sm border-t border-slate-200">
                  {/* Same widths in every section, so the columns line up down the page. */}
                  <colgroup>
                    <col style={{ width: "50%" }} />
                    <col style={{ width: "20%" }} />
                    <col style={{ width: "30%" }} />
                  </colgroup>
                  <thead className="text-slate-500">
                    <tr className="border-b border-slate-200">
                      <th className="py-2 pr-4 font-medium w-1/2">Feature</th>
                      <th className="py-2 pr-4 font-medium">May</th>
                      <th className="py-2 pr-4 font-medium">Whose records</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((row) => {
                      const cell = row.cells.find((c) => c.role === role);
                      if (!cell) return null;
                      const value = current(row.key, cell);
                      const changed = draft[cellId(row.key, cell.role)] !== undefined;
                      const tone = cell.is_custom || changed ? "text-slate-900" : "text-slate-400";
                      const { name, detail } = featureText(row.key, row.description);
                      const label = `${name} — ${ROLE_LABELS[cell.role]}`;
                      const atDefault = value.level === cell.default_level &&
                        (value.level === "none" || value.scope === cell.default_scope);
                      const scopes = matrix.scopes.includes(value.scope) ? matrix.scopes : [...matrix.scopes, value.scope];
                      return (
                        <tr key={row.key} className={`border-b border-slate-200 ${changed ? "bg-indigo-50" : ""}`}>
                          <th scope="row" className="py-2 pr-4 font-normal text-slate-800">
                            {name}
                            {detail && <div className="text-xs text-slate-400">{detail}</div>}
                            {!atDefault && (
                              <div className="text-xs text-slate-400 mt-1">
                                Default: {grantLabel(cell.default_level, cell.default_scope)}
                                {cell.editable && (
                                  <button
                                    type="button"
                                    className="ml-2 text-indigo-600 hover:underline"
                                    aria-label={`Reset ${label} to default`}
                                    onClick={() =>
                                      edit(row.key, cell, { level: cell.default_level, scope: cell.default_scope })
                                    }
                                  >
                                    Reset to default
                                  </button>
                                )}
                              </div>
                            )}
                          </th>
                          {cell.editable ? (
                            <>
                              <td className="py-2 pr-4">
                                <select
                                  aria-label={`${label} level`}
                                  value={value.level}
                                  onChange={(e) => edit(row.key, cell, { level: e.target.value as PermissionLevel })}
                                  className={`border border-slate-300 rounded px-2 py-1 text-sm ${tone}`}
                                >
                                  {LEVELS.map((l) => (
                                    <option key={l} value={l}>
                                      {LEVEL_LABELS[l]}
                                    </option>
                                  ))}
                                </select>
                              </td>
                              <td className="py-2 pr-4">
                                {/* "Whose records" means nothing without access: no control. */}
                                {value.level !== "none" && (
                                  <select
                                    aria-label={`${label} scope`}
                                    value={value.scope}
                                    onChange={(e) => edit(row.key, cell, { scope: e.target.value as PermissionScope })}
                                    className={`border border-slate-300 rounded px-2 py-1 text-sm ${tone}`}
                                  >
                                    {scopes.map((s) => (
                                      <option key={s} value={s}>
                                        {SCOPE_LABELS[s]}
                                      </option>
                                    ))}
                                  </select>
                                )}
                              </td>
                            </>
                          ) : (
                            <td colSpan={2} className="py-2 pr-4">
                              <span aria-label={label} className={`text-sm ${tone}`}>
                                {grantLabel(cell.level, cell.scope)}
                              </span>
                            </td>
                          )}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </section>
                );
              })}
            </>
          )}
      </div>
    </div>
  );
}
