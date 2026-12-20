# ROADMAP — packages 8 to 13

Written 19 December 2026. **This file exists so nothing is lost
between conversations.** Every package below is fully specified
somewhere; this says where, and what each one must reuse rather than
rebuild.

If Claude is not here and Neha needs to carry on, this file plus the
four spec files is enough to write any prompt from scratch.

---

## THE SOURCE DOCUMENTS

| File | What it holds |
|---|---|
| `PAYRUN_SPEC.md` | The six-step run, P1–P54 |
| `PAYROLL_SPEC.md` | The whole payroll module, L1–L56 — the override contract, HR ergonomics, the dashboard, the employee's view |
| `PERFORMANCE_SPEC.md` | Batches 1–5. Batch 5 (sections 38–49) is the cycle |
| `PROJECTS_SPEC.md` | N1–N54, including timesheets in Part H |
| `DECISIONS.md` | D1–D13 — every question that used to be open |
| `UI_REBUILD_SPEC.md` | The 129 UI items and the nine cross-cutting rules |
| `SETTINGS_SPEC.md` | S1–S84 — configurability, the 21 boxes, navigation, support, payslip templates |
| `ONBOARDING_VIEWS_SPEC.md` | O1–O48 — onboarding and invites, list views, shift view modes, HR attendance report |

**Order of authority when two disagree:** `DECISIONS.md` wins, then the
module spec, then `UI_REBUILD_SPEC.md`.

---

## PACKAGE 8 — Six-step pay run `WRITTEN`

**Prompt:** `CC_PROMPT_08_PAYRUN.md`
**Branch:** `feat/payrun-08-six-steps`
**Spec:** `PAYRUN_SPEC.md` P1–P48, `PAYROLL_SPEC.md` L5–L20, L48–L56

Builds three shared components first — **`OverrideField`**,
**`ImportWizard`**, **`StepGate`** — then five new tables, the unlock
policy, net-salary-review and compare, and the six-step wizard with the
gate.

---

## PACKAGE 9 — Payroll outcome and dashboard

**Branch:** `feat/payroll-09-outcome`
**Spec:** `PAYRUN_SPEC.md` P49–P54, `PAYROLL_SPEC.md` L21–L44

**Scope:**

- Payroll Outcome section — Employee Payables, tax block, one block per
  statutory contribution (country-driven)
- **Manage Payments** — pay all at once versus batches, Create Payment
  Batch with the company bank account auto-filling bank name and code,
  the batch list with `NOT PAID` / `PAID`, **Mark as Paid**, Payment
  Instructions and Employees tabs, bank-wise and consolidated download
  as Excel and PDF
- **Manage Payslips** — release, hold back, send by email, with SMS and
  WhatsApp as **channels that appear only when a provider is
  configured** (D2). Filters by business unit, department, location.
  Columns include Payslip Released and Email Sent
- **Pay Register** download, carrying any warning raised during the run
- **The payroll dashboard** — the six bands of L22, read-only, every
  figure clicking through
- **The employee's payroll** — L35–L44, including **"My pay,
  explained"** (L37), which reuses the compare endpoint package 8 built

**Must reuse:** `ImportWizard`, `SavedViews`, the compare endpoint,
`PeopleCountLink`.

---

## PACKAGE 10 — Performance cycle and the three forms

**Branch:** `feat/performance-10-cycle`
**Spec:** `PERFORMANCE_SPEC.md` sections 38–47, plus 19–20

**Scope:**

- **The cycle wizard** — ten steps, two conditional (section 38). From
  scratch or from a template.
- Basic details with a **past-dated cycle period** (section 39)
- **Applicability** built from criteria including any custom date field
  on the employee form, with **mandatory salary currency** when hike is
  on (section 40)
- Steps 3–9 pre-filled from the template, **editable for this cycle
  only without changing the template** (section 41)
- The hike step with a default percentage and an **auto-computed salary
  budget** (section 41)
- **Period configuration** — eight nested ranges, all inside the
  process period, with the **hike push date as a scheduled job**
  (section 42)
- **The submit lock** — D6, not Zoho's version: freeze what corrupts
  comparability, leave the roster open via Manage User
- **Manage User**, then **Start cycle** (section 44)
- **The salary hike cycle** — separate and shorter (section 45)
- **The three forms** — self-appraisal, multi-rater, manager's review
  (section 22)

