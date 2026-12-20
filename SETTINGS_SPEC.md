# SETTINGS_SPEC — configuration, navigation and support

Written 2026-12-20 by Claude, from Neha's brief of 20 December.
Items are numbered **S1–S58**. Where this document and `DECISIONS.md`
disagree, `DECISIONS.md` wins.

---

## PART A — WHAT ALREADY EXISTS (verified in the repo, 20 Dec)

Read this before building. Most of the engine is there; the gap is
coverage and screens, not foundations.

| Piece | Where | State |
|---|---|---|
| Settings catalogue | `app/core/settings_catalogue.py`, 859 lines | **56 settings** defined |
| `SettingSpec` dataclass | same file | key, section, label, description, type, default, permission, change_level, choices, min, max, pattern, places, column |
| Setting types | `SettingType` enum | decimal, integer, boolean, text, choice, timezone, weekdays, choices, date |
| Company values | `company_setting_values` (`identity/models.py:420`) | one JSONB row per company per changed key; no row = catalogue default |
| **Per-scope overrides** | `company_setting_overrides` (`identity/models.py:433`) | **already supports per person / group / department / location / employment type**, with a note field |
| Typed columns | `company_settings` (`identity/models.py:291`) | `weekend_days`, `leave_year_start_month`, `payroll_working_days_basis` stay as real columns because SQL predicates read them |
| Settings nav | `frontend/src/modules/settings/layout/settingsNav.ts` | 9 groups, ~35 items, each with a permission `key` and `min` level |
| Settings shell | `SettingsLayout.tsx`, 93 lines | two rows: group tabs, then that group's items |
| Settings pages | `frontend/src/modules/settings/pages/` | 22 page files |

**The catalogue is closed** — an unknown key is refused, and a test
keeps every setting's permission key inside the permission catalogue.
Any new setting must be added there, not invented at the call site.

So the honest statement of the problem: the registry is good, the
**coverage is thin (56 keys for a whole HRMS)** and the **screens do
not show off what the registry can already do** — above all the
per-scope override, which is built and almost invisible.

---

## PART B — CONFIGURABILITY (S1–S18)

### B1 The principle

**S1.** If a company could reasonably want it different, it is a
setting. Not a constant, not a hardcoded string, not a magic number in
a service. When you find one while building anything, move it into the
catalogue in the same commit.

**S2.** Nothing is hardcoded to one country. A setting that only makes
sense in India carries a country condition; it does not appear for a
company set to another country.

**S3.** Every setting shows, on its own row: its label, a one-line
description in plain words, its current value, **where that value came
from** (company value, scope override, or system default), and who
changed it last with when. "System default" is a visible state, not a
blank.

**S4.** Every setting can be reset to the system default in one click,
and the screen says what that default is before you click.

### B2 Coverage — fill the catalogue out

**S5.** Audit every module against S1 and add what is missing. The
current 56 keys are a starting point, not the target. Work module by
module: identity, hr, time_leave, payroll, performance, projects,
assets, chat, platform. For each, list the behaviours a company might
want to change, and add the ones that pass S1.

**S6.** Record the audit in `PACKAGE_LOG.md`: per module, how many
keys existed, how many were added, and which candidates you rejected
and why. A rejected candidate with a reason is a real answer; silence
is not.

**S7.** Do not add a setting whose only effect would be cosmetic drift
between tenants in the same screen layout — configurability is about
business rules and content, not about letting every company invent a
different information architecture.

### B3 Per-scope overrides — make the built feature visible

**S8.** `company_setting_overrides` already stores per person, group,
department, location and employment type. Today almost nothing shows
it. Every overridable setting gets an **Overrides** control on its row:
a count badge when overrides exist, opening a panel that lists each
one with its scope, value, note and who set it.

**S9.** Adding an override is: pick scope type, pick the scope,
set the value, optional note. Removing it is one click and the row
returns to the company value.

**S10.** The row shows the **effective value for a named person** on
demand — pick an employee, see what they actually get and which rule
produced it. This is the single most useful thing the override engine
can offer and it does not exist yet.

**S11.** Which settings are overridable is declared on `SettingSpec`,
not guessed by the screen. A setting that is not overridable shows no
Overrides control at all (rule 14 — a control either does the thing or
it is not there).

### B4 Change safety

