/* 9A H3: the reminder service worker.
 *
 * The page shows a reminder through this worker when its tab is not in front, so the
 * notification appears in the system tray even while the person is in another tab or
 * app. Clicking it brings an open EMS tab forward, or opens one at the calendar.
 * The server owns the schedule; this worker holds no timer and no data.
 * Push (reaching a fully quit browser) is not configured; see BLOCKERS.md B14.
 */
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const target = (event.notification.data && event.notification.data.url) || "/dashboard?space=my&tab=calendar";
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((tabs) => {
      for (const tab of tabs) {
        if ("focus" in tab) {
          tab.focus();
          if ("navigate" in tab) return tab.navigate(target);
          return undefined;
        }
      }
      return self.clients.openWindow(target);
    }),
  );
});
