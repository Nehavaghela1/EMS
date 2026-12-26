import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { CompanyDetailDialog } from "../components/CompanyDetailDialog";
import { CloseCompanyCard } from "../components/CloseCompanyCard";
import { SessionsCard } from "../components/SessionsCard";
import { ActivatePage } from "../pages/ActivatePage";
import * as identityApi from "../api";
import * as sessions from "../sessions";
import * as payrollApi from "../../payroll/api";
import * as AuthContextModule from "../../../app/auth-context";

// Package 25 phase 3, identity (finding 28): the screens for correcting a company's
// tax IDs and country, closing and reopening a company, signing out everywhere, the
// owner closing their own company, and the live username check at activation.

const logout = vi.fn();

function authAs(role: string | null): AuthContextModule.AuthContextValue {
  const user = role ? ({ id: "u1", role, grants: {} } as unknown as AuthContextModule.CurrentUser) : null;
  return {
    status: role ? "authenticated" : "unauthenticated",
    user,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout,
    sessionExpired: false,
  };
}

function detail(overrides: Partial<identityApi.CompanyDetailResponse> = {}): identityApi.CompanyDetailResponse {
  return {
    id: "c1",
    name: "Acme Ltd",
    code: "ACME01",
    email: "hr@acme.test",
    industry: "IT",
    country: "IN",
    currency: "INR",
    status: "active",
    is_active: true,
    phone: "9999999999",
    city: "Pune",
    pan_number: "•••••••34A",
    gst_number: "••••••••••••1Z5",
    created_at: "2026-01-01T00:00:00Z",
    rejection_reason: null,
    approved_at: "2026-01-02T00:00:00Z",
    counts: { employees: 12, users: 10 },
    ...overrides,
  };
}

function renderDialog(onChanged = vi.fn()) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <CompanyDetailDialog companyId="c1" onClose={vi.fn()} onChanged={onChanged} />
    </QueryClientProvider>,
  );
  return onChanged;
}

beforeEach(() => {
  vi.restoreAllMocks();
  logout.mockReset();
  vi.spyOn(payrollApi, "listSupportedRegions").mockResolvedValue([
    { code: "IN", name: "India", states: [] },
    { code: "AE", name: "United Arab Emirates", states: [] },
  ]);
});

describe("Super admin company dialog", () => {
  it("has no status dropdown and saves only the fields that changed", async () => {
    const user = userEvent.setup();
    vi.spyOn(identityApi, "getCompanyDetail").mockResolvedValue(detail());
    const update = vi.spyOn(identityApi, "updateCompanyByAdmin").mockResolvedValue(detail());
    const onChanged = renderDialog();

    await user.click(await screen.findByRole("button", { name: "Edit details" }));
    expect(screen.queryByLabelText(/status/i)).not.toBeInTheDocument();
    const city = screen.getByLabelText("City");
    await user.clear(city);
    await user.type(city, "Surat");
    await screen.findByRole("option", { name: "United Arab Emirates (AE)" });
    await user.selectOptions(screen.getByLabelText("Country"), "AE");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(update).toHaveBeenCalledWith("c1", { city: "Surat", country: "AE" }));
    expect(onChanged).toHaveBeenCalled();
    expect(await screen.findByText("Company details saved.")).toBeInTheDocument();
  });

  it("lets PAN and GSTIN be corrected only after Show, and never sends the masked value", async () => {
    const user = userEvent.setup();
    const get = vi
      .spyOn(identityApi, "getCompanyDetail")
      .mockImplementation(async (_id, reveal) =>
        reveal ? detail({ pan_number: "AAACA1234A", gst_number: "24AAACA1234A1Z5" }) : detail(),
      );
    const update = vi.spyOn(identityApi, "updateCompanyByAdmin").mockResolvedValue(detail());
    renderDialog();

    await user.click(await screen.findByRole("button", { name: "Edit details" }));
    expect(screen.queryByLabelText("PAN")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Show to correct" }));
    expect(get).toHaveBeenCalledWith("c1", true);

    const pan = await screen.findByLabelText("PAN");
    expect(pan).toHaveValue("AAACA1234A");
    await user.clear(pan);
    await user.type(pan, "aaacb5678b");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(update).toHaveBeenCalledWith("c1", { pan_number: "AAACB5678B" }));
  });

  it("deactivates with a reason, then offers Reactivate", async () => {
    const user = userEvent.setup();
    const get = vi.spyOn(identityApi, "getCompanyDetail").mockResolvedValueOnce(detail());
    const off = vi.spyOn(identityApi, "deactivateCompanyByAdmin").mockResolvedValue(undefined);
    const on = vi.spyOn(identityApi, "reactivateCompanyByAdmin").mockResolvedValue(detail());
    renderDialog();

    await user.click(await screen.findByRole("button", { name: "Deactivate…" }));
    await user.click(screen.getByRole("button", { name: "Deactivate company" }));
    expect(off).not.toHaveBeenCalled();
    expect(screen.getByRole("alert")).toHaveTextContent(/give a reason/i);

    get.mockResolvedValueOnce(detail({ is_active: false }));
    await user.type(screen.getByLabelText("Reason for deactivating"), "Unpaid invoices");
    await user.click(screen.getByRole("button", { name: "Deactivate company" }));
    expect(off).toHaveBeenCalledWith("c1", "Unpaid invoices");
    expect(await screen.findByText("Deactivated")).toBeInTheDocument();

    get.mockResolvedValueOnce(detail());
    await user.click(screen.getByRole("button", { name: "Reactivate company" }));
    expect(on).toHaveBeenCalledWith("c1");
    expect(await screen.findByText(/reactivated/i)).toBeInTheDocument();
  });
});

