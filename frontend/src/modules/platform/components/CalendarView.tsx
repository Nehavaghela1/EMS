import { useCallback, useMemo, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useAuth } from "../../../app/auth-context";
import { canGrant } from "../../../app/useCan";
import { listHolidays, listLeaves } from "../../time_leave/api";
import { fetchCelebrations, listEmployees } from "../../hr/api";
import {
  createCalendarEvent,
  deleteCalendarEvent,
  listCalendarEvents,
  type CalendarEvent,
  type CalendarEventKind,
} from "../api";
import { parseApiError } from "../../../shared/api/errors";
import { askPermissionOnce, currentPermission, type DeliveryPermission } from "../reminderDelivery";

/**
 * Package UI-03 §5: the one calendar, on My Space, Team and Organization, for the
 * employee and the admin alike. Square day cells, a month and a week view, every day
 * clickable. On any day (past, today or future) the person adds a note, task,
 * reminder, meeting or deadline, with an optional time and an optional reminder.
 *
 * What it shows: the person's own entries (always), holidays, birthdays and work
 * anniversaries, and at Team / Organization reach the approved leave the server
 * returns for that reach (a manager's team, HR's company).
 *
 * A reminder fires at the time set even with this page closed: the server's
 * once-a-minute sweep marks it and notifies, and ReminderWatcher (mounted in the shell)
 * pops it up while the person is in the app.
 */
export type CalendarScope = "my" | "team" | "org";

const KINDS: CalendarEventKind[] = ["note", "task", "reminder", "meeting", "deadline"];
const KIND_COLOURS: Record<string, string> = {
  note: "#64748b",
  task: "#2563eb",
  reminder: "#db2777",
  meeting: "#7c3aed",
  deadline: "#dc2626",
  holiday: "#059669",
  birthday: "#d97706",
  anniversary: "#0891b2",
  leave: "#475569",
};
const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** Local calendar dates as YYYY-MM-DD (the day the person sees, not UTC). */
export function ymd(d: Date): string {
  const m = `${d.getMonth() + 1}`.padStart(2, "0");
  const day = `${d.getDate()}`.padStart(2, "0");
  return `${d.getFullYear()}-${m}-${day}`;
}

function parseYmd(s: string): Date {
  const [y, m, d] = s.split("-").map(Number);
  return new Date(y, m - 1, d);
}

function addDays(d: Date, n: number): Date {
  return new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);
}

/** Monday on or before `d`. */
function weekStart(d: Date): Date {
  return addDays(d, -((d.getDay() + 6) % 7));
}

/** The days a view draws: whole weeks covering the month, or one week. */
export function visibleDays(anchor: Date, view: "month" | "week"): Date[] {
  if (view === "week") {
    const start = weekStart(anchor);
    return Array.from({ length: 7 }, (_, i) => addDays(start, i));
  }
  const first = new Date(anchor.getFullYear(), anchor.getMonth(), 1);
  const last = new Date(anchor.getFullYear(), anchor.getMonth() + 1, 0);
  const start = weekStart(first);
  const end = addDays(weekStart(last), 6);
  const days: Date[] = [];
  for (let d = start; d <= end; d = addDays(d, 1)) days.push(d);
  return days;
}

/** 9A H6: the default for the email box: on for a reminder more than an hour away. */
const EMAIL_DEFAULT_LEAD_MS = 60 * 60_000;

/** 9A H2/H4: what the person is told about how a reminder reaches them. Honest about the
 * limit: without a push service, a fully closed browser cannot be reached. */
export function deliveryNote(permission: DeliveryPermission): string {
  const limit = "Reminders arrive while your browser is running; if it is closed, only the email reaches you.";
  if (permission === "default") {
    return `When you add this, your browser will ask once whether EMS may show reminders outside this tab. ${limit}`;
  }
  if (permission === "granted") {
    return `Reminders show as a notification when EMS is not in front, and in the app when it is. ${limit}`;
  }
  return `Browser notifications are off for EMS, so reminders show inside the app. ${limit}`;
}

/** The remind_at a person chose, as an instant with its offset (the server stores UTC). */
export function remindAtFor(date: string, time: string, choice: string, custom: string): string | null {
  if (choice === "none") return null;
  if (choice === "custom") return custom ? new Date(custom).toISOString() : null;
  const at = new Date(`${date}T${time || "09:00"}`);
  const minutesBefore = Number(choice);
  return new Date(at.getTime() - minutesBefore * 60_000).toISOString();
}

interface Chip {
  key: string;
  kind: string;
  label: string;
}

