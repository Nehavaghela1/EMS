import { useCallback, useEffect, useState } from "react";
import { Button, Card, DataTable, Drawer, EmptyState, FormRow, RadioGroup, type DataTableColumn } from "../../../shared/ui";
import { ListHeader } from "../../../shared/components/ListHeader";
import { useListView } from "../../../shared/components/useListView";
import { ConfirmDialog } from "../../../shared/components/ConfirmDialog";
import { useToast } from "../../../app/toast-context";
import { parseApiError } from "../../../shared/api/errors";
import { useMoney } from "../../../shared/hooks/useMoney";
import { getStatutoryConfig, type StatutoryConfig } from "../api";
import { PayoutAccountCard } from "./PayoutAccountCard";
import {
  createPaymentBatch,
  deletePaymentBatch,
  downloadBatchStatement,
  fetchPaymentBatch,
  fetchPendingPayments,
  listPaymentBatches,
  markPaymentBatchPaid,
  updatePaymentBatch,
  type PaymentBatch,
  type PaymentBatchDetail,
  type PaymentBatchEmployee,
  type PendingPayments,
} from "../api/paymentBatches";

type Mode = "all" | "batches";

const MODES = [
  {
    value: "all",
    label: "Pay all pending Salaries at once",
    description:
      "For sufficient funds · one bank transfer statement per bank",
  },
  {
    value: "batches",
    label: "Pay pending Salaries in Batches",
    description:
      "For limited funds, pay some now · a separate statement per batch",
  },
];

/**
 * Package 9 Part B (P50-P52): Employee Payables for a finalized run. Every amount is the
 * server's (Rule 13). The company account shows as bank and last four digits only.
 * Mark as Paid is final: it closes the run's unlock window under `until_paid`.
 */
