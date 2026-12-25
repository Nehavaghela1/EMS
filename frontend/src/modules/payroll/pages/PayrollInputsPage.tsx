import { useEffect, useMemo, useState } from "react";
import { ValidationLog } from "../components/ValidationLog";
import { parseApiError } from "../../../shared/api/errors";
import { listEmployees, type Employee } from "../../hr/api";
import { Can } from "../../../app/Can";
import { useCan } from "../../../app/useCan";
import { DataTable, type DataTableColumn } from "../../../shared/ui";
import { ListHeader } from "../../../shared/components/ListHeader";
import { useListView } from "../../../shared/components/useListView";
import {
  addAdjustment,
  clearStatutoryOverride,
  getPayrollReadiness,
  holdSalary,
  listAdjustments,
  listHolds,
  listStatutoryOverrides,
  overwriteAdjustment,
  releaseHold,
  workOutAutoLines,
  removeAdjustment,
  setStatutoryOverride,
  type AdjustmentInput,
  type PayrollAdjustment,
  type PayrollReadiness,
  type SalaryHold,
  type StatutoryOverride,
} from "../api";

/**
 * Payroll inputs (phase 8, package 8.6): what must be cleared before a run, and the
 * month's one-off pay, salary holds and per-employee statutory overrides.
 */

const TABS = [
  { id: "readiness", label: "Readiness" },
  { id: "validation", label: "Validation log" },
  { id: "one_off", label: "One-off pay" },
  { id: "holds", label: "Holds" },
  { id: "overrides", label: "Statutory overrides" },
] as const;
type TabId = (typeof TABS)[number]["id"];

const SEVERITY: Record<string, string> = { block: "Blocks the run", warn: "Warning", off: "Not checked" };
const CATEGORY: Record<AdjustmentInput["category"], string> = {
  bonus: "Bonus",
  arrears: "Arrears",
  other_earning: "Other earning",
  recovery: "Recovery",
  other_deduction: "Other deduction",
};

function lastMonth(): { month: number; year: number } {
  const d = new Date();
  return d.getMonth() === 0 ? { month: 12, year: d.getFullYear() - 1 } : { month: d.getMonth(), year: d.getFullYear() };
}

export function PayrollInputsPage() {
  const [chosenTab, setTab] = useState<TabId>("readiness");
  // Each tab shows only when its list call passes: readiness needs runs operate.
  const allowed: Record<TabId, boolean> = {
    readiness: useCan("payroll.runs", "operate", "company"),
    validation: useCan("payroll.runs", "operate", "company"),
    one_off: useCan("payroll.adjustments", "view", "company"),
    holds: useCan("payroll.holds", "view", "company"),
    overrides: useCan("payroll.statutory_overrides", "view", "company"),
  };
  const visibleTabs = TABS.filter((t) => allowed[t.id]);
  const tab: TabId | undefined = allowed[chosenTab] ? chosenTab : visibleTabs[0]?.id;
  const [period, setPeriod] = useState(lastMonth());
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    listEmployees({ limit: 200 })
      .then((p) => setEmployees(p.items))
      .catch(() => setEmployees([]));
  }, []);

  const names = useMemo(
    () => Object.fromEntries(employees.map((e) => [e.id, `${e.first_name} ${e.last_name ?? ""}`.trim()])),
    [employees],
  );

  return (
    <div className="flex flex-col h-full bg-white">
      <div className="sticky top-0 z-10 bg-white border-b border-slate-200">
        <div className="px-8 flex items-end justify-between gap-6">
          <div role="tablist" aria-label="Payroll inputs" className="flex gap-6">
            {visibleTabs.map((t) => (
              <button
                key={t.id}
                type="button"
                role="tab"
                aria-selected={tab === t.id}
                onClick={() => { setTab(t.id); setError(null); }}
                className={`py-2 text-sm border-b-2 ${tab === t.id ? "border-indigo-600 text-indigo-700" : "border-transparent text-slate-600"}`}
              >
                {t.label}
              </button>
            ))}
          </div>
          {tab !== undefined && tab !== "overrides" && (
            <div className="flex gap-2 pb-2 text-sm">
              <label>
                Month
                <input type="number" min={1} max={12} className="ml-1 w-16 border border-slate-300 rounded-md px-2 py-1" value={period.month} onChange={(e) => setPeriod((p) => ({ ...p, month: Number(e.target.value) || 1 }))} />
              </label>
              <label>
                Year
                <input type="number" className="ml-1 w-20 border border-slate-300 rounded-md px-2 py-1" value={period.year} onChange={(e) => setPeriod((p) => ({ ...p, year: Number(e.target.value) || p.year }))} />
              </label>
            </div>
          )}
        </div>
      </div>
      <div role="tabpanel" className="px-8 py-6 flex-1 overflow-auto">
        {error && (
          <p role="alert" className="mb-4 text-sm text-red-700 border border-red-200 rounded-md px-4 py-3">
            {error}
          </p>
        )}
        {tab === "readiness" && <ReadinessTab period={period} onError={setError} />}
        {tab === "validation" && <ValidationLog month={period.month} year={period.year} />}
        {tab === "one_off" && <OneOffTab period={period} employees={employees} names={names} onError={setError} />}
        {tab === "holds" && <HoldsTab period={period} employees={employees} names={names} onError={setError} />}
        {tab === "overrides" && <OverridesTab employees={employees} names={names} onError={setError} />}
      </div>
    </div>
  );
}

