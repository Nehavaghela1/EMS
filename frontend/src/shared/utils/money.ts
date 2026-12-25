/**
 * The one place the screens write money (work prompt 34).
 *
 * The currency always comes from the data (a payslip's own `currency`, else the company's,
 * from `/auth/me` → `locale.currency`), and so does the number grouping (`locale.number_locale`,
 * e.g. Indian grouping for an Indian company). Nothing here knows a country: the browser's
 * Intl formatter does the writing. With no currency known the amount is written as a plain
 * number, never with a guessed symbol.
 */

export type MoneyDigits = "2" | "auto" | "0";

export interface MoneyLocale {
  currency?: string | null;
  numberLocale?: string | null;
  /** Package 23: the company's `locale.currency_display` — "symbol", "code" or "name". */
  currencyDisplay?: "symbol" | "code" | "name" | null;
}

function fractionDigits(digits: MoneyDigits): { minimumFractionDigits: number; maximumFractionDigits: number } {
  if (digits === "0") return { minimumFractionDigits: 0, maximumFractionDigits: 0 };
  if (digits === "auto") return { minimumFractionDigits: 0, maximumFractionDigits: 2 };
  return { minimumFractionDigits: 2, maximumFractionDigits: 2 };
}

function toNumber(value: unknown): number {
  const n = typeof value === "number" ? value : Number(value ?? 0);
  return Number.isFinite(n) ? n : 0;
}

/** `value` as money in `currency` ("₹6,60,000.00", "AED 47,000.00"). */
export function formatMoney(value: unknown, locale: MoneyLocale, digits: MoneyDigits = "2"): string {
  const n = toNumber(value);
  const numberLocale = locale.numberLocale ?? undefined;
  if (!locale.currency) {
    return n.toLocaleString(numberLocale, fractionDigits(digits));
  }
  return new Intl.NumberFormat(numberLocale, {
    style: "currency",
    currency: locale.currency,
    currencyDisplay: locale.currencyDisplay ?? "symbol",
    ...fractionDigits(digits),
  })
    .format(n)
    .replace(/ /g, " ");
}

/** `value` grouped the company's way, with no currency (for a column already labelled). */
export function formatAmount(value: unknown, locale: MoneyLocale, digits: MoneyDigits = "2"): string {
  return toNumber(value).toLocaleString(locale.numberLocale ?? undefined, fractionDigits(digits));
}

/** The currency's symbol for a label such as "Amount (₹)"; the code when there is none. */
export function currencyMark(locale: MoneyLocale): string {
  if (!locale.currency) return "";
  const part = new Intl.NumberFormat(locale.numberLocale ?? undefined, {
    style: "currency",
    currency: locale.currency,
  })
    .formatToParts(0)
    .find((p) => p.type === "currency");
  return part?.value ?? locale.currency;
}
