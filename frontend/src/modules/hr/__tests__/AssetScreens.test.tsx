import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { AssetsPage } from "../pages/AssetsPage";
import {
  AssetApprovalsPage,
  AssetDamagePage,
  MyAssetsPage,
} from "../pages/AssetLifecyclePages";
import { ClearanceAssetsCard } from "../components/ClearanceAssetsCard";
import { ClearanceChecklistPage } from "../../settings/pages/ClearanceChecklistPage";
import * as assets from "../assetApi";
import * as hr from "../api";
import * as savedViews from "../../../shared/api/savedViews";
import * as AuthContextModule from "../../../app/auth-context";

/** Package 6 screens. Only the network layer is mocked; each test acts as the user would
 * and checks what is drawn or what request is sent. */

type Grant = { level: string; scope: string; mode: string };

function signIn(grants: Record<string, Grant>, role = "hr_admin") {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      id: "u1",
      email: "someone@acme.test",
      role,
      company_id: "c",
      grants,
    } as unknown as AuthContextModule.CurrentUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
}

const g = (level: string, scope: string): Grant => ({ level, scope, mode: "allow" });

function renderWith(node: ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{node}</MemoryRouter>
    </QueryClientProvider>,
  );
}

const VALUATION: assets.AssetValuation = {
  purchase_amount: "60000.00",
  current_value: "45000.00",
  depreciation_rate_percent: "25.00",
  rate_set: true,
  months_elapsed: 12,
};

function asset(over: Partial<assets.AssetWithValue> = {}): assets.AssetWithValue {
  return {
    id: "a1",
    company_id: "c",
    asset_code: "LAP-01",
    name: "MacBook",
    category: "Laptop",
    purchase_date: "2025-12-01",
    purchase_amount: "60000.00",
    warranty_expiry: null,
    condition: "good",
    status: "available",
    location_id: null,
    notes: null,
    created_at: "2025-12-01T00:00:00Z",
    open_assignment: null,
    category_id: "cat1",
    category_name: "Laptop",
    valuation: VALUATION,
    ...over,
  };
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(savedViews, "listSavedViews").mockResolvedValue([]);
  vi.spyOn(assets, "listAssetCategories").mockResolvedValue([
    {
      id: "cat1",
      name: "Laptop",
      code: "LAPTOP",
      depreciation_rate_percent: "25.00",
      useful_life_months: 48,
      is_active: true,
      asset_count: 1,
    },
  ]);
});

describe("asset register", () => {
  it("draws no Assign control for someone without hr.asset_assign", async () => {
    signIn({ "hr.employees": g("operate", "company") });
    vi.spyOn(assets, "listAssetsWithValue").mockResolvedValue([asset()]);
    renderWith(<AssetsPage />);
    expect(await screen.findByText("MacBook")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /assign/i })).not.toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/\bAssign\b/);
  });

  it("draws Assign once the same person holds hr.asset_assign", async () => {
    signIn({ "hr.employees": g("operate", "company"), "hr.asset_assign": g("operate", "team") });
    vi.spyOn(assets, "listAssetsWithValue").mockResolvedValue([asset()]);
    renderWith(<AssetsPage />);
    expect(await screen.findByRole("button", { name: "Assign" })).toBeInTheDocument();
  });

  it("shows the server's current value, and says when no rate is set", async () => {
    signIn({ "hr.employees": g("view", "company") });
    vi.spyOn(assets, "listAssetsWithValue").mockResolvedValue([
      asset(),
      asset({
        id: "a2",
        asset_code: "CHR-01",
        name: "Chair",
        valuation: { ...VALUATION, current_value: null, depreciation_rate_percent: null, rate_set: false },
      }),
    ]);
    renderWith(<AssetsPage />);
    const row = (await screen.findByText("MacBook")).closest("tr")!;
    expect(within(row).getByText(/45,000\.00/)).toBeInTheDocument();
    const chair = screen.getByText("Chair").closest("tr")!;
    expect(within(chair).getByText("Rate not set")).toBeInTheDocument();
  });
});

