import { render, screen } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { LocationListPage } from "../pages/LocationListPage";
import * as identity from "../../identity/api";
import * as AuthContextModule from "../../../app/auth-context";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

/** Package 20: the list header loads saved views through react-query. */
function testQueryClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } });
}

/**
 * UI-01 paired permission test. Both cases render the same page with the same network
 * data and the same role; only the company.locations grant differs. The list loads with
 * GET /companies/locations (view); add, edit, set as head office, deactivate and
 * reactivate all need configure at company scope.
 */

type Level = "view" | "configure";

const base = { company_id: "c1", created_at: "", updated_at: "", address_line1: "", city: "", state: "", postal_code: "" };
const LOCATIONS: identity.CompanyLocation[] = [
  { ...base, id: "hq", name: "Head Office", code: "HQ", country: "IN", is_primary: true, is_active: true },
  { ...base, id: "br", name: "Pune Branch", code: "PNQ", country: "IN", is_primary: false, is_active: true },
  { ...base, id: "old", name: "Old Site", code: "OLD", country: "IN", is_primary: false, is_active: false },
];

/** Every control that changes a location: absent for view, present for configure. */
const GATED: { role: "link" | "button"; name: RegExp }[] = [
  { role: "link", name: /add location/i },
  { role: "link", name: /^edit pune branch$/i },
  { role: "button", name: /set as head office/i },
  { role: "button", name: /^deactivate pune branch$/i },
  { role: "button", name: /^reactivate old site$/i },
];

function signIn(level: Level) {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      id: "u1",
      email: "hr@acme.test",
      role: "hr_admin",
      company_id: "c1",
      is_active: true,
      must_change_password: false,
      employee: null,
      permissions: [],
      grants: { "company.locations": { level, scope: "company", mode: "role" } },
    } as AuthContextModule.CurrentUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
}

async function renderAs(level: Level) {
  signIn(level);
  render(
    <QueryClientProvider client={testQueryClient()}><MemoryRouter initialEntries={["/settings/locations"]}>
      <LocationListPage />
    </MemoryRouter></QueryClientProvider>,
  );
  expect(await screen.findByText("Pune Branch")).toBeInTheDocument();
}

describe("UI-01: LocationListPage draws only what company.locations allows", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(identity, "listLocations").mockResolvedValue(LOCATIONS);
  });

  it("A: view grant shows the list with no change controls", async () => {
    await renderAs("view");
    expect(screen.queryByRole("button", { name: /\b(add|create|edit|delete|save)\b/i })).toBeNull();
    for (const c of GATED) expect(screen.queryByRole(c.role, { name: c.name })).toBeNull();
  });

  it("B: configure grant shows every change control", async () => {
    await renderAs("configure");
    for (const c of GATED) expect((await screen.findAllByRole(c.role, { name: c.name })).length).toBeGreaterThan(0);
  });
});