**S12.** Changing a setting writes an audit entry: key, old value, new
value, scope, actor, timestamp. In the same commit as the change.

**S13.** A setting whose change affects money or statutory output
(pay basis, working-days basis, statutory switches, rounding) shows a
confirmation naming **what will change and from when**, and never
applies retroactively to a finalized payroll period.

**S14.** Settings have a **history**: the last changes to a key, with
actor and timestamp, readable from the row. Read from the audit log,
not a second table.

**S15.** Bulk reset: select several settings in a section and reset
them all to default in one action, with a confirm listing them.

**S16.** Search across every setting by label, description or key,
from any settings screen, with the result naming its section.

**S17.** Export the company's full settings as a file, and import it
into another company the admin owns. Import is a preview-then-apply
flow showing every value that would change. Statutory and
country-specific settings are excluded from import.

**S18.** A **changed-from-default** filter, so an admin can see at a
glance everything their company has customised.

---

## PART C — THE SETTINGS LANDING (S19–S26)

**S19.** `/settings` opens on a **service grid**, not a form. Tiles in
a responsive grid, grouped under section headings, each tile carrying
an icon, the service name, and a one-line description of what is
inside. This replaces landing straight on "Profile and password".

**The grid's contents are fixed by Part J (S59–S74): twenty-one boxes,
their pages, and what goes in them.** Build that structure; do not
invent a second one.

**S20.** Each tile shows a small count when the company has customised
something inside it, so an admin can see where they have diverged from
defaults without opening every page.

**S21.** A tile the user may not open is **not rendered** — not greyed,
not disabled. The grid shows only what this person can actually use
(rule 14). The permission `key` and `min` already on every nav item
drive this; the logic exists in `visibleNav`.

**S22.** Search at the top of the grid filters tiles **and** individual
settings inside them (S16), so typing "overtime" finds both the
Overtime tile and the overtime rounding setting three levels down.

**S23.** The existing two-row tab shell (`SettingsLayout.tsx`) stays
for the inside of a service — group tabs on row 1, pages on row 2 —
but the landing is the grid. Do not delete the layout; it works.

**S24.** Breadcrumb on every settings page back to the grid, and the
grid is reachable from the settings icon in the top bar from anywhere.

**S25.** Recently changed: a short strip on the grid showing the last
few settings anyone in the company changed, each a link straight to
that row. Read from the audit log.

**S26.** Empty, loading and error states are designed for the grid and
for every panel inside it. Design-system primitives only, no inline
styles, money formatted with the company currency.

---

## PART D — NAVIGATION (S27–S38)

### D1 The hover fly-out

**S27.** Hovering the sidebar icon of a module opens a **card beside
the icon** listing that module's sub-navigation. The user picks an
item from the card and goes straight there, without opening the module
first. Keyboard reaches it the same way; this is not mouse-only.

**S28.** Where a sub-navigation item has its own children (Payroll →
Organization → salary structure, …), the card shows them nested inside
the same card rather than opening a second floating layer.

**S29.** Hover opens, moving away closes, clicking an item navigates
and closes. The card never covers the thing the user is reading.

### D2 Default open state

**S30.** Opening a module opens its **first** navigation item and that
item's **first** sub-item — not every item expanded, and not a blank
page. Payroll → Organization opens on Salary Structure.

**S31.** The gap between the main nav bar and the sub nav bar is a
layout defect on several screens. Fix it once in the shell, not per
page.

**S32.** The "direct pages" that render grey are a defect, not a style.
Find the cause in the shell and fix it there.

### D3 Scope

**S33.** Navigation is not only "My space". Every nav tree has the
scopes the person's permissions allow — `my`, `team`, `org` — and
shows them as named sections, not as a hidden toggle. The scope table
already exists in `frontend/src/app/moduleNav.ts`.

**S34.** Four audiences — **employee, manager, HR, admin** — get
**different navigation**, built from permissions, **and the same
visual design**. One nav component, four trees. Never four components.

### D4 Personalisation

**S35.** A person may **reorder** their own nav items and **pin**
favourites to the top. Stored per user. This never grants access to
anything their permissions do not already allow.

**S36.** An admin may **rename** a nav label for the whole company
(a company that calls departments "practices" says "practices"), and
may **hide** a nav item the company does not use. Hiding is not a
permission — a hidden item is simply not offered; permissions still
decide who could have seen it.

