# PACKAGE 17 — NAVIGATION

Read this whole file before you touch anything.

**Spec:** `SETTINGS_SPEC.md` Part D — **S27–S38**.
`UI_REBUILD_SPEC.md` for the cross-cutting rules.

**Branch: `feat/nav-17-shell`**

This package touches the **app shell**, which every screen in the
product renders inside. That is why it is its own PR: a shell
regression must be isolated to one merge that can be reverted alone.

---

## BEFORE YOU START

Read `PACKAGE_LOG.md`, then:

| File | What it is |
|---|---|
| `frontend/src/app/moduleNav.ts` | 338 lines. One nav table with `my` / `team` / `org` scopes |
| `frontend/src/app/AppLayout.tsx` | 2,230 lines. The shell |
| `frontend/src/modules/settings/layout/settingsNav.ts` | the settings nav, with a permission `key` and `min` per item |
| `frontend/src/modules/settings/layout/SettingsLayout.tsx` | the two-row shell that works — do not delete it |

**Package 9A already fixed some nav defects.** Read its handoff note
before re-fixing something. If 9A closed an item listed below, say so
and move on.

**Shared components:** the settings engine from package 11 stores every
nav customisation (**S38**). Do not create a new table for it.

---

## PART A — THE HOVER FLY-OUT (S27–S29)

Hovering a module's sidebar icon opens a **card beside the icon**
listing that module's sub-navigation. The user picks an item and goes
straight there without opening the module first.

- **S28.** Where a sub-nav item has children — Payroll → Organization
  → Salary Structure, Statutory, … — the card shows them **nested
  inside the same card**, not in a second floating layer. One card.
- **S29.** Hover opens. Moving away closes. Clicking navigates and
  closes. The card **never covers the thing the user is reading** —
  it opens into free space, and flips side when it would run off
  screen.
- **S27.** Keyboard reaches it the same way. This is not mouse-only:
  focus the icon, the card opens; arrow keys move through it; Escape
  closes it and returns focus to the icon.
- it closes on route change, on Escape, and on scroll

Touch devices get a tap-to-open equivalent. A hover-only control on a
tablet is Rule 14 territory — it is a control that does not do the
thing.

---

## PART B — DEFAULT OPEN STATE (S30–S32)

**S30.** Opening a module opens its **first** navigation item and that
item's **first** sub-item. Not everything expanded. Not a blank page.

Neha's example, and build to it: Payroll → Organization opens on
**Salary Structure**.

Where the first item is one this person may not open, open the first
one they may. Where there is none, the module is not in their nav at
all.

**S31. The gap between the main nav bar and the sub nav bar** is a
layout defect visible on several screens. **Fix it once in the shell**,
not per page. If you find yourself adding a margin to a page
component, you are fixing the symptom.

**S32. The grey direct pages.** Some pages render grey. Find the cause
in the shell and fix it there. Name the cause in your handoff note —
"fixed" without a cause means it will come back.

For B's three items: before fixing, list every screen that shows the
defect. After fixing, confirm each. A shell fix that resolves four of
six screens is not done.

---

## PART C — SCOPE (S33, S34)

**S33.** Navigation is not only "My space". Every tree shows the
scopes the person's permissions allow — **my, team, org** — as
**named sections**, not a hidden toggle. The scope table already
exists in `moduleNav.ts`; surface it.

A scope a person cannot use is **not rendered** (Rule 14).

**S34.** Four audiences — **employee, manager, HR, admin** — get
**different navigation** built from permissions, and **the same visual
design**.

> **One nav component, four trees. Never four components.**

If a grep shows an `AdminNav.tsx` beside a `ManagerNav.tsx`, this part
has been built wrong. The tree is data; the component is one.

---

## PART D — PERSONALISATION (S35–S38)

### D1 Per person (S35)

A person may **reorder** their own nav items and **pin** favourites to
the top. Stored per user.

**This never grants access.** Reordering is presentation. A person
cannot pin their way to a screen their permissions deny — and there is
a test asserting a pinned item disappears when the permission is
removed.

### D2 Per company (S36)

An admin may:

