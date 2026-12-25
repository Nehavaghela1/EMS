import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, cleanup, act, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { AxiosResponse, InternalAxiosRequestConfig } from "axios";
import { apiClient } from "../../../app/api-client";
import type { CurrentUser } from "../../../app/auth-context";
import { DEFAULT_GRANTS } from "../../../test-utils/defaultGrants";
import { CalendarView, ymd } from "../components/CalendarView";
import { ReminderWatcher } from "../components/ReminderWatcher";
import type { CalendarEvent } from "../api";

/**
 * 9A Part H: permission asked once, when a reminder is first set (never on load); one
 * channel per reminder (system notification when the tab is behind, in-app when in
 * front or not allowed); honest limit text; email on by default far ahead.
 * Only the network and the browser's Notification / service-worker APIs are faked.
 */

let mockUser: CurrentUser | null = null;
vi.mock("../../../app/auth-context", () => ({
  useAuth: () => ({ user: mockUser, status: "authenticated" }),
}));

let reminders: CalendarEvent[] = [];
let posts: Record<string, unknown>[] = [];
let quietActive = false;

function adapter(config: InternalAxiosRequestConfig): Promise<AxiosResponse> {
  const method = (config.method ?? "get").toLowerCase();
  const url = config.url ?? "";
  const body = typeof config.data === "string" ? JSON.parse(config.data) : config.data;
  let data: unknown = [];
  if (url === "/calendar-events/reminders") data = reminders;
  else if (url === "/notifications/quiet-hours")
    data = { enabled: quietActive, active: quietActive, timezone: "Asia/Kolkata", start: "21:00", end: "07:00", days: "every_day" };
  else if (url === "/calendar-events" && method === "post") {
    posts.push(body as Record<string, unknown>);
    data = { ...body, id: "ev-new", reminded_at: null };
  } else if (url === "/leaves" || url === "/employees") data = { items: [], total: 0, page: 1, pages: 0 };
  return Promise.resolve({ status: 200, statusText: "OK", data, headers: {}, config } as AxiosResponse);
}

function renderWith(ui: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

let permission: NotificationPermission = "default";
const requestPermission = vi.fn(async () => {
  permission = "denied";
  return permission;
});
const showNotification = vi.fn(async () => undefined);
let visibility: DocumentVisibilityState = "visible";

const original = apiClient.defaults.adapter;
beforeEach(() => {
  mockUser = {
    id: "usr-1",
    role: "employee",
    company_id: "cmp-1",
    employee: { id: "emp-1", first_name: "Esha", last_name: "E" },
    grants: DEFAULT_GRANTS.employee,
  } as unknown as CurrentUser;
  reminders = [];
  posts = [];
  quietActive = false;
  permission = "default";
  visibility = "visible";
  requestPermission.mockClear();
  showNotification.mockClear();
  sessionStorage.clear();
  localStorage.clear();
  apiClient.defaults.adapter = adapter;
  const FakeNotification = function () {} as unknown as typeof Notification;
  Object.defineProperty(FakeNotification, "permission", { get: () => permission });
  Object.defineProperty(FakeNotification, "requestPermission", { value: requestPermission });
  vi.stubGlobal("Notification", FakeNotification);
  Object.defineProperty(navigator, "serviceWorker", {
    configurable: true,
    value: { register: vi.fn(async () => ({ showNotification })) },
  });
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => visibility });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  apiClient.defaults.adapter = original;
});

function reminder(id: string, at: Date): CalendarEvent {
  return {
    id,
    title: `Call ${id}`,
    notes: null,
    event_date: ymd(at),
    event_time: null,
    kind: "reminder",
    remind_at: at.toISOString(),
    reminded_at: null,
    created_at: at.toISOString(),
    updated_at: at.toISOString(),
  };
}

async function openToday() {
  renderWith(<CalendarView scope="my" />);
  const today = ymd(new Date());
  const cells = within(screen.getByRole("grid")).getAllByRole("gridcell");
  const cell = cells.find((c) => c.getAttribute("data-date") === today) ?? cells[10];
  await userEvent.click(cell);
  return screen.getByRole("dialog");
}

