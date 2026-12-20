import { useEffect, useState } from "react";
import { Button, Card, DataTable, Signed } from "../../../shared/ui";
import { parseApiError } from "../../../shared/api/errors";
import { useMoney } from "../../../shared/hooks/useMoney";
import {
  fetchMyPayExplained,
  fetchMyRecoveries,
  fetchMySalaryStructure,
  fetchUnreleasedMonths,
  type MyPayExplained,
  type MyRecovery,
  type MySalaryStructure,
  type UnreleasedMonth,
} from "../api/myPay";

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const monthName = (year: number, month: number) => `${MONTHS[month - 1]} ${year}`;

/**
 * Package 9 Part F (L35-L44): the employee's own pay. Shows only what the server returns for
 * the signed-in employee; never a company figure or another person. Read-only (F6).
 */
export function MyPayPanel({ payslipId }: { payslipId: string | null }) {
  const { money } = useMoney();
  const [unreleased, setUnreleased] = useState<UnreleasedMonth[]>([]);
  const [explained, setExplained] = useState<MyPayExplained | null>(null);
  const [explainError, setExplainError] = useState<string | null>(null);
  const [structure, setStructure] = useState<MySalaryStructure | null>(null);
  const [structureError, setStructureError] = useState<string | null>(null);
  const [showStructure, setShowStructure] = useState(false);
  const [recoveries, setRecoveries] = useState<MyRecovery[]>([]);

  useEffect(() => {
    fetchUnreleasedMonths().then(setUnreleased, () => setUnreleased([]));
    fetchMyRecoveries().then(setRecoveries, () => setRecoveries([]));
  }, []);

  useEffect(() => {
    if (!payslipId) {
      setExplained(null);
      return;
    }
    let live = true;
    fetchMyPayExplained(payslipId).then(
      (e) => live && (setExplained(e), setExplainError(null)),
      (err) => live && setExplainError(parseApiError(err).message),
    );
    return () => {
      live = false;
    };
  }, [payslipId]);

  const openStructure = async () => {
    setShowStructure((s) => !s);
    if (structure || structureError) return;
    try {
      setStructure(await fetchMySalaryStructure());
    } catch (err) {
      setStructureError(parseApiError(err).message);
    }
  };

  return (
    <div className="no-print flex flex-col gap-4">
      {unreleased.map((m) => (
        <p
          key={`${m.year}-${m.month}`}
          role="status"
          className="m-0 rounded-control bg-warning-bg px-3 py-2 text-body text-warning"
        >
          Your payslip for {monthName(m.year, m.month)} is not yet released. It will appear here
          once payroll releases it.
        </p>
      ))}

      {explainError && (
        <p role="alert" className="m-0 text-body text-danger">
          {explainError}
        </p>
      )}
      {explained && (
        <Card
          title={`My pay, explained — ${monthName(explained.year, explained.month)}`}
          description="What you earned, what was taken off, and why this month differs from the last."
        >
          <dl className="m-0 grid grid-cols-2 gap-3 md:grid-cols-4">
            {(
              [
                ["Gross", money(explained.gross)],
                ["Deductions", money(explained.total_deductions)],
                ["Net pay", money(explained.net)],
                [
                  "Change from last month",
                  explained.net_change === null ? "—" : money(explained.net_change),
                ],
              ] as const
            ).map(([label, value]) => (
              <div key={label} className="rounded-card bg-surface-subtle p-3">
                <dt className="text-caption text-text-muted">{label}</dt>
                <dd className="m-0 text-body font-semibold text-text-primary tabular-nums">{value}</dd>
              </div>
            ))}
          </dl>
          <ul aria-label="Why it changed" className="m-0 flex list-disc flex-col gap-1 pl-5 text-body text-text-primary">
            {explained.reasons.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
          <DataTable
            columns={[
              { key: "name", header: "Item", render: (r) => r.name },
              { key: "kind", header: "Type", render: (r) => r.kind },
              {
                key: "prev",
                header: explained.previous_month
                  ? monthName(explained.previous_year ?? explained.year, explained.previous_month)
                  : "Last month",
                align: "right",
                render: (r) => money(r.previous_amount),
              },
              { key: "cur", header: "This month", align: "right", render: (r) => money(r.current_amount) },
              { key: "chg", header: "Change", align: "right", render: (r) => <Signed value={r.change} format={money} /> },
            ]}
            rows={explained.lines}
            rowKey={(r) => `${r.kind}-${r.name}`}
            emptyTitle="No pay lines"
          />
        </Card>
      )}

      <Card
        title="My salary structure"
        description="Your annual package, component by component. Read-only."
        actions={
          <Button variant="secondary" size="sm" onClick={() => void openStructure()}>
            {showStructure ? "Hide" : "Show my salary structure"}
          </Button>
        }
      >
        {showStructure &&
          (structureError ? (
            <p role="alert" className="m-0 text-body text-danger">
              {structureError}
            </p>
          ) : structure ? (
            <div className="flex flex-col gap-3">
              <p className="m-0 text-body text-text-primary">
                {structure.structure_name} · Annual package{" "}
                <strong className="tabular-nums">{money(structure.annual_ctc)}</strong> · from{" "}
                {structure.effective_from}
              </p>
              <DataTable
                columns={[
                  { key: "name", header: "Component", render: (r) => r.name },
                  {
                    key: "annual",
                    header: "Per year",
                    align: "right",
                    render: (r) => (r.annual_amount === null ? "Worked out monthly" : money(r.annual_amount)),
                  },
                  {
                    key: "month",
                    header: "Per month",
                    align: "right",
                    render: (r) => (r.monthly_amount === null ? "—" : money(r.monthly_amount)),
                  },
                  { key: "note", header: "What it is", render: (r) => r.note },
                ]}
                rows={structure.lines}
                rowKey={(r) => r.code}
                emptyTitle="No components"
              />
            </div>
          ) : (
            <p className="m-0 text-caption text-text-muted">Loading…</p>
          ))}
      </Card>

      {recoveries.length > 0 && (
        <Card title="My loans and advances" description="What is being recovered from your pay, and from which payslip.">
          {recoveries.map((rec, n) => (
            <section key={n} aria-label={`Recovery ${rec.kind}`} className="flex flex-col gap-2">
              <dl className="m-0 grid grid-cols-2 gap-3 md:grid-cols-4">
                {(
                  [
                    ["Total", money(rec.total_amount)],
                    ["Instalment", money(rec.instalment_amount)],
                    ["Recovered so far", money(rec.recovered_to_date)],
                    ["Outstanding", money(rec.outstanding)],
                  ] as const
                ).map(([label, value]) => (
                  <div key={label} className="rounded-card bg-surface-subtle p-3">
                    <dt className="text-caption text-text-muted">{label}</dt>
                    <dd className="m-0 text-body font-semibold tabular-nums">{value}</dd>
                  </div>
                ))}
              </dl>
              <DataTable
                columns={[
                  { key: "m", header: "Payslip", render: (r) => monthName(r.year, r.month) },
                  { key: "a", header: "Taken", align: "right", render: (r) => money(r.amount) },
                  {
                    key: "f",
                    header: "Note",
                    render: (r) =>
                      r.reduced_by_net_pay_floor
                        ? "Less was taken so your take-home pay stayed above the minimum."
                        : "",
                  },
                ]}
                rows={rec.instalments}
                rowKey={(r) => `${r.year}-${r.month}`}
                emptyTitle="Nothing taken yet"
              />
            </section>
          ))}
        </Card>
      )}
    </div>
  );
}

export default MyPayPanel;
