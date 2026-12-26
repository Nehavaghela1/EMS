import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { AssetCategoriesPage, AssetDepreciationPage } from "../pages/AssetLifecyclePages";
import { FnfAssetRecoveryCard } from "../components/FnfAssetRecoveryCard";
import * as assets from "../assetApi";
import * as savedViews from "../../../shared/api/savedViews";
import * as AuthContextModule from "../../../app/auth-context";

/** Package 25 (finding 9): depreciation by useful life reaches the category form and the
 * value list, and the F&F asset-recovery override reaches a screen. Only the network layer
 * is mocked. */

type Grant = { level: string; scope: string; mode: string };
const g = (level: string, scope: string): Grant => ({ level, scope, mode: "allow" });

function signIn(grants: Record<string, Grant>, role = "hr_admin") {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: { id: "u1", email: "hr@acme.test", role, company_id: "c", grants } as unknown as AuthContextModule.CurrentUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
}

function renderWith(node: ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{node}</MemoryRouter>
    </QueryClientProvider>,
  );
}

function assignment(over: Partial<assets.AssetAssignmentItem> = {}): assets.AssetAssignmentItem {
  return {
    id: "as1",
    company_id: "c",
    asset_id: "a1",
    employee_id: "e1",
    assigned_on: "2026-01-01",
    assigned_by: null,
    returned_on: "2026-12-01",
    condition_out: "good",
    condition_in: "damaged",
    outcome: "damaged",
    recovery_amount: "12000.00",
    waived: false,
    waived_by: null,
    waived_reason: null,
    fnf_override_amount: null,
    fnf_override_by: null,
    fnf_override_reason: null,
    notes: null,
    created_at: "2026-01-01T00:00:00Z",
    asset_code: "LAP-01",
    asset_name: "MacBook",
    asset_category: "Laptop",
    effective_recovery_amount: "12000.00",
    ...over,
  };
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(savedViews, "listSavedViews").mockResolvedValue([]);
});

describe("category depreciation basis", () => {
  it("takes either a yearly rate or a useful life, and sends only the one filled in", async () => {
    signIn({ "hr.employees": g("operate", "company") });
    vi.spyOn(assets, "listAssetCategories").mockResolvedValue([]);
    const create = vi.spyOn(assets, "createAssetCategory").mockResolvedValue({
      id: "cat1", name: "Laptop", code: "LAP", depreciation_rate_percent: null,
      useful_life_months: 36, is_active: true, asset_count: 0,
    });
    const user = userEvent.setup();
    renderWith(<AssetCategoriesPage />);
    await user.click(await screen.findByRole("button", { name: "Add category" }));
    await user.type(screen.getByLabelText(/Name/), "Laptop");
    await user.type(screen.getByLabelText(/Code/), "LAP");
    await user.type(screen.getByLabelText(/Useful life/), "36");
    expect(screen.getByLabelText(/Depreciation % a year/)).toBeDisabled();
    await user.click(screen.getByRole("button", { name: /Save/ }));
    await waitFor(() => expect(create).toHaveBeenCalled());
    expect(create.mock.calls[0][0]).toMatchObject({ depreciation_rate_percent: null, useful_life_months: 36 });
  });

  it("locks the useful life once a yearly rate is typed", async () => {
    signIn({ "hr.employees": g("operate", "company") });
    vi.spyOn(assets, "listAssetCategories").mockResolvedValue([]);
    const user = userEvent.setup();
    renderWith(<AssetCategoriesPage />);
    await user.click(await screen.findByRole("button", { name: "Add category" }));
    await user.type(screen.getByLabelText(/Depreciation % a year/), "25");
    expect(screen.getByLabelText(/Useful life/)).toBeDisabled();
  });
});

describe("value list", () => {
  it("names the useful life for a life-based asset instead of a rate", async () => {
    signIn({ "hr.employees": g("operate", "company") });
    vi.spyOn(assets, "listAssetsWithValue").mockResolvedValue([
      {
        id: "a1", company_id: "c", asset_code: "LAP-01", name: "MacBook", category: "Laptop",
        purchase_date: "2025-12-01", purchase_amount: "36000.00", warranty_expiry: null,
        condition: "good", status: "available", location_id: null, notes: null,
        created_at: "2025-12-01T00:00:00Z", open_assignment: null, category_id: "cat1",
        category_name: "Laptop",
        valuation: {
          purchase_amount: "36000.00", current_value: "24000.00", depreciation_rate_percent: null,
          useful_life_months: 36, rate_set: true, months_elapsed: 12,
        },
      },
    ]);
    renderWith(<AssetDepreciationPage />);
    expect(await screen.findByText("Over 36 months")).toBeInTheDocument();
    expect(screen.queryByText(/null%/)).not.toBeInTheDocument();
  });
});

describe("F&F asset recovery override", () => {
  it("sends the new amount and the reason for that assignment", async () => {
    signIn({ "hr.employees": g("view", "company"), "hr.asset_recovery": g("operate", "company") });
    vi.spyOn(assets, "listEmployeeAssets").mockResolvedValue([assignment()]);
    const override = vi.spyOn(assets, "overrideAssetFnf").mockResolvedValue(
      assignment({ fnf_override_amount: "5000.00", effective_recovery_amount: "5000.00" }),
    );
    const user = userEvent.setup();
    renderWith(<FnfAssetRecoveryCard employeeId="e1" />);
    expect(await screen.findByText("Recovery 12000.00")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Change recovery for LAP-01 MacBook/ }));
    await user.type(screen.getByLabelText("New recovery amount"), "5000");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Give the amount and the reason.");
    expect(override).not.toHaveBeenCalled();
    await user.type(screen.getByLabelText("Reason"), "Partly repaired under warranty");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(override).toHaveBeenCalledWith("as1", "5000", "Partly repaired under warranty"));
  });

  it("shows the recovery but no change control without hr.asset_recovery", async () => {
    signIn({ "hr.employees": g("view", "company") });
    vi.spyOn(assets, "listEmployeeAssets").mockResolvedValue([assignment()]);
    renderWith(<FnfAssetRecoveryCard employeeId="e1" />);
    expect(await screen.findByText("Recovery 12000.00")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Change recovery/ })).not.toBeInTheDocument();
  });

  it("draws nothing when no asset was lost or damaged", async () => {
    signIn({ "hr.employees": g("view", "company"), "hr.asset_recovery": g("operate", "company") });
    const list = vi.spyOn(assets, "listEmployeeAssets").mockResolvedValue([
      assignment({ outcome: "returned", recovery_amount: null, effective_recovery_amount: "0.00" }),
    ]);
    renderWith(<FnfAssetRecoveryCard employeeId="e1" />);
    await waitFor(() => expect(list).toHaveBeenCalled());
    expect(screen.queryByText(/Asset recoveries in this settlement/)).not.toBeInTheDocument();
  });
});
