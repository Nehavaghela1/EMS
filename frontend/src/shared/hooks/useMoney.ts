import { useAuth } from "../../app/auth-context";
import { currencyMark, formatAmount, formatMoney, type MoneyDigits, type MoneyLocale } from "../utils/money";

/**
 * Money for the signed-in company (work prompt 34). `currency` overrides the company's for
 * data that carries its own (a payslip's `currency`); the grouping is always the company's.
 */
export function useMoney(currency?: string | null) {
  const { user } = useAuth();
  const locale: MoneyLocale = {
    currency: currency ?? user?.locale?.currency ?? null,
    numberLocale: user?.locale?.number_locale ?? null,
    currencyDisplay: user?.locale?.currency_display ?? null,
  };
  return {
    locale,
    money: (value: unknown, digits: MoneyDigits = "2") => formatMoney(value, locale, digits),
    amount: (value: unknown, digits: MoneyDigits = "2") => formatAmount(value, locale, digits),
    mark: currencyMark(locale),
  };
}
