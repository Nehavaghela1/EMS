import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { DepartmentListPage } from "../pages/DepartmentListPage";
import * as AuthContextModule from "../../../app/auth-context";
import * as HrApi from "../api";
import * as ToastContextModule from "../../../app/toast-context";
import { defaultGrants } from "../../../test-utils/defaultGrants";

vi.mock("../api", async () => {
  const actual = await vi.importActual<typeof import("../api")>("../api");
  return { ...actual, listDepartments: vi.fn(), createDepartment: vi.fn(), updateDepartment: vi.fn() };
});

const DEPTS: HrApi.Department[] = [
  { id: "d1", name: "Engineering", code: "ENG", parent_id: null, description: null, head_employee_id: null, employee_count: 3, created_at: "2026-01-01T00:00:00Z" },
  { id: "d2", name: "Bangalore", code: "ENG-BLR", parent_id: "d1", description: null, head_employee_id: null, employee_count: 1, created_at: "2026-01-01T00:00:00Z" },
];

function renderPage() {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: { id: "u", email: "hr@x.test", role: "hr_admin", grants: defaultGrants("hr_admin"), company_id: "c", is_active: true, must_change_password: false, employee: null, permissions: [] },
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
  vi.spyOn(ToastContextModule, "useToast").mockReturnValue({ notify: vi.fn() } as unknown as ReturnType<typeof ToastContextModule.useToast>);
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={["/departments"]}>
        <DepartmentListPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Package 6.1: department code and parent", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(HrApi.listDepartments).mockResolvedValue({ items: DEPTS, total: 2, page: 1, limit: 100, pages: 1, has_next: false });
  });

  it("shows each department's code and what it is part of", async () => {
    renderPage();
    const row = (await screen.findByText("Bangalore")).closest("tr") as HTMLElement;
    expect(row).toHaveTextContent("ENG-BLR");
    expect(row).toHaveTextContent("Engineering");
  });

  it("creates a sub-department with a code", async () => {
    vi.mocked(HrApi.createDepartment).mockResolvedValue(DEPTS[1]);
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole("button", { name: /\+ new department/i }));
    const form = screen.getByRole("button", { name: /create department/i }).closest("form") as HTMLFormElement;
    await user.type(form.querySelector("input") as HTMLInputElement, "Pune");
    await user.type(screen.getByLabelText("Code"), "ENG-PNQ");
    await user.selectOptions(screen.getByLabelText("Part of"), "d1");
    await user.click(screen.getByRole("button", { name: /create department/i }));
    expect(HrApi.createDepartment).toHaveBeenCalledWith({ name: "Pune", description: undefined, code: "ENG-PNQ", parent_id: "d1" });
  });
});
