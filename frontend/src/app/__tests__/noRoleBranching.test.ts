import { describe, it, expect } from "vitest";

/**
 * Package UI-01 §7.2 (10): whether a control appears is decided by the signed-in
 * person's grants (useCan / Can / useCanEdit), never by comparing their role to
 * "hr_admin" or "manager". HR has whatever the owner granted.
 *
 * The allow-list is by path, each with the reason it is legitimate. Comparing the
 * role of a *displayed* employee (`e.system_role`) is data, not a permission check,
 * and is not matched by the pattern.
 */
const ALLOWED: Record<string, string> = {
  "/src/modules/platform/pages/AnnouncementsPage.tsx":
    "Mirrors the server: platform/service.py AnnouncementService.delete lets HR-level roles or the poster delete, by role, not by a grant.",
  "/src/modules/payroll/pages/ReimbursementsPage.tsx":
    "Mirrors the server: a manager reviews direct reports' claims by role (payroll/service.py); no reimbursement key carries team scope.",
  "/src/modules/platform/pages/DashboardPage.tsx":
    "Chooses which dashboard layout to draw from the role the /dashboard response itself returns; it gates no action control.",
};

const ROLE_COMPARE =
  /\.role\s*[!=]==?\s*["'](hr_admin|manager)["']|["'](hr_admin|manager)["']\s*[!=]==?\s*[\w?.]*\.role\b|\[[^\]]*["'](hr_admin|manager)["'][^\]]*\]\.includes\([\w?.]*\.role\)/;

const sources = import.meta.glob<string>("/src/modules/**/*.{ts,tsx}", {
  query: "?raw",
  import: "default",
  eager: true,
});

describe("no role branching in module code", () => {
  it("scans the module sources", () => {
    expect(Object.keys(sources).length).toBeGreaterThan(100);
  });

  it("no file outside the allow-list compares user.role to hr_admin or manager", () => {
    const offenders: string[] = [];
    for (const [path, text] of Object.entries(sources)) {
      if (path.includes("/__tests__/") || path in ALLOWED) continue;
      text.split("\n").forEach((line, i) => {
        if (ROLE_COMPARE.test(line)) offenders.push(`${path}:${i + 1}: ${line.trim()}`);
      });
    }
    expect(offenders).toEqual([]);
  });

  it("every allow-listed file exists and still needs its entry", () => {
    for (const path of Object.keys(ALLOWED)) {
      expect(sources[path], path).toBeDefined();
      expect(sources[path].split("\n").some((l) => ROLE_COMPARE.test(l)), path).toBe(true);
    }
  });
});
