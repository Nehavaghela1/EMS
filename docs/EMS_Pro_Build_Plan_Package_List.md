# EMS Pro build plan — engines first

10 Dec 2026 · Neha

> **Note:** `ws_phase1.md` in the repo root corrects four factual errors in
> this document and supersedes its permission model. Where the two
> disagree, `ws_phase1.md` wins.

## The decision that was blocking the start

Settled: the 93 routes that use the bare "any logged-in company user"
guard get these defaults, and all of it stays configurable afterwards.

These 93 routes could not be converted automatically, because the old
guard allowed everybody and so told us nothing about what the rule
should be. They sit in projects (26), time and leave (21), HR (18),
platform (13), performance (13) and identity (2).

They fall into four kinds.

| kind | what it covers |
|---|---|
| My own records | my profile, dashboard, notifications, check-in and check-out, my attendance, my leave and balance, my regularization, my time entries, my skills and education |
| Lists everyone reads | department list, company info, locations, holidays, leave types, shifts, announcements, regions, global search |
| Project and team | project by id, summary, members, tasks, milestones, project documents, task comments, performance cycles, reviews, PIPs |
| The eleven to watch | edit employee, raise and withdraw resignation, view F&F, verify and unverify education and experience, employee documents, active PIP |

### The eleven, in detail

| route | shipped default |
|---|---|
| edit employee | own = do, HR = do, manager = not |
| raise resignation | own = do, HR = do, manager = not |
| withdraw resignation | own = do before approval, HR = do |
| view F&F | HR = do, everyone else = not |
| verify and unverify education | HR = do, everyone else = not |
| verify and unverify experience | HR = do, everyone else = not |
| view employee documents | own = do, HR = do |
| upload employee document | own = do, HR = do |
| view active PIP | own = do, HR = do, the PIP's own manager = do |

Everything narrow on day one. HR opens what it wants. HR never has to
discover something was already open.

## A permission is three states, not a tick box

> **Superseded by `ws_phase1.md` §3.** The built model is four ordered
> levels (`none < view < operate < configure`) plus a separate `mode`
> flag (`direct | request`) and a `scope`. Read that section instead.
> The reasoning below still explains why `request` exists.

The `request` state does nothing until phase 4 builds the approval
engine. Until then it behaves as "not". That costs nothing now and saves
a second conversion later.

Request belongs to day-to-day records — resignation, profile change,
regularization, leave, letter requests. Configuration screens are do or
not only: if you do not have permission, you do not see the setting at
all.

## Why engines come before features

Zoho and Keka did not build sixty configuration screens. They built four
reusable engines and plugged twenty services into them. That is why EMS
Pro can match their functionality in roughly six screens instead of
sixty.

The model is already in your own words: something comes from the system
by default, a permitted person overrides it, and in some areas an
employee can request a change that goes up for approval. That sentence
is three engines. Add "who does it apply to" and it is four.

| engine | the question it answers |
|---|---|
| Permission matrix | who can do what |
| Settings registry | what the rule is |
| Groups | who it applies to |
| Approval engine | what happens when someone only requests |

The permission matrix and the settings registry are not the same thing
and neither can do the other's job. "Manager can approve
regularization" says nothing about how far back. "30 days" says nothing
about who approves. They touch at exactly one point: the settings
registry stores who may change each setting, and asks the permission
matrix that question.

## Why this order and not features first

Every screen built before the permission matrix gets written against the
old hardcoded guard and has to be rewritten. The route surface only
grows. The refactor never gets cheaper by waiting.

The same applies downstream. Approval workflow appears as a missing
piece in six separate places across the research notes. Built as an
engine it is one package. Built per feature it is six, and they drift
apart.

## What the engines unlock

| kind | meaning |
|---|---|
| A | the data is already stored, only the screen is missing |
| B | built but thinner than theirs, extend what exists |
| C | nothing there at all, a real build |

Most of the C list is what the four engines make possible. Most of the B
list becomes cheap once they exist. The A list is pure frontend over
data already in the database and can be done as one batch at any point.

---

# Phase 1 — Permission matrix

Eleven packages. Packages 1.1 to 1.9 are the refactor itself and nothing
else happens alongside them. It touches every route, so running other
work alongside it creates conflicts that are hard to unpick.

## 1.1 Build the matrix tables

