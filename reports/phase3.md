# Phase 3 — groups

One branch (`phase/3-groups`), one PR, one commit per package. Stacked on `phase/2-fixes` (#120).

## Package 3.1 — the engine
Built: tables `employee_groups`, `employee_group_conditions`, `employee_group_members` (standard RLS policy, isolation test, covered by the RLS sweep). `GroupService.member_ids / is_member` is the engine. `/groups` routes (Spec 10.2c): list, create, preview an unsaved definition, read, replace, delete, members. Key `hr.groups`: owner and HR configure, manager view, employee none.
Decided:
- Members are active employees (not deleted, `is_active`) matching the conditions (all or any), plus named includes, minus named excludes. A group with no conditions matches nobody by conditions, so an empty group is never "everyone" by accident.
- Fields: department, location, employment type, level, position, gender, reporting manager. Operators `in` and `not_in`; `not_in` also matches people with no value (someone with no department is "not in Sales"). Further fields or operators are a schema addition, not a redesign.
- Ids in conditions and named people must belong to the company (422), so a group can never point across tenants. Names unique ignoring case (409). Limits: 20 conditions x 100 values, 500 named people.
- `system_key` marks groups the product keeps (department audiences in 3.3); they are read-only (409).
- Audit rows carry counts only (conditions, named people, member count), never names or ids of people.
Tests: `test_3_1_groups_engine.py` (G1 to G12, 25 cases incl. an `alembic check`-style comparison), `tests/isolation/test_employee_groups.py` (2). Mutations: `not_in` without the no-value case → G1 FAILED; excludes ignored → G2 FAILED. Reverted.

## Package 3.2 — Groups screen
Built: `/settings/groups`: list with member counts (product-kept groups marked), editor with details, condition rows (field, is one of / is not one of, values), named people (include or exclude), members preview of the unsaved definition, delete with confirmation. HR level edits; managers read; product-kept groups read-only.
Tests: `GroupsPage.test.tsx` (7). Mutation: product-kept group editable → FAILED. Reverted.

## Package 3.3 — announcements use groups
Built: `announcements.group_id`. A department post is stored with the department's product-kept group (created on first use; migration `a3c8e1f5d7b9` backfills existing posts). HR may post to any group; a manager to their own or headed department only, directly or via its group. Visibility is live membership. A group used by an announcement cannot be deleted (409). Screen: `/announcements/new` (Post announcement), the first composer in the app, with the audience choice.
Decided:
- Existing audiences do not change: department posts reach exactly that department (department group = department in [id]); a deleted department still hides its posts; a department post with no group (if the backfill ever missed one) keeps the old rule. All existing announcement tests pass unchanged.
- One deliberate difference: an employee record marked inactive no longer sees department posts (groups only hold active employees). Inactive employees cannot sign in, so nobody can observe it.
- `department_id` stays on announcements next to `group_id`: it is what the department-deleted check and the manager rule read.
- Product-kept department groups are named "Department: <name>" when created and are not renamed if the department is renamed later (cosmetic; the condition holds the id).
Tests: `test_3_3_group_announcements.py` (A1 to A7). All existing announcement and platform tests pass unchanged. Mutation: membership not checked → A1, A2, A5 FAILED. Reverted. Frontend `PostAnnouncementPage.test.tsx` (2).

Open for Neha: none.
