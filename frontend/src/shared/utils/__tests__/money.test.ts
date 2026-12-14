import { describe, expect, it, vi } from "vitest";
import { renderHook } from "@testing-library/react";
import * as AuthContextModule from "../../../app/auth-context";
import { useMoney } from "../../hooks/useMoney";
import { currencyMark, formatAmount, formatMoney } from "../money";
import { formatDate, setDateFormat } from "../date";
import { INDIA_LOCALE, UAE_LOCALE } from "../../../test-utils/locale";

/** Work prompt 34: the screens write money and dates from the company's locale, never India's. */

const india = { currency: INDIA_LOCALE.currency, numberLocale: INDIA_LOCALE.number_locale };
const uae = { currency: UAE_LOCALE.currency, numberLocale: UAE_LOCALE.number_locale };

describe("WP34 money formatter", () => {
  it("an Indian company sees rupees in Indian grouping", () => {
    expect(formatMoney(660000, india)).toBe("₹6,60,000.00");
    expect(formatMoney("1234567.5", india, "0")).toBe("₹12,34,568");
    expect(currencyMark(india)).toBe("₹");
  });

  it("a UAE company sees dirhams in thousands grouping, with no rupee and no Indian grouping", () => {
    const text = formatMoney(660000, uae);
    expect(text).toContain("660,000.00");
    expect(text).toMatch(/AED/);
    expect(text).not.toMatch(/₹|6,60,000/);
    expect(formatAmount(1234567, uae, "0")).toBe("1,234,567");
  });

  it("with no currency known it writes a plain number, never a guessed symbol", () => {
    expect(formatMoney(1500, {})).toBe("1,500.00");
    expect(currencyMark({})).toBe("");
  });
});

describe("WP34 useMoney follows the signed-in company", () => {
  it("a UAE company's screens write dirhams; a payslip's own currency wins", () => {
    vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
      status: "authenticated",
      user: { id: "u", email: "hr@gulf.test", role: "hr_admin", company_id: "c", locale: UAE_LOCALE } as AuthContextModule.CurrentUser,
      login: vi.fn(),
      establishSession: vi.fn(),
      logout: vi.fn(),
      sessionExpired: false,
    });
    const company = renderHook(() => useMoney()).result.current;
    expect(company.money(47000)).toMatch(/^AED\s?47,000\.00$/);
    expect(company.mark).toBe("AED");
    const payslip = renderHook(() => useMoney("INR")).result.current;
    expect(payslip.money(1500)).toContain("₹");
    vi.restoreAllMocks();
  });
});

describe("WP34 date format follows the company", () => {
  it("writes the company's format and falls back to DD/MM/YYYY", () => {
    try {
      setDateFormat("MM/DD/YYYY");
      expect(formatDate("2026-11-30")).toBe("11/30/2026");
      setDateFormat("YYYY-MM-DD");
      expect(formatDate("2026-11-30")).toBe("2026-11-30");
      setDateFormat("not a format");
      expect(formatDate("2026-11-30")).toBe("30/11/2026");
    } finally {
      setDateFormat(null);
    }
  });
});

describe("WP34 no screen holds a country rule", () => {
  // Every non-test source file, read as text at build time.
  const sources = import.meta.glob(["../../../**/*.{ts,tsx}", "!**/__tests__/**", "!**/test-utils/**", "!**/*.test.*"], {
    query: "?raw",
    import: "default",
    eager: true,
  }) as Record<string, string>;

  it("no source file writes money the Indian way by hand", () => {
    const offenders = Object.entries(sources)
      .filter(([, text]) => /toLocaleString\(\s*["']en-IN["']|toLocaleDateString\(\s*["']en-IN["']|₹\{|`₹\$\{/.test(text))
      .map(([path]) => path);
    expect(Object.keys(sources).length).toBeGreaterThan(50);
    expect(offenders).toEqual([]);
  });
});