**Already built. PR #111, branch `pkg/1.1-permission-matrix`.**
See `ws_phase1.md` §2 for what it actually contains.

Backend only, no routes changed yet. Tables for the permission key,
level, scope and mode, plus the single function every route will
eventually call.

Done when the tables exist, are seeded to match current behaviour, and
the full suite is green.

## 1.2 Conversion script and proof test

A script that reads each route's current guard and writes the matching
matrix row, using the defaults settled above for the 93. Plus one test
that loops every route and every role and checks the matrix gives the
same answer the old guard gave. Still no routes changed.

**`ws_phase1.md` §4 has the measured derivation, the five remaining
conflicts and how to resolve each one. Read it before starting.**

Done when the proof test passes for every route.

## 1.3 to 1.8 — switch routes, one module at a time

Six separate packages, six separate PRs, in this order: identity, HR,
platform, time and leave, payroll, then performance and projects
together.

Each one swaps that module's routes to the new check, runs that module's
tests, then the full suite once at the end under UTC.

The rule that matters here: **if an existing test fails, fix the matrix,
never the test.** A failing test means the conversion changed behaviour.
That is the alarm, not the work. Around 140 of the 146 test files should
never be touched at all, because they go through the shared
`_make_user_headers` fixture.

Done when each module is green before the next one begins.

## 1.9 Remove the old guard, and the screen

Delete the old guard functions so nothing can accidentally use them
again.

**Screen — Roles and Permissions.** A table: features down the left,
roles across the top. Each cell is a control for the level with a scope
dropdown beside it. Save button fixed at top right. Zoho's shift mapping
permission grid is the right density to copy — action plus a time
boundary, not just yes and no.

## 1.10 Screens batch — frontend only, no new tables

Six screens over data already stored: session list (refresh tokens
already hold device and IP), audit log with filters, org chart (the
reporting chain exists on the employee record), probation history,
clearance checklist, document list.

These are the cheapest work in the project and the first thing in phase
1 that anyone can see. Everything before this changes nothing on screen.

It also sits naturally here: the session list and the audit log views
are the first real demonstration that the new permission matrix works,
because both are permission-filtered.

## 1.11 Multi-factor authentication

A second check after the password, usually a six-digit code from an app
on the phone. There is no two-factor anywhere in the code today.

This matters more here than in most products because EMS Pro holds
salary, PAN, bank details and Aadhaar. One password is currently the
only thing standing between a leaked credential and a company's entire
payroll. Zoho has it, and any buyer's IT team will ask.

Scope: enrol with an authenticator app, verify at login, recovery codes,
and a company setting for whether it is optional or required. SMS is not
needed.

---

# Phase 2 — Settings registry

Three packages. Today every configurable thing becomes a new database
column — there are already eight on company settings plus notice period
defaults as JSON. The research found roughly two hundred more settings
coming. Two hundred columns is not a schema.

> **Open design decision.** This document proposes a pure
> entity-attribute-value registry — every setting a row. That is wrong
> for the settings read inside SQL queries: `weekend_days`,
> `leave_year_start_month` and `payroll_working_days_basis` are used in
> query predicates and must stay typed columns. Build it hybrid:
> roughly 15 typed columns plus ~185 registry rows. Decide this before
> 2.1, not during it.

## 2.1 The registry

One table holding: the setting key, its type (number, yes or no, text,
list), the system default, the company's value when they have overridden
it, who may change it, and an audit line on every change.

The three-level model lives here — system default, company override, and
the permission check for who is allowed to override. It asks the phase 1
matrix that last question rather than storing roles of its own.

## 2.2 Move what already exists into it

The eight company settings columns and the notice period JSON move in.
Old columns stay readable until the move is proven correct, then they
go.

## 2.3 Screen — Company and Locale

Company name, address, timezone, date format, how employee names
display, weekend days, leave year start, payroll working days basis.
Grouped into sections with a plain heading and a one-line description
each. Every setting shows its default greyed out when the company has
not overridden it.

---

# Phase 3 — Groups

Three packages. A group is a saved audience: "sales department,
full-time, Ahmedabad office". Build it once, use it everywhere.

This single engine closes roughly fifteen separate entries in the
research notes — location-based announcements, per-department
offboarding flows, shift eligibility by department, leave plans by
employee type, file sharing scoped to a location. Zoho calls them
applicability groups and reuses them across every service.

