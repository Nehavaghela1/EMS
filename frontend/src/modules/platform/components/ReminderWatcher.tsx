import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useAuth } from "../../../app/auth-context";
import { canGrant } from "../../../app/useCan";
import { getQuietHours, listPendingReminders, type CalendarEvent } from "../api";
import { currentPermission, deliver, registerReminderWorker } from "../reminderDelivery";

/**
 * Package UI-03 §5 / UI spec F5: a calendar reminder pops up AT the time it was set,
 * while the person is anywhere in the app — not on page load, not at next sign-in.
 *
 * How: the shell mounts this once. It reads the person's not-yet-fired reminders due
 * within a day (GET /calendar-events/reminders) and arms one timer per reminder for
 * its exact time; an overdue one pops at once. A reload re-reads the list and re-arms
 * the timers, so a reminder set five minutes before a reload still fires on time.
 *
 * The server is the other half and does not depend on this page: a beat task sweeps
 * every minute, marks `reminded_at` and sends an in-app notification, once. Once swept,
 * a reminder no longer comes back from the list, so a later reload does not pop it
 * again; ids popped in this tab are also remembered for the session, which covers a
 * reload in the minute before the sweep.
 *
 * 9A H5: each reminder goes out through one channel only. With this tab in front it
 * pops up here; with the tab behind and notifications allowed, it is a system
 * notification instead (reminderDelivery.deliver), and no popup waits here.
 *
 * The list is re-read every five minutes and on window focus, only to pick up
 * reminders created elsewhere (another tab or device); the timers do the firing.
 */
const SEEN_KEY = "ems_reminders_seen_v1";
const REFRESH_MS = 5 * 60_000;
// Browsers clamp longer timeouts; the list refresh re-arms anything further out.
const MAX_TIMER_MS = 2 ** 31 - 1;

function seenIds(): Set<string> {
  try {
    return new Set(JSON.parse(sessionStorage.getItem(SEEN_KEY) ?? "[]") as string[]);
  } catch {
    return new Set();
  }
}

function markSeen(id: string) {
  try {
    const ids = seenIds();
    ids.add(id);
    sessionStorage.setItem(SEEN_KEY, JSON.stringify([...ids]));
  } catch {
    // storage unavailable: the server sweep still stops repeats after a reload
  }
}

export function ReminderWatcher() {
  const { user } = useAuth();
  const enabled = canGrant(user, "platform.calendar", "view");
  const [due, setDue] = useState<CalendarEvent[]>([]);

  const { data } = useQuery({
    queryKey: ["calendar-reminders"],
    queryFn: listPendingReminders,
    enabled,
    refetchInterval: REFRESH_MS,
    refetchOnWindowFocus: true,
  });

  // Package 23 (box 16): the server says whether my quiet hours are on now.
  const quiet = useQuery({
    queryKey: ["notifications-quiet-hours"],
    queryFn: getQuietHours,
    enabled,
    refetchInterval: REFRESH_MS,
    refetchOnWindowFocus: true,
  });
  const quietNow = quiet.data?.active ?? false;

  useEffect(() => {
    if (enabled && currentPermission() === "granted") void registerReminderWorker();
  }, [enabled]);

  useEffect(() => {
    if (!data) return;
    const timers: ReturnType<typeof setTimeout>[] = [];
    const seen = seenIds();
    for (const r of data) {
      if (!r.remind_at || seen.has(r.id)) continue;
      const wait = Math.max(0, new Date(r.remind_at).getTime() - Date.now());
      if (wait > MAX_TIMER_MS) continue;
      timers.push(
        setTimeout(() => {
          markSeen(r.id);
          const when = r.event_time ? `${r.event_date} · ${r.event_time.slice(0, 5)}` : r.event_date;
          void (async () => {
            let channel: "system" | "in-app" | "held" = "in-app";
            try {
              channel = (await deliver({ id: r.id, title: r.title, body: when }, quietNow)) ?? "in-app";
            } catch {
              channel = "in-app";
            }
            if (channel === "in-app") {
              setDue((current) => (current.some((c) => c.id === r.id) ? current : [...current, r]));
            }
          })();
        }, wait),
      );
    }
    return () => timers.forEach(clearTimeout);
  }, [data, quietNow]);

  if (due.length === 0) return null;
  return (
    <div
      aria-live="assertive"
      style={{ position: "fixed", right: 16, bottom: 16, zIndex: 1000, display: "grid", gap: 8, width: 320 }}
    >
      {due.map((r) => (
        <div
          key={r.id}
          role="alertdialog"
          aria-label={`Reminder: ${r.title}`}
          style={{
            background: "#ffffff",
            border: "1px solid #e2e8f0",
            borderLeft: "4px solid #db2777",
            borderRadius: 10,
            boxShadow: "0 10px 25px rgba(15, 23, 42, 0.18)",
            padding: "0.75rem 0.9rem",
          }}
        >
          <div style={{ fontSize: "0.72rem", fontWeight: 700, color: "#db2777", textTransform: "uppercase" }}>
            {r.kind}
          </div>
          <strong>{r.title}</strong>
          <div style={{ fontSize: "0.82rem", color: "#475569" }}>
            {r.event_date}
            {r.event_time ? ` · ${r.event_time.slice(0, 5)}` : ""}
          </div>
          {r.notes && <p style={{ margin: "0.3rem 0 0", fontSize: "0.82rem" }}>{r.notes}</p>}
          <button
            type="button"
            className="btn btn-sm btn-ghost"
            style={{ marginTop: 6 }}
            onClick={() => setDue((current) => current.filter((c) => c.id !== r.id))}
          >
            Dismiss
          </button>
        </div>
      ))}
    </div>
  );
}
