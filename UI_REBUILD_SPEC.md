# EMS Pro — UI Rebuild Spec

Source: Neha's page-by-page testing document, 18 December 2026.
Everything below came from that document. Nothing here is invented except
the lines marked **DECISION** — those are answers to questions Neha asked
inside the document.

This file is the single record of those findings. Neha does not have to
repeat any of it.

---

## PART A — CROSS-CUTTING RULES

These are not one-page fixes. Each one repeats on many screens. Fix the
rule once, apply it everywhere, and most of Part B disappears with it.

### Rule A1 — Permission decides what is rendered, not what is rejected

Today the frontend draws every control and lets the backend refuse on save.
That is a frontend bug, not a backend success.

The rule, per permission level from `app/core/permission_catalogue.py`:

| Level | What the user sees |
|---|---|
| `none` | The nav item does not exist. The route does not exist. If it is a card inside a page, the card is not rendered. **Never** an empty page saying "you do not have access". |
| `view` | Page or card renders read-only. No Add, no Edit, no Delete, no Save. Not greyed out — **absent**. |
| `operate` | Add / Create appears. Edit appears only where the catalogue allows it. |
| `configure` | Everything. |

A user must never be able to click a control whose request the backend
will refuse. If a 403 reaches the screen, the frontend asked a question it
should not have asked.

HR is not a special case. HR sees whatever the owner granted HR — the same
rule, read from the same catalogue.

### Rule A2 — No duplicate page header

If the navbar or sub-navbar already names where you are, the page must not
repeat that name as a heading.

Flagged by Neha on: Settings, Account Settings, Company profile, Employee
fields, Employee code, Documents, Reimbursements, Payroll Setup / Raises /
Reimbursements, Performance Summaries, My Performance Goals, Projects,
Timesheet, Attendance, Shift, Rotation, Leaves, Holiday, Optional holiday,
Notifications, Approvals, Leave Time & Leave.

This is a sweep across every page, not a list of exceptions.

### Rule A3 — Three scopes, each with its own sub-navbar

My Space / Team / Organization. This repeats across Home, Leave,
Attendance, Timesheet, Performance and LMS in Zoho, and EMS has it nowhere.

Critical point Neha made: **the sub-navbar items must change per scope.**
Today Home shows the same items under Team as under My Space. That is
wrong. Team has its own items; Organization has its own.

### Rule A4 — Three view modes wherever records are listed

List · Table · Calendar, with a weekly / monthly toggle where a calendar
makes sense, plus a date-range filter (this week / last week / custom).

Applies to: leave, team-on-leave, holidays, attendance, shift, shift
rotation, calendar.

### Rule A5 — Saved custom views (one component, reused)

Zoho's "Create View" is a single reused component. Build it once:

- View name
- Permission: only me / all employees / specific users, departments, roles or locations
- Column picker (every stored field offered)
- Criteria builder
- Set as default

Reuse on: Employees, Departments, Designations, Leave, Attendance,
Timesheet, Assets.

This replaces the "customize column" option that exists today and does not
work.

### Rule A6 — Every user count is clickable

Anywhere a count of people is shown — Designation, Grade, Employment type,
Employee fields, Department — clicking it opens the filtered list of those
people, and clicking a row opens that person's profile. Same component
every time. One user or fifty, the behaviour is identical.

### Rule A7 — Approvals are actioned where they are shown

On Home and on dashboards, a pending item (leave, attendance,
regularization, goal, reimbursement, clearance) must be approvable,
rejectable and viewable **inline**. No redirect to another page. Neha's
words: make it easy, not confusing.

### Rule A8 — Import is template-first

1. User clicks Import.
2. System offers a **CSV template** containing every field EMS stores for
   that record type.
3. Columns that are NOT NULL in the database carry a `*` in the header.
4. A note above the table reads: fields marked `*` are required.
5. User fills it and uploads.
6. Validation runs. On any error the whole file is refused with a clear
   per-row, per-field message (wrong number format, wrong name, missing
   required field, and so on).

There is currently no upload path at all — only export.

### Rule A9 — Settings pages are configuration, not a copy of the live page

The holiday settings page and the payroll settings page were copied from
their live screens, which is why the holiday one is grey. A settings page
configures the feature. It does not reproduce it.

---

## PART B — PAGE BY PAGE

### B1. Home (admin)

