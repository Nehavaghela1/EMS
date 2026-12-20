# DECISIONS — the open questions, answered

Decided by Claude, 19 December 2026, on Neha's instruction to stop
asking and decide.

**The three tests I applied**, in Neha's words: it has to be
**technically true**; **Zoho doing it does not make it right**; find a
**middle way** where one exists — but **not rigid, and not a lower
scope**.

Each decision below says what it is, why, and where it **differs from
the source material**. Any one of them can be overruled; nothing here
is precious.

---

## PAYROLL

### D1 — A finalized period can be unlocked, but only before money moves

**Confirmed by Neha, 19 Dec: make it the company's choice**, with
"never", "needs approval", "editable until paid", or anything else
sensible.

**Decision — two independent settings, not one list of five.** A list
would have overlapping entries that mean nearly the same thing. Two
switches cover every case Neha named and a few she did not, and each is
a single plain question:

**Setting 1 — Unlock window.** *Until when may a finalized period be
reopened?*

| Option | Behaviour |
|---|---|
| **Never** | Finalized is final. Every correction goes forward as arrears. Strictest audit trail |
| **Until anything is paid or sent** (default) | Allowed until a payment batch is marked **Paid**, a payslip is **released**, or a statutory filing is generated. After any of those, closed for good |
| **Always** | Any past period may be reopened |

**Setting 2 — Unlock approval.** *Does unlocking need a second pair of
eyes?* Off, or on with a named approver chain. Hidden entirely when
setting 1 is **Never**, since there is nothing to approve.

That gives Neha's three answers plus "until paid **and** approved" and
"always but approved" — six real policies from two questions.

**Always true, whatever is chosen:** `payroll.runs` at `configure`, a
**mandatory reason** the system refuses to proceed without, and a full
audit entry naming the actor, the period, the reason and the approver
if there was one. The reason appears on the period afterwards, so
anyone looking at it later sees it was reopened and why.

**Why two settings beat one list.** A list forces us to guess which
combinations matter. A small, honest company picks *always, no
approval*. A company being audited picks *never*. A large one picks
*until paid, with approval*. Nobody is forced into another company's
process, and we never have to add a fourth and fifth list entry later.

**It is refused once any of these is true:**

- a payment batch has been marked **Paid**
- any payslip has been **released** to an employee
- a statutory filing for the period has been generated

After any of those, the period is closed for good and corrections go
forward as **arrears**.

**Why.** "Never reopen" is technically clean and practically wrong —
people finalize by mistake on the last day of the month, and telling
them to carry a correction for a month is a bad answer when nothing has
left the building. But once a bank file is paid or a payslip is in an
inbox, editing history is dishonest and breaks the audit chain.

The line is **has anything left the system**, not **has a button been
pressed**. That is the middle way, and it is defensible to an auditor.

**Differs from source.** The webinar never opens that overflow menu, so
this is ours.

---

### D2 — SMS and WhatsApp payslips: build the abstraction, ship email

**Decision.** Payslip delivery is a **channel** interface with email
implemented now. SMS and WhatsApp are channels that **appear in the UI
only when a provider is configured**, and are absent otherwise.

**Why.** Rule 14 says a control either works or it is not there — so no
greyed-out WhatsApp button. But hardcoding "email only" and retrofitting
channels later means touching every send path twice. The abstraction
costs almost nothing today and keeps the scope whole.

**Not a scope cut.** The capability is in the design; only the provider
contract is deferred, and that is a commercial decision, not an
engineering one.

---

### D3 — Loans and advances are in, because the recovery engine is needed anyway

**Decision.** Build the **recovery schedule** (L53 in
`PAYROLL_SPEC.md`) as a first-class thing with an **origin**. A loan is
then a thin record on top of it: principal, instalment, schedule,
outstanding — all of which the recovery engine already computes.

Employee-facing *My loans* ships with it; loan **application and
approval** can follow.

**Why.** Ad-hoc deductions already need carry-forward, instalments, a
net-pay floor and an outstanding balance. That *is* a loan engine. Not
building loans would mean building the same thing twice.

---

### D4 — Step 6 override components are country-driven, and EPF is in

Already taken in `PAYRUN_SPEC.md` D1/D2. Restated here so the decisions
live in one place.

---

## PERFORMANCE

### D5 — Published results are immutable; reopening is the existing feedback rule

**Decision.** Once published, ratings cannot be edited. The **only**
route back is the reopen-on-feedback rule (section 20) — time-boxed,
audited, per employee, and already part of the design.

**Why.** Same logic as D1: the employee has seen the number. Editing it
silently is worse than any inconvenience. And unlike payroll, the
mechanism to redo one person's review **already exists** — so this is
not rigidity, it is using the door that is already there.

---

### D6 — The submit lock is too harsh; we split it

**Decision.** After Submit, EMS freezes **only what would corrupt
comparability**:

| Frozen | Editable |
|---|---|
| enabled modules | all date ranges |
| module weightages | publish configuration |
| rating type, scale and bands | the rating lock toggle |
| reviewer levels and approval path | **the roster, via Manage User** |
| normalization distribution | the guideline document |
| multi-rater rules | the cycle's name and description |

