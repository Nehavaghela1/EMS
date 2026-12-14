# work_prompt_26 — Performance: cycles and a question bank

`PerformanceCycle`, `PerformanceGoal`, `PerformanceReview`,
`PerformanceSummary` and `PerformancePIP` all exist. What does
not exist anywhere in `app/modules/performance/` is a **question**.

So every company reviews people with whatever is hardcoded. No
company can ask its own questions, and the owner has nothing to
configure.

## Build

### Question bank

A tenant table: text, competency group, answer type (rating,
yes/no, free text), display order, active, and whether it applies
to self review, manager review or both.

**Ships pre-ticked.** A standard bank grouped by competency —
Delivery, Collaboration, Ownership, Communication, Leadership —
with the obvious ones already on. The owner ticks, unticks,
reorders, and edits wording inline. **+ Write my own** sits at
the bottom, not the top.

### Cycle configuration

Extend `PerformanceCycle` or add a settings screen for:

- frequency: annual, half-yearly, quarterly
- which questions this cycle uses, from the bank
- rating scale: 1-5, 1-10, or labels only
- the label on each rating point, editable
- self review on or off
- who reviews: self, manager, both
- minimum months of service to be included
- section weightages that must total 100

### The screen

Under a new **Performance** group in Settings:

- cycle basics
- the question bank, as the pre-ticked list
- the rating scale, drawn, with its labels editable in place

Weightage fields show a live sum and flag it while it is not 100,
as the owner types. Do not wait for save to tell them.

## Rules

- A question used by a closed cycle is never edited or deleted.
  A review written a year ago must still read as it was answered.
  Editing a question creates a new version; the old one stays
  attached to past reviews.
- That versioning is the hard part of this package. If it will
  not land cleanly, build the bank and the cycle config, make
  questions immutable once a cycle opens, and report versioning
  as outstanding.
- Weightages must total 100 before a cycle opens, refused at the
  service, not only in the UI.

## Tests

- a cycle opens with its chosen questions and scale
- editing a question used by a closed cycle does not change that
  cycle's reviews
- a cycle cannot open with weightages that do not total 100
- a person below the minimum service months is not included
- self review off means no self review is created
- cross-company returns 404

## Gate

Backend suite once `TZ=UTC`, frontend build and suite once.

## Report

- how you handled question versioning, or that it is outstanding
- the full diff

Commit, push. No PR.