describe("Sign out everywhere", () => {
  it("asks first, ends every session, then signs this device out", async () => {
    const user = userEvent.setup();
    vi.spyOn(AuthContextModule, "useAuth").mockReturnValue(authAs("employee"));
    vi.spyOn(sessions, "listSessions").mockResolvedValue([]);
    const all = vi.spyOn(sessions, "signOutEverywhere").mockResolvedValue(undefined);
    render(<SessionsCard />);

    await user.click(screen.getByRole("button", { name: "Sign out everywhere" }));
    expect(all).not.toHaveBeenCalled();
    const dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "Sign out everywhere" }));
    await waitFor(() => expect(logout).toHaveBeenCalled());
    expect(all).toHaveBeenCalledTimes(1);
  });
});

describe("Owner closes the company", () => {
  it("is hidden from someone without company.lifecycle", () => {
    vi.spyOn(AuthContextModule, "useAuth").mockReturnValue(authAs("hr_admin"));
    render(<CloseCompanyCard />);
    expect(screen.queryByText("Close this company")).not.toBeInTheDocument();
  });

  it("needs a reason and the password, then signs out", async () => {
    const user = userEvent.setup();
    vi.spyOn(AuthContextModule, "useAuth").mockReturnValue(authAs("owner"));
    const close = vi.spyOn(identityApi, "deactivateMyCompany").mockResolvedValue(undefined);
    render(<CloseCompanyCard />);

    await user.click(screen.getByRole("button", { name: "Close company…" }));
    const submit = screen.getByRole("button", { name: "Close company" });
    expect(submit).toBeDisabled();
    await user.type(screen.getByLabelText("Reason"), "Business wound up");
    await user.type(screen.getByLabelText("Your password"), "Secret123!");
    await user.click(submit);

    expect(close).toHaveBeenCalledWith("Business wound up", "Secret123!");
    await waitFor(() => expect(logout).toHaveBeenCalled());
  });
});

describe("Activation username check", () => {
  it("says a username is taken when the field is left", async () => {
    const user = userEvent.setup();
    vi.spyOn(AuthContextModule, "useAuth").mockReturnValue(authAs(null));
    vi.spyOn(identityApi, "previewActivation").mockResolvedValue({
      employee_name: "Asha",
      company_name: "Acme Ltd",
      email: "asha@acme.test",
      expires_at: "2099-01-01T00:00:00Z",
    } as unknown as Awaited<ReturnType<typeof identityApi.previewActivation>>);
    const check = vi.spyOn(identityApi, "checkUsernameAvailable").mockResolvedValue(false);
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={["/activate/tok123"]}>
          <Routes>
            <Route path="/activate/:token" element={<ActivatePage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );

    await user.type(await screen.findByLabelText("Choose a username"), "asha");
    await user.tab();
    expect(check).toHaveBeenCalledWith("asha", "tok123");
    expect(await screen.findByText(/already taken/i)).toBeInTheDocument();
  });
});
