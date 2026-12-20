# PACKAGE 15 — THE CLIENT PORTAL

Read this whole file before you touch anything.

**Spec:** `PROJECTS_SPEC.md` **N5–N7**. `DECISIONS.md` **D10**
(Neha confirmed 19 December: client access is a real selling point, so
this comes **before** Gantt) and **D12** (invoices are the document
only; no accounts receivable).

**Branch: `feat/projects-15-clients`**

**This package fills the Client portal page of settings box 9.**

---

## READ THIS FIRST

This is the first package that lets **somebody outside the company**
sign in and see data. Every other package has had one failure mode:
a bug. This one has two, and the second is a company's commercial
information reaching their client.

Package 13 put the **internal / external flags** in the first
migration and filtered every query, with isolation tests, so that this
package is not the first time that boundary is exercised. **Verify
that work before you build on it** — grep for the filter, run those
tests, and say in your first reply that they pass. If they do not,
fixing them is this package's first commit.

---

## BEFORE YOU START

Read `PACKAGE_LOG.md` and packages 13 and 14's handoff notes.

**Shared components you must reuse, not rebuild:**

| Component | From | Use it for |
|---|---|---|
| The permission matrix | 1 | portal, project and module permissions |
| The chat from package 7 | done | client-visible forum posts |
| `SavedViews` | 1–3 | the client's project list |
| The settings engine | 11 | what a client may see |
| The activation flow | identity | client account activation — **reuse it** |

---

## PART A — CLIENT USER ACCOUNTS (N5)

A **client user** belongs to a company but is not an employee.

- their own profile, their own sign-in, their own activation
- **reuse `GET /activate/{token}` and `POST /activate`** — do not build
  a second activation path. A second one is a second place for a token
  bug to live
- a client user has **no employee record** and must never acquire one
  by accident. Any code path that creates an employee from a user is
  closed to client users — test it
- deactivating a client user revokes their sessions immediately

---

## PART B — THE THREE PERMISSION LEVELS (N6)

| Level | What it controls |
|---|---|
| **Portal** | may this client sign in at all |
| **Project** | which projects this client sees |
| **Module** | which parts of a project — tasks, milestones, forums, documents, invoices |

All three are checked. A client with portal access and no project
access sees an empty list, not an error.

These use the existing permission matrix. **Do not build a parallel
authorization system for clients.** A second system is a second place
to get it wrong, and the two will drift.

---

## PART C — THE HARD RULE (N7)

> **Every project query filters on member type at the database level.
> A client of company A asking for an internal record gets 404, not
> 403.**

Read that twice. Not in the service. Not in the router. **At the
database level**, the same way RLS already does tenant isolation.

A client sees:
- only their own projects
- only **external** milestones
- only **external** forum posts
- **no internal figure at all** — not cost, not margin, not internal
  estimates, not another client's name, not an employee's rate

### C1 What you must test

Isolation tests, each asserting **404**:

1. a client of company A requesting company B's project
2. a client requesting a project in their own company they are not a
   member of
3. a client requesting an **internal** milestone on a project they
   *are* a member of
4. a client requesting an **internal** forum post on their own project
5. a client requesting a task's internal cost field
6. a client requesting a list endpoint — the internal records are
   **absent from the response**, not merely masked in the UI
7. a client attempting any write on an internal record

Test 6 is the one that gets written weakly. Assert the field is
**absent from the JSON**, not that the screen does not show it.

### C2 Masking is not isolation

Hiding an internal figure in the response schema is not enough if the
query returned it. The query must not return it. If you find yourself
writing `exclude=` on a response model to keep a client out of a
field, the filter is in the wrong layer.

---

## PART D — INVOICES (D12)

**The document only. No accounts receivable.**

- generate an invoice from billable time on a project
- line items from time entries, grouped as the company's setting says
- the rate comes from the rate card (box 9, billing page)
- download as PDF
- a client sees their own invoices and no others

