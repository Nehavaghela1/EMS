import { useState } from 'react';
import type { ReactNode } from 'react';
import {
  applyBonusAction,
  createLopReversal,
  upsertLopSummary,
  type StepRecordRow,
  type StepRecordValue,
} from '../api/payrunSteps';
import { decideLeave } from '../../time_leave/api';
import { useToast } from '../../../app/toast-context';
import { parseApiError } from '../../../shared/api/errors';
import { PersonPicker, type PickedPerson } from '../../settings/engine/PersonPicker';

/** 8b F6: the sub-step slugs the server keys its records by, in screen order. */
export const SUB_STEP_SLUGS: Record<string, string[]> = {
  leaves_attendance: ['leave_applied', 'no_attendance', 'lop_summary', 'lop_reversal'],
  new_joinees_exits: ['new_joinees', 'exits', 'full_and_final'],
  bonus_revisions_overtime: ['bonus', 'salary_revision', 'overtime', 'shift_allowance'],
  reimbursement_adhoc: ['component_claims', 'expenses', 'adhoc_payments', 'adhoc_deductions'],
  holds_arrears: ['processing_hold', 'payout_hold', 'arrears'],
};

interface Column {
  label: string;
  value: (row: StepRecordRow) => ReactNode;
}

interface SubStepView {
  banner: string;
  columns: Column[];
}

function text(value: StepRecordValue | undefined): string {
  if (value === null || value === undefined || value === '') return '—';
  if (Array.isArray(value)) return value.join(', ');
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  return String(value);
}

const field =
  (key: string): Column['value'] =>
  (row) =>
    text(row[key]);

const col = (label: string, key: string): Column => ({ label, value: field(key) });

const LINE_COLUMNS: Column[] = [
  col('Line', 'label'),
  col('Amount', 'amount'),
  col('Days / Hours', 'days'),
  col('Status', 'status'),
];

