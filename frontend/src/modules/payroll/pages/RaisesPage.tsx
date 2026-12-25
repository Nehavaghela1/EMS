import { useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { parseApiError } from "../../../shared/api/errors";
import { useAuth } from "../../../app/auth-context";
import { listEmployees, type Employee } from "../../hr/api";
import { cancelRaise, listRaises, proposeRaise, type RaiseProposal, type RaiseStatus } from "../api";
import { canGrant } from "../../../app/useCan";
import { useMoney } from "../../../shared/hooks/useMoney";
import { DataTable, type DataTableColumn } from "../../../shared/ui";
import { ListHeader } from "../../../shared/components/ListHeader";
import { useListView } from "../../../shared/components/useListView";

/**
 * Raises (phase 9, package 9.2). Propose a raise in percent or as a new CTC; it goes to
 * the approvers in the approval inbox and, once approved, becomes the employee's new
 * salary from the start date. Opened from an appraisal summary, the employee and the
 * appraisal are filled in and the appraisal's recommended percent is used.
 */

const STATUS_LABEL: Record<RaiseStatus, string> = {
  pending: "Waiting for approval",
  approved: "Approved",
  rejected: "Rejected",
  cancelled: "Cancelled",
};

export function RaisesPage() {
  const { user } = useAuth();
  const { money: fmtMoney, mark } = useMoney();
  const money = (value: string | null): string => (value === null ? "—" : fmtMoney(value));
  const [params] = useSearchParams();
  const isHr = canGrant(user, "payroll.salary", "operate", "company");
  const [rows, setRows] = useState<RaiseProposal[] | null>(null);
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [employeeId, setEmployeeId] = useState(params.get("employee") ?? "");
  const summaryId = params.get("summary") ?? "";
  const [mode, setMode] = useState<"percent" | "ctc">("percent");
  const [amount, setAmount] = useState("");
  const [start, setStart] = useState("");
  const [reason, setReason] = useState(summaryId ? "Annual appraisal" : "");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function reload() {
    try {
      setRows(await listRaises());
    } catch (err) {
      setError(parseApiError(err).message);
    }
  }

  useEffect(() => {
    void reload();
    listEmployees({ page: 1, limit: 100 })
      .then((page) => setEmployees(page.items))
      .catch(() => setEmployees([]));
  }, []);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setNotice(null);
    const value = amount.trim();
    try {
      await proposeRaise({
        employee_id: employeeId,
        effective_from: start,
        reason: reason.trim(),
        ...(summaryId ? { summary_id: summaryId } : {}),
        ...(value ? (mode === "percent" ? { increment_percent: value } : { proposed_ctc: value }) : {}),
      });
      setNotice("Raise proposed. It is waiting for approval.");
      setAmount("");
      await reload();
    } catch (err) {
      setError(parseApiError(err).message);
    }
  }

  async function cancel(id: string) {
    setError(null);
    try {
      await cancelRaise(id);
      await reload();
    } catch (err) {
      setError(parseApiError(err).message);
    }
  }

  const columns: DataTableColumn<RaiseProposal>[] = [
    {
      key: "employee",
      header: "Employee",
      render: (r) => (
        <>
          {r.employee_name} <span className="text-sm">{r.employee_code}</span>
        </>
      ),
    },
    { key: "raise", header: "Raise", align: "right", render: (r) => `${r.increment_percent}%` },
    ...(isHr
      ? ([
          { key: "current_ctc", header: "Current CTC", align: "right", render: (r) => money(r.current_ctc) },
          { key: "new_ctc", header: "New CTC", align: "right", render: (r) => money(r.proposed_ctc) },
        ] satisfies DataTableColumn<RaiseProposal>[])
      : []),
    { key: "starts_on", header: "Starts on", render: (r) => new Date(r.effective_from).toLocaleDateString() },
    { key: "status", header: "Status", render: (r) => STATUS_LABEL[r.status] },
    {
      key: "actions",
      header: "",
      render: (r) =>
        r.status === "pending" && (isHr || r.proposed_by === user?.id) ? (
          <button
            type="button"
            className="btn btn-link"
            aria-label={`Cancel the raise for ${r.employee_name}`}
            onClick={() => void cancel(r.id)}
          >
            Cancel
          </button>
        ) : null,
    },
  ];
  const list = useListView({ entity: "raises", columns, rows: rows ?? undefined, rowKey: (r: RaiseProposal) => r.id });

  return (
    <div className="stack">
      {error && (
        <div role="alert" className="alert alert-error">
          {error}
        </div>
      )}
      {notice && (
        <div role="status" className="alert alert-success">
          {notice}
        </div>
      )}

      <form className="card stack" onSubmit={submit}>
        <h2>Propose a raise</h2>
        {summaryId && <p className="text-sm">From an appraisal: leave the amount empty to use its recommended percent.</p>}
        <div className="row" style={{ gap: 12, flexWrap: "wrap", alignItems: "flex-end" }}>
          <div className="field">
            <label htmlFor="raise_employee">Employee</label>
            <select id="raise_employee" value={employeeId} onChange={(e) => setEmployeeId(e.target.value)} required>
              <option value="">Select</option>
              {employees.map((emp) => (
                <option key={emp.id} value={emp.id}>
                  {emp.first_name} {emp.last_name ?? ""} ({emp.employee_code})
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="raise_mode">Raise as</label>
            <select id="raise_mode" value={mode} onChange={(e) => setMode(e.target.value as "percent" | "ctc")}>
              <option value="percent">Percent</option>
              {isHr && <option value="ctc">New yearly CTC</option>}
            </select>
          </div>
          <div className="field">
            <label htmlFor="raise_amount">{mode === "percent" ? "Percent" : `New CTC (${mark})`}</label>
            <input
              id="raise_amount"
              inputMode="decimal"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
              required={!summaryId}
            />
          </div>
          <div className="field">
            <label htmlFor="raise_start">Starts on</label>
            <input id="raise_start" type="date" value={start} onChange={(e) => setStart(e.target.value)} required />
          </div>
          <div className="field" style={{ minWidth: 240 }}>
            <label htmlFor="raise_reason">Reason</label>
            <input id="raise_reason" maxLength={240} value={reason} onChange={(e) => setReason(e.target.value)} required />
          </div>
          <button className="btn btn-primary" type="submit">
            Propose
          </button>
        </div>
      </form>

      {rows && rows.length === 0 && <p>No raises yet.</p>}
      {rows && rows.length > 0 && (
        <section className="card" aria-label="Raises">
          <ListHeader list={list} />
          <DataTable<RaiseProposal>
            columns={list.columns}
            rows={list.rows}
            rowKey={(r) => r.id}
            layout={list.layout}
            onResize={list.setWidth}
          />
        </section>
      )}
    </div>
  );
}