**Must reuse:** **`StepGate`** from package 8 — the cycle gate is the
same component as the pay run gate. **`OverrideField`** for
normalization. Do not build either again.

**Carries forward:** the hike push date writes a salary revision, which
then appears in the pay run by itself (L48). That is the handover into
payroll and it must actually work.

---

## PACKAGE 11 — Performance, the rest

**Branch:** `feat/performance-11-methods`
**Spec:** `PERFORMANCE_SPEC.md` sections 27–35, 46–47, D9

**Scope, in this order:**

1. **Continuous review** (D9 — Neha confirmed "sooner"). Recurring
   period, self-review against current goals and KRAs, reviewer
   response, optional publishing, its own extension requests. Reuses
   the forms from package 10.
2. The **per-employee admin page** (section 27) — every KRA, goal,
   competency, skill, feedback and summary for one person, with assign
   controls
3. The employee's **My data** (section 28)
4. The **conditional Appraisal tab** with its four conditions
   (section 29) — absent, not disabled
5. **Skill set** end to end (section 30) — library, tagging by four
   criteria, levels 1–4, upgrade with document and reason, approvals,
   **potential auto-recalculating**, the skill matrix report, and
   "delete means downgrade"
6. **Feedback** (section 31) — three types, the reach setting that
   bounds even 360, anonymity, mandatory categories
7. **Summary** (section 32) with its question bank
8. **Review questions** (section 33) — library, then tagging per review
   type and per designation/department/role/location
9. **Review extension** (section 35)
10. **KRA and goal libraries** (sections 46, 47)

**Must reuse:** the library component — KRA, skill set and competency
are the same shape (a named list with a description and bulk import).
Build one, use three times. `ImportWizard` from package 8.

---

## PACKAGE 12 — Projects pass 1

**Branch:** `feat/projects-12-core`
**Spec:** `PROJECTS_SPEC.md` N1–N28, N35–N39, N52 pass 1

**Scope:**

- **The two missing hierarchy levels** — task lists and subtasks.
  `Task` has no parent today; adding one touches every task query
- Task start date and completion percentage
- Project creation — templates, blank, strict project, private/public,
  groups
- **Layouts** — drag fields in, name them, mark mandatory; **custom
  statuses** with colours and ordering
- **List view as a spreadsheet** (N28) — inline edit, Enter commits and
  moves down, add/move/right-click columns, right-click cells
- **Kanban** with drag between boards
- Task detail — reminders, recurring tasks, subtasks, comments, status
  timeline
- Project dashboard widgets
- **N54: the internal/external flags go in this package**, in the first
  migration, enforced in every query — even though no client can log in
  until package 14

**Note:** `Project` inherits `Base`, not `TenantBase`, though it has a
`company_id`. Check it has the RLS policy every tenant table needs
before building on it.

---

## PACKAGE 13 — Projects pass 2

**Branch:** `feat/projects-13-time`
**Spec:** `PROJECTS_SPEC.md` N40–N51, N45a–N45c

**Scope:**

- **The global timer** — and it needs **its own table**, not columns on
  `TimeEntry` (N45a). A half-finished `TimeEntry` would pollute every
  report and approval queue
- Timer behaviour: start, pause with a note, resume, stop writes the
  entry; **an unstopped timer stops itself at a configurable idle
  limit** and flags the entry
- **Weekly bulk entry** — a week-by-task grid
- Grid and calendar views, group by user or date
- **Resource utilization** — bar and heat map, green optimal, red
  over-allocated, **drag a task to rebalance**
- **Plan versus actual**
- **The issues module** — tasks with a configurable vocabulary
  (severity for priority, reporter for owner), not a second
  implementation
- Forums

**Already ahead of the source:** EMS's `TimeEntry` has overtime with a
multiplier and a computed amount, and approval with rejection reasons.
The webinar has neither. **Keep both.**

**Carries forward:** overtime recorded here is the same overtime that
appears in step 3 of the pay run (L48).

---

## PACKAGE 14 — Projects pass 3, client portal

**Branch:** `feat/projects-14-clients`
**Spec:** `PROJECTS_SPEC.md` N5–N7, D10

Neha confirmed 19 December that client access is a real selling point,
so this comes **before Gantt**.

- Client user accounts with their own profile
- Portal-level, project-level and module-level permissions
- A client sees only their own projects, only **external** milestones
  and forum posts, and no internal figure
