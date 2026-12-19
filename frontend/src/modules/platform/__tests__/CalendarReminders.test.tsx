import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, cleanup, act, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { AxiosResponse, InternalAxiosRequestConfig } from "axios";
import { apiClient } from "../../../app/api-client";
import type { CurrentUser } from "../../../app/auth-context";
import { DEFAULT_GRANTS } from "../../../test-utils/defaultGrants";
import { CalendarView, remindAtFor, visibleDays, ymd } from "../components/CalendarView";
import { ReminderWatcher } from "../components/ReminderWatcher";
import type { CalendarEvent } from "../api";

/**
 * Package UI-03 §5: the calendar (square grid, month and week, every day clickable,
 * add a note / task / reminder with a time on any day) and the in-app reminder popup,
 * which fires at the time set — not on load — and again after a reload. That the
 * server fires each reminder once is proven by tests/rules/test_ui03_calendar_and_layouts.py.
 */

let mockUser: CurrentUser | null = null;
vi.mock("../../../app/auth-context", () => ({
  useAuth: () => ({ user: mockUser, status: "authenticated" }),
}));

function employee(): CurrentUser {
  return {
    id: "usr-1",
    email: "e@example.com",
    role: "employee",
    company_id: "cmp-1",
    is_active: true,
    must_change_password: false,
    employee: { id: "emp-1", first_name: "Esha", last_name: "E" },
    permissions: [],
    grants: DEFAULT_GRANTS.employee,
  } as unknown as CurrentUser;
}

let reminders: CalendarEvent[] = [];
let requests: { method: string; url: string; data: unknown; params: unknown }[] = [];

function adapter(config: InternalAxiosRequestConfig): Promise<AxiosResponse> {
  const method = (config.method ?? "get").toLowerCase();
  const url = config.url ?? "";
  const body = typeof config.data === "string" ? JSON.parse(config.data) : config.data;
  requests.push({ method, url, data: body, params: config.params });
  let data: unknown = [];
  if (url === "/calendar-events/reminders") data = reminders;
  else if (url === "/calendar-events" && method === "post") data = { ...body, id: "ev-new", reminded_at: null };
  else if (url === "/leaves" || url === "/employees") data = { items: [], total: 0, page: 1, pages: 0 };
  return Promise.resolve({ status: 200, statusText: "OK", data, headers: {}, config } as AxiosResponse);
}

