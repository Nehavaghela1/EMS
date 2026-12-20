# PACKAGE 23 — THE REMAINING SETTINGS BOXES

Read this whole file before you touch anything.

**Spec:** `SETTINGS_SPEC.md` Part J (**S59–S74**), with the engine
rules from Part B (**S1–S18**) and the choice rules **S65–S69**.

**Branch: `feat/settings-23-remainder`**

This is the last package in the plan. Packages 12 to 22 each filled
their own settings box as they built their module. This one fills the
nine boxes that no module package owned, and then the grid is
complete.

---

## BEFORE YOU START

Read `PACKAGE_LOG.md` from package 11 onward and list, in your first
reply, **which boxes are already filled and how many settings each
has**. Do not trust this file's assumptions about what is left — read
the catalogue.

```
grep -c "SettingSpec(" app/core/settings_catalogue.py
```

Then group by `box` and report the counts. A box this prompt names
that someone already filled is not your work; say so and move on.

**Shared components you must reuse, not rebuild:**

| Component | From | Use it for |
|---|---|---|
| The settings engine | 11 | every setting here. No new storage mechanism |
| The override engine | 11 | anything that varies by person, group, department, location or employment type |
| `OverrideField.tsx` | 8 | every overridable row |
| The settings grid and surfaces | 18 | the boxes appear there as they fill |
| `ImportWizard.tsx` | 8 | any bulk upload |
| `SavedViews` | 1–3, 20 | any list inside a settings page |

**You are adding settings, not inventing storage.** If a value cannot
be expressed through the package 11 registry, write it in
`BLOCKERS.md` with the specific case rather than adding a table.

---

## THE NINE BOXES

For each: its pages, what already exists, and what to add. Follow
**S62** — a page carries at least four settings or one real table, or
it merges into its neighbour. If a page here ends up with two
settings, merge it and say so in `PACKAGE_LOG.md`.

---

### Box 1 — Organization

Pages: **Company profile · Locale and formats · Locations ·
Departments · Designations, grades and employment types · Legal
entities · Org chart**

Exists: `locale.timezone`, `locale.date_format`, `locale.name_display`,
`hr.department_code_required`, `hr.department_max_depth`,
`hr.department_headcount_limit`, `hr.department_head_sees_department`.

Add: number format and thousands separator, currency display and
symbol position, **week start day**, fiscal year start month, address
format by country, measurement units, **multiple legal entities under
one company**, each with its own statutory registration and its own
payroll, org chart depth and what each node shows, whether vacant
positions appear.

**Nothing hardcoded to one country.** Address format and statutory
registration both carry a country condition.

---

### Box 2 — People

Pages: **Employee codes · Employee fields · Profile self-service ·
Profile change approvals · Privacy · Groups**

Exists: the three `hr.employee_code_*`, the six `profile.*`, the four
`privacy.*`, `hr.profile_fields_needing_approval`.

Add: **code series per location or legal entity** (use the override
engine, not a new column), which fields are mandatory at employee
creation, duplicate detection rules and what happens on a match,
photo size and format limits, directory visibility per field, group
auto-membership rules, whether an employee may see their own audit
trail.

---

### Box 10 — Payroll

Pages: **Pay basis and raises · Pay day and cut-off · Run checks ·
Structures and statutory · Overtime · Rounding and limits**

The most populated box already: all eleven `payroll.gate_*`, plus
`payroll.working_days_basis`, `payroll.raise_round_to`,
`payroll.pay_day_rule`, `payroll.pay_day_of_month`,
`payroll.attendance_cutoff_day`, `payroll.lop_correction_months`.

Add: arrears handling, **minimum net pay floor** — it is a column
today, surface it as a setting — **unlock window and unlock approval**
(package 8 added the columns; expose them here so a company can set
them without a developer), rounding at each step of the calculation,
advance and loan policy, salary revision effective-date rules,
**the bonus and recovery plan settings from package 8** (default
remainder action, instalment limits).