export function CalendarView({ scope = "my" }: { scope?: CalendarScope }) {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const [view, setView] = useState<"month" | "week">("month");
  const [anchor, setAnchor] = useState(() => new Date());
  const [selected, setSelected] = useState<string | null>(null);

  const days = useMemo(() => visibleDays(anchor, view), [anchor, view]);
  const from = ymd(days[0]);
  const to = ymd(days[days.length - 1]);
  const canWrite = canGrant(user, "platform.calendar", "operate");
  const canRead = canGrant(user, "platform.calendar", "view");
  const leaveReach = scope === "team" ? "team" : scope === "org" ? "company" : null;

  const events = useQuery({
    queryKey: ["calendar-events", from, to],
    queryFn: () => listCalendarEvents(from, to),
    enabled: canRead,
  });
  const holidays = useQuery({
    queryKey: ["calendar-holidays", anchor.getFullYear()],
    queryFn: () => listHolidays(anchor.getFullYear()),
    enabled: canGrant(user, "time_leave.holidays", "view"),
  });
  const celebrations = useQuery({
    queryKey: ["celebrations", 31],
    queryFn: () => fetchCelebrations(31),
    enabled: canGrant(user, "hr.employees", "view"),
  });
  const leaves = useQuery({
    queryKey: ["calendar-leaves", scope, from, to],
    queryFn: () => listLeaves({ status: "approved", date_from: from, date_to: to, page: 1, limit: 100 }),
    enabled: leaveReach !== null && canGrant(user, "time_leave.leaves", "view", leaveReach),
  });
  const people = useQuery({
    queryKey: ["calendar-people"],
    queryFn: () => listEmployees({ limit: 100 }),
    enabled: leaveReach !== null && canGrant(user, "hr.employees", "view", leaveReach),
  });

  const chipsByDay = useMemo(() => {
    const out = new Map<string, Chip[]>();
    const add = (day: string, chip: Chip) => out.set(day, [...(out.get(day) ?? []), chip]);
    for (const e of events.data ?? []) {
      add(e.event_date, { key: `e-${e.id}`, kind: e.kind, label: `${e.event_time ? `${e.event_time.slice(0, 5)} ` : ""}${e.title}` });
    }
    for (const h of holidays.data ?? []) add(h.date, { key: `h-${h.id}`, kind: "holiday", label: h.name });
    for (const c of celebrations.data ?? []) {
      add(c.date, { key: `c-${c.kind}-${c.employee_id}`, kind: c.kind, label: `${c.full_name}${c.kind === "birthday" ? "'s birthday" : " work anniversary"}` });
    }
    const nameOf = new Map((people.data?.items ?? []).map((p) => [p.id, `${p.first_name} ${p.last_name ?? ""}`.trim()]));
    for (const l of leaves.data?.items ?? []) {
      for (let d = parseYmd(l.start_date); ymd(d) <= l.end_date; d = addDays(d, 1)) {
        if (ymd(d) >= from && ymd(d) <= to) {
          add(ymd(d), { key: `l-${l.id}-${ymd(d)}`, kind: "leave", label: `${nameOf.get(l.employee_id) ?? "Someone"} on leave` });
        }
      }
    }
    return out;
  }, [events.data, holidays.data, celebrations.data, leaves.data, people.data, from, to]);

  const remove = useMutation({
    mutationFn: deleteCalendarEvent,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["calendar-events"] }),
  });

  const step = (n: number) =>
    setAnchor((a) => (view === "week" ? addDays(a, 7 * n) : new Date(a.getFullYear(), a.getMonth() + n, 1)));
  const today = ymd(new Date());
  const title =
    view === "month"
      ? anchor.toLocaleDateString(undefined, { month: "long", year: "numeric" })
      : `${days[0].toLocaleDateString()} – ${days[6].toLocaleDateString()}`;
  const closePanel = useCallback(() => setSelected(null), []);

  return (
    <section aria-label="Calendar" className="card" style={{ padding: "1rem" }}>
      <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", marginBottom: "0.75rem", flexWrap: "wrap" }}>
        <button type="button" className="btn btn-sm btn-ghost" aria-label="Previous" onClick={() => step(-1)}>
          ‹
        </button>
        <button type="button" className="btn btn-sm btn-ghost" onClick={() => setAnchor(new Date())}>
          Today
        </button>
        <button type="button" className="btn btn-sm btn-ghost" aria-label="Next" onClick={() => step(1)}>
          ›
        </button>
        <h2 style={{ margin: 0, fontSize: "1.05rem", flex: 1 }}>{title}</h2>
        <div role="group" aria-label="View">
          {(["month", "week"] as const).map((v) => (
            <button
              key={v}
              type="button"
              aria-pressed={view === v}
              className={`btn btn-sm ${view === v ? "btn-primary" : "btn-ghost"}`}
              onClick={() => setView(v)}
            >
              {v === "month" ? "Month" : "Week"}
            </button>
          ))}
        </div>
      </div>

      <div role="grid" aria-label={title} style={{ display: "grid", gridTemplateColumns: "repeat(7, minmax(0, 1fr))", gap: 4 }}>
        {WEEKDAYS.map((w) => (
          <div key={w} role="columnheader" style={{ fontSize: "0.75rem", fontWeight: 700, color: "#64748b", textAlign: "center" }}>
            {w}
          </div>
        ))}
        {days.map((d) => {
          const key = ymd(d);
          const chips = chipsByDay.get(key) ?? [];
          const outside = view === "month" && d.getMonth() !== anchor.getMonth();
          return (
            <button
              key={key}
              type="button"
              role="gridcell"
              aria-label={d.toDateString()}
              aria-selected={selected === key}
              onClick={() => setSelected(key)}
              style={{
                aspectRatio: view === "month" ? "1 / 1" : "1 / 2",
                minWidth: 0,
                textAlign: "left",
                verticalAlign: "top",
                display: "flex",
                flexDirection: "column",
                gap: 2,
                padding: 4,
                border: key === today ? "2px solid #2563eb" : "1px solid #e2e8f0",
                borderRadius: 6,
                background: outside ? "#f8fafc" : "#ffffff",
                color: outside ? "#94a3b8" : "#0f172a",
                overflow: "hidden",
                cursor: "pointer",
              }}
            >
              <span style={{ fontSize: "0.78rem", fontWeight: 600 }}>{d.getDate()}</span>
              {chips.slice(0, view === "month" ? 3 : 8).map((c) => (
                <span
                  key={c.key}
                  style={{
                    fontSize: "0.68rem",
                    color: "#ffffff",
                    background: KIND_COLOURS[c.kind] ?? "#64748b",
                    borderRadius: 3,
                    padding: "0 3px",
                    whiteSpace: "nowrap",
                    overflow: "hidden",
                    textOverflow: "ellipsis",
                  }}
                >
                  {c.label}
                </span>
              ))}
              {chips.length > (view === "month" ? 3 : 8) && (
                <span style={{ fontSize: "0.66rem", color: "#64748b" }}>+{chips.length - (view === "month" ? 3 : 8)} more</span>
              )}
            </button>
          );
        })}
      </div>

      {selected && (
        <DayPanel
          day={selected}
          chips={chipsByDay.get(selected) ?? []}
          entries={(events.data ?? []).filter((e) => e.event_date === selected)}
          canWrite={canWrite}
          onDelete={(id) => remove.mutate(id)}
          onClose={closePanel}
        />
      )}
    </section>
  );
}