## 3.1 The engine

A table for the group and a table for its conditions (field, operator,
value, and/or), plus the ability to add named people directly alongside
the conditions. One function that answers whether a given employee is in
a given group.

## 3.2 Screen — Groups

A list of groups. Click one and see its conditions as rows you can add
and remove, with a members preview showing who currently matches. Copy
Zoho's applicability group screen.

## 3.3 Wire it into announcements

The first real consumer. It replaces the single department field
announcements use today. Doing one real integration here proves the
engine works before four more things depend on it.

---

# Phase 4 — Approval engine

Four packages. Approvals are needed in at least six places: shift
change, regularization, leave, profile change, salary hike and exit.
Every `request` cell in the permission matrix plugs into this one
engine.

## 4.1 The engine

Tables for: which forms can be approved, the rule that decides which
path a given request takes (its criteria), the approver levels
(reporting manager, department head, a named role, up to several
levels), and the running request with its current step and full history.

Turnaround time and reminders belong here too — if a level does not act
within N days, remind, then escalate to the next level.

## 4.2 Screen — Approvals

A list of every approvable form. Click one and configure its conditions,
its levels, and its turnaround. One screen covers what Zoho spreads
across every service's own Approvals tab.

## 4.3 First consumer: profile change requests

An employee edits a field that needs approval and it goes to their
manager. Small and safe as a first real use.

## 4.4 Move leave and regularization onto the engine

Replace the hardcoded approval paths with the engine. Behaviour must not
change for data that already exists — that is the test to write first.

---

# Phase 5 — Templates and notifications

Three packages. These are one engine with three uses, which is why Zoho
keeps Email Templates, Letter Templates and Mail Merge Templates
together in the same place.

## 5.1 Template engine

One thing that takes a template plus a record and produces output. A
template holds text with merge fields; the engine fills them from the
record and returns an email body, a letter, or a PDF.

Three uses from day one: notification emails, the letters in 6.4, and
the payslip layout with the company logo. Later: offer letters,
appraisal letters, anything on company letterhead.

## 5.2 Notification registry

A list of every event the system can notify about. For each one: which
recipients it can go to (the employee, their manager, HR), whether it is
on or off per recipient, and which template it uses.

Offboarding alone has around twenty-five of these in Zoho, and the
pattern repeats inside every one of their services.

## 5.3 Screens — Notifications, and Templates

**Notifications:** one table grouped by module. Event name down the
left, recipient columns across, tick boxes in the cells, an "edit
template" link on each row.

**Templates:** a list of templates with a simple editor and a field
picker showing what can be merged in.

One screen replaces what Zoho spreads across twenty separate service
pages. This is the clearest example of the whole fewer-screens argument.

---

# Phase 6 — Finish HR

Six packages. This is where it gets fast, because the engines already
exist.

## 6.1 Department code and parent department

Two fields plus the tree API. Departments currently have name,
description, clearance function and head employee. The head is already
there — that is not a gap, despite what the earlier notes said.

## 6.2 Configurable employee code

The company sets a prefix and a number format: HR-001, IT-0042. Today it
is a plain unique number.

## 6.3 Second reporting manager

One nullable field, plus the existing loop check extended to cover it.

## 6.4 Letter templates and letter requests

An employee requests a letter — experience, relieving, bonafide, address
proof. HR issues it from a template with the employee's details merged
in.

This is one build that closes two gaps: it is also the exit documents
gap from offboarding. Do not build exit letters separately.

## 6.5 Career history

A row written every time position, level, department or location
changes. Position and level are currently stored as current values only,
with no history behind them.

## 6.6 Bulk import and export engine

One engine, not a feature per form. It generates a download template
from any form's fields, takes the filled file back, checks it row by
row, reports which rows failed and why, and imports the rest.

Built once it serves employees, goals, leaves, holidays, salary
structures, departments — everything. It is the difference between
onboarding fifty people in an afternoon and typing fifty forms.

It also closes the 2.4 gap properly: export permission today is by role
only, with no import permission at all. Zoho's grid is per role and per
form, for import and export separately. That grid sits in the phase 1
matrix once this engine knows which forms exist.

## What offboarding actually still needs

