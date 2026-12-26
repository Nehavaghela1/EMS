import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Button, Card, DataTable, Drawer, EmptyState, PageHeader, PageShell, Select, type DataTableColumn } from "../../../shared/ui";
import { ListHeader } from "../../../shared/components/ListHeader";
import { useListView } from "../../../shared/components/useListView";
import { ConfirmDialog } from "../../../shared/components/ConfirmDialog";
import { StepGate } from "../../../shared/components/StepGate";
import { parseApiError } from "../../../shared/api/errors";
import { globalSearch, type SearchResultItem } from "../../platform/api";
import { useCan } from "../../../app/useCan";
import { updatePerformanceCycle } from "../api";
import {
  addToRoster,
  approveForm,
  approveHikes,
  fetchApprovals,
  fetchHikeBudgetStatus,
  fetchHikes,
  fetchMonitor,
  fetchNormalization,
  fetchReviewers,
  fetchRoster,
  getCycle,
  proposeHike,
  publishCycle,
  reassignReviewer,
  removeFromRoster,
  returnForm,
  startCycle,
  submitCycle,
  updateCycle,
  type Cycle,
  type CycleUpdate,
  type FormView,
  type HikeBudgetStatus,
  type HikeRow,
  type Monitor,
  type NormalizationRow,
  type ReviewerRow,
  type RosterRow,
} from "../api/cycleRun";
import { CycleStepEditor, stepIsFrozen } from "../components/cycleRun/CycleStepEditor";
import { ReadOnlySections } from "../components/cycleRun/FormSections";

type Tab = "setup" | "roster" | "monitor" | "hikes" | "approvals" | "normalization";

const STATE_TEXT: Record<string, string> = {
  draft: "Draft",
  submitted: "Submitted — not started",
  running: "Running",
  published: "Published",
  closed: "Closed",
};

/** Screens 18, 19, 20 and 30 — one cycle: the wizard (StepGate, the same gate as the pay
 * run), Manage User, the running monitor, hikes, approvals and normalization. Submit saves
 * and freezes what would corrupt comparability (D6); Start goes live. */
