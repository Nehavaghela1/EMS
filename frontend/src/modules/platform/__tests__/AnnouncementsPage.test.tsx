import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { AnnouncementsPage } from "../pages/AnnouncementsPage";
import * as platform from "../api";
import * as AuthContextModule from "../../../app/auth-context";
import { defaultGrants } from "../../../test-utils/defaultGrants";

/** Package 1.10 (closes the 3.1 delete-button gaps). */

const POSTS: platform.Announcement[] = [
  { id: "a1", company_id: "c", title: "Office closed Friday", content: "Diwali", target_role: "all", created_by: "u-mgr", created_at: "2026-11-01T00:00:00Z" },
  { id: "a2", company_id: "c", title: "New payroll date", content: "From January", target_role: "all", created_by: "u-hr", created_at: "2026-11-02T00:00:00Z" },
];

function as(role: AuthContextModule.UserRole, id: string) {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: { id, email: "x@x.test", role, grants: defaultGrants(role), company_id: "c", is_active: true, must_change_password: false, employee: null, permissions: [] },
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
}

function renderPage() {
  return render(
    <MemoryRouter>
      <AnnouncementsPage />
    </MemoryRouter>,
  );
}

describe("1.10 Announcements page", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(platform, "fetchAnnouncements").mockResolvedValue(POSTS);
  });

  it("HR level can delete any post", async () => {
    const user = userEvent.setup();
    as("hr_admin", "u-hr");
    const del = vi.spyOn(platform, "deleteAnnouncement").mockResolvedValue(undefined);
    renderPage();
    expect(await screen.findByRole("button", { name: "Delete New payroll date" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Delete Office closed Friday" }));
    expect(del).toHaveBeenCalledWith("a1");
    expect(screen.queryByText("Office closed Friday")).not.toBeInTheDocument();
  });

  it("a manager can delete only their own post", async () => {
    as("manager", "u-mgr");
    renderPage();
    expect(await screen.findByRole("button", { name: "Delete Office closed Friday" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Delete New payroll date" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Post an announcement" })).toHaveAttribute("href", "/announcements/new");
  });

  it("an employee sees posts with no delete button and no post link", async () => {
    as("employee", "u-emp");
    renderPage();
    expect(await screen.findByText("Office closed Friday")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /delete/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Post an announcement" })).not.toBeInTheDocument();
  });
});
