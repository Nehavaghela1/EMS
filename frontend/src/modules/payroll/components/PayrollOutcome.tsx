import { useEffect, useState } from "react";
import { Button, Card, DataTable, Drawer, EmptyState } from "../../../shared/ui";
import { useToast } from "../../../app/toast-context";
import { parseApiError } from "../../../shared/api/errors";
import { useMoney } from "../../../shared/hooks/useMoney";
import {
  downloadPayRegister,
  fetchContributionSummary,
  fetchRunOutcome,
  type ContributionSummary,
  type RunOutcome,
} from "../api/runOutcome";

/**
 * Package 9 Part A (P49): what a finalized run produced. Every figure is the server's
 * (Rule 13). One block per statutory component the company has configured, never a fixed
 * list. "Manage Payments" and "Manage PaySlip" jump to their sections below.
 */
export function PayrollOutcome({
  runId,
  periodLabel,
  payslipsAnchor,
  paymentsAnchor,
}: {
  runId: string;
  periodLabel: string;
  /** Element id of the payslip section; the link is shown only when it is given. */
  payslipsAnchor?: string;
  paymentsAnchor: string;
}) {
  const { notify } = useToast();
  const { money } = useMoney();
  const [outcome, setOutcome] = useState<RunOutcome | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [summary, setSummary] = useState<ContributionSummary | null>(null);

  useEffect(() => {
    let live = true;
    fetchRunOutcome(runId)
      .then((o) => live && setOutcome(o))
      .catch((err) => live && setError(parseApiError(err).message));
    return () => {
      live = false;
    };
  }, [runId]);

  const jump = (id: string) => document.getElementById(id)?.scrollIntoView({ behavior: "smooth" });

  const openSummary = async (component: string) => {
    try {
      setSummary(await fetchContributionSummary(runId, component));
    } catch (err) {
      notify(parseApiError(err).message, "error");
    }
  };

  const register = async () => {
    try {
      await downloadPayRegister(runId);
    } catch (err) {
      notify(parseApiError(err).message, "error");
    }
  };

  if (error) {
    return (
      <Card title={`Payroll outcome — ${periodLabel}`}>
        <p role="alert" className="text-body text-danger m-0">
          {error}
        </p>
      </Card>
    );
  }
  if (!outcome) {
    return (
      <Card title={`Payroll outcome — ${periodLabel}`}>
        <p className="text-caption text-text-muted m-0">Loading the outcome…</p>
      </Card>
    );
  }

  const pay = outcome.payables;
  return (
    <Card
      title={`Payroll outcome — ${periodLabel}`}
      description="What this finalized run produced. Every figure comes from the run itself."
      actions={
        <>
          <Button variant="secondary" onClick={() => void register()}>
            View Pay Register
          </Button>
          {payslipsAnchor && (
            <Button variant="secondary" onClick={() => jump(payslipsAnchor)}>
              Manage PaySlip
            </Button>
          )}
        </>
      }
    >
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        <OutcomeBlock
          testId="outcome-payables"
          title="Employee Payables"
          figures={[
            ["Bank Transfer", money(pay.bank_transfer), `${pay.bank_transfer_employees} employees`],
            ...(pay.left_out_employees > 0
              ? ([
                  [
                    "Not in the payment file",
                    money(pay.left_out_amount),
                    `${pay.left_out_employees} employees`,
                  ],
                ] as Figure[])
              : []),
            ["Total", money(pay.total), null],
          ]}
          link={{ label: "Manage Payments", onClick: () => jump(paymentsAnchor) }}
        />
        {outcome.tax && (
          <OutcomeBlock
            testId="outcome-tax"
            title="Income Tax / TDS"
            figures={[
              ["Amount payable", money(outcome.tax.amount), null],
              ["Employees", String(outcome.tax.employees), null],
            ]}
          />
        )}
        {outcome.contributions.map((c) => (
          <OutcomeBlock
            key={c.component}
            testId={`outcome-${c.component}`}
            title={c.component}
            figures={[
              ["Employee Share", money(c.employee_share), null],
              ["Employer Share", money(c.employer_share), null],
              ["Other Charges", money(c.other_charges), null],
              ["Total", money(c.total), `${c.employees} employees`],
            ]}
            link={{ label: "View Summary", onClick: () => void openSummary(c.component) }}
          />
        ))}
      </div>

      <Drawer
        open={summary !== null}
        onClose={() => setSummary(null)}
        title={summary ? `${summary.component} — ${periodLabel}` : ""}
      >
        {summary &&
          (summary.rows.length === 0 ? (
            <EmptyState title="Nobody in this run paid this contribution" />
          ) : (
            <div className="flex flex-col gap-3">
              <p className="text-caption text-text-muted m-0">
                Total {money(summary.total)} · Employee {money(summary.employee_share)} ·
                Employer {money(summary.employer_share)} · Other {money(summary.other_charges)}
              </p>
              <DataTable
                columns={[
                  { key: "code", header: "Employee Number", render: (r) => r.employee_code },
                  { key: "name", header: "Name", render: (r) => r.name },
                  { key: "ee", header: "Employee", align: "right", render: (r) => money(r.employee_share) },
                  { key: "er", header: "Employer", align: "right", render: (r) => money(r.employer_share) },
                  { key: "oc", header: "Other", align: "right", render: (r) => money(r.other_charges) },
                  { key: "total", header: "Total", align: "right", render: (r) => money(r.total) },
                ]}
                rows={summary.rows}
                rowKey={(r) => r.employee_id}
                emptyTitle="No rows"
              />
            </div>
          ))}
      </Drawer>
    </Card>
  );
}

type Figure = [string, string, string | null];

function OutcomeBlock({
  testId,
  title,
  figures,
  link,
}: {
  testId: string;
  title: string;
  figures: Figure[];
  link?: { label: string; onClick: () => void };
}) {
  return (
    <section
      data-testid={testId}
      aria-label={title}
      className="rounded-card border border-border bg-surface-subtle p-4 flex flex-col gap-3"
    >
      <h3 className="text-body font-semibold text-text-primary m-0">{title}</h3>
      <dl className="m-0 flex flex-col gap-2">
        {figures.map(([label, value, note]) => (
          <div key={label} className="flex items-baseline justify-between gap-3">
            <dt className="text-caption text-text-muted">{label}</dt>
            <dd className="m-0 text-right">
              <span className="text-body font-semibold text-text-primary tabular-nums">{value}</span>
              {note && <span className="block text-caption text-text-muted">{note}</span>}
            </dd>
          </div>
        ))}
      </dl>
      {link && (
        <div>
          <Button variant="ghost" size="sm" onClick={link.onClick}>
            {link.label}
          </Button>
        </div>
      )}
    </section>
  );
}

export default PayrollOutcome;
