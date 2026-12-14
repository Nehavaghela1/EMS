import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { HolidaysPage } from "../pages/HolidaysPage";
import * as timeLeaveApi from "../api";
import * as identityApi from "../../identity/api";
import * as hrApi from "../../hr/api";
import * as AuthContextModule from "../../../app/auth-context";
import { ToastProvider } from "../../../app/toast-context";
import { defaultGrants } from "../../../test-utils/defaultGrants";

vi.mock("../api");
vi.mock("../../identity/api");
vi.mock("../../hr/api");

// The page compares dates with today, so the holidays are put in next year.
const NEXT = new Date().getFullYear() + 1;

const holidays: timeLeaveApi.Holiday[] = [
  { id: "hol-1", name: "Republic Day", date: `${NEXT}-01-26`, is_optional: false, applies_to_department_id: null },
  {
    id: "hol-2",
    name: "Diwali",
    date: `${NEXT}-11-08`,
    is_optional: true,
    applies_to_department_id: null,
    description: "Festival of lights",
  },
  {
    id: "hol-3",
    name: "Founders Day",
    date: `${NEXT}-03-04`,
    is_optional: false,
    applies_to_department_id: null,
    applies_to_location_id: "loc-1",
  },
];

function renderPage(role: "hr_admin" | "employee" = "hr_admin") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  const user = { id: "usr-1", company_id: "cmp-1", email: "x@example.com", role, grants: defaultGrants(role) };
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user,
    login: vi.fn(),
    logout: vi.fn(),
    establishSession: vi.fn(),
    sessionExpired: false,
  } as never);
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <HolidaysPage />
      </ToastProvider>
    </QueryClientProvider>,
  );
}

describe("HolidaysPage (4.7, WP38)", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.spyOn(window, "confirm").mockReturnValue(true);
    vi.mocked(timeLeaveApi.listHolidays).mockResolvedValue(holidays);
    vi.mocked(timeLeaveApi.getMyOptionalHolidays).mockResolvedValue({
      year: NEXT,
      allowed: 2,
      used: 0,
      holidays: [{ holiday: holidays[1], taken: false, claim_id: null }],
    });
    vi.mocked(timeLeaveApi.getHolidayRegions).mockResolvedValue({ IN: { name: "India", states: ["Gujarat", "Kerala"] } });
    vi.mocked(timeLeaveApi.previewRegionalHolidays).mockResolvedValue([
      { name: "New Year's Day", date: `${NEXT}-01-01`, is_optional: false },
    ]);
    vi.mocked(timeLeaveApi.createHoliday).mockResolvedValue(holidays[0]);
    vi.mocked(timeLeaveApi.updateHoliday).mockResolvedValue(holidays[0]);
    vi.mocked(timeLeaveApi.deleteHoliday).mockResolvedValue();
    vi.mocked(timeLeaveApi.takeOptionalHoliday).mockResolvedValue();
    vi.mocked(timeLeaveApi.copyHolidayYear).mockResolvedValue({ copied: 3, skipped: 0 });
    vi.mocked(timeLeaveApi.importRegionalHolidays).mockResolvedValue({
      message: "ok",
      imported_count: 1,
      total_holidays: 1,
      holidays: [],
    });
    vi.mocked(identityApi.listLocations).mockResolvedValue([{ id: "loc-1", name: "Pune office" }] as never);
    vi.mocked(identityApi.getMyCompany).mockResolvedValue({ id: "cmp-1", country: "IN", state: "Kerala" } as never);
    vi.mocked(hrApi.listDepartments).mockResolvedValue({ items: [], total: 0, page: 1, limit: 100, pages: 1 } as never);
  });

  it("lists holidays with type, description and who each applies to", async () => {
    renderPage();
    const row = (await screen.findByText("Founders Day")).closest("tr") as HTMLElement;
    expect(within(row).getByText("Pune office")).toBeInTheDocument();
    expect(screen.getByText("Festival of lights")).toBeInTheDocument();
    expect(within(screen.getByText("Diwali").closest("tr") as HTMLElement).getByText("Optional")).toBeInTheDocument();
  });

  it("an employee sees no HR actions but can take an optional holiday", async () => {
    const user = userEvent.setup();
    renderPage("employee");
    expect(await screen.findByText(/0 of 2 taken/)).toBeInTheDocument();
    expect(screen.queryByText(/Add holiday/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Import public holidays/)).not.toBeInTheDocument();
    const row = screen.getByText("Diwali").closest("tr") as HTMLElement;
    await user.click(within(row).getByRole("button", { name: "Take" }));
    await waitFor(() => expect(timeLeaveApi.takeOptionalHoliday).toHaveBeenCalledWith("hol-2"));
    // A mandatory holiday has nothing to take.
    expect(within(screen.getByText("Republic Day").closest("tr") as HTMLElement).queryByRole("button")).toBeNull();
  });

  it("HR adds a holiday for one location with a description", async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByText("Republic Day");
    await user.click(screen.getByRole("button", { name: "+ Add holiday" }));
    await user.type(screen.getByLabelText("Name"), "  Onam  ");
    await user.type(screen.getByLabelText("Date"), `${NEXT}-08-26`);
    await user.type(screen.getByLabelText("Description (optional)"), "Kerala office only");
    await user.selectOptions(screen.getByLabelText("Location"), "loc-1");
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Add holiday" }));
    await waitFor(() =>
      expect(timeLeaveApi.createHoliday).toHaveBeenCalledWith({
        name: "Onam",
        date: `${NEXT}-08-26`,
        is_optional: false,
        description: "Kerala office only",
        applies_to_location_id: "loc-1",
        applies_to_department_id: null,
      }),
    );
  });

  it("HR edits, removes and copies to next year", async () => {
    const user = userEvent.setup();
    renderPage();
    const row = (await screen.findByText("Republic Day")).closest("tr") as HTMLElement;
    await user.click(within(row).getByRole("button", { name: "Edit" }));
    const name = screen.getByLabelText("Name");
    await user.clear(name);
    await user.type(name, "Constitution Day");
    await user.click(screen.getByRole("button", { name: "Save holiday" }));
    await waitFor(() =>
      expect(timeLeaveApi.updateHoliday).toHaveBeenCalledWith("hol-1", expect.objectContaining({ name: "Constitution Day" })),
    );
    await user.click(within(row).getByRole("button", { name: "Remove Republic Day" }));
    await waitFor(() => expect(timeLeaveApi.deleteHoliday).toHaveBeenCalledWith("hol-1"));
    const year = new Date().getFullYear();
    await user.click(screen.getByRole("button", { name: `Copy to ${year + 1}` }));
    await waitFor(() => expect(timeLeaveApi.copyHolidayYear).toHaveBeenCalledWith(year, year + 1));
  });

  it("import starts from the company's own country and region", async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByText("Republic Day");
    await user.click(screen.getByRole("button", { name: "Import public holidays" }));
    expect(await screen.findByText("New Year's Day")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByLabelText("Region")).toHaveValue("Kerala"));
    await user.click(screen.getByRole("button", { name: "Import 1 holidays" }));
    await waitFor(() =>
      expect(timeLeaveApi.importRegionalHolidays).toHaveBeenCalledWith({
        country: "IN",
        state: "Kerala",
        year: new Date().getFullYear(),
      }),
    );
  });
});