export function AppraisalCycleDetailPage() {
  const { id = "" } = useParams();
  const [cycle, setCycle] = useState<Cycle | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("setup");
  const [step, setStep] = useState<string | null>(null);
  const [confirm, setConfirm] = useState<"submit" | "start" | "publish" | "close" | null>(null);
  // Close moved here from the old /performance cycle list: PUT /performance/cycles/{id}
  // with status closed, which needs configure on performance.cycles (company).
  const canClose = useCan("performance.cycles", "configure", "company");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setCycle(await getCycle(id));
      setError(null);
    } catch (err) {
      setError(parseApiError(err).message);
    }
  }, [id]);

  useEffect(() => {
    void load();
  }, [load]);

  const save = async (body: CycleUpdate) => {
    const next = await updateCycle(id, body);
    setCycle(next);
    setStep(null);
  };

  const act = async () => {
    if (!confirm) return;
    setBusy(true);
    try {
      if (confirm === "close") {
        await updatePerformanceCycle(id, "closed");
        setCycle(await getCycle(id));
      } else {
        const fn = { submit: submitCycle, start: startCycle, publish: publishCycle }[confirm];
        setCycle(await fn(id));
      }
      setError(null);
      if (confirm === "submit") setTab("roster");
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
      setConfirm(null);
    }
  };

  if (!cycle) {
    return (
      <PageShell>
        <PageHeader title="Appraisal cycle" />
        {error ? <EmptyState title="This cycle is not available" description={error} /> : <p className="text-body text-text-secondary">Loading the cycle…</p>}
      </PageShell>
    );
  }

  const tabs: { key: Tab; label: string; shown: boolean }[] = [
    { key: "setup", label: "Setup", shown: true },
    { key: "roster", label: "Manage User", shown: cycle.state !== "draft" },
    { key: "monitor", label: "Monitor", shown: cycle.state === "running" || cycle.state === "published" },
    { key: "hikes", label: "Hikes", shown: cycle.config.modules.hike && cycle.started_at !== null },
    { key: "approvals", label: "Approvals", shown: cycle.kind === "appraisal" && cycle.started_at !== null },
    {
      key: "normalization",
      label: "Normalization",
      shown: cycle.config.modules.normalization && cycle.started_at !== null,
    },
  ];
  const openStep = cycle.steps.find((s) => s.key === step);
  const confirmText = {
    submit:
      "After Submit you can still change the dates, the publish settings, the rating lock, the roster, the guideline document, the name and the description. Everything else — the modules, weightages, rating scale and bands, reviewer levels, normalization and multi-rater rules — cannot be changed. Submit does not start the cycle.",
    start: `The cycle goes live for ${cycle.population} people. Reviewers are fixed per person now and do not move if a manager changes later.`,
    publish: "Results become visible to employees. Published ratings cannot be edited afterwards.",
    close: "A closed cycle cannot be reopened or edited.",
  };

  return (
    <PageShell>
      <PageHeader
        title={cycle.name}
        description={`${cycle.kind === "hike" ? "Salary hike cycle" : "Appraisal cycle"} · ${STATE_TEXT[cycle.state]} · ${cycle.start_date} to ${cycle.end_date}`}
        actions={
          <div className="flex flex-wrap gap-3">
            <Link to="/performance/appraisal-cycles" className="self-center text-body text-accent">
              All cycles
            </Link>
            {cycle.state === "submitted" && (
              <Button variant="primary" onClick={() => setConfirm("start")}>
                Start cycle
              </Button>
            )}
            {cycle.state === "running" && cycle.kind === "appraisal" && (
              <Button variant="primary" onClick={() => setConfirm("publish")}>
                Publish results
              </Button>
            )}
            {canClose && (cycle.state === "running" || cycle.state === "published") && (
              <Button variant="danger" onClick={() => setConfirm("close")}>
                Close cycle
              </Button>
            )}
          </div>
        }
      />
      {error && (
        <p role="alert" className="m-0 mb-4 rounded-card bg-danger-bg px-4 py-3 text-body text-danger">
          {error}
        </p>
      )}
      <div role="tablist" aria-label="Cycle sections" className="mb-4 flex flex-wrap gap-2 border-b border-border">
        {tabs
          .filter((t) => t.shown)
          .map((t) => (
            <button
              key={t.key}
              role="tab"
              type="button"
              aria-selected={tab === t.key}
              onClick={() => setTab(t.key)}
              className={`-mb-px border-b-2 px-3 py-2 text-body ${
                tab === t.key ? "border-accent text-accent" : "border-transparent text-text-secondary"
              }`}
            >
              {t.label}
            </button>
          ))}
      </div>

      {tab === "setup" && cycle.state === "draft" && cycle.steps.length > 0 && cycle.steps.every((s) => s.completed) && (
        // The cycle never starts by itself: say what to do once the last step is done.
        <p role="status" className="m-0 rounded-control bg-accent-bg px-3 py-2 text-body text-accent">
          All steps done — click Submit cycle, then Start cycle.
        </p>
      )}
      {tab === "setup" && (
        <StepGate
          steps={cycle.steps.map((s) => ({
            key: s.key,
            title: `${s.number}. ${s.title}`,
            description: s.reason ?? (stepIsFrozen(cycle, s.key) ? "Done · frozen after Submit" : "Done"),
            completed: s.completed,
          }))}
          onOpenStep={setStep}
          primaryActionLabel="Submit cycle"
          onPrimaryAction={() => setConfirm("submit")}
          primaryActionDisabledReason={cycle.submit_blocked_reason ?? undefined}
          primaryActionVisible={cycle.state === "draft"}
        />
      )}
      {tab === "roster" && <RosterTab cycle={cycle} onChanged={load} />}
      {tab === "monitor" && <MonitorTab cycleId={cycle.id} />}
      {tab === "hikes" && <HikesTab cycle={cycle} />}
      {tab === "approvals" && <ApprovalsTab cycleId={cycle.id} />}
      {tab === "normalization" && <NormalizationTab cycleId={cycle.id} />}

      <Drawer open={openStep !== undefined} onClose={() => setStep(null)} title={openStep ? `${openStep.number}. ${openStep.title}` : ""}>
        {openStep && <CycleStepEditor key={openStep.key} cycle={cycle} stepKey={openStep.key} onSave={save} />}
      </Drawer>
      <ConfirmDialog
        open={confirm !== null}
        title={
          confirm === "submit"
            ? "Submit this cycle?"
            : confirm === "start"
              ? "Start this cycle?"
              : confirm === "close"
                ? "Close this cycle?"
                : "Publish results?"
        }
        message={confirm ? confirmText[confirm] : ""}
        confirmLabel={
          confirm === "submit" ? "Submit" : confirm === "start" ? "Start cycle" : confirm === "close" ? "Close cycle" : "Publish"
        }
        busy={busy}
        onConfirm={() => void act()}
        onCancel={() => setConfirm(null)}
      />
    </PageShell>
  );
}

