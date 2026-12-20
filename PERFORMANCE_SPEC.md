# Performance module — what Neha wants

Captured 16 Dec 2026 from Neha's walkthrough of Zoho People Plus.
This is the reference for EMS's performance build. It is not a
copy — it records which decisions have to exist and what each one
controls. More screens are coming; this file gets appended, not
rewritten.

**Nothing here is built yet.** EMS today has `PerformanceCycle`
(name, type, dates, status, two deadlines, group, rating scale),
`PerformanceCycleQuestion`, and a single `reviewers` column holding
self / manager / both. Everything below is beyond that.

---

## 1. The big shape

Performance splits into **evaluation methods** (what you are judged
on) and **review types** (who does the judging). A company turns
each on or off, and the enabled ones feed the final rating.

**Evaluation methods**
- **KRA** — areas of responsibility
- **Goals** — specific measurable targets
- **Skill Set** — abilities needed for the role
- **Competency** — knowledge, skills and attributes
- **Feedback** — ongoing, not tied to a cycle
- **Summary** — a questionnaire the reviewer answers, plus a final
  rating

KRA and Goals can be independent, or linked (**KRA vs Goals**,
where goals hang off KRAs). That is a four-way choice: KRA only,
Goals only, both independent, or linked.

**Review types**
- **Self review** — the employee assesses themselves
- **Multi-rater** — ratings from several people, who may be from
  other teams, other departments, or outside the reporting line
- **Manager review** — the reporting manager, as the final stage
- **Continuous review** — recurring reviews through the year

---

## 2. The appraisal template — the centre of the whole module

A company builds **named templates** and reuses them. Zoho ships
several (yearly with hike, yearly with self and multi-rater, yearly
with self and review). A template is a **seven-step wizard**:

1. **Basic details** — name, description, which review types are
   included, and whether normalization runs afterwards
2. **Self appraisal**
3. **Multi-rater**
4. **Manager review**
5. **Ratings**
6. **Normalization**
7. **Publish configuration**

Steps 3 and 6 appear only if turned on in step 1, so the wizard is
6 or 7 steps depending on the choice. **This is the screen EMS is
missing entirely.**

### Step 2 — Self appraisal
Per evaluation method (KRA, Goals, Competency), three switches:
on/off, **ratings**, **comments** — and for each, whether it is
**mandatory**. Separately, qualitative **review questions** with
comments and a mandatory flag. Option to upload a guideline
document for the employee.

### Step 3 — Multi-rater — *this answers "who can give multi-rate"*
Same per-method grid (ratings, comments, mandatory), plus:

- **Add reportees as raters by default** — on/off
- **Multi-rater review selected by**: either **Employee or
  Reporting Manager**, or **Reporting Manager only**. So who
  *picks* the raters is itself a setting.
- **Number of raters**: a minimum and a maximum (Zoho default 1–10)
- **Allow raters to view self appraisal** — on/off

### Step 4 — Manager review
Same per-method grid, plus **reviewer levels**:

- A reviewer source (**Reporting To**) and a depth (**Single
  Level**, or more)
- **Add reviewer level** — so a review can go up the chain more
  than one step. The screen shows the result as "1 Level(s) of
  Reporting To".
- **Enable review approval for only the final level review**

So the reviewer chain is **configured, not hardcoded to the direct
manager**.

### Step 5 — Ratings
- Rating type (stars, and others), allowed decimal places,
  whether **N/A** is an option
- **Named rating bands with ranges** — Outstanding 4.1–5.0,
  Excellent 3.1–4.0, Satisfactory 2.1–3.0, Needs Improvement
  1.1–2.0, Unsatisfactory 0.0–1.0. Names and ranges editable.
- **Restrict editing the calculated final rating** — by default
  the final rating is computed from the average but a reviewer can
  override it; this switch locks that.
- **Module weight** — *this answers "do different raters carry
  different weight"*: each evaluation method (Goals, KRA,
  Competency) gets a relative weight toward the overall rating.
- Advanced: round off score; **hide the final and average score
  from the appraisee**, from multi-raters, and from reviewers,
  independently; include modules with no data in the calculation;
  show a rating guideline on the review page.

The three "hide score from" switches are what answer **"does the
employee see who said what"** — it is a per-audience setting, not
one global rule.

### Step 6 — Normalization
Enter the **ideal rating distribution** as percentages across the
bands (Outstanding %, Excellent %, Satisfactory %, Needs
Improvement %, Unsatisfactory %). Ratings are then adjusted toward
that curve.

### Step 7 — Publish configuration
- Published **manually or automatically**
- Which outcomes are shared
- Who can share the results (administrator)
- Whether the employee can give feedback on their appraisal
  experience afterwards

---

## 3. Goals — three screens, not one

**General**
- Access permissions: a grid of employee-form field vs
  **View / Add / Edit / Delete**
- Weight (on/off) — to rank goal importance
- Archiving: on/off, and whether employees may archive **only
  their own** goals or **all** goals

**Goals setting** — the process of assigning goals
- **Period**: repeats (monthly etc.), and within the first N days
  of the period
- **Extension**: employees may request to extend the window
- **Applicability**: all users, or by **criteria**; plus
  applicable date of joining (until a date, or a from–to range)
- **Exemption**: add exceptions
- Switches: restrict employees from updating progress during the
  setting period; allow the reporting manager to set goals at any
  time; allow goal setting for new joiners immediately
- **Notifications** at a chosen time of day, sent on the start and
  end of the window

**Appraisal goals** — the goals that feed the appraisal
- A defined flow: employees are notified → they add, review and
  submit → if approval is on, goals go for approval, otherwise
  they are finalised → only submitted or approved goals appear in
  self and manager reviews
- If appraisal goals are not submitted, **the employee's appraisal
  pauses**
- Approval on/off, and a notification matrix (notify on event ×
  employee / others, each with its own email template)
- Which date types filter goals into the appraisal (created date,
  start date, completed on)

---

## 4. Feedback — continuous, separate from cycles

- **To whom can an employee give feedback**: anyone within their
  department, or anyone in the organization
- **Feedback system**: manager-on-reportee is always allowed;
  then two switches — **Peer-to-Peer** (same department or
  organization, but not people higher in the hierarchy) and
  **360 Degree** (anyone, managers and higher positions included)
- **Anonymous feedback** — on/off
- **Feedback categories** — editable list; Zoho ships Positive,
  Negative, Training, Observation, Reward
- **Request feedback** — lets someone ask another employee for
  feedback about a person

---

## 5. Skill Set

- **Access permissions**: a grid of **Employee (for self) /
  Reporting Manager / Department head** × **View / Tag / Upgrade /
  Delete**. This is where **department head** appears as a role of
  its own.
- Approval process when an employee tags or upgrades a skill level
- Upgrade requirements: mandate a supporting document, mandate a
  reason
- **Skill matrix** — all employees against all skills; which roles
  may see it
- **Skill levels** — numbered, each with a name and a colour,
  add more
- **Weight** — on/off; total weight of tagged skills must not
  exceed 100%