**Not in scope:** payments, dunning, ageing, credit notes, ledgers,
tax computation beyond what the invoice template prints. D12 settled
this. Do not drift into it.

**Rule 13 with force.** Every figure on an invoice is computed by the
backend. An invoice total computed in the browser is a legal document
with a made-up number on it.

An invoice, once issued, **freezes** — its figures and its template
never change under it afterwards, even if the rate card changes.

---

## RULES THAT APPLY TO EVERY LINE

- `company_id` from the verified JWT only
- money is `Decimal` with explicit `ROUND_HALF_UP`, never float
- services raise `AppError` subclasses, never `HTTPException`
- services own the commit; repositories never commit
- another tenant's resource returns **404, not 403** — and in this
  package, so does an internal record requested by a client
- never log or return a secret
- every tenant table inherits `TenantBase` and gets its RLS policy in
  the **same** migration
- **Rule 13** — never display an amount the backend did not compute
- **Rule 14** — a control either does the thing or it is not rendered
- permission-driven rendering per A1 of `UI_REBUILD_SPEC.md`
- no heredocs, no `python -c`

---

## MUTATION TESTING

This package's failure mode is **disclosure**, so mutation testing
here is not about money. Run `mutmut` as prompt 9 Part G describes,
on:

- the internal/external query filter
- the three-level permission check
- the invoice total and line-item computation

**A surviving mutant in the internal/external filter is a defect, not
a judgement call.** Kill it. For the others: kill it with a test, or
say why it does not matter. Report killed / survived / what you did.

---

## WHAT DONE LOOKS LIKE

1. Package 13's internal/external filtering was verified before any
   new code — the verification is in your first reply.
2. A client user signs in through the **existing** activation flow. A
   grep shows one activation implementation.
3. A client user cannot acquire an employee record — there is a test.
4. Portal, project and module permissions all gate access, through
   the existing matrix. There is no parallel client authorization
   system.
5. **All seven isolation tests in C1 pass**, and test 6 asserts the
   internal records are **absent from the JSON**.
6. The internal filter is at the database level. You can point at the
   line.
7. An invoice generates from billable time, totals computed by the
   backend, and **freezes at issue**.
8. No accounts receivable crept in (D12).
9. **The client portal settings page is filled.**
10. The seven self-checks in `CC_OVERNIGHT_2.md` pass.

---

## SETTINGS — BOX 9, CLIENT PORTAL PAGE

What a client sees and what stays internal: which modules are
available in the portal by default, whether milestones are external by
default or internal by default (**default internal** — a company
should have to choose to show something), whether forum posts default
external, whether clients may comment, whether clients may see
attachments, invoice grouping, rate card visibility.

Follow **S65–S69**. Record the count and the rejected candidates in
`PACKAGE_LOG.md`.

---

## S1 to S10 — THE STANDING RULES

Read S1 to S10 from `CC_PROMPT_09_PAYROLL_HOME.md` and follow them,
with these substitutions:

- **branch:** `feat/projects-15-clients`
- **previous package:** 14, `feat/projects-14-time`. Merged → cut
  from `origin/main`. Not merged → cut from package 14's branch and
  say so
- **next package:** 16 — Gantt and workflow rules. Built from
  `ROADMAP.md` and `PROJECTS_SPEC.md` N29–N33, N47, D13
- **commits:** three or four — client accounts and activation reuse,
  the three permission levels and the database-level filter, the
  isolation tests, invoices

**S3a especially**, on resuming after your usage limit renews.

---

## ONE WARNING

Every other package in this plan can be finished badly and fixed next
week. This one cannot.

A missing filter here does not produce a crash or a wrong number. It
produces a client of one company quietly reading another company's
margins, or their own supplier's internal notes about them — and
nobody finds out until it is a phone call, not a bug report.

**If you run short of time, ship Parts A, B and C and leave invoices
in `BLOCKERS.md`.** A portal with no invoices is a smaller product. A
portal with a hole in it is a liability.
