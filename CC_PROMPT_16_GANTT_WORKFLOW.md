# PACKAGE 16 — GANTT AND WORKFLOW RULES

Read this whole file before you touch anything.

**Spec:** `PROJECTS_SPEC.md` **N29–N33** (Gantt) and **N47** (workflow
rules). `DECISIONS.md` **D13** — **blueprints are not being built.**

**Branch: `feat/projects-16-gantt-automation`**

**This package must also fill settings box 15 (Approvals).** See the
last section.

---

## WHY THIS IS LAST

Gantt is the heaviest piece of work in the whole plan and the one
nobody is waiting on. Everything that earns the product its keep —
payroll, performance, the client portal — ships before it.

That is deliberate. Do not reorder it forward because it is
interesting.

---

## BEFORE YOU START

Read `PACKAGE_LOG.md` and packages 13, 14 and 15's handoff notes.

Gantt reads the hierarchy from package 13 (task lists, tasks,
subtasks) and the planned-versus-actual figures from package 14. If
either is incomplete, say so in your first reply rather than working
around it.

**Shared components you must reuse, not rebuild:**

| Component | From | Use it for |
|---|---|---|
| The calendar from package 3 | done | working days, holidays |
| `SavedViews` | 1–3 | the Gantt's task filter |
| The settings engine | 11 | every configurable behaviour |
| The permission matrix | 1 | who may edit a plan |

---

## PART A — THE GANTT CHART (N29–N33)

### A1 Bars

One bar per task, drawn across a date axis. Task lists group them.
Subtasks nest under their parent and the parent's bar spans its
children.

- drag a bar to move it; drag an edge to resize
- a move that breaks a dependency is **refused with the reason**, and
  the bar returns
- weekends and holidays come from the package 3 calendar, and whether
  they count toward duration is a setting

### A2 The four dependency types

All four. Not just finish-to-start.

| Type | Meaning |
|---|---|
| **Finish to start** | B cannot start until A finishes |
| **Start to start** | B cannot start until A starts |
| **Finish to finish** | B cannot finish until A finishes |
| **Start to finish** | B cannot finish until A starts |

**Lag time** on each, positive or negative.

**A dependency cycle must be refused when it is created**, naming the
cycle. Not detected later during a recompute — refused at creation.
This is the test that matters most in Part A.

### A3 Baseline, slippage, variance

- **baseline** — the plan as it was at a named moment, frozen
- **slippage** — current dates against the baseline, per task
- **end variance** — the project's projected end against its baseline
  end

A baseline, once taken, **never changes**. Taking a new one creates a
new baseline; it does not edit the old one. Keep the history.

### A4 Critical path and slack

- **critical path** — the chain with no slack, highlighted
- **slack** per task — how far it can move before it moves the project

Both computed by the backend. **Rule 13.** A critical path computed in
the browser will disagree with the report, and a project manager will
believe whichever one they saw last.

### A5 Performance

A Gantt over a few thousand tasks is the first screen in this product
that can be slow for a real reason. Paginate or virtualize the rows;
compute the path server-side once per change, not per render. Say in
your handoff what the largest project you tested was.

---

## PART B — WORKFLOW RULES (N47, D13)

### B1 What is being built

A **workflow rule**: when a trigger fires and conditions match, perform
actions.

| Piece | Detail |
|---|---|
| **Triggers** | record created, record updated, field changed, status changed, date reached, scheduled |
| **Conditions** | field comparisons, combined with and / or |
| **Actions** | set a field, assign, add a task, send a notification, start an approval, call a webhook |

Rules are per entity, ordered, and each can be switched off without
being deleted.

### B2 What is not being built

**Blueprints are not being built. D13 settled this.**

Everything a blueprint does can be expressed as a workflow rule
triggered on status change. Two overlapping automation engines is
Zoho's history, not a design — and the second one always becomes the
place where the rules that nobody can find live.

If, while building, you become convinced a blueprint is needed, write
it in `BLOCKERS.md` with the specific case. Do not build it.

### B3 The things that go wrong

- **a rule that triggers itself.** A rule whose action changes a field
  its own trigger watches must not loop. Depth-limit rule execution,
  make the limit a setting, and when it is hit, **stop and record it**
  rather than failing silently
- **order matters.** Two rules on the same trigger run in their
  defined order, and the second sees the first's changes. Say so on
  the screen
- **a rule that fails** does not take the user's action down with it.
  The record saves; the rule failure is recorded and visible
- **every rule execution is audited** — which rule, which record, what
  it did, and whether it succeeded