function DayPanel({
  day,
  chips,
  entries,
  canWrite,
  onDelete,
  onClose,
}: {
  day: string;
  chips: Chip[];
  entries: CalendarEvent[];
  canWrite: boolean;
  onDelete: (id: string) => void;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const [title, setTitle] = useState("");
  const [kind, setKind] = useState<CalendarEventKind>("reminder");
  const [time, setTime] = useState("");
  const [notes, setNotes] = useState("");
  const [remind, setRemind] = useState("0");
  const [custom, setCustom] = useState("");
  const [error, setError] = useState<string | null>(null);
  // 9A H6: email is on by default for a reminder more than an hour away; once the
  // person ticks or unticks the box, their choice stands.
  const [emailChoice, setEmailChoice] = useState<boolean | null>(null);
  const [permission, setPermission] = useState<DeliveryPermission>(currentPermission);
  const remindAt = remindAtFor(day, time, remind, custom);
  const farAhead = remindAt !== null && new Date(remindAt).getTime() - Date.now() > EMAIL_DEFAULT_LEAD_MS;
  const emailOn = emailChoice ?? farAhead;

  const create = useMutation({
    mutationFn: createCalendarEvent,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["calendar-events"] });
      queryClient.invalidateQueries({ queryKey: ["calendar-reminders"] });
      setTitle("");
      setNotes("");
      setTime("");
    },
    onError: (err: unknown) => setError(parseApiError(err).message),
  });

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!title.trim()) {
      setError("Give it a title.");
      return;
    }
    setError(null);
    // H2: the first reminder someone sets is when the browser asks, never on load.
    if (remindAt !== null && permission === "default") {
      void askPermissionOnce().then(setPermission, () => undefined);
    }
    create.mutate({
      title: title.trim(),
      kind,
      event_date: day,
      event_time: time ? `${time}:00` : null,
      notes: notes.trim() || null,
      remind_at: remindAt,
      email_fallback: remindAt !== null ? emailOn : false,
    });
  }

  const mine = new Set(entries.map((e) => `e-${e.id}`));
  return (
    <div role="dialog" aria-label={`Day ${day}`} style={{ marginTop: "1rem", borderTop: "1px solid #e2e8f0", paddingTop: "0.75rem" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <h3 style={{ margin: 0, fontSize: "0.95rem" }}>{parseYmd(day).toDateString()}</h3>
        <button type="button" className="btn btn-sm btn-ghost" onClick={onClose}>
          Close
        </button>
      </div>
      <ul style={{ listStyle: "none", padding: 0, margin: "0.5rem 0", display: "grid", gap: 4 }}>
        {chips.filter((c) => !mine.has(c.key)).map((c) => (
          <li key={c.key} style={{ fontSize: "0.84rem" }}>
            <span style={{ color: KIND_COLOURS[c.kind] }}>●</span> {c.label}
          </li>
        ))}
        {entries.map((e) => (
          <li key={e.id} style={{ fontSize: "0.84rem", display: "flex", gap: "0.5rem", alignItems: "center" }}>
            <span style={{ color: KIND_COLOURS[e.kind] }}>●</span>
            <span style={{ flex: 1 }}>
              {e.event_time ? `${e.event_time.slice(0, 5)} · ` : ""}
              {e.title} <em style={{ color: "#64748b" }}>({e.kind})</em>
              {e.remind_at && !e.reminded_at && <span title="Reminder set"> ⏰</span>}
            </span>
            {canWrite && (
              <button type="button" className="btn btn-sm btn-ghost" aria-label={`Delete ${e.title}`} onClick={() => onDelete(e.id)}>
                Delete
              </button>
            )}
          </li>
        ))}
        {chips.length === 0 && <li className="text-muted">Nothing on this day.</li>}
      </ul>

      {canWrite && (
        <form onSubmit={submit} aria-label="Add to this day" style={{ display: "grid", gap: "0.5rem", gridTemplateColumns: "repeat(auto-fill, minmax(180px, 1fr))" }}>
          <label>
            Title
            <input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} />
          </label>
          <label>
            Type
            <select value={kind} onChange={(e) => setKind(e.target.value as CalendarEventKind)}>
              {KINDS.map((k) => (
                <option key={k} value={k}>
                  {k[0].toUpperCase() + k.slice(1)}
                </option>
              ))}
            </select>
          </label>
          <label>
            Time
            <input type="time" value={time} onChange={(e) => setTime(e.target.value)} />
          </label>
          <label>
            Remind me
            <select value={remind} onChange={(e) => setRemind(e.target.value)}>
              <option value="none">No reminder</option>
              <option value="0">At the time</option>
              <option value="15">15 minutes before</option>
              <option value="60">1 hour before</option>
              <option value="1440">1 day before</option>
              <option value="custom">At a time I choose</option>
            </select>
          </label>
          {remind === "custom" && (
            <label>
              Reminder at
              <input type="datetime-local" value={custom} onChange={(e) => setCustom(e.target.value)} />
            </label>
          )}
          {remind !== "none" && (
            <div style={{ gridColumn: "1 / -1", display: "grid", gap: 4, fontSize: "0.8rem" }}>
              <label style={{ display: "flex", gap: 6, alignItems: "center" }}>
                <input
                  type="checkbox"
                  checked={emailOn}
                  onChange={(e) => setEmailChoice(e.target.checked)}
                />
                Also email me when it is due
              </label>
              <p data-testid="reminder-delivery" style={{ margin: 0, color: "#64748b" }}>
                {deliveryNote(permission)}
              </p>
            </div>
          )}
          <label style={{ gridColumn: "1 / -1" }}>
            Notes
            <textarea value={notes} onChange={(e) => setNotes(e.target.value)} rows={2} maxLength={2000} />
          </label>
          <div>
            <button type="submit" className="btn btn-sm btn-primary" disabled={create.isPending}>
              Add
            </button>
          </div>
          {error && (
            <p role="alert" style={{ gridColumn: "1 / -1", color: "#b91c1c", margin: 0 }}>
              {error}
            </p>
          )}
        </form>
      )}
    </div>
  );
}
