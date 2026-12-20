# PROJECTS SPEC — the whole module

Written by Claude for Neha, 19 December 2026.

**Source.** The full English transcript of the Zoho Projects 8
introductory webinar that Neha supplied, plus the repo at `23094f4`.

**Confidence.** That transcript is clean, complete and in English —
the best source of the five. Almost nothing here is reconstruction.
Where I am adding a judgement of my own rather than reporting the
source, I say so.

**The honest headline.** This is the largest of the three areas by a
wide margin. Gantt with dependencies, baseline and critical path is
weeks of work on its own. Part K proposes four passes so something
usable ships early. **Neha decides the split.**

---

## PART A — THE HIERARCHY

**N1 — Five levels.** Projects follows the waterfall structure:

```
Project → Milestone → Task list → Task → Subtask
```

Completing a group of subtasks completes a task; a group of tasks
completes a task list; a group of task lists completes a milestone.

**N2 — A milestone is a progress marker**, a short-term goal within the
bigger picture. It is flagged **internal** (visible to project users
only) or **external** (visible to client users too).

**N3 — A task list is a to-do list** holding tasks and subtasks.
Nothing more. It is the grouping level, not a work item.

**N4 — EMS is missing two of the five levels.** Today EMS has Project,
Milestone and Task. There is **no task list** and **no subtask** —
`Task` has no parent. Both are needed, and adding them touches every
task query.

---

## PART B — CROSS-CUTTING RULES

**N5 — Two populations, not one.** **Portal users** are colleagues.
**Client users** are the customer. A client user is a different kind of
account with its own profile, and much of the module is hidden from
them. This is a real multi-tenancy question EMS has not faced: a client
user belongs to the company's portal but must never see internal
milestones, internal forum posts, other clients' projects, or any
figure not meant for them.

**N6 — Profile versus role.** A **profile** defines permissions — what
features you can reach. A **role** is the hierarchy you occupy. They
are separate and both are editable, with new ones creatable. EMS
already has the right bones in `PermissionLevel` × `PermissionScope`;
profiles map onto capabilities and roles onto the reporting line.

**N7 — A project is private or public.** **Private**: only project
users can view and access it. **Public**: portal users may view, follow
and comment, while project users retain full access. This is a per-
project switch and must be enforced in the backend, not the UI.

**N8 — Layouts are per project and per task.** A layout is the set of
fields on the form. The default is the standard layout; an admin edits
it by dragging fields in, naming them, marking them mandatory, and
adding to layout. **Statuses are customisable in the same place** — add
a status, give it a colour and a name, reorder, apply.

**N9 — Rule 13 and Rule 14 apply.** Completion percentages, rolled-up
progress, utilization, plan-versus-actual, critical path — all computed
by the backend. A control either does the thing or it is not there.

**N10 — Permission-driven rendering**, per A1 of `UI_REBUILD_SPEC.md`,
and the My Space / Team / Organization scopes of A3.

**N11 — This is where drag and drop belongs.** Unlike payroll (L56 in
`PAYROLL_SPEC.md`), Projects earns it in five genuine places:

1. Kanban cards between columns, which changes status
2. Gantt bars to move or resize, which changes the schedule
3. dragging a task onto a less-loaded person in resource utilization
4. dragging fields into a form layout (N8)
5. rearranging dashboard and homepage widgets

---

## PART C — THE HOMEPAGE AND THE SHARED MODULES

**N12 — Two homepage tabs.** **Personal** — widgets for my tasks, all
tasks, expenses, all issues, issues for my team members and more,
rearrangeable and customisable. **Portfolio** — all project activity:
project status report, project ownership report, project group report
and more, with filters and customisable widgets.

**N13 — Feed.** An automated activity stream, like a social feed, that
notifies a user whenever someone acts in a project they are associated
with. Comments and attachments allowed.

**N14 — Status.** User-generated updates across all associated
projects. Distinct from Feed, which is automated.

**N15 — Activity stream.** An audit trail of all project activity.

**N16 — Feed and Status both support `@`-mentioning users and
`#`-mentioning tasks or bugs.** Worth noting EMS already has a mention
system in chat (package 7) — reuse it rather than writing a second one.

**N17 — Discuss.** An internal collaboration space with real-time chat
and audio/video meetings. New conversation → pick a project → title →
add. **Judgement of mine:** EMS already has chat with threads,
attachments, mentions and read state. Discuss should be that chat
scoped to a project, not a new subsystem.

