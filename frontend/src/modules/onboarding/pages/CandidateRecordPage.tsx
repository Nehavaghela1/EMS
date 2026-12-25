import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Card, DataTable, PageHeader, Select, type DataTableColumn } from "../../../shared/ui";
import { ConfirmDialog } from "../../../shared/components/ConfirmDialog";
import { parseApiError } from "../../../shared/api/errors";
import { formatDate, formatDateTime } from "../../../shared/utils/date";
import { useCan } from "../../../app/useCan";
import {
  CANDIDATE_STATUS_LABELS,
  OWNER_ROLE_LABELS,
  cancelInvite,
  convertCandidate,
  getCandidate,
  getOnboardingConfig,
  openCandidateDocument,
  rejectCandidateDocument,
  setOnboardingTaskStatus,
  updateCandidate,
  uploadCandidateDocument,
  verifyCandidateDocument,
  withdrawCandidate,
  type CandidateDetail,
  type CandidateDocument,
  type CandidateTask,
  type ConvertResponse,
  type Invite,
  type InviteBatchResult,
  type TaskStatus,
} from "../api";
import { CandidateForm } from "../components/CandidateForm";
import { InviteDialog } from "../components/InviteDialog";
import { InviteResultsPanel } from "../components/InviteResultsPanel";
import { OnboardingNav } from "../components/OnboardingNav";

/**
 * Package 21: one candidate (O4 to O8, O11, O21). Every control here is drawn from what
 * the server says the caller may do (`can_edit`, `can_invite`, `can_verify_documents`,
 * `conversion.allowed`), Rule 14; every count and status is the server's, Rule 13.
 */

const OPEN_STATUSES = new Set(["draft", "invited", "details_submitted", "documents_verified"]);
const DOC_STATUS_LABELS: Record<CandidateDocument["status"], string> = {
  required: "Not uploaded",
  uploaded: "Uploaded, waiting for review",
  verified: "Verified",
  rejected: "Rejected",
};
const TASK_STATUSES: TaskStatus[] = ["open", "done", "skipped"];
const TASK_STATUS_LABELS: Record<TaskStatus, string> = { open: "Open", done: "Done", skipped: "Skipped" };
const INVITE_STATUS_LABELS: Record<Invite["status"], string> = {
  scheduled: "Scheduled",
  sent: "Sent",
  failed: "Failed",
  cancelled: "Cancelled",
};


function Field({ label, value }: { label: string; value: string | null | undefined }) {
  return (
    <div className="flex flex-col">
      <dt className="text-caption text-text-muted">{label}</dt>
      <dd className="m-0 text-body">{value || "—"}</dd>
    </div>
  );
}

