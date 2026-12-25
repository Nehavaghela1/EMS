import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Card, DataTable, Drawer, EmptyState, FormRow, PageHeader, Select, type DataTableColumn } from "../../../shared/ui";
import { parseApiError } from "../../../shared/api/errors";
import { useCan } from "../../../app/useCan";
import { SavedViews } from "../../../shared/components/SavedViews";
import {
  applyViewColumns,
  applyViewCriteria,
  cellText,
  viewColumnsOf,
  type AppliedView,
} from "../../../shared/components/savedViewRules";
import { formatDateTime } from "../../../shared/utils/date";
import {
  getSupportTicket,
  listSupportCategories,
  listSupportTickets,
  raiseSupportTicket,
  replyToSupportTicket,
  STATUS_LABELS,
  type SupportTicket,
} from "../../platform/supportApi";

const TICKETS_KEY = ["support", "tickets"] as const;
const FIELD = "w-full rounded-md border border-border bg-surface px-3 py-2 text-body text-text-primary focus:outline-none focus:ring-2 focus:ring-primary/20 focus:border-primary";

/**
 * `/settings/support` (package 19, S46, S47, S51): raise a ticket to the product's
 * support team and follow its thread. Where a ticket goes is the platform's business:
 * this screen shows no email and no phone number, and the server sends none.
 */
export function SupportPage() {
  const canRaise = useCan("platform.support", "operate", "company");
  const [openId, setOpenId] = useState<string | null>(null);
  const [view, setView] = useState<AppliedView | null>(null);
  const tickets = useQuery({ queryKey: TICKETS_KEY, queryFn: listSupportTickets });

  const columns: DataTableColumn<SupportTicket>[] = [
    { key: "reference", header: "Ticket", render: (t) => <span className="font-medium">{t.reference}</span> },
    { key: "subject", header: "Subject", render: (t) => t.subject },
    { key: "category", header: "Category", render: (t) => t.category_label },
    { key: "status", header: "Status", render: (t) => <StatusBadge status={t.status} /> },
    { key: "raised_by", header: "Raised by", render: (t) => t.raised_by ?? "—" },
    { key: "updated_at", header: "Last update", render: (t) => formatDateTime(t.updated_at) },
  ];

  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Support" description="Raise a ticket to our support team and follow their replies here." />
      {canRaise && <RaiseTicket onRaised={(id) => setOpenId(id)} />}

      <Card title="Your tickets" description="Every ticket your company has raised, newest first.">
        {tickets.isLoading && (
          <div className="flex flex-col gap-2" aria-busy="true" aria-label="Loading tickets">
            {[0, 1, 2].map((i) => (
              <div key={i} className="h-10 animate-pulse rounded-control bg-surface-subtle" />
            ))}
          </div>
        )}
        {tickets.isError && (
          <div role="alert" className="flex flex-wrap items-center gap-3 rounded-card border border-danger/30 bg-danger-bg p-4">
            <p className="m-0 flex-1 text-body text-danger">Tickets could not be loaded. {parseApiError(tickets.error).message}</p>
            <Button size="sm" variant="secondary" onClick={() => tickets.refetch()}>
              Try again
            </Button>
          </div>
        )}
        {tickets.data && tickets.data.length === 0 && (
          <EmptyState title="No tickets yet" description="When you raise a ticket it appears here with its status and replies." />
        )}
        {tickets.data && tickets.data.length > 0 && (
          <div className="flex flex-col gap-3">
            <SavedViews entity="support_tickets" columns={viewColumnsOf(columns)} onChange={setView} />
            <DataTable<SupportTicket>
              columns={applyViewColumns(columns, view)}
              rows={applyViewCriteria(tickets.data, view, cellText(columns))}
              rowKey={(t) => t.id}
              onRowClick={(t) => setOpenId(t.id)}
            />
          </div>
        )}
      </Card>

      {openId && <TicketDrawer id={openId} canReply={canRaise} onClose={() => setOpenId(null)} />}
    </div>
  );
}

export function StatusBadge({ status }: { status: SupportTicket["status"] }) {
  const tone =
    status === "resolved" || status === "closed"
      ? "bg-surface-subtle text-text-secondary"
      : status === "waiting_on_company"
        ? "bg-warning-bg text-warning"
        : "bg-accent-bg text-accent";
  return <span className={`rounded-full px-2 py-0.5 text-caption font-medium ${tone}`}>{STATUS_LABELS[status]}</span>;
}

