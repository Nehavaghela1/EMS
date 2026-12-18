import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCan } from "../../app/useCan";
import { Button, Drawer } from "../ui";
import { parseApiError } from "../api/errors";
import {
  createSavedView,
  deleteSavedView,
  listSavedViews,
  updateSavedView,
  type Criterion,
  type CriterionOperator,
  type SavedView,
  type SavedViewEntity,
  type SavedViewShare,
  type SavedViewVisibility,
} from "../api/savedViews";
import { listEmployees, listDepartments } from "../../modules/hr/api";
import { listLocations } from "../../modules/identity/api";
import { OPERATORS, type AppliedView } from "./savedViewRules";

/**
 * "Create View" (UI-02 Job B), written once and placed on every list screen: pick a
 * saved view, or create one with a name, a default flag, who sees it, the columns in
 * order, and conditions joined by AND. The server decides who may read a view; this
 * only draws what it returns. Save, Edit and Delete need `platform.saved_views` at
 * operate: with a view grant they are not drawn at all (Rule A1).
 */

export interface ViewColumn {
  key: string;
  label: string;
}

interface Props {
  entity: SavedViewEntity;
  columns: ViewColumn[];
  /** Fields the conditions may test; the columns when left out. */
  fields?: ViewColumn[];
  onChange: (view: AppliedView | null) => void;
}

interface Draft {
  id: string | null;
  name: string;
  is_default: boolean;
  visibility: SavedViewVisibility;
  columns: string[];
  criteria: Criterion[];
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

const MIN_CRITERIA_ROWS = 2;

function blankCriterion(): Criterion {
  return { field: "", operator: "equals", value: "" };
}

function padCriteria(rows: Criterion[]): Criterion[] {
  const out = [...rows];
  while (out.length < MIN_CRITERIA_ROWS) out.push(blankCriterion());
  return out;
}

function newDraft(columns: ViewColumn[]): Draft {
  return {
    id: null,
    name: "",
    is_default: false,
    visibility: "private",
    columns: columns.map((c) => c.key),
    criteria: padCriteria([]),
    userIds: [],
    departmentIds: [],
    roles: [],
    locationIds: [],
  };
}

function draftFrom(view: SavedView): Draft {
  const pick = (k: keyof SavedViewShare) => view.shares.map((s) => s[k]).filter((v): v is string => !!v);
  return {
    id: view.id,
    name: view.name,
    is_default: view.is_default,
    visibility: view.visibility,
    columns: [...view.columns],
    criteria: padCriteria(view.criteria),
    userIds: pick("user_id"),
    departmentIds: pick("department_id"),
    roles: pick("role"),
    locationIds: pick("location_id"),
  };
}

function applied(view: SavedView): AppliedView {
  return { id: view.id, name: view.name, columns: view.columns, criteria: view.criteria };
}

function selectedValues(el: HTMLSelectElement): string[] {
  return Array.from(el.selectedOptions).map((o) => o.value);
}

export function SavedViews({ entity, columns, fields, onChange }: Props) {
  const canSave = useCan("platform.saved_views", "operate");
  const qc = useQueryClient();
  const queryKey = ["saved-views", entity];
  const viewsQuery = useQuery({ queryKey, queryFn: () => listSavedViews(entity) });
  const views = useMemo(() => viewsQuery.data ?? [], [viewsQuery.data]);

  const [selectedId, setSelectedId] = useState<string>("");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [error, setError] = useState<string | null>(null);
  const appliedDefault = useRef(false);
  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;

  // On first load the person's own default view, if any, is applied.
  useEffect(() => {
    if (appliedDefault.current || !viewsQuery.data) return;
    appliedDefault.current = true;
    const mine = viewsQuery.data.find((v) => v.is_mine && v.is_default);
    if (mine) {
      setSelectedId(mine.id);
      onChangeRef.current(applied(mine));
    }
  }, [viewsQuery.data]);

  const selected = views.find((v) => v.id === selectedId);
  const conditionFields = fields ?? columns;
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
    setSelectedId(id);
    const view = views.find((v) => v.id === id);
    onChange(view ? applied(view) : null);
  }