describe("returning an asset", () => {
  it("sends the chosen head, the note and the photos", async () => {
    signIn({ "hr.employees": g("view", "own") }, "employee");
    vi.spyOn(assets, "listMyAssets").mockResolvedValue([
      {
        id: "as1",
        asset_id: "a1",
        employee_id: "e1",
        assigned_on: "2026-01-05",
        returned_on: null,
        asset_code: "LAP-01",
        asset_name: "MacBook",
        asset_category: "Laptop",
      } as assets.AssetAssignmentItem,
    ]);
    vi.spyOn(assets, "listMyAssetReturns").mockResolvedValue([]);
    vi.spyOn(assets, "listAssetHeads").mockResolvedValue([
      { employee_id: "h1", name: "Ravi Head", department_name: "IT" },
    ]);
    const submit = vi.spyOn(assets, "submitAssetReturn").mockResolvedValue({} as assets.AssetReturn);
    const user = userEvent.setup();
    renderWith(<MyAssetsPage />);

    await user.click(await screen.findByRole("button", { name: "Return" }));
    await user.selectOptions(await screen.findByLabelText(/Hand it to/), "h1");
    await user.type(screen.getByLabelText("Condition"), "Scratch on lid");
    const photo = new File(["x"], "lid.png", { type: "image/png" });
    await user.upload(screen.getByLabelText("Photos"), photo);
    await user.click(screen.getByRole("button", { name: "Submit return" }));

    await waitFor(() =>
      expect(submit).toHaveBeenCalledWith("as1", {
        head_id: "h1",
        condition_note: "Scratch on lid",
        photos: [photo],
      }),
    );
  });
});

const RETURN: assets.AssetReturn = {
  id: "r1",
  assignment_id: "as1",
  submitted_by: "u2",
  submitted_by_name: "Asha Rao",
  submitted_to_head: "h1",
  submitted_at: "2026-12-01T10:00:00Z",
  condition_note: "Fine",
  status: "submitted",
  responded_by: null,
  responded_at: null,
  response_reason: null,
  asset_id: "a1",
  asset_code: "LAP-01",
  asset_name: "MacBook",
  photos: [],
  damage: null,
};

describe("the head's approvals", () => {
  it("cannot send a return back without a reason", async () => {
    signIn({ "hr.employees": g("view", "own") }, "employee");
    vi.spyOn(assets, "listAssetReturnInbox").mockResolvedValue([RETURN]);
    const respond = vi.spyOn(assets, "respondToAssetReturn").mockResolvedValue(RETURN);
    const user = userEvent.setup();
    renderWith(<AssetApprovalsPage />);

    await user.click(await screen.findByRole("button", { name: "Review" }));
    await user.selectOptions(screen.getByLabelText("Decision"), "reject");
    const send = screen.getByRole("button", { name: "Send back" });
    expect(send).toBeDisabled();
    await user.type(screen.getByLabelText(/Reason/), "Charger missing");
    await user.click(send);
    await waitFor(() =>
      expect(respond).toHaveBeenCalledWith(
        "r1",
        expect.objectContaining({ decision: "reject", reason: "Charger missing" }),
      ),
    );
  });

  it("reports damage with its level and detail", async () => {
    signIn({ "hr.employees": g("view", "own") }, "employee");
    vi.spyOn(assets, "listAssetReturnInbox").mockResolvedValue([RETURN]);
    const respond = vi.spyOn(assets, "respondToAssetReturn").mockResolvedValue(RETURN);
    const user = userEvent.setup();
    renderWith(<AssetApprovalsPage />);

    await user.click(await screen.findByRole("button", { name: "Review" }));
    await user.click(screen.getByLabelText("The asset is damaged"));
    await user.selectOptions(screen.getByLabelText(/Defect level/), "major");
    await user.type(screen.getByLabelText(/What is damaged/), "Cracked screen");
    await user.click(screen.getByRole("button", { name: "Accept and report damage" }));
    await waitFor(() =>
      expect(respond).toHaveBeenCalledWith(
        "r1",
        expect.objectContaining({ decision: "approve", defect_level: "major", damage_detail: "Cracked screen" }),
      ),
    );
  });
});

