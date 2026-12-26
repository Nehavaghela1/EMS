import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ShiftViewsPage } from "../pages/ShiftViewsPage";
import * as timeLeaveApi from "../api";
import * as hrApi from "../../hr/api";
import * as identityApi from "../../identity/api";
import * as savedViewsApi from "../../../shared/api/savedViews";
import * as AuthContextModule from "../../../app/auth-context";
import { defaultGrants } from "../../../test-utils/defaultGrants";

// A coming day, computed (never typed): the roster sends a past day to "correct" instead of
// "draft" since package 25 phase 3, so a fixed date turns this file red once it passes.
function isoIn(days: number): string {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}
const DAY = isoIn(14);
const WEEK_END = isoIn(20);

vi.mock("../api");
vi.mock("../../hr/api");
vi.mock("../../identity/api");
vi.mock("../../../shared/api/savedViews", async (importOriginal) => ({
  ...(await importOriginal<typeof savedViewsApi>()),
  listSavedViews: vi.fn(),
}));

/**
 * Package 22 (O35-O41): the four shift views. Only the network layer is mocked; every
 * cell, bar, warning and permission shown comes from the roster the server sends.
 */

type Mode = timeLeaveApi.ShiftViewMode;
const MODES: { id: Mode; label: string }[] = [
  { id: "list", label: "List" },
  { id: "timeline", label: "Timeline" },
  { id: "calendar", label: "Calendar" },
  { id: "roster", label: "Roster" },
];

function day(date: string, over: Partial<timeLeaveApi.RosterDay> = {}): timeLeaveApi.RosterDay {
  return {
    date,
    shift_id: "s-morning",
    shift_name: "Morning",
    start_time: "06:00:00",
    end_time: "14:00:00",
    crosses_midnight: false,
    source: "direct",
    day_off: false,
    change: null,
    ...over,
  };
}

const NIGHT = { shift_id: "s-night", shift_name: "Night", start_time: "22:00:00", end_time: "06:00:00", crosses_midnight: true };

function roster(over: Partial<timeLeaveApi.Roster> = {}, days?: timeLeaveApi.RosterDay[]): timeLeaveApi.Roster {
  return {
    start: `${DAY}`,
    end: `${DAY}`,
    rows: [
      {
        employee_id: "e-1",
        employee_name: "Asha Rao",
        employee_code: "E001",
        department_id: "d-1",
        days: days ?? [day(`${DAY}`)],
      },
      {
        employee_id: "e-2",
        employee_name: "Ben Das",
        employee_code: "E002",
        department_id: "d-1",
        days: [day(`${DAY}`, NIGHT)],
      },
    ],
    warnings: [],
    shifts: [
      { id: "s-morning", name: "Morning", start_time: "06:00:00", end_time: "14:00:00", crosses_midnight: false },
      { id: "s-night", name: "Night", start_time: "22:00:00", end_time: "06:00:00", crosses_midnight: true },
    ],
    change_mode: "batch",
    draft_count: 0,
    can_publish: false,
    night_window_start: null,
    night_window_end: null,
    ...over,
  };
}

function renderAt(url: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[url]}>
        <ShiftViewsPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function lastFilter(): timeLeaveApi.RosterFilter {
  const calls = vi.mocked(timeLeaveApi.getRoster).mock.calls;
  return calls[calls.length - 1][0];
}

