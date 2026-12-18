import { useEffect, useState } from "react";
import { PageHeader } from "../../../shared/components/PageHeader";
import { parseApiError } from "../../../shared/api/errors";
import { useCan } from "../../../app/useCan";
import { listGroupMembers, listGroups, type GroupListItem, type GroupMemberPreview } from "../../hr/api";
import {
  createOvertimePolicy,
  deleteOvertimePolicy,
  listOvertimePolicies,
  updateOvertimePolicy,
  type OvertimePolicy,
  type OvertimePolicyInput,
  type WageBase,
} from "../../payroll/api";

/**
 * Overtime (phase 8, package 8.8). Named overtime policies, each for a group; one may be
 * the company default. Pick the group, see who it covers, then save.
 */

const WAGE_BASE: Record<WageBase, string> = {
  basic: "Basic",
  basic_da: "Basic + DA",
  basic_da_retaining: "Basic + DA + retaining allowance",
  gross: "Gross",
};
const EMPTY: OvertimePolicyInput = { name: "", multiplier: "2.0", wage_base: "basic_da", group_id: null, priority: 100, is_active: true };

export function OvertimePage() {
  // Creating, editing and deleting a policy all need configure on payroll.overtime; the
  // group member preview needs view on hr.groups (company scope).
  const canConfigure = useCan("payroll.overtime", "configure", "company");
  const canViewGroups = useCan("hr.groups", "view", "company");
  const [policies, setPolicies] = useState<OvertimePolicy[] | null>(null);
  const [groups, setGroups] = useState<GroupListItem[]>([]);
  const [editing, setEditing] = useState<string | null>(null);
  const [form, setForm] = useState<OvertimePolicyInput>(EMPTY);
  const [isDefault, setIsDefault] = useState(false);
  const [preview, setPreview] = useState<GroupMemberPreview[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);

  async function reload() {
    setPolicies(await listOvertimePolicies());
  }

  useEffect(() => {
    reload().catch((err: unknown) => setError(parseApiError(err).message));
  }, []);

  useEffect(() => {
    if (canViewGroups) listGroups().then(setGroups).catch(() => setGroups([]));
  }, [canViewGroups]);

  useEffect(() => {
    if (isDefault || !form.group_id || !canViewGroups) {
      setPreview(null);
      return;
    }
    listGroupMembers(form.group_id)
      .then((p) => setPreview(p.items))
      .catch(() => setPreview([]));
  }, [form.group_id, isDefault, canViewGroups]);

  const groupOf = (id: string | null) => (id ? groups.find((g) => g.id === id) : undefined);
  const defaultTaken = (policies ?? []).some((p) => p.group_id === null && p.id !== editing);

  function open(p: OvertimePolicy | null) {
    setStatus(null);
    setError(null);
    if (p) {
      const { id, ...rest } = p;
      setEditing(id);
      setForm({ ...rest, multiplier: String(Number(rest.multiplier).toFixed(1)) });
      setIsDefault(p.group_id === null);
    } else {
      setEditing(null);
      setForm(EMPTY);
      setIsDefault(false);
    }
  }

  async function save() {
    setError(null);
    try {
      const body = { ...form, name: form.name.trim(), group_id: isDefault ? null : form.group_id };
      if (editing) await updateOvertimePolicy(editing, body);
      else await createOvertimePolicy(body);
      setStatus("Overtime policy saved.");
      open(null);
      await reload();
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    }
  }

  async function remove(id: string) {
    setError(null);
    try {
      await deleteOvertimePolicy(id);
      if (editing === id) open(null);
      await reload();
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    }
  }

  const canSave = form.name.trim() !== "" && (isDefault || Boolean(form.group_id));

  return (
    <div className="flex flex-col h-full bg-white">
      <div className="sticky top-0 z-10 bg-white border-b border-slate-200">
        <PageHeader
          title="Overtime"
          action={
            canConfigure ? (
              <button type="button" disabled={!canSave} onClick={save} className="px-4 py-2 bg-indigo-600 text-white text-sm font-medium rounded-md disabled:opacity-50">
                Save
              </button>
            ) : undefined
          }
        />
      </div>
      <div className="px-8 py-6 flex-1 overflow-auto max-w-4xl">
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
        <section aria-labelledby="ot-list" className="mb-8">
          <h2 id="ot-list" className="text-base font-semibold text-slate-900">Overtime policies</h2>
          <p className="text-sm text-slate-500 mb-2">
            Each employee gets the active policy with the lowest priority whose group they are in, else the company default.
            With no policy at all, hourly staff get twice basic + DA (unverified default).
          </p>
          {policies === null ? (
            <p className="text-slate-400">Loading…</p>
          ) : policies.length === 0 ? (
            <p className="text-sm text-slate-600">No overtime policies yet.{canConfigure ? " Add one below." : ""}</p>
          ) : (
            <table className="w-full text-left text-sm border-t border-slate-200">
              <thead className="text-slate-500">
                <tr>
                  <th className="py-2 pr-4 font-medium">Name</th>
                  <th className="py-2 pr-4 font-medium text-right">Multiplier</th>
                  <th className="py-2 pr-4 font-medium">Wage base</th>
                  <th className="py-2 pr-4 font-medium">Applies to</th>
                  <th className="py-2 pr-4 font-medium text-right">Members</th>
                  {canConfigure && <th className="py-2" />}
                </tr>
              </thead>
              <tbody>
                {policies.map((p) => (
                  <tr key={p.id} className="border-t border-slate-200">
                    <td className="py-2 pr-4">{p.name}{p.is_active ? "" : " (off)"}</td>
                    <td className="py-2 pr-4 text-right">{Number(p.multiplier).toFixed(1)}x</td>
                    <td className="py-2 pr-4">{WAGE_BASE[p.wage_base]}</td>
                    <td className="py-2 pr-4">{p.group_id ? groupOf(p.group_id)?.name ?? "A group" : "Company default"}</td>
                    <td className="py-2 pr-4 text-right">{p.group_id ? groupOf(p.group_id)?.member_count ?? "" : ""}</td>
                    {canConfigure && (
                      <td className="py-2 text-right whitespace-nowrap">
                        <button type="button" aria-label={`Edit ${p.name}`} className="text-indigo-700 hover:underline mr-3" onClick={() => open(p)}>Edit</button>
                        <button type="button" aria-label={`Delete ${p.name}`} className="text-slate-600 hover:underline" onClick={() => remove(p.id)}>Delete</button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>

        {canConfigure && (
        <section aria-labelledby="ot-edit">
          <h2 id="ot-edit" className="text-base font-semibold text-slate-900 mb-2">{editing ? "Edit policy" : "New policy"}</h2>
          <div className="grid grid-cols-2 gap-3 max-w-2xl text-sm">
            <label>
              Name
              <input className="block w-full border border-slate-300 rounded-md px-2 py-1" value={form.name} maxLength={100} onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))} />
            </label>
            <label>
              Multiplier
              <select className="block w-full border border-slate-300 rounded-md px-2 py-1" value={form.multiplier} onChange={(e) => setForm((f) => ({ ...f, multiplier: e.target.value }))}>
                {["1.0", "1.5", "2.0"].map((m) => (<option key={m} value={m}>{m}x</option>))}
              </select>
            </label>
            <label>
              Wage base
              <select className="block w-full border border-slate-300 rounded-md px-2 py-1" value={form.wage_base} onChange={(e) => setForm((f) => ({ ...f, wage_base: e.target.value as WageBase }))}>
                {Object.entries(WAGE_BASE).map(([k, v]) => (<option key={k} value={k}>{v}</option>))}
              </select>
            </label>
            <label>
              Priority (lower wins)
              <input type="number" min={1} max={1000} className="block w-full border border-slate-300 rounded-md px-2 py-1" value={form.priority} onChange={(e) => setForm((f) => ({ ...f, priority: Number(e.target.value) || 100 }))} />
            </label>
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={isDefault} disabled={!isDefault && defaultTaken} onChange={(e) => setIsDefault(e.target.checked)} />
              Company default
            </label>
            <label>
              Group
              <select className="block w-full border border-slate-300 rounded-md px-2 py-1" disabled={isDefault} value={form.group_id ?? ""} onChange={(e) => setForm((f) => ({ ...f, group_id: e.target.value || null }))}>
                <option value="">Choose a group</option>
                {groups.map((g) => (<option key={g.id} value={g.id}>{g.name}</option>))}
              </select>
            </label>
          </div>
          {preview && (
            <div className="mt-4 text-sm" aria-label="Who it applies to">
              <p className="text-slate-500 mb-1">Applies to:</p>
              {preview.length === 0 ? (
                <p className="text-slate-600">Nobody in this group yet.</p>
              ) : (
                <ul className="list-disc pl-5">
                  {preview.map((m) => (<li key={m.id}>{m.name} ({m.employee_code})</li>))}
                </ul>
              )}
            </div>
          )}
          {editing && (
            <button type="button" onClick={() => open(null)} className="mt-3 px-4 py-2 border border-slate-300 text-sm rounded-md">
              Cancel
            </button>
          )}
        </section>
        )}
      </div>
    </div>
  );
}
