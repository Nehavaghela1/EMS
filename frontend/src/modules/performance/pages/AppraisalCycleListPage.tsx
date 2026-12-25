import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Button, Card, DataTable, Drawer, PageHeader, PageShell, RadioGroup, Select, type DataTableColumn } from "../../../shared/ui";
import { ListHeader } from "../../../shared/components/ListHeader";
import { useListView } from "../../../shared/components/useListView";
import { parseApiError } from "../../../shared/api/errors";
import { listAppraisalTemplates } from "../templateApi";
import { createCycle, listCycles, type CycleKind, type CycleListItem } from "../api/cycleRun";
import { getPerformanceReport, listPerformanceCycles, type PerformanceReport } from "../api";
import { formatDate } from "../../../shared/utils/date";
import { FIELD_CLASS, Field } from "../components/cycleRun/FormBits";

const STATE_TEXT: Record<string, string> = {
  draft: "Draft",
  submitted: "Submitted",
  running: "Running",
  published: "Published",
  closed: "Closed",
};

type Start = "template" | "scratch" | "hike";

/** Every cycle id that uses one appraisal template (GET /performance/cycles?template_id=),
 * read page by page at the largest page size the API allows. */
async function cycleIdsForTemplate(templateId: string): Promise<Set<string>> {
  const ids = new Set<string>();
  for (let page = 1; ; page += 1) {
    const res = await listPerformanceCycles(undefined, page, 100, templateId);
    res.items.forEach((c) => ids.add(c.id));
    if (!res.has_next) return ids;
  }
}

/** Screen 17 — the cycle list: state, population and progress, all counted by the server.
 * Adding a cycle starts with the A0 choice: from a saved template, from scratch, or a
 * salary hike cycle (section 45). */
