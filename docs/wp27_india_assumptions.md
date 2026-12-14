# Work prompt 27, step 1 — where India is assumed rather than looked up

Read-only audit, 14 Dec 2026. Each line was read in the file. LOOKED UP = the code reads the
company's country (or a country-filtered table) at that point. HARDCODED = must move into a
country pack. Status after WP27 is in the last column of the summary at the end.

## Backend compute

```
app/modules/payroll/payslip_engine.py:56-65    StatutoryConfigSpec defaults pf/esi/pt/tds on, regime "new"   -> HARDCODED
app/modules/payroll/payslip_engine.py:68-98    PfRateSpec / EsiRateSpec, ESI average daily wage              -> HARDCODED
app/modules/payroll/payslip_engine.py:256-270  balance = CTC - employer PF (Indian CTC convention)           -> HARDCODED
app/modules/payroll/payslip_engine.py:310-317  MissingRateError when PF/ESI on without a rate                -> HARDCODED
app/modules/payroll/payslip_engine.py:382-458  EPF, ESI, PT (Gujarat leaver rule), LWF lines                 -> HARDCODED
app/modules/payroll/payslip_engine.py:469-534  TDS projection, April-March year, 87A, cess                   -> HARDCODED
app/modules/payroll/service.py:831-835         company_country() reads company.country (fallback "IN")     -> LOOKED UP
app/modules/payroll/service.py:837-846         statutory config created with every Indian switch on        -> HARDCODED
app/modules/payroll/service.py:906-929         PT state must be a state of the company's country           -> LOOKED UP
app/modules/payroll/service.py:994-1008        payout needs an IFSC code                                   -> HARDCODED
app/modules/payroll/service.py:1104-1130       list_rates/add_rate default "IN", scheme check only for IN  -> HARDCODED
app/modules/payroll/service.py:1217-1224       PT slabs for company country + state                        -> LOOKED UP
app/modules/payroll/service.py:1616-1620       create_run refuses a country not payroll ready              -> LOOKED UP
app/modules/payroll/service.py:1730-1791       _rates_for_month: queries by country (LOOKED UP); "epf"/"esi",
                                               PT-state rule, April FY, regime slabs                       -> HARDCODED
app/modules/payroll/service.py:1805-1816       StatutoryConfigSpec from Indian switches                    -> HARDCODED
app/modules/payroll/service.py:1999-2001       hourly line name "₹{rate}/hr"                               -> HARDCODED
app/modules/payroll/service.py:2018-2030       April FY start, YTD TDS by code "TDS"                       -> HARDCODED
app/modules/payroll/service.py:2213-2268       per-employee pf/esi/pt/regime overrides                     -> HARDCODED
app/modules/payroll/service.py:2352-2400       overtime wage base via _rates_for_month; DA/RA codes        -> HARDCODED
app/modules/payroll/service.py:2577-2601       basic fallback 40% of gross; Indian FY string               -> HARDCODED
app/modules/payroll/service.py:3149            currency = company.currency (fallback "INR")                -> LOOKED UP
app/modules/payroll/service.py:3711-3713       bank details refused for non-payroll-ready countries        -> LOOKED UP
app/modules/payroll/service.py:3725,3746       bank details saved with ifsc_code                           -> HARDCODED
app/modules/payroll/service.py:4249-4569       tax worksheet: April FY, "IN" fallback without config (bug),
                                               regime new, PAN/206AA, 16(ia), ₹ slab labels, 87A, cess     -> HARDCODED
app/modules/payroll/repository.py:826-877      YTD gross/TDS queries April-March, code "TDS"               -> HARDCODED
app/modules/payroll/repository.py:338-530      PT slab, tax slab, statutory rate queries by country        -> LOOKED UP
app/modules/hr/service.py:2287-2300            F&F: pf_on defaults True; EPF row by company.country        -> HARDCODED / LOOKED UP
app/modules/hr/service.py:2301-2373            F&F payslip with PF on, FY = year+1, basic 40%, day = /30   -> HARDCODED
app/modules/hr/service.py:2428-2444            gratuity is a manual amount, no country formula             -> HARDCODED
app/modules/platform/service.py:1175-1178      rate-draft comparison April FY                              -> HARDCODED
app/modules/platform/repository.py:248-251     stale-row check April FY                                    -> HARDCODED
app/modules/platform/models.py:145             RATE_SCHEME_GROUPS epf_esi, professional_tax                -> HARDCODED
```

## Models, schemas, migrations