- **Potential** — derived from skill weight × level, banded
  (Low 0–40%, Medium 41–70%, High 71–100%), and used as the input
  to a **nine-box matrix**. If skill weighting is off, Potential
  and the nine-box disappear.

## 6. Competency

- **Weight** — on/off, same idea as skills
- Total weight of tagged competencies must not exceed 100%

## 7. Salary / Compensation — a separate service

Performance only links to it. Compensation itself covers salary
packages, salary revisions, reports and permissions, and is set up
with its own wizard: **base currency and currency format** →
**applicability** (which roles can see it) → **enable**, naming
compensation administrators.

Note for EMS: Zoho asks for the **home currency** at setup
(Neha's instance is on **AED**). This matches EMS's own rule that
nothing is hardcoded to one country.

---

## What this means for EMS

The four questions that were blocking `work_prompt_54` are now
answered:

| Question | Answer |
|---|---|
| Who rates besides the manager? | Multi-rater (peers, other teams, other departments, optionally reportees), plus a configurable **reviewer chain** that can go more than one level up. Department head is a distinct role in permissions. |
| Does the employee see who said what? | Configurable — scores can be hidden from the appraisee, from multi-raters and from reviewers independently; feedback can be anonymous. |
| Do raters carry different weight? | Yes — **module weight** per evaluation method, and weight within skills and competencies. |
| Who picks the raters? | A setting: **employee or reporting manager**, or **reporting manager only**, with a min and max rater count. |

**The appraisal template wizard is the single biggest missing
piece.** Almost every setting above lives inside it, and EMS has
no equivalent screen at all.

---

---

# Batch 2 — the rest of the configuration

## 8. Appraisal Review — the cycle-wide rules

- **Order of sections** — drag to reorder Custom Section, Goals,
  KRA, KRA vs Goals, Competency, Review Questions. The order is
  used in self-appraisal, multi-rater, the performance modules and
  review history.
- **Employee's feedback on appraisal** — editable options
  (Satisfied / Not Satisfied / Neutral), plus **reopen review**:
  conditions that automatically reopen a review.
- **Salary hike** — given as a **percentage or an amount**.
- **Multi-rater types** — a named list (Peers, Manager, Junior,
  Senior), each with a **disable decline rating** flag, and more
  can be added. These categories also control module access when
  building a cycle.
- **Normalization options** — enable a reason field, make the
  reason mandatory, allow declining the normalization
  acknowledgment.
- **Restrictions** — a block of switches, each a real rule:
  - don't show a completed self-review to the reviewer until the
    review is published
  - if the final reviewer's turn comes before other levels, end
    the process there and skip the remaining levels
  - stop reviewers being chosen as multi-raters
  - exclude employees on **notice period**
  - exclude employees on **probation**
  - hide multi-rater review status from employees
  - allow supporting documents when rating goals
  - allow module ratings inside a mail-merge template — with a
    warning that everyone in To, Cc and Bcc then sees the rating
- **Continuous-review-based appraisal cycle** — build a cycle from
  accumulated continuous-review scores.

## 9. Continuous Review — full configuration

Evaluation methods; include pending goals; frequency (monthly);
the review window (day of month → end day); enable employee self
review; **add reviewers** (Reporting To / Single Level, multi-level
as in the template); review period start plus N days; a manager
review guideline document; notifications (period start, pending
review, on end date, ratings published); applicability and
exemptions; restrictions (exclude notice period, exclude
probation); **evaluation type** — rating (numbers, range 0–5) and
comments; what outcomes are shared and who may share them.

## 10. Integration

- **Integrated learning** — LMS courses for the review period
  appear in the cycle, and the reviewer can suggest courses
- **Attendance and leave metrics** shown on the review page
- **OKR data** as a quantitative parameter in the cycle

## 11. Reports

- **Export restrictions** — admins only
- **Employee fields in the exported report** — pick extra fields
  from the employee form that aren't in the on-screen report
- **Nine-box matrix** — potential × performance, with all nine
  **category names renameable**: Rough Diamond, Future Star,
  Consistent Star, Inconsistent Player, Key Player, Current Star,
  Talent Risk, Solid Professional, High Professional

## 12. Rename Terms

Every module term is renameable, and renaming cascades to related
tabs: KRA, Goals, KRA vs Goals, Feedback, Skill Set, Competency,
Summary, Review Questions, Multi-Rater, Goalsheet, Hike, Salary
Hike, Proposed Hike, Allocated Hike, Custom Section.

## 13. E-Signature

E-signature for appraisal letters, configured when the cycle is
created.

## 14. Extend Service — the form builder

Forms (Self Appraisal, Performance Appraisal, Goals, Multi-Rater
Review) are **user-editable**, each through a 3-step builder:
**Customization → Access Control → Preview**.

- Basic field types: single line, multi line, email, url, number,
  decimal, dropdown, radio, date, date-time, image, file upload,
  gender, blood group, country, currency, decision box
- Advanced: lookup, multi-select, formula, phone, address, notes
- Form properties: name, label, description, custom validation,
  password protection, **allow saving as draft**, auto-numbering
- A new form is built from scratch **or cloned** from an existing
  one

## 15. Permissions — the deepest part

- **Performance administrators** — restrict the module to chosen
  admins
- **Custom admin** — Reporting Manager and **Department Head** are
  the built-in options; more come from lookup fields on the
  employee form
- **Normalization manager** — who may run normalization
- **Cycle deletion** — limit deleting cycles to chosen admins
- **Record permissions**, per form, per role, as a grid of
  View / Edit / Add / Delete against five data scopes:
  **No Data · My Data · Reportees' Data · Reportees + My Data ·
  All Data**
- **Field permissions** — per form, per role, per field, View and
  Edit separately
- Import/export permissions, tabular-section permissions
- Roles in this instance: Admin, Director, Manager, Team Incharge,
  Team member

## 16. Approvals

A generic approval builder per form: **Approval details → Criteria
→ Approvals → Messages**. Either configured approver levels, or
auto-approve / auto-reject. The message step is a full email
template (From, To, Cc, Bcc, Reply-To, subject, body, merge
fields, attachments).

---

# The gap — EMS measured against this

Checked 16 Dec against `app/modules/performance/`.

**EMS has 13 models and 39 routes.** It is not empty, and some of
it is good: goal approval flow, goal progress history, PIPs with
check-ins, and separation decisions — **Zoho showed none of those**.

What is missing:

| Area | EMS today |
|---|---|
| **Appraisal template** | Nothing. Cycles are configured one at a time; there is no reusable named template, so every cycle is set up from scratch. **Biggest single gap.** |
| **Multi-rater** | `ReviewerRole` has `peer`, with a code comment saying it is "not currently implemented in endpoints or UI". No rater selection, no rater count, no rater types. |
| **Reviewer levels** | None. One manager, one level. |
| **Rating bands** | `rating_scale` is a plain string. No named bands with ranges. |
| **Module weight** | None. |
| **Normalization** | None. |
| **KRA** | No model at all. |
| **Skill Set / Competency** | No models at all. |
| **Continuous review** | None. |
| **Nine-box / potential** | None. |
| **Section ordering** | None. |
| **Publish configuration** | None. Reviews have no publish step. |
| **Employee feedback on appraisal** | Manual reopen exists (`/reviews/{id}/reopen`); the feedback options and automatic reopen conditions do not. |
| **Salary hike** | No link from a review to a hike. |
| **Restrictions** | None of the nine switches. |
| **Rename terms** | None. |
| **Integration (LMS / attendance / OKR)** | None. |
| **E-signature** | None. |

**One piece of good news.** Zoho's five data scopes — No Data,
My Data, Reportees' Data, Reportees + My Data, All Data — are
almost exactly EMS's existing `PermissionScope`
(`own < team < department < location < company`) in
`app/core/permission_catalogue.py`. EMS already has the right
bones for the permissions half; they have simply never been
applied to performance. That part is wiring, not invention.

---

## How this should be built

Neha's instruction: **not more screens — more functionality**,
with configuration depth, on a proper sub-navbar, and **backend
and frontend together**, both solid.

This is more than one package. A sane order:

1. **Appraisal template + multi-rater + reviewer levels.** The
   template is the spine; nearly every other setting hangs off it.
   Multi-rater and reviewer levels are steps 3 and 4 of it.
2. **Ratings, module weight, normalization, publish.** Steps 5–7
   of the same wizard. Normalization needs the bands to exist.
3. **KRA, Skill Set, Competency** as evaluation methods, plus
   weights and the potential/nine-box that depends on them.
4. **Appraisal Review rules** — section order, restrictions,
   multi-rater types, employee feedback, salary hike.
5. **Continuous review.**
6. **Permissions applied to performance** using the catalogue that
   already exists.
7. **Rename terms, integration, e-signature, reports** — the
   polish layer.

Each one lands with its screens. None of them is "backend now,
frontend later".

## Still to capture

Automation (the fifth Performance tab) has not been sent yet.
Append it here when it arrives — do not rewrite this file.

---
---

# Batch 3 — from the video transcripts, 19 Dec 2026

Neha supplied three transcripts: *Primary evaluation methods*,
*Appraisal templates*, and *Appraisal process settings and
notifications*. They are clean and quotable, unlike the payroll one.

This batch does three things: **corrects the gap table above**, which
package 4 has overtaken; **adds the detail** the transcripts give that
the 16 Dec walkthrough did not; and **marks honestly** where I am
reasoning rather than quoting.

---

## 17. The gap table is now out of date

Package 4 (`feat/58-performance-templates`, merged in PR #179) built
most of the model layer. Measured again on 19 December:

| Area | 16 Dec | Now |
|---|---|---|
| Appraisal template | Nothing | **Built** — `AppraisalTemplate`, `AppraisalTemplateSection`, `AppraisalTemplateReviewerLevel`, `AppraisalTemplateWeight`, plus `TemplateWizard.tsx` and `AppraisalTemplatesPage` |
| Multi-rater | Comment saying not implemented | **Model built** — `MultiRaterType`, `ReviewRater`. No selection UI, no approval path |
| Reviewer levels | None | **Model built** — `AppraisalTemplateReviewerLevel`. Not wired to a review flow |
| Rating bands | Plain string | **Built** — `RatingBand` |
| Module weight | None | **Built** — `AppraisalTemplateWeight` |
| KRA | No model | **Built** — `PerformanceKRA` |
| Skill Set / Competency | No models | **Built** — `PerformanceSkill`, `PerformanceCompetency` |
| Nine-box / potential | None | **Model built** — `PotentialBand`. **No report** |
| Normalization | None | Still none |
| Section ordering | None | Section model exists; ordering UI does not |
| Publish configuration | None | Still none |
| Salary hike link | None | Still none |
| Restrictions | None | Still none |
| Rename terms | None | Still none |
| Continuous review | None | Still none |

**What this means.** The spine is in. What is missing now is almost
entirely **the parts people touch**: the cycle wizard, the three forms,
normalization, publish, and the nine-box report.

---

## 18. Rating versus non-rating — the dividing line

The clearest thing in the transcripts, and it was not in the 16 Dec
notes. The six methods split in two, and the split governs every
screen:

| Rating metrics | Non-rating metrics |
|---|---|
| KRA · Goals · Competency | Feedback · Skill Set · Summary |

An employee **can** be scored against the first three. They **cannot**
be scored against the other three. No screen may offer a rating
control against a non-rating method.

**Why the non-rating three exist at all:**

- **Feedback** — generic, employee to manager or peer, with **no
  effect on the appraisal score**. It exists for individual
  improvement. Say so on screen or people will assume it counts.
- **Skill Set** — exists for exactly two things: computing an
  employee's **potential**, and from that the **nine-box report**. If
  neither is wanted, leave it off.
- **Summary** — manager-only. Its stated purpose is the one Neha asked
  for: **when an employee's manager changes mid-year, the new manager
  reads the Summary and can still appraise fairly.** It must therefore
  attach to the employee and survive the manager change.

---

## 19. The appraisal template — the 8 steps, confirmed

Section 2 above has the shape right. The transcript confirms the step
count and adds detail. **Steps 6 and 7 appear only if that outcome was
chosen in step 1**, so a real template runs six to eight steps.

1. **Create** — name, description, how to assess (self / multi-rater /
   manager), outcome (normalization and/or salary hike).
   **Manager's review is on by default and cannot be deselected.**
2. **Self appraisal** — quantitative (the rating metrics, each
   individually switchable) and qualitative (review questions);
   ratings and comments each separately mandatory; **rating can be
   removed entirely, leaving comment only**; a guideline document the
   employee reads while filling the form.
3. **Multi-rater review** — who selects (manager, or manager and
   employee), min and max raters, **add reportees as raters by
   default**, **an approval process is mandatory when the employee may
   select**, anonymous raters, and whether raters see the
   self-appraisal.
4. **Manager's review** — reviewers by reporting level (**up to ten**),
   or department head, or a named employee, or a user-lookup field;
   levels stack; **review approval on the final level only**, which
   **loops** — a rejection returns to that reviewer to redo and
   resubmit.
5. **Ratings** — type (star / numbers / text / custom with min and
   max), decimal places (0 or 1), **N/A which excludes that metric
   from the score**, minimum comment length, the band scale
   (4.1–5 → Outstanding), **lock the rating** so the auto-filled word
   cannot be overwritten, **module weightage summing to 100**, and
   five advanced switches.
6. **Normalization** — the ideal distribution per band, summing to 100.
7. **Salary hike** — who proposes, optional approval, and
   **designation change as a proposal that does not update the
   employee master**.
8. **Publish configuration** — manual or automatic with a date and
   time; which outcomes are shared; who may publish; whether employee
   feedback is collected.

**Two details worth building carefully.**

**The lock (step 5).** By default the system fills the rating word from
the score, and a manager can overwrite it — a 3.5 shown as
*Outstanding*. That makes reports contradict themselves. The lock makes
the word unchangeable by anyone.

**Include modules with no data (step 5).** By default an employee with
no competencies mapped is scored `(KRA + Goals) ÷ 2`. Enabling this
scores them `÷ 3` with a zero in the third slot, which is almost never
what anyone wants. Default off, and show the arithmetic on screen.

---

## 20. Settings and restrictions — the five that matter

Section 8 above covers the cycle-wide rules. The transcript names the
restrictions precisely:

1. **Do not show the completed self-review to the reviewer until
   published** — the manager cannot see what the employee said about
   themselves until results are out
2. **Final reviewer short-circuit** — where the reporting manager and
   the department head are the same person, the review completes at
   level one rather than asking them twice
3. **Restrict reviewers from being chosen as multi-raters** — stops an
   employee picking their own reviewer as a peer
4. **Exclude employees serving notice period** — automatically
5. **Allow module ratings in mail-merge templates** — so an appraisal
   or salary-revision letter can carry the module-wise averages

**Reopen on feedback.** Where a cycle collects feedback, the employee
picks from three renameable options (default *Satisfied*, *Not
satisfied*, *Neutral*). The admin may set a **reopen rule per option** —
*not satisfied → extend the review two days* — which sends that one
employee back to the reviewer. Feedback without reopening is also
valid.

**Notifications** are pre-built workflows and email alerts for hike,
goals, self-appraisal, review and manager appraisal. Nothing to author;
only to switch on or off per company.

---

## 21. The appraisal cycle — RECONSTRUCTED, confirm before building

> **None of the three transcripts covers creating or running a cycle.**
> They cover the template and the settings. Neha has said several times
> she wants an **8-step cycle**. What follows is reasoning from the
> template, the existing `PerformanceCycle` model and the settings —
> not quotation.

| # | Step | How confident |
|---|---|---|
| 1 | Cycle details — name, type, period, template | high — every field exists on the model |
| 2 | Who is in it — group, department, location, minimum service months, notice-period exclusion | high — `group_id` and `min_service_months` exist |
| 3 | Timeline — self, multi-rater and manager deadlines | high — two deadline fields already exist |
| 4 | Metrics — confirm the KRAs, goals and competencies in scope | medium |
| 5 | Multi-rater selection, if the template enables it | medium |
| 6 | Normalization allocation, if enabled | medium |
| 7 | Hike budget — default percentage or amount per employee | medium |
| 8 | Review and launch | high |

**The cycle gate.** A cycle cannot launch until every step is complete,
and Launch stays disabled with the reason on hover. This is the same
pattern as the pay run's six-step gate (P1 in `PAYRUN_SPEC.md`) and
should be **the same component**, not a second implementation.

**A running cycle shows its own progress** — self-appraisals submitted,
multi-rater reviews in, manager reviews done, published — each a link
to the list behind it.

---

## 22. The three forms — structure firm, layout not shown

> Also not in the transcripts. The structure below follows from the
> template settings, which is solid ground. The layout does not.

**Self-appraisal.** Header with employee, cycle, deadline, the
guideline document, and an upload for a self-appraisal document. Then
one section per enabled module **in the configured order**, each
listing that employee's assigned KRAs, goals or competencies with a
rating control and a comment box, honouring the mandatory settings, the
N/A option and the minimum comment length. Then review questions. Then
custom sections. Save as draft; submit.

**Multi-rater.** The same shape, limited to what the template enabled
for raters, plus the self-appraisal if allowed. The rater sees only the
employee they are rating.

**Manager's review.** The same shape, plus the employee's
self-appraisal (unless restriction 1 hides it), plus the multi-rater
input, plus the running Summary. A level-two reviewer sees level one's
review. The final reviewer gets Submit for Approval if that is on.

Scores are shown or hidden on all three per the step-5 advanced
switches.

---

## 23. Normalization, hike, publish

**Normalization.** The admin sees actual distribution against ideal and
moves employees between bands. A reason is required if configured, and
**every change is audited with before, after, reason and actor** — the
same override contract as L5 in `PAYROLL_SPEC.md`. Reuse it.

**Hike.** The proposer allocates per employee within the cycle budget,
optionally proposing a designation change. Approval if configured.
**Nothing writes to the employee master here.** When the hike is
actioned it becomes a salary revision in payroll — and then appears in
the pay run by itself, per L48 of `PAYROLL_SPEC.md`. That is the
propagation rule, and performance must obey it too.

**Publish.** Manual or automatic. Publishing reveals exactly the
configured outcomes and nothing more.

---

## 24. What the organization sees

- **Performance dashboard** — does not exist. Cycle progress,
  distribution against ideal, completion by department, overdue
  reviewers, not-yet-published. Read-only; every figure clicks through.
- **Summaries** — `PerformanceSummariesPage` exists and must carry the
  manager's running record, visible to whoever manages that employee
  **now**.
- **Nine-box** — performance against potential, nine cells, each
  clicking through to its employees. `PotentialBand` exists; the report
  does not.
- **Reports** — rating distribution, module averages, completion, hike
  summary, normalization override log. All export to Excel.

---

## 25. Build order, revised for what package 4 already did

1. **The 8-step cycle wizard and its gate** — confirm section 21 first
2. **The three forms** — the screens people actually use
3. **Multi-rater selection and its approval path**
4. **Multi-level review with the approval loop**
5. **Normalization**
6. **Hike proposal and the handover to payroll**
7. **Publish, with per-outcome visibility**
8. **The nine-box report**
9. **The performance dashboard**
10. **Reopen-on-feedback automation**
11. **Rename terms applied throughout**

Steps 1 and 2 are the whole value. Everything after is refinement.

---

## 26. Open questions

- **Q1** — the 8 cycle steps (section 21). Screenshots of cycle
  creation settle it in one go. **This blocks the biggest piece of work
  in the module.**
- **Q2** — the three forms (section 22). Structure is firm; layout is
  not.
- **Q3** — does a published appraisal lock? Default: yes, reopening
  only through the feedback rule.
- **Q4** — does the hike flow straight into payroll as a salary
  revision, or does HR re-enter it? Assumed the former.
- **Q5** — PIP and separation already exist in the model and Zoho
  showed neither. In scope this round, or later?
- **Q6** — continuous review (section 9) is still unbuilt and
  unscheduled. Still wanted?

---
---

# Batch 4 — four more transcripts, 19 Dec 2026

Neha supplied four more: *Performance module user operations*,
*Skill set*, *Feedback, Summary & Review Questions*, and a fuller
*Appraisal templates*. These are the most useful yet, because they
cover **what people actually do**, not just configuration.

Batch 3 section 22 said the three forms were "structure firm, layout
not shown". That is now largely answered. Sections 27–35 below are
**quoted, not reconstructed.**

---

## 27. Admin operations — Operations → Performance

The admin's working area, with these tabs:

**User-specific operations.** Search an employee, open them, and see
everything about them in one place: the KRAs, goals, competencies and
skill sets assigned; feedback they have received; and the Summary their
manager has recorded. From here the admin can **assign** a new KRA,
goal or competency, and **give feedback** directly.

*This is the screen EMS most obviously lacks — one employee, all their
performance data, one page.*

**Methods.** Bulk-map KRAs, competencies and skill sets to employees.
Create review questions and summary questions.

**Appraisal.** Create an **appraisal cycle**. Create a **hike cycle** —
note these are two separate things. Plus **review extension** (section
35).

**Multi-rater review selection.** The admin picks multi-raters for an
employee: open the employee, choose users from a dropdown, add, submit.

**Continuous review**, with its own extension requests.

**Import.** Previous appraisal data, and KRA / competency / skill-set
mappings per employee.

**Export.** Appraisal cycle data, and module data (KRAs,
competencies, goals, skill sets).

**Goal.** Bulk-import goals to employees.

**KRA** and **Competency.** The list of what is assigned and to whom,
with a tag control to assign more.

**Multi-rater review.** Every multi-rater selection in the system,
listed.

---

## 28. What the employee sees

Performance in the left nav, with these tabs.

**My data** — everything about themselves:

| Section | What they can do |
|---|---|
| KRA | view; **tag their own** if the admin permits |
| Skill set | view; **tag** and **upgrade** if permitted (section 30) |
| Goals | view those assigned |
| Competency | view those assigned |
| Feedback | feedback received **and** feedback they gave |
| Appraisal data | add self-appraisal for the current cycle; see past cycles; **review history** = every published rating |

**Continuous review** — give their self-review, review others if they
are a reviewer, and see published results.

**Skillset matrix** — only if permitted (section 30).

**Approvals** — only if they are an approver. Covers four processes:
**KRA, multi-rater review selection, salary hike, and skill levels.**

---

## 29. The Appraisal tab is conditional — four conditions

**This is a rule worth building exactly.** The *Appraisal* tab is not
shown to everyone. It appears only if **any one** of these is true:

1. the employee is a **reviewer** in any appraisal cycle
2. the employee is a **hike appraiser**
3. the employee is selected as a **multi-rater** for someone
4. the employee has **permission to do multi-rater selection**

Inside it:

- **Appraisal view** — if they are a reviewer: open review → the list
  of people they must review → review each
- **Salary hike** — the people they must propose a hike for; fill in
  and submit for approval
- **Multi-rater review feedback** — where a selected rater gives their
  rating ("share feedback")
- **Multi-rater review selection** — if permitted

This is A1 of `UI_REBUILD_SPEC.md` in its purest form: a whole tab that
is **absent**, not disabled, unless one of four conditions holds.

---

## 30. Skill Set — the complete method

**Step 1 — the skill library.** Operations → Performance → Methods →
Skill set → Skill library. Add a skill manually (name, optional
description), or **bulk import** from a downloadable sample template
with two columns: skill name, description.

**Step 2 — assign skills**, by one of four criteria:

**domain · designation · department · designation + department**

A **domain** is a bifurcation of the library — if employees may pick
their own skills, they filter the library by domain. Tagging is: pick
the criterion → tag skill → pick the designation → pick the skill →
**enter a weightage** → save. Repeat per designation.

**Step 3 — the employee uses it.** My data → Skill set lists their
mapped skills with a **level** (1 to 4). To upgrade: three dots →
upgrade → **attach a supporting document** → **write a reason** →
upgrade. At level 4 the upgrade control is unavailable.

**Step 4 — potential is auto-calculated.** Upgrading a skill level
**recomputes the employee's potential percentage automatically** — the
transcript shows 63% becoming 65%. Potential plus the final appraisal
score produce the **nine-box matrix**.

**Step 5 — the skill set matrix report.** Filter employees by skill
name and skill level — *"show me everyone at level 4 in Java"*. Access
is permission-controlled.

### Skill set settings — Settings → Performance → Configuration

**Access permissions**, each distributed across **employee, reporting
manager, department head**:

| Permission | Meaning |
|---|---|
| **Tag** | may pick their own skills |
| **Upgrade** | may raise their own level |
| **Delete** | **downgrades** the level — 4 → 3 → 2 → 1; at level 1 the skill can be untagged. **It does not remove the skill from the system.** |

**Approvals.** If employees may tag or upgrade, an approval can be
required — the upgrade only takes effect once approved.

**Level upgrade.** Document mandatory, and/or reason mandatory.

**Skill matrix access.** Who may open the report.

**Level descriptions.** A text description per level, so "level 2"
means something.

**Weightage.** A weight per skill when assigned. Optionally capped so
all skills for a designation sum to 100%; with the cap off, they may
exceed 100%.

**Potential bands.** Map a potential range to a word — 0–30% = *no
potential* — with both the ranges and the terminology editable. This is
what `PotentialBand` in the model is for.

---

## 31. Feedback — the complete method

**Three feedback types**, enabled independently:

| Type | Who may give it |
|---|---|
| **Reporting manager feedback** | **on by default** — managers about their subordinates |
| **Peer to peer** | employees at the same level |
| **360 degree** | anyone in the organization |

**A separate permission bounds the reach**, and it bounds 360 degree
too: *anyone within the department* or *all in the organization*. So
360 degree plus department-only means anyone — but only inside their
department.

**Anonymous feedback** — the giver may hide their identity, if enabled.

**Feedback categories** — the giver must pick one before submitting.
Defaults are **positive**, **negative**, **observation**; each can be
edited or disabled, and new ones created.

**Feedback never affects the appraisal score.** It exists for
individual improvement.

---

## 32. Summary — the complete method

**How a manager writes one.** Performance → Team → click an employee →
Summary → Add summary.

**Two ways to add it:** write a summary directly and submit, or
**select a question first** and answer it. A setting makes question
selection **mandatory**; without it, a plain comment is enough.

**The question bank.** Operations → Performance → Methods → Summary
holds predefined summary questions. The admin can **disable**, **edit**
or **add** questions.

Summary tracks a subordinate's performance, achievements **and other
personal attributes**. It remains the thing that lets a new manager
appraise fairly after a mid-year handover.

---

## 33. Review questions — library and tagging

Generic questions answered during an appraisal **alongside** KRAs,
goals and competencies. **They never affect the rating or score.**

**Two steps:**

1. **Review questions library** — add the questions.
2. **Tag review questions** — choose the **review type** (self /
   multi-rater / manager), so **each review type can have a different
   set**. Questions can also be made specific to a **designation,
   department, role or location**.

When initiating a cycle, review questions can be made **mandatory**, so
employees cannot skip them.

---

## 34. Hike cycle is separate from appraisal cycle

Section 27 shows **Create appraisal cycle** and **Create hike cycle**
as two distinct actions. Batch 3 treated the hike as step 7 of the
template, which it is — but running the hike is its own cycle. Build
them as two cycles that reference each other, not one.

---

## 35. Review extension

When an employee misses the self-appraisal deadline, or a manager
misses the review deadline, **they can request an extension**. All such
requests collect under **Review extension** (appraisal) and a separate
one for continuous review. The admin reviews and **accepts or
rejects**.

This is a real workflow EMS has nothing for, and without it a missed
deadline simply blocks the cycle.

---

## 36. Build order — decided, not proposed

Neha has said she wants the work done rather than the options
discussed. This is the order. It does not need approving.

| # | What |
|---|---|
| **1** | The appraisal cycle wizard and its gate, plus the hike cycle (sections 21, 34) |
| **2** | The three forms — self, multi-rater, manager (section 22) |
| **3** | **Continuous review** — Neha confirmed 19 Dec it is wanted *sooner*, and it reuses the forms from step 2, so it is cheap here and expensive later |
| **4** | The per-employee admin page (section 27) and the employee's My data (section 28) |
| **5** | The conditional Appraisal tab with its four conditions (section 29) |
| **6** | Skill set end to end — library, tagging, levels, upgrade with approval, potential, the matrix report (section 30) |
| **7** | Feedback with its three types, reach, anonymity and categories (section 31) |
| **8** | Summary with its question bank (section 32) |
| **9** | Review questions — library and per-type tagging (section 33) |
| **10** | Multi-level review with the approval loop, normalization, publish |
| **11** | The nine-box report, the performance dashboard, review extension |

**One to five is the product.** Six to nine are each small and
self-contained. Ten and eleven are refinement.

---

## 37. What is still not covered

From the playlist Neha shared, these exist and I have not seen them:

| Video | Why it matters |
|---|---|
| **Appraisal & Salary Hike Cycle Creation** (13:13) | **The one real gap.** Section 21 stays a reconstruction until this is read |
| Zoho People Performance Management — Appraisal Cycle (5:09) | second view of the same thing |
| Addition of KRA (7:45) | how KRAs are created and assigned |
| Goal Addition and Settings (12:21) | goal creation, bulk import, access permissions |
| Continuous Review Process (7:26) | still entirely unspecified |
| Evaluation Process Flow | the end-to-end overview |

The first is worth more than the other five together.

---
---

# Batch 5 — the cycle, 19 Dec 2026

**Section 21 is no longer a reconstruction.** Neha supplied the
*Appraisal cycle creation* transcript, plus partial text for KRA
addition and Goal addition. Everything below is quoted.

---

## 38. Your "8 steps" was right — here is why

The cycle has **ten possible steps, and two of them are conditional**
on what the template chose as its outcome. With neither normalization
nor salary hike enabled, the count is exactly **eight**:

| # | Step | Present when |
|---|---|---|
| 1 | Basic details | always |
| 2 | Applicability | always |
| 3 | Self appraisal | always |
| 4 | Multi-rater review | always |
| 5 | Manager's review | always |
| 6 | Ratings | always |
| 7 | *Normalization* | **only if the template enabled it** |
| 8 | *Salary hike* | **only if the template enabled it** |
| 9 | Publish settings | always |
| 10 | Period configuration | always |

Eight when both outcomes are off; ten when both are on. That matches
what Neha has been saying all along.

**Where it lives.** Operations → Performance → Appraisal → Appraisal
cycle → **Add appraisal cycle**.

**The first choice, before step 1:** build the cycle **from scratch**,
or **start from a saved template**. Both must work.

---

## 39. Step 1 — Basic details

- **Name** of the appraisal
- **Appraisal cycle period** — start and end date. This is the period
  being *evaluated*, and **it may be in the past**. The transcript's
  example evaluates 1 Jan 2023 – 31 Dec 2023 while actually running the
  process in August 2024.
- **Additional note** — optional description
- **Guideline document** — attached here, for employees to read before
  submitting

---

## 40. Step 2 — Applicability

Who is in this cycle. Built from criteria, with an **Add criteria**
button for more:

**date of joining · employee type · designation · location · role ·
any custom date field on the employee form**

The custom date field is genuinely open — the transcript's own example
is a wedding anniversary date. So applicability reads the employee form
dynamically; it is not a fixed list of filters.

**Salary currency is mandatory when salary hike is included.** The
wizard refuses to proceed without it. This matters for EMS because it
is multi-country: a cycle spanning two currencies needs this settled up
front.

---

## 41. Steps 3 to 9 — pre-filled from the template

Self appraisal, multi-rater review, manager's review, ratings,
normalization, hike and publish settings are **all auto-populated from
the chosen template**.

**The rule that matters:** the admin may change any of them here, and
**the change applies to this cycle only. The template is unchanged.**

**Step 8, hike, is the one that needs real input.** The admin enters a
**default hike percentage** — say 30% — which every employee in the
cycle receives, and the hike appraiser then adjusts per person. The
moment the percentage is entered, a **salary budget** computes itself:

- total salary of everyone in the cycle
- total hike amount
- estimated total salary after the hike

All three are backend-computed (Rule 13), and they require employee
salaries to be present in the performance module.

---

## 42. Step 10 — Period configuration, the real work

Not one date range but **eight**, and they nest.

| Period | What it bounds |
|---|---|
| **Process period** | **Mandatory.** The actual calendar window in which the whole process runs. Everything else sits inside it |
| Self appraisal period | when employees may submit |
| Multi-rater **selection** period | when raters must be chosen |
| Multi-rater **feedback** period | when chosen raters must submit |
| Manager review period | when reviewers must complete |
| Normalization period | when the admin normalizes |
| Salary hike period | when the appraiser proposes hikes |
| **Hike push date** | a **date and time** — see below |
| Publish period | when results are published |

**Three rules:**

1. **Every sub-period must sit inside the process period.** Nothing may
   start before it or end after it. The wizard must refuse otherwise.
2. **Only the process period is mandatory.** Leave the self-appraisal,
   selection or feedback period blank and that activity is simply open
   for the whole process period.
3. **Missing a deadline locks the activity** — the option disappears.
   The person may then **request an extension** (section 35), which is
   why review extension exists.

**The hike push date is special.** It is a date *and a time* — the
transcript's example is 29 August at 10 am. At exactly that moment the
approved hike is written into the employee's salary record in the
performance module as a **salary revision**. This is a scheduled job,
not a button, and it is the handover point into payroll: that revision
is what then appears by itself in the pay run (L48 of
`PAYROLL_SPEC.md`).

---

## 43. Submit locks almost everything — build this exactly

Once the admin clicks **Submit**, **nothing can be changed afterwards
except three things**:

1. **the date ranges** in period configuration
2. **publish configuration** — specifically *what outcomes should be
   shared*
3. **the rating lock** toggle — it may be turned on or off later

Everything else — applicability, the modules, the weightages, the
reviewer levels, the hike percentage — is **frozen**.

The screen must warn before Submit, in plain words, that this is the
last chance to change the rest. Getting this wrong means a company
discovers a mistake in week two of a year-long cycle with no way back.

---

## 44. Manage User, then Start cycle

Submitting **saves** the cycle. It does not start it. Two things
happen next.

**Manage User.** The list of employees generated by the applicability
conditions (step 2). The admin may:

- **remove** employees the conditions pulled in
- **add** employees the conditions missed, **overriding applicability**

So applicability is a starting point, not a verdict. The final roster
is explicit and editable.

**Start cycle.** This is what actually initiates the process in the
organization. Until it is pressed, nothing is live.

*This is the same two-stage pattern as the pay run — Preview, then
Finalize. Use the same component.*

---

## 45. The salary hike cycle — separate and much shorter

Operations → Performance → Appraisal → **Add salary hike**. For when a
company wants to process a hike **without running an appraisal at
all**.

Steps: name → period being evaluated → applicability → **straight to
the hike section**. No self appraisal, no multi-rater review, no
manager review.

Confirms section 34: two cycle types, sharing applicability, periods
and the hike mechanism, differing in everything else.

---

## 46. KRA — how they are created

Operations → Performance → **Methods** → KRA → **KRA library**.

- **Add KRA** manually — title (the KRA name) plus an optional
  description → Save
- or **bulk import** — three dots → import → **download sample
  template**, which has exactly two columns, **KRA name** and
  **description** → fill → upload

Same shape as the skill library (section 30). **Build one library
component and reuse it for KRA, Skill set and Competency** — all three
are a named list with a description and a bulk import.

---

## 47. Goals — how they are created

Operations → Performance → **Goals**. Manually via **Tag goal**:

| Field | Note |
|---|---|
| Goal assigned to | pick the employee |
| Goal name | |
| Start and end date | the window to achieve it |
| Priority | low · medium · high |
| Description | optional |
| Weightage | |
| **Progress** | **left empty at creation** — the employee updates it later |

Progress is the employee's to maintain, which is why `PerformanceGoal`
and `PerformanceGoalProgressHistory` already exist in EMS and are among
the better-built parts of the module.

*The transcript Neha sent is cut off before the bulk-import half and
the goal settings.*

---

## 48. Build order — unchanged, now with no guesswork in step 1

The order in section 36 stands. The difference is that **step 1 is now
fully specified**: ten steps with two conditional, the nested period
configuration, the submit lock, Manage User, Start cycle, and the
separate hike cycle.

Nothing in the cycle is reconstruction any more.

---

## 49. What is still thin

| Topic | State |
|---|---|
| **Continuous review** | Only the opening sentence — *periodically evaluate performance and give real-time feedback so employees can correct course before the next cycle.* The whole method is unknown |
| **Goals** | Creation is clear; the bulk import and the goal settings are cut off |
| **Evaluation process flow** | The end-to-end overview, not yet seen |

Continuous review is the only real gap left in performance. Everything
else is enough to build from.

---
---

# Batch 6 — Neha's own rules, 19 Dec 2026

These are **Neha's business decisions**, not the videos'. Where they
differ from the source material, **Neha's rule wins** and the
difference is marked.

---

## 50. Multi-rater — who rates whom

**A rater is assigned to a specific employee, not to a cycle.** When
someone is selected as a multi-rater, they owe a review for **that
named employee**, and only that one. The same person may be a rater
for several employees, and each is a separate piece of work with its
own status.

**The rater's own screen** (the Appraisal tab, section 29) lists
**exactly the employees they must rate** — not the whole cycle, not
their department. Each row: employee, cycle, deadline, status, and a
*Share feedback* control. Nothing else is reachable from there.

**The three reach settings interact.** Section 31's feedback types
and the multi-rater selection rules are different mechanisms, and
both are bounded by the same reach setting:

| Setting | Who can be picked as a rater |
|---|---|
| **Peer to peer** | people at the same level as the employee |
| **360 degree** | anyone in the organization |
| **Reach: within department** | bounds both of the above to the department |
| **Reach: all in organization** | no bound |

So *360 degree* plus *within department* means anyone — but only
inside that department. The reach setting is the outer limit and is
applied **in the backend**, not by filtering a dropdown.

## 51. Anonymity is two-level — this differs from the source

**The video has one switch:** raters picked by the reporting manager
are shown as anonymous, decided entirely by the admin.

**Neha's rule is two steps:**

1. **The admin decides whether anonymity is allowed at all.** If the
   admin turns it off, every rater is named, and no one can hide.
2. **If the admin allows it, each rater chooses for themselves** —
   when submitting, they pick *show my name* or *stay anonymous*.

So the admin grants the permission; the individual exercises it.

**Build rules:**

- the rater's choice is stored on **their** review record, not on the
  cycle
- a rater who chose anonymous is **never** resolvable to a name
  anywhere the employee can reach — not in the published outcome, not
  in an export, not in an API response, not in a notification
- the admin may see **that** a review exists and its rating, and
  **must not** see who wrote it either, if the point of anonymity is
  to be real. If Neha wants admin-visible anonymity instead, that is
  a one-line change, but the default is genuinely anonymous
- turning the admin switch **off** later does not retroactively
  reveal names already submitted anonymously
- default: anonymity **allowed**, rater defaults to **named**

## 52. The manager needs a dashboard — this is new

Nothing in the videos covers it and nothing in EMS has it. A manager
running appraisals for a team is flying blind today.

**Performance → Team**, for the manager's own reportees:

- **cycle progress** — how many of my team have submitted their
  self-appraisal, how many multi-rater reviews are in, how many
  reviews I still owe, how many are published
- **what is waiting on me** — reviews to write, multi-rater
  selections to make, hikes to propose, approvals to action. Each a
  count, each a link, zero shown as zero
- **overdue** — who has missed which deadline, and whether they have
  requested an extension (section 35)
- **my team's rating spread** — the distribution across bands, so a
  manager can see before submitting that they rated everyone
  "excellent"
- **per-employee strip** — one row each: self-appraisal status,
  multi-rater count, my review status, final score if published

Read-only. Every figure clicks through. Scoped to **this manager's
reportees only** — `performance.*` at `team`, never `org`.

**The same shape exists one level up.** Anyone who takes reports of
their employees — a department head, a second-level reviewer — gets
the same dashboard over their own span. One component, scoped by the
permission, not three screens.

## 53. The same for projects

Neha asked for this explicitly. A project manager, and anyone who
takes reports of their people, needs the equivalent in Projects:

- my team's tasks by status and by person
- who is overloaded and who has capacity — this is the resource
  utilization view (N49 of `PROJECTS_SPEC.md`), surfaced to the
  manager rather than buried in reports
- overdue work, and what is blocked
- my approvals — timesheets to approve, with the count

Same rule: one component, scoped by permission.

## 54. Screens — the standing instruction

Neha's words: build **as many screens as the work needs, not one**.
We are not copying anyone — the functionality is understood, so the
layout is ours to get right.

**The bar for every screen in packages 10 to 16:**

- **design-system primitives only** — `frontend/src/shared/ui/`. No
  inline styles, no raw colours, no one-off spacing. A missing
  primitive is added there, not worked around
- **loading, empty and error states are designed**, not afterthoughts.
  An empty state says what would appear and how to get it
- **one job per screen.** If a screen is doing two jobs, it is two
  screens. Splitting is correct, not lazy
- **the admin's screen, the manager's screen and the employee's
  screen are different screens** — this is A1 of
  `UI_REBUILD_SPEC.md`. Never one screen with controls hidden
- **every popup and form is finished** — title, close control, escape
  key, focus on the first field, consistent button order, errors on
  the field and not only at the top
- **long lists are usable** — filter, sort, search, saved views, bulk
  select, and a sensible page size
- **open it in a browser before calling it done.** vitest passing is
  not the same as a screen working

**The template screen and the running screen are different things.**
The admin creates an appraisal template; that is one screen, a
wizard. What a manager and an employee then see during a live cycle
is a different screen built for doing the work, not for
configuration. Do not reuse the wizard layout for the review forms.

---

## 55. Template and cycle are two separate objects — never merge them

Confirmed by Neha, 19 December. This is the rule the whole module
hangs on, so it is written out in full.

| | **Appraisal template** | **Appraisal cycle** |
|---|---|---|
| What it is | a reusable definition of a process | one actual run of that process |
| Where it lives | Settings → Performance → Configuration | Operations → Performance → Appraisal |
| Steps | 8 (section 19) | 10, two conditional (section 38) |
| How many | a company keeps several | one per period, per population |
| Who creates it | admin, **or HR if the admin grants it** | admin, or HR with the same grant |
| Lifespan | permanent until deleted | starts, runs, closes |

**55.1 — The cycle takes a snapshot, not a live link.** When a cycle
is created from a template, every setting is **copied onto the
cycle**. Editing the template afterwards **does not change a running
cycle**, and editing the cycle does not change the template
(section 41 already says the second half; this says the first).

**This is the trap.** If the cycle read the template live, HR editing
a template in March would silently change the rules of a cycle that
started in January — people already rated under one set of rules,
the rest under another. Store the resolved configuration on the
cycle row. Test it: create a cycle, change the template, assert the
cycle is unchanged.

**55.2 — Who may create a template.** `performance.templates` at
`configure`. Admin has it by default and may grant it to HR. This is
the same `operate` versus `configure` split as payroll (D1): one HR
user runs cycles, another configures templates, and a company may
give both to one person or split them.

**55.3 — Reviewer levels are chosen in the template, resolved in the
cycle.** The template says *level 1 = reporting manager, level 2 =
department head* — a **rule**, not a list of people. When the cycle
starts, that rule is **resolved per employee** into actual named
reviewers, and those names are stored on the cycle.

So two employees in the same cycle, under the same template, have
different reviewers — their own manager, their own department head.
And if an employee's manager changes mid-cycle, the reviewer already
resolved **stays**, unless an admin reassigns it deliberately. A
review half-written does not jump to a new person because of an org
change.

**55.4 — The same pattern for everything the template decides:**
multi-rater rules, rating scale, weightages, normalization bands,
hike settings, publish configuration. Defined as rules on the
template, resolved and frozen onto the cycle at Start.

---

## 56. Anonymity — the admin cannot see the name either

Confirmed by Neha, 19 December: **yes, hide it from the admin too.**

So, in full: the admin decides whether anonymity is **allowed**. If
it is, each rater chooses **named** or **anonymous** when submitting.
A review submitted anonymously is **not resolvable to a person by
anyone** — not the employee, not the manager, not the admin, not an
export, not an API response, not a notification, not an audit entry
the admin can read.

The row exists, the rating counts, the comment is shown. The name is
gone.

**Two implementation notes:**

- store the rater id on the row for integrity, but **never** serialise
  it out when `is_anonymous` is true — handle this in the schema
  layer so no endpoint can leak it by accident, and add a test that
  asserts the field is absent from the response
- the audit entry records *that* an anonymous review was submitted
  for employee X at time T. It does not record who

---

## 57. The screens — the full list

Neha asked for my own thinking here, and said explicitly: **do not
minimise.** Build the screens the work needs.

This is roughly forty screens across three audiences. That is not
excessive for a performance module — it is what the functionality in
sections 1 to 56 actually requires. Several are small.

### Admin and HR

| # | Screen | Note |
|---|---|---|
| 1 | Performance settings home | the configuration hub; every item below reachable from it |
| 2 | Primary evaluation methods | the six, with the KRA/Goals mode preview (M12) |
| 3 | Appraisal template list | with duplicate, archive, and "used by N cycles" |
| 4 | Template wizard | 8 steps (section 19) |
| 5 | Appraisal review settings | section order, restrictions, reopen rules (section 20) |
| 6 | Rename terms | |
| 7 | Notifications | enable/disable the pre-built set |
| 8 | KRA library | list + bulk import |
| 9 | Skill library | list + bulk import |
| 10 | Skill tagging | by domain / designation / department / both, with weightage |
| 11 | Skill set settings | permissions, approvals, levels, potential bands (section 30) |
| 12 | Competency library | list + bulk import |
| 13 | Review questions library | |
| 14 | Review question tagging | per review type, per designation/department/role/location |
| 15 | Summary questions | |
| 16 | Feedback settings | types, reach, anonymity, categories (section 31) |
| 17 | Cycle list | with state, population size, progress |
| 18 | Cycle wizard | 10 steps (section 38) |
| 19 | Manage users | the roster, before Start (section 44) |
| 20 | Running cycle monitor | progress, bottlenecks, who is late |
| 21 | Normalization workbench | actual against ideal, drag between bands, reason capture |
| 22 | Hike allocation | budget, per-employee, approval state |
| 23 | Publish | what, to whom, when |
| 24 | Review extension queue | accept/reject (section 35) |
| 25 | Multi-rater selection (admin) | per employee |
| 26 | Per-employee performance page | **everything about one person in one place** (section 27) |
| 27 | Nine-box matrix | clickable cells |
| 28 | Org performance dashboard | distribution, completion, overdue |
| 29 | Reports | distribution, module averages, completion, hike summary, override log |
| 30 | Salary hike cycle wizard | the shorter one (section 45) |

### Manager, and anyone with reports

| # | Screen | Note |
|---|---|---|
| 31 | Manager performance dashboard | section 52 — the new one |
| 32 | My reviews to write | the queue, with deadlines |
| 33 | Manager review form | section 22 |
| 34 | Team goals and KRAs | view, assign, approve |
| 35 | Write a summary | section 32, with the question picker |
| 36 | Team hike proposal | within budget, with designation change |
| 37 | Multi-rater selection for my team | |
| 38 | My approvals | KRA, multi-rater, hike, skill levels (section 28) |

### Employee

| # | Screen | Note |
|---|---|---|
| 39 | My performance home | the tabs of section 28 |
| 40 | My KRAs / goals / competencies | view, and tag if permitted |
| 41 | My skills | with the upgrade flow — document, reason, approval |
| 42 | Self-appraisal form | section 22 |
| 43 | Multi-rater review form | only when selected, section 29 |
| 44 | My appraisal history | past cycles and published ratings |
| 45 | Feedback | given and received, with categories |
| 46 | Continuous review | self-review and published results |
| 47 | Skill set matrix | if permitted |

**Grouping for build:** packages 10 and 11 do not do all forty.
Package 10 takes the cycle, the three forms, and the manager
dashboard — screens 17 to 20, 31 to 33, 42, 43. Package 11 takes the
libraries, skills, feedback, summary, review questions and continuous
review. The rest follow, and `ROADMAP.md` will be updated as each
lands.

**None of these is a stub.** A screen that renders a heading and an
empty table is not built. If a screen cannot be finished in its
package, it does not go in that package.