export function AppraisalCycleListPage() {
  const navigate = useNavigate();
  // The template list links here with ?template_id= (package 4, Rule A6); moved from the
  // old /performance cycle list.
  const [searchParams] = useSearchParams();
  const templateFilter = searchParams.get("template_id");
  const [templateCycleIds, setTemplateCycleIds] = useState<Set<string> | null>(null);
  // The company report card, moved from the old /performance cycle list. It needs view on
  // performance.summaries; without it the card is simply not drawn, as before.
  const [report, setReport] = useState<PerformanceReport | null>(null);
  const [rows, setRows] = useState<CycleListItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [state, setState] = useState("all");
  const [adding, setAdding] = useState(false);
  const [start, setStart] = useState<Start>("template");
  const [templates, setTemplates] = useState<{ id: string; name: string }[]>([]);
  const [templateId, setTemplateId] = useState("");
  const [name, setName] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    listCycles().then(setRows, (err) => setError(parseApiError(err).message));
    getPerformanceReport().then(setReport, () => setReport(null));
  }, []);

  useEffect(() => {
    if (!templateFilter) {
      setTemplateCycleIds(null);
      return;
    }
    cycleIdsForTemplate(templateFilter).then(setTemplateCycleIds, (err) => setError(parseApiError(err).message));
  }, [templateFilter]);

  useEffect(() => {
    if (!adding) return;
    listAppraisalTemplates().then(
      (t) => {
        const active = t.filter((x) => x.is_active).map((x) => ({ id: x.id, name: x.name }));
        setTemplates(active);
        setTemplateId((cur) => cur || active[0]?.id || "");
      },
      () => setTemplates([]),
    );
  }, [adding]);

  const shown = useMemo(
    () =>
      (rows ?? []).filter(
        (r) =>
          (state === "all" || r.state === state) &&
          (q.trim() === "" || r.name.toLowerCase().includes(q.trim().toLowerCase())) &&
          (!templateFilter || (templateCycleIds !== null && templateCycleIds.has(r.id))),
      ),
    [rows, state, q, templateFilter, templateCycleIds],
  );

  const columns: DataTableColumn<CycleListItem>[] = [
    {
      key: "name",
      header: "Cycle",
      render: (r) => (
        <Link to={`/performance/appraisal-cycles/${r.id}`} className="text-body text-accent">
          {r.name}
        </Link>
      ),
    },
    { key: "kind", header: "Type", render: (r) => (r.kind === "hike" ? "Salary hike" : "Appraisal") },
    { key: "state", header: "State", render: (r) => STATE_TEXT[r.state] ?? r.state },
    { key: "period", header: "Period", render: (r) => `${r.start_date} to ${r.end_date}` },
    { key: "pop", header: "People", align: "right", render: (r) => r.population },
    {
      key: "progress",
      header: "Progress",
      render: (r) =>
        r.kind === "hike"
          ? "—"
          : `${r.progress.self_submitted} self · ${r.progress.reviews_complete} reviewed · ${r.progress.published} published`,
    },
  ];
  const list = useListView({ entity: "appraisal_cycles", columns, rows: shown, rowKey: (r: CycleListItem) => r.id });

  const create = async () => {
    setBusy(true);
    setFormError(null);
    try {
      const kind: CycleKind = start === "hike" ? "hike" : "appraisal";
      const c = await createCycle({
        name,
        kind,
        template_id: start === "template" ? templateId || null : null,
        start_date: from,
        end_date: to,
      });
      navigate(`/performance/appraisal-cycles/${c.id}`);
    } catch (err) {
      setFormError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <PageShell>
      <PageHeader
        title="Appraisal cycles"
        description="Set up, start and follow appraisal and salary hike cycles."
        actions={
          <Button variant="primary" onClick={() => setAdding(true)}>
            Add cycle
          </Button>
        }
      />
      {error && (
        <p role="alert" className="m-0 mb-4 rounded-card bg-danger-bg px-4 py-3 text-body text-danger">
          {error}
        </p>
      )}
      {report?.active_cycle && (
        <Card title={`Active cycle: ${report.active_cycle.name}`}>
          <p className="m-0 mb-3 text-body text-text-secondary">
            Period: {formatDate(report.active_cycle.start_date)} to {formatDate(report.active_cycle.end_date)}
          </p>
          <div className="grid grid-cols-3 gap-3">
            <button type="button" className="rounded-card border border-border p-3 text-left" onClick={() => setState("all")}>
              <span className="block text-body text-text-secondary">Total headcount</span>
              <strong>{report.total_employees} employees</strong>
            </button>
            <button type="button" className="rounded-card border border-border p-3 text-left" onClick={() => setState("running")}>
              <span className="block text-body text-text-secondary">Reviews completed</span>
              <strong>{report.completed_reviews}</strong>
            </button>
            <button type="button" className="rounded-card border border-border p-3 text-left" onClick={() => setState("closed")}>
              <span className="block text-body text-text-secondary">Completion rate</span>
              <strong>{report.completion_rate_percent}%</strong>
            </button>
          </div>
        </Card>
      )}
      <Card>
        {templateFilter && (
          <p role="status" className="m-0 mb-3 text-body">
            Showing the cycles that use one appraisal template.{" "}
            <Link to="/performance/appraisal-cycles" className="text-accent">
              Show all cycles
            </Link>
          </p>
        )}
        <ListHeader list={list} />
        <div className="flex flex-wrap gap-3">
          <Select aria-label="State" value={state} onChange={(e) => setState(e.target.value)}>
            <option value="all">All states</option>
            {Object.entries(STATE_TEXT).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </Select>
          <input
            aria-label="Search cycles"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            className="rounded-control border border-border bg-surface px-3 py-2 text-body"
          />
        </div>
        {rows === null && !error ? (
          <p className="m-0 text-body text-text-secondary">Loading cycles…</p>
        ) : (
          <DataTable
            rows={list.rows}
            rowKey={(r: CycleListItem) => r.id}
            emptyTitle="No cycles yet"
            emptyDescription="Add a cycle from a template, from scratch, or for a salary hike only."
            columns={list.columns}
            layout={list.layout}
            onResize={list.setWidth}
          />
        )}
      </Card>
      <Drawer
        open={adding}
        onClose={() => setAdding(false)}
        title="Add cycle"
        footer={
          <div className="flex justify-end gap-3">
            <Button variant="secondary" onClick={() => setAdding(false)}>
              Cancel
            </Button>
            <Button
              variant="primary"
              disabled={busy || !name.trim() || !from || !to || (start === "template" && !templateId)}
              onClick={() => void create()}
            >
              Create and set up
            </Button>
          </div>
        }
      >
        <div className="flex flex-col gap-4">
          {formError && (
            <p role="alert" className="m-0 rounded-card bg-danger-bg px-4 py-3 text-body text-danger">
              {formError}
            </p>
          )}
          <RadioGroup
            name="cycle-start"
            value={start}
            onChange={(v) => setStart(v as Start)}
            options={[
              { value: "template", label: "Start from a saved template", description: "Its settings are copied onto the cycle." },
              { value: "scratch", label: "Build from scratch" },
              { value: "hike", label: "Salary hike only", description: "No self appraisal, multi-rater or manager review." },
            ]}
          />
          {start === "template" && (
            <Field id="cy-template" label="Template">
              {templates.length === 0 ? (
                <p className="m-0 text-body text-text-secondary">
                  No active templates. <Link to="/performance/templates" className="text-accent">Create one</Link> or build
                  from scratch.
                </p>
              ) : (
                <Select id="cy-template" value={templateId} onChange={(e) => setTemplateId(e.target.value)}>
                  {templates.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.name}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          )}
          <Field id="cy-new-name" label="Cycle name">
            <input id="cy-new-name" className={FIELD_CLASS} maxLength={150} value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field id="cy-new-from" label="Period being evaluated, from">
              <input id="cy-new-from" type="date" className={FIELD_CLASS} value={from} onChange={(e) => setFrom(e.target.value)} />
            </Field>
            <Field id="cy-new-to" label="to">
              <input id="cy-new-to" type="date" className={FIELD_CLASS} value={to} onChange={(e) => setTo(e.target.value)} />
            </Field>
          </div>
        </div>
      </Drawer>
    </PageShell>
  );
}
