# Latest: Settings fixes and WP37 shift rotation (PR #148)

Date: 14 Dec 2026. This file is not committed.

## Where things stand now

| PR | Contains | CI | Merge order |
|---|---|---|---|
| #145 | WP32 | merged | done |
| #146 `wp/33-country-neutral-engine` → main | WP33, plus the constraint fix `a8b6487` | green | 1st |
| #147 `wp/34-35-country-surfaces` → #146 | WP34, WP35 (migration `c3e8a1f5d7b2`) | green | 2nd |
| #148 `wp/37-settings-ui` → #147 | Settings fixes `a1aa26f`, WP37 `2f97bd7` (migration `d4f9b2c6e8a1`) | green (run 49240027824 on `2f97bd7`) | 3rd |

- **Main CI is red until #146 is merged.** #145 was merged without the constraint fix `a8b6487`, so `alembic check` on main fails. #146 carries that fix.
- **After merging #148,** run `alembic upgrade head` on your dev database to apply the new migration `d4f9b2c6e8a1`.

## Settings and super admin fixes (`a1aa26f`)
- **Super admin page:** it no longer calls `/dashboard`, so the "no access" toast is gone. A test guards this.
- **Settings tabs:** Departments, Shifts, Holidays and Structures now open inside Settings at `/settings/...`.
- **Exit clearance checklist:** each team has its own example, plus a line saying what the items are for.

## WP37: shift rotation, roster and shift pay (`2f97bd7`)
- **Rotations:** a repeating pattern of shifts and days off. You assign it to a person, a department or a group.
- **Roster grid:** click a day to change it for one person.
- **Which shift applies, in priority order:** one-day change, then a directly assigned shift, then a rotation on the person, then on a group, then on the department.
  - Attendance late marks, auto checkout and the work calendar all use this order.
  - A rotation's day off counts as a weekly off.
- **Payroll:** shifts have a "shift allowance per day". Payroll work-out adds a "Shift pay" line for each day worked on a shift (half day = 0.5). HR can change or dismiss it.
- **Proof:**
  - **WP37 tests:** 7 backend tests, each proved by a deliberate break: off-by-one pattern day, one-day change ignored, allowance not paid, roster limit removed.
  - **Frontend:** 4 new tests.
  - **Full backend suite:** 3110 passed, 1 skipped. The 4 route-policy failures it found were fixed; `tests/security` passes 34/34.
  - **Vitest:** 426 passed.
  - **Other gates:** `ruff`, `mypy` and the no-hardcoding gate pass, with the gate counts unchanged.

## WP38: Holidays configuration (PR #149, `16530bc`, stacked on #148)
- Migration `e5a7c3d9f1b4`: run `alembic upgrade head` after merging.
- **Holidays per location:** a holiday can apply to one location, one department, or both.
- **Optional holidays can now be taken:** an employee, or HR for them, takes one. It then counts as a day off for that person in leave days, attendance, regularization, payroll working days and the calendar.
  - The limit is a company setting (default 2 a year): Settings → Leave → Optional holidays.
  - They can cancel until the day.
- **Edit and copy:** holidays can be edited and have a description. A whole year can be copied to the next.
- **HR view:** HR sees who took which optional holiday.
- **Holidays page rewritten:** the fixed 2026 year, "Corporate HQ (Gujarat)", the fake "15 Days" filter and the IN/Gujarat defaults are gone.
- **Proof:**
  - 8 rule tests and 2 isolation tests, with 6 deliberate breaks, each caught.
  - Full backend suite: 3127 passed, 1 skipped.
  - Vitest: 426 passed. Lint, build, `ruff` and `mypy` pass.
  - No-hardcoding counts went down: frontend country codes 45→42, state names 54→50.
- CI: run 49249498634 green.
- Merge order is now #146 → #147 → #148 → #149.

## Next (not built yet)
- **More settings for Departments and Structures:** as you asked, each will be its own package.
- **Shift pay on payslips:** it currently shows as one automatic line per employee. A per-shift breakdown on the payslip is not built.

---

# Report: work prompts 32–36 (country-neutral payroll)