function RosterTab({ cycle, onChanged }: { cycle: Cycle; onChanged: () => Promise<void> }) {
  const [rows, setRows] = useState<RosterRow[]>([]);
  const [reviewers, setReviewers] = useState<ReviewerRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState("in");
  const [found, setFound] = useState<SearchResultItem[]>([]);
  const [who, setWho] = useState("");
  const [reassign, setReassign] = useState<ReviewerRow | null>(null);

  const load = useCallback(async () => {
    try {
      setRows(await fetchRoster(cycle.id));
      if (cycle.started_at) setReviewers(await fetchReviewers(cycle.id));
    } catch (err) {
      setError(parseApiError(err).message);
    }
  }, [cycle.id, cycle.started_at]);

  useEffect(() => {
    void load();
  }, [load]);

  const run = async (fn: () => Promise<RosterRow[]>) => {
    try {
      setRows(await fn());
      setError(null);
      await onChanged();
    } catch (err) {
      setError(parseApiError(err).message);
    }
  };

  const shown = useMemo(
    () =>
      rows.filter(
        (r) =>
          (filter === "all" || (filter === "in" ? !r.excluded : r.excluded)) &&
          (q.trim() === "" || `${r.name} ${r.employee_code}`.toLowerCase().includes(q.trim().toLowerCase())),
      ),
    [rows, filter, q],
  );

  const levelsFor = (employeeId: string) => reviewers.filter((r) => r.employee_id === employeeId);

  return (
    <div className="flex flex-col gap-6">
      {error && (
        <p role="alert" className="m-0 rounded-card bg-danger-bg px-4 py-3 text-body text-danger">
          {error}
        </p>
      )}
      <Card title="Add someone the criteria missed" description="This overrides applicability for this person.">
        <div className="flex flex-wrap gap-2">
          <input
            aria-label="Find a person to add"
            value={who}
            onChange={(e) => setWho(e.target.value)}
            className="rounded-control border border-border bg-surface px-3 py-2 text-body"
          />
          <Button
            variant="secondary"
            disabled={who.trim().length < 2}
            onClick={() =>
              void globalSearch(who.trim()).then(
                (r) => setFound(r.results.filter((x) => x.type === "employee")),
                (err) => setError(parseApiError(err).message),
              )
            }
          >
            Search
          </Button>
        </div>
        <ul className="m-0 flex list-none flex-col gap-2 p-0">
          {found.map((f) => (
            <li key={f.id} className="flex items-center justify-between gap-3">
              <span className="text-body text-text-primary">{f.title}</span>
              <Button size="sm" variant="primary" onClick={() => void run(() => addToRoster(cycle.id, f.id))}>
                Add to cycle
              </Button>
            </li>
          ))}
        </ul>
      </Card>
      <Card title={`Roster · ${rows.filter((r) => !r.excluded).length} in the cycle`}>
        <div className="flex flex-wrap gap-3">
          <Select aria-label="Show" value={filter} onChange={(e) => setFilter(e.target.value)}>
            <option value="in">In the cycle</option>
            <option value="out">Removed</option>
            <option value="all">Everyone</option>
          </Select>
          <input
            aria-label="Search the roster"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            className="rounded-control border border-border bg-surface px-3 py-2 text-body"
          />
        </div>
        <DataTable
          rows={shown}
          rowKey={(r) => r.employee_id}
          emptyTitle="Nobody here"
          columns={[
            { key: "name", header: "Employee", render: (r) => `${r.name} (${r.employee_code})` },
            { key: "source", header: "Added by", render: (r) => (r.source === "manual" ? "Admin" : "Criteria") },
            ...(cycle.started_at
              ? [
                  {
                    key: "reviewers",
                    header: "Reviewers",
                    render: (r: RosterRow) =>
                      levelsFor(r.employee_id).map((lv) => (
                        <button
                          key={lv.level_order}
                          type="button"
                          className="mr-2 text-body text-accent"
                          onClick={() => setReassign(lv)}
                        >
                          L{lv.level_order}: {lv.reviewer_name}
                          {lv.assigned_by === "admin" ? " (reassigned)" : ""}
                        </button>
                      )),
                  },
                ]
              : []),
            {
              key: "act",
              header: "",
              align: "right" as const,
              render: (r: RosterRow) =>
                r.excluded ? (
                  <Button size="sm" variant="secondary" onClick={() => void run(() => addToRoster(cycle.id, r.employee_id))}>
                    Add back
                  </Button>
                ) : (
                  <Button size="sm" variant="ghost" onClick={() => void run(() => removeFromRoster(cycle.id, r.employee_id))}>
                    Remove
                  </Button>
                ),
            },
          ]}
        />
      </Card>
      {reassign && (
        <ReassignDrawer
          row={reassign}
          onClose={() => setReassign(null)}
          onPick={async (reviewerId) => {
            try {
              setReviewers(await reassignReviewer(cycle.id, reassign.employee_id, reassign.level_order, reviewerId));
              setReassign(null);
            } catch (err) {
              setError(parseApiError(err).message);
            }
          }}
        />
      )}
    </div>
  );
}