**S13 applies with force in this box.** Every one of these touches
money. A change shows a confirmation naming what changes and from
when, and **never applies to a finalized payroll period**. Enforce
that in the service, not the screen.

---

### Box 14 — Assets

Pages: **Categories · Allocation · Condition and recovery**

Exists: nothing in the catalogue; package 6 built the module.

Add: the category list and custom fields per category, who may
allocate, whether the employee must acknowledge, condition grades,
**the damage recovery rule and how it reaches payroll** — this is the
deduction recovery from package 8, so link them rather than inventing
a second path — return deadline on exit and what happens when it
passes.

---

### Box 16 — Notifications

Pages: **Events and channels · Digests · Quiet hours · Reminders**

Exists: nothing in the catalogue; `platform.notifications_config` has
a page and `app/core/notification_events.py` has the event list.

Add: per event, **which channels** (in-app, email, push) and **who
receives it**; digest frequency and what a digest contains; **quiet
hours in each person's own timezone**, not the company's; reminder
cadence per request type; and the browser-permission behaviour Neha
asked for — **ask once, and only remind when the app is not open.**
Never ask again after a refusal.

Read the existing event registry first. Every event in it gets a row;
an event with no row is an event nobody can configure.

---

### Box 17 — Documents and templates

Pages: **Letter templates · Message templates · Numbering ·
Retention**

Exists: nothing in the catalogue; `platform.templates` has a page,
and `app/core/email_templates.py` and `app/core/letter_pdf.py` hold
machinery.

Add: document numbering series per type, reset frequency (never,
yearly, monthly) and the format, who may edit a template, whether a
template needs approval before it goes live, the placeholder library,
retention per document type, e-signature on or off.

Package 19 rebuilt the payslip and letter template screen. **Reuse
its components.** A second template editor is a defect.

---

### Box 18 — Chat and engagement

Pages: **Chat · Groups and channels · Announcements · Appearance**

Exists: `chat.retention_days`, `chat.attachment_max_mb`.

Add: who may create a group, whether external participants are
allowed, message edit and delete windows, announcement audiences,
pinned message limit, **chat themes and backgrounds** (Neha asked for
this directly — a chosen set, not arbitrary uploads), the emoji set,
whether read receipts are on.

---

### Box 19 — Security and access

Pages: **Sign-in policy · Two-step verification · Roles and
permissions · Sessions · Audit log**

Exists: `security.mfa_policy`.

Add: password minimum length and complexity, password expiry, failed
attempt lockout and its duration, **session timeout and concurrent
session limit**, IP allowlist, SSO configuration, whether a company
may define its own roles, whether a permission change needs a second
approver, audit log retention.

**The care this box needs:** a setting here can lock a company out of
its own account. A change that raises a security requirement shows
what it will do and **cannot be applied in a way that locks out the
last remaining owner**. Test that case specifically.

---

### Box 20 — Data

Pages: **Import and export · Field mapping · Retention and masking**

Exists: nothing in the catalogue; `platform.import_export` has a page
and `app/core/import_catalogue.py`, `app/core/masking.py` and
`app/core/csv_safety.py` hold the machinery.

Add: which fields are importable, duplicate strategy on import (skip,
update, fail), saved field mappings, export format, **whether exports
are audited and who may export**, data retention per record type,
**masking rules for bank, PAN and Aadhaar in exports and on screens.**

**The masking settings do not create a way around masking.** A
company can choose to mask *more*, never less than the product's floor.
Enforce the floor in the service. There is a test.

---

## PART B — FINISHING THE GRID

Once the nine boxes are filled:

**S72 is satisfied for the first time** — all 21 boxes have content,
so all 21 appear for someone with the permissions to see them.

Check the whole grid against **S62**: walk every box, every page, and
report in `PACKAGE_LOG.md` any page still below four settings. Merge
them or say why they stand.

Run the **S6 / S73 audit** across all 21 boxes and record the final
table: per box, how many settings exist, how many this package added,
and which candidates were rejected with the reason.

