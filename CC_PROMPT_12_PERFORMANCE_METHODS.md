# PACKAGE 12 — PERFORMANCE, THE REST

Read this whole file before you touch anything.

Package 4 built the appraisal **template**. Package 10 built the
**cycle** and the three forms. This package builds everything else the
performance module needs to be a real product: continuous review, the
per-employee page, skills, feedback, summaries, question banks, and
the libraries.

**Spec:** `PERFORMANCE_SPEC.md` sections **27–35** and **46–47**.
`DECISIONS.md` **D9** (continuous review — Neha confirmed "yes, and
sooner"). **Settled. Do not redesign.**

**Branch: `feat/performance-12-methods`**

**This package must also fill settings box 12 (Performance).** See the
last section. It is not finished without it.

---

## BEFORE YOU START

Read `PACKAGE_LOG.md`, then `app/modules/performance/models.py` —
27 model classes already exist. Read package 10's handoff note for
what it left behind.

**Shared components you must reuse, not rebuild:**

| Component | From | Use it for |
|---|---|---|
| **The library component** | **build it here, in Part E, then use it three times** | KRA, skill set, competency are the same shape |
| `StepGate.tsx` | 8 | any staged flow here |
| `OverrideField.tsx` | 8 | skill level changes, potential adjustments |
| `ImportWizard.tsx` | 8 | every bulk upload in this package |
| `SavedViews` | 1–3 | the skill matrix, the per-employee lists |
| `Can`, `useCan`, `useCanEdit`, `PageHeader`, `Drawer` | 1–3 | as usual |
| The settings engine | **11** | every configurable behaviour here |

---

## PART A — CONTINUOUS REVIEW (D9, section 34)

Neha asked for this explicitly and said "sooner". It comes first.

A continuous review is a **recurring, lightweight check-in** against
the goals and KRAs a person has **right now** — not a frozen snapshot
like the appraisal cycle.

- recurring period, configurable: weekly, fortnightly, monthly,
  quarterly, or a custom interval
- the employee self-reviews against their **current** goals and KRAs
- the reviewer responds
- publishing is **optional** — a company may run these privately
- it has its own extension requests, same shape as section 35
- it **reuses the three forms from package 10**. Building a fourth
  form is a defect

**The difference from the appraisal cycle, and do not get this wrong:**
the appraisal cycle snapshots the template at Submit (package 10
Part B). Continuous review does **not** snapshot — it reads live. A
goal added today appears in today's check-in. That is the whole point
of it.

---

## PART B — THE PER-EMPLOYEE ADMIN PAGE (section 27)

One page, one person, everything about their performance: KRAs, goals,
competencies, skills, feedback, summaries, past ratings.

- assign controls on the page itself — assign a KRA, a goal, a
  competency without leaving
- history per item: who assigned it, when, what changed
- an admin or HR with scope sees anyone; a manager sees their chain
  only; **a person outside the chain gets 404, not 403**

---

## PART C — THE EMPLOYEE'S MY DATA (section 28)

The same information, from the employee's side, read-mostly. What they
may edit is a setting (box 12), not a hardcoded list.

**The conditional Appraisal tab (section 29)** — four conditions. When
they are not met the tab is **absent, not disabled** (Rule 14). Write
a test asserting the tab does not render, not that it renders
disabled.

---

## PART D — SKILL SET, END TO END (section 30)

The largest single piece here.

1. **The library** — named skills with descriptions, bulk import
2. **Tagging by four criteria** — designation, department, role,
   location. A skill reaches a person through any of them
3. **Levels 1 to 4**, defined per company
4. **Upgrade with a document and a reason**, going through approval
5. **Potential auto-recalculates** when a skill level changes. This is
   a computed figure — Rule 13, the backend computes it, the screen
   never does
6. **The skill matrix report** — people down, skills across, level in
   the cell. `SavedViews` applies
7. **"Delete means downgrade"** — removing a skill from a person does
   not erase history, it records a downgrade with a reason. There is a
   test for this

---

## PART E — THE LIBRARY COMPONENT (sections 30, 46, 47)

KRA, skill set and competency are **the same shape**: a named list,
each item with a description, bulk import, tagging, and assignment.

**Build one component. Use it three times.** Three near-identical
implementations is the defect this part exists to prevent. If you find
yourself copying the KRA library file to make the competency library,
stop.

Sections 46 and 47 are the KRA and goal libraries. Same component.

---

## PART F — FEEDBACK (section 31)

- **three types**, per the spec
- **the reach setting bounds even 360.** A company that limits feedback
  reach to the department means 360 stays inside the department. The
  setting wins over the review type — test this
- **anonymity**: admin allows it, then each cycle chooses. An
  anonymous giver **cannot be identified by the admin** — a test
  asserts the field is absent from the response, not merely hidden in
  the UI
- mandatory categories, configurable

---

## PART G — SUMMARY AND QUESTIONS (sections 32, 33)

- **Summary** (32) with its question bank
- **Review questions** (33): a library first, then tagging **per review
  type and per designation, department, role and location** — the same
  four criteria as skills. Reuse that tagging code, do not write it
  twice
- **Review extension** (35) — request, approve, new deadline, audit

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
- **Rule 13** — never display a score, level, potential or average the
  backend did not compute
- **Rule 14** — a control either does the thing or it is not rendered
- permission-driven rendering per A1 of `UI_REBUILD_SPEC.md`
- no heredocs, no `python -c`

---

## MUTATION TESTING

This package computes **potential** and **skill levels** — figures
that decide promotions. Run `mutmut` as prompt 9 Part G describes, on:

- the potential recalculation when a skill level changes
- the four-criteria tagging resolution (which skills reach which
  person)
- the feedback reach bound, including the 360 case

For every surviving mutant: **kill it with a test, or say why it does
not matter.** Report killed / survived / what you did.

---

## WHAT DONE LOOKS LIKE

1. A continuous review runs on its recurring period and reads **live**
   goals and KRAs — there is a test proving a goal added mid-period
   appears.
2. The three forms from package 10 are reused. There is no fourth form
   component.
3. The per-employee page assigns a KRA, a goal and a competency
   without navigating away.
4. The Appraisal tab is **absent** when its four conditions are unmet
   — the test asserts absence.
5. A skill upgrade with a document goes through approval and
   **potential recalculates** server-side.
6. Deleting a skill from a person records a downgrade with a reason;
   history survives.
7. **One library component serves KRA, skill set and competency.**
   A grep shows one implementation, not three.
8. The feedback reach setting bounds a 360 review — there is a test.
9. An anonymous feedback giver cannot be identified by an admin — the
   test asserts the field is **absent from the response**.
10. Isolation tests: another tenant's skill, feedback, summary,
    question and continuous review each return **404**.
11. **Settings box 12 is filled** — see below.
12. The seven self-checks in `CC_OVERNIGHT_2.md` pass.

---

## SETTINGS BOX 12 — PERFORMANCE (NOT OPTIONAL)

Per `SETTINGS_SPEC.md` Part J, this package fills box 12. Pages:
**Cycles · Rating scales · Goals and KRA · Competencies · Reviewers and
anonymity · Normalization and calibration.**

The module has 27 model classes and **zero settings** today. At
minimum, add:

- who may create a template and who may run a cycle, as **separate**
  permissions (Neha asked for this directly)
- rating scale definitions and bands
- weightage rules, and whether weights must total 100
- goal approval chain
- self-review mandatory or not
- reviewer levels, one to ten
- 360 participation rules
- **anonymity — admin allows it, then each cycle chooses**
- normalization method, and whether it is on
- calibration committee
- who sees the final rating, and when
- continuous review default period

Follow **S65–S69**: full realistic range of choices, a custom value
where sensible, each choice's consequence named in plain words, and a
real three-way where it is three-way.

Record in `PACKAGE_LOG.md` how many settings you added and which
candidates you rejected, with reasons (**S6, S73**).

---

## S1 to S10 — THE STANDING RULES

Read S1 to S10 from `CC_PROMPT_09_PAYROLL_HOME.md` and follow them,
with these substitutions:

- **branch:** `feat/performance-12-methods`
- **previous package:** 11, `feat/settings-11-engine`. Merged → cut
  from `origin/main`. Not merged → cut from package 11's branch and
  say so
- **next package:** 13 — projects pass 1. Built from `ROADMAP.md` and
  `PROJECTS_SPEC.md` N1–N28, N35–N39, N52, as `CC_OVERNIGHT_2.md`
  describes
- **commits:** four or five — continuous review, the per-employee and
  My data pages, skills, the library component, feedback and questions

**S3a especially**, on resuming after your usage limit renews.

---

## ONE WARNING

This package is large. If you cannot finish it all, finish **Parts A,
D and E** — continuous review, skills, and the one library component
— push that, and leave the rest in `BLOCKERS.md` with exactly what
remains.

Part E is the one that gets skipped under time pressure, and skipping
it leaves three copies of the same code for packages 13 to 22 to trip
over. Build the component once, even if you build less on top of it.