**S37.** Reset-to-default for both the personal and the company nav
customisation, each separately.

**S38.** Nav customisation is a setting in the catalogue like anything
else, stored through the registry, not a new bespoke table.

---

## PART E — ROLE SETTINGS SURFACES (S39–S45)

**S39.** Four settings surfaces, one per audience, each a real screen
and not a filtered view of the admin one:

| Audience | What they configure |
|---|---|
| **Employee** | their own profile, password, sign-in security, notification preferences, language and timezone, payslip delivery preference |
| **Manager** | their team's defaults where permitted — approval delegation while away, team notification preferences, which columns their team lists show |
| **HR** | everything operational: people lists, policies, templates, leave, attendance, payroll inputs, performance cycles |
| **Admin / owner** | everything HR has, plus company profile, locations, roles and permissions, security policy, integrations, billing-facing settings, audit log |

**S40.** A setting appears on exactly one surface. If HR and admin both
configure it, it lives on the HR surface and the admin surface links to
it. No duplicated form.

**S41.** **Approval delegation** (S39, manager): a manager going away
names a delegate and a date range; approvals route to the delegate for
that window and the audit entry names both people. This does not exist
today.

**S42.** Each surface has its own landing grid per Part C, showing only
that audience's services.

**S43.** Switching audience is not a toggle on one page. A person sees
the surfaces their permissions give them, as separate entries.

**S44.** Every surface is built from the same components. Four screens,
one design language, no copy-paste divergence.

**S45.** Build as many pages as the work needs. Do not merge unrelated
settings onto one long page to keep the page count down.

---

## PART F — SUPPORT (S46–S52)

Neha's brief: *admin can access the support team; the page's email
stays blank; super admin sets directly which mail and number it goes
to, and the template, for other companies as well.*

**S46.** A **Support** service on the admin settings grid. From it an
admin raises a ticket to the product's support team: subject,
description, category, attachments, and the company and actor captured
automatically.

**S47.** The admin never sees or types a support address. The contact
screen shows **no email and no phone number** — only the form and the
ticket list.

**S48.** Where that ticket goes is **platform configuration, set by the
super admin**, not by the company: destination email, destination
phone or channel, and the message template. Stored once at platform
level and applied to **every** company.

**S49.** Per-company overrides of the destination are allowed for the
super admin, for a company on a different support plan. Absent an
override, the platform default applies.

**S50.** The template is editable by the super admin with named
placeholders for company, actor, category, subject, body and ticket
id. A placeholder that does not resolve renders as empty, never as the
raw token.

**S51.** The company sees its own ticket history with status, and a
reply thread. It never sees other companies' tickets — the usual
tenant rule, 404 for another tenant's ticket, with an isolation test.

**S52.** Super admin screens for support live under the platform area,
not inside a company's settings. A company admin cannot reach them.

---

## PART G — PAYSLIP AND DOCUMENT TEMPLATES (S53–S58)

Neha's brief: *that payslip PDF editing screen — it is still the same
five options above and all template documents below, which is not
good.* The page is
`frontend/src/modules/settings/pages/PayrollTemplatesPage.tsx`, reached
from Settings → Payroll → "Payslip and letter templates".

**S53.** Rebuild it. The current shape — a row of options on top and a
flat list of documents underneath — is the thing to replace, not
decorate.

**S54.** The new screen is a **template list and a live preview side by
side**. Picking a template shows what it will actually produce, with
real sample data from the company, updating as settings change.

**S55.** Editing is **section by section on the preview itself**, not a
form that describes a document elsewhere on the page. Click the header
block to edit the header. Click the earnings table to choose its
columns.

**S56.** Per template: which blocks appear, their order, the logo, the
colour, the font size, which earning and deduction components show,
whether year-to-date columns appear, the footer text, and the
signatory. Each of these is a catalogue setting (S1), not a bespoke
column.

**S57.** Several named templates per company, one marked default, and
assignment of a template to a location, department or employment type
through the existing override engine (S8) rather than a new mechanism.

**S58.** Download a real PDF preview before saving, and a visible
record of which template produced any payslip already issued — a
payslip's own template is frozen at issue and never changes under it.

---

## PART H — HOW THIS SPLITS INTO PACKAGES

