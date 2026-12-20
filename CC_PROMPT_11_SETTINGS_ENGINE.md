# PACKAGE 11 — THE SETTINGS ENGINE

Read this whole file before you touch anything.

**Spec:** `SETTINGS_SPEC.md` Parts A, B and the J rules — **S1–S18**
and **S59–S69**. `DECISIONS.md` as always.

**Branch: `feat/settings-11-engine`**

This package does **not** add the 21 boxes' contents. It builds the
machinery that makes them possible, and the one screen that shows it.
Every package after this one fills its own box using what you build
here.

---

## WHY THIS PACKAGE MOVED

The roadmap originally put settings last. That was wrong: packages 12
to 16 would have hardcoded behaviours that should be settings, and
every one of them would have had to be reopened later to retrofit.
Retrofit is more work than doing it in place, and it is the kind of
work that quietly skips the hard cases.

So this comes first, and from package 12 onward **a module package is
not finished until it has filled its own settings box**.

---

## BEFORE YOU START

Read `PACKAGE_LOG.md`. Then read these three files properly, because
most of what you need already exists:

| File | What is in it |
|---|---|
| `app/core/settings_catalogue.py` | 859 lines. `SettingType`, `SettingSpec`, and **57 settings** |
| `app/modules/identity/models.py:291` | `CompanySettings` — typed columns |
| `app/modules/identity/models.py:420` | `CompanySettingValue` — JSONB per company per changed key |
| `app/modules/identity/models.py:433` | `CompanySettingOverride` — **per person, group, department, location, employment type**, with a note |

**`CompanySettingOverride` is the important one.** It is built, it has
a unique index on company + key + scope type + scope value, and almost
nothing uses it. Making it usable is the centre of this package.

**The catalogue is closed.** An unknown key is refused, and a test
keeps every setting's permission key inside the permission catalogue.
Do not loosen either.

**Shared components you must reuse, not rebuild:**

| Component | From | Use it for |
|---|---|---|
| `OverrideField.tsx` | 8 | **every setting row that can be overridden. This is the same override contract. A second one is a defect.** |
| `SavedViews` | 1–3 | the overrides list |
| `ImportWizard` | 8 | settings import (S17) |
| `Can`, `useCan`, `useCanEdit`, `PageHeader`, `Drawer` | 1–3 | as usual |

---

## PART A — THE SPEC OBJECT (S1, S11, S65–S69)

`SettingSpec` grows. Add these fields, with sensible defaults so no
existing entry breaks:

| Field | Meaning |
|---|---|
| `overridable: bool = False` | may have per-scope overrides. **S11** — the screen reads this, it never guesses |
| `override_scopes: tuple[str, ...] = ()` | which scope types apply. Empty means all five |
| `allow_custom: bool = False` | a choice setting may take a value outside its list (**S66**) |
| `custom_validator` | how a custom value is checked, when `allow_custom` |
| `consequence: dict[str, str]` | per choice, one plain sentence saying what it does (**S67**) |
| `depends_on: str \| None` | another key this one needs switched on |
| `depends_on_values: tuple` | which values of that key make this one active |
| `country: str \| None` | shown only for companies in that country (**S2**) |
| `box: str` | which of the 21 boxes in Part J it belongs to |
| `page: str` | which page inside the box |

**S67 is not optional.** Every choice carries a sentence. "Block the
run" is a label. "Block the run — payroll cannot be finalized until
these are cleared" is a setting a person can decide on.

**S69.** Any setting that is really three-way — off, warn, block — is
declared as three choices. Do not leave a real spectrum as a boolean.
The eleven `payroll.gate_*` settings already do this correctly; use
them as the model.

---

## PART B — THE OVERRIDE API (S8–S11)

### B1 Reading

`GET /settings` returns, per setting the caller may see:

```
key, box, page, label, description, type, choices, consequence,
value, source, overridable, override_count, depends_on,
is_active, last_changed_by, last_changed_at
```

