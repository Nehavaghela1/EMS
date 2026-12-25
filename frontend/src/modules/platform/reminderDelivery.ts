/**
 * 9A H2–H5: how a reminder reaches the person.
 *
 * - Permission is asked the first time they set a reminder, never on page load. A
 *   refusal is final: the browser remembers it, and so do we (we never ask again).
 * - When a reminder falls due and this tab is not in front, it is shown as a system
 *   notification through the service worker; when the tab is in front, or notifications
 *   are not allowed, it is shown in the app. Never both (H5).
 * - Push to a fully quit browser is not configured (BLOCKERS.md B14), so the settings
 *   text says reminders arrive while the browser is running (H4).
 */

const ASKED_KEY = "ems.reminders.permissionAsked";
const SW_URL = "/reminder-sw.js";

export type DeliveryPermission = "granted" | "denied" | "default" | "unsupported";

/** Whether this browser can raise system notifications at all. */
export function notificationsSupported(): boolean {
  return typeof window !== "undefined" && "Notification" in window;
}

export function currentPermission(): DeliveryPermission {
  if (!notificationsSupported()) return "unsupported";
  return Notification.permission as DeliveryPermission;
}

function alreadyAsked(): boolean {
  try {
    return localStorage.getItem(ASKED_KEY) === "1";
  } catch {
    return false;
  }
}

/**
 * Ask once, at the moment a reminder is set. Returns the permission after asking (or
 * without asking, when it was already decided or asked before).
 */
export async function askPermissionOnce(): Promise<DeliveryPermission> {
  const now = currentPermission();
  if (now !== "default" || alreadyAsked()) return now;
  try {
    localStorage.setItem(ASKED_KEY, "1");
  } catch {
    /* private mode: the browser still remembers a refusal */
  }
  const result = await Notification.requestPermission();
  if (result === "granted") void registerReminderWorker();
  return result as DeliveryPermission;
}

/** Register the worker (only once permission is granted; it needs nothing else). */
export async function registerReminderWorker(): Promise<ServiceWorkerRegistration | null> {
  if (typeof navigator === "undefined" || !("serviceWorker" in navigator)) return null;
  try {
    return await navigator.serviceWorker.register(SW_URL);
  } catch {
    return null;
  }
}

export interface DueReminder {
  id: string;
  title: string;
  body: string;
}

/**
 * Deliver one due reminder through exactly one channel. Returns "system" when a system
 * notification was raised, "in-app" when the page should show its own popup.
 */
export async function deliver(
  reminder: DueReminder,
  quiet: boolean = false,
): Promise<"system" | "in-app" | "held"> {
  // Package 23: during the person's quiet hours nothing pops up; the server's sweep
  // still puts the reminder in their notifications for later.
  if (quiet) return "held";
  const inFront = typeof document === "undefined" || document.visibilityState === "visible";
  if (inFront || currentPermission() !== "granted") return "in-app";
  const reg = (await registerReminderWorker()) ?? null;
  if (!reg) return "in-app";
  try {
    // The tag collapses a repeat of the same reminder into one notification.
    await reg.showNotification(`Reminder: ${reminder.title}`, {
      body: reminder.body,
      tag: `reminder-${reminder.id}`,
      data: { url: "/dashboard?space=my&tab=calendar" },
    });
    return "system";
  } catch {
    return "in-app";
  }
}
