# PACKAGE 21 — ONBOARDING AND INVITES

Read this whole file before you touch anything.

**Spec:** `ONBOARDING_VIEWS_SPEC.md` Part B — **O1–O22**.

**Branch: `feat/onboarding-21`**

**This package fills settings boxes 3 (Onboarding) and 4
(Offboarding).** See the last section.

---

## BEFORE YOU START

Read `PACKAGE_LOG.md`, and package 20's handoff for the shared list
header and bulk actions bar.

**Onboarding does not exist.** `grep -rn "onboard" app/modules/`
returns nothing. No module, no candidate record, no invite flow, no
templates. This is a real build.

**Activation does exist** and you must reuse it:
`GET /activate/{token}` and `POST /activate` in
`app/modules/identity/router.py` (lines 399 and 413). One person at a
time, from a link.

> **Do not build a second activation path.** A second one is a second
> place for a token bug to live. Mass invite issues many tokens
> through the existing mechanism; it does not replace it.

**Shared components you must reuse, not rebuild:**

| Component | From | Use it for |
|---|---|---|
| The activation flow | identity | every invite |
| The bulk actions bar | **20** | mass invite and re-invite |
| The shared list header | **20** | the candidate list |
| `SavedViews` | 1–3 | the candidate list columns — Neha asked for this directly |
| `ImportWizard.tsx` | 8 | bulk candidate import |
| `StepGate.tsx` | 8 | the conversion gate, if conversion is staged |
| The settings engine | 11 | every configurable behaviour |
| `GroupService` | hr | any grouping |

---

## PART A — WHERE IT LIVES (O1–O3)

**O1.** Onboarding is a **sub-navigation item inside the admin and HR
Employee area**, not a top-level module. Neha was explicit: we are not
copying Zoho's product shape, we are putting onboarding where it
belongs.

**O2.** Four pages, so a sub-nav appears:
**Candidates · Invites · Templates · Tasks.**

**O3.** Four audiences, different views:

- **employee** — nothing
- **manager** — only candidates joining their own team, read-only
  unless permitted
- **HR and admin** — everything in their scope

Package 17 built the four-tree navigation; add to it, do not fork it.

---

## PART B — THE CANDIDATE RECORD (O4–O8)

**O4.** A **candidate** has been offered a place but is not yet an
employee. Its own table, its own RLS policy, like everything else.

**O5.** Status, in order:

`draft` → `invited` → `details submitted` → `documents verified` →
`converted to employee`

Plus `withdrawn` at any point, **with a reason**.

**O6.** Converting is **one action** that creates the employee from
the candidate's own data. **No re-typing.** The candidate record is
kept and linked, so onboarding history survives the conversion.

**O7. Conversion is atomic.** The employee, their user account, their
activation and their onboarding tasks are created in **one
transaction or none of them are**.

**O8.** There is **no state where an employee exists without their
onboarding record.** Write the test that proves it: force a failure
part-way through conversion and assert nothing was created.

---

## PART C — INVITES (O9–O14) — THE HEART OF THE BRIEF

**O9. Mass invite.** Select many candidates, invite them all in one
action. **Bulk is the normal case here, not an extra feature.**

**O10. Select-all respects the current filter.** Selecting 5 of 500
filtered rows and pressing Invite invites 5, and the confirmation says
**5, not 500**. Package 20 built this behaviour into the bulk bar;
use it, and test it again here because the cost of getting it wrong is
500 emails.

**O11. Re-invite** resends to someone who has not responded. It issues
a **fresh token and invalidates the old one**. The screen shows how
many times a person has been invited and when the last one went.

**O12. Per-row outcome, not one toast.** A bulk invite reports, per
candidate: sent · failed with the reason · skipped because already
active.

> A partial failure is shown as a partial failure. "Invites sent"
> over 40 successes and 10 bounces is a lie the user acts on.

**O13.** Invites never expose a token in a log, an export, or a URL
parameter. The existing activation rules apply unchanged.

**O14. Scheduled invites** — send the day before joining rather than
now. A scheduled invite can be cancelled before it fires.

---

## PART D — TEMPLATES (O15–O19)

**O15.** The **invite email template** is editable **here**, in the
Onboarding area — not hidden in a different settings page. Subject and
body, with named placeholders: candidate name, company, joining date,
role, activation link, sender.

**O16.** An unresolved placeholder renders **empty, never as the raw
token**. There is a test.

**O17.** Several named templates, one default. A template may be
assigned to a department, location or employment type **through the
package 11 override engine**, not a new mechanism.

**O18. Preview with real data** — pick a candidate, see the exact
message they will receive, before sending.

**O19.** The **onboarding task template**: a checklist created
automatically when a candidate is invited or converted. Each task has
an owner **by role**, a due date **offset from the joining date**, and
a flag for whether it **blocks conversion**.

---

## PART E — THE REST (O20–O22)

**O20. Search** across candidates by name, email, department, status
and joining date, from the list header. Not a separate screen.