describe("ShiftViewsPage (package 22)", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    // The owner passes every grant, so the filters and the roster controls are drawn.
    vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
      status: "authenticated",
      user: {
        id: "u-owner",
        email: "owner@acme.test",
        role: "owner",
        company_id: "c1",
        is_active: true,
        must_change_password: false,
        employee: null,
        permissions: [],
        grants: {},
      } as AuthContextModule.CurrentUser,
      login: vi.fn(),
      establishSession: vi.fn(),
      logout: vi.fn(),
      sessionExpired: false,
    });
    vi.mocked(timeLeaveApi.getRoster).mockResolvedValue(roster());
    vi.mocked(hrApi.listDepartments).mockResolvedValue({
      items: [{ id: "d-1", name: "Operations" }],
      total: 1,
      page: 1,
      limit: 100,
      pages: 1,
      has_next: false,
    } as never);
    vi.mocked(identityApi.listLocations).mockResolvedValue([{ id: "l-1", name: "Pune" }] as never);
    vi.mocked(savedViewsApi.listSavedViews).mockResolvedValue([]);
  });

  // O36: each ordered pair of modes keeps the filter, the date range and the selection.
  for (const a of MODES) {
    for (const b of MODES) {
      if (a.id === b.id) continue;
      it(`O36: switching ${a.label} → ${b.label} keeps the filter, the dates and the selection`, async () => {
        const user = userEvent.setup();
        renderAt(`/shifts?view=list&from=${DAY}&days=14&shift_id=s-night&department_id=d-1`);
        await user.click((await screen.findAllByLabelText("Select Asha Rao"))[0]);
        await user.click(screen.getByRole("tab", { name: a.label }));
        await user.click(screen.getByRole("tab", { name: b.label }));

        expect(screen.getByRole("tab", { name: b.label })).toHaveAttribute("aria-selected", "true");
        expect(screen.getByLabelText("From")).toHaveValue(`${DAY}`);
        expect(screen.getByLabelText("Days")).toHaveValue("14");
        expect(screen.getByLabelText("Shift")).toHaveValue("s-night");
        await waitFor(() => expect(screen.getByLabelText("Department")).toHaveValue("d-1"));
        expect(screen.getByText("1 selected")).toBeInTheDocument();
        expect(lastFilter()).toEqual({
          from: `${DAY}`,
          to: isoIn(27),
          department_id: "d-1",
          location_id: undefined,
          shift_id: "s-night",
        });
        if (b.id !== "calendar") {
          expect(screen.getAllByLabelText("Select Asha Rao")[0]).toBeChecked();
          expect(screen.getAllByLabelText("Select Ben Das")[0]).not.toBeChecked();
        }
      });
    }
  }

  it("O37: a night shift crossing midnight is one bar, 22:00 to 06:00 the next day", async () => {
    renderAt(`/shifts?view=timeline&from=${DAY}&days=7`);
    const row = (await screen.findByText("Ben Das")).closest("tr") as HTMLElement;
    const bars = within(row).getAllByTestId("shift-bar");
    expect(bars).toHaveLength(1);
    expect(bars[0]).toHaveTextContent("Night");
    // 6 px an hour: starts at hour 22, runs 8 hours over midnight.
    expect(bars[0]).toHaveStyle({ left: "132px", width: "48px" });
    expect(bars[0].getAttribute("title")).toContain("ends the next day");
  });

  it("O39: the timeline and roster show the server's coverage, rest and run-length warnings", async () => {
    vi.mocked(timeLeaveApi.getRoster).mockResolvedValue(
      roster({
        warnings: [
          { kind: "no_cover", date: `${DAY}`, employee_id: null, employee_name: null, from_hour: 14, to_hour: 22, detail: "Nobody is rostered 14:00–22:00" },
          { kind: "min_rest", date: `${DAY}`, employee_id: "e-2", employee_name: "Ben Das", from_hour: null, to_hour: null, detail: "Only 8 h rest before this shift (minimum 11 h)" },
        ],
      }),
    );
    const user = userEvent.setup();
    renderAt(`/shifts?view=timeline&from=${DAY}&days=7`);
    const list = await screen.findByRole("list", { name: "Roster warnings" });
    expect(within(list).getByText(/Nobody is rostered 14:00–22:00/)).toBeInTheDocument();
    expect(within(list).getByText(/Only 8 h rest/)).toBeInTheDocument();
    expect(screen.getAllByTestId("coverage-gap")).toHaveLength(1);
    await user.click(screen.getByRole("tab", { name: "Roster" }));
    expect(await screen.findByRole("list", { name: "Roster warnings" })).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "List" }));
    expect(screen.queryByRole("list", { name: "Roster warnings" })).toBeNull();
  });

  it("O38: a pending swap shows as pending, and Approve appears only when the server says this person may decide", async () => {
    const pending = (can: boolean) =>
      roster({}, [
        day(`${DAY}`, {
          change: { id: "ch-1", kind: "swap", status: "pending", shift_id: "s-night", shift_name: "Night", swap_id: "sw-1", can_decide: can },
        }),
      ]);
    vi.mocked(timeLeaveApi.getRoster).mockResolvedValue(pending(false));
    vi.mocked(timeLeaveApi.decideRosterChange).mockResolvedValue({} as never);
    const user = userEvent.setup();
    const { unmount } = renderAt(`/shifts?view=roster&from=${DAY}&days=7`);
    expect(await screen.findByTestId("cell-change")).toHaveTextContent("Pending: Night");
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    unmount();

    vi.mocked(timeLeaveApi.getRoster).mockResolvedValue(pending(true));
    renderAt(`/shifts?view=roster&from=${DAY}&days=7`);
    await user.click(await screen.findByRole("button", { name: "Approve" }));
    await waitFor(() => expect(timeLeaveApi.decideRosterChange).toHaveBeenCalledWith("ch-1", true));
  });

  it("O40: a change made in the grid is a draft until published, and Publish shows only when the server allows it", async () => {
    vi.mocked(timeLeaveApi.createRosterChange).mockResolvedValue({} as never);
    vi.mocked(timeLeaveApi.publishRoster).mockResolvedValue({} as never);
    const user = userEvent.setup();
    const { unmount } = renderAt(`/shifts?view=roster&from=${DAY}&days=7`);
    const row = (await screen.findByText("Asha Rao")).closest("tr") as HTMLElement;
    expect(screen.queryByRole("button", { name: /^Publish/ })).toBeNull();
    await user.click(within(row).getByRole("button", { name: "Morning" }));
    await user.selectOptions(screen.getByLabelText(`Shift for Asha Rao on ${DAY}`), "s-night");
    await waitFor(() =>
      expect(timeLeaveApi.createRosterChange).toHaveBeenCalledWith({ kind: "assign", employee_id: "e-1", date: `${DAY}`, shift_id: "s-night" }),
    );
    expect(await screen.findByRole("status")).toHaveTextContent("Draft saved: publish to make it live.");
    unmount();

    vi.mocked(timeLeaveApi.getRoster).mockResolvedValue(roster({ can_publish: true, draft_count: 2 }));
    renderAt(`/shifts?view=roster&from=${DAY}&days=7`);
    await user.click(await screen.findByRole("button", { name: "Publish 2 changes" }));
    await waitFor(() => expect(timeLeaveApi.publishRoster).toHaveBeenCalledWith(`${DAY}`, `${WEEK_END}`));
  });

  it("O41: the first column is frozen in the timeline and the roster grid", async () => {
    const user = userEvent.setup();
    renderAt(`/shifts?view=timeline&from=${DAY}&days=7`);
    expect((await screen.findByText("Asha Rao")).closest("th")).toHaveClass("grid-frozen");
    await user.click(screen.getByRole("tab", { name: "Roster" }));
    expect((await screen.findByText("Asha Rao")).closest("th")).toHaveClass("grid-frozen");
  });

  it("exports the mode on screen with the same filter", async () => {
    vi.mocked(timeLeaveApi.exportRoster).mockResolvedValue();
    const user = userEvent.setup();
    renderAt(`/shifts?view=calendar&from=${DAY}&days=7&shift_id=s-night`);
    await screen.findByLabelText("Calendar view");
    await user.click(screen.getByRole("button", { name: "Export" }));
    expect(timeLeaveApi.exportRoster).toHaveBeenCalledWith("calendar", {
      from: `${DAY}`,
      to: `${WEEK_END}`,
      department_id: undefined,
      location_id: undefined,
      shift_id: "s-night",
    });
  });

  // Package 25 phase 3 (finding 26): a day that has passed is corrected, not drafted, and a
  // correction can be cleared. Both need time_leave.shifts configure company.
  const PAST = isoIn(-3);

  it("HR corrects a day that has passed instead of drafting it", async () => {
    vi.mocked(timeLeaveApi.getRoster).mockResolvedValue(roster({}, [day(PAST)]));
    vi.mocked(timeLeaveApi.setShiftOverride).mockResolvedValue({} as never);
    const user = userEvent.setup();
    renderAt(`/shifts?view=roster&from=${PAST}&days=7`);
    const row = (await screen.findByText("Asha Rao")).closest("tr") as HTMLElement;
    await user.click(within(row).getByRole("button", { name: "Morning" }));
    await user.selectOptions(screen.getByLabelText(`Shift for Asha Rao on ${PAST}`), "s-night");
    await waitFor(() =>
      expect(timeLeaveApi.setShiftOverride).toHaveBeenCalledWith({ employee_id: "e-1", date: PAST, shift_id: "s-night" }),
    );
    expect(timeLeaveApi.createRosterChange).not.toHaveBeenCalled();
    expect(await screen.findByRole("status")).toHaveTextContent("Day corrected.");
  });

  it("HR clears a correction; a coming day offers no clear", async () => {
    vi.mocked(timeLeaveApi.getRoster).mockResolvedValue(
      roster({}, [day(PAST, { override_id: "ov-1" }), day(DAY, { override_id: "ov-2" })]),
    );
    vi.mocked(timeLeaveApi.deleteShiftOverride).mockResolvedValue();
    const user = userEvent.setup();
    renderAt(`/shifts?view=roster&from=${PAST}&days=21`);
    await user.click(await screen.findByRole("button", { name: `Clear the correction for Asha Rao on ${PAST}` }));
    await waitFor(() => expect(timeLeaveApi.deleteShiftOverride).toHaveBeenCalledWith("ov-1"));
    expect(screen.queryByRole("button", { name: `Clear the correction for Asha Rao on ${DAY}` })).toBeNull();
  });

  it("without shift configure a past day cannot be changed or cleared", async () => {
    vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
      status: "authenticated",
      user: {
        id: "u-mgr",
        email: "mgr@acme.test",
        role: "manager",
        company_id: "c1",
        is_active: true,
        must_change_password: false,
        employee: null,
        permissions: [],
        // A team lead who may plan the team's coming days, but not configure shifts.
        grants: {
          ...defaultGrants("manager"),
          "time_leave.shift_assignments": { level: "operate", mode: "default", scope: "team" },
        },
      } as AuthContextModule.CurrentUser,
      login: vi.fn(),
      establishSession: vi.fn(),
      logout: vi.fn(),
      sessionExpired: false,
    });
    vi.mocked(timeLeaveApi.getRoster).mockResolvedValue(
      roster({}, [day(PAST, { override_id: "ov-1" }), day(DAY, { shift_name: "Later" })]),
    );
    renderAt(`/shifts?view=roster&from=${PAST}&days=21`);
    const row = (await screen.findByText("Asha Rao")).closest("tr") as HTMLElement;
    expect(within(row).getByRole("button", { name: "Later" })).toBeInTheDocument();
    expect(within(row).queryByRole("button", { name: "Morning" })).toBeNull();
    expect(screen.queryByRole("button", { name: /Clear the correction/ })).toBeNull();
  });
});
