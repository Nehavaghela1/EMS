# work_prompt_29 — Fix CI on wp/25, then finish the queue

Good state: the merge with main is resolved (`022cd5f`), nothing
of ours was lost, and conflicts are zero on every branch.

Verified after the merge: `groupForPath` (5 files), the external
arrow (4), `useCan` (26), `company_today` (10), `format_date` (3),
Tailwind installed. Role checks are down from 83 to 6.

## 1. CI #646 failed on wp/25-employee-fields (PR #142)

This is the only thing blocking the queue. The migration chain is
clean — `c4d8e2f6a1b3` then `d5e9f3a7b2c4`, both descending from
`a3e5c7b9d1f2`, which is on main — so it is something else.

Pull the log with `gh`, fix the cause, push.

If the fix is in a test rather than the code, show that the test
asserts the wrong thing before changing it.

Note: a local run can pass while CI fails, because CI builds a
fresh database and installs from `pyproject.toml`. If the cause is
a dependency or a migration-order assumption, say so — that class
of failure has bitten this repo before.

## 2. The last 6 role checks

`user?.role ===` appears 6 more times in `frontend/src`. Convert
them with `useCan` the same way as the other 77, or report each
one that genuinely cannot be expressed as a permission and why.

After this, that expression should appear nowhere in the frontend
except where you have justified it.

## 3. Then carry on

`work_prompt_26.md` (performance question bank and cycles), then
`work_prompt_27.md` (second country).

Same batching as before: run each package's own tests, commit and
push each, and run the full backend suite ONCE after 26 and 27 are
both committed.

## 4. One thing to leave alone

Do not merge any PR. Do not push to main. Neha opens and merges.

## Report

- what CI #646 was actually failing on
- the 6 role checks: converted, or why not
- the full suite summary line after 26 and 27
