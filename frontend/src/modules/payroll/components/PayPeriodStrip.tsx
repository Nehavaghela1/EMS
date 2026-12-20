import type { PayrollRun } from "../api";

const MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"];
const BACK = 12;
const AHEAD = 2;

export type PeriodState = "NO DATA" | "COMPLETED" | "PENDING" | "CURRENT" | "UPCOMING";

export interface PayPeriod {
  year: number;
  month: number;
  state: PeriodState;
  run: PayrollRun | null;
}

/** P14: the period's state from the company's start, its regular run, and today. */
export function payPeriods(runs: PayrollRun[], companyStart: string | null, today: Date): PayPeriod[] {
  const nowKey = today.getFullYear() * 12 + today.getMonth();
  const start = companyStart ? new Date(companyStart) : null;
  const startKey = start ? start.getUTCFullYear() * 12 + start.getUTCMonth() : null;
  const periods: PayPeriod[] = [];
  for (let key = nowKey - BACK; key <= nowKey + AHEAD; key++) {
    const year = Math.floor(key / 12);
    const month = (key % 12) + 1;
    const run =
      runs.find((r) => r.year === year && r.month === month && r.run_type === "regular") ?? null;
    const finalized = run !== null && (run.status === "approved" || run.status === "paid");
    let state: PeriodState;
    if (key > nowKey) state = "UPCOMING";
    else if (finalized) state = "COMPLETED";
    else if (key === nowKey) state = "CURRENT";
    else if (startKey !== null && key < startKey) state = "NO DATA";
    else state = "PENDING";
    periods.push({ year, month, state, run });
  }
  return periods;
}

const STATE_STYLE: Record<PeriodState, string> = {
  "NO DATA": "text-slate-400",
  COMPLETED: "text-emerald-700",
  PENDING: "text-amber-700",
  CURRENT: "text-indigo-700",
  UPCOMING: "text-slate-500",
};

export interface PayPeriodStripProps {
  periods: PayPeriod[];
  selected: { year: number; month: number };
  onSelect: (period: PayPeriod) => void;
}

/** Package 8b F3 (P14): horizontal, scrollable strip of pay periods; caret under the selected. */
export function PayPeriodStrip({ periods, selected, onSelect }: PayPeriodStripProps) {
  return (
    <ul
      aria-label="Pay periods"
      className="mb-4 flex list-none gap-2 overflow-x-auto p-0 pb-2"
    >
      {periods.map((p) => {
        const isSelected = p.year === selected.year && p.month === selected.month;
        const last = new Date(p.year, p.month, 0).getDate();
        const label = `${MONTHS[p.month - 1]} ${p.year}`;
        return (
          <li key={`${p.year}-${p.month}`} className="shrink-0">
            <button
              type="button"
              aria-current={isSelected ? "true" : undefined}
              onClick={() => onSelect(p)}
              className={`flex min-w-[7.5rem] flex-col items-center rounded border px-3 py-2 text-xs ${
                isSelected ? "border-indigo-500 bg-indigo-50" : "border-slate-200 bg-white"
              }`}
            >
              <span className="font-semibold text-slate-800">{label}</span>
              <span className="text-slate-500">
                01 – {String(last).padStart(2, "0")} {MONTHS[p.month - 1]}
              </span>
              <span data-testid="period-state" className={`font-semibold ${STATE_STYLE[p.state]}`}>
                {p.state}
              </span>
              {isSelected && (
                <span aria-hidden="true" className="text-indigo-600">
                  ▲
                </span>
              )}
            </button>
          </li>
        );
      })}
    </ul>
  );
}

export default PayPeriodStrip;