- a webhook action never carries a secret, a token, or masked personal
  data (Aadhaar, PAN, bank). Enforce it server-side; a company
  configuring a webhook cannot opt out of that

### B4 The screen

Build the rule as a readable sentence, not a form full of dropdowns in
a row: *"When a task's status changes to Done, if its project is
billable, then notify the project manager."*

Test a rule against a real record before saving — show what it would
do, change nothing.

---

## RULES THAT APPLY TO EVERY LINE

- `company_id` from the verified JWT only
- money is `Decimal` with explicit `ROUND_HALF_UP`, never float
- services raise `AppError` subclasses, never `HTTPException`
- services own the commit; repositories never commit
- another tenant's resource returns **404, not 403**
- never log or return a secret — **including in a webhook payload**
- every tenant table inherits `TenantBase` and gets its RLS policy in
  the **same** migration
- **Rule 13** — never display a critical path, slack, slippage or
  variance the backend did not compute
- **Rule 14** — a control either does the thing or it is not rendered
- permission-driven rendering per A1 of `UI_REBUILD_SPEC.md`
- no heredocs, no `python -c`

---

## MUTATION TESTING

Run `mutmut` as prompt 9 Part G describes, on:

- the four dependency-type constraint checks
- **the cycle detection** — a surviving mutant here is a defect
- lag-time arithmetic, including negative lag
- the critical path and slack computation
- the workflow rule loop depth limit
- the webhook payload's secret and PII filter — **also a defect, not a
  judgement call**

For every surviving mutant: kill it with a test, or say why it does
not matter. Report killed / survived / what you did.

---

## WHAT DONE LOOKS LIKE

1. All **four** dependency types are enforced, each with a test, and
   lag works in both directions.
2. **A dependency cycle is refused at creation**, naming the cycle —
   not detected later.
3. A bar move that breaks a dependency is refused with its reason and
   the bar returns.
4. Baseline, slippage and end variance are computed server-side, and
   a baseline never changes once taken.
5. Critical path and slack are backend-computed, and the handoff names
   the largest project tested.
6. Workflow rules fire on all six trigger types, conditions combine
   with and / or, and all actions work.
7. **A self-triggering rule hits the depth limit, stops, and the stop
   is recorded** — there is a test.
8. A failing rule does not roll back the user's save; the failure is
   recorded and visible.
9. **A webhook payload cannot carry a secret or masked PII** — there
   is a test, and a company cannot configure around it.
10. **Blueprints were not built.** (D13)
11. Isolation tests: another tenant's baseline, dependency, rule and
    rule-execution record each return **404**.
12. **Settings box 15 is filled** — see below.
13. The seven self-checks in `CC_OVERNIGHT_2.md` pass.

---

## SETTINGS BOX 15 — APPROVALS (NOT OPTIONAL)

Pages: **Approval chains · Delegation · Escalation.**

Zero settings exist today. At minimum: approval chain per request
type, parallel or sequential, auto-approve below a threshold,
escalation after N days and to whom, **what happens when an approver
leaves the company**, and delegation while away (which package 18
builds the screen for — add the settings here).

Plus this package's own: workflow rule depth limit, whether rule
failures block saves (default no), webhook timeout and retry.

Follow **S65–S69**. Record the count and the rejected candidates in
`PACKAGE_LOG.md`.

---

## S1 to S10 — THE STANDING RULES

Read S1 to S10 from `CC_PROMPT_09_PAYROLL_HOME.md` and follow them,
with these substitutions:

- **branch:** `feat/projects-16-gantt-automation`
- **previous package:** 15, `feat/projects-15-clients`. Merged → cut
  from `origin/main`. Not merged → cut from package 15's branch and
  say so
- **next package:** 17 — navigation. Built from `ROADMAP.md` and
  `SETTINGS_SPEC.md` Part D (S27–S38)
- **commits:** four — dependencies and the bar interactions, baseline
  and critical path, the workflow engine, the rule screen

**S3a especially**, on resuming after your usage limit renews.

---

## ONE WARNING

Two traps in this package, and they are opposites.

**Gantt tempts you to build more than asked.** Resource levelling,
auto-scheduling, what-if scenarios — all of it is adjacent and none
of it is in N29–N33. Build the five things listed and stop.

**Workflow rules tempt you to build less than asked**, because the
loop protection, the ordering guarantee, the failure isolation and the
webhook PII filter are unglamorous and invisible when they work. They
are the package. A rule engine without them is a way for a company to
silently corrupt their own data at scale.

If you run short: ship **Part B complete** and leave Gantt's critical
path and baseline in `BLOCKERS.md`. A partial Gantt still draws bars.
A partial rule engine runs.
