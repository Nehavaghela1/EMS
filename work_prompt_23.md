# work_prompt_23 — Put configuration where people look for it

No new features. This package moves what already exists so an
owner can find it.

## The problem

The Settings menu has a **Leave** group whose only item is
"Leave year" — one dropdown on a whole page. It looks like the
product has no leave configuration.

It has plenty. `LeaveType` carries 15 columns: accrual,
`year_end_action`, `carry_expiry_months`, `negative_balance_limit`,
`sandwich_rule`, `group_id` eligibility, allowance, carry-forward
limit, max consecutive days, paid, encashable, requires approval.
`LeavePolicyTab.tsx` is 260 lines and exposes seven of them.

It all sits under **Policies and calendars**, in the Attendance
group, next to attendance policies.

So the richest configuration in the product is filed under a name
nobody would look for, and the group named after it is empty.

The same question applies elsewhere. Check each and report:

- `Shift` (10 cols) and `WorkCalendar` — which group do they
  appear under, and is that where someone would look?
- `OvertimePolicy` — has its own screen; is it findable?
- `ApprovalFlow` and `ApprovalFlowLevel` — under Workplace, right?
- `AttendancePenalty` (10 cols) — is it on screen at all?
- `MessageTemplate`, `NotificationPreference` — findable?
- `ClearanceChecklistItem`, `ProfileChangeRequest` — right group?

## What to do

1. **Move leave types into the Leave group.** Either split
   `/settings/policies` so leave types gets its own item under
   Leave, or move the whole tab. Say which and why.
2. For each entity above, report where it is today and where it
   should be. Move only the clear ones; list the arguable ones.
3. **Any configuration entity with no screen at all is the real
   finding.** `AttendancePenalty` has ten columns — if nothing
   edits them, say so. That is a missing screen, not a move.

## Rules

- `SETTINGS_NAV` is the one source of truth. Changing a group
  changes the sidebar and the tabs together, because both read
  `groupForPath`.
- Keep every permission key as it is. A move must not change who
  can see a screen.
- No page's fields or behaviour change in this package.

## Tests

- `groupForPath` still resolves every route
- a moved item appears in its new group and not the old one
- permission gating on each moved item is unchanged

## Gate

Frontend build and suite once, `TZ=UTC`. Summary line verbatim.

## Report

- the table of entity, where it is now, where it should be, moved
  or not
- every configuration entity with no screen
- the full diff

Commit, push. No PR.
