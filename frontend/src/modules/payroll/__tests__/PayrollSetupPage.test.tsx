import userEvent from "@testing-library/user-event";
import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { PayrollSetupPage } from "../pages/PayrollSetupPage";
import * as payrollApi from "../api";
import * as hrApi from "../../hr/api";
import * as identityApi from "../../identity/api";
import { ToastProvider } from "../../../app/toast-context";
import * as AuthContextModule from "../../../app/auth-context";
import { INDIA_LOCALE } from "../../../test-utils/locale";

vi.mock("../api");
vi.mock("../../hr/api");
vi.mock("../../identity/api");

const mockStructures: payrollApi.SalaryStructureListItem[] = [
  {
    id: "struct-1",
    name: "Engineering Standard Structure",
    country: "IN",
    level: "L1",
    is_active: true,
    version: 1,
    component_count: 3,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    created_by_email: "hr@acme.com",
    updated_by_email: "hr@acme.com",
  },
  {
    id: "struct-2",
    name: "Management Structure",
    country: "IN",
    level: "L3",
    is_active: true,
    version: 2,
    component_count: 4,
    created_at: "2026-02-01T00:00:00Z",
    updated_at: "2026-03-05T00:00:00Z",
    created_by_email: "hr@acme.com",
    updated_by_email: "owner@acme.com",
  },
];

const mockEmployees: hrApi.Employee[] = [
  {
    id: "emp-1",
    employee_code: "EMP-001",
    first_name: "Rahul",
    last_name: "Sharma",
    work_email: "rahul@example.com",
    department_id: "dept-1",
    department_name: "Engineering",
    position: "Senior Engineer",
    level: "L2",
    is_active: true,
    joining_date: "2026-01-15",
  } as unknown as hrApi.Employee,
  {
    id: "emp-2",
    employee_code: "EMP-002",
    first_name: "Priya",
    last_name: "Patel",
    work_email: "priya@example.com",
    department_id: "dept-2",
    department_name: "Product",
    position: "Product Manager",
    level: "L3",
    is_active: true,
    joining_date: "2026-02-01",
  } as unknown as hrApi.Employee,
];

const mockStatutoryConfig: payrollApi.StatutoryConfig = {
  pf_enabled: true,
  pf_employee_rate: "12.000",
  pf_employer_rate: "12.000",
  pf_wage_ceiling: "15000.00",
  pf_restrict_to_ceiling: true,
  esi_enabled: true,
  esi_employee_rate: "0.750",
  esi_employer_rate: "3.250",
  esi_wage_ceiling: "21000.00",
  pt_enabled: true,
  pt_state: "Gujarat",
  pt_state_source: "company",
  pt_exempt_states: [],
  lwf_enabled: true,
  lwf_employee_amount: "6.00",
  lwf_months: [6, 12],
  tds_enabled: true,
  default_tax_regime: "new",
  payout_bank_name: "ICICI Bank Corporate",
  payout_account_number: "9876543210",
  payout_ifsc_code: "ICIC0000412",
  payout_enabled: true,
};

const mockPtSlabs: payrollApi.PtSlab[] = [
  {
    id: "pt-1",
    state: "Gujarat",
    income_min: "0.00",
    income_max: "12000.00",
    monthly_amount: "0.00",
    special_month: null,
    special_month_amount: null,
    source_note: "Gujarat PT Act",
  },
  {
    id: "pt-2",
    state: "Gujarat",
    income_min: "12000.01",
    income_max: null,
    monthly_amount: "200.00",
    special_month: null,
    special_month_amount: null,
    source_note: "Gujarat PT Act",
  },
];

const mockTaxSlabs: payrollApi.TaxSlab[] = [
  {
    id: "tax-1",
    country: "IN",
    financial_year: "2026-2027",
    regime: "new",
    min_income: "0.00",
    max_income: "300000.00",
    rate_percent: "0.00",
    cess_percent: "4.00",
    surcharge_rules: null,
    source_note: "Finance Act 2026",
  },
  {
    id: "tax-2",
    country: "IN",
    financial_year: "2026-2027",
    regime: "new",
    min_income: "300000.01",
    max_income: "700000.00",
    rate_percent: "5.00",
    cess_percent: "4.00",
    surcharge_rules: null,
    source_note: "Finance Act 2026",
  },
];

