import { useEffect, useMemo, useState } from "react";
import { PageHeader } from "../../../shared/components/PageHeader";
import { parseApiError } from "../../../shared/api/errors";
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
 * Roles and permissions (phase 1, package 1.9; API Spec 10.2a).
 *
 * Features down the left, grouped by area; the four company roles across the top.
 * Each editable cell is a level control with a scope dropdown beside it. A cell the
 * company has not changed shows in grey; a changed one shows its default under it.
 * Only changed cells are sent on Save. Which cells are editable comes from the
 * server (the owner column and the caller's own role never are).
 */

const LEVELS: PermissionLevel[] = ["none", "view", "operate", "configure"];
const LEVEL_LABELS: Record<PermissionLevel, string> = {
  none: "No access",
  view: "View",
  operate: "Do",
  configure: "Configure",
};
const SCOPE_LABELS: Record<PermissionScope, string> = {
  own: "Own",
  team: "Team",
  department: "Department",
  location: "Location",
  company: "Company",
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
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    getPermissionMatrix()
      .then(setMatrix)
      .catch((err: unknown) => setError(parseApiError(err).message));
  }, []);

  const changes = useMemo(() => Object.values(draft), [draft]);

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
      </div>

      <div className="px-8 py-6 flex-1 overflow-auto">
        {matrix && (
          <p className="mb-6 text-sm text-slate-500">
            {matrix.can_edit
              ? "Who may do what in your company. The owner column is fixed, and you cannot change your own role."
              : "Who may do what in your company. You can view this matrix; only the owner can change it."}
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
          : areas.map(([area, rows]) => (
              <section key={area} aria-labelledby={`area-${area}`} className="mb-8">
                <h2 id={`area-${area}`} className="text-base font-semibold text-slate-900">
                  {AREAS[area]?.title ?? area}
                </h2>
                <p className="text-sm text-slate-500 mb-3">{AREAS[area]?.description ?? ""}</p>
                <table className="w-full text-left text-sm border-t border-slate-200">
                  <thead className="text-slate-500">
                    <tr className="border-b border-slate-200">
                      <th className="py-2 pr-4 font-medium w-1/4">Feature</th>
                      {matrix.roles.map((role) => (
                        <th key={role} className="py-2 pr-4 font-medium">
                          {ROLE_LABELS[role]}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((row) => (
                      <tr key={row.key} className="border-b border-slate-200">
                        <th scope="row" className="py-2 pr-4 font-normal text-slate-800">
                          {row.description}
                        </th>
                        {row.cells.map((cell) => {
                          const value = current(row.key, cell);
                          const changed = draft[cellId(row.key, cell.role)] !== undefined;
                          const tone = cell.is_custom || changed ? "text-slate-900" : "text-slate-400";
                          const label = `${row.description} — ${ROLE_LABELS[cell.role]}`;
                          const scopes = matrix.scopes.includes(value.scope)
                            ? matrix.scopes
                            : [...matrix.scopes, value.scope];
                          return (
                            <td key={cell.role} className={`py-2 pr-4 align-top ${changed ? "bg-indigo-50" : ""}`}>
                              {cell.editable ? (
                                <div className="flex gap-1 items-center">
                                  <select
                                    aria-label={`${label} level`}
                                    value={value.level}
                                    onChange={(e) => edit(row.key, cell, { level: e.target.value as PermissionLevel })}
                                    className={`border border-slate-300 rounded px-1 py-1 text-xs ${tone}`}
                                  >
                                    {LEVELS.map((l) => (
                                      <option key={l} value={l}>
                                        {LEVEL_LABELS[l]}
                                      </option>
                                    ))}
                                  </select>
                                  <select
                                    aria-label={`${label} scope`}
                                    value={value.scope}
                                    disabled={value.level === "none"}
                                    onChange={(e) => edit(row.key, cell, { scope: e.target.value as PermissionScope })}
                                    className={`border border-slate-300 rounded px-1 py-1 text-xs ${tone}`}
                                  >
                                    {scopes.map((s) => (
                                      <option key={s} value={s}>
                                        {SCOPE_LABELS[s]}
                                      </option>
                                    ))}
                                  </select>
                                </div>
                              ) : (
                                <span aria-label={label} className={`text-xs ${tone}`}>
                                  {grantLabel(cell.level, cell.scope)}
                                </span>
                              )}
                              {cell.is_custom && (
                                <div className="text-xs text-slate-400 mt-1">
                                  Default: {grantLabel(cell.default_level, cell.default_scope)}
                                </div>
                              )}
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </section>
            ))}
      </div>
    </div>
  );
}
