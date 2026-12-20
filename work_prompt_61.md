# work_prompt_61 — The Employees area: a real sub-navbar

From Neha's review of Zoho's Employee Information area on 16 Dec.
Build **after** `work_prompt_49.md`, which builds the tabbed
employee profile this leans on.

Branch: `feat/61-employees-area`, cut from **green main**. Push,
open the PR, stop. Never merge.

## What EMS already has — do not rebuild it

`app/modules/hr/` is not thin. It already has Department,
Designation, Grade, EmploymentTypeOption, Employee with Address,
EmergencyContact, Skill, Education, Experience, ProbationDecision,
**EmployeeGroup with conditions and members**, ProfileChangeRequest,
LetterRequest, **EmployeeCareerEvent**, clearance, custom fields
with sections, and EmployeeContact. There is an attrition
endpoint at `/employees/reports/attrition`.

**Keep all of it.** This package adds a navigable area over it and
fills four real gaps.

## What this is not

Zoho has a "User-specific Operations" tab: search one employee,
then act on them. **Do not build it.** Zoho needs it because their
profile page is thin; prompt 49 gives EMS a tabbed employee
profile, which is the same job done better. Two places doing one
job is worse than one.

Departments, Designations, Grades and Employment types stay where
they are, in Settings. **Do not duplicate those screens here.**
Link to them from this area where it helps.

## The sub-navbar

Employees gets: **Directory · Insights · HR Process · Delegation**

Groups already exists in Settings; link to it, don't move it.

---

## 1. Directory — the list is nearly empty

`frontend/src/modules/hr/pages/EmployeeListPage.tsx` shows four
columns: name, work email, department, status. The backend holds
far more, including the company's own custom fields, and none of
it can be seen.

- **A column chooser.** The company picks which columns show,
  from the standard fields *and* its own custom fields — those
  already exist as `EmployeeCustomField` and
  `EmployeeCustomFieldValue`.
- **Saved views.** A named set of columns, filters and sort,
  saved per company and shared. Zoho calls these "Employee View"
  and "All Data"; the point is a company builds its own.
- The existing search and the department and role filters stay.

Store a view as a row per company: name, the column list, the
filters, the sort, and who may see it. `TenantBase`, RLS in the
same migration, 404 across tenants.

## 2. Insights — the page Neha liked

The attrition endpoint exists. **There is no screen, and no other
figure.** Build both.

Backend, one endpoint returning, for the company:

- **Headcount** now, and its growth rate — this month and
  year on year
- **Additions** — this month and year on year, with a rate
- **Attrition** — this month and year on year, with a rate,
  reusing the attrition work that exists
- **Trends** — additions and attrition by month for the last six
  months, count and percentage

Rules:

- Every figure is **computed by the backend**. The screen does no
  arithmetic (**Rule 13** applies to counts here as much as to
  money).
- A company with no history shows zeros and says so, not an empty
  chart with no explanation.
- Dates and month names come from the country helpers. A company
  whose year does not start in January must not see January
  assumed anywhere.

Screen: the three headline cards, then the two trend charts.
Read `dataviz` guidance before writing any chart code.

## 3. HR Process — changes with an effective date

`EmployeeCareerEvent` records that something changed. What is
missing is the **process**: raising the change, approving it, and
it applying itself on the right date.

Build three processes, all the same shape:

- **Department change**
- **Location change**
- **Designation change**

Each has: the employee, the current value, the new value, an
**effective date**, a reason, who raised it, status
(pending / approved / rejected / applied / cancelled).

Rules:

- A reporting manager raises one for their own reportees. HR and
  the owner may raise one for anyone. **Use the existing
  permission catalogue** — do not write a role check.
- Approval runs through the approval rules that already exist in
  Settings → Approvals. Do not build a second approval engine.
- On the effective date, an approved change **applies itself**
  and writes an `EmployeeCareerEvent`. A change with a past
  effective date applies on approval.
- Two pending changes of the same kind for the same employee:
  the second is rejected with a clear message.
- Cancelling a pending change is allowed; cancelling an applied
  one is not.

Tests: H1 a manager may raise one only for a reportee · H2 the
second pending change of a kind is refused · H3 an approved
change applies on its date and writes a career event · H4 a past
effective date applies on approval · H5 another tenant's change
is 404.

## 4. Delegation — approvals when someone is away

Nothing exists for this today. When an approver is on leave,
their approvals sit and nobody can move them.

- A **delegator** hands their approvals to a **delegatee**
- **Temporary** with a date range, or **permanent** until removed
- Who is notified: both, or only the delegatee
- A description

Rules:

- Only the delegator, HR or the owner may set one up.
- While a delegation is active, approvals waiting on the
  delegator **also** appear for the delegatee. The delegator
  keeps theirs — this is a widening, not a handover.
- An approval decided by a delegatee records **both** names in
  the audit log. Who really decided must never be lost.
- No chains: if A delegates to B and B delegates to C, C does not
  get A's approvals. Refuse the second delegation with a clear
  message.
- No self-delegation. No overlapping active delegations from the
  same delegator.

Tests: D1 an active delegation shows the delegator's approvals to
the delegatee · D2 the delegator still sees their own · D3 a
decision records both names · D4 a chain is refused · D5 an
expired delegation shows nothing · D6 another tenant's delegation
is 404.

## Build order

Backend for all four, proved, then the screens. Full suite green,
break each new test one at a time, mutmut on the new services —
before a screen is written.

## Gate

`./scripts/preflight.sh`, no flags, green, watched, locally.
Every failure fixed in one pass before pushing.

All four screens on the `shared/ui` primitives. No inline styles,
no raw `<select>`. Dates through the country helpers.

## Report

- The saved-view row shape, and how custom fields reach the
  column chooser.
- Every Insights figure, and where each is computed.
- How HR Process reuses the existing approval rules rather than
  adding a second engine.
- How a delegated decision records both names.
- All eleven tests, and the real mutmut output.
- Anything in the existing HR module this touched, and why.
