# PACKAGE 18 — THE FOUR SETTINGS SURFACES

Read this whole file before you touch anything.

**Spec:** `SETTINGS_SPEC.md` Part C (**S19–S26**) and Part E
(**S39–S45**), with the box structure in Part J (**S59–S64**).

**Branch: `feat/settings-18-surfaces`**

Package 11 built the engine and one grid. This package builds the
**four audience surfaces** — employee, manager, HR, admin — and the
box-and-page structure inside each.

---

## BEFORE YOU START

Read `PACKAGE_LOG.md`, and package 11's handoff note especially: it
names the box and page identifiers every setting was filed under, and
the signature of the effective-value resolver.

Read `SETTINGS_SPEC.md` **Part J** properly. The 21 boxes and their
pages are defined there. **Build that structure. Do not invent a
second one.**

**Shared components you must reuse, not rebuild:**

| Component | From | Use it for |
|---|---|---|
| The settings grid | 11 | the landing — extend it, do not replace it |
| `SettingsLayout.tsx` | existing | the two-row shell inside a box. **It works. Keep it** |
| `OverrideField.tsx` | 8 | every overridable setting row |
| `SavedViews` | 1–3 | the overrides list, the audit history |
| `ImportWizard.tsx` | 8 | settings import |
| The nav trees | 17 | the four audiences' structure already exists there |

---

## PART A — THE FOUR SURFACES (S39, S42–S45)

Four **real screens**, not one screen with a filter.

| Audience | What they configure |
|---|---|
| **Employee** | own profile, password, sign-in security, notification preferences, language and timezone, payslip delivery preference |
| **Manager** | team defaults where permitted — approval delegation while away, team notification preferences, which columns their team lists show |
| **HR** | everything operational — people lists, policies, templates, leave, attendance, payroll inputs, performance cycles |
| **Admin / owner** | everything HR has, plus company profile, locations, roles and permissions, security policy, integrations, audit log |

**S40 — a setting appears on exactly one surface.** Where HR and admin
both configure something, it lives on the **HR** surface and the admin
surface **links to it**. No duplicated form. Two forms writing one
setting is two places for a validation rule to drift.

**S43.** Switching audience is **not a toggle on one page**. A person
sees the surfaces their permissions give them, as separate entries in
the nav. Someone who is both a manager and an HR admin sees two.

**S44.** Every surface is built from **the same components**. Four
screens, one design language. A grep must not show a second settings
row component or a second grid.

**S45. Do not minimise the page count.** Build as many pages as the
work needs. Merging unrelated settings onto one long page to keep the
count down is the thing being fixed, not a saving.

---

## PART B — THE GRID, FINISHED (S19–S26)

Package 11 built a working grid. This package completes it.

- **S19.** The 21 boxes from Part J, grouped under section headings,
  each tile with an icon, name and one line of what is inside
- **S20.** A count on the tile when the company has customised
  something inside it
- **S21.** A box the person may not open is **not rendered**. Not
  greyed. `visibleNav` already does this
- **S22.** Search filters **tiles and individual settings**. Typing
  "overtime" finds the Overtime tile *and* the overtime rounding
  setting three levels down. The search API exists from package 11
- **S24.** Breadcrumb from every settings page back to the grid, and
  the grid reachable from the settings icon anywhere
- **S25.** A **Recently changed** strip: the last few settings anyone
  in the company changed, each linking straight to that row. Read from
  the audit log
- **S26.** Empty, loading and error states designed for the grid and
  every panel. Design-system primitives only. Money in the company
  currency

**S72 still holds: a box whose settings do not exist yet is not
shown.** As packages 12 to 16 filled their boxes, more appear. Do not
show an empty box to make the grid look complete.

---

## PART C — INSIDE A BOX (S61–S64)

- **S61.** A sub-navigation appears only when a box has **two or more
  pages**. One page means no sub-nav and the box opens straight onto
  it
- **S62.** A page carries **at least four settings or one real
  table**. Two checkboxes is not a page — merge it into its
  neighbour. **This is the rule that stops the emptiness.** If a page
  in Part J has fewer than four settings when you build it, either the
  settings are missing (raise it in `BLOCKERS.md`) or the page should
  merge