- **The hard rule:** every project query filters on member type **at
  the database level**. A client of company A asking for an internal
  record gets **404, not 403**, with isolation tests to prove it
- Invoices from billable time — the document only, no accounts
  receivable (D12)

---

## PACKAGE 15 — Gantt

**Branch:** `feat/projects-15-gantt`
**Spec:** `PROJECTS_SPEC.md` N29–N33

Bars, **four dependency types**, lag time, baseline, slippage, end
variance, critical path, slack. The heaviest piece of work in the whole
plan and the one nobody is waiting on, which is why it is here.

---

## PACKAGE 16 — Workflow rules

**Branch:** `feat/projects-16-automation`
**Spec:** `PROJECTS_SPEC.md` N47, D13

Workflow rules only. **Blueprints are not being built** — D13 explains
why: everything a blueprint does can be expressed as a workflow rule
triggered on status change, and two overlapping automation engines is
Zoho's history, not a design.

---

## REORDERED 20 DEC — SETTINGS MOVES UP, AND SPREADS OUT

The first plan put all settings work at the end, as packages 17 to 20.
That was wrong, for an engineering reason rather than a scheduling one:
**if packages 11 to 16 are built before the settings they need exist,
they will hardcode those behaviours, and every one of them will have to
be opened again later to retrofit a setting.** Retrofit is more work
than doing it in place, and it is the kind of work that quietly skips
the hard cases.

So:

1. **The settings engine moves to package 11** — before any more
   module work.
2. **Every module package from then on fills its own settings box**
   as part of that package. A module package is not finished until the
   box `SETTINGS_SPEC.md` Part J names for it has its settings in the
   catalogue. This replaces the old "package 17 adds all the settings".
3. **Navigation, support and the template rebuild stay later**, as
   packages 17 to 19. They are screens, not foundations, and nothing
   depends on them.

---

## PACKAGE 11 — Settings engine `MOVED UP`

Branch `feat/settings-11-engine`. Spec: `SETTINGS_SPEC.md` Parts A, B
and J rules (S1–S18, S59–S69).

Not the 21 boxes' contents — the machinery that makes them possible:

- the override API over `company_setting_overrides`, which already
  stores per person, group, department, location and employment type
  and is almost unused
- **the effective-value-for-one-person lookup (S10)** — pick an
  employee, see what they actually get and which rule produced it.
  The single most useful thing the engine can do, and it does not
  exist
- provenance on every row (S3): company value, scope override, or
  system default, never a blank
- audit on every change (S12), history on the row (S14)
- reset to default, bulk reset, search, changed-from-default filter
  (S4, S15, S16, S18)
- the settings grid shell from Part C, with only the boxes that have
  content showing (S72)
- the choice rules S65–S69: full realistic range, custom value where
  sensible, consequence named in words, three-way where it is really
  three-way

Backend-heavy, one screen. Everything after it depends on it.

---

## PACKAGES 12 TO 16 — module work, each filling its own settings box

The scope of each is unchanged from the old 11 to 16. What is added:
**each one adds its settings box to the catalogue before it is
done**, per `SETTINGS_SPEC.md` Part J.

| Package | Was | Settings box it must fill |
|---|---|---|
| 12 | Performance, the rest | Box 12 — Performance |
| 13 | Projects pass 1 | Box 9 — Projects |
| 14 | Projects pass 2 | Box 8 — Timesheet |
| 15 | Projects pass 3, client portal | Box 9 additions — client portal |
| 16 | Gantt and workflow rules | Box 15 — Approvals |

A package whose box is empty at the end is not finished. Record in
`PACKAGE_LOG.md` how many settings it added and which candidates it
rejected, with reasons (S6, S73).

The boxes no module package covers — onboarding, offboarding,
attendance, shift, leave, calendar, assets, notifications, documents,
chat, security, data, organization, people — are filled by packages
20 to 22 below, alongside the screens that use them.

---

## PACKAGE 17 — Navigation

Branch `feat/settings-17-nav`. Spec: `SETTINGS_SPEC.md` Part D
(S27–S38).

Hover fly-out from the sidebar icon, first-item-open-by-default, the
nav/sub-nav gap defect, the grey direct pages defect, scope sections,
four trees with one design, personal reorder and pin, company rename
and hide.

Touches the app shell, so it is its own PR.

---

## PACKAGE 18 — The four settings surfaces

Branch `feat/settings-18-surfaces`. Spec: Part E (S39–S45).

