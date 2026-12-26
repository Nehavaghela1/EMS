import { useEffect, useState } from "react";
import { parseApiError } from "../../../shared/api/errors";
import { listGroups, type GroupListItem } from "../../hr/api";
import { getCompanySettings } from "../../identity/api";
import {
  changeLeaveYear,
  createLeaveType,
  listLeaveTypes,
  previewLeaveYearChange,
  updateLeaveType,
  type LeaveType,
  type LeaveYearPreview,
  type YearEndAction,
} from "../../time_leave/api";

/**
 * Leave policy (phase 7, package 7.3): each leave type's accrual, year end, expiry,
 * negative balance, sandwich rule and group; and changing the leave year with a
 * preview of what it does to balances.
 */

const MONTHS = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];
const YEAR_END: Record<YearEndAction, string> = {
  carry_forward_cap: "Carry forward, up to the limit",
  carry_forward: "Carry forward everything",
  lapse: "Lapse",
  encash: "Encash",
};

type PolicyFields = Pick<
  LeaveType,
  | "accrual"
  | "year_end_action"
  | "carry_forward_limit"
  | "carry_expiry_months"
  | "negative_balance_limit"
  | "sandwich_rule"
  | "group_id"
  // Package 25 (finding 7): the fields that decide pay.
  | "annual_allowance"
  | "is_paid"
  | "is_encashable"
>;

function fieldsOf(t: LeaveType): PolicyFields {
  return {
    accrual: t.accrual ?? "yearly",
    year_end_action: t.year_end_action ?? "carry_forward_cap",
    carry_forward_limit: t.carry_forward_limit,
    carry_expiry_months: t.carry_expiry_months ?? null,
    negative_balance_limit: t.negative_balance_limit ?? "0",
    sandwich_rule: t.sandwich_rule ?? false,
    group_id: t.group_id ?? null,
    annual_allowance: t.annual_allowance,
    is_paid: t.is_paid,
    is_encashable: t.is_encashable,
  };
}

/** Only what changed is sent: the server locks the paid flag once a balance or a leave
 * uses the type, so an unchanged flag must not travel. */
function changedFields(before: LeaveType, draft: PolicyFields): Partial<PolicyFields> {
  const was = fieldsOf(before);
  return Object.fromEntries(
    (Object.keys(draft) as (keyof PolicyFields)[])
      .filter((k) => String(draft[k] ?? "") !== String(was[k] ?? ""))
      .map((k) => [k, draft[k]]),
  ) as Partial<PolicyFields>;
}

const EMPTY_NEW = { name: "", code: "", annual_allowance: "0", is_paid: true, is_encashable: false };

