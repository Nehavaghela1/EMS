import type { CompanyLocale } from "../app/auth-context";

/**
 * The company locale `/auth/me` returns (work prompt 34). The screens take the currency, number
 * grouping, date format and labels from it, so a test that expects "₹1,00,000" signs in as an
 * Indian company and one that expects "AED" signs in as a UAE company. Kept here, in one place,
 * so no screen test types a currency rule of its own.
 */
export const INDIA_LOCALE: CompanyLocale = {
  country: "IN",
  currency: "INR",
  date_format: "DD/MM/YYYY",
  timezone: "Asia/Kolkata",
  number_locale: "en-IN",
  tax_id_label: "PAN",
  bank_identifier: "ifsc",
  branch_code_label: "IFSC code",
};

export const UAE_LOCALE: CompanyLocale = {
  country: "AE",
  currency: "AED",
  date_format: "DD/MM/YYYY",
  timezone: "Asia/Dubai",
  number_locale: "en-AE",
  tax_id_label: null,
  bank_identifier: "iban",
  branch_code_label: null,
};
