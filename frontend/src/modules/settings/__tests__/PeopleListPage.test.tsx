import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { PeopleListPage } from "../pages/PeopleListPage";
import * as hrApi from "../../hr/api";
import * as AuthContextModule from "../../../app/auth-context";
import * as savedViews from "../../../shared/api/savedViews";
import type { PeopleListItem } from "../../hr/api";
import { defaultGrants } from "../../../test-utils/defaultGrants";

/** Work prompt 24: the designations, grades and employment types screens. */

function signIn(role: AuthContextModule.UserRole) {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      id: "u1",
      email: "me@acme.test",
      role,
      grants: defaultGrants(role),
      company_id: "c1",
      is_active: true,
      must_change_password: false,
      employee: null,
      permissions: [],
    },
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  } as unknown as ReturnType<typeof AuthContextModule.useAuth>);
}

function row(id: string, name: string, extra: Partial<PeopleListItem> = {}): PeopleListItem {
  return { id, name, code: null, is_active: true, display_order: 0, department_id: null, category: null, in_use: 0, ...extra };
}

const GRADES = [
  row("g1", "Junior", { code: "L1", in_use: 3 }),
  row("g2", "Mid level", { code: "L2", display_order: 1 }),
  row("g3", "Senior", { code: "L3", display_order: 2 }),
];

function open(kind: hrApi.PeopleListKind) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter>
      <PeopleListPage kind={kind} />
    </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("work prompt 24 people lists", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(savedViews, "listSavedViews").mockResolvedValue([]);
  });

  it("shows the shipped list ticked, and no Delete on a row someone has", async () => {
    signIn("owner");
    vi.spyOn(hrApi, "listPeopleList").mockResolvedValue(GRADES);
    open("grades");
    const list = await screen.findByRole("table");
    expect(within(list).getAllByRole("checkbox").every((c) => (c as HTMLInputElement).checked)).toBe(true);
    expect(screen.queryByRole("button", { name: "Delete Junior" })).toBeNull();
    expect(screen.getByRole("button", { name: "Delete Senior" })).toBeInTheDocument();
    // UI-02 Job C: the count opens the people behind it.
    expect(screen.getByRole("link", { name: "3 users" })).toHaveAttribute("href", expect.stringContaining("/employees?"));
  });

  it("unticking deactivates, renaming sends the new name, and the arrow reorders", async () => {
    signIn("hr_admin");
    vi.spyOn(hrApi, "listPeopleList").mockResolvedValue(GRADES);
    const update = vi.spyOn(hrApi, "updatePeopleListItem").mockResolvedValue(GRADES[0]);
    const reorder = vi.spyOn(hrApi, "reorderPeopleList").mockResolvedValue(GRADES);
    open("grades");

    await userEvent.click(await screen.findByRole("checkbox", { name: "Use Senior" }));
    expect(update).toHaveBeenCalledWith("grades", "g3", { is_active: false });

    await userEvent.click(screen.getByRole("button", { name: "Mid level" }));
    const box = screen.getByRole("textbox", { name: "Rename Mid level" });
    await userEvent.clear(box);
    await userEvent.type(box, "Intermediate{Enter}");
    expect(update).toHaveBeenCalledWith("grades", "g2", { name: "Intermediate" });

    await userEvent.click(screen.getByRole("button", { name: "Move Senior up" }));
    expect(reorder).toHaveBeenCalledWith("grades", ["g1", "g3", "g2"]);
  });

  it("+ Add your own sends a grade's code and an employment type's pay category", async () => {
    signIn("owner");
    vi.spyOn(hrApi, "listPeopleList").mockResolvedValue(GRADES);
    const create = vi.spyOn(hrApi, "createPeopleListItem").mockResolvedValue(GRADES[0]);
    open("grades");
    await userEvent.type(await screen.findByRole("textbox", { name: "New grade name" }), "Principal");
    expect(screen.getByRole("button", { name: "+ Add your own" })).toBeDisabled();
    await userEvent.type(screen.getByRole("textbox", { name: "New grade code" }), "L4");
    await userEvent.click(screen.getByRole("button", { name: "+ Add your own" }));
    expect(create).toHaveBeenCalledWith("grades", { name: "Principal", code: "L4" });
  });

  it("an employment type is added with how payroll treats it", async () => {
    signIn("owner");
    vi.spyOn(hrApi, "listPeopleList").mockResolvedValue([row("t1", "Full time", { category: "full_time" })]);
    const create = vi.spyOn(hrApi, "createPeopleListItem").mockResolvedValue(GRADES[0]);
    open("employment-types");
    await userEvent.type(await screen.findByRole("textbox", { name: "New employment type name" }), "Gig");
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "How payroll treats it" }), "contract");
    await userEvent.click(screen.getByRole("button", { name: "+ Add your own" }));
    expect(create).toHaveBeenCalledWith("employment-types", { name: "Gig", category: "contract" });
  });

  it("a manager can read the list but sees no controls", async () => {
    signIn("manager");
    vi.spyOn(hrApi, "listPeopleList").mockResolvedValue(GRADES);
    open("grades");
    await screen.findByRole("table");
    expect(screen.queryByRole("button", { name: "+ Add your own" })).toBeNull();
    expect(screen.queryByRole("button", { name: /Move/ })).toBeNull();
    expect(screen.getByRole("checkbox", { name: "Use Junior" })).toBeDisabled();
  });

  it("shows the server's refusal", async () => {
    signIn("owner");
    vi.spyOn(hrApi, "listPeopleList").mockResolvedValue(GRADES);
    vi.spyOn(hrApi, "deletePeopleListItem").mockRejectedValue(new Error("The grade is in use."));
    open("grades");
    await userEvent.click(await screen.findByRole("button", { name: "Delete Senior" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });
});