**`source` is one of `company`, `default`.** It is never blank. A
setting nobody has changed reports `default` and the screen says so
(**S3**).

`GET /settings/{key}/overrides` returns every override on that key:
scope type, scope value, the scope's display name, value, note, who
set it and when.

### B2 Writing

- `PUT /settings/{key}` — the company value
- `POST /settings/{key}/overrides` — add or replace one scope's value
- `DELETE /settings/{key}/overrides/{id}` — remove it, the row returns
  to the company value (**S9**)
- `POST /settings/reset` — a list of keys back to default (**S4, S15**)

Changing a setting needs the `change_level` on its `permission`. Seeing
it needs `view`. This is already in `SettingSpec`; enforce it.

### B3 The effective-value lookup — **S10, the heart of this package**

`GET /settings/{key}/effective?employee_id=...` returns:

```
value, source, scope_type, scope_value, scope_label, rule_explanation
```

`rule_explanation` is a sentence a human reads: *"Chennai office
override, set by Priya on 3 March"* or *"Company value"* or *"System
default"*.

**Precedence, most specific first:** person → group → department →
location → employment type → company value → catalogue default.

Where two overrides at the same level could both apply (a person in
two groups), the **most recently set** wins, and
`rule_explanation` says so. Write a test for that case specifically;
it is the one that will be got wrong.

`GET /settings/effective?employee_id=...` returns the whole set for
one person. This is what makes the engine visible, and it does not
exist today.

---

## PART C — AUDIT AND HISTORY (S12, S14)

**S12.** Every change writes `AuditService.record` **in the same
commit as the change**: key, old value, new value, scope type, scope
value, actor, timestamp. A change that is audited in a second commit
is a change that can be lost.

**S14.** `GET /settings/{key}/history` reads the audit log. **No second
table.** Returns the last changes with actor, timestamp, old and new.

**S13.** A setting whose `permission` is a payroll or statutory key
shows a confirmation before saving, naming what changes and from when,
and **never applies to a finalized payroll period**. Enforce the second
half in the service, not the screen.

---

## PART D — SEARCH, FILTER, EXPORT (S16–S18)

**S16.** `GET /settings/search?q=` matches label, description and key,
returning the box and page each result sits in.

**S18.** `GET /settings?changed_only=true` — everything this company
has moved off default. One query, not a client-side filter over
everything.

**S17.** Export the company's settings as a file. Import into another
company the same person administers, as a **preview-then-apply** flow
listing every value that would change. Statutory and country-specific
settings are **excluded from import** — a company in another state
inheriting another's PT configuration is a money bug.

Use `ImportWizard` from package 8. Do not build a second uploader.

---

## PART E — THE SCREEN

One screen this package: **the settings grid plus a setting list.**

### E1 The grid (S19–S26, Part C of the spec)

`/settings` opens on a **box grid**, not a form. Twenty-one boxes are
defined in `SETTINGS_SPEC.md` Part J. Each tile: icon, name, one line
of what is inside, and a count when the company has customised
something in it (**S20**).

**S72 — a box with no settings yet is not shown.** After this package
only the boxes that already have settings appear. They fill up as
packages 12 onward add theirs. An empty box is worse than no box.

**S21** — a box the person may not open is **not rendered**. Not
greyed. `visibleNav` already does this logic; reuse it.

**S23** — inside a box, the existing `SettingsLayout.tsx` two-row shell
stays. It works. Do not delete it.

### E2 The setting row

Per **S3**: label, plain-words description, current value, **where it
came from**, and who changed it last with when.

- an **Overrides** control with a count badge, only when
  `overridable` (**S11**)
- a **Reset** control, which says what the default is before you click
  (**S4**)
- a **History** link (**S14**)
- inactive with the reason when `depends_on` is not satisfied (**S68**)
- edited through `OverrideField` from package 8

### E3 The person lookup

A control at the top of the box: pick an employee, and every row
switches to showing **that person's effective value and the rule that
produced it**. This is **S10** made visible and it is the thing to get
right.

