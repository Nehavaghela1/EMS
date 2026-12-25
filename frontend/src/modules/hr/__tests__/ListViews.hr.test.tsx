import type { ReactNode } from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AxiosError, type AxiosResponse, type InternalAxiosRequestConfig } from "axios";
import { apiClient } from "../../../app/api-client";
import * as AuthContextModule from "../../../app/auth-context";
import { ToastProvider } from "../../../app/toast-context";
import { defaultGrants } from "../../../test-utils/defaultGrants";
import type { SavedView, SavedViewEntity } from "../../../shared/api/savedViews";
import type { Page } from "../../../shared/api/pagination";
import type { ClearanceQueueItem, Department, Employee, Letter, LetterTypeInfo, ProfileChange } from "../api";
import type { AssetAssignmentItem, AssetCategory, AssetDamageCase, AssetReturn, AssetWithValue } from "../assetApi";
import { EmployeeListPage } from "../pages/EmployeeListPage";
import { DepartmentListPage } from "../pages/DepartmentListPage";
import { ClearanceQueuePage } from "../pages/ClearanceQueuePage";
import { MyProfileChangesPage } from "../pages/MyProfileChangesPage";
import { MyLettersPage } from "../pages/MyLettersPage";
import { LetterRequestsPage } from "../pages/LetterRequestsPage";
import {
  AssetApprovalsPage,
  AssetCategoriesPage,
  AssetDamagePage,
  AssetDepreciationPage,
  MyAssetsPage,
} from "../pages/AssetLifecyclePages";

/**
 * Package 20: the HR list screens take the shared list header, and the person's own
 * default saved view decides which columns show. Only the network is mocked (the axios
 * adapter); the pages, the header and the tables are real.
 */

function page<T>(items: T[]): Page<T> {
  return { items, page: 1, limit: 20, total: items.length, pages: 1, has_next: false };
}

const EMPLOYEE: Employee = {
  id: "emp-1",
  user_id: "usr-1",
  employee_code: "EMP-001",
  first_name: "Alice",
  last_name: "Smith",
  email: "alice@test.com",
  personal_email: null,
  phone: null,
  department_id: "dept-1",
  department_name: "Engineering",
  location_id: null,
  position: "Developer",
  level: "L2",
  reporting_manager_id: null,
  employment_type: "full_time",
  hire_date: "2024-01-01",
  probation_end_date: null,
  notice_period_days: 60,
  is_active: true,
  invitation_status: "activated",
  created_at: "2024-01-01",
};

const DEPARTMENT: Department = {
  id: "dept-1",
  name: "Engineering",
  description: null,
  head_employee_id: null,
  employee_count: 5,
  created_at: "2024-01-01",
};

const QUEUE: ClearanceQueueItem = {
  id: "e9",
  employee_code: "E9",
  name: "Ravi Nair",
  department_name: "Sales",
  last_working_date: "2026-12-31",
  it_clearance: true,
  hr_clearance: false,
  finance_clearance: false,
  own_clearance_flag: false,
};

const CHANGE: ProfileChange = {
  id: "pc1",
  employee_id: "emp-1",
  fields: ["phone"],
  changes: { phone: "9876500001" },
  reason: null,
  status: "approved",
  created_at: "2026-01-01T00:00:00Z",
  decided_at: "2026-01-02T00:00:00Z",
};

const LETTER_TYPES: LetterTypeInfo[] = [
  { key: "bonafide", label: "Bonafide certificate", needs_purpose: true, for_former_employees: false },
];

const LETTER: Letter = {
  id: "l1",
  employee_id: "emp-1",
  employee_name: "Alice Smith",
  employee_code: "EMP-001",
  letter_type: "bonafide",
  purpose: "Visa",
  status: "issued",
  created_at: "2026-01-01T00:00:00Z",
  decided_at: "2026-01-02T00:00:00Z",
  rejection_reason: null,
  subject: null,
  body: null,
};

const ASSIGNMENT: AssetAssignmentItem = {
  id: "as1",
  company_id: "c1",
  asset_id: "a1",
  employee_id: "emp-1",
  assigned_on: "2026-01-01",
  assigned_by: null,
  returned_on: null,
  condition_out: "good",
  condition_in: null,
  outcome: null,
  recovery_amount: null,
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
  effective_recovery_amount: "0.00",
};

const VALUATION = {
  purchase_amount: "60000.00",
  current_value: "45000.00",
  depreciation_rate_percent: "25.00",
  rate_set: true,
  months_elapsed: 12,
};

const ASSET: AssetWithValue = {
  id: "a1",
  company_id: "c1",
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
};