function ReassignDrawer({
  row,
  onClose,
  onPick,
}: {
  row: ReviewerRow;
  onClose: () => void;
  onPick: (reviewerId: string) => Promise<void>;
}) {
  const [q, setQ] = useState("");
  const [found, setFound] = useState<SearchResultItem[]>([]);
  return (
    <Drawer
      open
      onClose={onClose}
      title={`Reassign level ${row.level_order}`}
      description={`Now: ${row.reviewer_name}. A reviewer only changes when you do this.`}
    >
      <div className="flex flex-col gap-3">
        <div className="flex gap-2">
          <input
            aria-label="Find the new reviewer"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            className="w-full rounded-control border border-border bg-surface px-3 py-2 text-body"
          />
          <Button
            variant="secondary"
            disabled={q.trim().length < 2}
            onClick={() => void globalSearch(q.trim()).then((r) => setFound(r.results.filter((x) => x.type === "employee")))}
          >
            Search
          </Button>
        </div>
        {found.map((f) => (
          <div key={f.id} className="flex items-center justify-between">
            <span className="text-body text-text-primary">{f.title}</span>
            <Button size="sm" variant="primary" onClick={() => void onPick(f.id)}>
              Make reviewer
            </Button>
          </div>
        ))}
      </div>
    </Drawer>
  );
}

function MonitorTab({ cycleId }: { cycleId: string }) {
  const [m, setM] = useState<Monitor | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    fetchMonitor(cycleId).then(setM, (err) => setError(parseApiError(err).message));
  }, [cycleId]);
  if (error) return <p role="alert" className="text-body text-danger">{error}</p>;
  if (!m) return <p className="text-body text-text-secondary">Loading progress…</p>;
  const bottleneck = [...m.stages].filter((s) => s.of > 0).sort((a, b) => a.done / a.of - b.done / b.of)[0];
  return (
    <div className="flex flex-col gap-6">
      <Card title="Progress" description={`${m.population} people in the cycle`}>
        <ul className="m-0 flex list-none flex-col gap-3 p-0">
          {m.stages.map((s) => (
            <li key={s.key} className="grid grid-cols-[14rem_1fr_6rem] items-center gap-3">
              <span className="text-body text-text-primary">{s.label}</span>
              <svg viewBox="0 0 100 8" preserveAspectRatio="none" className="h-3 w-full" aria-hidden="true">
                <rect x="0" y="0" width="100" height="8" className="fill-surface-subtle" />
                <rect x="0" y="0" width={s.of ? (s.done / s.of) * 100 : 0} height="8" className="fill-accent" />
              </svg>
              <span className="text-right text-body text-text-primary">
                {s.done} of {s.of}
              </span>
            </li>
          ))}
        </ul>
        {bottleneck && bottleneck.done < bottleneck.of && (
          <p className="m-0 text-body text-warning">Furthest behind: {bottleneck.label.toLowerCase()}.</p>
        )}
      </Card>
      <Card title="Who is late">
        <DataTable
          rows={m.overdue}
          rowKey={(o) => `${o.employee_id}-${o.activity}`}
          emptyTitle="Nobody is late"
          columns={[
            { key: "name", header: "Employee", render: (o) => o.name },
            { key: "what", header: "Missed", render: (o) => o.activity },
            { key: "when", header: "Deadline", render: (o) => o.deadline },
            { key: "ext", header: "Extension", render: (o) => (o.extension_requested ? "Requested" : "No") },
          ]}
        />
      </Card>
    </div>
  );
}

