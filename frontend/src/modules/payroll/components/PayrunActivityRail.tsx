import { useEffect, useState } from 'react';
import { fetchRunActivity, type RunActivity } from '../api/payrunSteps';
import { PAYRUN_STEP_DEFINITIONS } from './PayrunSixStepShell';

const STEP_TITLES = Object.fromEntries(PAYRUN_STEP_DEFINITIONS.map((d) => [d.key, d.title]));

/** 8b F7 (P19): who did what to this run and when, newest first, from the audit log. */
export function PayrunActivityRail({ runId, reloadKey }: { runId: string; reloadKey: number }) {
  const [rows, setRows] = useState<RunActivity[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let live = true;
    async function load() {
      try {
        const data = await fetchRunActivity(runId);
        if (live) setRows(Array.isArray(data) ? data : []);
      } catch {
        if (live) setFailed(true);
      }
    }
    void load();
    return () => {
      live = false;
    };
  }, [runId, reloadKey]);

  return (
    <aside aria-label="Pay run activity" className="rounded-lg border border-slate-200 bg-white p-4">
      <h3 className="mb-3 text-sm font-semibold text-slate-800">Activity</h3>
      {failed && <p className="text-xs text-rose-600">Activity could not be loaded.</p>}
      {rows !== null && rows.length === 0 && (
        <p className="text-xs text-slate-500">No activity yet.</p>
      )}
      <ol className="space-y-3">
        {(rows ?? []).map((row) => (
          <li
            key={row.id}
            data-alert={row.alert ? 'true' : 'false'}
            className={`text-xs ${row.alert ? 'text-rose-600' : 'text-slate-700'}`}
          >
            <div className="font-medium">
              {row.label}
              {row.step_key && STEP_TITLES[row.step_key] ? `: ${STEP_TITLES[row.step_key]}` : ''}
            </div>
            <div className={row.alert ? 'text-rose-500' : 'text-slate-500'}>
              {row.actor_name} · {new Date(row.at).toLocaleString()}
            </div>
          </li>
        ))}
      </ol>
    </aside>
  );
}