```
app/modules/payroll/models.py:65-67            TaxRegime old/new enum                                     -> HARDCODED
app/modules/payroll/models.py:87               SalaryStructure.country default "IN" (never read by a run)  -> HARDCODED
app/modules/payroll/models.py:212              StatutoryConfig.country default "IN", overwritten from company -> LOOKED UP
app/modules/payroll/models.py:217-233          pf/esi/pt/tds switches default True, LWF columns            -> HARDCODED
app/modules/payroll/models.py:240,538,570      ifsc_code columns (employee bank account NOT NULL)          -> HARDCODED
app/modules/payroll/models.py:263-265,317-319  PtSlab/StatutoryRate country (default only on insert)       -> LOOKED UP
app/modules/payroll/models.py:286-288,324-332  StatutoryScheme epf/esi; EPF/ESI-only columns               -> HARDCODED
app/modules/payroll/models.py:354-357          TaxSlab country LOOKED UP; financial_year "YYYY-YYYY" April -> HARDCODED
app/modules/payroll/models.py:746-757          EmployeeStatutoryOverride pf/esi/pt/regime                  -> HARDCODED
app/modules/payroll/schemas.py:101             SalaryStructureCreateRequest.country = "IN"                 -> HARDCODED
app/modules/payroll/schemas.py:222-224         account 9-18 digits, IFSC regex (an IBAN is refused)        -> HARDCODED
app/modules/payroll/schemas.py:245-300,410-485 EPF/ESI/PT/LWF/TDS fields, FY pattern                       -> HARDCODED
app/modules/payroll/schemas.py:772-811,983-986 worksheet PAN/87A/cess; override pf/esi/pt/regime           -> HARDCODED
app/modules/payroll/router.py:456              list_tax_slabs country default "IN"                         -> HARDCODED
app/modules/identity/models.py:82,139-142      location/company country "IN", currency "INR", GST/PAN      -> HARDCODED
app/modules/identity/schemas.py:130,165-187    register country "IN"; PAN and GSTIN formats always enforced -> HARDCODED
app/modules/identity/schemas.py:675-676,742    workspace defaults IN/INR; location IN                      -> HARDCODED
app/modules/hr/models.py:320-321,357           pan_enc/pan_last3 only tax id; gratuity_bonus               -> HARDCODED
app/modules/hr/schemas.py:217-226              employee PAN format whatever the country                    -> HARDCODED
app/modules/time_leave/constants.py:94-98      holiday import country "IN", state "Gujarat" defaults       -> HARDCODED (defaults)
alembic/versions/615c8f1fd828_...:90,94        server_default "IN" (backfill)                              -> HARDCODED (backfill, fine)
```

## Seeds

```
app/db/seed/statutory_rates.py:137,141         country="IN" epf/esi rows                                    -> LOOKED UP (data)
app/db/seed/pt_slabs.py:76-84                  country="IN", Gujarat                                         -> LOOKED UP (data)
app/db/seed/tax_slabs.py:59-70,153,161         country="IN"; surcharge_rules keys are India's shape         -> LOOKED UP (data)
app/core/official_sources.py:14-34             allow-list has dubai.ae, not mohre.gov.ae / gpssa.gov.ae      -> HARDCODED (data)
```

## Payslip, letters, templates

```
app/modules/payroll/service.py:3488-3512       payslip PDF always has a PAN row                            -> HARDCODED
app/modules/payroll/service.py:3514            "Work Location: Ahmedabad" literal on every payslip (bug)  -> HARDCODED
app/modules/payroll/service.py:3522-3591       ₹ amounts; lakh/crore "Indian Rupee ... Only"               -> HARDCODED
app/modules/payroll/service.py:4648-4692       worksheet PDF ₹, 16(ia), 87A, "Cess (4%)", TDS              -> HARDCODED
app/modules/payroll/pdf_export.py:61-913       ₹ font, _fmt_inr, "₹" stripping, FY/PAN/regime/TDS labels   -> HARDCODED
app/core/template_catalogue.py:54,95-200       Bengaluru sample, "INR 50000.00", Indian-format letters     -> HARDCODED
app/core/email_templates.py:277                payslip_email(currency="INR") default; caller passes company -> LOOKED UP (default)
app/core/permission_catalogue.py:329           label "PF, ESI, professional tax and tax regime"            -> HARDCODED (label)
```

## Exports and bank files

