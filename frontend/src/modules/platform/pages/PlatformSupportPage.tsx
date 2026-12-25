import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Card, DataTable, Drawer, EmptyState, FormRow, PageHeader, Select, type DataTableColumn } from "../../../shared/ui";
import { parseApiError } from "../../../shared/api/errors";
import { formatDateTime } from "../../../shared/utils/date";
import { listCompanies } from "../../identity/api";
import { StatusBadge } from "../../settings/support/SupportPage";
import {
  getPlatformTicket,
  getSupportConfig,
  listPlatformTickets,
  previewSupportTemplate,
  removeSupportOverride,
  replyAsSupport,
  retryPlatformTicket,
  setPlatformTicketStatus,
  setSupportConfig,
  setSupportOverride,
  STATUS_LABELS,
  type DeliveryStatus,
  type PlatformTicket,
  type SupportConfig,
  type SupportDestination,
  type SupportDestinationInput,
  type TicketStatus,
} from "../supportApi";

const CONFIG_KEY = ["platform", "support", "config"] as const;
const TICKETS_KEY = ["platform", "support", "tickets"] as const;
const FIELD = "w-full rounded-md border border-border bg-surface px-3 py-2 text-body text-text-primary focus:outline-none focus:ring-2 focus:ring-primary/20 focus:border-primary";

/**
 * `/admin/support` (package 19, S48–S50, S52): the super admin decides where every
 * company's tickets go and what the message says, overrides it for a company on another
 * plan, and works the desk — including tickets whose send failed. A company user never
 * reaches this screen (the route and its API are super admin only).
 */
export function PlatformSupportPage() {
  const config = useQuery({ queryKey: CONFIG_KEY, queryFn: getSupportConfig });
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        description="Where company tickets go, the message template, and the ticket desk. Companies never see these addresses."
      />
      {config.isLoading && <div className="h-40 animate-pulse rounded-card bg-surface-subtle" aria-busy="true" aria-label="Loading support settings" />}
      {config.isError && (
        <div role="alert" className="flex flex-wrap items-center gap-3 rounded-card border border-danger/30 bg-danger-bg p-4">
          <p className="m-0 flex-1 text-body text-danger">Support settings could not be loaded. {parseApiError(config.error).message}</p>
          <Button size="sm" variant="secondary" onClick={() => config.refetch()}>
            Try again
          </Button>
        </div>
      )}
      {config.data && (
        <>
          <DestinationCard config={config.data} />
          <OverridesCard config={config.data} />
        </>
      )}
      <TicketDesk />
    </div>
  );
}

function toInput(d: SupportDestination | null): SupportDestinationInput {
  return {
    email: d?.email ?? "",
    phone: d?.phone ?? "",
    subject_template: d?.subject_template ?? "",
    body_template: d?.body_template ?? "",
  };
}