**N18 — Calendar.** Project activities, meetings, events and tasks,
colour-coded, with colouring by project, by module or by assignee, and
month / week / day views. Add activity → work item type, project,
title, start and end dates, comments. **EMS already built a calendar in
package 3** — extend it.

**N19 — Documents.** A central repository of files and folders with
access managed in place.

**N20 — Forums.** Topic discussions with a title, description,
attachments, a category, an internal/external flag, and a type —
**Q&A, sticky post, or announcement** — plus who gets notified.

**N21 — Global add and global search.** A single control to add any
work item from anywhere, and one search across the whole portal.

---

## PART D — PROJECT CREATION

**N22 — From a template or blank.** New project opens a gallery of
**industry-specific templates** — software/IT, construction,
manufacturing, marketing and more. Picking one populates the project.
Blank opens the full form.

**N23 — The project form.** Name · owner · template · start and end
dates · **strict project** (no work item may fall outside the scheduled
dates) · description · group · additional details · which tabs this
project shows · private or public (N7) · layout, editable in place (N8).

**N24 — Groups.** Projects can be grouped, and the list managed by
group.

**N25 — The project list.** All active projects with status, start
date, end date and more. **List view** and **Gantt view**, predefined
views, and user-created custom views.

**N26 — The project detail page** carries the description, project
information and additional details.

**N27 — The project dashboard.** Widgets: milestone status, work item
progress, budget status, issue status and more. Rearrangeable and
customisable.

---

## PART E — THE THREE VIEWS

**N28 — List view behaves like a spreadsheet.** This is the single most
important ergonomic in the module and it matches what Neha asked for in
payroll (L12 in `PAYROLL_SPEC.md`). Click a task title, edit, press
Enter, saved. Same for status, priority and completion percentage.

- **Add column** from a list, or create a new custom field
- **Move columns** by dragging
- **Right-click a column** → apply a filter, insert a column before or
  after
- **Right-click a cell** → move, clone, create task, add subtask and
  more
- group by milestone or by task list
- predefined and custom views
- import and export
- an **automation** tab for workflow rules (Part I)

**N29 — Gantt view.** Colour-coded bars against the project timeline,
resizable and movable, each showing date, owner, title and overdue
state, each toggleable. Daily, weekly, monthly, quarterly and yearly.
Add a task inline. Expand to full screen; collapse for quick edits.
A legend explains each bar.

**N30 — Four dependency types**, all four required:

| Type | Meaning |
|---|---|
| **Finish to start** | the dependent task cannot begin until the parent finishes |
| **Start to start** | the dependent cannot begin until the parent has started |
| **Finish to finish** | the dependent cannot complete until the parent finishes |
| **Start to finish** | the dependent can complete when the parent is about to begin |

Created by dragging from one bar to another. Clicking a dependency
shows predecessor and successor, allows changing the type, and allows
a **lag time**.

**N31 — Baseline, slippage, variance.** The **baseline** is the
original schedule, drawn as a black line. **Slippage** is the
difference between the baseline and the current start date. **End
variance** is the difference between the original and current end
dates.

**N32 — Critical path and slack.** The **critical path** is the longest
stretch of dependent activities that cannot be delayed without delaying
the project; enabling it turns those tasks red. **Slack** is the
acceptable delay in a task without delaying the project; tasks with no
slack are critical, the rest are non-critical.

**N33 — Shading on a bar shows completion percentage.**

**N34 — Kanban view.** Tasks as cards on boards, sortable by status,
task list, priority or percentage. Predefined views. Choosable display
fields. Default or compact card. Collapse subtasks. Collapse columns to
show only the ones wanted. **Drag a card to another board to change
it** — no detail page needed.

---

## PART F — THE TASK

**N35 — Creating a task.** Name · layout (editable) · description ·
attachments · team · owner · start and end dates · the rest of the
basic fields.

**N36 — The task detail page.** Associated team, owner, status, due
date, start date, priority, duration, completion percentage.

**N37 — Reminders.** Based on the due date **or** a specific date;
daily, on the due date, or a set number of days before; with a time and
the users to notify.

**N38 — Recurring tasks.** Frequency, how often, when it ends, and
whether to retain comments and subtasks.

**N39 — Also on the page:** comments, subtasks, logged hours,
dependencies, and a **status timeline** showing how long the task spent
in each status.

---