export function LeavePolicyTab() {
  const [types, setTypes] = useState<LeaveType[] | null>(null);
  const [groups, setGroups] = useState<GroupListItem[]>([]);
  const [selected, setSelected] = useState<string>("");
  const [draft, setDraft] = useState<PolicyFields | null>(null);
  const [startMonth, setStartMonth] = useState<number | null>(null);
  const [newMonth, setNewMonth] = useState<number>(1);
  const [preview, setPreview] = useState<LeaveYearPreview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [newType, setNewType] = useState(EMPTY_NEW);

  async function reload() {
    const list = await listLeaveTypes();
    setTypes(list);
    return list;
  }

  useEffect(() => {
    reload().catch((err: unknown) => setError(parseApiError(err).message));
    listGroups().then(setGroups).catch(() => setGroups([]));
    getCompanySettings()
      .then((s) => {
        const month = Number(s.find((x) => x.key === "leave.year_start_month")?.value ?? 1);
        setStartMonth(month);
        setNewMonth(month);
      })
      .catch(() => setStartMonth(null));
  }, []);

  function choose(id: string) {
    setSelected(id);
    setStatus(null);
    const t = types?.find((x) => x.id === id);
    setDraft(t ? fieldsOf(t) : null);
  }

  async function savePolicy() {
    if (!draft || !selected) return;
    const before = types?.find((x) => x.id === selected);
    const body = before ? changedFields(before, draft) : draft;
    setError(null);
    if (Object.keys(body).length === 0) {
      setStatus("Nothing changed.");
      return;
    }
    try {
      await updateLeaveType(selected, body);
      setStatus("Leave policy saved.");
      await reload();
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    }
  }

  async function addType() {
    setError(null);
    setStatus(null);
    try {
      const created = await createLeaveType({
        ...newType,
        name: newType.name.trim(),
        code: newType.code.trim(),
        annual_allowance: newType.annual_allowance.trim() || "0",
      });
      setNewType(EMPTY_NEW);
      await reload();
      setStatus(`Leave type "${created.name}" added.`);
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    }
  }

  async function runPreview() {
    setError(null);
    setStatus(null);
    try {
      setPreview(await previewLeaveYearChange(newMonth));
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    }
  }

  async function confirmChange() {
    setError(null);
    try {
      await changeLeaveYear(newMonth);
      setStartMonth(newMonth);
      setPreview(null);
      setStatus(`The leave year now starts in ${MONTHS[newMonth - 1]}.`);
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    }
  }

  const set = <K extends keyof PolicyFields>(key: K, value: PolicyFields[K]) =>
    setDraft((d) => (d ? { ...d, [key]: value } : d));

  return (
    <div>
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
      <section aria-labelledby="lp-type" className="mb-10">
        <h2 id="lp-type" className="text-base font-semibold text-slate-900">Leave policy</h2>
        <p className="text-sm text-slate-500 mb-2">Choose a leave type to set how it builds up, what happens at year end, and who may use it.</p>
        <label className="text-sm">
          Leave type
          <select className="block w-64 border border-slate-300 rounded-md px-2 py-1" value={selected} onChange={(e) => choose(e.target.value)}>
            <option value="">Choose a leave type</option>
            {(types ?? []).map((t) => (<option key={t.id} value={t.id}>{t.name}</option>))}
          </select>
        </label>
        {draft && (
          <div className="mt-4 grid grid-cols-2 gap-3 max-w-2xl text-sm">
            <label>
              Builds up
              <select className="block w-full border border-slate-300 rounded-md px-2 py-1" value={draft.accrual} onChange={(e) => set("accrual", e.target.value as "yearly" | "monthly")}>
                <option value="yearly">All at the start of the year</option>
                <option value="monthly">A twelfth each month</option>
              </select>
            </label>
            <label>
              At year end
              <select className="block w-full border border-slate-300 rounded-md px-2 py-1" value={draft.year_end_action} onChange={(e) => set("year_end_action", e.target.value as YearEndAction)}>
                {Object.entries(YEAR_END).map(([k, v]) => (<option key={k} value={k}>{v}</option>))}
              </select>
            </label>
            <label>
              Carry-forward limit (days)
              <input className="block w-full border border-slate-300 rounded-md px-2 py-1" value={draft.carry_forward_limit} onChange={(e) => set("carry_forward_limit", e.target.value)} />
            </label>
            <label>
              Carried days expire after (months)
              <input type="number" min={1} max={12} className="block w-full border border-slate-300 rounded-md px-2 py-1" value={draft.carry_expiry_months ?? ""} placeholder="Never" onChange={(e) => set("carry_expiry_months", e.target.value ? Number(e.target.value) : null)} />
            </label>
            <label>
              May go below zero by (days)
              <input className="block w-full border border-slate-300 rounded-md px-2 py-1" value={draft.negative_balance_limit} onChange={(e) => set("negative_balance_limit", e.target.value)} />
            </label>
            <label>
              Who may use it
              <select className="block w-full border border-slate-300 rounded-md px-2 py-1" value={draft.group_id ?? ""} onChange={(e) => set("group_id", e.target.value || null)}>
                <option value="">Everyone</option>
                {groups.map((g) => (<option key={g.id} value={g.id}>{g.name}</option>))}
              </select>
            </label>
            <label>
              Days a year
              <input className="block w-full border border-slate-300 rounded-md px-2 py-1" value={draft.annual_allowance} onChange={(e) => set("annual_allowance", e.target.value)} />
            </label>
            <div />
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={Boolean(draft.is_paid)} onChange={(e) => set("is_paid", e.target.checked)} />
              Paid leave (unpaid days are loss of pay)
            </label>
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={Boolean(draft.is_encashable)} onChange={(e) => set("is_encashable", e.target.checked)} />
              Unused days are paid in the full and final settlement
            </label>
            <p className="col-span-2 text-xs text-slate-500">
              A new "days a year" applies to balances made from now on. The paid flag cannot change once anyone has a balance or leave of this type.
            </p>
            <label className="flex items-center gap-2 col-span-2">
              <input type="checkbox" checked={Boolean(draft.sandwich_rule)} onChange={(e) => set("sandwich_rule", e.target.checked)} />
              Count weekends and holidays inside a leave (sandwich rule)
            </label>
            <div className="col-span-2">
              <button type="button" onClick={savePolicy} className="px-4 py-2 bg-indigo-600 text-white rounded-md">
                Save leave policy
              </button>
            </div>
          </div>
        )}
      </section>

      <section aria-labelledby="lp-new" className="mb-10">
        <h2 id="lp-new" className="text-base font-semibold text-slate-900">New leave type</h2>
        <p className="text-sm text-slate-500 mb-2">Add a leave type of the company's own. Its other rules are set above once it exists.</p>
        <div className="grid grid-cols-3 gap-3 max-w-2xl text-sm">
          <label>
            Name
            <input className="block w-full border border-slate-300 rounded-md px-2 py-1" value={newType.name} onChange={(e) => setNewType({ ...newType, name: e.target.value })} />
          </label>
          <label>
            Code
            <input className="block w-full border border-slate-300 rounded-md px-2 py-1" value={newType.code} onChange={(e) => setNewType({ ...newType, code: e.target.value })} />
          </label>
          <label>
            Days a year for the new type
            <input className="block w-full border border-slate-300 rounded-md px-2 py-1" value={newType.annual_allowance} onChange={(e) => setNewType({ ...newType, annual_allowance: e.target.value })} />
          </label>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={newType.is_paid} onChange={(e) => setNewType({ ...newType, is_paid: e.target.checked })} />
            Paid
          </label>
          <label className="flex items-center gap-2 col-span-2">
            <input type="checkbox" checked={newType.is_encashable} onChange={(e) => setNewType({ ...newType, is_encashable: e.target.checked })} />
            Encashable in the full and final settlement
          </label>
          <div className="col-span-3">
            <button type="button" disabled={!newType.name.trim() || !newType.code.trim()} onClick={addType} className="px-4 py-2 bg-indigo-600 text-white rounded-md disabled:opacity-50">
              Add leave type
            </button>
          </div>
        </div>
      </section>

      <section aria-labelledby="lp-year">
        <h2 id="lp-year" className="text-base font-semibold text-slate-900">Leave year</h2>
        <p className="text-sm text-slate-500 mb-2">
          {startMonth ? `The leave year starts in ${MONTHS[startMonth - 1]}.` : ""} Preview a change before you make it.
        </p>
        <div className="flex gap-2 items-end text-sm">
          <label>
            New start month
            <select className="block border border-slate-300 rounded-md px-2 py-1" value={newMonth} onChange={(e) => { setNewMonth(Number(e.target.value)); setPreview(null); }}>
              {MONTHS.map((m, i) => (<option key={m} value={i + 1}>{m}</option>))}
            </select>
          </label>
          <button type="button" onClick={runPreview} className="px-4 py-2 border border-slate-300 rounded-md">
            Preview
          </button>
        </div>
        {preview && (
          <div className="mt-4 text-sm" aria-live="polite">
            {preview.effect === "unchanged" && <p>That is already the start month.</p>}
            {preview.effect === "refused" && (
              <p className="text-red-700">
                This would go back into a leave year already closed. You can change it on or after {preview.possible_from}.
              </p>
            )}
            {preview.effect === "continues" && (
              <p>
                The current leave year runs on until {preview.current_year_ends}; the next one starts {preview.next_year_starts}.
                Balances are not touched now.
              </p>
            )}
            {preview.effect === "closes_now" && (
              <>
                <p>The current leave year closes now. Each balance's year-end rule applies:</p>
                <table className="mt-2 w-full text-left border-t border-slate-200">
                  <thead className="text-slate-500">
                    <tr>
                      <th className="py-1 pr-4 font-medium">Employee</th>
                      <th className="py-1 pr-4 font-medium">Leave type</th>
                      <th className="py-1 pr-4 font-medium text-right">Unused</th>
                      <th className="py-1 pr-4 font-medium text-right">Carried</th>
                      <th className="py-1 pr-4 font-medium text-right">Lapsed</th>
                      <th className="py-1 font-medium text-right">Encashed</th>
                    </tr>
                  </thead>
                  <tbody>
                    {preview.closing.map((r) => (
                      <tr key={`${r.employee_id}-${r.leave_type}`} className="border-t border-slate-100">
                        <td className="py-1 pr-4">{r.employee_name}</td>
                        <td className="py-1 pr-4">{r.leave_type}</td>
                        <td className="py-1 pr-4 text-right">{r.unused}</td>
                        <td className="py-1 pr-4 text-right">{r.carried}</td>
                        <td className="py-1 pr-4 text-right">{r.lapsed}</td>
                        <td className="py-1 text-right">{r.encashed}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </>
            )}
            {(preview.effect === "continues" || preview.effect === "closes_now") && (
              <button type="button" onClick={confirmChange} className="mt-3 px-4 py-2 bg-indigo-600 text-white rounded-md">
                Change the leave year to {MONTHS[newMonth - 1]}
              </button>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