Date: 14 Dec 2026. This file is not committed. The earlier report for prompts 24–31 (PRs #143 and #144, both merged) is at the bottom.

## Where things stand

| PR | Contains | CI | Merge order |
|---|---|---|---|
| #145 `wp/32-nationality-gpssa` → main | WP32 (`b6e2ca3`, `b4d01de`), main CI fix `c29955f`, constraint fix `a8b6487` | **green** | 1st |
| #146 `wp/33-country-neutral-engine` → #145's branch | WP33 (`778c6b9`, `93a3c08`), in its own PR so it can be reverted alone | **green** | 2nd |
| #147 `wp/34-35-country-surfaces` → #146's branch | WP34 (`4edede4`, `21aae15`) and WP35 (`12b216c`, `56827f2`) | running (run 49228983644) | 3rd |

WP36 is a check, not a build. Its table is below.

Nothing has been merged or pushed to main.

How to merge: merge #145 into main. Then on #146, click "Edit" and change the base to `main` if GitHub hasn't done it automatically, and merge it. Then do the same for #147. If you squash-merge, a later PR may show a conflict; tell me and I'll rebase it.

**Full backend suite, run once on the final head (`56827f2`):** `3101 passed, 1 skipped, 5468 warnings in 1067.81s (0:17:47)`. The one skip is `tests/integration/test_celery_tasks.py:67`, which runs only with real Celery in CI.

**Your dev database:** WP35 added no migration. The head is still `c3e8a1f5d7b2`, the one you already ran, so there is nothing more to run.

## Main CI was red after #143 and #144 merged: cause and fix

- `test_5_1 T6` expected the audit actions `[SAVED, RESET]` and got `[RESET, SAVED]`.
- Both rows get the database's `now()`, which is the start time of the transaction. Inside one test transaction the two timestamps are equal, so sorting by them gives no fixed order.
- The fix was in the test, not the app. `test_4_1` already compared these rows without depending on order, so I did the same in `5.1`, `3.1` and `4.3`.
- Second CI failure, on #145: the WP32 migration added a database constraint that the model didn't declare, and `alembic check` caught it. The model now declares it.

## WP32: nationality and GPSSA (#145)

- **Nationality** is a two-letter country code, optional, from the full ISO list of 249 countries.
  - It is readable only at `GET /employees/{id}/nationality`, by the employee themself or by HR or a manager who can already see that employee. Anyone else gets the same 404.
  - Only HR can set it. The audit row records only `{"changed": true}`.
  - It is added to the import template.
- **GPSSA** (the UAE pension) reads its rates from the `statutory_rates` table.
  - Seed row: employee 11%, employer 12.5%, ceiling AED 50,000 a month, from 31 Oct 2023.
  - **Not independently verified.** It is on the UAE accountant's list next to the gratuity figures.
  - Not modelled: the lower rates for people insured before Oct 2023, the AED 1,000 minimum, and the 2.5% government share.
- **Who is covered** is a property of the country pack: GPSSA applies when the employee's nationality equals the company's country. There is no `if country ==` anywhere in the payroll code.
- **If an employee has no nationality and GPSSA is on,** the whole run is refused with a 422 that lists every affected employee code. It never guesses "not a national", and HR can fix every gap in one pass.
- **GPSSA starts switched off.** Turning it on by default would block every existing UAE company's next run until nationalities were filled in.
- **Business question:** GCC nationals working in the UAE are covered by their home country's scheme. This is not built; the gap is commented in the code.
- **Proof:** 10 rule tests, 11 backend breaks and 3 frontend breaks, each caught. No hardcoding count went up.

## WP33: payroll engine (#146)

These now come from the country pack instead of being written for India:
- fiscal year;
- list of schemes;
- default switches;
- CTC convention;
- basic-pay fallback.

The professional-tax leaver rule now lives in the PT slab rows. Every existing row is backfilled with `days_worked`, so today's behaviour is kept exactly.

**India unchanged to the paisa.** Figures were captured from the old code and pinned line by line, for 5 engine scenarios and the end-to-end run (gross 47000.00, deductions 3200.00, net 43800.00). They are identical after the change.

**UAE settings, all marked unverified:**
- CTC has no employer share (GPSSA and gratuity are paid on top of it).
- No basic fallback: a structure without BASIC is refused with a 409 rather than guessed.
- No tax year.
- All switches start off.

**Proof:**
- 17 tests, including a test-only fictional country with an invented scheme. That shows a third country needs no engine change.
- 8 breaks, each caught.
- Mutation testing (mutmut): I stopped it at 72 minutes against a 30-minute cap. 483 killed, 156 survived, 157 not reached. Most survivors are message text, or code WP33 didn't touch.
- **Real test gaps** (both existed before WP33):
  - the PT slab upper boundary, `<=` vs `<`;
  - the alternative BASIC codes (`BASIC_PAY`, `BASIC_SALARY`).
- Details are in the comments on #146.

## WP34: money, dates and IDs follow the country (#147)

- **Money:**
  - The server has one money formatter. The symbol and the words come from the pack: Lakh/Crore for India, Million for the UAE.
  - Payslips carry their currency and the net pay in words.
  - Screens use one `useMoney` helper. No `₹` or `en-IN` is left in any screen, and a test scans for them.
- **New companies:** currency, timezone and date format come from the company's country. Existing companies are not changed. The workspace timezone is no longer dropped.
- **Tax ID:**
  - The `pan_enc` column is renamed to `tax_id_enc`. It was renamed only, never re-encrypted.
  - A value encrypted before the migration was decrypted intact afterwards.
  - PAN, GSTIN and TRN formats come from the pack.
- **Bank details:**
  - The company payout account and the payment file use a neutral branch code, or an IBAN for the UAE.
  - **The UAE WPS salary file is not built.** It needs its own prompt.
- **Screens:** fake sample data that looked real (IFSC, Aadhaar, date of birth, address) is removed.

## WP35: reporting bugs (#147)

- **Annual earnings report: real numbers were wrong.**
  - The report looked for the codes `EPF`/`ESI`, but payslips use `EPF_EE`/`ESI_EE`.
  - Before the fix, the Statutory Deductions section showed `PT 200.00`. After, it shows `EPF_EE 3000.00, PT 200.00`.
  - The money was not lost; it sat under "Other Deductions". But **every annual earnings report produced so far understated Statutory Deductions.** If anyone filed with one, it should be regenerated.
- **Tax worksheet:** a company without a statutory config used to get India's tax slabs. It now uses its own country's slabs, or refuses.
- **Rate scheme names** are now checked for every country, not only India.
- **Employee export:** it now uses the importer's column names, so export → edit → import works. Only the changed cells are updated.
- **Template examples** now use the company's real date format and currency.
- **Clean-up:** dead `DEFAULT_COUNTRY`/`DEFAULT_CURRENCY` deleted; dead India/Gujarat holiday defaults removed.

## WP36: no-hardcoding gate

Each column is the count measured after that WP; nothing went up:

| Check | main | 32 | 33 | 35 |
|---|---|---|---|---|
| ₹ in app | 24 | 24 | 24 | 5 |
| ₹ in frontend | 134 | 134 | 134 | 24 |
| en-IN in frontend | 83 | 83 | 83 | 4 |
| lakh/crore | 15 | 15 | 15 | 10 |
| "IN" in app logic | 26 | 26 | 25 | 18 |
| "INR" in app logic | 5 | 5 | 5 | 2 |
| 'IN' in frontend | 46 | 46 | 46 | 45 |
| ifsc in app | 29 | 29 | 29 | 26 |
| PAN/GSTIN/Aadhaar/UAN | 47 | 47 | 47 | 40 |
| Indian scheme strings | 15 | 15 | 8 | 7 |
| state/city names | 60 | 60 | 60 | 54 |
| (without the Kolkata exclusion) | 62 | 62 | 62 | 55 |
| April fiscal-year | 20 | 20 | 11 | 10 |
| MUTATION | 0 | 0 | 0 | 0 |

## Still open

**For the accountant:**
- GPSSA rates.
- Gratuity figures.
- UAE CTC and basic-pay settings.
- UAE TRN format.
- Whether states other than Gujarat prorate professional tax for leavers.

**Business question:**
- GCC nationals in the UAE: should their home-country pension scheme be built?

**Not built yet:**
- UAE WPS salary file.
- Country choice on the public registration screen (`/regions` needs a login).
- The super-admin statutory page's per-country preset list.
- The annual earnings report still assumes an April–March year.

**Test gaps:**
- PT slab boundary.
- Alternative BASIC codes.

**Kept on purpose:** the `hr.pan` permission key, `/pan/reveal` routes and `pan.reveal` audit action, for compatibility with existing audit rows.

---

# Earlier: prompts 24–31 (merged as #143 and #144)


Date: 14 Dec 2026. This file is not committed.

## Where things stand

| PR | Contains | CI | Merge order |
|---|---|---|---|
| #143 `wp/26-performance-config` → main | WP24 `fb8724a`, WP25 `5f672b9`, WP26 `2811269`, CI #646 fix `4e5363e` | **pass** (run 49188910377) | 1st |
| #144 `wp/27-second-country` → main | WP27 `54860e0` (stacked on #143) | **pass** (run 49191377408) | 2nd |

Why #143 carries 24 and 25: #141 was merged into `phase/10.3-settings-nav` and #142 into `wp/24-people-lists`, but #140 had already gone to main. As a result, WP24 and WP25 never reached main. #143 brings them in.
Nothing was merged and nothing was pushed to main.

**Full backend suite, run once after 26 and 27 were committed** (`TZ=UTC venv/bin/pytest -q -rs`), verbatim:

```
3051 passed, 1 skipped, 5413 warnings in 1011.55s (0:16:51)
```
The one skip is `tests/integration/test_celery_tasks.py:67` ("CELERY_TASK_ALWAYS_EAGER=true would hide the exact bug this test checks for"). CI runs this test.

Other gates on the WP27 head:
- ruff check and ruff format --check are clean.
- `mypy app` reports no issues.
- `alembic heads` shows one head, `f7a2b5c9d1e3`.
- Frontend: lint passes (exit 0), build passes, and vitest shows **70 files passed, 2 skipped; 411 tests passed, 3 todo**.
- `grep -rn MUTATION app tests frontend/src` prints nothing.

## CI #646 (wp/25): what failed and the fix

There were 19 failures. The run was at 18:16–18:42 UTC, when it was already the next day in India (IST). The tests built "today" from `utcnow().date()`, but the app compares dates with the **company's** date (`locale.timezone`, default Asia/Kolkata). So "today" in the test was "yesterday" for the app.

- I reproduced it with a plugin that moves the default timezone across midnight: 21 failed.
- Fix: a new helper, `tests/date_helpers.py::default_company_today()`, replaced `utcnow().date()` in 9 test files (5.6, 6.4, 6.5, 6.7, 6.8, 7.5/7.7, module 6/7 gaps, final-gaps payroll-paid, and the shared `_emp` helper in 4.1).
- After the fix, the same plugin run leaves only 4 failures (7.1 P2/P3, 7.5 S1/S2). Those tests deliberately encode the +05:30 offset, so they are correct.
- I also found `test_final_gaps_p_payroll_paid.py` depended on test order: it failed 12/12 when run alone because no statutory rates were seeded. It now seeds its own.
- App code was not changed for this. The app was right; the tests were wrong.

## The 6 remaining `user?.role ===` checks

None were converted. Each one is about *who the user is*, not *what they may do*, so a permission key would be the wrong tool. Each now has a comment saying why it is left on role.

| File | Why it stays |
|---|---|
| `identity/pages/SettingsPage.tsx` (2) | Owner-only company identity actions (ownership is a role, not a grant) |
| `time_leave/components/TodayAttendanceCard.tsx` | Super admin has no employee record, so the card is hidden |
| `AttendancePage`, `ReimbursementsPage`, `AnnouncementsPage` | Already had written justifications (self-service views and super admin exclusion) |

## WP26: performance configuration

- Question bank: 15 default questions in 5 competencies, seeded per company on first use. HR can add, edit, reorder and deactivate questions.
- Versioning: editing a question creates a new version (`root_id`, `version`, `is_current`). Cycles keep pointing at the version they were built with, so answers never change meaning.
- Cycle settings (draft only):
  - rating scale and labels, which are frozen at activation;
  - self review on/off;
  - reviewers;
  - minimum service months;
  - section weightages, which must add to 100 at activation or you get a 422.
- Screen: Settings → Performance (`/settings/performance`).
- Tests: 10 rule tests (Q1–Q9) and 5 frontend tests. 5 backend breaks and 1 frontend break were each caught.

## WP27: second country (UAE)

**Step 1 list (the real output):** `docs/wp27_india_assumptions.md`. Every place India was assumed is marked LOOKED UP or HARDCODED. The main HARDCODED ones:
- statutory switches defaulted on for every country;
- IFSC required on bank accounts;
- `₹`, "Indian Rupee … Only" and Lakh/Crore words on the payslip PDF;
- a PAN row on every payslip;
- a literal "Ahmedabad" work location;
- company currency defaulted to INR.

**Step 2, the pack** (`app/core/payroll_packs.py`):
- Each payroll-ready country has one pack: currency, schemes offered, bank identifier, tax id label and amount words.
- `PAYROLL_READY_COUNTRIES` now comes from the packs, so it is {IN, AE}.
- An AE company is never offered PF, ESI, PT, LWF or TDS:
  - the switches are forced off when the config is created;
  - turning one on returns 422;
  - the existing AE companies are switched off by the migration;
  - the setup screen hides those sections and tabs and shows a note instead.
- End-of-service gratuity uses the `gratuity_rules` reference table: 21 days of basic per year for the first 5 years, 30 days after that, capped at 24 months' basic, and nothing under 1 year. It is added to full-and-final settlement.
  - **These rates are not independently verified.** The `source_note` says so, and they must be checked before they compute anyone's real pay.
- AE bank accounts take an IBAN (AE, 23 characters) and no IFSC.
- Payslip PDF: AED symbol, international words with "Fils", no PAN row, and the work location comes from the company's city.

**India unchanged to the paisa:** I ran the pre-WP27 code in a temporary worktree to capture India's figures, then pinned them in test C3: gross 47000.00, deductions 3200.00, net 43800.00, with lines EPF_EE 3000.00, PT 200.00 and EPF_ER 3000.00. C3 passes on the new code.

**Tests:** `tests/rules/test_27_second_country.py` has 9 tests covering:
- AE runs payroll end to end;
- AE is offered no Indian scheme;
- India is pinned;
- GB is refused, and the error names "United Kingdom";
- statutory lookups never cross a country;
- update refusals;
- the EOSB amount;
- the F&F gratuity line.

Six deliberate breaks were each caught: scheme mask, update refusal, rupee symbol, tier 2, cap and bank check. Two ready-country tests (5.2 C2 and 5.9 R10) were updated to {IN, AE} because WP27 requires that. The frontend has 2 new PayrollSetupPage tests, and the break I tried was caught.

A frontend bug fixed along the way: Payroll Setup → Save sent read-only fields, which the backend refuses with a 422 (`extra="forbid"`). It now sends only the editable fields the country offers.

## Known limits / still open

Business questions:
1. **GPSSA (UAE pension for UAE nationals):** not built. It needs an employee nationality field. Do you want nationality added to the employee profile?

Technical items, not yet done:
- The company payout account for AE still asks for an IFSC.
- The in-app payslip screen (`PayslipDocument.tsx`), bank forms and other `₹` formatting are not country-aware yet; only the PDF is.
- April fiscal year logic remains in the YTD and tax worksheet code. It has no effect on AE, which has no TDS.
- WP26 section weightages are checked and stored but not yet used in the final rating.
- WP25 custom fields are not shown on the performance profile screens.
- Already known: the tax worksheet falls back to IN slabs when there is no config row; an annual-earnings EPF/ESI bucketing issue; the workspace timezone is dropped.

## Update

Both PRs were merged (main head `0116989`). No CI run had started for main, so I triggered one: run 49206921222.

## Next

After this I check for new `work_prompt_*.md` files every 10 minutes. The newest now is 31, and it is covered by this report.
