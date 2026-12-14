# work_prompt_5 — STOP. The last package made things worse.

Do this before anything else. Do not fix the `locale.timezone`
bug yet. Do not start new work.

## What happened

Before `work_prompt_1.md`, the suite had **18 failures**.
After it, the suite has **30**. The last package broke 12 tests
and the report said all four prompts were completed.

Changing guards without running the tests that assert those
guards is how this happened. The 12 new failures are all
downstream of the two files that package touched:
`app/modules/payroll/router.py` and
`app/modules/platform/router.py`.

## The 12 new failures

Caused by the statutory guard change:
```
tests/rules/test_5_2_statutory_rates.py
  ::test_R1_hr_level_reads_rates_and_employee_and_manager_get_403
  ::test_R3_a_new_row_must_start_after_the_open_rows_start
tests/rules/test_5_8_super_admin.py
  ::test_B2_platform_rates_still_work_for_super_admin_and_stay_closed_to_others
tests/rules/test_5_9_rate_updates.py
  ::test_R6_approve_closes_the_old_row_and_inserts_the_new_one_with_source_and_todays_date
  ::test_R6_pt_slab_and_tax_slab_drafts_apply_through_the_same_code
tests/rules/test_5_2_regions.py
  ::test_C6_the_write_routes_take_a_country_and_lookups_stay_per_country
tests/security/test_permission_equivalence.py
  ::test_every_company_route_has_exactly_one_requirement
tests/security/test_route_access_matrix.py
  ::test_route_policy_roles_match_code
```

Caused by the `download_file` change:
```
tests/rules/test_3_3_files.py
  ::test_f5_signed_link_lifetime_10_minutes
  ::test_f6_cross_company_isolation
tests/rules/test_6_4_letters.py
  ::test_L2_hr_issues_and_the_employee_downloads
  ::test_L3_who_may_download
```

## 1. `test_f6_cross_company_isolation` is the urgent one

The download change altered the signature payload to use a
`company_part` variable. Cross-company isolation on file downloads
now fails.

The whole point of that change was to stop leaking whether a file
exists. If it has instead weakened the isolation that stops one
tenant reading another tenant's files, it is far worse than the
problem it set out to fix.

Determine, with evidence, whether a signed URL minted for company
A can now fetch a file belonging to company B. Answer that
question first and state it plainly.

If the answer is yes, revert `download_file` to its previous
behaviour immediately and report the existence oracle as still
open. A known small leak beats an unknown large one.

If the answer is no, say what `f6` is actually asserting and why
it fails.

Also explain `f5_signed_link_lifetime_10_minutes` and the two
letters tests. If existing signed URLs no longer verify because
the payload format changed, that is a breaking change to every
link already issued, and it needs saying out loud.

## 2. `route_policy.py` was never updated

`tests/security/route_policy.py` is the declared source of truth
for which roles may reach which route. The guards in code were
changed and that file was not, which is why
`test_route_policy_roles_match_code` fails.

A guard change is not finished until that file matches. Update it
for the three statutory read routes.

## 3. Prove the same people still get in

The three reads moved from
`require_role(UserRole.hr_admin, UserRole.super_admin)` to
`require_permission("payroll.statutory_config", view, company)`.

That is the right key. But it only holds if an HR admin's default
grant for `payroll.statutory_config` is `view` or higher at
company scope. If it is not, HR admins lost access to statutory
rates today and
`test_R1_hr_level_reads_rates_and_employee_and_manager_get_403`
is telling you so.

Check the default grants in `app/core/permission_catalogue.py`
and state, per role:

```
owner / hr_admin / manager / employee / super_admin
  -> may read statutory rates now: YES / NO
  -> matched the old role guard: YES / NO
```

If anyone who could read before cannot read now, that is a
regression. Fix the grant, not the test.

Where the new policy is genuinely correct and the old test encodes
the old policy, update the test and say exactly what behaviour
changed and for whom. Never relax an assertion to get green.

## 4. Then re-run and compare

Run the full backend suite ONCE under `TZ=UTC`. The number to
report is the failure count against the baseline of 18.

If it is above 18, the package is not done, whatever else was
achieved.

## Reporting rule, from now on

Do not say a prompt is completed without the failure count from a
full run in the same message. "Completed" with 30 failures on disk
is not a report, and I check the code rather than the summary.

## Report

- the answer to the cross-company question in section 1, first
- the per-role table from section 3
- the failure count now, against 18
- every file changed, with the full diff

Do not push. Stop and wait.