export function CandidateRecordPage() {
  const { id = "" } = useParams();
  const queryClient = useQueryClient();
  const canCancelInvites = useCan("hr.onboarding_invite", "operate", "company");
  const key = ["onboarding", "candidate", id];
  const query = useQuery({ queryKey: key, queryFn: () => getCandidate(id), retry: false });
  const config = useQuery({ queryKey: ["onboarding", "config"], queryFn: getOnboardingConfig });

  const [editing, setEditing] = useState(false);
  const [inviting, setInviting] = useState(false);
  const [inviteResult, setInviteResult] = useState<InviteBatchResult | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [rejecting, setRejecting] = useState<string | null>(null);
  const [rejectReason, setRejectReason] = useState("");
  const [withdrawing, setWithdrawing] = useState(false);
  const [withdrawReason, setWithdrawReason] = useState("");
  const [convertWarnings, setConvertWarnings] = useState<string[] | null>(null);
  const [converting, setConverting] = useState(false);
  const [converted, setConverted] = useState<ConvertResponse | null>(null);
  const [cancelling, setCancelling] = useState<Invite | null>(null);

  if (query.isLoading) return <p aria-busy="true">Loading candidate…</p>;
  if (query.isError || !query.data) {
    const err = parseApiError(query.error);
    return (
      <div className="flex flex-col gap-4">
        <OnboardingNav />
        <p role="alert">{err.status === 404 ? "This candidate does not exist or is not yours to see." : err.message}</p>
      </div>
    );
  }
  const c: CandidateDetail = query.data;
  const isOpen = OPEN_STATUSES.has(c.status);

  function apply(next: CandidateDetail) {
    queryClient.setQueryData(key, next);
    void queryClient.invalidateQueries({ queryKey: ["onboarding", "candidates"] });
  }

  async function run(action: () => Promise<CandidateDetail>) {
    setActionError(null);
    try {
      apply(await action());
      return true;
    } catch (err) {
      setActionError(parseApiError(err).message);
      return false;
    }
  }

  async function convert(confirmWarnings: boolean) {
    setActionError(null);
    setConverting(true);
    try {
      const res = await convertCandidate(c.id, confirmWarnings);
      setConvertWarnings(null);
      setConverted(res);
      await queryClient.invalidateQueries({ queryKey: ["onboarding"] });
    } catch (err) {
      const parsed = parseApiError(err);
      const warnings = parsed.details?.warnings;
      if (parsed.status === 409 && parsed.details?.confirmation_required === true && Array.isArray(warnings)) {
        setConvertWarnings(warnings.map(String));
      } else {
        setConvertWarnings(null);
        setActionError(parsed.message);
      }
    } finally {
      setConverting(false);
    }
  }


  const docColumns: DataTableColumn<CandidateDocument>[] = [
    {
      key: "label",
      header: "Document",
      render: (d) => (
        <>
          {d.label} {d.is_mandatory ? <span className="text-caption text-text-muted">(mandatory)</span> : null}
        </>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (d) => (
        <>
          {DOC_STATUS_LABELS[d.status]}
          {d.rejection_reason ? <span className="block text-caption">Reason: {d.rejection_reason}</span> : null}
        </>
      ),
    },
    { key: "file", header: "File", render: (d) => d.file_name ?? "—" },
    {
      key: "actions",
      header: "Actions",
      render: (d) => (
        <div className="flex flex-wrap items-center gap-2">
          {d.file_name && (
            <Button
              size="sm"
              variant="ghost"
              onClick={() => void openCandidateDocument(c.id, d.id).catch((e) => setActionError(parseApiError(e).message))}
            >
              Open
            </Button>
          )}
          {c.can_verify_documents && isOpen && (d.status === "uploaded" || d.status === "rejected") && (
            <Button size="sm" onClick={() => void run(() => verifyCandidateDocument(c.id, d.id))}>
              Verify
            </Button>
          )}
          {c.can_verify_documents && isOpen && (d.status === "uploaded" || d.status === "verified") && rejecting !== d.id && (
            <Button size="sm" variant="ghost" onClick={() => { setRejecting(d.id); setRejectReason(""); }}>
              Reject
            </Button>
          )}
          {rejecting === d.id && (
            <span className="flex items-center gap-2">
              <input
                className="input"
                aria-label={`Reason for rejecting ${d.label}`}
                value={rejectReason}
                maxLength={500}
                onChange={(e) => setRejectReason(e.target.value)}
              />
              <Button
                size="sm"
                variant="danger"
                disabled={!rejectReason.trim()}
                onClick={() =>
                  void run(() => rejectCandidateDocument(c.id, d.id, rejectReason.trim())).then((ok) => ok && setRejecting(null))
                }
              >
                Reject document
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setRejecting(null)}>
                Cancel
              </Button>
            </span>
          )}
          {c.can_edit && d.status !== "verified" && (
            <label className="btn btn-sm">
              Upload
              <input
                type="file"
                className="sr-only"
                aria-label={`Upload ${d.label}`}
                accept=".pdf,.jpg,.jpeg,.png,.docx"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  e.target.value = "";
                  if (file) void run(() => uploadCandidateDocument(c.id, d.id, file));
                }}
              />
            </label>
          )}
        </div>
      ),
    },
  ];

  const taskColumns: DataTableColumn<CandidateTask>[] = [
    { key: "title", header: "Task", render: (t) => t.title },
    { key: "owner", header: "Owner", render: (t) => OWNER_ROLE_LABELS[t.owner_role] },
    { key: "due", header: "Due", render: (t) => formatDate(t.due_date) },
    { key: "blocks", header: "Blocks conversion", render: (t) => (t.blocks_conversion ? "Yes" : "No") },
    {
      key: "status",
      header: "Status",
      render: (t) =>
        t.can_update ? (
          <Select
            aria-label={`Status of ${t.title}`}
            value={t.status}
            onChange={(e) =>
              void setOnboardingTaskStatus(t.id, e.target.value as TaskStatus)
                .then(() => queryClient.invalidateQueries({ queryKey: ["onboarding"] }))
                .catch((err) => setActionError(parseApiError(err).message))
            }
          >
            {TASK_STATUSES.map((s) => (
              <option key={s} value={s}>
                {TASK_STATUS_LABELS[s]}
              </option>
            ))}
          </Select>
        ) : (
          TASK_STATUS_LABELS[t.status]
        ),
    },
  ];

  const inviteColumns: DataTableColumn<Invite>[] = [
    { key: "created", header: "Created", render: (i) => formatDateTime(i.created_at) },
    { key: "kind", header: "Kind", render: (i) => (i.is_reinvite ? "Re-invite" : "Invite") },
    { key: "status", header: "Status", render: (i) => INVITE_STATUS_LABELS[i.status] },
    {
      key: "when",
      header: "Sent / goes on",
      render: (i) => (i.sent_at ? formatDateTime(i.sent_at) : formatDate(i.scheduled_for)),
    },
    { key: "template", header: "Template", render: (i) => i.template_name ?? "—" },
    { key: "failure", header: "Failure", render: (i) => i.failure_reason ?? "—" },
    {
      key: "actions",
      header: "",
      render: (i) =>
        canCancelInvites && i.status === "scheduled" ? (
          <Button size="sm" variant="ghost" onClick={() => setCancelling(i)}>
            Cancel invite
          </Button>
        ) : null,
    },
  ];

  const withBuddy = config.data?.buddy_rule === "hr_picks";

  return (
    <div className="flex flex-col gap-4">
      <OnboardingNav />
      <PageHeader
        title={c.full_name}
        description={CANDIDATE_STATUS_LABELS[c.status] + (c.withdrawn_reason ? `: ${c.withdrawn_reason}` : "")}
        actions={
          <>
            {c.can_edit && !editing && (
              <Button size="sm" onClick={() => setEditing(true)}>
                Edit
              </Button>
            )}
            {c.can_invite && (
              <Button size="sm" variant="primary" onClick={() => setInviting(true)}>
                {c.invite_count > 0 ? "Re-invite" : "Invite"}
              </Button>
            )}
            {c.can_edit && !withdrawing && (
              <Button size="sm" variant="danger" onClick={() => setWithdrawing(true)}>
                Withdraw
              </Button>
            )}
          </>
        }
      />
      {actionError && (
        <p role="alert" className="m-0 rounded-control bg-danger-bg px-3 py-2 text-caption text-danger">
          {actionError}
        </p>
      )}
      {inviteResult && <InviteResultsPanel result={inviteResult} onClose={() => setInviteResult(null)} />}

      {withdrawing && (
        <Card title="Withdraw this candidate" description="They will not join. The record is kept with the reason.">
          <label htmlFor="withdraw-reason" className="text-label">
            Reason (required)
          </label>
          <textarea
            id="withdraw-reason"
            className="input"
            value={withdrawReason}
            maxLength={500}
            onChange={(e) => setWithdrawReason(e.target.value)}
          />
          <div className="flex gap-2 justify-end">
            <Button variant="ghost" onClick={() => setWithdrawing(false)}>
              Cancel
            </Button>
            <Button
              variant="danger"
              disabled={!withdrawReason.trim()}
              onClick={() =>
                void run(() => withdrawCandidate(c.id, withdrawReason.trim())).then((ok) => ok && setWithdrawing(false))
              }
            >
              Withdraw candidate
            </Button>
          </div>
        </Card>
      )}

      <Card title="Details">
        {editing ? (
          <CandidateForm
            candidate={c}
            withBuddy={withBuddy}
            submitLabel="Save"
            onCancel={() => setEditing(false)}
            onSubmit={async (input) => {
              apply(await updateCandidate(c.id, input));
              setEditing(false);
            }}
          />
        ) : (
          <dl className="grid grid-cols-1 sm:grid-cols-3 gap-3 m-0">
            <Field label="Personal email" value={c.email} />
            <Field label="Work email" value={c.work_email} />
            <Field label="Phone" value={c.phone} />
            <Field label="Joining date" value={formatDate(c.joining_date)} />
            <Field label="Role" value={c.position} />
            <Field label="Department" value={c.department_name} />
            <Field label="Location" value={c.location_name} />
            <Field label="Reporting manager" value={c.reporting_manager_name} />
            {(withBuddy || c.buddy_name) && <Field label="Buddy" value={c.buddy_name} />}
          </dl>
        )}
      </Card>

      <Card title="Invites" description="Each re-invite sends a fresh link; the earlier link stops working.">
        <dl className="grid grid-cols-1 sm:grid-cols-4 gap-3 m-0">
          <Field label="Times invited" value={String(c.invite_count)} />
          <Field label="Last invited" value={formatDateTime(c.last_invited_at)} />
          <Field label="Next scheduled invite" value={formatDate(c.scheduled_invite_on)} />
          <Field label="Link valid until" value={formatDateTime(c.invite_link_expires_at)} />
        </dl>
        <DataTable columns={inviteColumns} rows={c.invites} rowKey={(i) => i.id} emptyTitle="Not invited yet" />
      </Card>

      {Object.keys(c.details).length > 0 && (
        <Card title="What the candidate filled in" description={c.details_submitted_at ? `Submitted ${formatDateTime(c.details_submitted_at)}` : undefined}>
          <dl className="grid grid-cols-1 sm:grid-cols-3 gap-3 m-0">
            {Object.entries(c.details).map(([k, v]) => (
              <Field key={k} label={c.detail_fields[k] ?? k} value={v} />
            ))}
          </dl>
        </Card>
      )}

      <Card
        title="Documents"
        description={`${c.documents_verified} of ${c.documents_mandatory} mandatory documents verified.`}
      >
        <DataTable columns={docColumns} rows={c.documents} rowKey={(d) => d.id} emptyTitle="No documents asked for" />
      </Card>

      <Card title="Tasks" description={`${c.tasks_open} open.`}>
        <DataTable columns={taskColumns} rows={c.tasks} rowKey={(t) => t.id} emptyTitle="No tasks yet" />
      </Card>

      <Card title="Conversion to employee">
        {converted && (
          <p role="status" className="m-0">
            Converted: employee {converted.employee_code}. The account invitation went to {converted.activation_sent_to}.
          </p>
        )}
        {c.status === "converted" ? (
          <p className="m-0">
            Converted {formatDateTime(c.converted_at)}.{" "}
            {c.employee_id && <Link to={`/employees/${c.employee_id}`}>Open the employee record</Link>}
          </p>
        ) : (
          <>
            {c.conversion.opens_on && <p className="m-0">Conversion opens on {formatDate(c.conversion.opens_on)}.</p>}
            {c.conversion.blockers.length > 0 && (
              <div>
                <p className="m-0 font-semibold">Not yet:</p>
                <ul aria-label="What blocks conversion" className="m-0">
                  {c.conversion.blockers.map((b) => (
                    <li key={b}>{b}</li>
                  ))}
                </ul>
              </div>
            )}
            {c.conversion.warnings.length > 0 && !convertWarnings && (
              <div>
                <p className="m-0 font-semibold">Worth checking:</p>
                <ul aria-label="Conversion warnings" className="m-0">
                  {c.conversion.warnings.map((w) => (
                    <li key={w}>{w}</li>
                  ))}
                </ul>
              </div>
            )}
            {convertWarnings && (
              <div role="alertdialog" aria-label="Confirm conversion" className="flex flex-col gap-2">
                <p className="m-0 font-semibold">Convert anyway? The company's settings ask you to confirm:</p>
                <ul className="m-0">
                  {convertWarnings.map((w) => (
                    <li key={w}>{w}</li>
                  ))}
                </ul>
                <div className="flex gap-2">
                  <Button variant="ghost" onClick={() => setConvertWarnings(null)} disabled={converting}>
                    Cancel
                  </Button>
                  <Button variant="primary" onClick={() => void convert(true)} disabled={converting}>
                    Convert anyway
                  </Button>
                </div>
              </div>
            )}
            {c.conversion.allowed && c.can_edit && !convertWarnings && (
              <div>
                <Button variant="primary" onClick={() => void convert(false)} disabled={converting}>
                  {converting ? "Converting…" : "Convert to employee"}
                </Button>
              </div>
            )}
          </>
        )}
      </Card>

      {inviting && (
        <InviteDialog
          candidates={[{ id: c.id, full_name: c.full_name }]}
          onClose={() => setInviting(false)}
          onDone={(res) => {
            setInviting(false);
            setInviteResult(res);
            void queryClient.invalidateQueries({ queryKey: ["onboarding"] });
          }}
        />
      )}
      <ConfirmDialog
        open={cancelling !== null}
        title="Cancel invite"
        message={`Cancel the invite to ${cancelling?.candidate_name ?? ""} scheduled for ${formatDate(cancelling?.scheduled_for)}? It will not be sent.`}
        confirmLabel="Cancel invite"
        danger
        onConfirm={() => {
          const target = cancelling;
          setCancelling(null);
          if (target)
            void cancelInvite(target.id)
              .then(() => queryClient.invalidateQueries({ queryKey: ["onboarding"] }))
              .catch((err) => setActionError(parseApiError(err).message));
        }}
        onCancel={() => setCancelling(null)}
      />
    </div>
  );
}