## PART G — ISSUES

**N40 — The issues module mirrors tasks** with different terminology —
**severity** instead of priority, **reporter** instead of owner, and so
on. Same views, same detail page, same reports. Build it as the task
module with a configurable vocabulary, not as a second implementation.

---

## PART H — TIMESHEETS AND FINANCE

**N41 — Three ways to log time.** A **global timer** — pick a task,
start, pause with a note, resume, stop, and the entry saves itself.
**Manual** entry. **Weekly bulk** entry.

**N42 — The timesheet report** groups by user or by date, with list,
grid and calendar views.

**N43 — Billable time becomes an invoice.** Submitting a timesheet
marked billable can generate an invoice to send to the client.

**N44 — Finance.** Generate and record invoices. Create an invoice,
fill the details, save.

**N45 — EMS already has the foundation here, and in places is ahead.**
Measured 19 December.

`TimeEntry` carries: task, project, employee, date, hours,
description, `is_billable`, status, `approved_by`, `approved_at`,
`rejection_reason`, `is_overtime`, `overtime_multiplier`,
`overtime_amount`. Five endpoints — create, list, update, approve,
delete. `TimesheetsPage` is 1,502 lines. `ProjectMemberRate` exists,
and rates per member are the hard part.

**Where EMS is ahead of the source:** overtime with a multiplier and a
computed amount, and a proper approval flow with a rejection reason.
The webinar shows neither. Keep both.

**N45a — What is missing, and why the timer is the awkward one.**

| Missing | Note |
|---|---|
| **Global timer** | The real gap. See below |
| **Weekly bulk entry** | A week-by-task grid, fill the cells, submit once |
| **Grid and calendar views** | List exists; these do not |
| **Group by user / group by date** | A grouping control on the report |
| **Invoice from billable time** | See D12 — generate the document, nothing more |

**The timer needs a model change.** `TimeEntry` stores a **date and a
number of hours**, which is a finished record. A running timer is a
different thing: it has a start moment, pauses, and no end yet. Two
ways to do it, and this is a judgement of mine:

- add `started_at` / `ended_at` to `TimeEntry` and treat a row with no
  `ended_at` as running, or
- a separate `TimeTimer` row per user that writes a `TimeEntry` when
  stopped

**Take the second.** A half-finished `TimeEntry` would appear in every
report, every total and every approval queue while it is still running,
and every query would need to exclude it. A separate running-timer
record keeps the timesheet tables clean, enforces naturally that a
person has one timer at a time, and survives the browser closing — the
timer lives on the server, not in the tab.

**N45b — Timer behaviour.** Pick a task → **Start**. **Pause** accepts
a note and keeps the elapsed total. **Resume** continues. **Stop**
writes a `TimeEntry` with the accumulated hours, the task, the project
and the notes, and clears the timer. If the user never stops it, it
does not silently run for a week — after a configurable idle limit it
stops itself at the limit and flags the entry for the user to correct.
Nobody should discover 80 billable hours on Monday.

**N45c — Timesheets feed payroll.** The nav already carries *Payroll
export* under the timesheet organization scope. Overtime recorded here
is the same overtime that appears in **step 3 of the pay run**
(P30 in `PAYRUN_SPEC.md`), by the propagation rule in L48 of
`PAYROLL_SPEC.md` — recorded once, surfaced wherever it is needed,
never re-entered.

---

## PART I — AUTOMATION

**N46 — Blueprints.** A visual workflow of **statuses** (what stage a
task is in) and **transitions** (the link that moves it between two
statuses). Drawn as boxes: white for statuses, grey for transitions.

For each transition the admin configures what happens **before, during
and after**: update the owner, send an email, update fields, run a
custom function, call a webhook. The webinar's example is a recruitment
pipeline where clearing a written test moves the candidate to technical
interview, reassigns the owner, forwards the transcripts and emails the
candidate.

**N47 — Workflow rules.** Trigger actions on criteria. The example:
whenever a task is filed in a named project **and** priority is high —
set the end date to seven days from entry, associate the responsible
team, and set a reminder notifying all of them daily until it is
finished. Actions also include updating custom fields, webhooks,
custom functions and email alerts.

**N48 — Judgement of mine:** blueprints and workflow rules are a
rules-engine product in their own right. They are genuinely useful and
genuinely large. They belong last (Part K).

---

## PART J — REPORTS

