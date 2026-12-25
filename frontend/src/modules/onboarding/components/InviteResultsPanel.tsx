import { Button, Card, DataTable, type DataTableColumn } from "../../../shared/ui";
import { formatDate } from "../../../shared/utils/date";
import type { InviteBatchResult, InviteOutcome, InviteRowResult } from "../api";

/**
 * Package 21 (O12): the outcome of an invite, one line per candidate, never one toast.
 * Every count here is the server's (Rule 13); a partial failure reads as one.
 */

const OUTCOME_LABELS: Record<InviteOutcome, string> = {
  sent: "Sent",
  scheduled: "Scheduled",
  failed: "Failed",
  skipped: "Skipped",
};

const COLUMNS: DataTableColumn<InviteRowResult>[] = [
  { key: "candidate", header: "Candidate", render: (r) => r.candidate_name ?? "Unknown candidate" },
  { key: "outcome", header: "Outcome", render: (r) => OUTCOME_LABELS[r.outcome] },
  { key: "reason", header: "Reason", render: (r) => r.reason ?? "—" },
  {
    key: "when",
    header: "Goes on",
    render: (r) => formatDate(r.scheduled_for),
  },
  { key: "count", header: "Times invited", render: (r) => (r.invite_count ?? "—").toString() },
];

export function InviteResultsPanel({ result, onClose }: { result: InviteBatchResult; onClose: () => void }) {
  const partial = result.failed > 0 || result.skipped > 0;
  return (
    <section role="region" aria-label="Invite results">
      <Card
        title={partial ? "Some invites did not go" : "Invites done"}
        description={`Of ${result.requested} requested: ${result.sent} sent, ${result.scheduled} scheduled, ${result.failed} failed, ${result.skipped} skipped.`}
        actions={
          <Button size="sm" variant="ghost" onClick={onClose}>
            Close
          </Button>
        }
      >
        <DataTable columns={COLUMNS} rows={result.results} rowKey={(r) => r.candidate_id} emptyTitle="No candidates" />
      </Card>
    </section>
  );
}