The research listed twelve offboarding gaps. Most map onto columns that
already exist — the employee record carries about twenty exit columns
including all three clearances, signoffs, severance, gratuity, asset
deductions and the F&F snapshot.

Three are worth building, inside this phase:

- exit documents (covered by 6.4, the letter engine)
- clearance checklists — tick items rather than a bare signature
- exit reasons as a fixed list rather than free text, so attrition can be
  reported on

Skip the deceased flow, per-department exit flows, working-day
last-working-date shifting and the twenty-five email toggles. Those are
enterprise configuration and a company of twenty to eighty people will
never open them.

---

# Phase 7 — Attendance and leave policies

Four packages. This is the heaviest thing in the research and it is only
possible once phases 2, 3 and 4 exist — a policy is settings plus a
group plus approvals.

## 7.1 Attendance policy

A named rule set attached to a group. Late arrival rules, short hours
rules, missed punch rules, and what happens when attendance is never
recorded at all. Each with a penalty, and penalties convert into leave
deductions.

This is the layer that makes payroll trustworthy. Keka blocks the
payroll run until attendance and loss of pay are settled; that gate is
the reason the policy layer has to exist first.

## 7.2 Work calendar

Weekend rules per location, which Saturdays are off, half days, and the
holiday list. Shift-based weekends override location-based weekends,
which is the rule Zoho uses and is worth copying.

## 7.3 Leave policy

Accrual interval, carry forward with a cap, expiry, encashment, negative
balance, year-end handling, and the sandwich rule for holidays and
weekends inside a leave range.

## 7.4 Screen — Policies

One screen, three tabs: attendance, calendar, leave. Each shows the list
of policies, which group each one applies to, and the rules inside it.

## Already built, do not rebuild

Attendance geofencing exists. Company locations already carry latitude,
longitude, geofence radius in metres and a remote-exempt flag. The
research recorded this as missing; it is not.

---

# Phase 8 — Payroll, and what comes after

Payroll modules 5.1 to 5.10 are already built and merged. What the
research found missing is not the calculation — it is the **run gate**:
the checks that must all be clear before the payroll button works at
all.

Roughly, from the Keka research, six things stand between "it is the
28th" and a payroll run:

1. Leave, attendance and loss of pay settled for the month, including
   reversals from a previous month
2. New joiners and exits handled, with F&F for anyone leaving
3. Bonus, salary revision and overtime applied
4. Reimbursements and one-off payments or deductions
5. Salaries on hold, and arrears carried from earlier months
6. Statutory overrides where a specific employee or month differs

**This phase should be planned properly only after a fresh read of the
payroll code**, so the plan does not list work already done. Ask for it
when phase 6 finishes.

---

# A lead worth protecting

EMS Pro has automated statutory rate watching — rate sources, change
drafts that need verification, and a reminder log. Neither Zoho People
nor greytHR has this. greytHR named rate updates as their strongest
point on the sales call and described doing it by hand.

That is not a gap to close, it is a lead to keep. It should be on the
first page of anything shown to a buyer.

# Later

Performance and projects. Their routes move onto the permission matrix
in package 1.8 along with every other module, so the backend permission
side finishes at the same time as everything else — and their screens
are part of that work, because a permission matrix only the HR screens
respect is not a permission matrix.

What remains after phase 1 is their own configuration and wiring them to
the approval and group engines. One dependency decides how long that can
wait: an appraisal cycle ends in a salary hike, and the hike feeds the
payroll run's salary-revision step. So the hike approval path has to
exist before the first real appraisal cycle runs.

Also worth correcting in the sales material: **Zoho People does have
projects.** Its Time Tracker carries Projects, Jobs, Clients, Rate Per
Hour and Billable Status. The earlier claim that Zoho has no projects at
all is wrong and will not survive a buyer checking.

---

# Screen rules

Give these to the coding agent once. They apply to every screen package
in this plan.

The reference is Zoho's configuration pages: dense, plain, professional.
Not Keka, which is busier and more decorated.

- White background, one accent colour, grey text for anything secondary
- No icons except where a word will not do — a tick, a cross, a chevron.
  No illustrations, no mascots, no coloured badges
- One page, one job. If a screen needs two jobs, use tabs across the
  top. Never a sidebar inside a sidebar
