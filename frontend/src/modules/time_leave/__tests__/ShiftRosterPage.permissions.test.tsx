import { render, screen } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ShiftRosterPage } from "../pages/ShiftRosterPage";
import * as timeLeaveApi from "../api";
import * as hrApi from "../../hr/api";
import * as AuthContextModule from "../../../app/auth-context";

/**
 * UI-01 paired permission test. Both cases render the same page with the same network
 * data and the same role; only the grant level differs. Every rotation, assignment and
 * one-day change is written through a /shifts route guarded by time_leave.shifts
 * configure company; the page reads with time_leave.shifts view.
 */

vi.mock("../api");
vi.mock("../../hr/api");

type Level = "view" | "configure";

/** Every key the page loads. */
const KEYS = ["time_leave.shifts", "hr.employees", "hr.departments", "hr.groups"];

const SHIFTS = [
  { id: "s-morning", name: "Morning", start_time: "06:00:00", end_time: "14:00:00", break_minutes: 30, night_allowance: "0.00", shift_allowance: "100.00", is_active: true, created_at: "2026-01-01T00:00:00Z" },
  { id: "s-night", name: "Night", start_time: "22:00:00", end_time: "06:00:00", break_minutes: 30, night_allowance: "200.00", shift_allowance: "0.00", is_active: true, created_at: "2026-01-01T00:00:00Z" },
] as timeLeaveApi.Shift[];

const page = <T,>(items: T[]) => ({ items, total: items.length, page: 1, limit: 100, pages: 1, has_next: false });

function signIn(level: Level) {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      id: "u-hr",
      email: "hr@acme.test",
      role: "hr_admin",
      company_id: "c1",
      is_active: true,
      must_change_password: false,
      employee: null,
      permissions: [],
      grants: Object.fromEntries(KEYS.map((k) => [k, { level, scope: "company", mode: "role" }])),
    } as AuthContextModule.CurrentUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
}

async function renderAs(level: Level) {
  signIn(level);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  render(
    <QueryClientProvider client={client}>
      <ShiftRosterPage />
    </QueryClientProvider>,
  );
  expect(await screen.findByText("Night · Night · Off")).toBeInTheDocument();
  expect(await screen.findByText(/Department: Operations/)).toBeInTheDocument();
  expect(await screen.findByText("Asha Rao", { selector: "td" })).toBeInTheDocument();
}

/** Controls that change rotations or the roster; absent for view, present for configure. */
const GATED_BUTTONS: (RegExp | string)[] = [
  /^edit$/i,
  /^delete$/i,
  /create rotation/i,
  /add a day/i,
  "5 on, 2 off",
  /assign rotation/i,
  /^remove$/i,
  "Night", // a roster cell: clicking it changes that one day
  "Off",
];
const GATED_INPUTS: string[] = ["Rotation name", "Day 1 of the pattern"];

describe("UI-01: ShiftRosterPage draws only what time_leave.shifts allows", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(timeLeaveApi.listShifts).mockResolvedValue(page(SHIFTS) as never);
    vi.mocked(timeLeaveApi.listRotations).mockResolvedValue([
      { id: "rot-1", name: "Four on four off", pattern: ["s-night", "s-night", null], is_active: true, created_at: "2026-01-01T00:00:00Z" },
    ]);
    vi.mocked(timeLeaveApi.listRotationAssignments).mockResolvedValue([
      { id: "as-1", rotation_id: "rot-1", employee_id: null, department_id: "d-1", group_id: null, anchor_date: "2026-12-07", effective_to: null },
    ]);
    vi.mocked(timeLeaveApi.getRoster).mockResolvedValue({
      rows: [
        {
          employee_id: "e-1",
          employee_name: "Asha Rao",
          employee_code: "E001",
          days: [
            { date: "2026-12-14", shift_id: "s-night", shift_name: "Night", source: "rotation", day_off: false },
            { date: "2026-12-15", shift_id: null, shift_name: null, source: "rotation", day_off: true },
          ],
        },
      ],
    });
    vi.mocked(hrApi.listEmployees).mockResolvedValue(page([{ id: "e-1", first_name: "Asha", last_name: "Rao" }]) as never);
    vi.mocked(hrApi.listDepartments).mockResolvedValue(page([{ id: "d-1", name: "Operations" }]) as never);
    vi.mocked(hrApi.listGroups).mockResolvedValue([]);
  });

  it("A: a view grant shows rotations, assignments and the roster read-only", async () => {
    await renderAs("view");
    expect(screen.queryByRole("button", { name: /add|create|edit|delete|save/i })).toBeNull();
    for (const name of GATED_BUTTONS) {
      expect(screen.queryByRole("button", { name })).toBeNull();
    }
    for (const label of GATED_INPUTS) {
      expect(screen.queryByLabelText(label)).toBeNull();
    }
  });

  it("B: a configure grant draws every control", async () => {
    await renderAs("configure");
    for (const name of GATED_BUTTONS) {
      expect((await screen.findAllByRole("button", { name })).length).toBeGreaterThan(0);
    }
    for (const label of GATED_INPUTS) {
      expect(screen.getByLabelText(label)).toBeInTheDocument();
    }
  });
});