Employee, manager, HR and admin each get a real settings surface, not
a filtered view of one screen. Approval delegation (S41) is new.

---

## PACKAGE 19 — Support and document templates

Branch `feat/settings-19-support-templates`. Spec: Part F (S46–S52)
and Part G (S53–S58).

Support: an admin raises a ticket and never sees an address; the super
admin sets destination and template once at platform level for every
company. Templates: `PayrollTemplatesPage.tsx` rebuilt as a list beside
a live preview, edited by clicking the document itself.

---

## PACKAGE 20 — Lists and views everywhere

Branch `feat/views-20-lists`. Spec: `ONBOARDING_VIEWS_SPEC.md` Part C
(O23–O34).

`SavedViews` already picks columns, reorders them, filters, names and
shares a view, and is on six screens. Put it on every list in the
product, make the control findable in the same place on each, and add
column width and freeze, row density, view-accurate export, a shared
bulk-actions bar and a company default view.

Smallest of the remaining work and it improves every screen, so it
comes before 21 and 22.

---

## PACKAGE 21 — Onboarding and invites

Branch `feat/onboarding-21`. Spec: `ONBOARDING_VIEWS_SPEC.md` Part B
(O1–O22). Fills settings boxes 3 and 4.

New module, inside the admin and HR Employee area rather than
top-level. Candidate record with its own lifecycle, atomic conversion
to employee, **mass invite and re-invite with per-row outcomes**,
editable invite templates with real-data preview, onboarding task
checklist, document checklist, search.

Nothing exists today — `grep -rn "onboard" app/modules/` is empty.
Single-person activation exists and is reused, not replaced.

---

## PACKAGE 22 — Shift views and the HR attendance report

Branch `feat/time-22-views`. Spec: `ONBOARDING_VIEWS_SPEC.md` Parts D
and E (O35–O48). Fills settings boxes 5, 6, 7 and 13.

Shift gets four ways to see the same data — list, hourly timeline,
monthly calendar, roster grid — switching without losing filter or
selection, with the night-shift wrap drawn as one bar.

HR gets a whole-company attendance report: every employee down, the
period across, one cell per day, row and column totals, click a cell
for that person's day.

**O47 is the risk in this package.** The report's figures and the pay
run's figures must come from the same service. If they can disagree,
the screen is lying to HR about money. Check that before building it.

---

## PACKAGE 23 — The remaining settings boxes `WRITTEN` — LAST PACKAGE

Branch `feat/settings-23-remainder`. Prompt:
`CC_PROMPT_23_SETTINGS_REMAINDER.md`. Spec: `SETTINGS_SPEC.md` Part J.

Fills the nine boxes no module package owned: **1 Organization,
2 People, 10 Payroll, 14 Assets, 16 Notifications, 17 Documents and
templates, 18 Chat and engagement, 19 Security and access, 20 Data.**

Then finishes the grid: all 21 boxes have content, every page meets
the four-setting floor (S62), and the final audit table goes in
`PACKAGE_LOG.md` — per box, settings before, settings added, and the
candidates rejected with reasons.

Two things in it are security boundaries, not preferences: a company
may configure masking **more** strictly but never below the product's
floor, and a security change may never lock out the last remaining
owner. Both have tests.

**When this merges the build is finished.** Put `ALL PACKAGES DONE` in
`CONTINUE.md`.

---

## THE SHARED COMPONENTS — BUILD ONCE, USE EVERYWHERE

The single biggest saving in this plan. Each is built in the package
named, and every later package must find it rather than rebuild it.

| Component | Built in | Reused by |
|---|---|---|
| `OverrideField` | 8 | 10 (normalization) |
| `ImportWizard` | 8 | 9, 11, 12 |
| `StepGate` | 8 | **10 — the cycle gate is the pay run gate** |
| The library component | 11 | KRA, skill set, competency |
| The chat from package 7 | done | 12 — project Discuss (D11) |
| The calendar from package 3 | done | 12 — project calendar |
| `SavedViews` | 2 | every list in every package |

**Every package must read `PACKAGE_LOG.md` before starting.** That is
where each agent records what it added.

---

## WHAT IS NOT DECIDED, AND IS NOT BLOCKING

Two things, both commercial rather than technical:

- which SMS/WhatsApp provider, if any (D2) — package 9 ships the
  channel abstraction regardless
- nothing else

Everything in packages 8 to 16 is specified and decided. No package is
waiting on an answer.