const VIEWS: Record<string, SubStepView> = {
  leave_applied: {
    banner:
      'All leave (approved or pending) that falls under this payroll cycle month will be displayed here.',
    columns: [
      { label: 'Date', value: (r) => `${text(r.start_date)} – ${text(r.end_date)}` },
      col('Total Days', 'total_days'),
      col('Leave Type', 'leave_type'),
      col('Status', 'status'),
      col('Approver', 'approver_name'),
    ],
  },
  no_attendance: {
    banner:
      "Employees with 'No Attendance' on any day of the month can be seen below. Admin can take relevant action for such no attendance days.",
    columns: [col('Date', 'date'), col('Total Days', 'total_days'), col('Leave Type', 'action')],
  },
  lop_summary: {
    banner:
      "All employees' LOP summaries for this month will be displayed below. Admin can override LOP days, if required.",
    columns: [
      col('Actual LOP', 'actual_lop_days'),
      col('LOP Adjustment', 'lop_adjustment_days'),
      col('Final LOP', 'final_lop_days'),
      col('Comment', 'comment'),
    ],
  },
  lop_reversal: {
    banner:
      'Loss of pay deducted in an earlier, finalized period and reversed now. The reversed amount is paid in this period under Arrears.',
    columns: [
      col('Earlier Period', 'source_period'),
      col('Days Reversed', 'reversed_days'),
      col('Amount', 'amount'),
      col('Comment', 'comment'),
    ],
  },
  new_joinees: {
    banner:
      'All the employees for whom payroll is enabled and whose date of joining falls under this month will be shown here.',
    columns: [
      col('Date of Joining', 'date_of_joining'),
      {
        label: 'Payable Days',
        value: (r) => (r.in_run ? `${text(r.payable_days)} of ${text(r.working_days)}` : '—'),
      },
      col('Salary This Month', 'salary_this_month'),
      {
        label: 'Documents',
        value: (r) =>
          Array.isArray(r.missing_documents) && r.missing_documents.length > 0 ? (
            <span className="font-medium text-rose-600">
              ⚠ Missing: {r.missing_documents.join(', ')} — finalization will abort
            </span>
          ) : (
            'Complete'
          ),
      },
    ],
  },
  exits: {
    banner: 'Employees in the exit process whose last working day falls in this period.',
    columns: [
      col('Last Working Day', 'last_working_date'),
      col('Separation', 'separation_type'),
      col('Salary This Month', 'salary_this_month'),
    ],
  },
  full_and_final: {
    banner:
      'Employees whose full and final settlement is still due. An F&F is paid in the period it is processed with.',
    columns: [col('Last Working Day', 'last_working_date'), col('Lands In', 'lands_in')],
  },
  bonus: {
    banner:
      "All pending bonuses to be paid (including any past unpaid bonuses) will be shown here. New bonuses can also be added using 'Import Bonuses'.",
    columns: [
      col('Payout Date', 'payout_date'),
      col('Bonus Type', 'bonus_type'),
      col('Amount', 'amount'),
      col('Status', 'status'),
      col('Comment', 'comment'),
    ],
  },
  salary_revision: {
    banner: 'Increases or decreases effective in this period, from salary revisions.',
    columns: [
      col('Effective From', 'effective_from'),
      col('Previous CTC', 'previous_ctc'),
      col('Revised CTC', 'revised_ctc'),
      col('Change', 'change'),
    ],
  },
  overtime: {
    banner:
      "Overtime due this period, from each employee's overtime policy. Empty when no policy is assigned.",
    columns: LINE_COLUMNS,
  },
  shift_allowance: {
    banner: 'Shift allowance due this period, from the shift policy.',
    columns: LINE_COLUMNS,
  },
  component_claims: {
    banner:
      'All pending or approved claims (both reimbursable and reimbursement) that are supposed to be paid in this month will be displayed here.',
    columns: [
      col('Claim Type', 'claim_type'),
      col('Claim Amount', 'amount'),
      col('Status', 'status'),
      col('Approved On', 'approved_on'),
    ],
  },
  expenses: {
    banner: 'Expense claims where the employee submitted bills.',
    columns: [
      col('Expense Date', 'expense_date'),
      col('Claim Type', 'claim_type'),
      col('Amount', 'amount'),
      col('Status', 'status'),
    ],
  },
  adhoc_payments: {
    banner: 'One-off payments for this period only, such as an incentive or a one-time allowance.',
    columns: LINE_COLUMNS,
  },
  adhoc_deductions: {
    banner:
      'One-off deductions and recovery plans. A plan with an outstanding balance comes back each period until it reaches zero; net pay never falls below the configured floor.',
    columns: [
      col('Deduction', 'label'),
      { label: 'Amount', value: (r) => text(r.instalment_amount ?? r.amount) },
      col('Recovered To Date', 'recovered_to_date'),
      col('Outstanding', 'outstanding'),
      {
        label: 'Floor',
        value: (r) =>
          r.floor_adjusted ? (
            <span className="text-amber-700">Reduced to keep net pay above the floor</span>
          ) : (
            '—'
          ),
      },
    ],
  },
  processing_hold: {
    banner:
      'Salary processing on hold: nothing is computed for the employee — no gross, no statutory contributions, no tax — until you decide to process it. This differs from a payout hold, where the salary is computed but not paid.',
    columns: [col('Pay Period', 'pay_period'), col('Comment', 'reason')],
  },
  payout_hold: {
    banner:
      'Salary payout on hold: the salary is fully processed (contributions, tax, gross and net are computed and recorded) but the payment is not made this period. It is released later as arrears.',
    columns: [
      col('Pay Period', 'pay_period'),
      col('Reason', 'reason'),
      col('Released', 'released'),
    ],
  },
  arrears: {
    banner:
      'Arrears paid this period, and where each comes from: a back-dated salary revision, a released payout hold, or a loss-of-pay reversal.',
    columns: [...LINE_COLUMNS.slice(0, 2), col('Arises From', 'arises_from')],
  },
};

function overrideView(component: string): SubStepView {
  const columns = [
    col('Gross Salary', 'gross_salary'),
    col(`Regular ${component}`, 'regular_amount'),
    col(`${component} Override`, 'override'),
    col('Override Month', 'override_month'),
    col('Comment', 'comment'),
  ];
  return {
    banner: `All ${component} overrides that were added for this month will be shown here. New overrides can be added as well from here.`,
    columns,
  };
}

export interface PayrunSubStepRecordsProps {
  slug: string;
  stepKey: string;
  rows: StepRecordRow[];
  period: { year: number; month: number };
  readOnly: boolean;
  onChanged: () => Promise<void>;
}