**N49 — Resource utilization.** Whether a person is fully occupied, has
time to spare, or is overloaded. **Bar view** and **heat map view**.
Legends for allocated hours, allocated percentage, available hours,
available percentage. Daily, weekly, monthly. **Green is optimally
allocated, red is over-allocated**, and **dragging a task from an
overloaded person to one with spare capacity rebalances them** (N11.3).

**N50 — Plan versus actual.** Planned hours come from the work hours
allocated to a user's tasks; actual hours come from their timesheet and
timer entries. The difference is the progress signal.

**N51 — Task and issue reports.** Status, milestone, priority, owner
and more, with switchable chart types, custom parameters, and PDF
export.

---

## PART K — BUILD ORDER

**N52 — Four passes. Decided 19 Dec; this does not need approving.**

In plain words: **pass 1 is a working project tracker. Pass 2 adds
time and money. Pass 3 adds the timeline chart. Pass 4 adds automatic
rules and the customer's own login.** Each pass is usable on its own.
Nobody waits for pass 3 to start using the module.

| Pass | Contents | Why here |
|---|---|---|
| **1** | Task list and subtask levels · project creation with templates, layouts and custom statuses · list view with spreadsheet editing · Kanban with drag · task detail with reminders, recurrence, subtasks and comments · project dashboard · basic task reports | The smallest thing a team can actually run a project on |
| **2** | Timesheets, global timer, weekly bulk entry · plan versus actual · resource utilization with drag-to-rebalance · issues module · forums | Highest value per day of work, and most of the model already exists |
| **3** | **Client users** — login, client profile, the external/internal split enforced everywhere · invoices from billable time | **Neha confirmed 19 Dec this is a real selling point**, so it comes before Gantt |
| **4** | Gantt — bars, four dependency types, lag, baseline, slippage, variance, critical path, slack | The real engineering. Worth nothing until pass 1 exists, and nobody is waiting on it |
| **5** | Workflow rules | A rules engine. See D13 — blueprints are not being built |

**N53 — Why this order.** Pass 1 gives something usable. Pass 2 is
where EMS's existing time-entry and rate models pay off. **Pass 3 moved
up** because a customer login that is part of the pitch should not sit
behind the heaviest piece of work in the module. Gantt is weeks and
benefits nobody until there are tasks to plot, so it drops to pass 4.

**N54 — The internal/external flags go in during pass 1 regardless.**
Project member type, and the internal/external flag on milestones,
forum posts and documents, land in the first migration and are enforced
in every query from day one — even though no client can log in until
pass 3. Retrofitting a second user population into a tenant model is
how data leaks happen. See D10.

---

## PART L — WHAT EXISTS, WHAT IS MISSING

**Exists.** Models: `Project`, `ProjectMember`, `ProjectMemberRate`,
`Task`, `TaskComment`, `TimeEntry`, `Milestone`, `ProjectDocument`.
34 endpoints. Frontend: `ProjectsListPage`, `ProjectDetailPage`,
`TimesheetsPage`. `Task` already carries a `position` column, so
ordering — and therefore drag — has somewhere to land.

**Missing, by pass:**

*Pass 1* — task lists; subtasks (`Task` has no parent); task start date
and completion percentage; project templates; layouts and custom
fields; custom statuses; the spreadsheet list view; Kanban; reminders;
recurring tasks; status timeline; the project dashboard; groups;
private/public enforcement.

*Pass 2* — the global timer; weekly bulk entry; plan versus actual;
resource utilization; the whole issues module.

*Pass 3* — everything Gantt. No dependency model exists at all.

*Pass 4* — blueprints; workflow rules; client users; forums; invoices.

**One structural note.** `Project` inherits `Base`, not `TenantBase`,
though it carries a `company_id`. Worth checking it has the RLS policy
every tenant table is supposed to have before building on top of it.

---

## PART M — OPEN QUESTIONS

- **Q1 — Does the four-pass split work?** This is the decision that
  unblocks everything else.
- **Q2 — Client users.** A second user population with its own profile
  is a significant piece of multi-tenancy work. In scope at all, or is
  EMS internal-only for now?
- **Q3 — Discuss.** Reuse the chat from package 7 scoped to a project,
  as I recommend, or build separately?
- **Q4 — Invoicing.** Does EMS issue invoices to clients, or does that
  belong in an accounting system the company already has?
- **Q5 — Blueprints.** Worth it, or is a simpler per-project status
  flow with no transition actions enough?
