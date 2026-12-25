import { useEffect, useMemo, useState } from "react";
import { PageHeader } from "../../../shared/components/PageHeader";
import { ConfirmDialog } from "../../../shared/components/ConfirmDialog";
import { parseApiError } from "../../../shared/api/errors";
import { listLocations } from "../../identity/api";
import {
  createGroup,
  deleteGroup,
  getGroup,
  listDepartments,
  listEmployees,
  listGroupMembers,
  listGroups,
  previewGroup,
  updateGroup,
  type GroupCondition,
  type GroupField,
  type GroupListItem,
  type GroupMatch,
  type GroupMemberMode,
  type GroupMemberPreview,
  type GroupWriteInput,
} from "../../hr/api";
import { useCan } from "../../../app/useCan";
import { Select } from "../../../shared/ui";
import { DataTable, type DataTableColumn } from "../../../shared/ui/DataTable";
import { ListHeader } from "../../../shared/components/ListHeader";
import { useListView } from "../../../shared/components/useListView";

/**
 * Groups (phase 3, package 3.2; API Spec 10.2c).
 *
 * A list of saved audiences. Open one to see its conditions as rows you can add and
 * remove, the people named on it, and a preview of who currently matches. HR level
 * manages groups; a manager can read them. Groups the product keeps are read-only.
 */

const FIELD_LABELS: Record<GroupField, string> = {
  department: "Department",
  location: "Location",
  employment_type: "Employment type",
  level: "Level",
  position: "Position",
  gender: "Gender",
  reporting_manager: "Reporting manager",
};
const FIELDS = Object.keys(FIELD_LABELS) as GroupField[];
const EMPLOYMENT_TYPES = ["full_time", "part_time", "contract", "intern", "freelancer"];
const LEVELS = ["L1", "L2", "L3"];

type Option = { value: string; label: string };
type Draft = GroupWriteInput & { id: string | null; is_system: boolean };

const EMPTY: Draft = {
  id: null,
  is_system: false,
  name: "",
  description: null,
  match: "all",
  conditions: [],
  members: [],
};

function words(value: string): string {
  return value.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
}