function DestinationForm({
  initial,
  config,
  saveLabel,
  onSave,
  busy,
  idPrefix,
}: {
  initial: SupportDestinationInput;
  config: SupportConfig;
  saveLabel: string;
  onSave: (v: SupportDestinationInput) => void;
  busy: boolean;
  idPrefix: string;
}) {
  const [v, setV] = useState(initial);
  const [preview, setPreview] = useState<{ subject: string; body: string } | null>(null);
  const set = (k: keyof SupportDestinationInput, value: string) => setV((cur) => ({ ...cur, [k]: value }));

  useEffect(() => {
    let alive = true;
    const timer = window.setTimeout(() => {
      previewSupportTemplate(v.subject_template ?? "", v.body_template ?? "")
        .then((p) => alive && setPreview(p))
        .catch(() => alive && setPreview(null));
    }, 250);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [v.subject_template, v.body_template]);

  return (
    <form
      className="grid grid-cols-1 gap-4 lg:grid-cols-2"
      onSubmit={(e) => {
        e.preventDefault();
        onSave(v);
      }}
    >
      <FormRow label="Support email" htmlFor={`${idPrefix}-email`} helpText="Every ticket is emailed here.">
        <input id={`${idPrefix}-email`} type="email" className={FIELD} value={v.email ?? ""} onChange={(e) => set("email", e.target.value)} />
      </FormRow>
      <FormRow label="Support phone or channel" htmlFor={`${idPrefix}-phone`} helpText="Kept for your team; companies never see it.">
        <input id={`${idPrefix}-phone`} className={FIELD} value={v.phone ?? ""} onChange={(e) => set("phone", e.target.value)} />
      </FormRow>
      <FormRow label="Message subject" htmlFor={`${idPrefix}-subject`} helpText={`Empty uses: ${config.default_subject}`}>
        <input id={`${idPrefix}-subject`} className={FIELD} value={v.subject_template ?? ""} onChange={(e) => set("subject_template", e.target.value)} />
      </FormRow>
      <div className="lg:row-span-2">
        <FormRow label="Message body" htmlFor={`${idPrefix}-body`} helpText="Empty uses the standard message.">
          <textarea id={`${idPrefix}-body`} rows={7} className={FIELD} value={v.body_template ?? ""} onChange={(e) => set("body_template", e.target.value)} placeholder={config.default_body} />
        </FormRow>
      </div>
      <div className="flex flex-col gap-1">
        <p className="m-0 text-caption font-semibold text-text-secondary">Placeholders</p>
        <ul className="m-0 flex list-none flex-wrap gap-2 p-0">
          {config.placeholders.map((p) => (
            <li key={p.name} title={p.description} className="rounded-control bg-surface-subtle px-2 py-0.5 font-mono text-caption text-text-primary">
              {`{{ ${p.name} }}`}
            </li>
          ))}
        </ul>
        <p className="m-0 text-caption text-text-muted">Anything else in double braces is left out of the message.</p>
      </div>
      {preview && (
        <section aria-label="Message preview" className="rounded-card border border-border bg-surface-subtle p-3 lg:col-span-2">
          <p className="m-0 text-caption text-text-muted">Preview with a sample ticket</p>
          <p className="m-0 mt-1 text-body font-semibold text-text-primary">{preview.subject}</p>
          <pre className="m-0 mt-1 whitespace-pre-wrap font-sans text-body text-text-primary">{preview.body}</pre>
        </section>
      )}
      <div className="flex justify-end lg:col-span-2">
        <Button type="submit" disabled={busy}>
          {busy ? "Saving…" : saveLabel}
        </Button>
      </div>
    </form>
  );
}

function DestinationCard({ config }: { config: SupportConfig }) {
  const queryClient = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: (v: SupportDestinationInput) => setSupportConfig(v),
    onSuccess: (c) => {
      queryClient.setQueryData(CONFIG_KEY, c);
      setError(null);
    },
    onError: (e) => setError(parseApiError(e).message),
  });
  return (
    <Card title="Every company" description="Where tickets go unless a company has its own override.">
      <DestinationForm idPrefix="pf" initial={toInput(config.platform)} config={config} saveLabel="Save for every company" onSave={(v) => save.mutate(v)} busy={save.isPending} />
      {error && (
        <p role="alert" className="m-0 mt-2 text-caption text-danger">
          {error}
        </p>
      )}
      {save.isSuccess && !error && <p className="m-0 mt-2 text-caption text-success">Saved. New tickets from every company use this.</p>}
    </Card>
  );
}

