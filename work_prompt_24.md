# work_prompt_24 — Designations, grades and employment types

Three lists every HRMS has and this one does not.

## What exists today

```
Employee.position         String(150), free text
Employee.grade            String(50),  free text
Employee.employment_type  Enum, fixed in code
Department                6 columns, no parent
```

Free text means the same job becomes "Sr. Manager", "Senior
Manager" and "Sr Manager" in one company within a month. Nothing
can then be grouped, filtered or reported by it, and a grade
cannot drive salary ranges or leave entitlement.

A fixed enum for employment type means a company that hires
consultants or apprentices cannot say so.

## Build

### Designations

A tenant table: name, code, optional department, active flag,
display order. `Employee.position` becomes a foreign key, nullable
during migration.

**Ships pre-ticked, not blank.** About 40 common titles across
engineering, sales, HR, finance, operations and marketing. The
owner unticks what they do not need and renames freely. A blank
list with a + button is an unfinished feature.

### Grades

A tenant table: name, code, display order, active. `Employee.grade`
becomes a foreign key.

Grades are a hook other modules will use later (salary ranges,
leave entitlement, penalty exemptions), so order matters and must
be explicit, not alphabetical.

### Employment types

Move the enum into a tenant table seeded with today's values plus
consultant, apprentice and part time. Existing rows keep their
current value. A type in use cannot be deleted, only deactivated.

### Department parent

Add `parent_id` to `Department`, nullable, same company only.
Reject a cycle. The existing flat list stays valid — every
department simply has no parent until someone sets one.

## Rules

- Every table inherits `TenantBase` and gets an RLS policy in the
  same migration.
- Another tenant's row returns 404, not 403.
- Deactivate, never delete, anything an employee points at.
- Migration backfills existing free-text values into the new
  tables per company, so nobody loses data. Say how you matched
  them and what you did with near-duplicates.

## Screens

Each list gets a screen under **People and onboarding**: the
pre-ticked list, inline rename, drag to reorder, deactivate, and
**+ Add your own** at the bottom.

Department parent goes on the existing Departments screen as a
dropdown of departments in the same company.

## Tests

- create, rename, reorder, deactivate for each list
- a type in use cannot be deleted
- cross-company returns 404
- the migration backfills free text correctly, including two
  spellings of one title
- a department cannot be its own ancestor

## Gate

Backend suite once `TZ=UTC`, frontend build and suite once.

## Report

- the migration's backfill result: how many distinct values
  became how many rows, and the near-duplicates you merged
- the full diff

Commit, push. No PR.
