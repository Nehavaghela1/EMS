import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { ProjectsListPage } from "../pages/ProjectsListPage";
import * as api from "../api";
import type { Project } from "../types";
import { ToastProvider } from "../../../app/toast-context";
import * as AuthContextModule from "../../../app/auth-context";
import { defaultGrants } from "../../../test-utils/defaultGrants";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import * as savedViews from "../../../shared/api/savedViews";

vi.mock("../api");
vi.mock("../../../app/api-client", () => ({
  apiClient: {
    get: vi.fn(),
    post: vi.fn(),
    put: vi.fn(),
    delete: vi.fn(),
  },
}));

const mockProjects: Project[] = [
  {
    id: "proj-1",
    company_id: "comp-1",
    name: "Enterprise ERP System",
    code: "ERP-001",
    description: "Core ERP modernization",
    status: "active",
    start_date: "2026-01-01",
    deadline: "2026-12-31",
    budget: 50000,
    client_name: "Acme Corp",
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
  },
  {
    id: "proj-2",
    company_id: "comp-1",
    name: "Mobile App Redesign",
    code: "MOB-002",
    description: "React Native mobile client",
    status: "planning",
    start_date: "2026-06-01",
    deadline: "2026-11-30",
    budget: 25000,
    client_name: "Globex Inc",
    created_at: "2026-05-01T00:00:00Z",
    updated_at: "2026-05-01T00:00:00Z",
  },
];

function setupAuth(userRole = "hr_admin") {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      id: "u-1",
      email: "admin@company.com",
      role: userRole as any,
      grants: defaultGrants(userRole),
      company_id: "comp-1",
      is_active: true,
      must_change_password: false,
      permissions: [],
      employee: {
        id: "emp-1",
        employee_code: "EMP-001",
        first_name: "Admin",
        last_name: "User",
        department_id: null,
        position: null,
      },
    },
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
}

function renderComponent() {
  vi.spyOn(savedViews, "listSavedViews").mockResolvedValue([]);
  return render(
    <ToastProvider>
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <ProjectsListPage />
        </MemoryRouter>
      </QueryClientProvider>
    </ToastProvider>
  );
}

describe("ProjectsListPage (Module 7.1 Projects Lifecycle & Scoping)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.fetchProjects).mockResolvedValue(mockProjects);
  });

  it("renders projects list correctly", async () => {
    setupAuth("hr_admin");
    renderComponent();

    expect(screen.queryByRole("heading", { name: "Projects", level: 1 })).toBeNull();
    await waitFor(() => {
      expect(screen.getByText("Enterprise ERP System")).toBeInTheDocument();
      expect(screen.getByText("Mobile App Redesign")).toBeInTheDocument();
      expect(screen.getByText("ERP-001")).toBeInTheDocument();
      expect(screen.getByText("MOB-002")).toBeInTheDocument();
    });
  });

  it("filters projects by status via tab buttons", async () => {
    setupAuth("hr_admin");
    renderComponent();

    await waitFor(() => {
      expect(screen.getByText("Enterprise ERP System")).toBeInTheDocument();
    });

    const activeTabButton = screen.getByRole("button", { name: "Active" });
    fireEvent.click(activeTabButton);

    await waitFor(() => {
      expect(api.fetchProjects).toHaveBeenCalledWith("active");
    });
  });

  it("shows '+ Create Project' button for HR/Manager but hides for regular employee", async () => {
    setupAuth("employee");
    const { unmount } = renderComponent();
    await waitFor(() => {
      expect(screen.queryByText("+ Create Project")).not.toBeInTheDocument();
    });
    unmount();

    setupAuth("hr_admin");
    renderComponent();
    await waitFor(() => {
      expect(screen.getByText("+ Create Project")).toBeInTheDocument();
    });
  });

  it("creates a new project via the modal with validation", async () => {
    vi.mocked(api.createProject).mockResolvedValue({
      id: "proj-3",
      company_id: "comp-1",
      name: "Cloud Migration",
      code: "CLD-003",
      status: "active",
      created_at: "2026-07-01T00:00:00Z",
      updated_at: "2026-07-01T00:00:00Z",
    });

    setupAuth("hr_admin");
    renderComponent();
    await waitFor(() => {
      expect(screen.getByText("+ Create Project")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText("+ Create Project"));

    expect(screen.getByText("+ Create New Project")).toBeInTheDocument();

    const nameInput = screen.getByPlaceholderText("e.g. Mobile App Redesign");
    const codeInput = screen.getByPlaceholderText("e.g. MAP-01");

    fireEvent.change(nameInput, { target: { value: "Cloud Migration" } });
    fireEvent.change(codeInput, { target: { value: "CLD-003" } });

    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(api.createProject).toHaveBeenCalledWith(
        expect.objectContaining({
          name: "Cloud Migration",
          code: "CLD-003",
        })
      );
    });
  });
});