```
app/modules/payroll/payment_files.py:26,60     PaymentLine.ifsc; one neutral csv format, no NEFT/WPS       -> HARDCODED (field)
app/modules/payroll/service.py:3864-3884       payment file currency = company.currency; ifsc field        -> LOOKED UP / HARDCODED
app/modules/payroll/service.py:4748-4761       annual earnings April-March                                 -> HARDCODED
app/modules/payroll/service.py:4828-4835       deductions bucketed by "EPF"/"ESI" but engine emits EPF_EE (bug) -> HARDCODED
app/modules/payroll/service.py:4955-4956       XLSX values written as "₹{v}"                               -> HARDCODED
```

## Settings and locale

```
app/core/settings_catalogue.py:86,96           timezone Asia/Kolkata, date DD/MM/YYYY, not from country   -> HARDCODED
app/core/locale.py:25                          DEFAULT_DATE_FORMAT; formatter reads company setting         -> LOOKED UP (Indian default)
app/core/config.py:116-117                     DEFAULT_COUNTRY / DEFAULT_CURRENCY, unused                   -> HARDCODED (dead)
app/core/regions.py:183-195                    PAYROLL_READY_COUNTRIES {"IN"}; AE schemes listed, unused    -> HARDCODED (by design)
app/modules/identity/service.py:982-1000       register_company never sets currency: every company INR (bug) -> HARDCODED
app/modules/identity/service.py:1449-1457      workspace stores chosen currency; timezone dropped (bug)    -> LOOKED UP / HARDCODED
```

## Frontend

```
frontend/src/modules/payroll/components/PayslipDocument.tsx:15-245   lakh/crore words, ₹ en-IN              -> HARDCODED
frontend/src/modules/payroll/components/TaxWorksheetModal.tsx        formatINR, PAN, 206AA, 16(ia), 87A, cess -> HARDCODED
frontend/src/modules/payroll/printUtils.ts                           ₹ en-IN                               -> HARDCODED
frontend/src/modules/payroll/api.ts:85-958                           stale PF/ESI types, Gujarat, IN/2026-2027, ifsc -> HARDCODED
frontend/src/modules/payroll/pages/PayrollSetupPage.tsx              no AE in structure countries; ₹; PF/ESI/PT/regime
                                                                     sections; "Auto-Populate" India/Gujarat -> HARDCODED
frontend/src/modules/payroll/pages/MyPayslipPage.tsx                 lakh words, FY options, PAN, IFSC, "(INR)",
                                                                     "Ahmedabad, India" fallback            -> HARDCODED
frontend/src/modules/payroll/pages/PayrollRunPage.tsx                IFSC, ₹, "TDS SHEET", NEFT/RTGS, Indian banks -> HARDCODED
frontend/src/modules/payroll/pages/PayrollInputsPage.tsx             PF/ESI/PT/regime override UI           -> HARDCODED
frontend/src/modules/payroll/pages/ReimbursementsPage.tsx, RaisesPage.tsx  ₹ en-IN                         -> HARDCODED
frontend/src/shared/utils/date.ts:2-46                               always DD/MM/YYYY, ignores setting     -> HARDCODED
frontend/src/modules/platform/pages/PlatformPayrollPage.tsx, PlatformStatutoryPage.tsx  ₹, epf/esi, Gujarat, IN -> HARDCODED
frontend/src/modules/identity/pages/CreateWorkspacePage.tsx          IN/INR/Kolkata defaults; timezone dropped -> HARDCODED
frontend/src/modules/identity/schemas.ts:14-46, RegisterCompanyPage  country not asked; company PAN required -> HARDCODED
frontend/src/modules/hr/pages/EmployeeProfilePage.tsx                "PF 12%", "₹21,000", "Gujarat, India",
                                                                     PAN, IFSC, gratuity ₹, TDS, Form 16    -> HARDCODED
frontend/src/modules/time_leave/pages/HolidaysPage.tsx:38,66         company country, fallback IN           -> LOOKED UP
frontend/src/modules/settings/pages/LocationFormPage.tsx:20          location country default IN            -> HARDCODED (default)
```

## What an AE company hits today

`create_run` refuses it (409, country named). Were AE simply made ready, the run would stop at
the first Indian switch that is on (PF → no AE EPF row → 409), the config would be created with
PF/ESI/PT/TDS on, bank details would be refused (IFSC, 9-18 digits, payroll-ready gate), the
payslip would show ₹, PAN and Ahmedabad, and F&F for any AE leaver with a salary already returns
409 today (PF defaults on, no AE EPF row).

Why AE stays the right second country: no income tax (so the TDS, regime and FY seams are proven
by being switched off cleanly), one statutory scheme that applies to nationals only (GPSSA), an
end-of-service gratuity with a fixed formula, IBAN bank details, AED currency.