function HikesTab({ cycle }: { cycle: Cycle }) {
  const [rows, setRows] = useState<HikeRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [edit, setEdit] = useState<Record<string, string>>({});
  // Package 25 (finding 12): the budget line is for whoever approves (company-level).
  const canApprove = useCan("performance.hike", "configure", "company");
  const [budget, setBudget] = useState<HikeBudgetStatus | null>(null);
  const [overReason, setOverReason] = useState("");
  const loadBudget = useCallback(() => {
    if (!canApprove) return;
    fetchHikeBudgetStatus(cycle.id).then(setBudget, () => setBudget(null));
  }, [canApprove, cycle.id]);
  useEffect(() => {
    fetchHikes(cycle.id).then(setRows, (err) => setError(parseApiError(err).message));
    loadBudget();
  }, [cycle.id, loadBudget]);
  const run = async (fn: () => Promise<HikeRow[]>) => {
    try {
      setRows(await fn());
      setError(null);
    } catch (err) {
      setError(parseApiError(err).message);
    }
    loadBudget();
  };
  const proposed = rows.filter((r) => r.status === "proposed").length;
  const over = budget !== null && Number(budget.over_by) > 0;
  return (
    <Card
      title="Hikes"
      description={
        cycle.hike_push_at
          ? `Approved hikes become salary revisions on ${cycle.hike_push_at.replace("T", " ").slice(0, 16)} UTC${cycle.hike_pushed_at ? " (done)" : ""}.`
          : "Set the hike push date in Period configuration."
      }
      actions={
        proposed > 0 && canApprove ? (
          <Button
            variant="primary"
            disabled={over && !overReason.trim()}
            title={over && !overReason.trim() ? "Over the budget: give a reason first" : undefined}
            onClick={() =>
              void run(() => approveHikes(cycle.id, over ? overReason.trim() : undefined)).then(() => setOverReason(""))
            }
          >
            {over ? `Approve ${proposed} proposed over budget` : `Approve ${proposed} proposed`}
          </Button>
        ) : undefined
      }
    >
      {error && <p role="alert" className="m-0 text-body text-danger">{error}</p>}
      {budget?.budget_set && (
        <p role="status" className={`m-0 text-body ${over ? "text-warning" : "text-text-secondary"}`}>
          Budget {budget.currency ?? ""} {budget.budget} · Hikes give {budget.allocated}
          {over ? ` · ${budget.over_by} over the budget` : " · within the budget"}
        </p>
      )}
      {over && proposed > 0 && canApprove && (
        <label className="flex flex-col gap-1 text-body">
          Reason for approving over the budget
          <input
            value={overReason}
            maxLength={500}
            onChange={(e) => setOverReason(e.target.value)}
            className="rounded-control border border-border bg-surface px-2 py-1 text-body"
          />
        </label>
      )}
      <DataTable
        rows={rows}
        rowKey={(r) => r.employee_id}
        emptyTitle="No hikes"
        emptyDescription="People without a salary on record get no hike row."
        columns={[
          { key: "name", header: "Employee", render: (r) => r.name },
          { key: "cur", header: `Current CTC ${cycle.salary_currency ?? ""}`, align: "right", render: (r) => r.current_ctc },
          {
            key: "pct",
            header: "Hike %",
            align: "right",
            render: (r) =>
              r.status === "pushed" ? (
                r.hike_percent
              ) : (
                <span className="flex items-center justify-end gap-2">
                  <input
                    aria-label={`Hike % for ${r.name}`}
                    type="number"
                    min={0}
                    max={100}
                    step="0.01"
                    value={edit[r.employee_id] ?? r.hike_percent}
                    onChange={(e) => setEdit({ ...edit, [r.employee_id]: e.target.value })}
                    className="w-24 rounded-control border border-border bg-surface px-2 py-1 text-body"
                  />
                  {edit[r.employee_id] !== undefined && edit[r.employee_id] !== r.hike_percent && (
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => void run(() => proposeHike(cycle.id, r.employee_id, edit[r.employee_id]))}
                    >
                      Save
                    </Button>
                  )}
                </span>
              ),
          },
          { key: "new", header: "New CTC", align: "right", render: (r) => r.new_ctc },
          { key: "status", header: "Status", render: (r) => (r.push_error ? `${r.status}: ${r.push_error}` : r.status) },
        ]}
      />
    </Card>
  );
}

