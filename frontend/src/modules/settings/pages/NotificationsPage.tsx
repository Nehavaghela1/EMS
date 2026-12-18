import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { PageHeader } from "../../../shared/components/PageHeader";
import { Card } from "../../../shared/ui/Card";
import { DataTable, type DataTableColumn } from "../../../shared/ui/DataTable";
import { parseApiError } from "../../../shared/api/errors";
import { listNotificationEvents, saveNotificationSwitches, type NotificationEvent } from "../../platform/api";
import { useCan } from "../../../app/useCan";

/**
 * Notifications (phase 5, package 5.3; API Spec 10.2f). One table grouped by module:
 * the event down the left, the recipients across, a tick box for in-app and for email
 * in each cell the event goes to, and an "edit template" link where it has an email.
 * Everything starts on. One Save, top right.
 */

const RECIPIENTS = ["employee", "manager", "mentor", "approver", "hr"] as const;
const RECIPIENT_LABELS: Record<string, string> = {
  employee: "Employee",
  manager: "Manager",
  mentor: "Mentor",
  approver: "Approver",
  hr: "HR",
};

type Key = string; // `${event}:${recipient}`
type Switch = { in_app: boolean; email: boolean };

export function NotificationsPage() {
  // PUT /notification-events needs configure on platform.notifications_config; editing a
  // template (PUT /templates/{key}) needs configure on platform.templates. Both company.
  const canConfigure = useCan("platform.notifications_config", "configure", "company");
  const canEditTemplates = useCan("platform.templates", "configure", "company");
  const [events, setEvents] = useState<NotificationEvent[] | null>(null);
  const [draft, setDraft] = useState<Record<Key, Switch>>({});
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    listNotificationEvents()
      .then(setEvents)
      .catch((err: unknown) => setError(parseApiError(err).message));
  }, []);

  const modules = useMemo(() => {
    const grouped = new Map<string, NotificationEvent[]>();
    for (const e of events ?? []) grouped.set(e.module, [...(grouped.get(e.module) ?? []), e]);
    return [...grouped.entries()];
  }, [events]);

  const columns = useMemo(
    () => RECIPIENTS.filter((r) => (events ?? []).some((e) => e.switches.some((s) => s.recipient === r))),
    [events],
  );

  function current(event: NotificationEvent, recipient: string): Switch | null {
    const saved = event.switches.find((s) => s.recipient === recipient);
    if (!saved) return null;
    return draft[`${event.key}:${recipient}`] ?? { in_app: saved.in_app, email: saved.email };
  }

  function toggle(event: NotificationEvent, recipient: string, channel: keyof Switch) {
    const saved = event.switches.find((s) => s.recipient === recipient);
    const now = current(event, recipient);
    if (!saved || !now) return;
    const next = { ...now, [channel]: !now[channel] };
    const key = `${event.key}:${recipient}`;
    setStatus(null);
    setDraft((d) => {
      const copy = { ...d };
      if (next.in_app === saved.in_app && next.email === saved.email) delete copy[key];
      else copy[key] = next;
      return copy;
    });
  }

  async function save() {
    setBusy(true);
    setError(null);
    try {
      const changes = Object.entries(draft).map(([key, sw]) => {
        const [event, recipient] = key.split(":");
        return { event, recipient, ...sw };
      });
      setEvents(await saveNotificationSwitches(changes));
      setDraft({});
      setStatus("Notifications saved.");
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  const count = Object.keys(draft).length;

  return (
    <div className="flex flex-col h-full bg-white">
      <div className="sticky top-0 z-10 bg-white border-b border-slate-200">
        <PageHeader
          title="Notifications"
          action={
            canConfigure ? (
              <button
                type="button"
                onClick={save}
                disabled={busy || count === 0}
                className="px-4 py-2 bg-indigo-600 text-white text-sm font-medium rounded-md disabled:opacity-50"
              >
                {busy ? "Saving…" : count ? `Save ${count} change${count > 1 ? "s" : ""}` : "Save"}
              </button>
            ) : undefined
          }
        />
      </div>
      <div className="px-8 py-6 flex-1 overflow-auto">
        {error && (
          <p role="alert" className="mb-4 text-sm text-red-700 border border-red-200 rounded-md px-4 py-3">
            {error}
          </p>
        )}
        {status && (
          <p role="status" className="mb-4 text-sm text-slate-700 border border-slate-200 rounded-md px-4 py-3">
            {status}
          </p>
        )}
        <p className="mb-6 text-sm text-slate-500">
          Who hears about what. Untick to stop a notification for that person, in the app or by email.
        </p>
        {events === null
          ? !error && <p className="text-slate-400">Loading notifications…</p>
          : modules.map(([module, list]) => {
              const tableCols: DataTableColumn<NotificationEvent>[] = [
                {
                  key: "event",
                  header: "Event",
                  render: (event) => <span className="font-normal text-slate-800">{event.label}</span>,
                },
                ...columns.map((r) => ({
                  key: r,
                  header: RECIPIENT_LABELS[r],
                  render: (event: NotificationEvent) => {
                    const sw = current(event, r);
                    if (!sw) return null;
                    if (!canConfigure) {
                      const on = [event.has_in_app && sw.in_app && "In app", event.has_email && sw.email && "Email"].filter(Boolean);
                      return <span className="text-xs text-slate-700">{on.length ? on.join(", ") : "Off"}</span>;
                    }
                    return (
                      <div className="flex flex-col gap-1">
                        {event.has_in_app && (
                          <label className="flex items-center gap-1.5 text-xs text-slate-700">
                            <input
                              type="checkbox"
                              aria-label={`${event.label} — ${RECIPIENT_LABELS[r]} in app`}
                              checked={sw.in_app}
                              onChange={() => toggle(event, r, "in_app")}
                            />
                            In app
                          </label>
                        )}
                        {event.has_email && (
                          <label className="flex items-center gap-1.5 text-xs text-slate-700">
                            <input
                              type="checkbox"
                              aria-label={`${event.label} — ${RECIPIENT_LABELS[r]} email`}
                              checked={sw.email}
                              onChange={() => toggle(event, r, "email")}
                            />
                            Email
                          </label>
                        )}
                      </div>
                    );
                  },
                })),
                {
                  key: "actions",
                  header: "Template",
                  align: "right",
                  render: (event) =>
                    event.email_template && canEditTemplates ? (
                      <Link
                        to={`/settings/templates?key=${encodeURIComponent(event.email_template)}`}
                        className="inline-flex items-center rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                      >
                        Edit template
                      </Link>
                    ) : null,
                },
              ];
              return (
                <Card key={module} title={module} className="mb-6">
                  <DataTable<NotificationEvent>
                    rows={list}
                    columns={tableCols}
                    rowKey={(e) => e.key}
                  />
                </Card>
              );
            })}
      </div>
    </div>
  );
}
