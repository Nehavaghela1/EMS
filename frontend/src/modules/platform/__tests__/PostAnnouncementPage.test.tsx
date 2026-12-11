import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { PostAnnouncementPage } from "../pages/PostAnnouncementPage";
import * as platformApi from "../api";
import * as hrApi from "../../hr/api";
import * as AuthContextModule from "../../../app/auth-context";
import type { Announcement } from "../api";
import type { Department, GroupListItem } from "../../hr/api";

function signIn(role: AuthContextModule.UserRole) {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: { id: "u1", email: "me@acme.test", role, company_id: "c1", is_active: true, must_change_password: false, employee: null, permissions: [] },
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  } as unknown as ReturnType<typeof AuthContextModule.useAuth>);
}

const page = <T,>(items: T[]) => ({ items, page: 1, limit: 100, total: items.length, pages: 1, has_next: false });

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/announcements/new"]}>
      <PostAnnouncementPage />
    </MemoryRouter>,
  );
}

describe("Package 3.3: PostAnnouncementPage", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(hrApi, "listDepartments").mockResolvedValue(page([{ id: "d1", name: "Sales" } as Department]));
    vi.spyOn(hrApi, "listGroups").mockResolvedValue([
      { id: "g1", name: "L2 people", description: null, match: "all", is_system: false, member_count: 3 },
      { id: "g-sys", name: "Department: Sales", description: null, match: "all", is_system: true, member_count: 5 },
    ] as GroupListItem[]);
  });

  it("HR posts to a group, and product-kept groups are not offered", async () => {
    signIn("hr_admin");
    const create = vi.spyOn(platformApi, "createAnnouncement").mockResolvedValue({} as Announcement);
    const user = userEvent.setup();
    renderPage();

    await user.type(screen.getByLabelText("Title"), "Town hall");
    await user.type(screen.getByLabelText("Message"), "Friday at 4");
    await user.selectOptions(screen.getByLabelText("Send to"), "group");
    const group = await screen.findByLabelText("Group");
    expect(screen.queryByRole("option", { name: /Department: Sales/ })).toBeNull();
    await user.selectOptions(group, "g1");
    await user.click(screen.getByRole("button", { name: "Post" }));

    expect(create).toHaveBeenCalledWith({
      title: "Town hall",
      content: "Friday at 4",
      target_role: "all",
      department_id: null,
      group_id: "g1",
    });
    expect(await screen.findByRole("status")).toHaveTextContent("Announcement posted.");
  });

  it("a manager can only choose a department", async () => {
    signIn("manager");
    const create = vi.spyOn(platformApi, "createAnnouncement").mockResolvedValue({} as Announcement);
    const user = userEvent.setup();
    renderPage();

    const kinds = screen.getByLabelText("Send to");
    expect(Array.from((kinds as HTMLSelectElement).options).map((o) => o.value)).toEqual(["department"]);
    await user.type(screen.getByLabelText("Title"), "Team lunch");
    await user.type(screen.getByLabelText("Message"), "Noon");
    expect(screen.getByRole("button", { name: "Post" })).toBeDisabled();
    await user.selectOptions(await screen.findByLabelText("Department"), "d1");
    await user.click(screen.getByRole("button", { name: "Post" }));
    expect(create).toHaveBeenCalledWith(
      expect.objectContaining({ department_id: "d1", group_id: null, target_role: "all" }),
    );
  });
});