/** One sub-step's live records: the banner, the rows, and the actions that already exist. */
export function PayrunSubStepRecords({
  slug,
  stepKey,
  rows,
  period,
  readOnly,
  onChanged,
}: PayrunSubStepRecordsProps) {
  const { notify } = useToast();
  const [selected, setSelected] = useState<string[]>([]);
  const view = stepKey === 'statutory_overrides' ? overrideView(slug) : VIEWS[slug];
  if (!view) return null;

  const selectable = slug === 'leave_applied' && !readOnly;

  async function act(work: () => Promise<unknown>, done: string) {
    try {
      await work();
      notify(done, 'success');
      setSelected([]);
      await onChanged();
    } catch (err) {
      notify(parseApiError(err).message, 'error');
    }
  }

  function decide(status: 'approved' | 'rejected') {
    return act(
      () => Promise.all(selected.map((id) => decideLeave(id, status))),
      status === 'approved' ? 'Leave approved.' : 'Leave rejected.',
    );
  }

  return (
    <div className="space-y-3">
      <div className="rounded-md border border-sky-200 bg-sky-50 px-3 py-2 text-xs text-sky-900">
        {view.banner}
      </div>
      {stepKey === 'statutory_overrides' && slug === 'TDS' && (
        <div className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
          Overriding tax does not change the liability: the company remains responsible for it.
        </div>
      )}

      {!readOnly && slug === 'lop_reversal' && (
        <LopReversalForm
          onSave={(payload) =>
            act(
              () =>
                createLopReversal({
                  ...payload,
                  period_year: period.year,
                  period_month: period.month,
                }),
              'LOP reversal saved. It is paid in this run under Arrears.',
            )
          }
        />
      )}

      {selectable && (
        <div className="flex gap-2">
          <button
            type="button"
            disabled={selected.length === 0}
            onClick={() => decide('approved')}
            className="rounded bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white disabled:opacity-50"
          >
            Approve
          </button>
          <button
            type="button"
            disabled={selected.length === 0}
            onClick={() => decide('rejected')}
            className="rounded border border-rose-300 px-3 py-1.5 text-xs font-medium text-rose-700 disabled:opacity-50"
          >
            Reject
          </button>
        </div>
      )}

      {rows.length === 0 ? (
        <p className="rounded border border-dashed border-slate-300 p-4 text-center text-sm text-slate-500">
          No records for this period.
        </p>
      ) : (
        <table className="w-full text-left text-sm">
          <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
            <tr>
              {selectable && <th className="py-2 pr-2" aria-label="Select" />}
              <th className="py-2 pr-3">Employee</th>
              {view.columns.map((c) => (
                <th key={c.label} className="py-2 pr-3">
                  {c.label}
                </th>
              ))}
              {!readOnly && (slug === 'bonus' || slug === 'lop_summary') && (
                <th className="py-2">Action</th>
              )}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, idx) => (
              <tr key={row.id ?? `${row.employee_id}-${idx}`} className="border-b border-slate-100">
                {selectable && (
                  <td className="py-2 pr-2">
                    <input
                      type="checkbox"
                      aria-label={`Select ${row.employee_name}`}
                      disabled={row.status !== 'pending'}
                      checked={Boolean(row.id && selected.includes(row.id))}
                      onChange={(e) => {
                        const id = String(row.id);
                        setSelected((s) => (e.target.checked ? [...s, id] : s.filter((x) => x !== id)));
                      }}
                    />
                  </td>
                )}
                <td className="py-2 pr-3">
                  <div className="font-medium text-slate-800">{row.employee_name}</div>
                  <div className="text-xs text-slate-500">{row.employee_code}</div>
                </td>
                {view.columns.map((c) => (
                  <td key={c.label} className="py-2 pr-3 text-slate-700">
                    {c.value(row)}
                  </td>
                ))}
                {!readOnly && slug === 'bonus' && (
                  <td className="py-2">
                    {row.source === 'plan' && row.id ? (
                      <select
                        aria-label={`Pay action for ${row.employee_name}`}
                        value=""
                        onChange={(e) =>
                          act(
                            () => applyBonusAction(String(row.id), { pay_action: e.target.value }),
                            'Bonus pay action saved.',
                          )
                        }
                        className="rounded border border-slate-300 px-2 py-1 text-xs"
                      >
                        <option value="" disabled>
                          {text(row.pay_action)}
                        </option>
                        <option value="pay">Pay</option>
                        <option value="hold">Hold</option>
                        <option value="void">Void</option>
                        <option value="paid_outside">Paid outside payroll</option>
                      </select>
                    ) : (
                      <span className="text-xs text-slate-500">From the pay page</span>
                    )}
                  </td>
                )}
                {!readOnly && slug === 'lop_summary' && (
                  <td className="py-2">
                    <LopAdjust
                      row={row}
                      onSave={(adjustment, comment) =>
                        act(
                          () =>
                            upsertLopSummary({
                              period_year: period.year,
                              period_month: period.month,
                              employee_id: row.employee_id,
                              lop_adjustment_days: adjustment,
                              comment,
                            }),
                          'LOP adjustment saved.',
                        )
                      }
                    />
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

interface ReversalInput {
  employee_id: string;
  source_period_year: number;
  source_period_month: number;
  reversed_days: string;
  comment: string;
}

/** Package 25 (finding 3): HR gives back loss of pay from an earlier, paid month. The
 * amount is the server's; the screen sends only the person, month, days and reason. */
function LopReversalForm({ onSave }: { onSave: (payload: ReversalInput) => Promise<void> }) {
  const [person, setPerson] = useState<PickedPerson | null>(null);
  const [source, setSource] = useState('');
  const [days, setDays] = useState('');
  const [comment, setComment] = useState('');
  const ready = person !== null && /^\d{4}-\d{2}$/.test(source) && days.trim() !== '' && comment.trim() !== '';
  async function save() {
    if (!person || !ready) return;
    const [y, m] = source.split('-').map(Number);
    await onSave({
      employee_id: person.id,
      source_period_year: y,
      source_period_month: m,
      reversed_days: days.trim(),
      comment: comment.trim(),
    });
    setPerson(null);
    setSource('');
    setDays('');
    setComment('');
  }
  return (
    <fieldset className="space-y-2 rounded-md border border-slate-200 p-3">
      <legend className="px-1 text-xs font-medium text-slate-700">Give back loss of pay</legend>
      <PersonPicker label="Employee" value={person} onChange={setPerson} />
      <div className="flex flex-wrap items-end gap-2">
        <label className="text-xs text-slate-600">
          Month the LOP was taken
          <input
            type="month"
            value={source}
            onChange={(e) => setSource(e.target.value)}
            className="mt-1 block rounded border border-slate-300 px-2 py-1 text-xs"
          />
        </label>
        <label className="text-xs text-slate-600">
          Days to give back
          <input
            inputMode="decimal"
            value={days}
            onChange={(e) => setDays(e.target.value)}
            className="mt-1 block w-20 rounded border border-slate-300 px-2 py-1 text-xs"
          />
        </label>
        <label className="flex-1 text-xs text-slate-600">
          Reason
          <input
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            className="mt-1 block w-full rounded border border-slate-300 px-2 py-1 text-xs"
          />
        </label>
        <button
          type="button"
          disabled={!ready}
          onClick={save}
          className="rounded bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white disabled:opacity-50"
        >
          Give back
        </button>
      </div>
    </fieldset>
  );
}

function LopAdjust({
  row,
  onSave,
}: {
  row: StepRecordRow;
  onSave: (adjustment: string, comment: string) => Promise<void>;
}) {
  const [adjustment, setAdjustment] = useState(text(row.lop_adjustment_days).replace('—', ''));
  const [comment, setComment] = useState(typeof row.comment === 'string' ? row.comment : '');
  return (
    <div className="flex items-center gap-1">
      <input
        aria-label={`LOP adjustment for ${row.employee_name}`}
        value={adjustment}
        onChange={(e) => setAdjustment(e.target.value)}
        className="w-16 rounded border border-slate-300 px-1.5 py-1 text-xs"
      />
      <input
        aria-label={`LOP comment for ${row.employee_name}`}
        value={comment}
        onChange={(e) => setComment(e.target.value)}
        className="w-28 rounded border border-slate-300 px-1.5 py-1 text-xs"
      />
      <button
        type="button"
        disabled={adjustment.trim() === ''}
        onClick={() => onSave(adjustment.trim(), comment.trim())}
        className="rounded bg-indigo-600 px-2 py-1 text-xs text-white disabled:opacity-50"
      >
        Save
      </button>
    </div>
  );
}
