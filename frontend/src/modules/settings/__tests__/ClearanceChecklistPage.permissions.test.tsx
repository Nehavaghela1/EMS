import { render, screen } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { ClearanceChecklistPage } from "../pages/ClearanceChecklistPage";
import * as hrApi from "../../hr/api";
import * as AuthContextModule from "../../../app/auth-context";

/**
 * UI-01 paired permission test. Both cases render the same page with the same network
 * data and the same role; only the hr.clearance_checklist grant differs. The list loads
 * with GET /clearance-checklist (view, company); adding (POST) and removing (DELETE) an
 * item both need configure at company scope.
 */

type Level = "view" | "configure";

const ITEMS: hrApi.ChecklistItem[] = [{ id: "i1", function: "it", label: "Laptop returned" }];

/** Every control that changes the checklist: absent for view, present for configure. */
const GATED_BUTTONS: RegExp[] = [/^add to it$/i, /^add to finance$/i, /^add to hr$/i, /^remove laptop returned$/i];
const GATED_INPUTS: string[] = ["New IT item", "New Finance item", "New HR item"];

function signIn(level: Level) {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      id: "u1",
      email: "hr@acme.test",
      role: "hr_admin",
      company_id: "c1",
      is_active: true,
      must_change_password: false,
      employee: null,
      permissions: [],
      grants: { "hr.clearance_checklist": { level, scope: "company", mode: "role" } },
    } as AuthContextModule.CurrentUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
}

async function renderAs(level: Level) {
  signIn(level);
  render(
    <MemoryRouter>
      <ClearanceChecklistPage />
    </MemoryRouter>,
  );
  expect(await screen.findByText("Laptop returned")).toBeInTheDocument();
}

describe("UI-01: ClearanceChecklistPage draws only what hr.clearance_checklist allows", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(hrApi, "listChecklistItems").mockResolvedValue(ITEMS);
    vi.spyOn(hrApi, "listDepartments").mockResolvedValue({ items: [] } as unknown as Awaited<
      ReturnType<typeof hrApi.listDepartments>
    >);
  });

  it("A: view grant shows the checklist with no add, remove or item inputs", async () => {
    await renderAs("view");
    expect(screen.queryByRole("button", { name: /add|create|edit|delete|save/i })).toBeNull();
    for (const name of GATED_BUTTONS) expect(screen.queryByRole("button", { name })).toBeNull();
    for (const label of GATED_INPUTS) expect(screen.queryByLabelText(label)).toBeNull();
  });

  it("B: configure grant shows add, remove and the item inputs", async () => {
    await renderAs("configure");
    for (const name of GATED_BUTTONS) expect((await screen.findAllByRole("button", { name })).length).toBeGreaterThan(0);
    for (const label of GATED_INPUTS) expect(screen.getByLabelText(label)).toBeInTheDocument();
  });
});
