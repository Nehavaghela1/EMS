import { describe, expect, it } from "vitest";
import {
  applyNavCustomisation,
  parseCompanyNavCustomisation,
  parsePersonalNavCustomisation,
} from "../navCustomisation";
import { visibleScopeItems, MODULE_NAV } from "../moduleNav";
import type { CurrentUser } from "../auth-context";

function makeUser(grants: Record<string, { level: string; scope: string }>): CurrentUser {
  return {
    id: "u1",
    email: "test@example.com",
    role: "employee",
    company_id: "c1",
    is_active: true,
    must_change_password: false,
    employee: { id: "e1", full_name: "Test User" } as unknown as CurrentUser["employee"],
    permissions: [],
    grants: grants as CurrentUser["grants"],
  };
}

describe("navCustomisation", () => {
  const payrollMod = MODULE_NAV.find((m) => m.id === "payroll")!;

  it("pins favourites to the top and reorders items per user (S35)", () => {
    const user = makeUser({
      "payroll.payslips": { level: "view", scope: "own" },
      "payroll.reimbursements": { level: "view", scope: "own" },
      "payroll.statements": { level: "view", scope: "own" },
    });
    const base = visibleScopeItems(user, payrollMod);
    const result = applyNavCustomisation(
      "payroll",
      base,
      {},
      {
        pinned: ["/payroll/documents"],
        order: { "payroll:my": ["/payroll/reimbursements", "/payroll/payslip", "/payroll/documents"] },
      },
    );

    expect(result.my.map((i) => i.href)).toEqual([
      "/payroll/documents",
      "/payroll/reimbursements",
      "/payroll/payslip",
    ]);
    expect(result.my[0].pinned).toBe(true);
    expect(result.my[1].pinned).toBe(false);
  });

  it("removes a pinned item when the user's permission is removed (S35)", () => {
    const userWithPerm = makeUser({
      "payroll.payslips": { level: "view", scope: "own" },
      "payroll.reimbursements": { level: "view", scope: "own" },
    });
    const personal = { pinned: ["/payroll/reimbursements"] };

    const withPerm = applyNavCustomisation("payroll", visibleScopeItems(userWithPerm, payrollMod), {}, personal);
    expect(withPerm.my.some((i) => i.href === "/payroll/reimbursements")).toBe(true);

    // Permission removed:
    const userWithoutPerm = makeUser({
      "payroll.payslips": { level: "view", scope: "own" },
    });
    const withoutPerm = applyNavCustomisation(
      "payroll",
      visibleScopeItems(userWithoutPerm, payrollMod),
      {},
      personal,
    );
    expect(withoutPerm.my.some((i) => i.href === "/payroll/reimbursements")).toBe(false);
  });

  it("renames and hides items company-wide without altering permissions (S36)", () => {
    const user = makeUser({
      "payroll.payslips": { level: "view", scope: "own" },
      "payroll.reimbursements": { level: "view", scope: "own" },
    });
    const base = visibleScopeItems(user, payrollMod);
    const company = {
      renamed: { "/payroll/payslip": "Pay Slips" },
      hidden: ["/payroll/reimbursements"],
    };

    const hiddenResult = applyNavCustomisation("payroll", base, company, {});
    expect(hiddenResult.my.map((i) => i.label)).toEqual(["Pay Slips"]);

    // Unhiding restores previous access
    const unhiddenResult = applyNavCustomisation("payroll", base, { renamed: company.renamed }, {});
    expect(unhiddenResult.my.map((i) => i.href)).toEqual([
      "/payroll/payslip",
      "/payroll/reimbursements",
    ]);
  });

  it("parses invalid or empty JSON safely", () => {
    expect(parseCompanyNavCustomisation("")).toEqual({});
    expect(parseCompanyNavCustomisation("not-json")).toEqual({});
    expect(parsePersonalNavCustomisation(null)).toEqual({});
    expect(parsePersonalNavCustomisation("not-json")).toEqual({});
  });
});
