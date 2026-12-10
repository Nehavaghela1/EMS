# Phase 4 — approval engine

One branch (`phase/4-approvals`), one PR, one commit per package (4.1 also has a
small follow-up commit for its daily task). Stacked on `phase/3-groups` (#121).

## The rule before the engine (kept for the shipped default)
`app/core/approval_authority.can_approve_for`, used for leave and attendance corrections:
- a plain employee never decides;
- HR admin and owner of the company always may;
- otherwise any **active** manager up the requester's reporting chain (cycle-safe, depth 20) may;
- nobody decides their own request except the owner;
- one decision settles the request.

## Package 4.1 — the engine
**Built:**
- `app/core/approval_forms.py`: the closed list of forms (`leave`, `regularization`, `profile_change`). Each form ships a default flow that reproduces the rule above.
- Four tenant tables with the standard RLS policy and an isolation test:
  - `approval_flows`, per form: an optional target group, a position, turnaround and escalation days, and whether HR can always decide;
  - `approval_flow_levels`, with five kinds: reporting manager, reporting chain, department head, role, or a named person;
  - `approval_requests`;
  - `approval_request_steps` (the history).
- `ApprovalEngine`: start, can_decide, may_act, decide, cancel, reopen, pending_for and run_turnaround.
- A daily Celery beat entry `run-approval-turnaround-daily` at 04:45 UTC.
- Routes `/approval-forms` and `/approval-flows` (Spec 10.2d), permission key `platform.approvals` (owner and HR configure).

**Decided:**
- A request copies its levels when it starts, so editing a flow never reroutes work in progress.
- A level that resolves to nobody (no manager, no department head, an inactive named person) is skipped and recorded. When none is left, the request waits for HR level, so no request is stranded.
- When HR level decides under `hr_can_always_decide`, the request is settled outright, as HR's decision always was.
- Flows are tried in order by position. The first flow whose group holds the requester is used; otherwise the shipped default applies.
- Turnaround: reminders go once per level. Escalation moves the request to the next level, or to HR level after the last.
- A group used by a flow can't be deleted (409).

**Tests:** `test_4_1_approval_engine.py` (E1 to E12), `tests/isolation/test_approval_tables.py`.

**Deliberate breaks:** each of these was caught by the tests, then reverted:
- HR deciding regardless of `hr_can_always_decide`;
- a skipped level not recorded;
- the reminder sent more than once.

## Package 4.2 — Approvals screen
**Built:** a new page at `/settings/approvals`.
- Each form is a section showing its flows in order, with the shipped default last.
- The flow editor sets the name, who it applies to, the order, up to five levels, the reminder and escalation days, and whether HR can always decide.

**Tests:** `ApprovalsPage.test.tsx` (4). Deliberate break: the chosen group dropped from what's saved. Caught, then reverted.

## Package 4.3 — profile change requests and the inbox
**Built:**
- New setting `hr.profile_fields_needing_approval`. The choices are first name, last name, personal email, phone and gender; the default is none, which keeps today's behaviour.
- New table `profile_change_requests` (RLS).
- Routes:
  - `/profile-changes`: request, list mine, cancel;
  - `GET /approvals/inbox` and `POST /approvals/{id}/decision`.
- Screens:
  - Approvals inbox, at `/approvals`;
  - My profile changes, at `/profile/changes`;
  - the setting as checkboxes on Company and locale.

**Decided:**
- A direct self-edit of a field that needs approval returns 409, so a change can't slip past approval. HR still edits directly.
- One waiting request per employee.
- Audit rows carry field names, never values (phone numbers and emails are personal data).
- The inbox route settles only the forms it owns (profile changes for now). Leave and corrections keep their own screens, which run the same engine.

**Tests:** `test_4_3_profile_changes.py` (P1 to P8), plus frontend inbox (2) and profile changes (3).

**Deliberate breaks:** each was caught by the tests, then reverted:
- the change applied even on rejection;
- the direct-edit guard removed.

## Package 4.4 — leave and corrections on the engine
**Built:** `PUT /leaves/{id}` and `PUT /attendance/regularizations/{id}/approve` now ask the engine who may decide.

**Decided:**
- **Behaviour unchanged for existing data.** Every existing leave, correction and approval-hierarchy test passes unchanged, with the same messages and the same 403, 404 and 409 order:
  - an approver acting on a settled request gets 409;
  - anyone else gets 403;
  - a plain employee gets 403 whether or not the record exists.
- New records start a request on creation. Older pending records get one the first time they are decided.
- A record put back to pending by hand reopens its request (found by `test_1_7c` R10, which does exactly that).
- Reporting-line levels still need a manager or HR role, so a demoted manager stops deciding at once. Only a person named on a level may decide while holding the employee role.

**Engine fixes found by the existing tests:**
- After the final approval, the request stays at the level that decided it. Before the fix, a second decision got 403 instead of 409.
- The employee keys on approval tables now cascade on hard delete, like other rows owned by an employee. The app only soft-deletes employees; tests hard-delete them.

**Tests:** `test_4_4_leave_and_corrections_on_engine.py` (L1 to L6).

**Deliberate breaks:** the "approved at this level, pass it on" branch was disabled on each route in turn. L5 (corrections) and L2 (leave) each caught their own; both were reverted.

## Honest notes
- Tests were written alongside the code, not before it; the deliberate breaks show they catch real bugs.
- The 4.1 migration was corrected in 4.4 (RESTRICT changed to CASCADE) before the branch was ever pushed. Phase 4 runs therefore use a fresh test database, `ems_pro_test_p4b`.
- Leave and correction items don't appear in the Approvals inbox yet. They are still decided from their own screens. Making the inbox decide them is a frontend-only follow-up; the routes already run the engine.

Open for Neha: none.