function renderWith(ui: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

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

const original = apiClient.defaults.adapter;
beforeEach(() => {
  mockUser = employee();
  reminders = [];
  requests = [];
  sessionStorage.clear();
  apiClient.defaults.adapter = adapter;
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  apiClient.defaults.adapter = original;
});

describe("calendar grid", () => {
  it("draws whole weeks for a month and seven days for a week", () => {
    const month = visibleDays(new Date(2026, 1, 11), "month"); // February 2026 starts on a Sunday
    expect(month.length % 7).toBe(0);
    expect(month[0].getDay()).toBe(1); // weeks start on Monday
    expect(month.some((d) => ymd(d) === "2026-02-01")).toBe(true);
    expect(month.some((d) => ymd(d) === "2026-02-28")).toBe(true);
    expect(visibleDays(new Date(2026, 1, 11), "week").map(ymd)).toEqual([
      "2026-02-09", "2026-02-10", "2026-02-11", "2026-02-12", "2026-02-13", "2026-02-14", "2026-02-15",
    ]);
  });

  it("works out the reminder instant from the day, the time and the choice", () => {
    expect(remindAtFor("2026-03-10", "10:30", "none", "")).toBeNull();
    expect(remindAtFor("2026-03-10", "10:30", "0", "")).toBe(new Date("2026-03-10T10:30").toISOString());
    expect(remindAtFor("2026-03-10", "10:30", "15", "")).toBe(new Date("2026-03-10T10:15").toISOString());
    expect(remindAtFor("2026-03-10", "", "60", "")).toBe(new Date("2026-03-10T08:00").toISOString());
  });

  it("switches between month and week, and adds a reminder with a time on a past day", async () => {
    renderWith(<CalendarView scope="my" />);
    const grid = screen.getByRole("grid");
    expect(within(grid).getAllByRole("gridcell").length).toBeGreaterThanOrEqual(28);
    await userEvent.click(screen.getByRole("button", { name: "Week" }));
    expect(within(screen.getByRole("grid")).getAllByRole("gridcell")).toHaveLength(7);
    await userEvent.click(screen.getByRole("button", { name: "Month" }));

    // Go back a month: a past day is as clickable as any other.
    await userEvent.click(screen.getByRole("button", { name: "Previous" }));
    const cells = within(screen.getByRole("grid")).getAllByRole("gridcell");
    await userEvent.click(cells[10]);
    const panel = screen.getByRole("dialog");
    await userEvent.type(within(panel).getByLabelText("Title"), "Submit report");
    await userEvent.selectOptions(within(panel).getByLabelText("Type"), "task");
    await userEvent.type(within(panel).getByLabelText("Time"), "14:00");
    await userEvent.selectOptions(within(panel).getByLabelText("Remind me"), "15");
    await userEvent.click(within(panel).getByRole("button", { name: "Add" }));

    const post = requests.find((r) => r.method === "post" && r.url === "/calendar-events");
    expect(post).toBeDefined();
    const body = post!.data as Record<string, unknown>;
    expect(body).toMatchObject({ title: "Submit report", kind: "task", event_time: "14:00:00", notes: null });
    expect(typeof body.event_date).toBe("string");
    expect(body.event_date as string < ymd(new Date())).toBe(true);
    expect(body.remind_at).toBe(remindAtFor(body.event_date as string, "14:00", "15", ""));
  });

  it("refuses an entry with no title and sends nothing", async () => {
    renderWith(<CalendarView scope="my" />);
    await userEvent.click(within(screen.getByRole("grid")).getAllByRole("gridcell")[3]);
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Add" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Give it a title.");
    expect(requests.filter((r) => r.method === "post")).toEqual([]);
  });
});

describe("reminder popup", () => {
  it("fires at the time set, not on load", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    reminders = [reminder("r1", new Date(Date.now() + 2 * 60_000))];
    renderWith(<ReminderWatcher />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1_000);
    });
    expect(screen.queryByRole("alertdialog")).toBeNull();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(2 * 60_000);
    });
    expect(screen.getByRole("alertdialog", { name: "Reminder: Call r1" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(screen.queryByRole("alertdialog")).toBeNull();
  });

  it("survives a reload: a fresh mount re-arms a reminder that is still to come", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    reminders = [reminder("r2", new Date(Date.now() + 5 * 60_000))];
    const first = renderWith(<ReminderWatcher />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(60_000);
    });
    first.unmount(); // the reload

    renderWith(<ReminderWatcher />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(60_000);
    });
    expect(screen.queryByRole("alertdialog")).toBeNull();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(4 * 60_000);
    });
    expect(screen.getByRole("alertdialog", { name: "Reminder: Call r2" })).toBeInTheDocument();
  });

  it("does not pop the same reminder twice after a reload in the same session", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    reminders = [reminder("r3", new Date(Date.now() - 60_000))]; // overdue, not swept yet
    const first = renderWith(<ReminderWatcher />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(100);
    });
    expect(screen.getByRole("alertdialog", { name: "Reminder: Call r3" })).toBeInTheDocument();
    first.unmount();

    renderWith(<ReminderWatcher />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1_000);
    });
    expect(screen.queryByRole("alertdialog")).toBeNull();
  });

  it("asks nothing for someone without the calendar grant", () => {
    mockUser = { ...employee(), grants: {} } as CurrentUser;
    renderWith(<ReminderWatcher />);
    expect(requests).toEqual([]);
  });
});
