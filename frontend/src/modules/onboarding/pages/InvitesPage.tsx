import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, DataTable, Select, type DataTableColumn } from "../../../shared/ui";
import { ConfirmDialog } from "../../../shared/components/ConfirmDialog";
import { parseApiError } from "../../../shared/api/errors";
import { formatDate, formatDateTime } from "../../../shared/utils/date";
import { useCan } from "../../../app/useCan";
import { cancelInvite, listInvites, type Invite, type InviteStatus } from "../api";
import { OnboardingNav } from "../components/OnboardingNav";

/**
 * Package 21 (O11, O14): every invite the company has sent or scheduled. A scheduled
 * invite can be cancelled before it goes.
 */

const STATUS_LABELS: Record<InviteStatus, string> = {
  scheduled: "Scheduled",
  sent: "Sent",
  failed: "Failed",
  cancelled: "Cancelled",
};
const STATUSES = Object.keys(STATUS_LABELS) as InviteStatus[];

export function InvitesPage() {
  const queryClient = useQueryClient();
  const canCancel = useCan("hr.onboarding_invite", "operate", "company");
  const [status, setStatus] = useState<InviteStatus | "">("");
  const invites = useQuery({
    queryKey: ["onboarding", "invites", status],
    queryFn: () => listInvites(status || undefined),
  });
  const [cancelling, setCancelling] = useState<Invite | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function doCancel() {
    if (!cancelling) return;
    setBusy(true);
    setError(null);
    try {
      await cancelInvite(cancelling.id);
      await queryClient.invalidateQueries({ queryKey: ["onboarding"] });
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
      setCancelling(null);
    }
  }

  const columns: DataTableColumn<Invite>[] = [
    {
      key: "candidate",
      header: "Candidate",
      render: (i) => <Link to={`/employees/onboarding/${i.candidate_id}`}>{i.candidate_name}</Link>,
    },
    { key: "kind", header: "Kind", render: (i) => (i.is_reinvite ? "Re-invite" : "Invite") },
    { key: "status", header: "Status", render: (i) => STATUS_LABELS[i.status] },
    { key: "scheduled", header: "Goes on", render: (i) => formatDate(i.scheduled_for) },
    { key: "sent", header: "Sent", render: (i) => formatDateTime(i.sent_at) },
    { key: "to", header: "Sent to", render: (i) => i.sent_to ?? "—" },
    { key: "template", header: "Template", render: (i) => i.template_name ?? "—" },
    { key: "failure", header: "Failure", render: (i) => i.failure_reason ?? "—" },
    {
      key: "actions",
      header: "",
      render: (i) =>
        canCancel && i.status === "scheduled" ? (
          <Button size="sm" variant="ghost" onClick={() => setCancelling(i)}>
            Cancel invite
          </Button>
        ) : null,
    },
  ];

  return (
    <div className="flex flex-col gap-4">
      <OnboardingNav />
      <section className="card flex flex-col gap-3" aria-label="Invites">
        <div className="flex items-center gap-2">
          <Select aria-label="Invite status" value={status} onChange={(e) => setStatus(e.target.value as InviteStatus | "")} className="w-48">
            <option value="">Every invite</option>
            {STATUSES.map((s) => (
              <option key={s} value={s}>
                {STATUS_LABELS[s]}
              </option>
            ))}
          </Select>
        </div>
        {error && (
          <p role="alert" className="m-0 text-caption text-danger">
            {error}
          </p>
        )}
        {invites.isError ? (
          <p role="alert">{parseApiError(invites.error).message}</p>
        ) : invites.isLoading ? (
          <p aria-busy="true">Loading invites…</p>
        ) : (
          <DataTable columns={columns} rows={invites.data ?? []} rowKey={(i) => i.id} emptyTitle="No invites yet" />
        )}
      </section>
      <ConfirmDialog
        open={cancelling !== null}
        title="Cancel invite"
        message={`Cancel the invite to ${cancelling?.candidate_name ?? ""} scheduled for ${formatDate(cancelling?.scheduled_for)}? It will not be sent.`}
        confirmLabel="Cancel invite"
        danger
        busy={busy}
        onConfirm={() => void doCancel()}
        onCancel={() => setCancelling(null)}
      />
    </div>
  );
}
