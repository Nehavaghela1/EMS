# work_prompt_60 — What Neha found testing the real screens

From a walkthrough on 16 Dec, after 53 merged. The payslip
previews now work — that part is confirmed good. These are what is
still wrong.

Branch: `feat/60-screens-found-in-testing`, cut from **green
main**. Commit in parts, push, open the PR, stop. Never merge.

## 1. Roles and permissions renders every group on one page

`frontend/src/modules/settings/pages/RolesPermissionsPage.tsx`

Line 190 draws the group buttons — Company, People, Users,
Payroll, Performance, Workplace, Projects, Time and leave. Line
207 then does `areas.map(...)` and renders **all eight**, one
after another, on the same page.

There is no `activeGroup` state anywhere in the file. **The tabs
are decoration.** Clicking one does not change what is shown, so
the page is one enormous scroll of every permission in the
product.

Make the tabs real: one group is selected, only that group's
table renders. The selected tab is visibly selected. Deep links
keep working.

While you are in there: the role tabs (HR Admin / Manager /
Employee) sit above the group tabs, so two tab rows stack. Check
that the selected role and the selected group are both obvious at
a glance — right now a person cannot tell what they are looking
at.

## 2. The template editor opens with a blank preview

`PayrollTemplatesPage.tsx:432` — "The preview follows the draft,
a moment after the last change."

So the preview only renders **after** something changes. Open the
editor on a saved template and the whole right-hand side is
empty, under a header saying "All changes saved."

Load the preview **on open**, from the saved options, before any
edit. Then keep following the draft as it does now.

An empty half-screen is worse than the grey bars 53 removed —
at least those looked deliberate.

## 3. The templates page layout

Neha's words: the list above and the template cards below does
not look good.

The left rail (Regular payslip, Final settlement payslip, Salary
certificate, Salary revision letter, Bonus letter) and the card
grid are two separate blocks stacked with a lot of empty space
between them.

Put the rail and the cards side by side: picking a kind on the
left changes the cards on the right, without the page jumping.
The cards keep their real previews.

Use the `shared/ui` primitives. No inline styles.

## 4. Notifications is still boring — third time

Neha has said this three times, and it has been marked done
twice. The page has `Card` and `DataTable` now, and it is still a
wall of checkboxes.

What is actually wrong: every row looks the same, so nothing
tells you what matters. Fix the **information design**, not the
components:

- Group by who is affected, not only by module
- Make the common case obvious — most rows are "in app" only, a
  few also send email; that difference should be visible without
  reading every row
- "Edit template" is an action in a sea of checkboxes. Give it a
  consistent place and make it look like an action.
- A recipient who cannot receive a notification shows nothing,
  not an empty box that reads as unticked

If after this it still reads as a spreadsheet, say so in the
report rather than marking it done.

## 5. Exit clearance — no way to add a new item

Scope now works: Company-wide or a department. Good.

But Neha reports there is no way to add a **new item** on the
screen as it stands. Each function (IT, Finance, HR) has one text
box and an Add button, and no list of what has already been
added — the screen says "No items: a plain sign-off" even after
items exist, or the added items are not shown back.

Reproduce it: add an item, reload, and see whether it appears.
Then fix whichever it is — the add failing, or the list not
rendering what was added. **Say which it was.**

While there: the three functions are hardcoded to IT, Finance and
HR by a database check constraint. Neha may want more. Do not
change it in this package — **note in the report** what it would
take.

## Gate

`./scripts/preflight.sh`, no flags, green, watched, locally.
Every failure fixed in one pass before pushing.

Items 1, 2 and 5 change behaviour and need tests. Items 3 and 4
are presentation and must not change what is saved.

## Report

- Item 1: how the group tabs filter now, and how a deep link
  still lands on the right group.
- Item 2: confirmation the preview renders on open, before any
  edit.
- Item 5: whether the add was failing or the list was not
  rendering — and what it would take to allow more clearance
  functions than IT, Finance and HR.
- Item 4: your honest read on whether Notifications is now
  genuinely better, or still a grid with nicer borders.