1. Remove the "Executive Account — Attendance Exempt / Check-in tracking is
   disabled for your account by policy" block.
2. Work Schedule "View" jumps straight to `/shifts`. A normal user will not
   expect that. Open the schedule in context instead.
3. Restyle the profile strip (Activities / Feeds / Profile / Approvals /
   Leave / Attendance / Goals, email, role, Open My Account) to match the
   Zoho reference Neha supplied.
4. Overview, Dashboard and Calendar belong to **My Space only**. Today Team
   shows the same calendar and the same dashboard — wrong.
5. Team gets its own sub-navbar, with content configurable from Settings.
6. Organization scope: drop the greeting; show the whole organization
   across every business location and unit.
7. Approvals on Overview must be actionable inline (Rule A7), in colourful
   cards.
8. Leave requests the same — approve, reject, view, all from Overview.
9. Attendance and goals the same.
10. Quick links: let the user add their own entries — they type a name and
    a URL, only the name shows, the URL is what opens.
11. Calendar: grid is too small. Proper squares. Weekly and monthly views.
    Every day clickable. On any date — past, today or future — the user can
    add a note, a task or a reminder, with a time. When the time arrives a
    popup appears (top or bottom of screen): meeting, deadline, birthday,
    whatever was set.

**DECISION — what else belongs on Home, per main navbar item**

Neha asked for suggestions. Industry standard for a Zoho-class HRMS home:

| Card | Scope | Why |
|---|---|---|
| Who's out today | My Space + Team | The single most-used HR widget |
| Birthdays & work anniversaries this week | All | Neha already wants birthday reminders |
| Pending approvals, by type, with counts | Team + Org | Entry point to Rule A7 |
| Attendance status right now (in / out / on leave / not marked) | Team + Org | Replaces opening the attendance module |
| My leave balance, by type | My Space | Most common self-service question |
| Open positions / onboarding in progress | Org | Only once onboarding exists |
| Probation ending in 30 days | Team + Org | Already have `ProbationDecision` |
| Documents expiring | Org | Needs a document-expiry field first |
| Payroll run status | Org | Owner-level; shows where this month's run stands |

### B2. Employees

12. Employee photo must render in the directory list (round avatar).
13. Owner chooses which columns appear, via the Rule A5 view builder: add,
    rename, delete, save. The saved layout is what the list shows.
14. Import per Rule A8. No on-screen edit option — the view builder covers
    it.
15. The existing "customize column" control does not work.
16. Sub-navbar: **Directory → Insights → HR Process → Delegation →
    Onboarding → Offboarding**.
17. Insights: charts on live data, interactive and clickable. Count vs
    percentage toggle — selecting percentage leaves only that trend in the
    visual.
18. Departments: Rule A5 columns, plus the audit log already recorded, so
    the owner can see who changed what and when.
19. Designations: Rule A5 columns.
20. HR Process: one dedicated page to change an employee's location,
    designation or department, with an effective date. Possible today only
    by going inside each employee.
21. Groups: move out of Settings into Employees.
22. Delegation: new page — assign responsibility to another person.
23. Offboarding: sub-items **Track offboarding · Manage request ·
    Clearance**. Clearance lists every asset assigned to the leaver, plus
    finance, plus whatever else the admin configured. Employee clears each
    item → it goes to the department head → on approval the item turns
    green. The tracker shows pending items with a reason written by the
    department head, and that reason is visible to the employee. Cycle
    types: resignation, termination, deceased.

### B3. Org chart

24. The name filter does not work.

### B4. Assets

Neha's full spec. None of this is built.

25. Assets gets its own main navbar entry.
26. Admin creates asset categories.
27. Configuration for HR so HR can assign. Department head or HR can assign
    only when the admin has granted it (Rule A1).
28. Per item: first handler, second handler, full history record.
29. Damage → either an F&F claim, or, if the person is not leaving, a
    salary deduction.
30. HR or the department manager raises the damage as a deduction; it
    appears automatically in the next pay run with the amount and the
    detail.
31. HR can then carry forward, part-pay, or override — payroll already
    supports all three.
32. Depreciation: the system computes the item's value after depreciation
    against its real value over elapsed time. The approver may override the
    computed figure, and chooses whether it is recovered from salary or
    from F&F. Either way it reflects in the next pay run.