type Period = { month: number; year: number };
type ErrorFn = (message: string | null) => void;

function EmployeeSelect({ employees, value, onChange }: { employees: Employee[]; value: string; onChange: (v: string) => void }) {
  return (
    <label className="text-sm">
      Employee
      <select className="block border border-slate-300 rounded-md px-2 py-1" value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">Choose an employee</option>
        {employees.map((e) => (
          <option key={e.id} value={e.id}>{`${e.first_name} ${e.last_name ?? ""}`.trim()} ({e.employee_code})</option>
        ))}
      </select>
    </label>
  );
}

function ReadinessTab({ period, onError }: { period: Period; onError: ErrorFn }) {
  const [data, setData] = useState<PayrollReadiness | null>(null);
  const [lines, setLines] = useState<PayrollAdjustment[] | null>(null);
  const [amounts, setAmounts] = useState<Record<string, string>>({});
  async function reload() {
    setData(await getPayrollReadiness(period.month, period.year));
  }
  useEffect(() => {
    reload().catch((err: unknown) => onError(parseApiError(err).message));
    setLines(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [period, onError]);

  async function act(fn: () => Promise<unknown>) {
    onError(null);
    try {
      await fn();
      setLines(await workOutAutoLines(period.month, period.year));
      await reload();
    } catch (err: unknown) {
      onError(parseApiError(err).message);
    }
  }

  if (!data) return <p className="text-slate-400">Loading…</p>;
  return (
    <>
    <Can k="payroll.adjustments" level="operate" scope="company">
    <section aria-labelledby="rd-auto" className="mb-8">
      <h2 id="rd-auto" className="text-base font-semibold text-slate-900">Corrections and overtime worked out by the system</h2>
      <p className="text-sm text-slate-500 mb-2">
        Arrears or recoveries for paid months whose attendance changed, and overtime pay. Change an amount or dismiss a line before the run.
      </p>
      <button type="button" onClick={() => act(async () => undefined)} className="px-3 py-2 border border-slate-300 rounded-md text-sm">
        Work out corrections and overtime
      </button>
      {lines && (
        lines.length === 0 ? (
          <p className="mt-2 text-sm text-slate-600">Nothing to correct and no overtime this month.</p>
        ) : (
          <ul className="mt-3 divide-y divide-slate-200 border-y border-slate-200 text-sm">
            {lines.map((l) => (
              <li key={l.id} className="py-2 flex items-center gap-3">
                <span className="flex-1">{l.label}{l.status === "dismissed" ? " (dismissed)" : ""}{l.amount_overridden ? " (amount changed by HR)" : ""}</span>
                {l.status === "pending" && (
                  <>
                    <input
                      aria-label={`Amount for ${l.label}`}
                      inputMode="decimal"
                      className="w-28 border border-slate-300 rounded-md px-2 py-1 text-right"
                      value={amounts[l.id] ?? l.amount}
                      onChange={(e) => setAmounts((a) => ({ ...a, [l.id]: e.target.value }))}
                    />
                    <button type="button" className="text-indigo-700 hover:underline" onClick={() => act(() => overwriteAdjustment(l.id, (amounts[l.id] ?? l.amount).trim()))}>
                      Set amount
                    </button>
                    <button type="button" className="text-slate-600 hover:underline" onClick={() => act(() => removeAdjustment(l.id))}>
                      Dismiss
                    </button>
                  </>
                )}
                {l.status !== "pending" && <span className="text-slate-500">{l.amount}</span>}
              </li>
            ))}
          </ul>
        )
      )}
    </section>
    </Can>
    <section aria-labelledby="rd-title">
      <h2 id="rd-title" className="text-base font-semibold text-slate-900">
        {data.ready ? "Ready to run payroll" : "Not ready: clear what blocks the run first"}
      </h2>
      <p className="text-sm text-slate-500 mb-3">Which checks block or only warn is set on the Company &amp; Locale screen.</p>
      <table className="w-full text-left text-sm border-t border-slate-200">
        <thead className="text-slate-500">
          <tr>
            <th className="py-2 pr-4 font-medium">Check</th>
            <th className="py-2 pr-4 font-medium">Effect</th>
            <th className="py-2 pr-4 font-medium text-right">Found</th>
            <th className="py-2 font-medium">Who</th>
          </tr>
        </thead>
        <tbody>
          {data.checks.map((c) => (
            <tr key={c.key} className="border-t border-slate-200 align-top">
              <td className="py-2 pr-4">{c.label}</td>
              <td className="py-2 pr-4">{SEVERITY[c.severity]}</td>
              <td className="py-2 pr-4 text-right">{c.count}</td>
              <td className="py-2 text-slate-600">
                {c.items.map((i) => `${i.employee_name ?? ""}${i.employee_name ? ": " : ""}${i.detail}`).join("; ")}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
    </>
  );
}

function OneOffTab({ period, employees, names, onError }: { period: Period; employees: Employee[]; names: Record<string, string>; onError: ErrorFn }) {
  const [rows, setRows] = useState<PayrollAdjustment[] | null>(null);
  const [employeeId, setEmployeeId] = useState("");
  const [category, setCategory] = useState<AdjustmentInput["category"]>("bonus");
  const [label, setLabel] = useState("");
  const [amount, setAmount] = useState("");
  const [taxable, setTaxable] = useState(true);
  const kind: AdjustmentInput["kind"] = category === "recovery" || category === "other_deduction" ? "deduction" : "earning";
  const canAdjust = useCan("payroll.adjustments", "operate", "company");

  async function reload() {
    setRows(await listAdjustments(period.month, period.year));
  }
  useEffect(() => {
    reload().catch((err: unknown) => onError(parseApiError(err).message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [period]);

  async function add() {
    onError(null);
    try {
      await addAdjustment({ employee_id: employeeId, month: period.month, year: period.year, kind, category, label: label.trim(), amount: amount.trim(), taxable: kind === "earning" && taxable });
      setLabel("");
      setAmount("");
      await reload();
    } catch (err: unknown) {
      onError(parseApiError(err).message);
    }
  }

  async function remove(id: string) {
    onError(null);
    try {
      await removeAdjustment(id);
      await reload();
    } catch (err: unknown) {
      onError(parseApiError(err).message);
    }
  }

  const columns: DataTableColumn<PayrollAdjustment>[] = [
    { key: "employee", header: "Employee", render: (r) => names[r.employee_id] ?? "Employee" },
    { key: "line", header: "Line", render: (r) => r.label },
    { key: "amount", header: "Amount", align: "right", render: (r) => `${r.kind === "deduction" ? "−" : ""}${r.amount}` },
    { key: "status", header: "Status", render: (r) => (r.status === "included" ? "In a run" : "Waiting for the run") },
    {
      key: "actions",
      header: "",
      align: "right",
      render: (r) =>
        canAdjust && r.status === "pending" && !r.days ? (
          <button type="button" aria-label={`Remove ${r.label}`} className="text-slate-600 hover:underline" onClick={() => remove(r.id)}>
            Remove
          </button>
        ) : null,
    },
  ];
  const list = useListView({ entity: "payroll_adjustments", columns, rows: rows ?? undefined, rowKey: (r: PayrollAdjustment) => r.id });

  return (
    <section aria-labelledby="oo-title">
      <h2 id="oo-title" className="text-base font-semibold text-slate-900">One-off pay for {period.month}/{period.year}</h2>
      <p className="text-sm text-slate-500 mb-3">Taken into the month's next payroll run. Earnings are not part of PF, ESI or professional-tax wages.</p>
      {rows && rows.length > 0 && (
        <div className="mb-6">
          <ListHeader list={list} />
          <DataTable<PayrollAdjustment>
            columns={list.columns}
            rows={list.rows}
            rowKey={(r) => r.id}
            layout={list.layout}
            onResize={list.setWidth}
          />
        </div>
      )}
      {canAdjust && (
      <>
      <div className="grid grid-cols-2 gap-3 max-w-2xl text-sm">
        <EmployeeSelect employees={employees} value={employeeId} onChange={setEmployeeId} />
        <label>
          Type
          <select className="block w-full border border-slate-300 rounded-md px-2 py-1" value={category} onChange={(e) => setCategory(e.target.value as AdjustmentInput["category"])}>
            {Object.entries(CATEGORY).map(([k, v]) => (<option key={k} value={k}>{v}</option>))}
          </select>
        </label>
        <label>
          Description
          <input className="block w-full border border-slate-300 rounded-md px-2 py-1" value={label} maxLength={100} onChange={(e) => setLabel(e.target.value)} />
        </label>
        <label>
          Amount
          <input inputMode="decimal" className="block w-full border border-slate-300 rounded-md px-2 py-1" value={amount} onChange={(e) => setAmount(e.target.value)} />
        </label>
        {kind === "earning" && (
          <label className="flex items-center gap-2 col-span-2">
            <input type="checkbox" checked={taxable} onChange={(e) => setTaxable(e.target.checked)} />
            Taxable
          </label>
        )}
      </div>
      <button type="button" disabled={!employeeId || !label.trim() || !amount.trim()} onClick={add} className="mt-3 px-4 py-2 bg-indigo-600 text-white text-sm rounded-md disabled:opacity-50">
        Add line
      </button>
      </>
      )}
    </section>
  );
}

function HoldsTab({ period, employees, names, onError }: { period: Period; employees: Employee[]; names: Record<string, string>; onError: ErrorFn }) {
  const [rows, setRows] = useState<SalaryHold[] | null>(null);
  const [employeeId, setEmployeeId] = useState("");
  const [reason, setReason] = useState("");
  const canHold = useCan("payroll.holds", "operate", "company");

  async function reload() {
    setRows(await listHolds(period.month, period.year));
  }
  useEffect(() => {
    reload().catch((err: unknown) => onError(parseApiError(err).message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [period]);

  async function act(fn: () => Promise<unknown>) {
    onError(null);
    try {
      await fn();
      await reload();
    } catch (err: unknown) {
      onError(parseApiError(err).message);
    }
  }

  const columns: DataTableColumn<SalaryHold>[] = [
    { key: "employee", header: "Employee", render: (h) => names[h.employee_id] ?? "Employee" },
    { key: "reason", header: "Reason", render: (h) => h.reason },
    { key: "status", header: "Status", render: (h) => (h.released_at ? "Released" : "Held") },
    {
      key: "actions",
      header: "",
      align: "right",
      render: (h) =>
        canHold && !h.released_at ? (
          <button type="button" aria-label={`Release ${names[h.employee_id] ?? "hold"}`} className="text-indigo-700 hover:underline" onClick={() => act(() => releaseHold(h.id))}>
            Release
          </button>
        ) : null,
    },
  ];
  const list = useListView({ entity: "payroll_holds", columns, rows: rows ?? undefined, rowKey: (h: SalaryHold) => h.id });

  return (
    <section aria-labelledby="hd-title">
      <h2 id="hd-title" className="text-base font-semibold text-slate-900">Salary holds for {period.month}/{period.year}</h2>
      <p className="text-sm text-slate-500 mb-3">A held salary is calculated but left out of the payment file until released.</p>
      {rows && rows.length > 0 && (
        <div className="mb-6">
          <ListHeader list={list} />
          <DataTable<SalaryHold>
            columns={list.columns}
            rows={list.rows}
            rowKey={(h) => h.id}
            layout={list.layout}
            onResize={list.setWidth}
          />
        </div>
      )}
      {canHold && (
      <div className="flex gap-3 items-end text-sm">
        <EmployeeSelect employees={employees} value={employeeId} onChange={setEmployeeId} />
        <label className="flex-1">
          Reason
          <input className="block w-full border border-slate-300 rounded-md px-2 py-1" value={reason} maxLength={300} onChange={(e) => setReason(e.target.value)} />
        </label>
        <button
          type="button"
          disabled={!employeeId || !reason.trim()}
          onClick={() => act(async () => { await holdSalary({ employee_id: employeeId, month: period.month, year: period.year, reason: reason.trim() }); setReason(""); })}
          className="px-4 py-2 bg-indigo-600 text-white rounded-md disabled:opacity-50"
        >
          Hold salary
        </button>
      </div>
      )}
    </section>
  );
}

type Tri = "" | "on" | "off";
const fromTri = (v: Tri): boolean | null => (v === "" ? null : v === "on");

function OverridesTab({ employees, names, onError }: { employees: Employee[]; names: Record<string, string>; onError: ErrorFn }) {
  const [rows, setRows] = useState<StatutoryOverride[] | null>(null);
  const [employeeId, setEmployeeId] = useState("");
  const [pf, setPf] = useState<Tri>("");
  const [esi, setEsi] = useState<Tri>("");
  const [pt, setPt] = useState<Tri>("");
  const [regime, setRegime] = useState<"" | "old" | "new">("");
  const [note, setNote] = useState("");
  const canOverride = useCan("payroll.statutory_overrides", "operate", "company");

  async function reload() {
    setRows(await listStatutoryOverrides());
  }
  useEffect(() => {
    reload().catch((err: unknown) => onError(parseApiError(err).message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function act(fn: () => Promise<unknown>) {
    onError(null);
    try {
      await fn();
      await reload();
    } catch (err: unknown) {
      onError(parseApiError(err).message);
    }
  }

  const triSelect = (label: string, value: Tri, set: (v: Tri) => void) => (
    <label>
      {label}
      <select className="block w-full border border-slate-300 rounded-md px-2 py-1" value={value} onChange={(e) => set(e.target.value as Tri)}>
        <option value="">As the company</option>
        <option value="on">On</option>
        <option value="off">Off</option>
      </select>
    </label>
  );
  const show = (v: boolean | null) => (v === null ? "Company" : v ? "On" : "Off");

  return (
    <section aria-labelledby="ov-title">
      <h2 id="ov-title" className="text-base font-semibold text-slate-900">Statutory overrides</h2>
      <p className="text-sm text-slate-500 mb-3">Where one employee differs from the company. Applies to runs made from now on.</p>
      {rows && rows.length > 0 && (
        <table className="w-full text-left text-sm border-t border-slate-200 mb-6">
          <thead className="text-slate-500">
            <tr>
              <th className="py-2 pr-4 font-medium">Employee</th>
              <th className="py-2 pr-4 font-medium">PF</th>
              <th className="py-2 pr-4 font-medium">ESI</th>
              <th className="py-2 pr-4 font-medium">Professional tax</th>
              <th className="py-2 pr-4 font-medium">Tax regime</th>
              <th className="py-2" />
            </tr>
          </thead>
          <tbody>
            {rows.map((o) => (
              <tr key={o.employee_id} className="border-t border-slate-200">
                <td className="py-2 pr-4">{names[o.employee_id] ?? "Employee"}</td>
                <td className="py-2 pr-4">{show(o.pf_enabled)}</td>
                <td className="py-2 pr-4">{show(o.esi_enabled)}</td>
                <td className="py-2 pr-4">{show(o.pt_enabled)}</td>
                <td className="py-2 pr-4">{o.tax_regime ?? "Company"}</td>
                <td className="py-2 text-right">
                  {canOverride && (
                    <button type="button" aria-label={`Clear ${names[o.employee_id] ?? "override"}`} className="text-slate-600 hover:underline" onClick={() => act(() => clearStatutoryOverride(o.employee_id))}>
                      Clear
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {canOverride && (
      <>
      <div className="grid grid-cols-3 gap-3 max-w-3xl text-sm">
        <EmployeeSelect employees={employees} value={employeeId} onChange={setEmployeeId} />
        {triSelect("PF", pf, setPf)}
        {triSelect("ESI", esi, setEsi)}
        {triSelect("Professional tax", pt, setPt)}
        <label>
          Tax regime
          <select className="block w-full border border-slate-300 rounded-md px-2 py-1" value={regime} onChange={(e) => setRegime(e.target.value as "" | "old" | "new")}>
            <option value="">As the company</option>
            <option value="new">New</option>
            <option value="old">Old</option>
          </select>
        </label>
        <label>
          Note
          <input className="block w-full border border-slate-300 rounded-md px-2 py-1" value={note} maxLength={300} onChange={(e) => setNote(e.target.value)} />
        </label>
      </div>
      <button
        type="button"
        disabled={!employeeId}
        onClick={() =>
          act(() =>
            setStatutoryOverride(employeeId, {
              pf_enabled: fromTri(pf),
              esi_enabled: fromTri(esi),
              pt_enabled: fromTri(pt),
              tax_regime: regime || null,
              note: note.trim() || null,
            }),
          )
        }
        className="mt-3 px-4 py-2 bg-indigo-600 text-white text-sm rounded-md disabled:opacity-50"
      >
        Save override
      </button>
      </>
      )}
    </section>
  );
}