| Package | Parts | Why it is its own package |
|---|---|---|
| **Settings A — engine and coverage** | B (S1–S18) | Backend-heavy: catalogue audit, new keys, override API, audit, history, import/export. Everything else depends on the keys existing. |
| **Settings B — landing and surfaces** | C (S19–S26), E (S39–S45) | The grid, the four audience surfaces, delegation. Needs A's keys. |
| **Settings C — navigation** | D (S27–S38) | Touches the app shell, not just settings. Separate so a shell regression is isolated to one PR. |
| **Settings D — support and templates** | F (S46–S52), G (S53–S58) | Two self-contained features, both new screens, neither blocking the others. |

Build them in that order. A before B, C independent of both, D last.

---

## PART I — WHAT IS NOT DECIDED

These need Neha, and are not for the agent to guess. Each goes in
`BLOCKERS.md` with a provisional choice if it is reached before she
answers.

1. **How many settings is "enough"** for S5. The audit will produce a
   candidate list; whether all of it ships in one package is a scope
   call.
2. **Whether nav hiding (S36) is per company or per location.**
   Provisional: per company.
3. **Support ticket transport** (S48) — email, or an API into a real
   helpdesk. Provisional: email, with the destination configurable so
   swapping transport later changes one setting.

---

## PART J — THE SETTINGS MAP (S59–S84)

This part replaces guesswork about what the settings area contains.
It is the information architecture: the boxes on the grid, the pages
inside each box, and what belongs on those pages.

### J1 What exists today, honestly

57 settings across 15 sections. They are badly lopsided:

| Area | Settings today |
|---|---|
| Payroll (run gate) | 11 |
| Payroll (portal and documents) | 6 |
| Payroll (basis, pay day, rounding) | 6 |
| Profile and self-service | 6 |
| Privacy | 4 |
| Attendance work week | 5 |
| Departments | 4 |
| Employee codes | 3 |
| Locale | 3 |
| Exit | 2 |
| Chat | 2 |
| Leave | 2 |
| Security | 1 |
| Notice period | 1 |
| Profile changes | 1 |

**Zero settings exist for:** onboarding, offboarding beyond exit
reasons, shifts, timesheets, projects, performance, calendar, assets,
approvals, notifications, documents and templates, support, data
handling.

That is the whole reason the screens feel empty. The engine is strong;
eleven of the twelve areas a company would expect to configure have
nothing in them.

### J2 Rules for the boxes

**S59.** The grid is organised by **what a company does**, not by how
the code is split. "Onboarding" is a box even though onboarding code
lives across identity and hr. The user never sees our module names.

**S60.** A box earns its place when it has **at least four real
settings or one substantial screen**. Below that it is a page inside a
neighbouring box, not a box of its own. No box exists to look full.

**S61.** A sub-navigation appears only when a box has **two or more
pages**. One page means no sub-nav, and the box opens straight onto it.

**S62.** A page carries **at least four settings or one real table**.
Two checkboxes alone is not a page — merge it into its neighbour. This
is the rule that stops the emptiness.

**S63.** Inside a box, the existing two-row shell is reused: box title
and its pages on the sub-nav row. One shell for all boxes, so moving
between them never changes how the screen behaves.

**S64.** Order inside a box runs from the decision a company makes
first to the one it makes last. Not alphabetical.

### J3 Rules for the settings themselves

**S65.** A choice setting offers the **full realistic range**, not two
options because two were easy. If a company could plausibly want a
fifth way of doing something, the fifth way is in the list.

**S66.** Where a sensible company might want something outside the
list, the setting carries a **custom value** option with its own input,
validated the same way. A choice list that cannot be escaped is a
design failure, not a safety feature.

**S67.** Every choice names its consequence in plain words, not a
label alone. "Block the run" is a label; "Block the run — payroll
cannot be finalized until these are cleared" is a setting a person can
decide on without guessing.

**S68.** Where options interact, the screen says so on the row. A
setting that does nothing while another is off is shown as inactive
with the reason, never silently ignored.

