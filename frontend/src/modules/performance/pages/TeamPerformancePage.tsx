import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Button, Card, DataTable, PageHeader, PageShell, Select } from "../../../shared/ui";
import { parseApiError } from "../../../shared/api/errors";
import { fetchTeamDashboard, type TeamDashboard } from "../api/cycleRun";
import { formPath } from "./MyReviewsPage";
import { StatusPill } from "../components/cycleRun/FormBits";
import { RaterPicker } from "../components/cycleRun/RaterPicker";

/** Screen 31 — the manager dashboard (Part E). One component for anyone who reviews
 * people: a reporting manager, a department head, a second-level reviewer, each over
 * their own span. Read-only; every count is computed by the server and links on. */
export function TeamPerformancePage() {
  const [cycleId, setCycleId] = useState<string | undefined>(undefined);
  const [data, setData] = useState<TeamDashboard | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [picker, setPicker] = useState<{ id: string; name: string } | null>(null);

  const load = useCallback(async () => {
    try {
      setData(await fetchTeamDashboard(cycleId));
      setError(null);
    } catch (err) {
      setError(parseApiError(err).message);
    }
  }, [cycleId]);

  useEffect(() => {
    void load();
  }, [load]);

  const maxSpread = Math.max(1, ...(data?.spread ?? []).map((s) => s.count));
  const cid = data?.cycle_id ?? "";

  return (
    <PageShell>
      <PageHeader title="Your team's appraisal" description="Where your team is in the appraisal cycle." />
      {error && (
        <p role="alert" className="m-0 mb-4 rounded-card bg-danger-bg px-4 py-3 text-body text-danger">
          {error}
        </p>
      )}
      {data === null && !error && <p className="text-body text-text-secondary">Loading your team…</p>}
      {data !== null && data.cycle_id === null && (
        <Card title="No cycle to show">
          <p className="m-0 text-body text-text-secondary">
            You are not reviewing anyone in a running appraisal cycle.
          </p>
        </Card>
      )}
      {data !== null && data.cycle_id !== null && (
        <div className="flex flex-col gap-6">
          {data.cycles.length > 1 && (
            <label className="flex max-w-sm flex-col gap-1 text-caption text-text-secondary">
              Cycle
              <Select aria-label="Cycle" value={cid} onChange={(e) => setCycleId(e.target.value)}>
                {data.cycles.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </Select>
            </label>
          )}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <Card title="Cycle progress" description={`${data.cycle_name} · ${data.team_size} in your span`}>
              <ul className="m-0 grid list-none grid-cols-2 gap-3 p-0">
                {[
                  ["Self appraisals submitted", data.progress.self_submitted],
                  ["Multi-rater reviews in", data.progress.multi_rater_in],
                  ["Reviews I still owe", data.progress.reviews_i_owe],
                  ["Published", data.progress.published],
                ].map(([label, n]) => (
                  <li key={label as string} className="flex flex-col rounded-card bg-surface-subtle p-3">
                    <span className="text-caption text-text-secondary">{label}</span>
                    <span className="text-section font-semibold text-text-primary">{n}</span>
                  </li>
                ))}
              </ul>
            </Card>
            <Card title="What is waiting on me">
              <ul className="m-0 flex list-none flex-col gap-2 p-0">
                <li>
                  <Link to="/performance/my-reviews" className="text-body text-accent">
                    Reviews to write: {data.waiting_on_me.reviews}
                  </Link>
                </li>
                <li className="text-body text-text-primary">
                  Multi-rater selections short of the minimum: {data.waiting_on_me.multi_rater_selections}
                  <span className="text-text-secondary"> (choose them with Raters in the table below)</span>
                </li>
                <li className="text-body text-text-primary">Hikes proposed by others to check: {data.waiting_on_me.hikes}</li>
                <li className="text-body text-text-primary">Reviews waiting for approval: {data.waiting_on_me.approvals}</li>
              </ul>
            </Card>
          </div>
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <Card
              title="My rating spread"
              description="Bands of the reviews you have submitted, so you see the pattern before you finish."
            >
              <ul className="m-0 flex list-none flex-col gap-2 p-0" aria-label="Rating spread">
                {data.spread.map((s) => (
                  <li key={s.band} className="grid grid-cols-[8rem_1fr_2rem] items-center gap-3">
                    <span className="text-body text-text-primary">{s.band}</span>
                    <svg viewBox="0 0 100 8" preserveAspectRatio="none" className="h-3 w-full" aria-hidden="true">
                      <rect x="0" y="0" width="100" height="8" className="fill-surface-subtle" />
                      <rect x="0" y="0" width={(s.count / maxSpread) * 100} height="8" className="fill-accent" />
                    </svg>
                    <span className="text-body text-text-primary text-right">{s.count}</span>
                  </li>
                ))}
                {data.spread.length === 0 && <li className="text-body text-text-secondary">No rating bands.</li>}
              </ul>
            </Card>
            <Card title="Overdue">
              <DataTable
                rows={data.overdue}
                rowKey={(o) => `${o.employee_id}-${o.activity}`}
                emptyTitle="Nobody is late"
                columns={[
                  { key: "name", header: "Employee", render: (o) => o.name },
                  { key: "what", header: "Missed", render: (o) => o.activity },
                  { key: "deadline", header: "Deadline", render: (o) => o.deadline },
                  { key: "ext", header: "Extension", render: (o) => (o.extension_requested ? "Requested" : "No") },
                ]}
              />
            </Card>
          </div>
          <Card title="My team">
            <DataTable
              rows={data.strip}
              rowKey={(s) => s.employee_id}
              emptyTitle="Nobody in your span"
              columns={[
                { key: "name", header: "Employee", render: (s) => s.name },
                { key: "self", header: "Self appraisal", render: (s) => <StatusPill status={s.self_status} /> },
                { key: "mr", header: "Multi-rater", render: (s) => `${s.multi_rater_in} of ${s.multi_rater_total}` },
                { key: "mine", header: "My review", render: (s) => <StatusPill status={s.my_review_status} /> },
                {
                  key: "final",
                  header: "Final score",
                  render: (s) => (s.final_score === null ? "Not published" : `${s.final_score}${s.band_name ? ` (${s.band_name})` : ""}`),
                },
                {
                  key: "open",
                  header: "",
                  align: "right",
                  render: (s) => (
                    <div className="flex justify-end gap-3">
                      {s.my_level === 1 && (
                        <Button size="sm" variant="ghost" onClick={() => setPicker({ id: s.employee_id, name: s.name })}>
                          Raters
                        </Button>
                      )}
                      <Link
                        to={formPath({ cycle_id: cid, form_type: "manager", employee_id: s.employee_id, level_order: s.my_level })}
                        className="text-body text-accent"
                      >
                        Open review
                      </Link>
                    </div>
                  ),
                },
              ]}
            />
          </Card>
        </div>
      )}
      {picker && cid && (
        <RaterPicker
          open
          onClose={() => {
            setPicker(null);
            void load();
          }}
          cycleId={cid}
          employeeId={picker.id}
          employeeName={picker.name}
        />
      )}
    </PageShell>
  );
}
