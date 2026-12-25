import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AxiosError, type AxiosResponse } from "axios";
import { LocationListPage } from "../pages/LocationListPage";
import { LocationFormPage } from "../pages/LocationFormPage";
import * as identity from "../../identity/api";
import * as AuthContextModule from "../../../app/auth-context";
import { INDIA_LOCALE } from "../../../test-utils/locale";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

/** Package 20: the list header loads saved views through react-query. */
function testQueryClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } });
}

/** Package 1.10 (closes the 1.6 gaps): edit with country, head office, deactivate / reactivate. */

const base = { company_id: "c", created_at: "", updated_at: "", address_line1: "", city: "", state: "", postal_code: "" };
const HQ: identity.CompanyLocation = { ...base, id: "hq", name: "Head Office", code: "HQ", country: "IN", is_primary: true, is_active: true };
const BR: identity.CompanyLocation = { ...base, id: "br", name: "Pune Branch", code: "PNQ", country: "IN", is_primary: false, is_active: true };
const OLD: identity.CompanyLocation = { ...base, id: "old", name: "Old Site", code: "OLD", country: "IN", is_primary: false, is_active: false };

function row(name: string) {
  return screen.getByText(name).closest("tr") as HTMLElement;
}

describe("1.10 Location actions", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    // A new location starts in the company's own country, read from the session (work prompt 34).
    vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
      status: "authenticated",
      user: { id: "u-1", email: "o@acme.test", role: "owner", company_id: "c", locale: INDIA_LOCALE } as AuthContextModule.CurrentUser,
      login: vi.fn(),
      establishSession: vi.fn(),
      logout: vi.fn(),
      sessionExpired: false,
    });
    vi.spyOn(identity, "listLocations").mockResolvedValue([HQ, BR, OLD]);
  });

  it("the head office has no deactivate or set-as-head-office button", async () => {
    render(<QueryClientProvider client={testQueryClient()}><MemoryRouter><LocationListPage /></MemoryRouter></QueryClientProvider>);
    await screen.findByText("Pune Branch");
    const hq = row("HQ");
    expect(within(hq).queryByRole("button", { name: /deactivate/i })).not.toBeInTheDocument();
    expect(within(hq).queryByRole("button", { name: "Set as head office" })).not.toBeInTheDocument();
    expect(within(hq).getByRole("link", { name: "Edit Head Office" })).toHaveAttribute("href", "/settings/locations/hq/edit");
  });

  it("sets a branch as head office, deactivates and reactivates", async () => {
    const user = userEvent.setup();
    const head = vi.spyOn(identity, "setHeadOffice").mockResolvedValue(BR);
    const off = vi.spyOn(identity, "deactivateLocation").mockResolvedValue(undefined);
    const on = vi.spyOn(identity, "reactivateLocation").mockResolvedValue(undefined);
    render(<QueryClientProvider client={testQueryClient()}><MemoryRouter><LocationListPage /></MemoryRouter></QueryClientProvider>);
    await screen.findByText("Pune Branch");
    await user.click(within(row("PNQ")).getByRole("button", { name: "Set as head office" }));
    expect(head).toHaveBeenCalledWith("br");
    await user.click(screen.getByRole("button", { name: "Deactivate Pune Branch" }));
    expect(off).toHaveBeenCalledWith("br");
    expect(within(row("OLD")).getByText("Inactive")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Reactivate Old Site" }));
    expect(on).toHaveBeenCalledWith("old");
  });

  it("shows the server's refusal", async () => {
    const user = userEvent.setup();
    vi.spyOn(identity, "deactivateLocation").mockRejectedValue(
      new AxiosError("x", "ERR", undefined, undefined, {
        status: 409,
        data: { error: { code: "conflict", message: "Employees are still assigned to this location.", details: null, request_id: "r" } },
      } as AxiosResponse),
    );
    render(<QueryClientProvider client={testQueryClient()}><MemoryRouter><LocationListPage /></MemoryRouter></QueryClientProvider>);
    await user.click(await screen.findByRole("button", { name: "Deactivate Pune Branch" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Employees are still assigned to this location.");
  });

  it("edits a location's country without touching the head office", async () => {
    const user = userEvent.setup();
    const update = vi.spyOn(identity, "updateLocation").mockResolvedValue(BR);
    render(
      <QueryClientProvider client={testQueryClient()}><MemoryRouter initialEntries={["/settings/locations/br/edit"]}>
        <Routes>
          <Route path="/settings/locations/:id/edit" element={<LocationFormPage />} />
          <Route path="/settings/locations" element={<p>List</p>} />
        </Routes>
      </MemoryRouter></QueryClientProvider>,
    );
    const country = await screen.findByLabelText("Country (2-letter code)");
    expect(await screen.findByDisplayValue("Pune Branch")).toBeInTheDocument();
    expect(screen.queryByLabelText(/head office/i)).not.toBeInTheDocument();
    await user.clear(country);
    await user.type(country, "ae");
    await user.click(screen.getByRole("button", { name: /save|create|update/i }));
    expect(update).toHaveBeenCalledWith("br", expect.objectContaining({ country: "AE", name: "Pune Branch" }));
    expect(update.mock.calls[0][1]).not.toHaveProperty("is_primary");
    expect(await screen.findByText("List")).toBeInTheDocument();
  });
});