**O21. Document checklist** per candidate: required, uploaded,
verified, or rejected with a reason. Mandatory documents can **block
conversion** when the company's setting says so (box 3).

**O22.** Every invite, re-invite, conversion and withdrawal writes an
audit entry, **in the same commit as the change**.

---

## RULES THAT APPLY TO EVERY LINE

- `company_id` from the verified JWT only
- services raise `AppError` subclasses, never `HTTPException`
- services own the commit; repositories never commit
- another tenant's resource returns **404, not 403**
- **never log or return a token**, and never put one in a URL
  parameter or an export
- every tenant table inherits `TenantBase` and gets its RLS policy in
  the **same** migration
- **Rule 13** — never display a count or status the backend did not
  compute
- **Rule 14** — a control either does the thing or it is not rendered
- permission-driven rendering per A1 of `UI_REBUILD_SPEC.md`
- no heredocs, no `python -c`

---

## MUTATION TESTING

Run `mutmut` as prompt 9 Part G describes, on:

- **the conversion transaction** — a surviving mutant that allows a
  partial conversion is a defect
- the select-all-respects-filter count
- token invalidation on re-invite
- the placeholder resolver, including the unresolved case
- the blocks-conversion check on mandatory documents

For every surviving mutant: kill it with a test, or say why it does
not matter. Report killed / survived / what you did.

---

## WHAT DONE LOOKS LIKE

1. Onboarding is a **sub-nav inside the Employee area**, not a
   top-level module, with four pages.
2. A manager sees only their own team's candidates; anyone outside
   the chain gets **404**.
3. **Conversion is atomic** — the forced-failure test in O8 proves
   nothing is created on failure.
4. A converted candidate's record survives and stays linked.
5. **Mass invite works, and select-all respects the filter** —
   selecting 5 of 500 invites 5, and the confirmation says 5.
6. **Per-row outcomes**, not one toast. A partial failure reads as a
   partial failure.
7. Re-invite issues a fresh token and **invalidates the old one** —
   there is a test asserting the old token now fails.
8. **No token appears in a log, an export or a URL parameter** —
   there is a test.
9. A scheduled invite fires on its date and can be cancelled before.
10. **A grep shows one activation implementation.**
11. An unresolved placeholder renders empty; preview shows the real
    message for a real candidate.
12. Mandatory documents block conversion when the setting says so.
13. Isolation tests: another tenant's candidate, invite, template and
    task each return **404**.
14. **Settings boxes 3 and 4 are filled** — see below.
15. The seven self-checks in `CC_OVERNIGHT_2.md` pass.

---

## SETTINGS BOXES 3 AND 4 (NOT OPTIONAL)

**Box 3 — Onboarding.** Pages: Pre-joining · Documents checklist ·
Tasks and buddy · Probation · Induction.

How far ahead a candidate gets portal access (**provisional default:
7 days before joining** — Part G of the spec), which documents are
mandatory and which optional, who verifies them, whether mandatory
documents block conversion, task templates by department or
designation, buddy assignment rule, probation length and whether it
can be extended and by how much, confirmation approval chain, what
happens on the confirmation date if nobody acts, **who may invite**
(provisional: HR and admin only, with a permission key so a company
can widen it).

**Box 4 — Offboarding.** Pages: Exit reasons · Notice period ·
Clearance checklist · Full and final · Rehire and exit interview.

Existing: `hr.exit_reasons`, `hr.exit_reason_required`, the notice
period setting. Add: **notice period by grade, designation or
employment type** — this is exactly what the override engine is for,
so use it rather than new columns — notice buyout, garden leave,
clearance owners per item, F&F timing and approval chain, whether a
leaver keeps portal access and for how long, rehire eligibility,
whether the exit interview is mandatory.

Follow **S65–S69**. Record the count and the rejected candidates in
`PACKAGE_LOG.md`.

---

## S1 to S10 — THE STANDING RULES

Read S1 to S10 from `CC_PROMPT_09_PAYROLL_HOME.md` and follow them,
with these substitutions:

- **branch:** `feat/onboarding-21`
- **previous package:** 20, `feat/views-20-lists`. Merged → cut from
  `origin/main`. Not merged → cut from package 20's branch and say so
- **next package:** 22 — shift views and the HR attendance report.
  Built from `ROADMAP.md` and `ONBOARDING_VIEWS_SPEC.md` Parts D and E
- **commits:** four — the candidate model and lifecycle, invites and
  the bulk flow, templates, documents and tasks

**S3a especially**, on resuming after your usage limit renews.

---

## ONE WARNING

**O10 is the one with real-world cost.**

Every other select-all bug in this product shows the wrong number on a
screen. This one sends 500 emails to people who were not meant to get
them yet — candidates of a company that had not announced the hires,
with a joining date that may have changed.

That cannot be undone, apologised for quietly, or fixed in the next
release.

Before you build the invite action, write the test: 500 candidates,
filter to 5, select all, invite. Assert **five** sends and a
confirmation that says five. Then build the action that passes it.