export function GroupsPage() {
  const canEdit = useCan("hr.groups", "configure", "company");
  const [groups, setGroups] = useState<GroupListItem[] | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [preview, setPreview] = useState<{ total: number; items: GroupMemberPreview[] } | null>(null);
  const [options, setOptions] = useState<Record<string, Option[]>>({});
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);

  async function reload() {
    setGroups(await listGroups());
  }

  useEffect(() => {
    reload().catch((err: unknown) => setError(parseApiError(err).message));
    Promise.all([listDepartments({ limit: 100 }), listLocations(), listEmployees({ limit: 100 })])
      .then(([departments, locations, employees]) => {
        const people = employees.items.map((e) => ({
          value: e.id,
          label: `${[e.first_name, e.last_name].filter(Boolean).join(" ")} (${e.employee_code})`,
        }));
        setOptions({
          department: departments.items.map((d) => ({ value: d.id, label: d.name })),
          location: locations.map((l) => ({ value: l.id, label: l.name })),
          employment_type: EMPLOYMENT_TYPES.map((t) => ({ value: t, label: words(t) })),
          level: LEVELS.map((l) => ({ value: l, label: l })),
          reporting_manager: people,
          people,
        });
      })
      .catch(() => setOptions({}));
  }, []);

  const readOnly = !canEdit || !!draft?.is_system;
  const labelFor = useMemo(() => {
    const map = new Map<string, string>();
    for (const list of Object.values(options)) for (const o of list) map.set(o.value, o.label);
    return (value: string) => map.get(value) ?? value;
  }, [options]);

  async function open(id: string) {
    setError(null);
    setStatus(null);
    try {
      const group = await getGroup(id);
      setDraft({
        id: group.id,
        is_system: group.is_system,
        name: group.name,
        description: group.description,
        match: group.match,
        conditions: group.conditions,
        members: group.members.map((m) => ({ employee_id: m.employee_id, mode: m.mode })),
      });
      const members = await listGroupMembers(id);
      setPreview({ total: members.total, items: members.items });
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    }
  }

  function startNew() {
    setError(null);
    setStatus(null);
    setPreview(null);
    setDraft({ ...EMPTY });
  }

  function change(patch: Partial<Draft>) {
    setStatus(null);
    setDraft((d) => (d ? { ...d, ...patch } : d));
  }

  function setCondition(index: number, patch: Partial<GroupCondition>) {
    if (!draft) return;
    const conditions = draft.conditions.map((c, i) => (i === index ? { ...c, ...patch } : c));
    change({ conditions });
  }

  async function refreshPreview() {
    if (!draft) return;
    setError(null);
    try {
      const page = await previewGroup({
        match: draft.match,
        conditions: draft.conditions,
        members: draft.members,
      });
      setPreview({ total: page.total, items: page.items });
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    }
  }

  async function save() {
    if (!draft) return;
    setBusy(true);
    setError(null);
    const body: GroupWriteInput = {
      name: draft.name.trim(),
      description: draft.description?.trim() || null,
      match: draft.match,
      conditions: draft.conditions,
      members: draft.members,
    };
    try {
      const saved = draft.id ? await updateGroup(draft.id, body) : await createGroup(body);
      setDraft({ ...draft, id: saved.id, name: saved.name });
      setStatus("Group saved.");
      await reload();
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!draft?.id) return;
    setBusy(true);
    try {
      await deleteGroup(draft.id);
      setConfirmDelete(false);
      setDraft(null);
      setPreview(null);
      setStatus("Group deleted.");
      await reload();
    } catch (err: unknown) {
      setConfirmDelete(false);
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  function valuesControl(condition: GroupCondition, index: number) {
    const choices = options[condition.field];
    const label = `Condition ${index + 1} values`;
    if (!choices) {
      return (
        <input
          aria-label={label}
          disabled={readOnly}
          value={condition.values.join(", ")}
          onChange={(e) =>
            setCondition(index, {
              values: e.target.value.split(",").map((v) => v.trim()).filter(Boolean),
            })
          }
          placeholder="Comma-separated values"
          className="border border-slate-300 rounded px-2 py-1 text-sm w-full"
        />
      );
    }
    return (
      <Select
        aria-label={label}
        multiple
        disabled={readOnly}
        value={condition.values}
        onChange={(e) =>
          setCondition(index, { values: Array.from(e.target.selectedOptions).map((o) => o.value) })
        }
        className="border border-slate-300 rounded px-2 py-1 text-sm w-full min-h-[4rem]"
      >
        {choices.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </Select>
    );
  }

  const action = draft ? (
    <div className="flex gap-2">
      <button
        type="button"
        data-esc-back
        onClick={() => setDraft(null)}
        className="px-4 py-2 border border-slate-300 text-sm rounded-md"
      >
        Back to groups
      </button>
      {!readOnly && (
        <button
          type="button"
          onClick={save}
          disabled={busy || !draft.name.trim()}
          className="px-4 py-2 bg-indigo-600 text-white text-sm font-medium rounded-md disabled:opacity-50"
        >
          {busy ? "Saving…" : "Save"}
        </button>
      )}
    </div>
  ) : canEdit ? (
    <button
      type="button"
      onClick={startNew}
      className="px-4 py-2 bg-indigo-600 text-white text-sm font-medium rounded-md"
    >
      New group
    </button>
  ) : undefined;

  const columns: DataTableColumn<GroupListItem>[] = [
    {
      key: "name",
      header: "Name",
      render: (g) => (
        <>
          <button type="button" onClick={() => open(g.id)} className="text-indigo-700 hover:underline">
            {g.name}
          </button>
          {g.is_system && <span className="ml-2 text-xs text-slate-400">Kept by EMS Pro</span>}
        </>
      ),
    },
    { key: "description", header: "Description", render: (g) => <span className="text-slate-600">{g.description ?? ""}</span> },
    { key: "member_count", header: "Members", align: "right", render: (g) => g.member_count },
  ];
  const list = useListView({ entity: "groups", columns, rows: groups ?? undefined, rowKey: (g: GroupListItem) => g.id });

  return (
    <div className="flex flex-col h-full bg-white">
      <div className="sticky top-0 z-10 bg-white border-b border-slate-200">
        <PageHeader title={draft ? draft.name || "New group" : undefined} action={action} />
      </div>
      <div className="px-8 py-6 flex-1 overflow-auto max-w-5xl">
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

        {!draft && <ListHeader list={list} />}
        {!draft &&
          (groups === null ? (
            !error && <p className="text-slate-400">Loading groups…</p>
          ) : groups.length === 0 ? (
            <p className="text-sm text-slate-600">
              No groups yet.{" "}
              {canEdit ? "Create one to target announcements and policies at the right people." : ""}
            </p>
          ) : (
            <DataTable<GroupListItem>
              columns={list.columns}
              rows={list.rows}
              rowKey={(g) => g.id}
              layout={list.layout}
              onResize={list.setWidth}
            />
          ))}

        {draft && (
          <>
            {draft.is_system && (
              <p className="mb-4 text-sm text-slate-500">This group is kept by EMS Pro and cannot be changed.</p>
            )}
            <section aria-labelledby="group-details" className="mb-8">
              <h2 id="group-details" className="text-base font-semibold text-slate-900">
                Details
              </h2>
              <p className="text-sm text-slate-500 mb-3">A name people will recognise when choosing an audience.</p>
              <label className="block text-sm text-slate-800 mb-1" htmlFor="group-name">
                Name
              </label>
              <input
                id="group-name"
                disabled={readOnly}
                value={draft.name}
                onChange={(e) => change({ name: e.target.value })}
                className="border border-slate-300 rounded px-2 py-1 text-sm w-full mb-3"
              />
              <label className="block text-sm text-slate-800 mb-1" htmlFor="group-description">
                Description
              </label>
              <input
                id="group-description"
                disabled={readOnly}
                value={draft.description ?? ""}
                onChange={(e) => change({ description: e.target.value })}
                className="border border-slate-300 rounded px-2 py-1 text-sm w-full"
              />
            </section>

            <section aria-labelledby="group-conditions" className="mb-8">
              <h2 id="group-conditions" className="text-base font-semibold text-slate-900">
                Conditions
              </h2>
              <p className="text-sm text-slate-500 mb-3">Active employees who match are in the group.</p>
              <label className="text-sm text-slate-800 mr-2" htmlFor="group-match">
                Match
              </label>
              <Select
                id="group-match"
                disabled={readOnly}
                value={draft.match}
                onChange={(e) => change({ match: e.target.value as GroupMatch })}
                className="border border-slate-300 rounded px-2 py-1 text-sm mb-3"
              >
                <option value="all">All conditions</option>
                <option value="any">Any condition</option>
              </Select>
              {draft.conditions.length === 0 && (
                <p className="text-sm text-slate-500 mb-2">No conditions: only the people named below are in this group.</p>
              )}
              {draft.conditions.map((c, i) => (
                <div key={i} className="grid grid-cols-12 gap-2 py-2 border-b border-slate-200 items-start">
                  <Select
                    aria-label={`Condition ${i + 1} field`}
                    disabled={readOnly}
                    value={c.field}
                    onChange={(e) => setCondition(i, { field: e.target.value as GroupField, values: [] })}
                    className="col-span-3 border border-slate-300 rounded px-2 py-1 text-sm"
                  >
                    {FIELDS.map((f) => (
                      <option key={f} value={f}>
                        {FIELD_LABELS[f]}
                      </option>
                    ))}
                  </Select>
                  <Select
                    aria-label={`Condition ${i + 1} operator`}
                    disabled={readOnly}
                    value={c.operator}
                    onChange={(e) => setCondition(i, { operator: e.target.value as GroupCondition["operator"] })}
                    className="col-span-2 border border-slate-300 rounded px-2 py-1 text-sm"
                  >
                    <option value="in">is one of</option>
                    <option value="not_in">is not one of</option>
                  </Select>
                  <div className="col-span-6">{valuesControl(c, i)}</div>
                  {!readOnly && (
                    <button
                      type="button"
                      aria-label={`Remove condition ${i + 1}`}
                      onClick={() => change({ conditions: draft.conditions.filter((_, j) => j !== i) })}
                      className="col-span-1 text-sm text-slate-500 hover:text-red-700"
                    >
                      ✕
                    </button>
                  )}
                </div>
              ))}
              {!readOnly && (
                <button
                  type="button"
                  onClick={() =>
                    change({ conditions: [...draft.conditions, { field: "department", operator: "in", values: [] }] })
                  }
                  className="mt-2 text-sm text-indigo-700 hover:underline"
                >
                  Add condition
                </button>
              )}
            </section>

            <section aria-labelledby="group-people" className="mb-8">
              <h2 id="group-people" className="text-base font-semibold text-slate-900">
                Named people
              </h2>
              <p className="text-sm text-slate-500 mb-3">
                Add someone the conditions miss, or keep someone out whom they match.
              </p>
              {draft.members.map((m, i) => (
                <div key={m.employee_id} className="flex gap-2 items-center py-1 border-b border-slate-200">
                  <span className="text-sm flex-1">{labelFor(m.employee_id)}</span>
                  <Select
                    aria-label={`${labelFor(m.employee_id)} mode`}
                    disabled={readOnly}
                    value={m.mode}
                    onChange={(e) =>
                      change({
                        members: draft.members.map((x, j) =>
                          j === i ? { ...x, mode: e.target.value as GroupMemberMode } : x,
                        ),
                      })
                    }
                    className="border border-slate-300 rounded px-2 py-1 text-sm"
                  >
                    <option value="include">Include</option>
                    <option value="exclude">Exclude</option>
                  </Select>
                  {!readOnly && (
                    <button
                      type="button"
                      aria-label={`Remove ${labelFor(m.employee_id)}`}
                      onClick={() => change({ members: draft.members.filter((_, j) => j !== i) })}
                      className="text-sm text-slate-500 hover:text-red-700"
                    >
                      ✕
                    </button>
                  )}
                </div>
              ))}
              {!readOnly && (
                <Select
                  aria-label="Add a person"
                  value=""
                  onChange={(e) =>
                    e.target.value &&
                    change({ members: [...draft.members, { employee_id: e.target.value, mode: "include" }] })
                  }
                  className="mt-2 border border-slate-300 rounded px-2 py-1 text-sm"
                >
                  <option value="">Add a person…</option>
                  {(options.people ?? [])
                    .filter((p) => !draft.members.some((m) => m.employee_id === p.value))
                    .map((p) => (
                      <option key={p.value} value={p.value}>
                        {p.label}
                      </option>
                    ))}
                </Select>
              )}
            </section>

            <section aria-labelledby="group-preview" className="mb-8">
              <h2 id="group-preview" className="text-base font-semibold text-slate-900">
                Members
              </h2>
              <p className="text-sm text-slate-500 mb-3">Who is in the group right now.</p>
              {!readOnly && (
                <button type="button" onClick={refreshPreview} className="mb-2 text-sm text-indigo-700 hover:underline">
                  Update preview
                </button>
              )}
              {preview && (
                <>
                  <p className="text-sm text-slate-700 mb-2">
                    {preview.total} {preview.total === 1 ? "person" : "people"}
                  </p>
                  <ul className="text-sm text-slate-700">
                    {preview.items.map((p) => (
                      <li key={p.id} className="py-1 border-b border-slate-200">
                        {p.name} <span className="text-slate-400">{p.employee_code}</span>
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </section>

            {!readOnly && draft.id && (
              <button
                type="button"
                onClick={() => setConfirmDelete(true)}
                className="text-sm text-red-700 hover:underline"
              >
                Delete group
              </button>
            )}
          </>
        )}
      </div>
      <ConfirmDialog
        open={confirmDelete}
        title="Delete group"
        message="Delete this group? Anything still using it must be changed first."
        confirmLabel="Delete"
        danger
        busy={busy}
        onConfirm={remove}
        onCancel={() => setConfirmDelete(false)}
      />
    </div>
  );
}