- **rename** a nav label company-wide. A company that calls
  departments "practices" sees "practices" everywhere, including in
  settings and on screens that name the entity
- **hide** a nav item the company does not use

**Hiding is not a permission.** A hidden item is simply not offered;
permissions still decide who *could* have seen it. Unhiding it
restores exactly the previous access, nothing more. Say this on the
screen so an admin does not use hiding as a security control.

### D3 Reset (S37)

Reset-to-default for the personal customisation and the company
customisation, **each separately**. A person resetting theirs does not
touch the company's.

### D4 Storage (S38)

Both live in the settings registry from package 11 — a per-user scope
override for the personal one, a company value for the company one.
**No new table.** If the registry cannot express it, say why in
`BLOCKERS.md` rather than adding a table quietly.

---

## RULES THAT APPLY TO EVERY LINE

- `company_id` from the verified JWT only
- services raise `AppError` subclasses, never `HTTPException`
- services own the commit; repositories never commit
- another tenant's resource returns **404, not 403**
- **Rule 14** — a control either does the thing or it is not rendered.
  This package is mostly Rule 14
- permission-driven rendering per A1 of `UI_REBUILD_SPEC.md`
- design-system primitives only, no inline styles
- no heredocs, no `python -c`

---

## ACCESSIBILITY IS NOT OPTIONAL HERE

This is the navigation of the whole product. Every control is
reachable by keyboard, every fly-out traps and returns focus
correctly, every item has an accessible name, and the current location
is announced. `SettingsLayout.tsx` already does its tab roles
properly — match that standard.

---

## MUTATION TESTING

Light in this package — there is little arithmetic. Run `mutmut` on:

- the visible-nav permission filter (which items a person gets)
- the pinned-item permission re-check

A surviving mutant in the permission filter is a defect: it means a
nav item can appear for someone who may not open it.

---

## WHAT DONE LOOKS LIKE

1. Hovering a sidebar icon opens a card; nested children show **inside
   the same card**; it never covers what is being read; keyboard and
   touch both work.
2. Opening Payroll → Organization lands on **Salary Structure**, not a
   blank page and not everything expanded.
3. **The nav/sub-nav gap is fixed in the shell.** You listed the
   affected screens before, and confirmed each after.
4. **The grey direct pages are fixed, and the cause is named** in the
   handoff note.
5. Scopes show as named sections; a scope the person cannot use is not
   rendered.
6. **One nav component, four trees.** A grep shows no second nav
   component.
7. Reorder and pin are stored per user; **a pinned item vanishes when
   its permission is removed** — there is a test.
8. Company rename shows everywhere the entity is named. Company hide
   removes the item without changing permissions, and the screen says
   so.
9. Personal and company resets are separate.
10. **No new table** — both customisations live in the package 11
    registry.
11. Full keyboard navigation, with focus returning correctly from
    every fly-out.
12. The seven self-checks in `CC_OVERNIGHT_2.md` pass.

---

## S1 to S10 — THE STANDING RULES

Read S1 to S10 from `CC_PROMPT_09_PAYROLL_HOME.md` and follow them,
with these substitutions:

- **branch:** `feat/nav-17-shell`
- **previous package:** 16, `feat/projects-16-gantt-automation`.
  Merged → cut from `origin/main`. Not merged → cut from package 16's
  branch and say so
- **next package:** 18 — the four settings surfaces. Built from
  `ROADMAP.md` and `SETTINGS_SPEC.md` Part E (S39–S45)
- **commits:** three — the shell defects (Part B), the fly-out and
  scope, personalisation

**S3a especially**, on resuming after your usage limit renews.

---

## ONE WARNING

`AppLayout.tsx` is 2,230 lines and every screen renders inside it.
A change here that looks fine on the three screens you opened can
break the twentieth.

**Open screens from every module before you push** — employee list,
payroll run, a project board, the settings grid, a dashboard, and one
screen from each of the four audiences. The self-check in
`CC_OVERNIGHT_2.md` says to open screens in a browser; in this package
that means more of them than usual, and the handoff note lists which
ones you opened.

A nav that works for admin and breaks for employees is the exact
failure this package exists to prevent.