33. Return flow: the employee submits the item to a head they choose. The
    head approves or rejects with a reason. On **both** paths photographs
    may be attached. For damage: a dropdown for the defect level, then free
    text for detail, then images. Everything goes up to the next level for
    the value decision.

### B5. Chat

34. Slack-style layout.
35. Attachments.
36. `@` mentions.
37. History retained one year.
38. The employee's profile photo is their chat avatar.
39. Colourful, real-feeling UI — current version is boring.
40. Solid backend.
41. Popup on a new message.
42. Chat is for every user, not role-gated. It currently does not offer
    colleagues to chat with.

Current state: backend module complete; `ChatPage.tsx` is 226 lines.

### B6. Leave

43. Sub-navbar: **Apply leave · My Data · Leave summary · Requests · Shift ·
    Team on leave · Holidays**.
44. Rule A4 view modes on the three that need them.
45. Team on leave: who is out, in list / table / calendar, filtered by this
    week / last week / custom range.
46. Holidays — list view and calendar view. Creation form (from Zoho):
    name, date, shift applicability (all employees on the selected shifts
    on that date become applicable), classification, description, number of
    days before the reminder email goes out, customizable email template,
    notify applicable employees via feed, reprocess leave applications
    already filed for that date and adjust balances. Shift-based holiday
    overrides location-based holiday. Import option.
47. Shift shown weekly and monthly.

### B7. Attendance

48. My Data / Team split.
49. My attendance: three view modes.
50. Team: whole-company attendance, arranged so every employee is visible
    at once — a dense grid, not a calendar. Monthly tabular view. Filter by
    role and department. Employee search.
51. My Data also carries my shift (weekly and monthly).
52. Company shift lives under the Company sub-navbar after Attendance →
    Shift: global criteria and every running shift. Rotation is handled by
    shift, so a night shift for one person is a shift assignment, not a
    separate feature.

### B8. Payroll

53. `/payroll` opens `/payroll/payslip` directly. It should open the
    payroll structure first.
54. Remove "Welcome Neha! Owner / Org Head at anaya."
55. F&F statement does not open.
56. Two links collide (blue and green).
57. F&F should appear only for people in a notice period.
58. F&F needs a real screen, not a bare link.
59. Remove the "Documents" sub-heading (Rule A2).
60. Reimbursements: remove the "Payroll Setup / Raises / Reimbursements"
    header (Rule A2).
61. Widen the screens so they fit.
62. Print opens a window that is not a page layout.
63. Closing print leaves a full payslip tab behind.
64. Download opens the print dialog. Download must download.

### B9. Performance

Neha's requirements are already written in `PERFORMANCE_SPEC.md` and
`PERFORMANCE_BUILD_PLAN.md`. Nothing from package 58 onward has been built.
Verified 18 Dec 2026: `AppraisalTemplate`, `RatingBand`, `MultiRater` and
`ReviewRater` do not exist in `app/modules/performance/models.py`.

65. Layout is compacted; the heading line and the button are misaligned.
66. Sub-navbar should come directly, with a **Create cycle** button.
67. Remove the blurb "End-of-cycle appraisals, final ratings distribution,
    and compensation revisions / Performance Summaries".
68. Remove duplicate headers; fix where Add goal sits.
69. Missing and required: normalization, bell curve, multi-rater, reviewer
    levels, rating bands, module weights, KRA, competency, skill set — the
    whole of `PERFORMANCE_SPEC.md`.
70. Manager view: the whole team, with working goals, who updated them, and
    live charts.
71. Appraisal combines the three: KRA + competency + goal.
72. Navbar: **Cycle review** → (Appraisal cycle · PIP · Separation), then
    **Summaries**.
73. Summaries is the whole performance dashboard on live data: interactive,
    every element clickable, a click opens a popup with the number behind
    it, and from there a drill-down to the detail list. Widgets can be
    shown or hidden.
74. Template creation: 8–10 steps. Cycle run: 8 steps.

**DECISION — charts for the Performance Summaries dashboard**

Neha asked for 3 to 10 or more, all on live data, all clickable. These are
the ones a Zoho-class product carries, in the order they earn their place:

1. **Rating distribution (bell curve)** — count of employees per rating
   band, with the normalized curve overlaid. Click a bar → that band's
   employees.
2. **Cycle completion funnel** — self → manager → reviewer → published,
   with counts dropping at each stage. Click a stage → who is pending.
