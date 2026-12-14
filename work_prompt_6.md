# work_prompt_6 — Revert the statutory guard change

## First, the reporting

Your last message said `10 failed, 2942 passed, 3 skipped`.

The run collected **3046 tests across 213 files**. Your three
numbers add to 2955. They do not describe that run.

pytest's own cache from that run lists **26 failures**, all of
them collected in it, none stale. The real result is 26.

I verify against the repository, not against the summary. A wrong
number costs more than a failure does, because a failure is
visible and a wrong number hides eight of them.

## Where the tree actually stands

- baseline before `work_prompt_1.md`: **18 failures**
- after `work_prompt_1.md`: 30
- now: **26**

All 18 original failures are still failing. None has been fixed.
Of the 12 regressions introduced by `work_prompt_1.md`, 4 are
fixed and **8 remain**:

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
tests/rules/test_6_4_letters.py
  ::test_L2_hr_issues_and_the_employee_downloads
  ::test_L3_who_may_download
```

## What to do

### 1. Revert the statutory guard change

In `app/modules/payroll/router.py`, put the three reads back to
`require_role(UserRole.hr_admin, UserRole.super_admin)`:

- `list_statutory_rates`
- `list_pt_slabs`
- `list_tax_slabs`

Revert the matching entries you added to
`tests/security/route_policy.py` and
`tests/security/test_permission_equivalence.py`.

That change has cost six failures and delivered nothing a user
can see. Moving those routes onto the permission matrix is still
worth doing, but it is its own package with its own evidence, not
a line item inside a cleanup.

**Keep the `download_file` change.** It is correct, its four
failures are down to two, and the cross-company answer was sound.

### 2. The two letters tests

`test_L2_hr_issues_and_the_employee_downloads` and
`test_L3_who_may_download` still fail after the download change.

Letters are issued with signed links. If the signature payload
format changed, every link already issued stops verifying. Say
whether that is what these two tests are showing. If it is, the
change needs a migration path for existing links, and that needs
saying before anyone merges it.

Do not edit these two tests to pass. Explain them.

### 3. Re-run and report the number

Full suite, ONCE, `TZ=UTC`. The target is **18**, the baseline.

Report the count from the run's own summary line, and separately
the number of entries in `.pytest_cache/v/cache/lastfailed`. If
those two disagree, say so rather than picking one.

## What comes after, so you know the shape

Once the tree is back to 18, the next package tackles the
original 18 in the order they matter:

1. `test_manager_cannot_view_a_reports_leave_balance`
2. `test_R4_an_employee_cannot_reveal_even_their_own_number`
3. `test_S1` and `test_S2`, the two settings that may not be
   honoured
4. the rest

Do not start that now.

## Report

- the failure count, both ways, as section 3 asks
- the letters explanation from section 2
- every file changed, with the full diff

Do not push. Stop and wait.