function ApprovalsTab({ cycleId }: { cycleId: string }) {
  const [rows, setRows] = useState<FormView[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<FormView | null>(null);
  const [reason, setReason] = useState("");
  const load = useCallback(() => {
    fetchApprovals(cycleId).then(setRows, (err) => setError(parseApiError(err).message));
  }, [cycleId]);
  useEffect(load, [load]);
  const decide = async (approve: boolean) => {
    if (!open) return;
    try {
      if (approve) await approveForm(open.id);
      else await returnForm(open.id, reason);
      setOpen(null);
      setReason("");
      load();
    } catch (err) {
      setError(parseApiError(err).message);
    }
  };
  const columns: DataTableColumn<FormView>[] = [
    { key: "reviewer", header: "Reviewer", render: (r) => r.author_name ?? "Reviewer" },
    { key: "level", header: "Level", render: (r) => r.level_order },
    { key: "score", header: "Score", render: (r) => (r.score_hidden ? "Hidden" : r.score ?? "—") },
    {
      key: "actions",
      header: "",
      align: "right",
      render: (r) => (
        <Button size="sm" variant="secondary" onClick={() => setOpen(r)}>
          Review
        </Button>
      ),
    },
  ];
  const list = useListView({ entity: "cycle_approvals", columns, rows, rowKey: (r: FormView) => r.id });
  return (
    <Card title="Final reviews waiting for approval">
      {error && <p role="alert" className="m-0 text-body text-danger">{error}</p>}
      <ListHeader list={list} />
      <DataTable
        rows={list.rows}
        rowKey={(r) => r.id}
        emptyTitle="Nothing waiting"
        columns={list.columns}
        layout={list.layout}
        onResize={list.setWidth}
      />
      <Drawer
        open={open !== null}
        onClose={() => setOpen(null)}
        title="Approve or return"
        footer={
          <div className="flex justify-end gap-3">
            <Button variant="danger" disabled={reason.trim().length < 3} onClick={() => void decide(false)}>
              Return to reviewer
            </Button>
            <Button variant="primary" onClick={() => void decide(true)}>
              Approve
            </Button>
          </div>
        }
      >
        {open && (
          <div className="flex flex-col gap-4">
            <ReadOnlySections sections={open.sections} />
            <label htmlFor="return-reason" className="text-caption text-text-secondary">
              Reason, if you return it (the reviewer sees this)
            </label>
            <textarea
              id="return-reason"
              rows={3}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              className="w-full rounded-control border border-border bg-surface px-3 py-2 text-body"
            />
          </div>
        )}
      </Drawer>
    </Card>
  );
}

function NormalizationTab({ cycleId }: { cycleId: string }) {
  const [rows, setRows] = useState<NormalizationRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    fetchNormalization(cycleId).then(setRows, (err) => setError(parseApiError(err).message));
  }, [cycleId]);
  return (
    <Card title="Actual against ideal" description="Head counts per band, from final ratings.">
      {error && <p role="alert" className="m-0 text-body text-danger">{error}</p>}
      <DataTable
        rows={rows ?? []}
        rowKey={(r) => r.band_name}
        emptyTitle={rows === null ? "Loading…" : "No distribution set"}
        columns={[
          { key: "band", header: "Band", render: (r) => r.band_name },
          { key: "pct", header: "Ideal %", align: "right", render: (r) => r.target_percent },
          { key: "target", header: "Ideal people", align: "right", render: (r) => r.target_count },
          { key: "actual", header: "Actual people", align: "right", render: (r) => r.actual_count },
        ]}
      />
    </Card>
  );
}