  const save = useMutation({
    mutationFn: async (d: Draft) => {
      const shares: SavedViewShare[] =
        d.visibility === "specific"
          ? [
              ...d.userIds.map((user_id) => ({ user_id })),
              ...d.departmentIds.map((department_id) => ({ department_id })),
              ...d.roles.map((role) => ({ role })),
              ...d.locationIds.map((location_id) => ({ location_id })),
            ]
          : [];
      const body = {
        name: d.name.trim(),
        is_default: d.is_default,
        visibility: d.visibility,
        columns: d.columns,
        criteria: d.criteria.filter((c) => c.field !== ""),
        shares,
      };
      return d.id ? updateSavedView(d.id, body) : createSavedView({ entity, ...body });
    },
    onSuccess: async (view) => {
      await qc.invalidateQueries({ queryKey });
      setDraft(null);
      setError(null);
      setSelectedId(view.id);
      onChange(applied(view));
    },
    onError: (err) => setError(parseApiError(err).message),
  });

  const remove = useMutation({
    mutationFn: (id: string) => deleteSavedView(id),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey });
      setSelectedId("");
      onChange(null);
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

  // Chosen columns first in their order, then the rest, so the list reads as the table will.
  const orderedColumns = draft
    ? [
        ...draft.columns.map((k) => columns.find((c) => c.key === k)).filter((c): c is ViewColumn => !!c),
        ...columns.filter((c) => !draft.columns.includes(c.key)),
      ]
    : [];
  const ready = !!draft && draft.name.trim() !== "" && draft.columns.length > 0;
  const label = (key: string) => columns.find((c) => c.key === key)?.label ?? key;

  return (
    <div className="flex flex-wrap items-center gap-2" data-testid={`saved-views-${entity}`}>
      <label className="text-sm text-text-muted" htmlFor={`saved-view-${entity}`}>
        View
      </label>
      <select
        id={`saved-view-${entity}`}
        value={selectedId}
        onChange={(e) => choose(e.target.value)}
        className="border border-border-strong rounded-control px-2 py-1 text-sm bg-surface"
      >
        <option value="">Standard view</option>
        {views.map((v) => (
          <option key={v.id} value={v.id}>
            {v.name}
          </option>
        ))}
      </select>
      {canSave && (
        <Button
          size="sm"
          variant="secondary"
          onClick={() => {
            setError(null);
            setDraft(newDraft(columns));
          }}
        >
          Create view
        </Button>
      )}
      {canSave && selected?.is_mine && (
        <>
          <Button
            size="sm"
            variant="ghost"
            onClick={() => {
              setError(null);
              setDraft(draftFrom(selected));
            }}
          >
            Edit view
          </Button>
          <Button size="sm" variant="ghost" onClick={() => remove.mutate(selected.id)} disabled={remove.isPending}>
            Delete view
          </Button>
        </>
      )}
      {error && !draft && (
        <span role="alert" className="text-sm text-danger">
          {error}
        </span>
      )}

      <Drawer
        open={!!draft}
        onClose={closeDrawer}
        title={draft?.id ? "Edit view" : "Create view"}
        footer={
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setDraft(null)}>
              Cancel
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
              Set as default
            </label>

            <fieldset className="flex flex-col gap-1 border-0 p-0 m-0">
              <legend className="text-sm font-medium mb-1">Who can see this view</legend>
              {VISIBILITY.map((v) => (
                <label key={v.value} className="flex items-center gap-2 text-sm">
                  <input
                    type="radio"
                    name="saved-view-visibility"
                    value={v.value}
                    checked={draft.visibility === v.value}
                    onChange={() => update({ visibility: v.value })}
                  />
                  {v.label}
                </label>
              ))}
            </fieldset>

            {specific && (
              <div className="grid gap-3" style={{ gridTemplateColumns: "1fr 1fr" }}>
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
                      {conditionFields.map((f) => (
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
              {draft.columns.length === 0 && <p className="text-sm text-danger m-0">Choose at least one column.</p>}
              {draft.columns.length > 0 && (
                <p className="text-xs text-text-muted m-0">Shows: {draft.columns.map(label).join(", ")}</p>
              )}
            </fieldset>
          </div>
        )}
      </Drawer>
    </div>
  );
}
