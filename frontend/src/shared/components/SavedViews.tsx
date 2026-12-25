import { useCallback, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCan } from "../../app/useCan";
import { Button, Drawer } from "../ui";
import { parseApiError } from "../api/errors";
import {
  clearCompanyDefaultView,
  createSavedView,
  deleteSavedView,
  setCompanyDefaultView,
  updateSavedView,
  type Criterion,
  type CriterionOperator,
  type SavedView,
  type SavedViewShare,
  type SavedViewVisibility,
  type ViewDensity,
  type ViewLayout,
} from "../api/savedViews";
import { listEmployees, listDepartments } from "../../modules/hr/api";
import { listLocations } from "../../modules/identity/api";
import { MAX_FROZEN_COLUMNS, OPERATORS } from "./savedViewRules";
import { applied, type ListViewControl } from "./useListView";

/**
 * The view selector and its Edit link (O26), and the one drawer where a view is made or
 * changed: name, default, who sees it, the columns in order, the conditions (AND), the
 * frozen columns and row density, and, for HR, whether it is the company default (O33).
 * This is the only column chooser in the product (O23): screens never draw their own.
 * The server decides who may read a view; this only draws what it returns. Saving needs
 * `platform.saved_views` at operate: with a view grant the Edit link and Save are not
 * drawn at all (Rule 14). Rendered by `ListHeader`, never on its own.
 */

export interface ViewColumn {
  key: string;
  label: string;
}

interface Draft {
  id: string | null;
  name: string;
  is_default: boolean;
  company_default: boolean;
  visibility: SavedViewVisibility;
  columns: string[];
  criteria: Criterion[];
  layout: ViewLayout;
  userIds: string[];
  departmentIds: string[];
  roles: string[];
  locationIds: string[];
}

const ROLE_OPTIONS = [
  { value: "owner", label: "Owner" },
  { value: "hr_admin", label: "HR admin" },
  { value: "manager", label: "Manager" },
  { value: "employee", label: "Employee" },
];

const VISIBILITY: { value: SavedViewVisibility; label: string }[] = [
  { value: "private", label: "Only me" },
  { value: "everyone", label: "All employees" },
  { value: "specific", label: "Specific users, departments, roles or locations" },
];

export const FREEZE_OPTIONS: { value: number; label: string }[] = [
  { value: 0, label: "No frozen columns" },
  { value: 1, label: "Freeze the first column" },
  { value: 2, label: "Freeze the first two columns" },
];

export const DENSITY_OPTIONS: { value: ViewDensity; label: string }[] = [
  { value: "comfortable", label: "Comfortable" },
  { value: "compact", label: "Compact" },
];

const MIN_CRITERIA_ROWS = 2;

function blankCriterion(): Criterion {
  return { field: "", operator: "equals", value: "" };
}

function padCriteria(rows: Criterion[]): Criterion[] {
  const out = [...rows];
  while (out.length < MIN_CRITERIA_ROWS) out.push(blankCriterion());
  return out;
}

/** A draft from what is on screen: the person's own view is edited in place, anything
 * else (the standard view, a shared or company view) becomes a new view of their own. */
function draftFrom(list: ListViewControl): Draft {
  const own = list.saved ? list.views.find((v) => v.id === list.saved?.id && v.is_mine) : undefined;
  const pick = (k: keyof SavedViewShare) => (own?.shares ?? []).map((s) => s[k]).filter((v): v is string => !!v);
  return {
    id: own?.id ?? null,
    name: own?.name ?? "",
    is_default: own?.is_default ?? false,
    company_default: own?.is_company_default ?? false,
    visibility: own?.visibility ?? "private",
    columns: [...list.live.columns],
    criteria: padCriteria(list.live.criteria),
    layout: { ...list.live.layout, widths: { ...list.live.layout.widths } },
    userIds: pick("user_id"),
    departmentIds: pick("department_id"),
    roles: pick("role"),
    locationIds: pick("location_id"),
  };
}

function selectedValues(el: HTMLSelectElement): string[] {
  return Array.from(el.selectedOptions).map((o) => o.value);
}