export function ManagePayments({
  runId,
  periodLabel,
  canOperate,
}: {
  runId: string;
  periodLabel: string;
  canOperate: boolean;
}) {
  const { notify } = useToast();
  const { money } = useMoney();
  const [pending, setPending] = useState<PendingPayments | null>(null);
  const [batches, setBatches] = useState<PaymentBatch[]>([]);
  const [selected, setSelected] = useState<PaymentBatchDetail | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [mode, setMode] = useState<Mode>("all");
  const [drawer, setDrawer] = useState<"closed" | "details" | "people">("closed");
  const [editing, setEditing] = useState<PaymentBatch | null>(null);
  const [form, setForm] = useState({ name: "", description: "" });
  const [nameError, setNameError] = useState<string | null>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const [config, setConfig] = useState<StatutoryConfig | null>(null);
  const [tab, setTab] = useState<"instructions" | "employees">("instructions");
  const [confirm, setConfirm] = useState<"paid" | "delete" | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(
    async (keep?: string) => {
      try {
        const [p, list] = await Promise.all([fetchPendingPayments(runId), listPaymentBatches(runId)]);
        setPending(p);
        setBatches(list);
        setLoadError(null);
        const show = keep ?? list[0]?.id;
        setSelected(show ? await fetchPaymentBatch(runId, show) : null);
      } catch (err) {
        setLoadError(parseApiError(err).message);
      } finally {
        setLoading(false);
      }
    },
    [runId],
  );

  useEffect(() => {
    void load();
  }, [load]);

  async function openCreate() {
    setEditing(null);
    setForm({ name: "", description: "" });
    setNameError(null);
    setPicked([]);
    try {
      setConfig(await getStatutoryConfig());
    } catch (err) {
      notify(parseApiError(err).message, "error");
    }
    setDrawer("details");
  }

  function openEdit(batch: PaymentBatch) {
    setEditing(batch);
    setForm({ name: batch.name, description: batch.description ?? "" });
    setNameError(null);
    setDrawer("details");
  }

  async function next() {
    if (!form.name.trim()) {
      setNameError("Give the batch a name.");
      return;
    }
    if (editing) {
      await run(async () => {
        await updatePaymentBatch(runId, editing.id, {
          name: form.name.trim(),
          description: form.description.trim() || null,
        });
        setDrawer("closed");
        await load(editing.id);
        notify("Batch updated.", "success");
      });
      return;
    }
    if (mode === "batches") {
      setDrawer("people");
      return;
    }
    await create();
  }

  async function create() {
    await run(async () => {
      const made = await createPaymentBatch(runId, {
        name: form.name.trim(),
        description: form.description.trim() || null,
        ...(mode === "batches" ? { employee_ids: picked } : {}),
      });
      setDrawer("closed");
      await load(made.id);
      notify("Payment batch created.", "success");
    });
  }

  async function run(action: () => Promise<void>) {
    setBusy(true);
    try {
      await action();
    } catch (err) {
      notify(parseApiError(err).message, "error");
    } finally {
      setBusy(false);
    }
  }

  async function confirmed() {
    const target = selected;
    const what = confirm;
    setConfirm(null);
    if (!target) return;
    if (what === "paid") {
      await run(async () => {
        await markPaymentBatchPaid(runId, target.id);
        await load(target.id);
        notify("Batch marked paid. This pay period can no longer be unlocked.", "success");
      });
    } else if (what === "delete") {
      await run(async () => {
        await deletePaymentBatch(runId, target.id);
        await load();
        notify("Batch deleted; its salaries are pending again.", "success");
      });
    }
  }

  async function download(format: "xlsx" | "pdf") {
    if (!selected) return;
    await run(() => downloadBatchStatement(runId, selected.id, format));
  }

  // The batch's employees: the shared list view (package 20).
  const employeeColumns: DataTableColumn<PaymentBatchEmployee>[] = [
    { key: "code", header: "Employee Number", render: (r) => r.employee_code },
    { key: "name", header: "Name", render: (r) => r.name },
    { key: "bank", header: "Bank", render: (r) => r.bank_name ?? "—" },
    { key: "acct", header: "Account", render: (r) => (r.account_last4 ? `XXXX${r.account_last4}` : "—") },
    { key: "amount", header: "Amount", align: "right", render: (r) => money(r.amount) },
  ];
  const list = useListView({
    entity: "payments",
    columns: employeeColumns,
    rows: selected?.employees,
    rowKey: (r: PaymentBatchEmployee) => r.employee_id,
  });

  if (loading) {
    return (
      <Card title={`Employee Payables — ${periodLabel}`}>
        <p className="m-0 text-body text-text-muted">Loading payments…</p>
      </Card>
    );
  }
  if (loadError) {
    return (
      <Card title={`Employee Payables — ${periodLabel}`}>
        <p role="alert" className="m-0 text-body text-danger">
          {loadError}
        </p>
      </Card>
    );
  }

  const account = config?.payout_account_number
    ? `${config.payout_bank_name ?? ""} · ${config.payout_account_number}`
    : null;

  return (
    <section aria-label="Manage payments" className="flex flex-col gap-4">
      <PayoutAccountCard />
      <Card title={`Employee Payables — ${periodLabel}`}>
        <div className="flex flex-wrap items-baseline gap-6">
          <div>
            <p className="m-0 text-caption text-text-muted">Salaries to be batched</p>
            <p className="m-0 text-section font-semibold text-text-primary" data-testid="pending-amount">
              {money(pending?.amount ?? "0")}
            </p>
            <p className="m-0 text-caption text-text-muted">
              {pending?.employees ?? 0} {pending?.employees === 1 ? "employee" : "employees"}
            </p>
          </div>
        </div>
        {canOperate && (pending?.employees ?? 0) > 0 && (
          <div className="mt-4 flex flex-col gap-3">
            <p className="m-0 text-body text-text-primary">
              How do you want to pay pending Salaries to employees?
            </p>
            <RadioGroup
              name="pay-mode"
              direction="row"
              options={MODES}
              value={mode}
              onChange={(v) => setMode(v as Mode)}
            />
            <div>
              <Button onClick={() => void openCreate()}>Create Payment Batch</Button>
            </div>
          </div>
        )}
      </Card>

      <div className="grid gap-4 lg:grid-cols-[16rem_1fr]">
        <Card title="Batches">
          {batches.length === 0 ? (
            <EmptyState
              title="No payment batches yet"
              description="A batch appears here once you create one; each has its own statement."
            />
          ) : (
            <ul aria-label="Payment batches" className="m-0 flex max-h-96 list-none flex-col gap-1 overflow-y-auto p-0">
              {batches.map((b) => (
                <li key={b.id}>
                  <button
                    type="button"
                    aria-current={selected?.id === b.id ? "true" : undefined}
                    onClick={() => void load(b.id)}
                    className={`flex w-full items-center justify-between gap-2 rounded-control px-3 py-2 text-left ${
                      selected?.id === b.id ? "bg-accent-bg" : "hover:bg-surface-subtle"
                    }`}
                  >
                    <span className="min-w-0">
                      <span className="block truncate text-body text-text-primary">{b.name}</span>
                      <span className="block text-caption text-text-muted">
                        {b.employee_count} {b.employee_count === 1 ? "employee" : "employees"}
                      </span>
                    </span>
                    <span
                      className={`shrink-0 rounded-full px-2 py-0.5 text-caption font-semibold ${
                        b.status === "paid" ? "bg-success-bg text-success" : "bg-warning-bg text-warning"
                      }`}
                    >
                      {b.status === "paid" ? "PAID" : "NOT PAID"}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Card>

        {selected ? (
          <Card
            title={selected.name}
            description={selected.description ?? undefined}
            actions={
              <div className="flex flex-wrap gap-2">
                <Button variant="secondary" size="sm" disabled={busy} onClick={() => void download("xlsx")}>
                  Download Excel
                </Button>
                <Button variant="secondary" size="sm" disabled={busy} onClick={() => void download("pdf")}>
                  Download PDF
                </Button>
                {canOperate && selected.status === "not_paid" && (
                  <>
                    <Button size="sm" disabled={busy} onClick={() => setConfirm("paid")}>
                      Mark as Paid
                    </Button>
                    <Button variant="ghost" size="sm" disabled={busy} onClick={() => openEdit(selected)}>
                      Edit
                    </Button>
                    <Button variant="danger" size="sm" disabled={busy} onClick={() => setConfirm("delete")}>
                      Delete
                    </Button>
                  </>
                )}
              </div>
            }
          >
            <dl className="m-0 grid grid-cols-2 gap-3 md:grid-cols-5">
              {[
                ["Total Amount", money(selected.total_amount)],
                ["Employees", String(selected.employee_count)],
                ["Account Number", selected.account_last4 ? `XXXX${selected.account_last4}` : "—"],
                ["Bank Name", selected.account_bank_name ?? "—"],
                ["IFSC", selected.account_ifsc ?? "—"],
              ].map(([k, v]) => (
                <div key={k}>
                  <dt className="text-caption text-text-muted">{k}</dt>
                  <dd className="m-0 text-body font-medium text-text-primary">{v}</dd>
                </div>
              ))}
            </dl>
            <div role="tablist" aria-label="Batch details" className="mt-4 flex gap-2 border-b border-border">
              {(
                [
                  ["instructions", "Payment Instructions"],
                  ["employees", "Employees"],
                ] as const
              ).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  role="tab"
                  aria-selected={tab === key}
                  onClick={() => setTab(key)}
                  className={`-mb-px border-b-2 px-3 py-2 text-label ${
                    tab === key ? "border-accent text-accent" : "border-transparent text-text-secondary"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
            <div className="mt-3">
              {tab === "instructions" ? (
                <DataTable
                  columns={[
                    { key: "bank", header: "Name", render: (r) => r.bank_name },
                    { key: "amount", header: "Amount", align: "right", render: (r) => money(r.amount) },
                    { key: "count", header: "Employees", align: "right", render: (r) => String(r.employees) },
                  ]}
                  rows={selected.instructions}
                  rowKey={(r) => r.bank_name}
                  emptyTitle="No payment instructions"
                />
              ) : (
                <>
                  <ListHeader list={list} />
                  <DataTable<PaymentBatchEmployee>
                    columns={list.columns}
                    rows={list.rows}
                    rowKey={(r) => r.employee_id}
                    emptyTitle="Nobody in this batch"
                    layout={list.layout}
                    onResize={list.setWidth}
                  />
                </>
              )}
            </div>
          </Card>
        ) : (
          <Card>
            <EmptyState title="Pick a batch" description="Its total, account and statements show here." />
          </Card>
        )}
      </div>

      <Drawer
        open={drawer === "details"}
        onClose={() => setDrawer("closed")}
        title={editing ? "Edit Payment Batch" : "Create Payment Batch"}
        footer={
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setDrawer("closed")}>
              Cancel
            </Button>
            <Button disabled={busy} onClick={() => void next()}>
              {editing ? "Save" : mode === "batches" ? "Next" : "Create"}
            </Button>
          </div>
        }
      >
        <div className="flex flex-col gap-4">
          <FormRow label="Batch Name" htmlFor="batch-name" required error={nameError ?? undefined}>
            <input
              id="batch-name"
              value={form.name}
              maxLength={100}
              onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
              className="w-full rounded-control border border-border bg-surface px-3 py-2 text-body"
            />
          </FormRow>
          <FormRow label="Description" htmlFor="batch-description">
            <textarea
              id="batch-description"
              value={form.description}
              maxLength={500}
              rows={3}
              onChange={(e) => setForm((f) => ({ ...f, description: e.target.value }))}
              className="w-full rounded-control border border-border bg-surface px-3 py-2 text-body"
            />
          </FormRow>
          {!editing && (
            <>
              <FormRow
                label="Account Number"
                htmlFor="batch-account"
                helpText="The company's payout account. Its number is never shown in full."
                error={account ? undefined : "Set up the company payout account in Payroll settings first."}
              >
                <select
                  id="batch-account"
                  disabled={!account}
                  value={account ? "payout" : ""}
                  onChange={() => undefined}
                  className="w-full rounded-control border border-border bg-surface px-3 py-2 text-body"
                >
                  {account ? <option value="payout">{account}</option> : <option value="">No account</option>}
                </select>
              </FormRow>
              <FormRow label="Bank Name" htmlFor="batch-bank">
                <input
                  id="batch-bank"
                  readOnly
                  value={config?.payout_bank_name ?? ""}
                  className="w-full rounded-control border border-border bg-surface-subtle px-3 py-2 text-body"
                />
              </FormRow>
              <FormRow label="IFSC / routing code" htmlFor="batch-ifsc">
                <input
                  id="batch-ifsc"
                  readOnly
                  value={config?.payout_ifsc_code ?? ""}
                  className="w-full rounded-control border border-border bg-surface-subtle px-3 py-2 text-body"
                />
              </FormRow>
            </>
          )}
        </div>
      </Drawer>

      <Drawer
        open={drawer === "people"}
        onClose={() => setDrawer("closed")}
        title="Choose who is paid in this batch"
        footer={
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setDrawer("details")}>
              Back
            </Button>
            <Button disabled={busy || picked.length === 0} onClick={() => void create()}>
              Create batch ({picked.length})
            </Button>
          </div>
        }
      >
        <ul aria-label="Pending salaries" className="m-0 flex list-none flex-col gap-1 p-0">
          {(pending?.lines ?? []).map((ln) => (
            <li key={ln.employee_id}>
              <label className="flex items-center gap-3 rounded-control px-2 py-1.5 hover:bg-surface-subtle">
                <input
                  type="checkbox"
                  checked={picked.includes(ln.employee_id)}
                  onChange={(e) =>
                    setPicked((cur) =>
                      e.target.checked ? [...cur, ln.employee_id] : cur.filter((x) => x !== ln.employee_id),
                    )
                  }
                />
                <span className="min-w-0 flex-1 truncate text-body">
                  {ln.name} <span className="text-caption text-text-muted">({ln.employee_code})</span>
                </span>
                <span className="text-body">{money(ln.amount)}</span>
              </label>
            </li>
          ))}
        </ul>
      </Drawer>

      <ConfirmDialog
        open={confirm === "paid"}
        title="Mark as Paid"
        message="Mark this batch paid? Its employees are recorded as paid, and this pay period can no longer be unlocked. This cannot be undone."
        confirmLabel="Mark as Paid"
        danger
        busy={busy}
        onConfirm={() => void confirmed()}
        onCancel={() => setConfirm(null)}
      />
      <ConfirmDialog
        open={confirm === "delete"}
        title="Delete batch"
        message="Delete this batch? Its salaries go back to pending."
        confirmLabel="Delete"
        danger
        busy={busy}
        onConfirm={() => void confirmed()}
        onCancel={() => setConfirm(null)}
      />
    </section>
  );
}

export default ManagePayments;