- Settings arranged in sections, each with a plain heading and a
  one-line description underneath
- Every setting shows its default value greyed out when the company has
  not overridden it
- Save button at top right, fixed in place. Never a save button per row
- Tables: no zebra stripes, thin grey row lines, text left-aligned,
  numbers right-aligned
- Empty states say what to do in one sentence with a single button. No
  drawings

## The six screens, end to end

| screen | what it configures |
|---|---|
| Company and locale | name, address, timezone, date format, name display, weekend, leave year, payroll basis |
| Roles and permissions | the matrix from phase 1 |
| Groups | saved audiences from phase 3 |
| Approvals | every approvable form, with its criteria and levels |
| Policies | attendance, calendar, leave — one screen, three tabs |
| Notifications | every event, on or off per recipient, editable template |

Zoho needs Configuration, Automation and Permissions tabs on twenty
separate services because each service owns its own machinery. EMS Pro
will not, because the machinery is shared.

---

# Rules every package follows

These exist so no package ever runs for hours and still ends red.

- One branch per package, named for the package. One PR.
- The agent never pushes to `main`. Neha merges.
- Tests first where it makes sense, then the code.
- Full test suite run once, at the end, under `TZ=UTC` only. CI runs in
  UTC, so a pass under any other timezone proves nothing.
- If something fails partway, re-run only the affected test files. Never
  the whole suite repeatedly.
- The agent shows the full diff before anything is committed.
- Size cap: if a package has grown past about fifteen changed files,
  stop and split it. A package that cannot go green in one session was
  too big to start with.
- Nothing is marked done with a known small gap left open. Either it
  goes into the same package, or it is written down as a deferred
  decision with the reason.
- During phase 1 specifically: if an existing test fails, fix the
  matrix, not the test.
- No improving things while in there. A package does its one job.

Every package includes its screen. A package whose backend is finished
and whose frontend is left for later is not done. There is no separate
fix-later list in this plan. Where a package genuinely has no screen —
the conversion script, the proof test, the engine tables — that is said
in the package itself.

This is a change from how modules 1 to 7 were built. It costs more per
package, and it is the only way the product is demonstrable at the end
of each phase rather than only at the end of everything.

---

# Honest view of the size

That is about thirty-four packages before payroll. Phase 1 alone is
eleven of them and it is the least satisfying part of the whole project
— nothing visibly changes, every test must still pass, and the only
measure of success is that nothing broke. Expect that going in.

---

# Deferred — decided, but not now

These are settled decisions to build later, not open questions. Writing
them down stops them being rediscovered as gaps.

**Field permissions.** Hiding specific numbers inside a page someone is
allowed to open — showing a manager the F&F page but not the amounts.
Route permission decides whether a page opens; field permission decides
what is visible inside it. Different mechanism, its own phase, after the
route matrix. Offboarding rule 7 already does this by hand for IT, HR
and Finance clearances.

**Form 16.** Not a letter template, despite sitting near them. It is a
statutory tax document: part A arrives as a zip from the TRACES portal,
part B is generated, and the finished document needs a digital signature
from a USB token. Keka ships a separate Windows application to do it. A
project of its own, after payroll, and not to be bundled with bonafide
and experience letters.

**Recruitment and candidates.** Zoho stores source of hire, current
salary, offer letter and tentative joining date on the Candidate form,
which belongs to Zoho Recruit — a separate product. EMS Pro has no
candidate record before joining. That is a module, not a field gap.

**Legal entity and business unit layers.** Zoho has four layers: legal
entity, business unit, division, location. EMS Pro has departments and
company locations. Real, but enterprise-sized.

**Approval on settings changes.** Decided: configuration screens are do
or not only. If a settings change should ever need approval, the engine
from phase 4 can do it. Not built now.

**Social feed, HR help desk, LMS.** Out of scope deliberately, not
missed. A company of twenty to eighty people uses WhatsApp for the first
and email for the second.

**Shift rotation, patterns and auto-assignment.** Out of scope. These
serve manufacturing, hospitals, call centres and retail. Worth
revisiting only if a customer of that kind appears. Three small shift
features are still worth building inside phase 7: shift margin (it
decides payable hours, which feeds payroll), auto check-out (a forgotten
check-out ruins the day's record), and assigning a shift by department
rather than one employee at a time.
