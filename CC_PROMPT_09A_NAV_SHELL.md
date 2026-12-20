# PACKAGE 9A — NAVIGATION, SHELL AND THE OUTSTANDING UI DEFECTS

Read this whole file before you touch anything.

**This package runs BEFORE package 9.** Everything built after it
inherits the navigation, so fixing the shell first means the payroll
and performance screens slot into a correct frame instead of being
rewired later.

**Branch: `feat/nav-09a-shell`**

Neha has raised every item below more than once. Several have been
reported as fixed and are still there. **Open each screen in a
browser and confirm before claiming any of them done.**

---

## WHAT EXISTS

| File | Lines | Role |
|---|---|---|
| `frontend/src/app/AppLayout.tsx` | 2,230 | the shell, the rail, the sub-navbar |
| `frontend/src/app/moduleNav.ts` | 338 | the one nav table — scopes and their items |
| `frontend/src/app/ScopeNav.tsx` | 108 | draws the scope tabs and sub-navbar |
| `frontend/src/app/routeAccess.ts` | — | `ROUTE_ACCESS`, the guard |
| `frontend/src/modules/settings/layout/SettingsNav` | — | settings' own nav |

`moduleNav.ts` is the right shape — **one table, one component**.
Keep that. This package changes how it is *rendered* and what the
labels *say*, not the fact that it is a single table.

---

## PART A — THE HOVER FLYOUT (the main change)

Today the user clicks a rail icon, the page changes, and the
sub-navbar appears afterwards. Neha wants the navigation visible
**before** committing to a click.

**A1 — Hovering a rail icon opens a flyout card** to the right of the
rail, listing that module's navigation. It appears on hover and on
keyboard focus, and closes on mouse-out, Escape, or selecting an
item.

**A2 — The flyout shows the module's scopes and their items**, from
`moduleNav.ts`. Nothing new to author — it is the same table,
rendered as a card instead of a horizontal bar.

**A3 — A scope with sub-items opens a second level inside the card.**
Neha's own example, which is the acceptance test:

> Hover **Payroll** → the card lists the scopes → choose
> **Organization** → its items appear → choose **Structures** →
> Structures opens **with its first sub-tab, Salary Structures,
> already selected**.

**A4 — Selecting anything navigates and closes the card.**

**A5 — Permission still decides.** An item the person cannot open is
**absent** from the flyout, not greyed (Rule A1). A scope with no
visible item is not drawn. A module with nothing visible shows no
rail icon at all.

**A6 — It must work without a mouse.** Tab moves along the rail,
Enter or Space opens the flyout, arrows move inside it, Escape
closes. Touch: a tap opens the flyout, a second tap on an item
navigates.

**A7 — Keep the horizontal sub-navbar too.** The flyout is for
getting somewhere; the sub-navbar shows where you are. Both exist.

---

## PART B — WHAT THE NAVIGATION IS CALLED

**B1 — "My Space", "Team" and "Organization" say nothing about what
is inside.** Replace `SCOPE_LABELS` in `moduleNav.ts` with labels
that name the content **per module**, not three words reused
everywhere.

The scope *mechanism* stays — `my` / `team` / `org` keep their keys
and their permission meaning. Only the **displayed label** becomes
module-specific. Add a per-module label override to the table, with
the current three as the fallback.

Suggested, and you may improve on them — say what you chose and why:

| Module | `my` | `team` | `org` |
|---|---|---|---|
| Payroll | My Pay | Team Pay | Company Payroll |
| Performance | My Performance | My Team's Reviews | Company Performance |
| Leave | My Leave | Team Leave | Company Leave |
| Attendance | My Attendance | Team Attendance | Company Attendance |
| Projects | My Work | Team Projects | All Projects |
| Timesheet | My Timesheet | Team Timesheets | Company Timesheets |
| HR | My Profile | My Team | People |

**B2 — Every item label says what the screen does.** No bare nouns
where a noun is ambiguous. "Structures" in payroll is "Salary
Structures". "Inputs" is "Payroll Inputs".

**B3 — The labels differ per role because the table already filters
by permission** — an employee sees "My Pay" and nothing else, a
manager sees two tabs, HR sees three. **One table, one design, three
outcomes.** Do not write a navbar per role.

---

## PART C — DEFAULT SELECTION

**C1 — Opening a module selects its first visible scope and that
scope's first visible item.** Not all of them, not none of them.
"Visible" means after the permission filter, so an employee's first
item is not necessarily HR's.