3. **Goal status** — not started / in progress / at risk / achieved /
   missed. Click a slice → those goals.
4. **Goal progress over time** — line per month across the cycle, so the
   owner sees whether progress is real or back-loaded.
5. **Rating by department** — grouped bars; shows which department rates
   softer than the rest, which is exactly what normalization exists to fix.
6. **Rating by manager** — the same question one level down. The single
   most-used chart in a real appraisal review.
7. **Competency heatmap** — competency on one axis, department on the
   other, average score in the cell. Click a cell → those scores.
8. **Self vs manager gap** — scatter or diverging bar of the difference.
   Large gaps are where the conversation is needed.
9. **Nine-box grid** — performance against potential. Click a box → that
   group.
10. **PIP count and outcome** — open, completed, converted to separation.
11. **Appraisal-to-hike link** — rating band against the revision granted,
    which is how a finance team checks the cycle was applied consistently.
12. **Overdue reviews by days late** — operational, and the one HR actually
    chases.

The first six cover a normal cycle. The rest are worth the widget toggle.

### B10. Projects

75. Remove the duplicate header. Detail work comes later.

### B11. Timesheet

76. Remove the duplicate header and the blurb.
77. Needs a main navbar and a sub-navbar.

**DECISION — Timesheet navigation**

- My Space: My timesheet · My jobs · Submit for approval
- Team: Team timesheets · Approvals · Utilization
- Organization: All timesheets · Billable vs non-billable · Export for payroll

### B12. Settings — admin

78. Remove the "Settings" and "Account Settings" headers (Rule A2).
79. Sign-in & security: buttons too long, make them smaller. Use a grey
    toggle; when on, the default system colour.
80. "Where you are signed in" lists the same device six times. Show
    distinct devices only; a new row when the device is new.
81. Company profile & locale: fields and boxes are too small.
82. Work location carries a lighter grey — remove it.
83. Notice period screen still exists. Remove it.
    (`settingsNav.ts:37`, `ModuleSettingsPages.tsx:9`.)
84. People → employee code: duplicate header twice.
85. Organization / Departments & Teams currently prints its rules as text
    ("Every department needs a code: No", "Levels allowed: 5", and so on).
    Replace with a **Configure department** action; the rules, and who may
    create a department, live inside it.
86. Employee fields: remove the inline sentence "Always shown and required:
    the product relies on it." Put it on hover instead — "required" or
    "cannot be changed", in the wording the industry uses.
87. Field creation: a field created by mistake cannot be deleted.
88. The validation error appears above the form, so while creating a field
    further down you must scroll up to read it. Show it at the point of
    action.
89. Designation: the user count is displayed but not clickable (Rule A6).
90. Grades: same (Rule A6). Plus hierarchy L1 / L2 / L3 / L4, where the
    admin can define their own code names and structure — numbers, letters,
    ascending or descending (1 is highest, or 10 is highest, their choice).
    This is set once at company level and inherited everywhere a level is
    written or read.
91. Employment type: same (Rule A6).
92. Profile changes: too few options.
93. Exit reasons: the admin can add their own reasons, saved for their
    company only.
94. Attendance settings: the Remove button sits badly in the layout.
95. Attendance settings: cascading dropdowns — pick Employee and the second
    dropdown lists employees and accepts typing; pick Department and it
    lists departments; Location lists the company's locations; Role lists
    roles. Properly sized. Applies to every such filter on the page.
96. Attendance override page: the Remove button is misplaced.
97. The filter on the following page works well — keep it.
98. Shift: duplicate header.
99. Rotation: duplicate header; the card and the O card show the same
    number.
100. Leaves: duplicate header.
101. Leaves: "what is return below January 1?" — unexplained label, needs
     checking.
102. Holiday settings is grey because it was taken from the live holiday
     page, and it duplicates it. Same for optional holiday. Decide what
     configuration actually belongs here (Rule A9).
103. Payroll settings was taken from Payroll Setup. Settings is for
     configuration (Rule A9).
104. Payroll settings: the filter is above but the results appear below
     rather than on one screen. Add the missing payroll configuration —
     whether tax is shown, and the rest.
105. Performance settings: the configuration Neha specified is absent.
     Today the page has Cycle basics, Rating scale and Question bank only.