**S69.** Yes/no settings that are really three-way ("off / warn /
block") are built as three-way. Do not force a real spectrum into a
checkbox.

### J4 The boxes

Twenty-one boxes. For each: its pages, and what goes in them. "Today"
names settings that already exist; everything else is to build.

---

**1. Organization**
Pages: Company profile · Locale and formats · Locations · Departments ·
Designations, grades and employment types · Legal entities · Org chart
Today: `locale.timezone`, `locale.date_format`, `locale.name_display`,
the four `hr.department_*` settings.
Add: number and currency format, week start day, fiscal year start,
address format, multiple legal entities under one company with their
own statutory registration, org chart depth and what it shows.

**2. People**
Pages: Employee codes · Employee fields · Profile self-service ·
Profile change approvals · Privacy · Groups
Today: the three `hr.employee_code_*`, the six `profile.*`, the four
`privacy.*`, `hr.profile_fields_needing_approval`.
Add: code series per location or entity, which fields are mandatory at
creation, duplicate detection rules, photo size and format, directory
visibility per field, group auto-membership rules.

**3. Onboarding**
Pages: Pre-joining · Documents checklist · Tasks and buddy ·
Probation · Induction
Today: **nothing**.
Add: how far ahead a candidate gets portal access, which documents are
mandatory and which are optional, who verifies them, task templates by
department or designation, buddy assignment rule, probation length and
whether it can be extended and by how much, confirmation approval
chain, what happens on the confirmation date if nobody acts.

**4. Offboarding**
Pages: Exit reasons · Notice period · Clearance checklist ·
Full and final · Rehire and exit interview
Today: `hr.exit_reasons`, `hr.exit_reason_required`, the notice period
setting.
Add: notice period by grade, designation or employment type (this is
exactly what the override engine is for), notice buyout rules, garden
leave, clearance owners per item, F&F timing and approval chain,
whether a leaver keeps portal access and for how long, rehire
eligibility flags, exit interview mandatory or not.

**5. Attendance**
Pages: Work week and hours · Capture · Regularization · Penalties ·
Location rules
Today: the five `attendance.*` work week settings.
Add: which capture methods are allowed (web, mobile, biometric,
geofence, IP range) and which are mandatory, grace period for late
arrival, how many regularizations a month and who approves, what
counts as a half day, late-mark and short-hours penalty rules, missed
punch handling, geofence radius, IP allowlist per location.

**6. Shift**
Pages: Shift definitions · Rotation and roster · Swaps · Night shift
Today: **nothing**.
Add: how far ahead the roster is published, who may change a published
roster, minimum rest between shifts, maximum consecutive shifts, swap
request rules and approver, night shift window and allowance trigger,
week-off rules per shift.

**7. Leave**
Pages: Leave types · Leave year · Accrual and carry-forward ·
Holidays · Optional holidays · Encashment
Today: `leave.year_start_month`, `leave.optional_holidays_per_year`.
Add: accrual frequency and proration on joining and leaving, negative
balance allowed and its limit, carry-forward cap and expiry, minimum
and maximum days per request, notice required before applying,
sandwich rule for holidays and week-offs inside a leave, who approves
at each duration band, encashment eligibility and rate, holiday
calendar per location.

**8. Timesheet**
Pages: Entry rules · Approval · Billing · Reminders and locking
Today: **nothing**.
Add: entry frequency (daily, weekly), minimum granularity, maximum
hours a day and a week, whether future dates are allowed, how far back
entries may be edited, mandatory description, approval chain and
escalation, billable by default or not, overtime from timesheet,
reminder schedule, auto-lock after N days.

**9. Projects**
Pages: Project defaults · Tasks · Billing and rates · Client portal
Today: **nothing**.
Add: default project template, who may create a project, task statuses
and whether companies may define their own, priority levels,
dependency rules, default billing model (fixed, time and material,
milestone), rate card by role or grade, budget warning thresholds,
what a client sees in the portal and what stays internal.

**10. Payroll**
Pages: Pay basis and raises · Pay day and cut-off · Run checks ·
Structures and statutory · Overtime · Rounding and limits
Today: all 11 `payroll.gate_*`, `payroll.working_days_basis`,
`payroll.raise_round_to`, `payroll.pay_day_rule`,
`payroll.pay_day_of_month`, `payroll.attendance_cutoff_day`,
`payroll.lop_correction_months`.
Add: arrears handling, minimum net pay floor (today it is a column,
make it a visible setting), unlock window and approval (package 8 adds
the columns — surface them here), rounding at each step, advance and
loan policy, salary revision effective-date rules.

**11. Payroll documents**
Pages: Payslip templates · Letter templates · Employee portal ·
Delivery
Today: `payroll.enabled_letters`, `payroll.portal_documents`,
`payroll.portal_banner_message`, `payroll.portal_banner_until`,
`payroll.portal_contact_name`, `payroll.portal_contact_email`.
This box holds the rebuilt screen from Part G (S53–S58).
Add: delivery channel and timing, password rule on the PDF, which
template applies to which location or employment type (through the
override engine, S57), retention.

**12. Performance**
Pages: Cycles · Rating scales · Goals and KRA · Competencies ·
Reviewers and anonymity · Normalization and calibration
Today: **nothing** in the catalogue, though the module has 27 models.
Add: who may create a template and who may run a cycle as separate
permissions, rating scale definitions and bands, weightage rules and
whether they must total 100, goal approval chain, self-review
mandatory or not, reviewer levels one to ten, 360 participation rules,
anonymity — admin allows it, then each cycle chooses — normalization
method and whether it is on, calibration committee, who sees the final
rating and when.

**13. Calendar**
Pages: Work calendars · Company events · Visibility
Today: **nothing**.
Add: multiple calendars per location or entity, which event types
appear, who may create company-wide events, birthday and anniversary
display (this interacts with `privacy.birthday` — show the link per
S68), external calendar sync.

**14. Assets**
Pages: Categories · Allocation · Condition and recovery
Today: **nothing**.
Add: category list and custom fields per category, who may allocate,
acknowledgement required from the employee, condition grades, damage
recovery rule and how it reaches payroll (this is the deduction
recovery from package 8 — link them), return deadline on exit.

**15. Approvals**
Pages: Approval chains · Delegation · Escalation
Today: **nothing** in the catalogue; `platform.approvals` has a page.
Add: chain per request type, parallel or sequential, auto-approve
below a threshold, escalation after N days and to whom, delegation
while away (S41), what happens when an approver leaves the company.

**16. Notifications**
Pages: Events and channels · Digests · Quiet hours · Reminders
Today: **nothing** in the catalogue; `platform.notifications_config`
has a page.
Add: per event, which channels (in-app, email, push) and who receives
it; digest frequency; quiet hours per person's timezone; reminder
cadence per request type; the browser-permission reminder Neha asked
for — ask once, and only remind when the app is not open.

**17. Documents and templates**
Pages: Letter templates · Message templates · Numbering · Retention
Today: **nothing** in the catalogue; `platform.templates` has a page.
Add: document numbering series and reset frequency, who may edit a
template, approval before a template goes live, placeholder library,
retention per document type, e-signature on or off.

**18. Chat and engagement**
Pages: Chat · Groups and channels · Announcements · Appearance
Today: `chat.retention_days`, `chat.attachment_max_mb`.
Add: who may create a group, external participants allowed or not,
message editing and deletion windows, announcement audiences, pinned
message limit, chat themes and backgrounds (Neha's ask), emoji set.

**19. Security and access**
Pages: Sign-in policy · Two-step verification · Roles and permissions ·
Sessions · Audit log
Today: `security.mfa_policy`.
Add: password strength and expiry, failed-attempt lockout, session
timeout and concurrent sessions, IP allowlist, SSO, which roles exist
and whether a company may define its own, permission change approval,
audit retention.

**20. Data**
Pages: Import and export · Field mapping · Retention and masking
Today: **nothing** in the catalogue; `platform.import_export` has a
page.
Add: which fields are importable, duplicate strategy on import, saved
field mappings, export format and whether exports are audited, data
retention per record type, masking rules for bank, PAN and Aadhaar in
exports and screens.

**21. Support**
Pages: Raise a ticket · Ticket history
Part F (S46–S52) is the spec. The destination and template are super
admin configuration and do not appear here.

---

### J5 Where the work lands

**S70.** The box list above is the grid in Part C (S19). Build it as
the grid; do not invent a second structure.

**S71.** Package 17 adds the settings. Work box by box in the order
above, and put each box's additions in its own commit so a bad one can
be reverted alone.

**S72.** Package 18 builds the grid and the pages. A box whose
settings package 17 has not yet added is **not shown** — an empty box
is worse than no box.

**S73.** The audit in S6 is now concrete: for each of the 21 boxes,
record how many settings existed, how many were added, and which
candidates were rejected with the reason.

**S74.** Nothing in this part is a reason to delay packages 8 to 16.
The settings run is 17 to 20 and starts after them.