That table is the answer to "how configurable is this product", and
it is the last artefact of the build.

---

## RULES THAT APPLY TO EVERY LINE

- `company_id` from the verified JWT only
- money is `Decimal` with explicit `ROUND_HALF_UP`, never float
- services raise `AppError` subclasses, never `HTTPException`
- services own the commit; repositories never commit
- another tenant's resource returns **404, not 403**
- never log or return a secret
- **nothing hardcoded to one country**
- **Rule 13** — the effective value and its provenance are resolved by
  the backend, never in the browser
- **Rule 14** — a control either does the thing or it is not rendered
- permission-driven rendering per A1 of `UI_REBUILD_SPEC.md`
- design-system primitives only, no inline styles
- no heredocs, no `python -c`

---

## MUTATION TESTING

Most of this package is declarative, so test the few places with real
logic:

- **the masking floor** — a company cannot configure below it. A
  surviving mutant here is a defect, not a judgement call
- **the last-owner lockout guard** in box 19 — also a defect
- the payroll settings' finalized-period guard (S13)
- the numbering series reset logic in box 17
- quiet hours resolved in each person's own timezone

For every surviving mutant: kill it with a test, or say why it does
not matter. Report killed / survived / what you did.

---

## WHAT DONE LOOKS LIKE

1. Your first reply listed the boxes already filled, read from the
   catalogue rather than assumed.
2. All nine boxes have their settings, each following **S65–S69**:
   full realistic range of choices, a custom value where sensible, the
   consequence of each choice named in plain words, three-way where it
   is genuinely three-way.
3. Every new setting is declared in the package 11 registry. **No new
   storage mechanism, no bespoke columns** — or the exception is in
   `BLOCKERS.md` with its case.
4. Settings that vary by person, group, department, location or
   employment type are **overridable**, not duplicated.
5. **A company cannot configure masking below the product's floor** —
   there is a test.
6. **A security change cannot lock out the last remaining owner** —
   there is a test.
7. A payroll setting change shows its confirmation and **cannot reach
   a finalized period** — there is a test.
8. Quiet hours resolve in each person's own timezone, not the
   company's.
9. Every event in the notification registry has a configurable row.
10. **All 21 boxes appear on the grid**, and no page sits below four
    settings without a recorded reason.
11. The final audit table is in `PACKAGE_LOG.md`: per box, settings
    before, settings added, candidates rejected and why.
12. Isolation tests: another tenant's setting value, override and
    audit entry each return **404**.
13. The seven self-checks in `CC_OVERNIGHT_2.md` pass.

---

## S1 to S10 — THE STANDING RULES

Read S1 to S10 from `CC_PROMPT_09_PAYROLL_HOME.md` and follow them,
with these substitutions:

- **branch:** `feat/settings-23-remainder`
- **previous package:** 22, `feat/time-22-views`. Merged → cut from
  `origin/main`. Not merged → cut from package 22's branch and say so
- **next package:** **none. This is the last one.** When it is merged,
  put the line `ALL PACKAGES DONE` in `CONTINUE.md` and say so in
  `PACKAGE_LOG.md`
- **commits:** three or four — organization and people, payroll and
  assets, notifications and documents and chat, security and data

**Rule 0 in `CONTINUE.md` still applies:** package 22 must be green
and merged before this one starts.

**S3a especially**, on resuming after your usage limit renews.

---

## ONE WARNING

The risk in this package is **volume without judgement**.

Nine boxes and a few hundred settings is a lot of typing, and typing
is the easy part. The temptation is to add every switch anyone could
imagine, so the audit table looks impressive.

**S7 exists against exactly that.** A setting earns its place when a
company could reasonably want it different — not because it was easy
to add. A product with four hundred settings nobody understands is
less configurable than one with two hundred that are named clearly,
grouped sensibly, and each say what they do.

Reject the ones that do not earn their place, and **write down why**.
The rejected list with reasons is worth as much as the added list —
it is what stops the next person adding them back.

When this merges, the build is finished. Make the last package the one
you would want to inherit.
