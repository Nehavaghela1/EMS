> **Do `work_prompt_4.md` first.** 18 backend tests are failing and
> must be classified before any new work starts.

# work_prompt_1 — Permission matrix: close the last gaps

Do only what is in this file. Change nothing that already works.

## Where the matrix stands today

A read-only audit of every route in `app/modules/*/router.py` found
332 routes:

| Guard | Count | Verdict |
|---|---|---|
| `require_permission(...)` | 271 | correct |
| `require_platform_role()` | 27 | correct — super-admin routes sit outside the tenant matrix |
| `require_role(UserRole...)` | 3 | **wrong — the old hardcoded guard** |
| authenticated, no permission | 18 | correct — self-service (`/me`, `/sessions`, `/mfa/*`, change-password, logout, workspaces) |
| no guard at all | 13 | 11 correct (pre-auth), 2 to review |

Every one of the 71 permission keys used in a route exists in
`app/core/permission_catalogue.py`. There are no missing keys.
Do not change the catalogue's existing entries.

## 1. Three routes still use the old role guard

All in `app/modules/payroll/router.py`:

- line ~383 `GET` statutory rates — `list_statutory_rates`
- line ~424 `GET` PT slabs — `list_pt_slabs`
- line ~452 `GET` tax slabs — `list_tax_slabs`

Each is guarded by
`require_role(UserRole.hr_admin, UserRole.super_admin)`.
Their write counterparts already use `require_platform_role()`,
so only the reads were missed.

The catalogue already contains two keys that no route uses:
`payroll.statutory_config` and `payroll.statutory_overrides`.
Those are almost certainly the intended keys for these reads.

Replace the three `require_role` calls with `require_permission`
using the catalogue key that matches what the route actually reads,
at `view` level and the scope the catalogue entry defines. If
neither key fits a route, say so in the report and leave that route
alone rather than guessing.

After this change `require_role(` must not appear in any router file.

## 2. The signed download route leaks file existence

`app/modules/platform/router.py`, `download_file`, line ~451.

The route is otherwise correct: HMAC signed URL, expiry check,
`hmac.compare_digest`, rate limited. One ordering flaw:

1. expiry is checked
2. **the file is fetched from the database**
3. only then is the signature verified

So an unauthenticated caller who guesses a file id gets
`404 File object not found` for a id that does not exist and
`403 Invalid file signature` for one that does. That is a
cross-tenant existence oracle, and it inverts our own rule that
another tenant's resource returns 404.

Fix: verify the signature before the database is touched. The
signature payload includes `file_obj.company_id`, so compute the
expected signature from the row only after the row is fetched —
which means the payload must be restructured. Two ways:

- put `company_id` in the signed URL itself, verify the signature
  against the URL's own values, then fetch the row and confirm its
  `company_id` matches; or
- fetch the row, and on every failure path return the identical
  404 with the identical body and timing, whatever the cause.

Pick one, say which and why in the report. Whichever you pick, an
unauthenticated caller must not be able to tell a real file id from
a fake one.

Do not weaken the expiry check, the rate limit, or
`compare_digest`.

## 3. Frontend and backend may gate on different keys

Nine catalogue keys are used in `frontend/src` but by no route:

```
company.attendance_settings      hr.export_departments
hr.profile_verification          payroll.statutory_config
payroll.statutory_overrides      platform.notifications_config
time_leave.attendance_export     time_leave.export_holidays
time_leave.import_holidays
```

For each one, find where the frontend uses it and which backend
route that screen or control actually calls. Then report one line
per key in this exact form:

```
<key> : frontend gates <control> on <key>,
        route <METHOD> <path> is guarded by <key or guard>
        -> MATCH | MISMATCH | FRONTEND-ONLY (no route)
```

Where it is a MISMATCH, a user can see a control they are not
allowed to use, or be hidden from one they are entitled to. That
breaks our rule that a control either does the thing or it is not
there.

**Report the mismatches. Do not fix them in this package.** Some
will be the frontend's fault and some the backend's, and each needs
a decision. Fixing them blind would hide the problem.

## 4. Tests

In the backend test suite:

- a parametrised test that walks every route in every router and
  asserts it carries one of: `require_permission`,
  `require_platform_role`, or membership in an explicit allowlist of
  the 11 pre-auth routes plus the 18 self-service routes. The
  allowlist lives in the test file, named and commented. A new
  unguarded route must fail this test.
- `require_role` appears in no router file
- every permission key passed to `require_permission` anywhere in
  `app/` exists in `permission_catalogue.py`
- the three statutory read routes: a user with the permission gets
  200, a user without it gets 403, and a user from another company
  gets 404
- `download_file`: an unauthenticated request with a bad signature
  returns the same status and body for a real file id and for a
  random one

## Gate

Run the full backend test suite ONCE at the end, under `TZ=UTC`.
If a step fails earlier, re-run only the affected test files, never
the whole suite.

## Report

- what changed, file by file, with the full diff
- the nine key lines from section 3
- names of any tests skipped and why
- anything you found and did not fix

Do not push. Stop and wait.