describe("asking for notification permission", () => {
  it("is never asked on load, only when a reminder is set — and a refusal is never asked again", async () => {
    renderWith(<ReminderWatcher />);
    expect(requestPermission).not.toHaveBeenCalled();
    cleanup();

    let panel = await openToday();
    expect(within(panel).getByTestId("reminder-delivery")).toHaveTextContent(
      "your browser will ask once whether EMS may show reminders outside this tab",
    );
    expect(within(panel).getByTestId("reminder-delivery")).toHaveTextContent(
      "Reminders arrive while your browser is running",
    );
    // A plain note with no reminder does not ask.
    await userEvent.type(within(panel).getByLabelText("Title"), "Note only");
    await userEvent.selectOptions(within(panel).getByLabelText("Remind me"), "none");
    await userEvent.click(within(panel).getByRole("button", { name: "Add" }));
    expect(requestPermission).not.toHaveBeenCalled();

    await userEvent.type(within(panel).getByLabelText("Title"), "Call bank");
    await userEvent.selectOptions(within(panel).getByLabelText("Remind me"), "0");
    await userEvent.click(within(panel).getByRole("button", { name: "Add" }));
    expect(requestPermission).toHaveBeenCalledTimes(1);
    expect(await within(panel).findByTestId("reminder-delivery")).toHaveTextContent(
      "Browser notifications are off for EMS, so reminders show inside the app",
    );
    cleanup();

    // Even if the browser forgot (permission back to default), we do not ask again.
    permission = "default";
    panel = await openToday();
    await userEvent.type(within(panel).getByLabelText("Title"), "Again");
    await userEvent.click(within(panel).getByRole("button", { name: "Add" }));
    expect(requestPermission).toHaveBeenCalledTimes(1);
  });
});

describe("email fallback box", () => {
  it("is on for a reminder more than an hour away, off for a near one, and the person's tick wins", async () => {
    const panel = await openToday();
    await userEvent.type(within(panel).getByLabelText("Title"), "Far");
    await userEvent.selectOptions(within(panel).getByLabelText("Remind me"), "custom");
    const far = new Date(Date.now() + 3 * 3600_000);
    const local = (d: Date) =>
      `${ymd(d)}T${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
    await userEvent.type(within(panel).getByLabelText("Reminder at"), local(far));
    const box = within(panel).getByRole("checkbox", { name: "Also email me when it is due" });
    expect(box).toBeChecked();

    const near = new Date(Date.now() + 20 * 60_000);
    await userEvent.clear(within(panel).getByLabelText("Reminder at"));
    await userEvent.type(within(panel).getByLabelText("Reminder at"), local(near));
    expect(box).not.toBeChecked();
    await userEvent.click(box);
    await userEvent.click(within(panel).getByRole("button", { name: "Add" }));
    expect(posts.at(-1)).toMatchObject({ title: "Far", email_fallback: true });
  });
});

describe("one channel per reminder", () => {
  it("tab behind and notifications allowed: a system notification, no in-app popup", async () => {
    permission = "granted";
    visibility = "hidden";
    vi.useFakeTimers({ shouldAdvanceTime: true });
    reminders = [reminder("r1", new Date(Date.now() + 60_000))];
    renderWith(<ReminderWatcher />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(61_000);
    });
    expect(showNotification).toHaveBeenCalledTimes(1);
    expect(showNotification).toHaveBeenCalledWith(
      "Reminder: Call r1",
      expect.objectContaining({ tag: "reminder-r1" }),
    );
    expect(screen.queryByRole("alertdialog")).toBeNull();
  });

  it("tab in front: the in-app popup only, no system notification", async () => {
    permission = "granted";
    visibility = "visible";
    vi.useFakeTimers({ shouldAdvanceTime: true });
    reminders = [reminder("r2", new Date(Date.now() + 60_000))];
    renderWith(<ReminderWatcher />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(61_000);
    });
    expect(await screen.findByRole("alertdialog", { name: "Reminder: Call r2" })).toBeInTheDocument();
    expect(showNotification).not.toHaveBeenCalled();
  });

  it("tab behind but notifications refused: the in-app popup", async () => {
    permission = "denied";
    visibility = "hidden";
    vi.useFakeTimers({ shouldAdvanceTime: true });
    reminders = [reminder("r3", new Date(Date.now() + 60_000))];
    renderWith(<ReminderWatcher />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(61_000);
    });
    expect(await screen.findByRole("alertdialog", { name: "Reminder: Call r3" })).toBeInTheDocument();
    expect(showNotification).not.toHaveBeenCalled();
  });
});

describe("quiet hours (package 23, box 16)", () => {
  it("inside my quiet hours a due reminder raises neither a popup nor a system notification", async () => {
    quietActive = true;
    permission = "granted";
    visibility = "hidden";
    vi.useFakeTimers({ shouldAdvanceTime: true });
    reminders = [reminder("q1", new Date(Date.now() + 60_000))];
    renderWith(<ReminderWatcher />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(61_000);
    });
    expect(showNotification).not.toHaveBeenCalled();
    visibility = "visible";
    expect(screen.queryByRole("alertdialog")).toBeNull();
  });
});
