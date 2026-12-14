# work_prompt_34 — Money, dates and identifiers follow the country everywhere

Branch: `wp/34-country-surfaces`, stacked on
`wp/33-country-neutral-engine`. Commit in 2 or 3 logical parts,
push, open a PR. Never merge, never push to main.

**The standing rule from `work_prompt_32.md` applies in full.**

## Scope — every surface a person sees

WP27 made the payslip **PDF** country-aware. Nothing else. A UAE
company still sees rupees, Indian number words, IFSC fields and
PAN rows on screen. This package finishes that job on both sides.

### Backend

```
service.py:1999-2001   hourly line name "Rs{rate}/hr"
service.py:3522-3591   payslip PDF lakh/crore words (check: WP27 may have closed this)
service.py:4648-4692   worksheet PDF currency, 16(ia), 87A, "Cess (4%)"
service.py:4955-4956   XLSX cells written as "Rs{v}"
pdf_export.py:61-913   _fmt_inr, currency stripping, FY/PAN/regime labels
payment_files.py:26,60 PaymentLine.ifsc; one neutral csv, no WPS for AE
service.py:994-1008    the company payout account still demands an IFSC
template_catalogue.py:54,95-200  Bengaluru sample, "INR 50000.00", Indian letters
settings_catalogue.py:86,96      timezone Asia/Kolkata and DD/MM/YYYY regardless of country
identity/schemas.py:165-187      PAN and GSTIN formats enforced for every country
hr/schemas.py:217-226            employee PAN format enforced for every country
hr/models.py:320-321             pan_enc / pan_last3 is the only tax identity
```

### Frontend

```
payroll/components/PayslipDocument.tsx:15-245  lakh/crore words, en-IN
payroll/components/TaxWorksheetModal.tsx       formatINR, PAN, 206AA, 16(ia), 87A
payroll/printUtils.ts                          en-IN currency
payroll/api.ts:85-958                          stale PF/ESI types, Gujarat, ifsc
payroll/pages/MyPayslipPage.tsx                lakh words, PAN, IFSC, "Ahmedabad, India"
payroll/pages/PayrollRunPage.tsx               IFSC, "TDS SHEET", NEFT/RTGS, Indian banks
payroll/pages/PayrollInputsPage.tsx            PF/ESI/PT/regime override UI
payroll/pages/ReimbursementsPage.tsx, RaisesPage.tsx   en-IN currency
shared/utils/date.ts:2-46                      always DD/MM/YYYY, ignores the setting
platform/pages/PlatformPayrollPage.tsx, PlatformStatutoryPage.tsx
identity/pages/CreateWorkspacePage.tsx         IN/INR/Kolkata defaults, timezone dropped
identity/schemas.ts:14-46, RegisterCompanyPage country not asked, company PAN required
hr/pages/EmployeeProfilePage.tsx               "PF 12%", "Rs21,000", "Gujarat, India", PAN, IFSC
settings/pages/LocationFormPage.tsx:20         location country default IN
```

Check each line before you change it. WP27 closed some of these
and the audit predates it. Report any that were already fixed
rather than touching them.

## What to build

### 1. One money formatter, fed by the server

There must be exactly one function in the frontend that renders
money, and it takes the currency from the data, never from a
constant. Every screen above uses it. `toLocaleString("en-IN")`
must appear nowhere afterwards except inside that one function's
India branch.

The server already sends `currency` on the payslip
(`schemas.py:283`). Where a screen renders money and the response
carries no currency, **add it to the response** rather than
guessing in the browser. Rule 13 holds: never display a money
figure the backend did not compute, and that extends to the unit
it is computed in.

### 2. Number-to-words stops being Indian

`PayslipDocument.tsx` writes lakh and crore. The pack already
knows a country's words, as the PDF proves. Either send the worded
amount from the server, which is the simpler and more consistent
answer, or send the convention and let the one formatter apply it.
Pick the server, unless reading the code shows a reason not to;
say which you picked.

### 3. The tax identity generalises

`pan_enc` / `pan_last3` is India's PAN with India's name on it.
Rename to a country-neutral tax identity, keeping the encryption
and the last-three behaviour exactly as they are, with the label
and the format coming from the pack — the pack already carries a
tax id label. A country with no tax id shows no field.

This touches a migration on encrypted columns. **Rename, do not
re-encrypt, and do not read the plaintext in the migration.**

Company PAN and GSTIN
(`identity/schemas.py:165-187`) are enforced for every country
today. They become the pack's business-identifier formats.

### 4. Bank identifiers

`service.py:994-1008` still requires an IFSC on the company's own
payout account, even for a UAE company whose employees already use
IBANs. The payout account follows the same pack rule the employee
accounts now follow.

`payment_files.py` carries an `ifsc` field and one neutral CSV. Do
not build a UAE WPS file in this package — it is a real format
with real rules and it deserves its own prompt. Make the field
country-neutral, keep the CSV, and say in the report that WPS is
not built.

### 5. Timezone and date format default from the country

`settings_catalogue.py:86,96` defaults every company to
Asia/Kolkata and DD/MM/YYYY. These are defaults for a **new**
company and must come from its country. An existing company's
stored value never changes — migrating someone's timezone would
move their attendance days.

Also: `CreateWorkspacePage` collects a timezone and drops it
(`identity/service.py:1449-1457` was named in the audit). Verify
whether that is still true and fix it if so. A dropped timezone
means the company's days are wrong from day one.

### 6. Registration asks for the country

`RegisterCompanyPage` does not ask. Every default downstream flows
from this one answer, so it must be asked, with the list coming
from the server.

## Tests

New `tests/rules/test_34_country_surfaces.py` plus frontend tests:

- S1 a new company in each payroll-ready country gets that
  country's currency, timezone and date format as defaults, and an
  existing company's stored values are untouched.
- S2 an AE payslip response carries AED, and its worded amount
  uses no Indian unit.
- S3 the company payout account takes an IBAN for AE and refuses
  one for India, mirroring the employee rule.
- S4 the tax identity field shows the pack's label, and a country
  with none shows no field; the encrypted value survives the
  migration unchanged — prove this by round-tripping a value
  written before the migration.
- S5 India's screens are unchanged: same symbol, same words, same
  date format, same labels.
- Frontend: one test that the money formatter renders AED for an
  AE payslip and the Indian format for an Indian one, and one
  that `en-IN` appears in no file but the formatter.

Break each, confirm the right test goes red, restore, show the
MUTATION grep empty.

## Gates, run once at the end

As in `work_prompt_32.md`, plus the no-hardcoding grep from
`work_prompt_36.md`. Name every skipped test. No heredocs, no
`python -c`.

## Report

- Which audited lines were already fixed by WP27 and left alone.
- Which are now closed, and which remain.
- Confirmation that the encrypted tax identity round-tripped.
- That WPS is not built.
