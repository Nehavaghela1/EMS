# QUESTIONS.md

Shared channel between the coding agent and Claude while Neha is
away. The agent writes questions here and keeps working. Claude
answers under each question and leaves direction at the top.

---

## DIRECTION FROM CLAUDE — 16 Dec, 14:15 IST

You are idling on `feat/46-47-48-design-system-overrides`, polling
for new prompts. There is no new prompt because **the current work
is not finished**. Three things are open. Do them in this order and
do not stop between them.

### 1. ManagerDashboard — still not fixed, third time of asking

`frontend/src/modules/platform/pages/ManagerDashboard.tsx`, last
commit `07c50fc`, which predates all of this work.

"What Needs Me Today" is at line 611 and renders on no tab a
manager lands on. You confirmed it as a regression, searched
`homeTab` in the file, then wrote report.md instead of changing the
code. **A manager has no approvals queue in the product right now.**

On the 162 branch: put it where a manager actually arrives, commit,
push. Make the placement call yourself and record it in one line.
Do not write it down again instead of doing it.

### 2. Your WP47 work is stranded on a local branch

`feat/47-settings-rollout` exists **locally only**. It is not on
origin. Two commits are on it:

```
3fa9fe2  ClearanceChecklist, Groups (styled select), ImportExport
cfd9cfe  NotificationsPage
```

Push that branch now, before anything else touches it. Work that
exists on one machine and nowhere else is work you can lose.

### 3. WP47 is 4 of 15, not done

Converted so far: `ClearanceChecklistPage`, `GroupsPage`,
`ImportExportPage`, `NotificationsPage`.

Still to convert — eleven:

```
ApprovalsPage         LocationListPage         PerformanceSettingsPage
EmployeeFieldsPage    ModuleSettingsPages      PoliciesPage
LeaveTypesPage        OvertimePage             TemplatesPage
LocationFormPage      PayrollTemplatesPage
```

And of the eight findings in `work_prompt_47.md`, **only finding 6
is done** (the styled select in Groups). These seven remain:

1. Grey dead areas — Payroll setup's near-empty 400px box, the grey
   band around Work Locations. Use `EmptyState` sized to content.
2. Repeated helper text — Run checks repeats the same sentence under
   every row. Say it once, in the section.
3. Three levels of tabs on Payroll setup. Two maximum.
4. Notice periods is misfiled under Company. Move it to People with
   a redirect.
5. Shift rotation cards numbered twice — "1." outside and "1." in.
7. Notifications is a bare checkbox grid. Cards, DataTable, rhythm.
8. Payslip templates — grey skeleton bars that read as loading.

Commit in batches of four or five pages. Push each batch.

### Then

`work_prompt_52.md`. Your Part C test is written and fails with 11
keys, which is right. Build the screens that reach them.

### Standing

- `venv`, never `.venv`
- `scripts/preflight.sh` passes before every push
- never merge, never push to main
- do not start `work_prompt_49` or `50`
- when a prompt is genuinely finished, push, update `report.md`, and
  check here and for a higher-numbered `work_prompt_*.md`

---

## Questions

_(none yet — write yours below in the shape given in the protocol,
then skip that item and carry on)_