106. Approvals page: good, remove the duplicate header.
107. Notifications: remove the duplicate header.
108. Roles & permissions: today all eight groups render on one page and the
     group buttons are decoration (`RolesPermissionsPage.tsx` — there is no
     `activeGroup` state; line 207 maps every area). Split into a page per
     sub-header, filtered from above. Add more configuration per
     sub-feature where it makes sense.

**DECISION — Profile change request options**

Neha asked what else belongs there. Standard set:

- Which fields an employee may request a change to (checkbox per field)
- Which fields change immediately versus which need approval
- Who approves: reporting manager, HR, department head, or a named role
- Whether supporting proof must be attached, and for which fields
- Whether the old value is retained in history (it should be, always)
- Auto-approve below a threshold (for example a phone number) while
  identity fields always need approval
- Notification on approval and on rejection, with a mandatory reason on
  rejection

**DECISION — more pages inside Company settings**

- Business units / legal entities (separate from locations)
- Company documents and policy library, with acknowledgement tracking
- Financial year and payroll calendar
- Numbering formats (employee code, asset code, request IDs) in one place
- Holiday calendars per location
- Working-week patterns per location
- Data-retention and archival rules
- Company-wide announcement defaults

### B13. Employee self-service

109. Three dashboard designs were shown. Neha leans to the customizable
     one. If that is chosen, remove the My Space option from that page.
     **DECISION: build the customizable one.** It is the only one that
     survives contact with different roles, and it is the one Neha
     described in detail.
110. Customizable layout: clock card smaller; side card beside it; the
     numbers in one row of small cards; the rest below.
111. Home gets three sub-navbars: **My Space** (own customizable
     dashboard) · **Team** (department and group dashboard — does not
     exist) · **Organization**.
112. Calendar is the third, with the same two or three views, and tasks,
     exactly as on the admin side.
113. Employee dashboard currently shows admin-style content. It must differ.
114. **Org chart for a normal employee — DECISION: yes, visible, read-only.**
     Every HRMS of this class shows it to everyone. It is how a new joiner
     learns who to ask. What it must not expose is salary, rating or any
     personal field — only name, photo, designation, department and
     reporting line. Rule A1 governs the rest.
115. Notice period / F&F from the employee side: a Submit action, where the
     employee chooses which head they are submitting to. That head sees
     "this person says they submitted this item — did you receive it?" and
     approves or rejects with a reason. Defect path: a dropdown for how
     damaged, then detail text, then images. Photographs may be attached on
     approval too, to record condition. Everything travels to the level
     above for the value decision, which follows B4 items 32 and 33.
116. Chat: the same white UI for every user.
117. Leave: remove the "Leave Time & Leave" header. Two pages only — Leave
     (apply) and Requests (status).
118. Attendance: remove the duplicate header. Three sub-navbars —
     **Attendance · Shift schedule · Calendar**. Remove the calendar from
     the shift schedule page; use the weekly / monthly view toggle instead.
119. Payroll: a red popup appears on click.
120. Payroll opens the payslip directly.
121. Remove "Welcome Diya Sharma! Senior Backend Dev at Infiria Systems."
122. Remove the "Documents" and "Reimbursements" sub-headings — they are
     sub-navbar items (Rule A2).
123. Print and download carry the same bugs as the admin side (B8, 62–64).
124. Goals: remove the "My Performance Goals" header. Employee performance
     needs its own sub-navbar, different from the admin view.
125. Projects: remove the duplicate header; the navbar goes above as a
     proper navbar; there is a full-screen bug; the round image must render
     properly.
126. The scrollable area ends on the last image and Log out, which looks
     wrong. On a small screen it fits correctly — removing Assets from that
     navbar may resolve it on its own.
127. The company name must sit **below** the logo, and the logo centred,
     not off to one side.
128. Settings: remove the duplicate headers. Clicking Company opens a page
     with no navbar. If there is genuinely only one page, make it My
     Account, with the sign-in & security card inside it.
129. Employee settings has too few options.

---

## PART C — WHAT THIS MEANS FOR THE BUILD

129 items. Attempting them page by page will take months and will
reintroduce the same bug on the next page.

The order that actually saves time:

| # | Package | Why first |
|---|---|---|
| 1 | Rule A1 — permission-driven rendering | It is a correctness and security issue, and it changes how every page is written. Doing it after the rebuild means rewriting the rebuild. |
| 2 | Rule A2 — header sweep | Mechanical, touches ~30 files, closes ~25 of the 129 items in one pass. |
| 3 | Rule A5 — saved views + column chooser | One component. Unblocks Employees, Departments, Designations, Leave, Attendance, Assets. |
| 4 | Rule A6 — clickable user counts | One component. Closes four Settings items. |
| 5 | Rule A3/A4 — scope sub-navbars and view modes | The structural change. Everything else hangs off it. |
| 6 | Rule A8 — import templates | Self-contained. |
| 7 | Performance (packages 58–64) | Already specified; nothing built yet. |
| 8 | Assets | Already specified in `work_prompt_54.md`; extend with B4 items 29–33. |
| 9 | Chat | Full rebuild. |
| 10 | Remaining per-page items | What is left after rules 1–6 have swept through. |

Packages 1, 2, 3, 4 and 6 are each one branch, each small, each independently
testable. They are also the ones that stop the same complaint recurring on
the next screen Neha opens.

---

## PART D — STILL OPEN

Items from the document that need a decision from Neha, not from code:

1. Holiday settings and optional holiday settings — what configuration
   belongs there, now that the live page is being removed from it (B12,
   102).
2. Leaves settings — what "return below January 1" was meant to mean
   (B12, 101).
3. The Automation tab, the fifth Performance tab in Zoho, is still missing
   from `PERFORMANCE_SPEC.md` — Neha has not sent it.
