import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, DataTable, Select, type DataTableColumn } from "../../../shared/ui";
import { ListHeader } from "../../../shared/components/ListHeader";
import { BulkActionsBar } from "../../../shared/components/BulkActionsBar";
import { DateInput } from "../../../shared/components/DateInput";
import { useListView } from "../../../shared/components/useListView";
import { useDebounce } from "../../../shared/hooks/useDebounce";
import { parseApiError } from "../../../shared/api/errors";
import { formatDate, formatDateTime } from "../../../shared/utils/date";
import { useCan } from "../../../app/useCan";
import { listDepartments } from "../../hr/api";
import {
  CANDIDATE_STATUS_LABELS,
  getOnboardingConfig,
  listCandidates,
  type Candidate,
  type CandidateStatus,
  type InviteBatchResult,
} from "../api";
import { OnboardingNav } from "../components/OnboardingNav";
import { InviteDialog, type InviteTarget } from "../components/InviteDialog";
import { InviteResultsPanel } from "../components/InviteResultsPanel";

/**
 * Package 21: the candidate list (O9, O10, O20). The shared list header carries the
 * saved views, the search and the filters; every filter goes to the server
 * (GET /onboarding/candidates). Select rows, or "Select all" the rows the current
 * filter shows, and Invite sends to exactly those: the confirmation names that count.
 */

const STATUSES = Object.keys(CANDIDATE_STATUS_LABELS) as CandidateStatus[];
const INVITE_PERMISSION = { key: "hr.onboarding_invite", level: "operate", scope: "company" } as const;
/** The server's own cap on one invite request, until the config says otherwise. */
const FALLBACK_MAX_BATCH = 500;

const COLUMNS: DataTableColumn<Candidate>[] = [
  {
    key: "name",
    header: "Candidate",
    render: (c) => <Link to={`/employees/onboarding/${c.id}`}>{c.full_name}</Link>,
  },
  { key: "email", header: "Email", render: (c) => c.email },
  { key: "department", header: "Department", render: (c) => c.department_name ?? "—" },
  { key: "position", header: "Role", render: (c) => c.position ?? "—" },
  { key: "joining_date", header: "Joining date", render: (c) => formatDate(c.joining_date) },
  { key: "status", header: "Status", render: (c) => CANDIDATE_STATUS_LABELS[c.status] },
  {
    key: "invites",
    header: "Invites",
    render: (c) =>
      c.invite_count === 0
        ? c.scheduled_invite_on
          ? `Scheduled for ${formatDate(c.scheduled_invite_on)}`
          : "Not invited"
        : `${c.invite_count} · last ${formatDateTime(c.last_invited_at)}`,
  },
  {
    key: "documents",
    header: "Documents verified",
    render: (c) => `${c.documents_verified} of ${c.documents_mandatory}`,
  },
  { key: "tasks_open", header: "Open tasks", render: (c) => String(c.tasks_open) },
];

export function CandidatesPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const canCreate = useCan("hr.onboarding", "operate", "company");
  const canInvite = useCan(INVITE_PERMISSION.key, INVITE_PERMISSION.level, INVITE_PERMISSION.scope);

  const [q, setQ] = useState("");
  const [status, setStatus] = useState<CandidateStatus | "">("");
  const [departmentId, setDepartmentId] = useState("");
  const [joiningFrom, setJoiningFrom] = useState("");
  const [joiningTo, setJoiningTo] = useState("");
  const search = useDebounce(q, 300);
  const params = useMemo(
    () => ({
      q: search,
      status: status || undefined,
      department_id: departmentId || undefined,
      joining_from: joiningFrom || undefined,
      joining_to: joiningTo || undefined,
    }),
    [search, status, departmentId, joiningFrom, joiningTo],
  );

  const candidates = useQuery({
    queryKey: ["onboarding", "candidates", params],
    queryFn: () => listCandidates(params),
  });
  const departments = useQuery({
    queryKey: ["departments", "all-for-form"],
    queryFn: () => listDepartments({ page: 1, limit: 100 }),
  });
  const config = useQuery({ queryKey: ["onboarding", "config"], queryFn: getOnboardingConfig });

  const [inviting, setInviting] = useState<InviteTarget[] | null>(null);
  const [result, setResult] = useState<InviteBatchResult | null>(null);

  const list = useListView({
    entity: "candidates",
    columns: COLUMNS,
    rows: candidates.data,
    rowKey: (c: Candidate) => c.id,
  });

  function done(res: InviteBatchResult) {
    setInviting(null);
    setResult(res);
    void queryClient.invalidateQueries({ queryKey: ["onboarding"] });
  }

  const filters = (
    <>
      <input
        type="search"
        aria-label="Search candidates"
        placeholder="Search name, email, department…"
        className="input"
        value={q}
        maxLength={100}
        onChange={(e) => setQ(e.target.value)}
      />
      <Select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value as CandidateStatus | "")} className="w-44">
        <option value="">Any status</option>
        {STATUSES.map((s) => (
          <option key={s} value={s}>
            {CANDIDATE_STATUS_LABELS[s]}
          </option>
        ))}
      </Select>
      {departments.data && departments.data.items.length > 0 && (
        <Select aria-label="Department" value={departmentId} onChange={(e) => setDepartmentId(e.target.value)} className="w-44">
          <option value="">Any department</option>
          {departments.data.items.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </Select>
      )}
      <DateInput aria-label="Joining from" value={joiningFrom} onChange={(e) => setJoiningFrom(e.target.value)} />
      <DateInput aria-label="Joining to" value={joiningTo} onChange={(e) => setJoiningTo(e.target.value)} />
      {canCreate && (
        <Button size="sm" variant="primary" onClick={() => navigate("/employees/onboarding/new")}>
          New candidate
        </Button>
      )}
    </>
  );

  return (
    <div className="flex flex-col gap-4">
      <OnboardingNav />
      {result && <InviteResultsPanel result={result} onClose={() => setResult(null)} />}
      <section className="card" aria-label="Candidates">
        <ListHeader list={list} actions={filters} />
        {canInvite && (
          <BulkActionsBar<Candidate>
            list={list}
            noun={{ one: "candidate", many: "candidates" }}
            actions={[
              {
                id: "invite",
                label: "Invite",
                permission: INVITE_PERMISSION,
                max: config.data?.max_invite_batch ?? FALLBACK_MAX_BATCH,
                confirm: (n) =>
                  `Invite ${n} ${n === 1 ? "candidate" : "candidates"}? Next you choose when it goes and which template it uses. Anyone already invited gets a fresh link and their old one stops working.`,
                run: (rows) => setInviting(rows.map((c) => ({ id: c.id, full_name: c.full_name }))),
              },
            ]}
          />
        )}
        {candidates.isError ? (
          <p role="alert" className="text-danger">
            {parseApiError(candidates.error).message}
          </p>
        ) : candidates.isLoading ? (
          <p aria-busy="true">Loading candidates…</p>
        ) : (
          <DataTable
            columns={list.columns}
            rows={list.rows}
            rowKey={(c) => c.id}
            layout={list.layout}
            onResize={list.setWidth}
            selection={canInvite ? list.selection : undefined}
            selectLabel={(c) => `Select ${c.full_name}`}
            emptyTitle="No candidates in this view"
          />
        )}
      </section>
      {inviting && <InviteDialog candidates={inviting} onClose={() => setInviting(null)} onDone={done} />}
    </div>
  );
}