Loading, empty and error states designed. Design-system primitives
only, no inline styles. Money formatted with the company currency.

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
- **Rule 13** — never display a value the backend did not resolve. The
  precedence chain is resolved server-side, never in the browser
- **Rule 14** — a control either does the thing or it is not rendered
- permission-driven rendering per A1 of `UI_REBUILD_SPEC.md`
- nothing hardcoded to one country
- no heredocs, no `python -c`

---

## MUTATION TESTING

This package resolves **which value a person actually gets**. A wrong
answer here is wrong leave, wrong pay, wrong access. Run `mutmut` as
prompt 9 Part G describes, on:

- the precedence chain in the effective-value resolver
- the tie-break when two same-level overrides apply
- the `depends_on` activation logic
- the import filter that excludes statutory settings

For every surviving mutant: **kill it with a test, or say why it does
not matter.** Report killed / survived / what you did.

---

## WHAT DONE LOOKS LIKE

1. `GET /settings` returns every setting with its `source`, and no
   setting reports a blank source.
2. An override at each of the five scope levels can be added, listed
   and removed, and removing it returns the row to the company value.
3. **The effective-value lookup answers for a named employee and names
   the rule** — with a test for each level of the precedence chain and
   one for the same-level tie-break.
4. Every change writes an audit entry **in the same commit**; a test
   asserts the entry exists after a successful change and does not
   after a failed one.
5. History reads from the audit log. There is no second table.
6. A setting with an unsatisfied `depends_on` renders inactive with
   the reason, and the API refuses to change it.
7. A choice setting with `allow_custom` accepts a validated custom
   value and refuses an invalid one with 422.
8. Import refuses to carry statutory settings across, and the preview
   shows every value that would change before anything is written.
9. The grid shows only boxes that have settings, and only boxes this
   person may open.
10. Isolation tests: another tenant's setting value, override, history
    entry and effective-value lookup each return **404**.
11. The seven self-checks in `CC_OVERNIGHT_2.md` pass.

---

## S1 to S10 — THE STANDING RULES

Read S1 to S10 from `CC_PROMPT_09_PAYROLL_HOME.md` and follow them,
with these substitutions:

- **branch:** `feat/settings-11-engine`
- **previous package:** 10, `feat/performance-10-cycle`. Merged → cut
  from `origin/main`. Not merged → cut from package 10's branch and
  say so
- **next package:** 12 — performance, the rest. Built from
  `ROADMAP.md` and `PERFORMANCE_SPEC.md` sections 27–35, 46–47, as
  `CC_OVERNIGHT_2.md` describes. **Package 12 must also fill settings
  box 12 (Performance)** before it is finished
- **commits:** three or four — the spec object and catalogue changes,
  the override and effective-value API, audit and history, the screen

**S3a especially**, on resuming after your usage limit renews: work
out from the repository where you stopped, re-read `CONTINUE.md`,
`BLOCKERS.md`, `PACKAGE_LOG.md` and `ROADMAP.md`, treat anything
marked ANSWERED as an instruction, and open your first reply with what
is committed and what is left.

---

## YOUR HANDOFF NOTE MUST SAY

In `PACKAGE_LOG.md`, for the next package to use:

- the exact signature of the effective-value resolver
- how to declare a setting as overridable
- which `SettingSpec` fields are now required for a new setting
- the box and page names, so package 12 files its settings in the
  right place

Every package after this one adds settings. If your handoff does not
tell them how, they will invent a second way.

---

## ONE WARNING

The temptation in this package is to build a nice screen and leave the
resolver simple. Do the opposite.

**The screen is replaceable. The precedence chain is not.** If it
resolves wrongly, every module built on top of it inherits the bug,
and the symptom appears as wrong pay in package 16 with no obvious
cause. Part B3 and the mutation testing are the package.

If you run short, ship Parts A, B and C — the spec object, the API and
the audit — and leave Part E in `BLOCKERS.md`. An engine with no screen
is usable by the next package. A screen over a broken engine is not.