function OverridesCard({ config }: { config: SupportConfig }) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState<{ companyId: string; name: string; initial: SupportDestinationInput } | null>(null);
  const [companyId, setCompanyId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const companies = useQuery({ queryKey: ["platform", "companies", "all"], queryFn: () => listCompanies({ status: "active", limit: 100 }) });
  const save = useMutation({
    mutationFn: (v: SupportDestinationInput) => setSupportOverride(editing!.companyId, v),
    onSuccess: (c) => {
      queryClient.setQueryData(CONFIG_KEY, c);
      setEditing(null);
      setError(null);
    },
    onError: (e) => setError(parseApiError(e).message),
  });
  const remove = useMutation({
    mutationFn: (id: string) => removeSupportOverride(id),
    onSuccess: (c) => queryClient.setQueryData(CONFIG_KEY, c),
    onError: (e) => setError(parseApiError(e).message),
  });
  const taken = new Set(config.overrides.map((o) => o.company_id));
  const choices = (companies.data?.items ?? []).filter((c) => !taken.has(c.id));

  return (
    <Card title="Company overrides" description="For a company on a different support plan. Fields left empty use the setting above.">
      {config.overrides.length === 0 ? (
        <EmptyState title="No overrides" description="Every company's tickets go to the address above." />
      ) : (
        <ul className="m-0 flex list-none flex-col gap-2 p-0">
          {config.overrides.map((o) => (
            <li key={o.company_id} className="flex flex-wrap items-center gap-3 rounded-control border border-border px-3 py-2">
              <span className="flex-1 text-body font-medium text-text-primary">{o.company_name}</span>
              <span className="text-caption text-text-secondary">{o.email ?? "platform email"}</span>
              <Button size="sm" variant="secondary" onClick={() => setEditing({ companyId: o.company_id!, name: o.company_name ?? "", initial: toInput(o) })}>
                Edit
              </Button>
              <Button size="sm" variant="secondary" disabled={remove.isPending} onClick={() => remove.mutate(o.company_id!)}>
                Remove
              </Button>
            </li>
          ))}
        </ul>
      )}
      <div className="mt-3 flex flex-wrap items-end gap-2">
        <div className="min-w-[16rem]">
          <FormRow label="Add an override for" htmlFor="ov-company">
            <Select id="ov-company" value={companyId} onChange={(e) => setCompanyId(e.target.value)}>
              <option value="">{companies.isLoading ? "Loading companies…" : "Choose a company"}</option>
              {choices.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </Select>
          </FormRow>
        </div>
        <Button
          variant="secondary"
          disabled={!companyId}
          onClick={() => {
            const c = choices.find((x) => x.id === companyId);
            setEditing({ companyId, name: c?.name ?? "", initial: toInput(null) });
            setCompanyId("");
          }}
        >
          Add override
        </Button>
      </div>
      {error && (
        <p role="alert" className="m-0 mt-2 text-caption text-danger">
          {error}
        </p>
      )}
      {editing && (
        <Drawer open onClose={() => setEditing(null)} title={`Support for ${editing.name}`} description="Only for this company. Empty fields use the platform setting.">
          <DestinationForm idPrefix="ov" initial={editing.initial} config={config} saveLabel="Save override" onSave={(v) => save.mutate(v)} busy={save.isPending} />
        </Drawer>
      )}
    </Card>
  );
}

const DELIVERY_LABELS: Record<DeliveryStatus, string> = { pending: "Waiting to send", sent: "Sent", failed: "Send failed" };

function TicketDesk() {
  const [filter, setFilter] = useState<DeliveryStatus | "">("");
  const [openId, setOpenId] = useState<string | null>(null);
  const tickets = useQuery({
    queryKey: [...TICKETS_KEY, filter],
    queryFn: () => listPlatformTickets(filter ? { delivery_status: filter } : {}),
  });
  const columns: DataTableColumn<PlatformTicket>[] = [
    { key: "company", header: "Company", render: (t) => t.company_name },
    { key: "reference", header: "Ticket", render: (t) => t.reference },
    { key: "subject", header: "Subject", render: (t) => t.subject },
    { key: "status", header: "Status", render: (t) => <StatusBadge status={t.status} /> },
    {
      key: "delivery",
      header: "Delivery",
      render: (t) => (
        <span className={t.delivery_status === "failed" ? "text-danger" : "text-text-secondary"}>
          {DELIVERY_LABELS[t.delivery_status]}
          {t.delivery_status !== "sent" ? ` · ${t.delivery_attempts} tries` : ""}
        </span>
      ),
    },
    { key: "created", header: "Raised", render: (t) => formatDateTime(t.created_at) },
  ];
  return (
    <Card
      title="Ticket desk"
      description="Every company's tickets. A ticket whose send failed is kept and retried every ten minutes."
      actions={
        <Select aria-label="Delivery" value={filter} onChange={(e) => setFilter(e.target.value as DeliveryStatus | "")} className="w-48">
          <option value="">All tickets</option>
          <option value="failed">Send failed</option>
          <option value="pending">Waiting to send</option>
          <option value="sent">Sent</option>
        </Select>
      }
    >
      {tickets.isLoading && <div className="h-24 animate-pulse rounded-card bg-surface-subtle" aria-busy="true" aria-label="Loading tickets" />}
      {tickets.isError && (
        <div role="alert" className="flex flex-wrap items-center gap-3">
          <p className="m-0 flex-1 text-body text-danger">Tickets could not be loaded. {parseApiError(tickets.error).message}</p>
          <Button size="sm" variant="secondary" onClick={() => tickets.refetch()}>
            Try again
          </Button>
        </div>
      )}
      {tickets.data && (
        <DataTable<PlatformTicket>
          columns={columns}
          rows={tickets.data}
          rowKey={(t) => t.id}
          onRowClick={(t) => setOpenId(t.id)}
          emptyTitle={filter === "failed" ? "No failed sends" : "No tickets"}
          emptyDescription="Tickets companies raise appear here."
        />
      )}
      {openId && <DeskDrawer id={openId} onClose={() => setOpenId(null)} />}
    </Card>
  );
}

function DeskDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const queryClient = useQueryClient();
  const key = ["platform", "support", "ticket", id];
  const ticket = useQuery({ queryKey: key, queryFn: () => getPlatformTicket(id) });
  const [body, setBody] = useState("");
  const [error, setError] = useState<string | null>(null);
  const done = (t: Awaited<ReturnType<typeof getPlatformTicket>>) => {
    queryClient.setQueryData(key, t);
    void queryClient.invalidateQueries({ queryKey: TICKETS_KEY });
    setError(null);
  };
  const fail = (e: unknown) => setError(parseApiError(e).message);
  const reply = useMutation({ mutationFn: () => replyAsSupport(id, body.trim()), onSuccess: (t) => (done(t), setBody("")), onError: fail });
  const status = useMutation({ mutationFn: (s: TicketStatus) => setPlatformTicketStatus(id, s), onSuccess: done, onError: fail });
  const retry = useMutation({ mutationFn: () => retryPlatformTicket(id), onSuccess: done, onError: fail });
  const t = ticket.data;

  return (
    <Drawer open onClose={onClose} title={t ? `${t.company_name} · ${t.reference}` : "Ticket"} description={t?.subject}>
      {ticket.isLoading && <div className="h-24 animate-pulse rounded-card bg-surface-subtle" aria-busy="true" aria-label="Loading ticket" />}
      {t && (
        <div className="flex flex-col gap-4">
          <div className="flex flex-wrap items-end gap-3">
            <FormRow label="Status" htmlFor="desk-status">
              <Select id="desk-status" value={t.status} onChange={(e) => status.mutate(e.target.value as TicketStatus)}>
                {(Object.keys(STATUS_LABELS) as TicketStatus[]).map((s) => (
                  <option key={s} value={s}>
                    {STATUS_LABELS[s]}
                  </option>
                ))}
              </Select>
            </FormRow>
            <span className={`text-caption ${t.delivery_status === "failed" ? "text-danger" : "text-text-secondary"}`}>
              {DELIVERY_LABELS[t.delivery_status]}
              {t.delivery_error ? ` — ${t.delivery_error}` : ""}
            </span>
            {t.delivery_status !== "sent" && (
              <Button size="sm" variant="secondary" disabled={retry.isPending} onClick={() => retry.mutate()}>
                {retry.isPending ? "Sending…" : "Send now"}
              </Button>
            )}
          </div>
          <section aria-label="Description" className="rounded-card border border-border bg-surface-subtle p-3">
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
          {t.messages.map((m) => (
            <div key={m.id} className={`rounded-card border p-3 ${m.side === "support" ? "border-accent/30 bg-accent-bg" : "border-border bg-surface"}`}>
              <p className="m-0 text-caption text-text-muted">
                {m.side === "support" ? "Support" : (m.author ?? "Company")} · {formatDateTime(m.created_at)}
              </p>
              <p className="m-0 mt-1 whitespace-pre-wrap text-body text-text-primary">{m.body}</p>
            </div>
          ))}
          {t.status !== "closed" && (
            <form
              className="flex flex-col gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                if (body.trim()) reply.mutate();
              }}
            >
              <FormRow label="Reply to the company" htmlFor="desk-reply">
                <textarea id="desk-reply" rows={3} className={FIELD} value={body} onChange={(e) => setBody(e.target.value)} />
              </FormRow>
              <div className="flex justify-end">
                <Button type="submit" disabled={!body.trim() || reply.isPending}>
                  {reply.isPending ? "Sending…" : "Send reply"}
                </Button>
              </div>
            </form>
          )}
          {error && (
            <p role="alert" className="m-0 text-caption text-danger">
              {error}
            </p>
          )}
        </div>
      )}
    </Drawer>
  );
}