function RaiseTicket({ onRaised }: { onRaised: (id: string) => void }) {
  const queryClient = useQueryClient();
  const categories = useQuery({ queryKey: ["support", "categories"], queryFn: listSupportCategories });
  const [subject, setSubject] = useState("");
  const [description, setDescription] = useState("");
  const [category, setCategory] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [inputKey, setInputKey] = useState(0);

  const raise = useMutation({
    mutationFn: () => raiseSupportTicket({ subject: subject.trim(), description: description.trim(), category, files }),
    onSuccess: (ticket) => {
      setSubject("");
      setDescription("");
      setCategory("");
      setFiles([]);
      setInputKey((k) => k + 1);
      setError(null);
      void queryClient.invalidateQueries({ queryKey: TICKETS_KEY });
      onRaised(ticket.id);
    },
    onError: (e) => setError(parseApiError(e).message),
  });

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!subject.trim() || !description.trim() || !category) {
      setError("Fill in the subject, the category and what happened.");
      return;
    }
    raise.mutate();
  }

  return (
    <Card title="Raise a ticket" description="Tell us what went wrong. We reply here, in the ticket's thread.">
      <form className="grid grid-cols-1 gap-4 md:grid-cols-2" onSubmit={submit} aria-label="Raise a ticket">
        <FormRow label="Subject" htmlFor="sp-subject" required>
          <input id="sp-subject" className={FIELD} maxLength={200} value={subject} onChange={(e) => setSubject(e.target.value)} />
        </FormRow>
        <FormRow label="Category" htmlFor="sp-category" required>
          <Select id="sp-category" value={category} onChange={(e) => setCategory(e.target.value)} disabled={!categories.data}>
            <option value="">{categories.isLoading ? "Loading…" : "Choose a category"}</option>
            {(categories.data ?? []).map((c) => (
              <option key={c.key} value={c.key}>
                {c.label}
              </option>
            ))}
          </Select>
        </FormRow>
        <div className="md:col-span-2">
          <FormRow label="What happened" htmlFor="sp-description" required helpText="Do not include passwords or bank numbers: they are removed before the ticket is sent.">
            <textarea id="sp-description" className={FIELD} rows={5} maxLength={10000} value={description} onChange={(e) => setDescription(e.target.value)} />
          </FormRow>
        </div>
        <div className="md:col-span-2">
          <FormRow label="Attachments" htmlFor="sp-files" helpText="Up to 5 files, 10 MB each: PDF, JPG, PNG or DOCX.">
            <input
              key={inputKey}
              id="sp-files"
              type="file"
              multiple
              accept=".pdf,.jpg,.jpeg,.png,.docx"
              onChange={(e) => setFiles(Array.from(e.target.files ?? []))}
              className="text-body"
            />
          </FormRow>
        </div>
        {error && (
          <p role="alert" className="m-0 rounded-control bg-danger-bg px-3 py-2 text-caption text-danger md:col-span-2">
            {error}
          </p>
        )}
        <div className="flex justify-end md:col-span-2">
          <Button type="submit" disabled={raise.isPending}>
            {raise.isPending ? "Sending…" : "Raise ticket"}
          </Button>
        </div>
      </form>
    </Card>
  );
}

function TicketDrawer({ id, canReply, onClose }: { id: string; canReply: boolean; onClose: () => void }) {
  const queryClient = useQueryClient();
  const ticket = useQuery({ queryKey: [...TICKETS_KEY, id], queryFn: () => getSupportTicket(id) });
  const [body, setBody] = useState("");
  const [error, setError] = useState<string | null>(null);
  const reply = useMutation({
    mutationFn: () => replyToSupportTicket(id, body.trim()),
    onSuccess: (t) => {
      queryClient.setQueryData([...TICKETS_KEY, id], t);
      void queryClient.invalidateQueries({ queryKey: TICKETS_KEY, exact: true });
      setBody("");
      setError(null);
    },
    onError: (e) => setError(parseApiError(e).message),
  });
  const t = ticket.data;
  const closed = t?.status === "closed";

  return (
    <Drawer open onClose={onClose} title={t ? `${t.reference} · ${t.subject}` : "Ticket"} description={t ? `${t.category_label} · ${STATUS_LABELS[t.status]}` : undefined}>
      {ticket.isLoading && <div className="h-24 animate-pulse rounded-card bg-surface-subtle" aria-busy="true" aria-label="Loading ticket" />}
      {ticket.isError && (
        <p role="alert" className="m-0 text-body text-danger">
          The ticket could not be loaded. {parseApiError(ticket.error).message}
        </p>
      )}
      {t && (
        <div className="flex flex-col gap-4">
          <section aria-label="Your description" className="rounded-card border border-border bg-surface-subtle p-3">
            <p className="m-0 text-caption text-text-muted">
              {t.raised_by ?? "Someone"} · {formatDateTime(t.created_at)}
            </p>
            <p className="m-0 mt-1 whitespace-pre-wrap text-body text-text-primary">{t.description}</p>
            {t.attachments.length > 0 && (
              <ul className="m-0 mt-2 list-none p-0 text-caption text-text-secondary">
                {t.attachments.map((a) => (
                  <li key={a.id}>📎 {a.file_name}</li>
                ))}
              </ul>
            )}
          </section>
          <section aria-label="Replies" className="flex flex-col gap-2">
            {t.messages.length === 0 && <p className="m-0 text-caption text-text-muted">No replies yet. Support answers here.</p>}
            {t.messages.map((m) => (
              <div
                key={m.id}
                className={`rounded-card border p-3 ${m.side === "support" ? "border-accent/30 bg-accent-bg" : "border-border bg-surface"}`}
              >
                <p className="m-0 text-caption text-text-muted">
                  {m.side === "support" ? "Support" : (m.author ?? "Your team")} · {formatDateTime(m.created_at)}
                </p>
                <p className="m-0 mt-1 whitespace-pre-wrap text-body text-text-primary">{m.body}</p>
              </div>
            ))}
          </section>
          {canReply && !closed && (
            <form
              className="flex flex-col gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                if (body.trim()) reply.mutate();
              }}
            >
              <FormRow label="Reply" htmlFor="sp-reply">
                <textarea id="sp-reply" className={FIELD} rows={3} maxLength={5000} value={body} onChange={(e) => setBody(e.target.value)} />
              </FormRow>
              {error && (
                <p role="alert" className="m-0 text-caption text-danger">
                  {error}
                </p>
              )}
              <div className="flex justify-end">
                <Button type="submit" disabled={!body.trim() || reply.isPending}>
                  {reply.isPending ? "Sending…" : "Send reply"}
                </Button>
              </div>
            </form>
          )}
          {closed && <p className="m-0 text-caption text-text-muted">This ticket is closed. Raise a new ticket if you still need help.</p>}
        </div>
      )}
    </Drawer>
  );
}