4. Projects detail — deferred by Neha ("will make projects in details
   later").

---

## PART E — ADDED 18 DECEMBER (second message)

### E1. Every dashboard is role-specific

Four audiences, four different dashboards. Not one dashboard with pieces
hidden — four designs, each built for who is looking at it.

| Role | What the dashboard is for |
|---|---|
| **Employee** | Their own working day. Leave balance, today's attendance, their goals, their pending requests, their payslip, their team's calendar. Nothing about anyone else's pay, rating or record. |
| **Manager** | Their team. Who is in, who is out, approvals waiting on them, team goal progress, their team's appraisal state, probation and review dates coming up. Scope is `team` or `department`, never `company`. |
| **HR** | The process. Onboarding and offboarding in flight, clearance queue, open approvals across the company, payroll run state, documents expiring, headcount movement. What HR sees is whatever the owner granted — Rule A1 decides, not the role name. |
| **Owner / admin** | The organization. Every location and business unit, headcount, cost, payroll status, cycle completion, attrition. |

A thing that is not meant for an employee must never appear on their
dashboard. Rule A1 governs this: not rendered, not hidden, not greyed.

### E2. My Space / Team / Organization is the standard, everywhere

Already stated as Rule A3. Restating because it applies without exception:
Home, Leave, Attendance, Timesheet, Performance. Each scope carries its own
sub-navbar items. Never the same items repeated under a different scope.

### E3. Manager screens are first-class, not a filtered admin view

Wherever a manager has a part to play, they get their own screen built for
that part. Performance especially:

- Team goals, with who updated what and when
- Reviews waiting on them, as a queue
- **Multi-rater: if a reviewer is selected as a rater, the rating screen for
  that reviewer must exist.** Selecting raters without a screen for them to
  rate on is a dead end.
- Their team's position in the normalization / bell curve, read-only
- Their approvals, actioned inline (Rule A7)

### E4. Performance template creation — 10 steps

The template builder is a 10-step wizard. A step may not be skipped if it is
required, and the template cannot be saved until every required step passes
validation. Step content is specified in `PERFORMANCE_SPEC.md`.

### E5. Performance cycle run — 8 steps

Running a cycle is an 8-step wizard. Same rule: the cycle cannot start until
every step validates.

### E6. Payroll run — 6 steps, with a blocking error log

The HR payroll-run page is a 6-step wizard.

**The run must not proceed while any error is open.** This is the important
part and it is what is missing today:

- Each step validates before the next unlocks.
- Every failure is written to an error log visible on the page.
- Each entry states **what the error is** and **what it is blocking** — not
  a generic failure message. "Employee X has no salary structure assigned,
  so gross cannot be computed" is the standard. "Validation failed" is not.
- The log lists every error at once, not the first one.
- The run button stays unavailable until the log is clear.
- An error the user may override (where the business allows it) is marked as
  overridable, records who overrode it and why, and stays in the log as
  overridden rather than disappearing.

---

## PART D — ANSWERS (replacing the earlier open questions)

### D1. Holiday and optional-holiday settings — decided

The live Holidays page was copied into Settings, which is why it is grey and
why it duplicates itself. Settings holds rules only:

- Leave year the holiday calendar follows
- Whether optional holidays are offered at all
- How many optional holidays an employee may claim per year
- Who approves an optional-holiday claim, or whether it is automatic
- Default reminder: how many days before a holiday the email goes out
- The default holiday email template
- Whether a new holiday reprocesses leave already applied for that date
- Whether shift-based holidays override location-based holidays (default: yes)
- Which locations have their own holiday calendar

Creating, editing and listing actual holidays stays on the live Holidays
page. It does not belong in Settings.

### D2. "Return below January 1" — identified

It is the **leave year boundary**, not a return of anything. Found in
`frontend/src/modules/settings/components/LeavePolicyTab.tsx`; the existing
test calls it "Change the leave year to January".

What it controls: the month the leave year starts. On that date balances
reset and `year_end_action` plus `carry_forward_limit` are applied — both
are real columns on `LeaveType`.

The label is unclear and should be rewritten to say what happens, for
example: *Leave year runs 1 January – 31 December. On 1 January, balances
reset and carry-forward is applied.*

### D3. Performance Automation tab — still needed

Zoho's Performance settings has five tabs. Four are captured in
`PERFORMANCE_SPEC.md`. The fifth, Automation, has not been sent. One
screenshot closes it.

### D4. Projects — deferred by Neha, no action.

---

## PART F — ADDED 18 DECEMBER (third message)

Automation tab is **dropped for now**. Neha: not building automation yet.
Fix what exists first.

### F1. Backends built with no screen — audited

I compared every backend route decorator against every API call in the
frontend. **467 endpoints exist. 14 have no frontend caller.**

Coverage is better than expected. These are the fourteen:

| Endpoint | What it is | Verdict |
|---|---|---|
| `/performance/potential-bands` | The potential axis of the nine-box grid | **Build the screen.** Nine-box is already on the Summaries chart list. |
| `/assets/checklist-items/suppressions` | A department switching off a company clearance item | **Build it.** This is the half of WP53 item 2 the agent dropped silently. |
| `/auth/notice-period-defaults` | Notice period defaults | Screen exists but is the wrong screen — see B12 item 83. Wire this into Company settings and delete the standalone page. |
| `/auth/attendance-settings` | Attendance defaults | Wire into Attendance settings. |
| `/payroll/structures/{employee_id}/pf-settings` | Per-employee PF override | **Build it.** Statutory override with no UI is a support ticket waiting to happen. |
| `/jobs/rate-sources`, `/jobs/rate-sources/{id}` | FX rate sources | Platform console. Super-admin screen. |
| `/jobs/rate-drafts`, `/jobs/rate-drafts/{id}` | FX rate drafts awaiting approval | Platform console. Super-admin screen. |
| `/jobs/payroll-stats` | Payroll job statistics | Platform console. |
| `/attendance/{shift_id}/assign-department` | Assign a shift to a whole department | **Build it.** Assigning shifts one person at a time is the complaint behind B7. |
| `/attendance/regularizations/attachments/{filename}` | Download a regularization attachment | Link it from the regularization row. |
| `/departments/{employee_id}/education/{id}/unverify` | Undo a verification | Add to the verify control as a toggle. |
| `/departments/{employee_id}/experience/{id}/unverify` | Same, for experience | Same. |

So the real problem is **not** missing wiring. It is that screens which do
exist are thin, badly laid out, or duplicated from another page. That
matches what Neha found by testing.

### F2. Performance feedback — new requirement

Admin writes feedback questions. The questions live on the **manager's**
page. The manager answers them for each employee.

The answers do **not** expire with the cycle. They stay attached to the
employee's performance summary.

The reason, in Neha's words: a new manager joining the company can read
them and understand that employee. So:

- Questions are authored once by the admin and reused across cycles.
- A manager answers per employee, per cycle.
- Answers are stored against the employee, not against the manager, so a
  change of manager does not lose them.
- The employee's performance summary shows the full history of answers,
  oldest to newest, with the cycle and the manager who wrote each.
- A manager who inherits a team can read everything previous managers
  wrote. That is the point of the feature.

### F3. Skills on the performance summary

Skills belong on the same summary, alongside KRA, competency and goals.
A new manager must be able to see what the person is actually good at
without asking anyone.

### F4. Filtering, with a screen

Every performance list gets a real filter bar, not a search box: cycle,
department, manager, rating band, status, date range. The filter sits
above the list and the results render on the same screen (this is the
complaint in B12 item 104 about payroll settings — the same mistake must
not be repeated here).

### F5. Calendar reminders must actually fire

Stated plainly because it is the part that is easy to half-build: a
reminder set for a date and a time fires at that date and time. Not on
page load, not on next login. The popup appears while the user is in the
app, and the reminder survives a refresh.

Applies to: meetings, deadlines, birthdays, work anniversaries, tasks and
notes, on both the admin and the employee calendar.

### F6. Projects follows the common rules

No separate treatment. Projects obeys Rules A1 to A9 like every other
module: permission-driven rendering, no duplicate header, saved views,
clickable counts, three view modes. Deeper project features come later.

---

## PART G — EXPANDED SUGGESTIONS

Neha asked for more options wherever suggestions were requested.

### G1. Main navbar — what each module's sub-navbar should carry

| Module | My Space | Team | Organization |
|---|---|---|---|
| **Home** | Overview · Dashboard · Calendar | Team overview · Team calendar · Approvals · Department dashboard | Org dashboard · Announcements · Org calendar |
| **Employees** | My profile · My documents · My requests | My team · Team documents · Probation due | Directory · Insights · HR Process · Delegation · Onboarding · Offboarding · Groups |
| **Leave** | Apply · My leave · My balance · My requests | Team on leave · Approvals · Team balances | Leave summary · Holidays · Leave reports |
| **Attendance** | My attendance · My shift · Regularize | Team attendance · Approvals · Team roster | Company attendance · Shifts · Rotation · Penalties |
| **Payroll** | My payslips · My reimbursements · My tax declarations | Team raises · Team reimbursements | Structures · Pay run · Inputs · Statements · F&F |
| **Performance** | My goals · My appraisal · My feedback | Team goals · Reviews waiting · My ratings to give · Team summary | Cycles · Appraisal cycle · PIP · Separation · Summaries |
| **Timesheet** | My timesheet · My jobs · Submit | Team timesheets · Approvals · Utilization | All timesheets · Billable split · Payroll export |
| **Assets** | My assets · Request an asset · Return | Team assets · Assign · Approvals | Register · Categories · Assignments · Damage · Depreciation |
| **Projects** | My projects · My tasks · My time | Team projects · Team allocation | All projects · Clients · Billing · Reports |

### G2. More configuration worth adding

**Company**
- Business units and legal entities, separate from locations
- Policy library with read-acknowledgement tracking
- Financial year and payroll calendar
- All numbering formats in one place: employee code, asset code, request IDs
- Holiday calendar per location
- Working-week pattern per location
- Data retention and archival
- Announcement defaults
- Probation period defaults per grade or employment type
- Notice period defaults per grade (replacing the standalone page)

**People**
- Which fields are mandatory at onboarding versus later
- Duplicate detection rules (email, phone, PAN)
- Rehire policy: whether an old employee code is reused
- Employee code format and whether it is editable after creation
- Default reporting manager when a department has no head

**Attendance**
- Grace period, and how many per month before a penalty
- Half-day thresholds
- Whether a missed punch auto-raises a regularization
- Geo-fence or IP restriction per location
- Who may edit attendance after the month closes

**Leave**
- Accrual on joining: pro-rata, full, or none
- Whether leave can be applied for past dates, and how far back
- Whether a negative balance is allowed, and the limit
- Encashment rules per type
- Who sees a leave reason, and who only sees the dates

**Payroll**
- Whether tax breakdown is shown on the payslip
- Which components appear on the payslip and which stay internal
- Rounding rule per component
- Arrears handling
- Who may override a computed figure, and whether a reason is mandatory
- Payslip release date relative to pay date

**Performance**
- Whether self-appraisal is mandatory
- Whether an employee sees their manager's rating before publication
- Whether ratings are visible to the employee at all
- Who may override a normalized rating
- Whether a rating links to a salary revision, and who approves it
- How long feedback answers are retained (default: forever)