- **S63.** The existing two-row shell is reused for every box, so
  moving between boxes never changes how the screen behaves
- **S64.** Order within a box runs from the decision a company makes
  first to the one it makes last. Not alphabetical

---

## PART D — APPROVAL DELEGATION (S41) — NEW

This does not exist today and it is the manager surface's reason to
exist.

A manager going away names a **delegate** and a **date range**.
Approvals route to the delegate for that window.

- the delegate must have the permission being delegated — a manager
  cannot delegate approval authority to someone who could not have it
- **the audit entry names both people**: who approved, and on whose
  behalf
- a delegation can be ended early
- overlapping delegations on the same approval type are refused,
  naming the existing one
- what happens to approvals already in flight when a delegation starts
  is a setting (box 15, added in package 16): route them too, or leave
  them

Settings for this live in **box 15 — Approvals**, which package 16
filled. Read what is there before adding more.

---

## RULES THAT APPLY TO EVERY LINE

- `company_id` from the verified JWT only
- services raise `AppError` subclasses, never `HTTPException`
- services own the commit; repositories never commit
- another tenant's resource returns **404, not 403**
- never log or return a secret
- **Rule 13** — the effective value and its provenance are resolved by
  the backend, never in the browser
- **Rule 14** — a control either does the thing or it is not rendered
- permission-driven rendering per A1 of `UI_REBUILD_SPEC.md`
- design-system primitives only, no inline styles
- no heredocs, no `python -c`

---

## MUTATION TESTING

Run `mutmut` as prompt 9 Part G describes, on:

- the surface-assignment logic (which settings appear on which
  surface) — a setting leaking onto the employee surface that only HR
  may change is a defect
- the delegation window check, including the boundary days
- the delegate's permission check

For every surviving mutant: kill it with a test, or say why it does
not matter. Report killed / survived / what you did.

---

## WHAT DONE LOOKS LIKE

1. Four surfaces exist as separate screens, each with its own grid.
2. **No setting appears on two surfaces** — there is a test that walks
   the catalogue and asserts each setting has exactly one surface.
3. A person with two roles sees two surfaces as separate nav entries,
   not a toggle.
4. **One settings row component, one grid component.** A grep proves
   it.
5. Search finds both a tile and a setting three levels inside it.
6. The Recently changed strip reads from the audit log and links to
   the row.
7. **No page has fewer than four settings**, or it was merged — the
   handoff names any page you merged and why.
8. A box with no settings is not shown.
9. **Delegation:** a manager names a delegate and a range; approvals
   route; **the audit names both people**; the delegate must already
   hold the permission; overlaps are refused.
10. Empty, loading and error states designed everywhere.
11. Isolation tests: another tenant's setting, surface, delegation and
    audit entry each return **404**.
12. The seven self-checks in `CC_OVERNIGHT_2.md` pass.

---

## S1 to S10 — THE STANDING RULES

Read S1 to S10 from `CC_PROMPT_09_PAYROLL_HOME.md` and follow them,
with these substitutions:

- **branch:** `feat/settings-18-surfaces`
- **previous package:** 17, `feat/nav-17-shell`. Merged → cut from
  `origin/main`. Not merged → cut from package 17's branch and say so
- **next package:** 19 — support and document templates. Built from
  `ROADMAP.md` and `SETTINGS_SPEC.md` Parts F and G
- **commits:** three or four — the grid completion, the box and page
  structure, the four surfaces, delegation

**S3a especially**, on resuming after your usage limit renews.

---

## ONE WARNING

The shortcut here is building **one** settings screen and showing
different rows to different people. It is less code, it passes a demo,
and it is what S39 to S45 exist to prevent.

It fails for a specific reason: the four audiences do not want the
same screen with fewer rows. An employee wants six things in a short
page. An admin wants 21 boxes and a search. A single component that
serves both ends up serving neither, and every later change has to
reason about four audiences at once.

**Four screens, same components.** That is a different thing from one
screen with four filters, and the difference is the package.
