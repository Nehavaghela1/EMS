import { describe, it, expect } from "vitest";
import { canGrant, type PermissionLevel, type PermissionScope } from "../useCan";
import type { CurrentUser } from "../auth-context";

function makeUser(
  role: CurrentUser["role"],
  grants: CurrentUser["grants"] = {},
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
  };
}

describe("canGrant / useCan", () => {
  it("owner always has access; super_admin never has tenant matrix access; null user has none", () => {
    expect(canGrant(null, "hr.employees", "view")).toBe(false);
    expect(canGrant(makeUser("owner"), "hr.employees", "configure", "company")).toBe(true);
    expect(canGrant(makeUser("super_admin"), "hr.employees", "view")).toBe(false);
  });

  it("enforces level ordering none < view < operate < configure", () => {
    const levels: PermissionLevel[] = ["view", "operate", "configure"];
    const user = makeUser("hr_admin", {
      "hr.employees": { level: "operate", scope: "company", mode: "allow" },
    });
    expect(canGrant(user, "hr.employees", "view")).toBe(true);
    expect(canGrant(user, "hr.employees", "operate")).toBe(true);
    expect(canGrant(user, "hr.employees", "configure")).toBe(false);
    for (const lvl of levels) {
      expect(canGrant(user, "payroll.runs", lvl)).toBe(false);
    }
  });

  it("enforces scope ordering own < team < department < location < company", () => {
    const scopes: PermissionScope[] = ["own", "team", "department", "location", "company"];
    const user = makeUser("manager", {
      "time_leave.leaves": { level: "operate", scope: "department", mode: "allow" },
    });
    expect(canGrant(user, "time_leave.leaves", "view", "own")).toBe(true);
    expect(canGrant(user, "time_leave.leaves", "view", "team")).toBe(true);
    expect(canGrant(user, "time_leave.leaves", "view", "department")).toBe(true);
    expect(canGrant(user, "time_leave.leaves", "view", "location")).toBe(false);
    expect(canGrant(user, "time_leave.leaves", "view", "company")).toBe(false);
    expect(scopes.length).toBe(5);
  });
});
