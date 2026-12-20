# work_prompt_47 — Roll the design system out, and fix what the review found

Branch: `feat/47-settings-rollout`, stacked on the design-system work.
Commit in 3 or 4 logical parts, push, open a PR.
Never merge, never push to main.

**This replaces the earlier work_prompt_47.** The earlier attempt
committed five lines and reported a rollout. Read this one in full.

## Where things stand

Prompt 46 built 11 primitives in `frontend/src/shared/ui/` and
`docs/design_system.md`, and converted three pages:
`CompanyLocalePage`, `PeopleListPage`, `RolesPermissionsPage`.

Neha then reviewed the Settings area without being told which pages
were converted. He called the converted page fine and picked out
seven unconverted pages as wrong. **The system works; it just has
not been applied.** Fifteen pages remain:

```
ApprovalsPage        LeaveTypesPage       PayrollTemplatesPage
ClearanceChecklist   LocationFormPage     PerformanceSettingsPage
EmployeeFieldsPage   LocationListPage     PoliciesPage
GroupsPage           ModuleSettingsPages  TemplatesPage
ImportExportPage     NotificationsPage    SettingsLayout
```

Plus `PayrollSetupPage` in the payroll module, which Settings links
to and which is in the review below.

## Part A — the eight findings from the review

These are specific and each was pointed at by hand. Fix every one,
and say in the report how.

### 1. Dead grey areas where there is no data

Payroll setup shows a near-empty box about 400px tall containing one
line of text. Work Locations has a grey band around and below a
one-row table. **An empty area is not a layout.**

Use `EmptyState`: sized to its content, a short line saying what is
missing, and the button that fixes it. Never a large empty rectangle.

### 2. The same helper sentence repeated on every row

Run checks repeats *"Before a payroll run: block it, warn, or do not
check."* under **every single setting**. Pay basis does the same
thing. The reader learns it once and then reads it five more times.

Say it **once**, in the section description. Each row then carries
only what is true of that row alone, or nothing. This is a standing
rule now: if a line of helper text is identical on two rows, it
belongs to the section, not the rows.

### 3. Three levels of tabs

Payroll setup is: Settings tabs → sub-tabs ("Structures and
statutory") → **a third tab row inside the page** (Salary Structures
/ Statutory Config / PT Slabs / Tax Slabs). Nobody can hold three
levels of "where am I" in their head.

**Two levels maximum.** Either the third row becomes sections down
one page, or those four become sub-tabs in the second row and the
grouping above them goes. Pick one, apply it everywhere, and say
which you picked.

### 4. Notice periods is filed in the wrong place

It sits under Company, next to the company's name and address. A
notice period is an **exit** concept — it belongs with resignation
and final settlement, not with company profile.

Move it to where exits live. Keep the old URL working with a
redirect so nobody's bookmark breaks. If any other setting is
similarly misfiled, say so in the report rather than moving it
without asking.

### 5. The shift rotation cards are numbered twice

Each card shows "1." outside it and "1. Make a rotation" inside it.
Two numbers, same number, one card. Keep one.

### 6. A raw operating-system dropdown in Groups

The All conditions / Any condition control renders as the native
dark OS menu, which matches nothing else on the page. Use the
styled select from the design system. **Check every page for other
unstyled native controls while you are there** — they are easy to
miss because they look fine on the developer's machine.

### 7. Notifications is a bare grid

A wall of checkboxes with no card, no visual grouping, no rhythm.
The information is right and the presentation is nothing.

Put each section in a `Card`, give the table proper headers through
`DataTable`, and make the row-to-row spacing match every other page.

### 8. Payslip and letter templates: a list beside a void

A narrow left-hand list, a large blank right-hand side, and
placeholder cards made of grey bars that read as a page still
loading. Neha's words: the cards above and the template below do not
go together.

Rebuild it as one coherent page: the template being edited is the
subject, the list is how you switch, and a template preview is a
preview — not grey skeleton bars.

## Part B — convert the fifteen pages

For each page, in this order:

1. `PageShell` + `PageHeader` — this is what stops headings touching
   the border. Confirm per page that it did, rather than adding
   padding on top of it.
2. Every container becomes `Card`.
3. Every list becomes `DataTable`, with `EmptyState` when empty.
4. Every form field becomes `FormRow`, so labels line up on one axis.
5. Every control is chosen **by the question it asks**: checkbox for
   "tick any that apply", radio for "exactly one", dropdown past
   about seven options, toggle for on/off. A boolean never renders
   as a text box containing the word `false`.
6. Delete the styles you replaced. Do not comment them out.

Commit in batches of four or five pages so the diff stays readable.

## Part C — the wording pass

Finding 2 is not only a layout problem. While you are in each page:

- Remove sentences that repeat what the label already says.
- A description says something the label does not, or it goes.
- Every description is a full sentence in plain words, and the same
  idea is worded the same way on every page.

## What this package does NOT do

- **No new features**, no new settings, no new screens.
- **No behaviour change.** Same routes, same permissions, same API
  calls, same values saved. The one exception is finding 4, which
  moves a page and adds a redirect.
- **No backend**, except whatever finding 4's move requires.

A real bug you find goes in the report, not into this PR.

## Gate

Before and after, both in the report:

```
grep -rl 'style={{' src/modules/settings --include=*.tsx | wc -l
grep -rho 'rounded-[a-z0-9]*' src --include=*.tsx | sort -u | wc -l
grep -rn 'toLocaleString("en-IN")' src | wc -l
grep -rn '<select' src/modules/settings | wc -l
```

Then `npm run lint`, `npm run build`, `npx vitest run`, every skipped
test named. Run `scripts/preflight.sh` before pushing. No heredocs,
no `python -c`.

Per page: one test that it renders and its main control works, plus
one that no page has three levels of tabs.

## Responsiveness and keyboard, per page, not as a phase

- Nothing overflows sideways at a narrow width.
- Tab order follows the visual order.
- Esc closes a drawer or dialog, and focus returns to what opened it.
- Every control works by keyboard alone.

## Report

- The before/after gate table.
- **The eight findings, one line each, saying what you did.**
- A line per page: what it was, what it is built from now.
- Any other misfiled setting you noticed and left alone.
- Any real bug found and left alone, by file and line.
