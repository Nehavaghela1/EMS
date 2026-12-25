import { useEffect, useState } from "react";
import { Card, DataTable, EmptyState, type DataTableColumn } from "../../../shared/ui";
import { ListHeader } from "../../../shared/components/ListHeader";
import { useListView } from "../../../shared/components/useListView";
import { useMoney } from "../../../shared/hooks/useMoney";
import { getPayrollRunPayments, type PayrollPaymentRecord } from "../api";

function statusClass(status: string): string {
  const s = status.toLowerCase();
  if (s === "paid") return "bg-success-bg text-success";
  if (s === "failed") return "bg-danger-bg text-danger";
  return "bg-warning-bg text-warning";
}

/**
 * The run's per-employee payment lines, read-only (GET /payroll/runs/{id}/payments):
 * amount, status, bank reference and payment date. Moved here from the old single-screen
 * pay run's "Payment Records" tab. Every amount is the server's.
 */
export function RunPaymentRecords({ runId }: { runId: string }) {
  const { money, mark } = useMoney();
  const [rows, setRows] = useState<PayrollPaymentRecord[] | null>(null);

  useEffect(() => {
    let alive = true;
    setRows(null);
    getPayrollRunPayments(runId)
      // Payment lines may not be recorded yet: an error shows as no records, as before.
      .then((r) => alive && setRows(r), () => alive && setRows([]))
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [runId]);

  const columns: DataTableColumn<PayrollPaymentRecord>[] = [
    {
      key: "emp",
      header: "Employee",
      render: (r) => (
        <div>
          <div className="font-semibold text-text-primary">{r.employee_name}</div>
          <div className="text-caption text-text-muted">{r.employee_code}</div>
        </div>
      ),
    },
    { key: "amount", header: `Net Amount (${mark})`, align: "right", render: (r) => money(r.amount) },
    {
      key: "status",
      header: "Payment Status",
      render: (r) => <span className={`rounded px-2 py-0.5 text-caption font-semibold capitalize ${statusClass(r.status)}`}>{r.status}</span>,
    },
    { key: "ref", header: "Bank Reference", render: (r) => r.bank_reference || "—" },
    { key: "paid", header: "Payment Date", render: (r) => r.paid_on || "—" },
  ];
  const list = useListView({ entity: "payment_records", columns, rows: rows ?? undefined, rowKey: (r: PayrollPaymentRecord) => r.id });

  return (
    <Card title={`Payment records (${rows?.length ?? 0})`} description="Itemized payment rows for this payroll run (read-only).">
      {rows === null ? (
        <p className="m-0 text-body text-text-secondary">Loading payment records…</p>
      ) : rows.length === 0 ? (
        <EmptyState
          title="No payment records found"
          description="Payment records are generated and populated once payment lines are recorded or processed for this run."
        />
      ) : (
        <>
          <ListHeader list={list} />
          <DataTable<PayrollPaymentRecord>
            columns={list.columns}
            rows={list.rows}
            rowKey={(r) => r.id}
            layout={list.layout}
            onResize={list.setWidth}
          />
        </>
      )}
    </Card>
  );
}
