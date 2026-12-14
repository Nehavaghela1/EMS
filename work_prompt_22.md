# work_prompt_22 — Frontend: finish the permission matrix

`work_prompt_20.md` Part C landed C1 (`useCan`) and C5 (its
tests). C2, C3 and C4 remain. This is the largest remaining gap
in the product.

## Where it stands

```
useCan.ts            built, level and scope ordering correct
hasPermission        1 file of 58 pages
user?.role === ...   83 occurrences across 9 files
<Protected roles>    all 65 routes
api-client 403       rethrown with no handling
```

The backend runs on the matrix. The frontend does not. An owner
who sets a permission to `none` still sees the button; it fails
when clicked. An owner who grants `configure` to someone whose
role is hardcoded out sees nothing change. Neither matches what
the settings screen told them.

## C4 first — it is the smallest and most visible

`api-client.ts` rethrows a 403 untouched, so every page shows its
own error state. Add one handler: any 403 renders **"You do not
have access to this"**, not a generic error and not a blank page.

Do this first. It is an hour's work and it stops a user ever
seeing a broken page.

## C2 — route guards

Replace `<Protected roles={[...]}>` with a permission-based
guard using `useCan`.

Where no catalogue key fits a route, leave it on roles and list
it in the report. Do not invent a key.

Today `RoleGuard` silently redirects a blocked user to their
landing page. Replace that with the same clear access message. A
user who clicks a link and lands somewhere else, with no
explanation, assumes the product is broken.

## C3 — controls

Replace the 83 role checks with `useCan`.

**A control the user cannot use is not rendered.** Not disabled,
not greyed, not behind a tooltip. Absent. A control either does
the thing or it is not there.

## Scope

If all of C2 and C3 will not land cleanly, do C4 plus C2, report,
and stop before C3. Do not leave half the screens on the matrix
and half on roles.

## Tests

- a 403 response shows the access message
- a route the user cannot open shows the access message, and
  does not silently redirect
- a user without the key does not see the control
- a user with the key does see it
- an owner still sees everything

## Gate

`npm run build`, then the frontend suite once under `TZ=UTC`.
Both summary lines verbatim.

## Report

- what landed, what you stopped before
- every route left on roles, and why
- the full diff

Commit, push the branch. No PR, no merge.