function shareRows(d: Draft): SavedViewShare[] {
  if (d.visibility !== "specific") return [];
  return [
    ...d.userIds.map((user_id) => ({ user_id })),
    ...d.departmentIds.map((department_id) => ({ department_id })),
    ...d.roles.map((role) => ({ role })),
    ...d.locationIds.map((location_id) => ({ location_id })),
  ];
}

export function viewOptionLabel(v: SavedView): string {
  return v.is_company_default ? `${v.name} (company default)` : v.name;
}

export function SavedViews({ list }: { list: ListViewControl }) {
  const canSave = useCan("platform.saved_views", "operate");
  const canCompany = useCan("platform.company_views", "configure", "company");
  const qc = useQueryClient();
  const queryKey = ["saved-views", list.entity];
  const [draft, setDraft] = useState<Draft | null>(null);
  const [error, setError] = useState<string | null>(null);

  const specific = draft?.visibility === "specific";
  // Share pickers load only when "specific" is chosen. The employee list is the
  // server's own scoped list, so it offers only people this person may see.
  const peopleQuery = useQuery({
    queryKey: ["saved-views-share-people"],
    queryFn: () => listEmployees({ limit: 100 }),
    enabled: specific,
  });
  const departmentsQuery = useQuery({
    queryKey: ["saved-views-share-departments"],
    queryFn: () => listDepartments({ limit: 100 }),
    enabled: specific,
  });
  const locationsQuery = useQuery({
    queryKey: ["saved-views-share-locations"],
    queryFn: () => listLocations(),
    enabled: specific,
  });

  function choose(id: string) {
    const view = list.views.find((v) => v.id === id);
    list.choose(view ? applied(view) : null);
  }

  const save = useMutation({
    mutationFn: async (d: Draft) => {
      const body = {
        name: d.name.trim(),
        is_default: d.is_default,
        visibility: d.visibility,
        columns: d.columns,
        criteria: d.criteria.filter((c) => c.field !== ""),
        shares: shareRows(d),
        layout: d.layout,
      };
      let view = d.id ? await updateSavedView(d.id, body) : await createSavedView({ entity: list.entity, ...body });
      if (canCompany && d.company_default !== view.is_company_default) {
        view = d.company_default ? await setCompanyDefaultView(view.id) : await clearCompanyDefaultView(view.id);
      }
      return view;
    },
    onSuccess: async (view) => {
      await qc.invalidateQueries({ queryKey });
      setDraft(null);
      setError(null);
      list.choose(applied(view));
    },
    onError: (err) => setError(parseApiError(err).message),
  });

  const remove = useMutation({
    mutationFn: (id: string) => deleteSavedView(id),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey });
      setDraft(null);
      list.choose(null);
    },
    onError: (err) => setError(parseApiError(err).message),
  });

  // Stable: the Drawer re-runs its focus effect whenever onClose changes identity.
  const closeDrawer = useCallback(() => setDraft(null), []);

  function update(patch: Partial<Draft>) {
    setDraft((d) => (d ? { ...d, ...patch } : d));
  }

  function toggleColumn(key: string) {
    if (!draft) return;
    update({ columns: draft.columns.includes(key) ? draft.columns.filter((k) => k !== key) : [...draft.columns, key] });
  }

  function moveColumn(key: string, step: -1 | 1) {
    if (!draft) return;
    const cols = [...draft.columns];
    const i = cols.indexOf(key);
    const j = i + step;
    if (i < 0 || j < 0 || j >= cols.length) return;
    [cols[i], cols[j]] = [cols[j], cols[i]];
    update({ columns: cols });
  }

  function setCriterion(index: number, patch: Partial<Criterion>) {
    if (!draft) return;
    update({ criteria: draft.criteria.map((c, i) => (i === index ? { ...c, ...patch } : c)) });
  }

  const columns = list.viewColumns;
  // Chosen columns first in their order, then the rest, so the list reads as the table will.
  const orderedColumns = draft
    ? [
        ...draft.columns.map((k) => columns.find((c) => c.key === k)).filter((c): c is ViewColumn => !!c),
        ...columns.filter((c) => !draft.columns.includes(c.key)),
      ]
    : [];
  const ready = !!draft && draft.name.trim() !== "" && draft.columns.length > 0;
  const label = (key: string) => columns.find((c) => c.key === key)?.label ?? key;
  const selectId = `saved-view-${list.entity}`;

  return (
    <div className="flex flex-wrap items-center gap-2" data-testid={`saved-views-${list.entity}`}>
      <label className="text-sm text-text-muted" htmlFor={selectId}>
        View
      </label>
      <select
        id={selectId}
        value={list.saved?.id ?? ""}
        onChange={(e) => choose(e.target.value)}
        className="border border-border-strong rounded-control px-2 py-1 text-sm bg-surface"
      >
        <option value="">Standard view</option>
        {list.views.map((v) => (
          <option key={v.id} value={v.id}>
            {viewOptionLabel(v)}
          </option>
        ))}
      </select>
      {canSave && (
        <Button
          size="sm"
          variant="ghost"
          onClick={() => {
            setError(null);
            setDraft(draftFrom(list));
          }}
        >
          Edit
        </Button>
      )}
      {list.dirty && (
        <span className="flex items-center gap-1" data-testid="unsaved-view">
          <span className="text-sm font-medium text-warning" role="status">
            ● Unsaved changes
          </span>
          {canSave && (
            <Button
              size="sm"
              variant="ghost"
              onClick={() => {
                setError(null);
                setDraft(draftFrom(list));
              }}
            >
              Save view
            </Button>
          )}
          <Button size="sm" variant="ghost" onClick={list.reset}>
            Reset
          </Button>
        </span>
      )}
      {error && !draft && (
        <span role="alert" className="text-sm text-danger">
          {error}
        </span>
      )}

      <Drawer
        open={!!draft}
        onClose={closeDrawer}
        title={draft?.id ? "Edit view" : "Save as a new view"}
        footer={
          <div className="flex justify-end gap-2">
            {draft?.id && canSave && (
              <Button variant="danger" onClick={() => draft.id && remove.mutate(draft.id)} disabled={remove.isPending}>
                Delete view
              </Button>
            )}
            <Button variant="secondary" onClick={() => setDraft(null)}>
              Cancel
            </Button>
            <Button
              variant="secondary"
              disabled={!draft || draft.columns.length === 0}
              onClick={() => {
                if (!draft) return;
                list.applyLive({ columns: draft.columns, criteria: draft.criteria, layout: draft.layout });
                setDraft(null);
              }}
            >
              Apply without saving
            </Button>
            {canSave && (
              <Button variant="primary" onClick={() => draft && save.mutate(draft)} disabled={!ready || save.isPending}>
                {save.isPending ? "Saving…" : "Save"}
              </Button>
            )}
          </div>
        }
      >
        {draft && (
          <div className="flex flex-col gap-5">
            {error && (
              <p role="alert" className="text-sm text-danger m-0">
                {error}
              </p>
            )}
            <div className="flex flex-col gap-1">
              <label htmlFor="saved-view-name" className="text-sm font-medium">
                View name
              </label>
              <input
                id="saved-view-name"
                type="text"
                maxLength={100}
                value={draft.name}
                onChange={(e) => update({ name: e.target.value })}
                className="border border-border-strong rounded-control px-3 py-2 text-sm"
              />
            </div>

            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={draft.is_default} onChange={(e) => update({ is_default: e.target.checked })} />
              Set as my default
            </label>

            {canCompany && (
              <label className="flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={draft.company_default}
                  onChange={(e) =>
                    update(
                      e.target.checked
                        ? { company_default: true, visibility: "everyone" }
                        : { company_default: false },
                    )
                  }
                />
                Company default: everyone sees this view before choosing their own
              </label>
            )}

            <fieldset className="flex flex-col gap-1 border-0 p-0 m-0">
              <legend className="text-sm font-medium mb-1">Who can see this view</legend>
              {VISIBILITY.map((v) => (
                <label key={v.value} className="flex items-center gap-2 text-sm">
                  <input
                    type="radio"
                    name="saved-view-visibility"
                    value={v.value}
                    checked={draft.visibility === v.value}
                    disabled={draft.company_default && v.value !== "everyone"}
                    onChange={() => update({ visibility: v.value })}
                  />
                  {v.label}
                </label>
              ))}
              {draft.company_default && (
                <p className="text-xs text-text-muted m-0">A company default view is shared with all employees.</p>
              )}
            </fieldset>

            {specific && (
              <div className="grid grid-cols-2 gap-3">
                <div className="flex flex-col gap-1">
                  <label htmlFor="saved-view-users" className="text-sm">Users</label>
                  <select
                    id="saved-view-users"
                    multiple
                    value={draft.userIds}
                    onChange={(e) => update({ userIds: selectedValues(e.target) })}
                    className="border border-border-strong rounded-control text-sm min-h-24"
                  >
                    {(peopleQuery.data?.items ?? [])
                      .filter((p) => !!p.user_id)
                      .map((p) => (
                        <option key={p.id} value={p.user_id ?? ""}>
                          {`${p.first_name} ${p.last_name ?? ""}`.trim()}
                        </option>
                      ))}
                  </select>
                </div>
                <div className="flex flex-col gap-1">
                  <label htmlFor="saved-view-departments" className="text-sm">Departments</label>
                  <select
                    id="saved-view-departments"
                    multiple
                    value={draft.departmentIds}
                    onChange={(e) => update({ departmentIds: selectedValues(e.target) })}
                    className="border border-border-strong rounded-control text-sm min-h-24"
                  >
                    {(departmentsQuery.data?.items ?? []).map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="flex flex-col gap-1">
                  <label htmlFor="saved-view-roles" className="text-sm">Roles</label>
                  <select
                    id="saved-view-roles"
                    multiple
                    value={draft.roles}
                    onChange={(e) => update({ roles: selectedValues(e.target) })}
                    className="border border-border-strong rounded-control text-sm min-h-24"
                  >
                    {ROLE_OPTIONS.map((r) => (
                      <option key={r.value} value={r.value}>
                        {r.label}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="flex flex-col gap-1">
                  <label htmlFor="saved-view-locations" className="text-sm">Locations</label>
                  <select
                    id="saved-view-locations"
                    multiple
                    value={draft.locationIds}
                    onChange={(e) => update({ locationIds: selectedValues(e.target) })}
                    className="border border-border-strong rounded-control text-sm min-h-24"
                  >
                    {(locationsQuery.data ?? []).map((l) => (
                      <option key={l.id} value={l.id}>
                        {l.name}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
            )}

            <fieldset className="flex flex-col gap-1 border-0 p-0 m-0">
              <legend className="text-sm font-medium mb-1">Columns</legend>
              <ul className="list-none m-0 p-0 flex flex-col gap-1" aria-label="Columns">
                {orderedColumns.map((c) => {
                  const on = draft.columns.includes(c.key);
                  const at = draft.columns.indexOf(c.key);
                  return (
                    <li key={c.key} className="flex items-center gap-2 text-sm">
                      <label className="flex items-center gap-2 flex-1">
                        <input type="checkbox" checked={on} onChange={() => toggleColumn(c.key)} />
                        {c.label}
                      </label>
                      {on && (
                        <>
                          <button
                            type="button"
                            className="btn btn-sm"
                            aria-label={`Move ${c.label} up`}
                            onClick={() => moveColumn(c.key, -1)}
                            hidden={at === 0}
                          >
                            ↑
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm"
                            aria-label={`Move ${c.label} down`}
                            onClick={() => moveColumn(c.key, 1)}
                            hidden={at === draft.columns.length - 1}
                          >
                            ↓
                          </button>
                        </>
                      )}
                    </li>
                  );
                })}
              </ul>
              {draft.columns.length === 0 && <p className="text-sm text-danger m-0">Choose at least one column.</p>}
              {draft.columns.length > 0 && (
                <p className="text-xs text-text-muted m-0">Shows: {draft.columns.map(label).join(", ")}</p>
              )}
            </fieldset>

            <fieldset className="flex flex-col gap-2 border-0 p-0 m-0">
              <legend className="text-sm font-medium mb-1">Layout</legend>
              <label className="flex items-center gap-2 text-sm">
                <span className="w-32">Frozen columns</span>
                <select
                  aria-label="Frozen columns"
                  value={draft.layout.frozen}
                  onChange={(e) => update({ layout: { ...draft.layout, frozen: Math.min(Number(e.target.value), MAX_FROZEN_COLUMNS) } })}
                  className="border border-border-strong rounded-control px-2 py-1 text-sm"
                >
                  {FREEZE_OPTIONS.map((o) => (
                    <option key={o.value} value={o.value}>
                      {o.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="flex items-center gap-2 text-sm">
                <span className="w-32">Row density</span>
                <select
                  aria-label="Row density"
                  value={draft.layout.density}
                  onChange={(e) => update({ layout: { ...draft.layout, density: e.target.value as ViewDensity } })}
                  className="border border-border-strong rounded-control px-2 py-1 text-sm"
                >
                  {DENSITY_OPTIONS.map((o) => (
                    <option key={o.value} value={o.value}>
                      {o.label}
                    </option>
                  ))}
                </select>
              </label>
              <p className="text-xs text-text-muted m-0">Drag a column's edge in the table to change its width.</p>
            </fieldset>

            <fieldset className="flex flex-col gap-2 border-0 p-0 m-0">
              <legend className="text-sm font-medium mb-1">Criteria</legend>
              {draft.criteria.map((c, i) => {
                const op = OPERATORS.find((o) => o.value === c.operator);
                const n = i + 1;
                return (
                  <div key={i} className="flex flex-wrap items-center gap-2">
                    {i > 0 && <span className="text-xs font-semibold text-text-muted">AND</span>}
                    <select
                      aria-label={`Condition ${n} field`}
                      value={c.field}
                      onChange={(e) => setCriterion(i, { field: e.target.value })}
                      className="border border-border-strong rounded-control px-2 py-1 text-sm"
                    >
                      <option value="">Choose a field</option>
                      {list.fields.map((f) => (
                        <option key={f.key} value={f.key}>
                          {f.label}
                        </option>
                      ))}
                    </select>
                    <select
                      aria-label={`Condition ${n} operator`}
                      value={c.operator}
                      onChange={(e) => setCriterion(i, { operator: e.target.value as CriterionOperator })}
                      className="border border-border-strong rounded-control px-2 py-1 text-sm"
                    >
                      {OPERATORS.map((o) => (
                        <option key={o.value} value={o.value}>
                          {o.label}
                        </option>
                      ))}
                    </select>
                    {op?.needsValue !== false && (
                      <input
                        aria-label={`Condition ${n} value`}
                        type="text"
                        maxLength={200}
                        value={c.value}
                        onChange={(e) => setCriterion(i, { value: e.target.value })}
                        className="border border-border-strong rounded-control px-2 py-1 text-sm"
                      />
                    )}
                    {draft.criteria.length > MIN_CRITERIA_ROWS && (
                      <button
                        type="button"
                        className="btn btn-sm"
                        aria-label={`Remove condition ${n}`}
                        onClick={() => update({ criteria: draft.criteria.filter((_, j) => j !== i) })}
                      >
                        ✕
                      </button>
                    )}
                  </div>
                );
              })}
              <div>
                <Button size="sm" variant="ghost" onClick={() => update({ criteria: [...draft.criteria, blankCriterion()] })}>
                  Add condition
                </Button>
              </div>
            </fieldset>
          </div>
        )}
      </Drawer>
    </div>
  );
}

/** Saves what is on screen into the person's own view, in place (the header's Save). */
export async function saveLiveIntoView(list: ListViewControl, viewId: string): Promise<SavedView> {
  return updateSavedView(viewId, {
    columns: list.live.columns,
    criteria: list.live.criteria.filter((c) => c.field !== ""),
    layout: list.live.layout,
  });
}