**Why — and this is a place Zoho is wrong.** Their rule freezes
applicability, but Manage User then lets you add and remove people
anyway. So applicability is already editable through a side door while
the screen claims it is locked. That is incoherent.

Our version is honest about it: the **roster is openly editable** until
the self-appraisal period closes, and the things that genuinely must
not move mid-cycle — what people are scored on and how — are frozen.

**Not a scope cut.** It is a stricter rule where it matters and a
looser one where Zoho's own product contradicts itself.

---

### D7 — The rating lock defaults to ON

**Decision.** The auto-filled rating word is **locked by default**. A
company may unlock it.

**Why.** Zoho defaults to unlocked and their own video then explains
that this makes reports contradict themselves — a 3.5 showing as
*Outstanding*. A default that the vendor warns you about is the wrong
default. Safe by default; configurable for anyone who wants the
looseness.

---

### D8 — PIP and separation stay in

**Decision.** Keep them. They are already modelled in EMS, with
check-ins, and Zoho has neither.

**Why.** This is EMS ahead, not behind. They are independent of the
cycle work, so they neither block it nor get blocked by it. Dropping
working code to match a competitor's feature list would be the wrong
way round.

---

### D9 — Continuous review is in scope, specced from first principles, built EARLY

**Confirmed by Neha, 19 Dec: "yes, and sooner."** It moves up — built
immediately after the appraisal cycle and the three forms, not last.

**Decision.** I have one sentence of source and will not wait for more.
Continuous review is a **lightweight recurring check-in**:

- a recurring period (monthly, quarterly — configurable)
- an employee self-review against their current goals and KRAs
- a reviewer response
- optional publication
- its own extension requests, as the transcript confirms

Built **right after** the appraisal cycle and the three forms, reusing
their periods and extension mechanism. If the video later shows
something different, we adjust then.

**Why.** It is a tab in the employee nav, an admin tab and has its own
extension queue — so it exists and is not optional. Waiting on a video
to start thinking about it would stall the module for no reason.

---

## PROJECTS

### D10 — Client users are a real feature; model from day one, portal in pass 3

**Confirmed by Neha, 19 Dec: "yes, definitely."** Client access is
something EMS sells, not a maybe. So it is planned properly rather than
deferred to the end.

**Decision.** From the first migration, a project member carries a
**type** (internal or client), and milestones, forum posts and
documents carry an **internal/external** flag. Every query respects
them immediately, even before any client can log in.

The client **login, profile and portal move up to pass 3**, ahead of
Gantt. Client users get their own profile with portal-level, project-
level and module-level permissions — a client sees only their own
projects, only external milestones, only external forum posts, and no
internal figure of any kind.

**Why.** Retrofitting a second user population into a tenant model is
where data leaks come from, so the flags go in first regardless. But
because this is a selling point rather than a nice-to-have, it should
not sit behind the heaviest, least urgent piece of work in the module.
Gantt can wait; a customer login that was promised cannot.

**The one hard rule.** A client user must never be able to reach an
internal record by guessing a URL. Every project query filters on
member type at the database level, not in the UI. This is the same
discipline as tenant isolation, and it gets the same isolation tests:
a client of company A asking for an internal milestone gets a **404,
not a 403**.

---

### D11 — Discuss reuses the chat from package 7

**Decision.** Project discussion is the existing chat, scoped to a
project. Not a second subsystem.

**Why.** Package 7 already built threads, attachments, mentions, read
state and streaming. Building a parallel chat would be indefensible.
Audio and video meetings are out — that is a third-party integration,
not something EMS should build.

---

### D12 — Invoicing generates documents; EMS does not become an accounting system

**Decision.** Billable hours → an invoice document that can be
exported and sent. **In:** invoice generation from timesheets, line
items, rates, export. **Out:** accounts receivable, payment
reconciliation, tax computation on invoices, credit notes, ledgers.

**Why.** EMS is an HRMS with projects. Timesheets and member rates
already exist, so generating the document is a short step and genuinely
useful. An accounting system is a different product, and every company
already has one.

---

### D13 — Workflow rules yes; blueprints no

**Decision.** Build **workflow rules** in pass 4. Do **not** build
blueprints.

**Why — the clearest case of Zoho's way not being right.** They are two
overlapping automation systems, and Zoho has both for historical
reasons rather than by design. A blueprint is a state machine whose
transitions carry actions; a workflow rule is a trigger with
conditions and actions. **Everything a blueprint does can be expressed
as a workflow rule triggered on a status change**, and workflow rules
additionally cover triggers blueprints cannot reach.

One engine, roughly 30% of the cost, roughly 90% of the value, and no
user confusion about which of two automation screens to open.

**If the visual state diagram turns out to be the point** — and for
some teams it is — it can be added later as a *view* over workflow
rules, not a second engine.

---

## WHAT IS NOT DECIDED HERE

Two things remain genuinely Neha's, because they are commercial, not
technical:

- **which SMS/WhatsApp provider**, if any (D2)
- **whether client access to projects is something EMS sells at all**
  (D10) — the engineering is decided either way

Everything else in the four specs is settled. Nothing is waiting on an
answer.
