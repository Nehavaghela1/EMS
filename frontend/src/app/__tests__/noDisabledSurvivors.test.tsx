import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { Component, type ComponentType, type ReactNode } from "react";
import { render, waitFor, cleanup } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { AxiosResponse, InternalAxiosRequestConfig } from "axios";
import { apiClient } from "../api-client";
import { ToastProvider } from "../toast-context";
import type { CurrentUser } from "../auth-context";

import { PayrollTemplatesPage } from "../../modules/settings/pages/PayrollTemplatesPage";
import { CompanyLocalePage } from "../../modules/settings/pages/CompanyLocalePage";
import { ApprovalsPage } from "../../modules/settings/pages/ApprovalsPage";
import { TemplatesPage } from "../../modules/settings/pages/TemplatesPage";
import { RolesPermissionsPage } from "../../modules/settings/pages/RolesPermissionsPage";
import { LocationFormPage } from "../../modules/settings/pages/LocationFormPage";
import { ImportExportPage } from "../../modules/settings/pages/ImportExportPage";
import { OvertimePage } from "../../modules/settings/pages/OvertimePage";
import { ClearanceChecklistPage } from "../../modules/settings/pages/ClearanceChecklistPage";
import { LocationListPage } from "../../modules/settings/pages/LocationListPage";
import { CompanyLifecyclePage } from "../../modules/settings/pages/CompanyLifecyclePage";
import { PoliciesPage } from "../../modules/settings/pages/PoliciesPage";
import { NotificationsPage } from "../../modules/settings/pages/NotificationsPage";
import { ProfileSelfEditPage } from "../../modules/settings/pages/ProfileSelfEditPage";
import { CompanyPrivacyPage } from "../../modules/settings/pages/CompanyPrivacyPage";
import { CompanyBrandingPage } from "../../modules/settings/pages/CompanyBrandingPage";
import { MyPayslipPage } from "../../modules/payroll/pages/MyPayslipPage";
import { PayrollSetupPage } from "../../modules/payroll/pages/PayrollSetupPage";
import { PayrollDocumentsPage } from "../../modules/payroll/pages/PayrollDocumentsPage";
import { PayrollInputsPage } from "../../modules/payroll/pages/PayrollInputsPage";
import { LetterRequestsPage } from "../../modules/hr/pages/LetterRequestsPage";
import { MyLettersPage } from "../../modules/hr/pages/MyLettersPage";
import { MyProfileChangesPage } from "../../modules/hr/pages/MyProfileChangesPage";
import { OrgChartPage } from "../../modules/hr/pages/OrgChartPage";
import { ClearanceQueuePage } from "../../modules/hr/pages/ClearanceQueuePage";
import { TeamGoalsPage } from "../../modules/performance/pages/TeamGoalsPage";
import { PerformanceSummariesPage } from "../../modules/performance/pages/PerformanceSummariesPage";
import { EvalMethodsPage } from "../../modules/performance/pages/EvalMethodsPage";
import { ShiftRosterPage } from "../../modules/time_leave/pages/ShiftRosterPage";
import { ChatPage } from "../../modules/chat/pages/ChatPage";

/**
 * Package UI-01 §7.2 (8): with a view-only grant, no work-list page leaves an action
 * control on screen as a disabled button. A control the user cannot use is removed,
 * not greyed out ("the lazy fix").
 */

/** Every catalogue key the work-list pages read, granted at view, company scope. */
const KEYS = [
  "company.attendance_settings", "company.lifecycle", "company.locations", "company.notice_period",
  "company.permissions", "company.profile", "hr.clearance", "hr.clearance_checklist", "hr.employees",
  "hr.employee_edit", "hr.letters", "hr.letters_issue", "hr.profile_changes", "hr.profile_sections",
  "hr.groups", "hr.departments", "platform.import_export", "platform.approvals", "platform.templates",
  "platform.notifications_config", "payroll.bank_accounts", "payroll.payslips", "payroll.reimbursements",
  "payroll.runs", "payroll.adjustments", "payroll.documents", "payroll.holds", "payroll.overtime",
  "payroll.salary", "payroll.statements", "payroll.statutory_config", "payroll.statutory_overrides",
  "payroll.structures", "performance.cycles", "performance.goals", "performance.summaries",
  "performance.reviews", "performance.pips", "time_leave.attendance_policies", "time_leave.shifts",
  "time_leave.shift_assignments", "time_leave.work_calendars", "time_leave.leave_types",
];

let mockUser: CurrentUser | null = null;