function renderSetupPage(route = "/payroll/setup") {
  return render(
    <MemoryRouter initialEntries={[route]}>
      <ToastProvider>
        <PayrollSetupPage />
      </ToastProvider>
    </MemoryRouter>
  );
}

describe("Sub-feature 5.1 & 5.2 & 5.3: PayrollSetupPage Frontend", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    // The screen writes money from the signed-in company's locale (work prompt 34).
    vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
      status: "authenticated",
      user: {
        id: "u-hr",
        email: "hr@acme.test",
        role: "hr_admin",
        company_id: "c",
        locale: INDIA_LOCALE,
        // Payroll HR: sets up structures and statutory settings, and assigns salaries.
        grants: {
          "payroll.structures": { level: "configure", scope: "company", mode: "allow" },
          "payroll.statutory_config": { level: "configure", scope: "company", mode: "allow" },
          "payroll.salary": { level: "operate", scope: "company", mode: "allow" },
        },
      } as unknown as AuthContextModule.CurrentUser,
      login: vi.fn(),
      establishSession: vi.fn(),
      logout: vi.fn(),
      sessionExpired: false,
    });
    vi.mocked(payrollApi.listStructures).mockResolvedValue({
      items: mockStructures,
      total: 2,
      page: 1,
      limit: 20,
      pages: 1,
      has_next: false,
    });
    vi.mocked(hrApi.listEmployees).mockResolvedValue({
      items: mockEmployees,
      total: 2,
      page: 1,
      limit: 100,
      pages: 1,
      has_next: false,
    });
    vi.mocked(payrollApi.getStatutoryConfig).mockResolvedValue(mockStatutoryConfig);
    vi.mocked(payrollApi.listPtSlabs).mockResolvedValue(mockPtSlabs);
    vi.mocked(payrollApi.listTaxSlabs).mockResolvedValue(mockTaxSlabs);
    // WP40: the lists behind "who it is for", the level, the states and the suggestions.
    vi.mocked(identityApi.listLocations).mockResolvedValue([
      { id: "loc-1", name: "Ahmedabad office" } as identityApi.CompanyLocation,
    ]);
    vi.mocked(hrApi.listDepartments).mockResolvedValue({
      items: [{ id: "dept-1", name: "Engineering" } as hrApi.Department],
      total: 1,
      page: 1,
      limit: 100,
      pages: 1,
      has_next: false,
    });
    vi.mocked(hrApi.listGroups).mockResolvedValue([
      { id: "grp-1", name: "Field sales" } as hrApi.GroupListItem,
    ]);
    vi.mocked(hrApi.listPeopleList).mockResolvedValue([
      { id: "gr-1", name: "Senior", code: "G3", is_active: true } as hrApi.PeopleListItem,
    ]);
    vi.mocked(payrollApi.listSupportedRegions).mockResolvedValue([
      { code: "IN", name: "India", states: ["Gujarat", "Haryana", "Karnataka"] },
    ]);
    vi.mocked(payrollApi.suggestStructures).mockResolvedValue([
      { id: "struct-2", name: "Management Structure", level: "G3", restrict_to_scope: false, fits: true, matched_on: ["location", "department"] },
      { id: "struct-1", name: "Engineering Standard Structure", level: null, restrict_to_scope: false, fits: false, matched_on: [] },
    ]);
  });

  it("5.1 F1: loads and displays existing salary structures in the list", async () => {
    renderSetupPage();

    await waitFor(() => {
      expect(screen.getByText("Engineering Standard Structure")).toBeInTheDocument();
      expect(screen.getByText("Management Structure")).toBeInTheDocument();
    });

    expect(screen.getByText("Salary Structures")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /\+ Create Structure/i })).toBeInTheDocument();
  });

  it("5.1 F2: opens the create structure view, fills in details, and saves salary structure", async () => {
    vi.mocked(payrollApi.createStructure).mockResolvedValue({
      id: "struct-3",
      name: "New Sales Structure",
      country: "IN",
      level: "L1",
      is_active: true,
      version: 1,
      components: [],
      created_at: "2026-03-01T00:00:00Z",
      updated_at: "2026-03-01T00:00:00Z",
      created_by_email: "hr@acme.com",
      updated_by_email: "hr@acme.com",
    });

    renderSetupPage();

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /\+ Create Structure/i })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /\+ Create Structure/i }));

    expect(screen.getByText("Create Salary Structure")).toBeInTheDocument();

    const nameInput = screen.getByPlaceholderText(/e\.g\. Standard Full-time India Structure/i);
    fireEvent.change(nameInput, { target: { value: "New Sales Structure" } });

    // Click submit
    const submitBtn = screen.getAllByRole("button", { name: /Save Salary Structure/i })[0];
    fireEvent.click(submitBtn);

    await waitFor(() => {
      expect(payrollApi.createStructure).toHaveBeenCalledWith(
        expect.objectContaining({
          name: "New Sales Structure",
          country: "IN",
          // WP40: no hard-coded band any more: "Any level" until a company grade is chosen.
          level: null,
        })
      );
    });
  });

  it("5.3 F3: opens assign salary modal, selects employee and structure, and assigns CTC with effective date", async () => {
    vi.mocked(payrollApi.assignEmployeeSalary).mockResolvedValue({
      id: "sal-1",
      employee_id: "emp-1",
      structure_id: "struct-1",
      ctc: "850000.00",
      effective_from: "2026-04-01",
      created_at: "2026-03-01T00:00:00Z",
    });

    renderSetupPage();

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Assign Employee Salary/i })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Assign Employee Salary/i }));

    expect(screen.getByText("Assign Salary Structure")).toBeInTheDocument();

    // Select employee
    const selectLabels = screen.getAllByRole("combobox");
    const empSelect = selectLabels[0];
    fireEvent.change(empSelect, { target: { value: "emp-1" } });

    // Select structure
    const structSelect = selectLabels[1];
    fireEvent.change(structSelect, { target: { value: "struct-1" } });

    // Submit form
    const submitBtn = screen.getByRole("button", { name: /^Save$/i });
    fireEvent.click(submitBtn);

    await waitFor(() => {
      expect(payrollApi.assignEmployeeSalary).toHaveBeenCalledWith(
        "emp-1",
        expect.objectContaining({
          structure_id: "struct-1",
          ctc: expect.any(String),
          effective_from: expect.any(String),
        })
      );
    });
  });

  it("5.2 F4: switches to Statutory tab, displays EPF/ESI/PT/TDS rules and updates statutory config", async () => {
    vi.mocked(payrollApi.updateStatutoryConfig).mockResolvedValue({
      ...mockStatutoryConfig,
      pt_state: "Maharashtra",
    });

    renderSetupPage("/payroll/setup?tab=statutory");

    await waitFor(() => {
      expect(payrollApi.getStatutoryConfig).toHaveBeenCalled();
      expect(screen.getByText(/EPF Settings/i)).toBeInTheDocument();
    });

    // Check presence of statutory settings
    expect(screen.getByText(/ESI Settings/i)).toBeInTheDocument();
    expect(screen.getByText(/Professional Tax & TDS/i)).toBeInTheDocument();

    // Save changes
    const saveBtn = screen.getByRole("button", { name: /Save Statutory Config/i });
    fireEvent.click(saveBtn);

    await waitFor(() => {
      expect(payrollApi.updateStatutoryConfig).toHaveBeenCalled();
    });
  });

  it("5.2 F5: switches to PT Slabs tab and renders slab thresholds", async () => {
    renderSetupPage("/payroll/setup?tab=pt_slabs");

    await waitFor(() => {
      // Package 5: no state is named in code; the server returns the company's states.
      expect(payrollApi.listPtSlabs).toHaveBeenCalledWith();
      expect(screen.getByRole("heading", { name: "Professional tax slabs" })).toBeInTheDocument();
    });

    expect(screen.getByText(/12,000\.01/i)).toBeInTheDocument();
    expect(screen.getByText("₹200.00")).toBeInTheDocument();
  });

  it("5.2 F6: switches to Income Tax Slabs tab and renders tax bracket rates", async () => {
    renderSetupPage("/payroll/setup?tab=tax_slabs");

    await waitFor(() => {
      // Package 5: the country is the company's; the year and regime are filters on screen.
      const y = new Date().getFullYear();
      expect(payrollApi.listTaxSlabs).toHaveBeenCalledWith("IN", `${y}-${y + 1}`, undefined);
      expect(screen.getByRole("heading", { name: "Income tax slabs" })).toBeInTheDocument();
    });

    // Work prompt 34: an Indian company's screens group the Indian way, from its locale.
    expect(screen.getByText(/3,00,000\.01/i)).toBeInTheDocument();
    expect(screen.getByText("5.00%")).toBeInTheDocument();
  });

  it("5.1 F6: an edit sends back the edition it opened, so a stale save is refused", async () => {
    vi.mocked(payrollApi.getStructure).mockResolvedValue({
      id: "struct-1",
      name: "Engineering Standard Structure",
      country: "IN",
      level: "L1",
      is_active: true,
      version: 4,
      components: [
        {
          id: "comp-1",
          code: "BASIC",
          name: "Basic Pay",
          type: "earning",
          calculation_type: "percentage",
          value: "100.00",
          percentage_of: "ctc",
          is_taxable: true,
          is_statutory: false,
          display_order: 1,
        },
      ] as payrollApi.SalaryComponent[],
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-01-01T00:00:00Z",
      created_by_email: "hr@acme.com",
      updated_by_email: "hr@acme.com",
    });
    vi.mocked(payrollApi.updateStructure).mockResolvedValue({
      id: "struct-1",
      name: "Engineering Standard Structure",
      country: "IN",
      level: "L2",
      is_active: true,
      version: 5,
      components: [],
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-03-01T00:00:00Z",
      created_by_email: "hr@acme.com",
      updated_by_email: "hr@acme.com",
    });

    renderSetupPage();
    const editButtons = await screen.findAllByRole("button", { name: /^Edit$/i });
    fireEvent.click(editButtons[0]);

    await waitFor(() => {
      expect(payrollApi.getStructure).toHaveBeenCalledWith("struct-1");
    });

    fireEvent.click(await screen.findByRole("button", { name: /Save Changes/i }));

    await waitFor(() => {
      expect(payrollApi.updateStructure).toHaveBeenCalledWith(
        "struct-1",
        expect.objectContaining({ version: 4 })
      );
    });
  });

  it("5.1 F7: the structure list says who last changed each one", async () => {
    renderSetupPage();

    await waitFor(() => {
      expect(screen.getByText("Management Structure")).toBeInTheDocument();
    });
    expect(screen.getByText("owner@acme.com")).toBeInTheDocument();
  });

  it("WP27: a UAE company is offered no Indian scheme and no Indian slab tab", async () => {
    vi.mocked(payrollApi.getStatutoryConfig).mockResolvedValue({
      ...mockStatutoryConfig,
      pf_enabled: false,
      esi_enabled: false,
      pt_enabled: false,
      tds_enabled: false,
      country: "AE",
      country_name: "United Arab Emirates",
      currency: "AED",
      offered_schemes: ["eosb"],
    });
    renderSetupPage("/payroll/setup?tab=statutory");
    expect(await screen.findByRole("note")).toHaveTextContent("United Arab Emirates has no provident fund");
    expect(screen.queryByText(/EPF Settings/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/ESI Settings/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Professional Tax & TDS/i)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Auto-Populate/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "PT Slabs" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Tax Slabs" })).not.toBeInTheDocument();
  });

  it("WP27: saving sends only the settings the screen edits, never read-only fields", async () => {
    vi.mocked(payrollApi.getStatutoryConfig).mockResolvedValue({
      ...mockStatutoryConfig,
      country: "IN",
      offered_schemes: ["epf", "esi", "income_tax", "lwf", "professional_tax"],
    });
    vi.mocked(payrollApi.updateStatutoryConfig).mockResolvedValue(mockStatutoryConfig);
    renderSetupPage("/payroll/setup?tab=statutory");
    fireEvent.click(await screen.findByRole("button", { name: /Save Statutory Config/i }));
    await waitFor(() => expect(payrollApi.updateStatutoryConfig).toHaveBeenCalled());
    const sent = vi.mocked(payrollApi.updateStatutoryConfig).mock.calls[0][0];
    expect(Object.keys(sent).sort()).toEqual(
      [
        "default_tax_regime",
        "esi_enabled",
        "lwf_employee_amount",
        "lwf_enabled",
        "lwf_months",
        "pf_enabled",
        "pf_restrict_to_ceiling",
        "pt_enabled",
        "pt_state",
        // WP40: professional tax by work location, and the states with none.
        "pt_state_source",
        "pt_exempt_states",
        "tds_enabled",
        // WP44: the tax deductor, where the country has income tax.
        "tds_circle",
        "deductor_name",
        "deductor_designation",
      ].sort(),
    );
  });

  it("WP44: the company's registration numbers are the country's, and an empty one clears", async () => {
    const user = userEvent.setup();
    vi.mocked(payrollApi.getStatutoryConfig).mockResolvedValue({
      ...mockStatutoryConfig,
      country: "IN",
      offered_schemes: ["epf", "esi", "income_tax", "lwf", "professional_tax"],
      tan_number: null,
      esi_employer_code: "31000123450001001",
      employer_id_fields: [
        { key: "tan_number", label: "TAN", hint: "ABCD12345E", value: null },
        { key: "esi_employer_code", label: "ESI employer code", hint: "17 digits", value: "31000123450001001" },
      ],
    });
    vi.mocked(payrollApi.updateStatutoryConfig).mockResolvedValue(mockStatutoryConfig);
    renderSetupPage("/payroll/setup?tab=statutory");
    await user.type(await screen.findByLabelText("TAN"), "pnea12345b");
    await user.clear(screen.getByLabelText("ESI employer code"));
    await user.type(screen.getByLabelText("Tax deductor's name"), "Priya Shah");
    await user.click(screen.getByRole("button", { name: /Save Statutory Config/i }));
    await waitFor(() => expect(payrollApi.updateStatutoryConfig).toHaveBeenCalled());
    const sent = vi.mocked(payrollApi.updateStatutoryConfig).mock.calls[0][0] as unknown as Record<string, unknown>;
    expect(sent.tan_number).toBe("PNEA12345B");
    expect(sent.esi_employer_code).toBeNull();
    expect(sent.deductor_name).toBe("Priya Shah");
    expect(sent).not.toHaveProperty("pf_establishment_code");
  });

  it("WP32: a UAE company switches GPSSA on from the server's list and nothing Indian is sent", async () => {
    const user = userEvent.setup();
    vi.mocked(payrollApi.getStatutoryConfig).mockResolvedValue({
      ...mockStatutoryConfig,
      pf_enabled: false,
      esi_enabled: false,
      pt_enabled: false,
      tds_enabled: false,
      country: "AE",
      country_name: "United Arab Emirates",
      currency: "AED",
      offered_schemes: ["eosb", "gpssa"],
      scheme_switches: { gpssa: false },
      scheme_labels: { gpssa: "Pension and social security (GPSSA)" },
    });
    vi.mocked(payrollApi.updateStatutoryConfig).mockResolvedValue(mockStatutoryConfig);
    renderSetupPage("/payroll/setup?tab=statutory");
    const gpssa = await screen.findByRole("checkbox", { name: /Enable Pension and social security \(GPSSA\)/ });
    expect(gpssa).not.toBeChecked();
    expect(screen.queryByText(/EPF Settings/i)).not.toBeInTheDocument();
    await user.click(gpssa);
    await user.click(screen.getByRole("button", { name: /Save Statutory Config/i }));
    await waitFor(() => expect(payrollApi.updateStatutoryConfig).toHaveBeenCalled());
    const sent = vi.mocked(payrollApi.updateStatutoryConfig).mock.calls[0][0];
    expect(sent).toEqual({ scheme_switches: { gpssa: true } });
  });

  it("WP40 W1: a structure saves who it is for, its grade and each component's payroll settings", async () => {
    const user = userEvent.setup();
    vi.mocked(payrollApi.createStructure).mockResolvedValue({
      id: "struct-9",
      name: "Field sales",
      country: "IN",
      level: "G3",
      is_active: true,
      version: 1,
      components: [],
      created_at: "2026-03-01T00:00:00Z",
      updated_at: "2026-03-01T00:00:00Z",
      created_by_email: null,
      updated_by_email: null,
    });
    renderSetupPage();
    await user.click(await screen.findByRole("button", { name: /\+ Create Structure/i }));
    await user.type(screen.getByPlaceholderText(/e\.g\. Standard Full-time India Structure/i), "Field sales");
    await user.selectOptions(screen.getByRole("combobox", { name: "Level (grade)" }), "G3");
    await user.click(await screen.findByRole("checkbox", { name: "Ahmedabad office" }));
    await user.click(screen.getByRole("checkbox", { name: "Field sales" }));
    await user.click(screen.getByRole("checkbox", { name: /Only people who fit/i }));

    await user.click(screen.getByText("Payroll settings for BASIC"));
    const basicSettings = screen.getByText("Payroll settings for BASIC").closest("details") as HTMLElement;
    const inBasic = within(basicSettings);
    await user.click(inBasic.getByRole("checkbox", { name: "Cut for unpaid days" }));
    await user.click(inBasic.getByRole("checkbox", { name: "Counts toward the provident-fund wage" }));
    await user.selectOptions(inBasic.getByRole("combobox", { name: "Rounding for BASIC" }), "unit_up");
    await user.type(inBasic.getByRole("textbox", { name: "Name on the payslip for BASIC" }), "Basic salary");

    await user.click(screen.getAllByRole("button", { name: /Save Salary Structure/i })[0]);
    await waitFor(() => expect(payrollApi.createStructure).toHaveBeenCalled());
    const sent = vi.mocked(payrollApi.createStructure).mock.calls[0][0];
    expect(sent).toMatchObject({
      level: "G3",
      location_ids: ["loc-1"],
      department_ids: [],
      group_ids: ["grp-1"],
      restrict_to_scope: true,
    });
    expect(sent.components.find((c) => c.code === "BASIC")).toMatchObject({
      is_prorated: false,
      in_pf_wage: true,
      rounding: "unit_up",
      payslip_name: "Basic salary",
    });
  });

  it("WP40 W2: the balance cannot be set to skip unpaid days or to whole-unit rounding", async () => {
    const user = userEvent.setup();
    renderSetupPage();
    await user.click(await screen.findByRole("button", { name: /\+ Create Structure/i }));
    await user.click(screen.getByText("Payroll settings for SPECIAL"));
    const balance = within(screen.getByText("Payroll settings for SPECIAL").closest("details") as HTMLElement);
    expect(balance.getByRole("checkbox", { name: "Cut for unpaid days" })).toBeDisabled();
    expect(balance.getByRole("combobox", { name: "Rounding for SPECIAL" })).toBeDisabled();
  });

  it("WP40 W3: assigning a salary offers the structures that fit first and picks the best one", async () => {
    const user = userEvent.setup();
    vi.mocked(payrollApi.assignEmployeeSalary).mockResolvedValue({
      id: "sal-1",
      employee_id: "emp-1",
      structure_id: "struct-2",
      ctc: "600000.00",
      effective_from: "2026-04-01",
      created_at: "2026-03-01T00:00:00Z",
    });
    renderSetupPage();
    await user.click(await screen.findByRole("button", { name: /Assign Employee Salary/i }));
    const [empSelect, structSelect] = screen.getAllByRole("combobox");
    await user.selectOptions(empSelect, "emp-1");
    await waitFor(() => expect(payrollApi.suggestStructures).toHaveBeenCalledWith("emp-1"));
    expect(
      await screen.findByRole("option", { name: "Management Structure — fits (location, department)" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("option", { name: "Engineering Standard Structure — not set for this person" }),
    ).toBeInTheDocument();
    await waitFor(() => expect(structSelect).toHaveValue("struct-2"));
    await user.click(screen.getByRole("button", { name: /^Save$/i }));
    await waitFor(() =>
      expect(payrollApi.assignEmployeeSalary).toHaveBeenCalledWith(
        "emp-1",
        expect.objectContaining({ structure_id: "struct-2" }),
      ),
    );
  });

  it("WP40 W4: professional tax by work location sends the source and the states with none", async () => {
    const user = userEvent.setup();
    vi.mocked(payrollApi.getStatutoryConfig).mockResolvedValue({
      ...mockStatutoryConfig,
      country: "IN",
      offered_schemes: ["epf", "esi", "income_tax", "lwf", "professional_tax"],
    });
    vi.mocked(payrollApi.updateStatutoryConfig).mockResolvedValue(mockStatutoryConfig);
    renderSetupPage("/payroll/setup?tab=statutory");
    const source = await screen.findByRole("combobox", { name: /Charge professional tax by/i });
    await user.selectOptions(source, "work_location");
    await user.selectOptions(screen.getByRole("combobox", { name: /Fallback state/i }), "");
    await user.click(await screen.findByRole("checkbox", { name: "Haryana" }));
    await user.click(screen.getByRole("button", { name: /Save Statutory Config/i }));
    await waitFor(() => expect(payrollApi.updateStatutoryConfig).toHaveBeenCalled());
    expect(vi.mocked(payrollApi.updateStatutoryConfig).mock.calls[0][0]).toMatchObject({
      pt_state_source: "work_location",
      pt_exempt_states: ["Haryana"],
      pt_state: null,
    });
  });

  it("Package 25 (finding 6): HR switches the three PF options and the save sends them", async () => {
    const user = userEvent.setup();
    vi.mocked(payrollApi.getStatutoryConfig).mockResolvedValue({
      ...mockStatutoryConfig,
      country: "IN",
      offered_schemes: ["epf", "esi", "income_tax", "lwf", "professional_tax"],
      pf_employer_in_ctc: true,
      pf_edli_in_ctc: false,
      pf_prorate_ceiling: false,
    });
    vi.mocked(payrollApi.updateStatutoryConfig).mockResolvedValue(mockStatutoryConfig);
    renderSetupPage("/payroll/setup?tab=statutory");
    await user.click(await screen.findByRole("checkbox", { name: "Employer PF is part of the CTC" }));
    await user.click(screen.getByRole("checkbox", { name: "Employer EDLI is part of the CTC" }));
    await user.click(screen.getByRole("checkbox", { name: "Cut the PF ceiling for unpaid days" }));
    await user.click(screen.getByRole("button", { name: /Save Statutory Config/i }));
    await waitFor(() => expect(payrollApi.updateStatutoryConfig).toHaveBeenCalled());
    expect(vi.mocked(payrollApi.updateStatutoryConfig).mock.calls[0][0]).toMatchObject({
      pf_employer_in_ctc: false,
      pf_edli_in_ctc: true,
      pf_prorate_ceiling: true,
    });
  });

  it("Package 25 (finding 6): a component counts toward PF below the ceiling only, never both ways", async () => {
    const user = userEvent.setup();
    vi.mocked(payrollApi.createStructure).mockResolvedValue({
      id: "struct-9",
      name: "Field sales",
      country: "IN",
      level: null,
      is_active: true,
      version: 1,
      components: [],
      created_at: "2026-03-01T00:00:00Z",
      updated_at: "2026-03-01T00:00:00Z",
      created_by_email: null,
      updated_by_email: null,
    });
    renderSetupPage();
    await user.click(await screen.findByRole("button", { name: /\+ Create Structure/i }));
    await user.type(screen.getByPlaceholderText(/e\.g\. Standard Full-time India Structure/i), "Field sales");
    await user.click(screen.getByText("Payroll settings for HRA"));
    const hra = within(screen.getByText("Payroll settings for HRA").closest("details") as HTMLElement);
    await user.click(hra.getByRole("checkbox", { name: "Counts toward PF only below the ceiling" }));
    expect(hra.getByRole("checkbox", { name: "Counts toward the provident-fund wage" })).toBeDisabled();
    await user.click(screen.getAllByRole("button", { name: /Save Salary Structure/i })[0]);
    await waitFor(() => expect(payrollApi.createStructure).toHaveBeenCalled());
    const sent = vi.mocked(payrollApi.createStructure).mock.calls[0][0];
    const hraSent = sent.components.find((c) => c.code === "HRA");
    expect(hraSent?.pf_below_ceiling_only).toBe(true);
    expect(hraSent?.in_pf_wage).not.toBe(true);
  });
});