function damageCase(leaving: boolean): assets.AssetDamageCase {
  return {
    damage: {
      id: "d1",
      return_id: "r1",
      defect_level: "major",
      detail: "Cracked screen",
      assessed_value: "30000.00",
      proposed_recovery: "30000.00",
      final_recovery: null,
      override_by: null,
      override_reason: null,
      recovery_mode: null,
      decided_by: null,
      decided_at: null,
      payroll_adjustment_id: null,
    },
    ret: RETURN,
    asset_id: "a1",
    asset_code: "LAP-01",
    asset_name: "MacBook",
    employee_id: "e2",
    employee_name: "Asha Rao",
    leaving,
    valuation: VALUATION,
    handlers: [{ employee_id: "e2", name: "Asha Rao", assigned_on: "2026-01-05", returned_on: "2026-12-01" }],
  };
}

describe("damage decisions", () => {
  it("recovers a leaver's damage through the F&F, and an override needs a reason", async () => {
    signIn({ "hr.asset_damage_recovery": g("operate", "company") }, "owner");
    vi.spyOn(assets, "listAssetDamages").mockResolvedValue([damageCase(true)]);
    const charge = vi.spyOn(assets, "chargeAssetDamage").mockResolvedValue(damageCase(true));
    const user = userEvent.setup();
    renderWith(<AssetDamagePage />);

    await user.click(await screen.findByRole("button", { name: "Decide" }));
    expect(screen.getByText("Full and final settlement")).toBeInTheDocument();
    await user.type(screen.getByLabelText("Different amount"), "10000");
    const recover = screen.getByRole("button", { name: "Recover" });
    expect(recover).toBeDisabled();
    await user.type(screen.getByLabelText(/Reason/), "Old device");
    await user.click(recover);
    await waitFor(() =>
      expect(charge).toHaveBeenCalledWith("d1", { amount: "10000", reason: "Old device", recovery_mode: "fnf" }),
    );
  });

  it("draws no Waive control without hr.asset_waive", async () => {
    signIn({ "hr.asset_damage_recovery": g("operate", "company") }, "hr_admin");
    vi.spyOn(assets, "listAssetDamages").mockResolvedValue([damageCase(false)]);
    const user = userEvent.setup();
    renderWith(<AssetDamagePage />);
    await user.click(await screen.findByRole("button", { name: "Decide" }));
    expect(screen.getByText("Next salary")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Waive" })).not.toBeInTheDocument();
  });
});

describe("clearance switch-off", () => {
  it("switches a company item off for the chosen department only", async () => {
    signIn({ "hr.employees": g("operate", "company"), "hr.clearance_checklist": g("configure", "company") });
    vi.spyOn(hr, "listDepartments").mockResolvedValue({ items: [{ id: "d-it", name: "IT" }] } as never);
    vi.spyOn(hr, "listChecklistItems").mockResolvedValue([
      { id: "i1", function: "it", label: "Laptop returned", department_id: null, inherited: true },
    ]);
    vi.spyOn(assets, "listSuppressedChecklistItems").mockResolvedValue([]);
    const suppress = vi.spyOn(assets, "suppressChecklistItem").mockResolvedValue();
    const user = userEvent.setup();
    renderWith(<ClearanceChecklistPage />);

    await screen.findByRole("option", { name: "IT" });
    await user.selectOptions(screen.getByLabelText("Scope"), "d-it");
    await user.click(await screen.findByRole("button", { name: "Switch off Laptop returned for this department" }));
    expect(suppress).toHaveBeenCalledWith("i1", "d-it");
  });
});

describe("exit clearance assets", () => {
  it("lists every asset still with the leaver", async () => {
    signIn({ "hr.employees": g("view", "company") });
    const list = vi.spyOn(assets, "listEmployeeAssets").mockResolvedValue([
      { id: "as1", asset_code: "LAP-01", asset_name: "MacBook", assigned_on: "2026-01-05" } as assets.AssetAssignmentItem,
      { id: "as2", asset_code: "ID-01", asset_name: "Badge", assigned_on: "2026-01-05" } as assets.AssetAssignmentItem,
    ]);
    renderWith(<ClearanceAssetsCard employeeId="e9" />);
    expect(await screen.findByText(/LAP-01 MacBook/)).toBeInTheDocument();
    expect(screen.getByText(/ID-01 Badge/)).toBeInTheDocument();
    expect(list).toHaveBeenCalledWith("e9", true);
  });
});