vi.mock("../auth-context", () => ({
  useAuth: () => ({
    user: mockUser,
    status: "authenticated",
    logout: vi.fn(),
    establishSession: vi.fn(),
    refreshUser: vi.fn(),
  }),
}));

function viewOnlyUser(): CurrentUser {
  return {
    id: "usr-view",
    email: "view@example.com",
    role: "employee",
    company_id: "cmp-1",
    is_active: true,
    must_change_password: false,
    employee: { id: "emp-1", first_name: "Vera", last_name: "View" },
    permissions: [],
    grants: Object.fromEntries(KEYS.map((k) => [k, { level: "view", scope: "company", mode: "default" }])),
  } as unknown as CurrentUser;
}

/** Every request succeeds empty: the page renders its empty state. */
function emptyAdapter(config: InternalAxiosRequestConfig): Promise<AxiosResponse> {
  // An empty list that is also an empty page ({ items, total }), so list and paged endpoints both render.
  const data = Object.assign([], { items: [], total: 0, page: 1, page_size: 20, documents: [] });
  return Promise.resolve({ status: 200, statusText: "OK", data, headers: {}, config } as AxiosResponse);
}

class Boundary extends Component<{ onError: (e: Error) => void; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidCatch(error: Error) {
    this.props.onError(error);
  }
  render() {
    return this.state.failed ? null : this.props.children;
  }
}

const PAGES: [string, ComponentType][] = [
  ["PayrollTemplatesPage", PayrollTemplatesPage],
  ["CompanyLocalePage", CompanyLocalePage],
  ["ApprovalsPage", ApprovalsPage],
  ["TemplatesPage", TemplatesPage],
  ["RolesPermissionsPage", RolesPermissionsPage],
  ["LocationFormPage", LocationFormPage],
  ["ImportExportPage", ImportExportPage],
  ["OvertimePage", OvertimePage],
  ["ClearanceChecklistPage", ClearanceChecklistPage],
  ["LocationListPage", LocationListPage],
  ["CompanyLifecyclePage", CompanyLifecyclePage],
  ["PoliciesPage", PoliciesPage],
  ["NotificationsPage", NotificationsPage],
  ["ProfileSelfEditPage", ProfileSelfEditPage],
  ["CompanyPrivacyPage", CompanyPrivacyPage],
  ["CompanyBrandingPage", CompanyBrandingPage],
  ["MyPayslipPage", MyPayslipPage],
  ["PayrollSetupPage", PayrollSetupPage],
  ["PayrollDocumentsPage", PayrollDocumentsPage],
  ["PayrollInputsPage", PayrollInputsPage],
  ["LetterRequestsPage", LetterRequestsPage],
  ["MyLettersPage", MyLettersPage],
  ["MyProfileChangesPage", MyProfileChangesPage],
  ["OrgChartPage", OrgChartPage],
  ["ClearanceQueuePage", ClearanceQueuePage],
  ["TeamGoalsPage", TeamGoalsPage],
  ["PerformanceSummariesPage", PerformanceSummariesPage],
  ["EvalMethodsPage", EvalMethodsPage],
  ["ShiftRosterPage", ShiftRosterPage],
  ["ChatPage", ChatPage],
];

const ACTION = /add|create|edit|delete|save|import|approve|reject/i;
const originalAdapter = apiClient.defaults.adapter;

beforeEach(() => {
  mockUser = viewOnlyUser();
  apiClient.defaults.adapter = emptyAdapter;
});

afterEach(() => {
  cleanup();
  apiClient.defaults.adapter = originalAdapter;
});

describe("no disabled survivors on a view grant", () => {
  it.each(PAGES)("%s draws no disabled action button", async (_name, Page) => {
    const errors: Error[] = [];
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { container } = render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <ToastProvider>
            <Boundary onError={(e) => errors.push(e)}>
              <Page />
            </Boundary>
          </ToastProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    // Let the page's requests settle so loaded-state controls are drawn too.
    await waitFor(() => expect(qc.isFetching()).toBe(0));
    await new Promise((r) => setTimeout(r, 20));

    expect(errors.map((e) => e.message)).toEqual([]);
    expect(container.innerHTML).not.toBe("");
    const survivors = Array.from(container.querySelectorAll("button[disabled]"))
      .map((b) => `${b.textContent ?? ""} ${b.getAttribute("aria-label") ?? ""} ${b.getAttribute("title") ?? ""}`.trim())
      .filter((label) => ACTION.test(label));
    expect(survivors).toEqual([]);
  });
});
