# PACKAGE 10 — THE APPRAISAL CYCLE, THE THREE FORMS, THE MANAGER DASHBOARD

Read this whole file before you touch anything.

Package 4 built the appraisal **template** — models, wizard, page.
This package builds everything that **runs** it: the cycle, the forms
people fill in, and the dashboard a manager needs to see where their
team is.

**Spec:** `PERFORMANCE_SPEC.md` sections **38–47** (the cycle, fully
quoted from source, no reconstruction), **19–22** (the template and
the forms), **50–57** (Neha's own rules).
`DECISIONS.md` **D5, D6, D7, D9**. **All settled. Do not redesign
them.**

**Branch: `feat/performance-10-cycle`**

---

## BEFORE YOU START

Read `PACKAGE_LOG.md`. Then read `app/modules/performance/models.py`.

**Package 4 already built the model layer.** Verify each before
writing anything:

`AppraisalTemplate`, `AppraisalTemplateSection`,
`AppraisalTemplateReviewerLevel`, `AppraisalTemplateWeight`,
`MultiRaterType`, `ReviewRater`, `RatingBand`, `PotentialBand`,
`PerformanceKRA`, `PerformanceSkill`, `PerformanceCompetency`,
`PerformanceCycle`, `PerformanceGoal`, `PerformanceReview`,
`PerformanceSummary`, `PerformanceQuestion`, `PerformanceAnswer`.

Frontend: `TemplateWizard.tsx`, `AppraisalTemplatesPage`,
`PerformanceCyclesPage`, `PerformanceReviewPage`, `MyAppraisalPage`.

**Shared components you must reuse, not rebuild:**

| Component | From | Use it for |
|---|---|---|
| **`StepGate.tsx`** | package 8 | **the cycle wizard gate. This is the same component as the pay run gate. Building a second one is a defect.** |
| `OverrideField.tsx` | package 8 | normalization adjustments |
| `ImportWizard.tsx` | package 8 | any bulk upload here |
| `SavedViews`, `PeopleCountLink`, `Can`, `useCan`, `useCanEdit` | 1–3 | as usual |

---

## PART A — THE CYCLE WIZARD (sections 38–44)

Operations → Performance → Appraisal → Appraisal cycle → **Add
appraisal cycle**.

**A0 — First choice, before step 1:** build **from scratch**, or
**start from a saved template**. Both must work.

**A1 — Ten steps, two conditional.** Steps 7 and 8 appear only if the
template chose that outcome. With both off the count is **eight**.

| # | Step | Shown when |
|---|---|---|
| 1 | Basic details | always |
| 2 | Applicability | always |
| 3 | Self appraisal | always |
| 4 | Multi-rater review | always |
| 5 | Manager's review | always |
| 6 | Ratings | always |
| 7 | Normalization | template enabled it |
| 8 | Salary hike | template enabled it |
| 9 | Publish settings | always |
| 10 | Period configuration | always |

Use **`StepGate`** for the gate. Launch stays disabled until every
step is complete, with the reason on hover.

**A2 — Step 1, basic details.** Name; **appraisal cycle period**
(start and end — **may be in the past**, the source's own example
evaluates 2023 while running in August 2024); optional note; a
**guideline document** attachment.

**A3 — Step 2, applicability.** Criteria with an **Add criteria**
button: date of joining, employee type, designation, location, role,
**and any custom date field on the employee form** — read the form's
fields dynamically, do not hardcode a list.

**Salary currency is mandatory when salary hike is on.** Refuse to
proceed without it. EMS is multi-country, so a cycle spanning two
currencies must settle this up front.

**A4 — Steps 3 to 9 are pre-filled from the template**, and editing
them here **changes this cycle only. The template is untouched.**

**A5 — Step 8, the hike budget.** The admin enters a **default hike
percentage**. The moment they do, compute and show: total salary of
the population, total hike amount, estimated total salary after.
**All three backend-computed** (Rule 13).

**A6 — Step 10, period configuration. Eight nested ranges.**

| Period | Rule |
|---|---|
| **Process period** | **mandatory**; everything else sits inside it |
| Self appraisal | optional |
| Multi-rater **selection** | optional |
| Multi-rater **feedback** | optional |
| Manager review | |
| Normalization | |
| Salary hike | |
| **Hike push date** | a date **and a time** |
| Publish | |

Three rules, all enforced server-side:

1. **every sub-period must fall inside the process period** — the
   wizard refuses otherwise, naming which one is outside
2. **only the process period is mandatory** — a blank sub-period
   means that activity is open for the whole process period
3. **missing a deadline locks the activity**, and the person may then
   request an extension

**A7 — The hike push date is a scheduled job, not a button.** At that
exact date and time, the approved hike writes a **salary revision**
onto the employee's record. That revision then appears by itself in
the pay run (L48 of `PAYROLL_SPEC.md`). Use Celery — `app/workers/`
already exists. Test that it fires and that it is idempotent if the
worker retries.

**A8 — Submit freezes most of it, but not Zoho's way (D6).**

| Frozen after Submit | Still editable |
|---|---|
| enabled modules | all date ranges |
| module weightages | publish configuration |
| rating type, scale, bands | the rating lock toggle |
| reviewer levels and approval path | **the roster, via Manage User** |
| normalization distribution | guideline document |
| multi-rater rules | cycle name and description |

The screen **warns in plain words before Submit** that the rest
cannot be changed afterwards.

**A9 — Manage User, then Start cycle.** Submit **saves**; it does not
start. Manage User shows the roster the criteria produced, and the
admin may **remove** people and **add** people the criteria missed,
overriding applicability. **Start cycle** is what goes live.

**A10 — The salary hike cycle (section 45).** A separate, shorter
wizard: name → period → applicability → straight to hike. No self
appraisal, no multi-rater, no manager review.

---

## PART B — THE SNAPSHOT RULE (section 55) — DO NOT GET THIS WRONG

**When a cycle is created from a template, every setting is COPIED
onto the cycle.** The cycle must never read the template live.

If it did, HR editing a template in March would silently change the
rules of a cycle that started in January — some people rated under
one set of rules, the rest under another.

**B1 — Store the resolved configuration on the cycle.**

**B2 — Test it:** create a cycle from a template, change the
template, assert the cycle is unchanged. This test is not optional.

**B3 — Reviewer levels are rules, resolved per employee at Start.**
The template says *level 1 = reporting manager, level 2 = department
head*. At Start, that resolves into **actual named reviewers per
employee**, stored on the cycle.

So two employees in one cycle have different reviewers. And **if an
employee's manager changes mid-cycle, the resolved reviewer stays**
unless an admin reassigns it deliberately. A half-written review does
not jump to a new person because of an org change. Test this too.

---

## PART C — THE THREE FORMS (section 22)

Three **different screens**. Not one with fields hidden.

**C1 — Self-appraisal.** Header: employee, cycle, deadline, the
guideline document, and an upload for a self-appraisal document.
Then **one section per enabled module in the configured order**, each
listing that employee's assigned KRAs, goals or competencies with a
rating control and a comment box, honouring: mandatory ratings,
mandatory comments, **rating removed entirely where configured
(comment only)**, the N/A option, and the minimum comment length.
Then review questions. Then custom sections. **Save as draft**, and
submit.

**C2 — Multi-rater form.** Same shape, limited to what the template
enabled for raters, plus the self-appraisal **if the template allows
it**. The rater sees **only the employee they are rating**.

**C3 — Manager's review.** Same shape, plus the employee's
self-appraisal (unless restriction 1 hides it until published), plus
the multi-rater input, plus the running Summary. A level-two reviewer
sees level one's review. The final reviewer gets **Submit for
Approval** when that is on, and a rejection **returns it to them to
redo** — the loop runs until approved.

**C4 — Hide the scores where configured.** The four advanced switches
from the template decide whether the appraisee, the raters and the
reviewers see the average.

---

## PART D — MULTI-RATER (sections 50, 51)

**D1 — A rater is assigned to a named employee, not to a cycle.**
Their screen lists **exactly the people they owe a review for** —
employee, cycle, deadline, status, a *Share feedback* control. Each
is separate work with its own status.

**D2 — Reach is enforced in the backend.** Peer-to-peer means same
level; 360 means anyone; and the reach setting (within department /
all in organization) bounds **both**. Filtering a dropdown is not
enforcement.

**D3 — Anonymity is two-level, and this differs from the source.**

1. the **admin decides whether anonymity is allowed at all**
2. if allowed, **each rater chooses** named or anonymous when
   submitting

An anonymous review is **not resolvable to a person by anyone** —
not the employee, not the manager, **not the admin**, not an export,
not an API response, not a notification, not a readable audit entry.

Implementation: store the rater id for integrity, but **never
serialise it out when `is_anonymous` is true** — handle it in the
schema layer so no endpoint can leak it by accident, and **add a test
asserting the field is absent from the response**.

Turning the admin switch off later **does not retroactively reveal**
names already submitted anonymously.

Defaults: anonymity **allowed**; the rater defaults to **named**.

---

## PART E — THE MANAGER DASHBOARD (section 52) — NEW

Nothing in the source material has this. A manager running appraisals
today is blind.

**Performance → Team**, scoped to **this manager's own reportees**:

- **cycle progress** — self-appraisals submitted, multi-rater reviews
  in, reviews I still owe, published
- **what is waiting on me** — reviews to write, multi-rater
  selections, hikes to propose, approvals. Each a count, each a link,
  **zero shown as zero**
- **overdue** — who missed which deadline, and whether they have
  requested an extension
- **my team's rating spread** — the distribution across bands, so a
  manager sees **before submitting** that they rated everyone
  "excellent"
- **per-employee strip** — one row each: self-appraisal status,
  multi-rater count, my review status, final score if published

Read-only; every figure clicks through.

**E1 — One component, scoped by permission.** A department head and a
second-level reviewer get the same dashboard over their own span.
`performance.*` at `team`, **never `org`**. Do not write three
screens.

---

## PART F — PERMISSIONS

Package 9A adds the seven performance capabilities. **Use them, do
not invent new ones:**

`performance.templates` · `performance.cycles` ·
`performance.assignment` · `performance.multirater` ·
`performance.normalization` · `performance.hike` ·
`performance.publish`

If 9A has not landed, add them yourself to
`app/core/permission_catalogue.py` with the same names, and say so in
your handoff so 9A does not duplicate them.

Wire every new route into `ROUTE_ACCESS` and the route-policy tests —
an unclassified performance route must fail the suite, as payroll
already does.

---

## PART G — THE SCREENS (section 57)

This package builds these, and **none of them is a stub**:

| # | Screen |
|---|---|
| 17 | Cycle list — state, population size, progress |
| 18 | Cycle wizard — ten steps |
| 19 | Manage User — the roster before Start |
| 20 | Running cycle monitor — progress, bottlenecks, who is late |
| 30 | Salary hike cycle wizard |
| 31 | **Manager performance dashboard** |
| 32 | My reviews to write — the queue with deadlines |
| 33 | Manager review form |
| 42 | Self-appraisal form |
| 43 | Multi-rater review form |

**The template wizard layout is not reused for the review forms.**
The wizard is for configuring; the forms are for doing the work.
Different jobs, different layouts.

Apply the standing screen bar: design-system primitives only,
designed loading/empty/error states, every popup complete, long lists
filterable and searchable, **and open each one in a browser**.

---

## RULES THAT APPLY TO EVERY LINE

- `company_id` from the verified JWT only
- money is `Decimal` with explicit `ROUND_HALF_UP`, never float
- services raise `AppError` subclasses, never `HTTPException`
- services own the commit; repositories never commit
- another tenant's resource returns **404, not 403**
- never log or return a secret
- every tenant table inherits `TenantBase` and gets its RLS policy in
  the **same** migration
- **Rule 13** — never display a score, average, weighted total or
  band the backend did not compute
- **Rule 14** — a control either does the thing or it is not rendered
- permission-driven rendering per A1 of `UI_REBUILD_SPEC.md`
- no heredocs, no `python -c`

---

## MUTATION TESTING

This package computes **scores and hike amounts** — money and numbers
people argue about. Run `mutmut` as prompt 9 Part G describes, on:

- the final-score calculation, including weightages, N/A exclusion
  and the include-modules-with-no-data switch
- the hike budget calculation
- the normalization distribution

For every surviving mutant: **kill it with a test, or say why it does
not matter.** Report killed / survived / what you did.

---

## WHAT DONE LOOKS LIKE

1. A cycle can be created from a template, from scratch, and as a
   hike-only cycle.
2. **Changing the template afterwards does not change the running
   cycle** — there is a test.
3. **An employee's manager changing mid-cycle does not move a review
   already assigned** — there is a test.
4. Period configuration refuses a sub-period outside the process
   period, naming it.
5. The hike push date fires as a scheduled job and writes a salary
   revision, which then appears in the pay run.
6. After Submit, the roster is still editable and the weightages are
   not.
7. An employee fills a self-appraisal; a rater sees only their
   assigned people; a manager sees the self-appraisal, the rater
   input and the Summary.
8. An anonymous rater **cannot be identified by the admin** — there
   is a test asserting the field is absent from the response.
9. A manager opens their dashboard and sees their team's progress,
   what they owe, who is overdue, and their own rating spread.
10. Isolation tests: another tenant's cycle, review, rater row and
    dashboard figure each return **404**.
11. The seven self-checks in `CC_OVERNIGHT_2.md` pass.

---

## S1 to S10 — THE STANDING RULES

Read S1 to S10 from `CC_PROMPT_09_PAYROLL_HOME.md` and follow them,
with these substitutions:

- **branch:** `feat/performance-10-cycle`
- **previous package:** 9, `feat/payroll-09-outcome`. Merged → cut
  from `origin/main`. Not merged → cut from package 9's branch and
  say so
- **next package:** 11 — performance methods. Built from
  `ROADMAP.md` section PACKAGE 11 and `PERFORMANCE_SPEC.md`
  sections 27–35 and 46–47, as `CC_OVERNIGHT_2.md` describes
- **commits:** four or five — the cycle backend, the wizard, the three
  forms, the manager dashboard

**S3a especially**, on resuming after your usage limit renews: work
out from the repository where you stopped, re-read `CONTINUE.md`,
`BLOCKERS.md`, `PACKAGE_LOG.md` and `ROADMAP.md`, treat anything
marked ANSWERED as an instruction, and open your first reply with
what is committed and what is left.

---

## ONE WARNING

This package is large. If you cannot finish it all to the bar in
Part G, finish **Parts A, B and C** — the cycle, the snapshot rule
and the three forms — push that, and leave Parts D to F in
`BLOCKERS.md` with exactly what remains.

A cycle that cannot be run is worth nothing. The forms are the
product.