**C2 — Opening a screen with sub-tabs selects the first sub-tab.**
Structures opens on Salary Structures, not on an empty frame.

**C3 — Returning to a module remembers where you were** for that
session. Session storage is enough; this is a convenience, not state
to persist.

---

## PART D — THE LAYOUT DEFECTS

**D1 — The blank gap between the main navbar and the sub-navbar.**
Visible on the payroll pages; Neha has screenshotted it. Find the
cause — a stale wrapper, a fixed height, a margin on a removed
header — and fix it **in the layout**, not by nudging a margin on one
page. Then check every module for the same gap and say which ones had
it.

**D2 — Pages that render grey and empty.** Neha reports these are
still there. Walk every route in `ROUTE_ACCESS`, open each one, and
list any that render nothing, render a grey block, or error. Fix
them. **A route that cannot render is worse than a route that does
not exist** — if a screen genuinely is not built, remove it from the
nav rather than leaving a dead entry.

Report the list in your reply even if it is empty.

**D3 — Notice period appears twice.** `NoticePeriodSettings` is in
`ModuleSettingsPages.tsx` **and** the same fields render on
`CompanyLocalePage`. Neha has reported this repeatedly. Decide which
one is the real home, delete the other, and update the tests and the
nav. Say which you kept.

---

## PART E — THE PERMISSIONS PAGE

**E1 — One page holding every permission is unusable.** Split
`RolesPermissionsPage` by module — the same grouping the rail uses.
A left list of modules, the selected module's capabilities on the
right, with each capability's level and scope.

**E2 — Show the effect, not only the switch.** For the selected role,
state in plain words what the chosen level and scope mean: *"Can run
a pay run for the whole company, cannot change salary structures."*
A permission matrix nobody can read is how wrong grants happen.

**E3 — Search across all permissions**, because splitting into
modules makes one hard to find.

**E4 — Bulk-set a module** — set every capability in a module to one
level at once, then adjust individually.

---

## PART F — PERFORMANCE PERMISSIONS, SPLIT PROPERLY

Neha's instruction: creating a template, running a cycle and
assigning people are **different jobs** and must be separately
grantable. Add these capabilities to
`app/core/permission_catalogue.py`:

| Capability | What `configure` allows | What `operate` allows |
|---|---|---|
| `performance.templates` | create, edit, delete templates | — |
| `performance.cycles` | change cycle settings | create, start, close a cycle |
| `performance.assignment` | — | assign KRAs, goals, competencies, skills to people |
| `performance.multirater` | set the rules | select raters for others |
| `performance.normalization` | — | normalize a cycle |
| `performance.hike` | set the policy | propose and approve hikes |
| `performance.publish` | — | publish results |

So one HR user may build templates and never run a cycle; another may
run cycles and never change a template. **Admin holds all of them by
default and may grant any subset.** This is the same split as payroll
(D1 in `DECISIONS.md`).

Wire them into `ROUTE_ACCESS` and the existing route-policy tests so
an unclassified performance route fails the suite, as payroll routes
already do.

---

## PART G — CHAT

Package 7 built chat. These are the defects Neha reports.

**G1 — The chat window sits in the middle of the screen. It belongs
bottom-right**, as a docked panel: collapsed to a bar with an unread
count, expanding upward, closable, and **not covering the page
behind it**. It must not move when the page scrolls.

**G2 — Group chats.** The backend has `kind` on `chat_threads`, so
groups are modelled. The UI has no way to create one. Add: create a
group, name it, add and remove members, leave a group. Who may create
one follows the chat permission already in the catalogue.

**G3 — Emoji render wrongly.** Find out why — most likely a font
stack that does not include an emoji family, or escaping on the way
in or out. Fix it at the cause. Add a test with a multi-byte emoji
and one with a skin-tone modifier, since those break differently.

**G4 — An emoji picker**, because typing them is not realistic on a
desktop.

**G5 — Chat themes.** A per-user background theme for the chat panel
— a small set of supplied options, including a plain one, stored per
user. Keep it to backgrounds and accent colour. **Do not ship
copyrighted or character artwork** — generate simple patterns and
gradients, or use plain colours.

---

## PART H — REMINDERS THAT ACTUALLY REMIND

**H1 — The problem.** Package 3 built reminders, but they only fire
while the app's tab is open. Neha's words: it should work like an
alarm or a stopwatch — it reminds you whether or not you are looking
at it.