const RETURN: AssetReturn = {
  id: "r1",
  assignment_id: "as1",
  submitted_by: "emp-1",
  submitted_by_name: "Alice Smith",
  submitted_to_head: "emp-2",
  submitted_at: "2026-01-01T00:00:00Z",
  condition_note: "Scratched lid",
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

const CATEGORY: AssetCategory = {
  id: "cat1",
  name: "Laptop",
  code: "LAP",
  depreciation_rate_percent: "25.00",
  useful_life_months: 36,
  is_active: true,
  asset_count: 3,
};

const DAMAGE: AssetDamageCase = {
  damage: {
    id: "d1",
    return_id: "r1",
    defect_level: "minor",
    detail: "Cracked screen",
    assessed_value: "45000.00",
    proposed_recovery: "5000.00",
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
  employee_id: "emp-1",
  employee_name: "Alice Smith",
  leaving: false,
  valuation: VALUATION,
  handlers: [],
};

let views: SavedView[] = [];

function view(entity: SavedViewEntity, columns: string[]): SavedView {
  return {
    id: `v-${entity}`,
    entity,
    name: "Mine",
    is_default: true,
    is_company_default: false,
    visibility: "private",
    columns,
    criteria: [],
    layout: { widths: {}, frozen: 0, density: "comfortable" },
    shares: [],
    created_by: "u1",
    is_mine: true,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
  };
}

const ROUTES: Record<string, unknown> = {
  "/employees": page([EMPLOYEE]),
  "/departments": page([DEPARTMENT]),
  "/employees/clearance-queue": page([QUEUE]),
  "/profile-changes": [CHANGE],
  "/letters/types": LETTER_TYPES,
  "/letters": [LETTER],
  "/letters/requests": [LETTER],
  "/assets/my": [ASSIGNMENT],
  "/assets/my/returns": [],
  "/assets/returns/inbox": [RETURN],
  "/assets/categories": [CATEGORY],
  "/assets/damages": [DAMAGE],
  "/assets": [ASSET],
};

function respond(config: InternalAxiosRequestConfig, data: unknown): Promise<AxiosResponse> {
  return Promise.resolve({ data, status: 200, statusText: "OK", headers: {}, config });
}

function adapter(config: InternalAxiosRequestConfig): Promise<AxiosResponse> {
  const url = config.url ?? "";
  const params = (config.params ?? {}) as { entity?: string };
  if (url === "/saved-views") return respond(config, views.filter((v) => v.entity === params.entity));
  if (url in ROUTES && (config.method ?? "get") === "get") return respond(config, ROUTES[url]);
  const response = { data: { detail: "Not found" }, status: 404, statusText: "Not Found", headers: {}, config };
  return Promise.reject(new AxiosError("Not found", "ERR_BAD_REQUEST", config, null, response));
}

function signIn(role: AuthContextModule.UserRole = "hr_admin") {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      id: "u1",
      email: "hr@acme.test",
      role,
      company_id: "c1",
      is_active: true,
      must_change_password: false,
      employee: null,
      permissions: [],
      grants: defaultGrants(role),
    },
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
}

function renderPage(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <MemoryRouter>{node}</MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

function headers(): string[] {
  return screen
    .getAllByRole("columnheader")
    .map((th) => (th.textContent ?? "").trim())
    .filter(Boolean);
}

/** The header is there, my default view is chosen, and only its columns show. */
async function expectView(rowText: string, expected: string[]) {
  const header = await screen.findByTestId("list-header");
  await within(header).findByRole("option", { name: "Mine" });
  await waitFor(() => expect(headers()).toEqual(expected));
  expect(screen.getByText(rowText)).toBeInTheDocument();
}

const original = apiClient.defaults.adapter;

describe("Package 20: HR lists use the shared list view", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    views = [];
    apiClient.defaults.adapter = adapter;
    signIn();
  });
  afterEach(() => {
    apiClient.defaults.adapter = original;
  });

  it("Employees: the list header shows, and my default view picks the columns", async () => {
    views = [view("employees", ["employee_name", "email"])];
    renderPage(<EmployeeListPage />);
    await expectView("alice@test.com", ["EMPLOYEE NAME", "WORK EMAIL"]);
  });

  it("Departments: the list header shows, and my default view picks the columns", async () => {
    views = [view("departments", ["name", "employee_count"])];
    renderPage(<DepartmentListPage />);
    await expectView("Engineering", ["Name", "Employees"]);
  });

  it("Clearance queue: the list header shows, and my default view picks the columns", async () => {
    views = [view("clearance_queue", ["name", "last_working_date"])];
    renderPage(<ClearanceQueuePage />);
    await expectView("Ravi Nair", ["Employee", "Last working day"]);
  });

  it("My profile changes: the list header shows, and my default view picks the columns", async () => {
    signIn("employee");
    views = [view("profile_changes", ["status", "change"])];
    renderPage(<MyProfileChangesPage />);
    await expectView("Approved", ["Status", "Change"]);
  });

  it("My letters: the list header shows, and my default view picks the columns", async () => {
    signIn("employee");
    views = [view("letters", ["letter_type", "status"])];
    renderPage(<MyLettersPage />);
    await expectView("Issued", ["Letter", "Status"]);
  });

  it("Letter requests: the list header shows, and my default view picks the columns", async () => {
    views = [view("letter_requests", ["employee", "status"])];
    renderPage(<LetterRequestsPage />);
    await expectView("Alice Smith (EMP-001)", ["Employee", "Status"]);
  });

  it("My assets: the list header shows, and my default view picks the columns", async () => {
    signIn("employee");
    views = [view("my_assets", ["asset_code", "name"])];
    renderPage(<MyAssetsPage />);
    await expectView("MacBook", ["Code", "Asset"]);
  });

  it("Asset approvals: the list header shows, and my default view picks the columns", async () => {
    views = [view("asset_requests", ["by", "note"])];
    renderPage(<AssetApprovalsPage />);
    await expectView("Scratched lid", ["Returned by", "Condition"]);
  });

  it("Asset categories: the list header shows, and my default view picks the columns", async () => {
    views = [view("asset_categories", ["name", "rate"])];
    renderPage(<AssetCategoriesPage />);
    await expectView("25.00%", ["Name", "Depreciation a year"]);
  });

  it("Asset damage: the list header shows, and my default view picks the columns", async () => {
    views = [view("asset_damage", ["employee", "level"])];
    renderPage(<AssetDamagePage />);
    await expectView("Minor", ["Employee", "Defect"]);
  });

  it("Asset depreciation: the list header shows, and my default view picks the columns", async () => {
    views = [view("asset_depreciation", ["asset", "months"])];
    renderPage(<AssetDepreciationPage />);
    await expectView("LAP-01 MacBook", ["Asset", "Months held"]);
  });
});
