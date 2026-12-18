import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { PageHeader, PageShell, Card, DataTable, Button, type DataTableColumn } from "../../../shared/ui";
import { parseApiError } from "../../../shared/api/errors";
import { useCanEdit } from "../../../app/useCanEdit";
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

  // Save is PUT /companies/me/permissions: company.permissions configure company. The
  // server's can_edit / cell.editable add its own rules (never the owner or your own role).
  const { canConfigure } = useCanEdit("company.permissions", "company");
  const canEdit = canConfigure && !!matrix?.can_edit;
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
    <PageShell>
      <PageHeader
        title="Roles and permissions"
        description={
          matrix
            ? `What a ${ROLE_LABELS[role]} may do, and whose records. The owner can always do everything.${
                canEdit ? " You cannot change your own role." : " Only the owner can change this."
              } Whether something needs approval first is set on Settings → Approvals.`
            : undefined
        }
        actions={
          canEdit ? (
            <Button
              variant="primary"
              onClick={save}
              disabled={changes.length === 0 || saving}
            >
              {saving
                ? "Saving…"
                : changes.length
                  ? `Save ${changes.length} change${changes.length > 1 ? "s" : ""}`
                  : "Save"}
            </Button>
          ) : undefined
        }
      />

      <div role="tablist" aria-label="Role" className="flex flex-wrap gap-2 border-b border-border pb-2">
        {roles.map((r) => (
          <Button
            key={r}
            role="tab"
            aria-selected={role === r}
            variant={role === r ? "primary" : "ghost"}
            size="sm"
            onClick={() => setRole(r)}
          >
            {ROLE_LABELS[r]}
            {changesFor(r) > 0 && <span> ({changesFor(r)})</span>}
          </Button>
        ))}
      </div>

      {error && (
        <p role="alert" className="text-body text-danger bg-danger-bg border border-danger rounded-card px-4 py-3 m-0">
          {error}
        </p>
      )}
      {saved && (
        <p role="status" className="text-body text-success bg-success-bg border border-success rounded-card px-4 py-3 m-0">
          Permissions saved.
        </p>
      )}

      {!matrix ? (
        !error && <p className="text-body text-text-muted m-0">Loading permissions…</p>
      ) : (
        <>
          <div className="flex flex-wrap gap-2" aria-label="Permission categories">
            {areas.map(([area]) => {
              const selected = (areas.some(([a]) => a === activeArea) ? activeArea : areas[0]?.[0]) === area;
              return (
                <Button
                  key={area}
                  variant={selected ? "primary" : "secondary"}
                  size="sm"
                  onClick={() => {
                    setActiveArea(area);
                    document.getElementById(`area-${area}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
                  }}
                >
                  {AREAS[area]?.title ?? area}
                </Button>
              );
            })}
          </div>
          {areas.map(([area, rows]) => {
            const isSelectedArea = (areas.some(([a]) => a === activeArea) ? activeArea : areas[0]?.[0]) === area;

            const columns: DataTableColumn<PermissionRow>[] = [
              {
                key: "feature",
                header: "Feature",
                widthClass: "w-1/2",
                render: (row) => {
                  const cell = row.cells.find((c) => c.role === role);
                  if (!cell) return null;
                  const value = current(row.key, cell);
                  const { name, detail } = featureText(row.key, row.description);
                  const label = `${name} — ${ROLE_LABELS[cell.role]}`;
                  const atDefault =
                    value.level === cell.default_level &&
                    (value.level === "none" || value.scope === cell.default_scope);
                  return (
                    <div className="flex flex-col gap-1">
                      <span className="text-body text-text-primary">{name}</span>
                      {detail && <span className="text-caption text-text-muted">{detail}</span>}
                      {!atDefault && (
                        <div className="text-caption text-text-muted flex items-center gap-2">
                          <span>Default: {grantLabel(cell.default_level, cell.default_scope)}</span>
                          {canConfigure && cell.editable && (
                            <Button
                              variant="ghost"
                              size="sm"
                              aria-label={`Reset ${label} to default`}
                              onClick={() =>
                                edit(row.key, cell, { level: cell.default_level, scope: cell.default_scope })
                              }
                            >
                              Reset to default
                            </Button>
                          )}
                        </div>
                      )}
                    </div>
                  );
                },
              },
              {
                key: "level",
                header: "May",
                widthClass: "w-1/4",
                render: (row) => {
                  const cell = row.cells.find((c) => c.role === role);
                  if (!cell) return null;
                  const value = current(row.key, cell);
                  const { name } = featureText(row.key, row.description);
                  const label = `${name} — ${ROLE_LABELS[cell.role]}`;
                  if (!(canConfigure && cell.editable)) {
                    return (
                      <span aria-label={label} className="text-body text-text-muted">
                        {grantLabel(cell.level, cell.scope)}
                      </span>
                    );
                  }
                  return (
                    <select
                      aria-label={`${label} level`}
                      value={value.level}
                      onChange={(e) => edit(row.key, cell, { level: e.target.value as PermissionLevel })}
                      className="border border-border-strong rounded-control px-2 py-1 text-body bg-surface text-text-primary"
                    >
                      {LEVELS.map((l) => (
                        <option key={l} value={l}>
                          {LEVEL_LABELS[l]}
                        </option>
                      ))}
                    </select>
                  );
                },
              },
              {
                key: "scope",
                header: "Whose records",
                widthClass: "w-1/4",
                render: (row) => {
                  const cell = row.cells.find((c) => c.role === role);
                  if (!cell || !(canConfigure && cell.editable)) return null;
                  const value = current(row.key, cell);
                  if (value.level === "none") return null;
                  const { name } = featureText(row.key, row.description);
                  const label = `${name} — ${ROLE_LABELS[cell.role]}`;
                  const scopes = matrix.scopes.includes(value.scope)
                    ? matrix.scopes
                    : [...matrix.scopes, value.scope];
                  return (
                    <select
                      aria-label={`${label} scope`}
                      value={value.scope}
                      onChange={(e) => edit(row.key, cell, { scope: e.target.value as PermissionScope })}
                      className="border border-border-strong rounded-control px-2 py-1 text-body bg-surface text-text-primary"
                    >
                      {scopes.map((s) => (
                        <option key={s} value={s}>
                          {SCOPE_LABELS[s]}
                        </option>
                      ))}
                    </select>
                  );
                },
              },
            ];

            return (
              <Card
                key={area}
                title={AREAS[area]?.title ?? area}
                description={AREAS[area]?.description ?? ""}
                className={isSelectedArea ? "" : "hidden"}
              >
                <div id={`area-${area}`}>
                  <DataTable
                    columns={columns}
                    rows={rows.filter((r) => r.cells.some((c) => c.role === role))}
                    rowKey={(r) => r.key}
                    emptyTitle="No permissions in this category"
                  />
                </div>
              </Card>
            );
          })}
        </>
      )}
    </PageShell>
  );
}