**H2 — Ask for notification permission, properly.** Use the browser's
Notification API. **Do not ask on page load** — ask the first time
the user sets a reminder, with one line explaining why. If they
decline, never ask again automatically, and show the in-app reminder
instead.

**H3 — Deliver outside the tab.** Register a **service worker** so a
reminder fires when the tab is in the background or closed. The
server owns the schedule; the client does not hold a timer. Prefer
the Push API if the infrastructure allows; otherwise the service
worker checks on activation and on a periodic sync.

**H4 — Be honest about the limit.** A browser that is fully quit
cannot be reached without a push service. If push is not configured,
say so **on the reminder settings screen** — "reminders arrive while
your browser is running" — rather than silently failing. Rule 14
applies to promises as well as buttons.

**H5 — Never two reminders for one event.** If the in-app reminder
fired, the notification does not, and the other way round.

**H6 — Email fallback**, on by default for reminders more than an
hour away, since email is the one channel that always arrives.

---

## PART I — THE STANDING SCREEN BAR

Applies to everything you touch here, and to every package after.

- **design-system primitives only** — `frontend/src/shared/ui/`. No
  inline styles, no raw colours, no one-off spacing
- loading, empty and error states designed, not afterthoughts
- every popup and form: title, close control, Escape, focus on the
  first field, consistent button order, errors on the field
- long lists: filter, sort, search, saved views, bulk select
- the admin's screen, the manager's screen and the employee's screen
  are **different screens**, never one with controls hidden
- **open it in a browser.** vitest passing is not a screen working

---

## RULES THAT APPLY TO EVERY LINE

- `company_id` from the verified JWT only
- another tenant's resource returns **404, not 403**
- never log or return a secret
- **Rule 13** — never display a figure the backend did not compute
- **Rule 14** — a control either does the thing or it is not rendered
- permission-driven rendering per A1 of `UI_REBUILD_SPEC.md`
- no heredocs, no `python -c`

---

## WHAT DONE LOOKS LIKE

1. Hovering Payroll → Organization → Structures opens Structures with
   Salary Structures selected. Works with a mouse and with a keyboard.
2. Scope labels read "My Pay", not "My Space", and differ per module.
3. No blank gap between the main navbar and any sub-navbar, on any
   module.
4. Every route in `ROUTE_ACCESS` renders something real. The list of
   what was broken is in your reply.
5. Notice period exists in exactly one place.
6. The permissions page is split by module and says in words what each
   grant allows.
7. Template, cycle, assignment, multi-rater, normalization, hike and
   publish are separately grantable, and an unclassified performance
   route fails the suite.
8. Chat docks bottom-right, groups can be created, emoji render, a
   picker exists, themes work.
9. A reminder set for two minutes' time fires **with the tab in the
   background**. If push is not configured, the settings screen says
   what the limit is.
10. The seven self-checks in `CC_OVERNIGHT_2.md` pass.

---

## S1 to S10 — THE STANDING RULES

Identical to `CC_PROMPT_09_PAYROLL_HOME.md` sections S1 to S10, with
these substitutions:

- **branch:** `feat/nav-09a-shell`
- **previous package:** 8, `feat/payrun-08-six-steps`. Merged → cut
  from `origin/main`. Not merged → cut from package 8's branch and say
  so
- **next package:** 9, `CC_PROMPT_09_PAYROLL_HOME.md`
- **commits:** five or six is the guide — nav, labels, layout
  defects, permissions, chat, reminders are natural parts
- **mutation testing:** this package adds no money code, so Part G of
  prompt 9 does not apply. Say so rather than skipping silently

Read S1 to S10 from that file and follow them. In particular **S3a**,
on resuming after your usage limit renews: work out from the
repository where you stopped, re-read `CONTINUE.md`, `BLOCKERS.md`,
`PACKAGE_LOG.md` and `ROADMAP.md`, treat anything marked ANSWERED as
an instruction, and open your first reply with what is committed and
what is left.

---

## ONE WARNING

This package is **large** — it touches the shell, every module's nav,
the permissions page, chat and reminders. If you cannot finish all of
it to the bar in Part I, finish **Parts A to D** completely, push
that, and leave E to H in `BLOCKERS.md` with what remains.

**A half-built navigation is worse than the current one.** Parts A to
D are the foundation everything else sits on. Do not start Part G
until A to D are done and verified in a browser.
