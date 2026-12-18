import { describe, it, expect, vi } from "vitest";
import { render, renderHook, screen } from "@testing-library/react";
import { Can } from "../Can";
import { useCanEdit } from "../useCanEdit";
import type { CurrentUser } from "../auth-context";

let mockUser: CurrentUser | null = null;

vi.mock("../auth-context", () => ({
  useAuth: () => ({ user: mockUser }),
}));

type Level = "view" | "operate" | "configure";

function makeUser(
  role: CurrentUser["role"],
  grants: Record<string, { level: Level; scope: string; mode: string }> = {},
): CurrentUser {
  return {
    id: "u1",
    email: "u@example.com",
    role,
    company_id: "c1",
    is_active: true,
    must_change_password: false,
    employee: null,
    permissions: [],
    grants,
  } as CurrentUser;
}

const grant = (level: Level, scope = "company") => ({ level, scope, mode: "allow" });

function renderAdd(scope?: "team" | "company") {
  return render(
    <Can k="company.locations" level="operate" scope={scope} fallback={<span>Read only</span>}>
      <button type="button">Add location</button>
    </Can>,
  );
}

describe("<Can>", () => {
  it("renders children when the grant reaches the level", () => {
    mockUser = makeUser("employee", { "company.locations": grant("configure") });
    renderAdd();
    expect(screen.getByRole("button", { name: "Add location" })).toBeInTheDocument();
    expect(screen.queryByText("Read only")).not.toBeInTheDocument();
  });

  it("removes the control from the DOM (not disabled) and shows the fallback below the level", () => {
    mockUser = makeUser("employee", { "company.locations": grant("view") });
    renderAdd();
    expect(screen.queryByRole("button", { name: "Add location" })).toBeNull();
    expect(screen.getByText("Read only")).toBeInTheDocument();
  });

  it("renders nothing by default when no fallback is given", () => {
    mockUser = makeUser("employee");
    const { container } = render(
      <Can k="company.locations" level="view">
        <button type="button">Open</button>
      </Can>,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("respects scope", () => {
    mockUser = makeUser("manager", { "company.locations": grant("operate", "team") });
    renderAdd("company");
    expect(screen.queryByRole("button", { name: "Add location" })).toBeNull();
  });

  it("owner passes, super admin and signed-out never pass", () => {
    mockUser = makeUser("owner");
    const { unmount } = renderAdd();
    expect(screen.getByRole("button", { name: "Add location" })).toBeInTheDocument();
    unmount();
    mockUser = makeUser("super_admin");
    renderAdd();
    expect(screen.queryByRole("button", { name: "Add location" })).toBeNull();
    mockUser = null;
    expect(renderHook(() => useCanEdit("company.locations")).result.current.canView).toBe(false);
  });
});

describe("useCanEdit", () => {
  it.each<[Level, boolean, boolean, boolean]>([
    ["view", true, false, false],
    ["operate", true, true, false],
    ["configure", true, true, true],
  ])("a %s grant gives view=%s operate=%s configure=%s", (level, v, o, c) => {
    mockUser = makeUser("hr_admin", { "hr.letters": grant(level) });
    const { result } = renderHook(() => useCanEdit("hr.letters"));
    expect(result.current).toEqual({ canView: v, canOperate: o, canConfigure: c });
  });

  it("no grant gives all false; scope narrows all three", () => {
    mockUser = makeUser("employee", { "hr.letters": grant("configure", "own") });
    expect(renderHook(() => useCanEdit("payroll.runs")).result.current).toEqual({
      canView: false,
      canOperate: false,
      canConfigure: false,
    });
    expect(renderHook(() => useCanEdit("hr.letters", "company")).result.current.canView).toBe(false);
    expect(renderHook(() => useCanEdit("hr.letters", "own")).result.current.canConfigure).toBe(true);
  });
});
