# work_prompt_4 — READ THIS BEFORE 1, 2 AND 3

The last full backend run under `TZ=UTC` finished with **18
failures**. The agent UI never reported them — it still showed
"running" twelve minutes after pytest had written its cache. The
failures are in `.pytest_cache/v/cache/lastfailed`.

Nothing else in this queue matters until these are understood.
Do not start `work_prompt_1.md`, `work_prompt_2.md` or
`work_prompt_3.md` until this file is done.

## The 18

Two are new tests written in the last package:

```
tests/integration/test_config_effects_attendance.py
  ::test_locale_timezone_changes_punch_local_date
  ::test_leave_year_start_month_changes_leave_year_and_balance
```

Sixteen are not. The last package changed only frontend files and
added one backend test file, so these cannot have been caused by
it. They were already failing on this branch's base:

```
tests/integration/test_employees.py
  ::test_create_employee_generates_sequential_codes_and_an_activation_token
tests/rules/test_1_4_password_reset.py
  ::test_T03_code_hash_15m_ttl_single_use_and_replacement
  ::test_T06_same_email_in_two_companies_targeted_reset
tests/rules/test_1_7_roles.py
  ::test_R02_role_transition_matrix_and_owner_guards
  ::test_R03_strict_input_validation
  ::test_R04_self_role_change_forbidden_with_security_log
tests/rules/test_2_2_employees.py
  ::test_r02_create_employee_input_validation
tests/rules/test_2_3_sections.py
  ::test_r06_input_validation_bad_inputs_give_422
  ::test_r10_rate_limiting_and_isolation
tests/unit/test_masking.py
  ::test_mask_tail_default_visible[-None]
  ::test_mask_tail_default_visible[1234567890-*****7890]
tests/security/test_attack_surface.py
  ::test_manager_cannot_view_a_reports_leave_balance
tests/rules/test_5_8_bank_accounts.py
  ::test_R4_an_employee_cannot_reveal_even_their_own_number
tests/rules/test_final_gaps_l_rate_limits.py
  ::test_L_rate_limits_on_write_routes
tests/rules/test_final_gaps_s_company_settings.py
  ::test_S1_payroll_working_days_basis_honoured
  ::test_S2_project_service_honours_working_days_and_full_day_hours
```

## What to do

### Step 1 — classify, do not fix yet

Re-run only these 18, under `TZ=UTC`, and capture the real failure
output. Then give one line per test in exactly this form:

```
<test> : ENVIRONMENT (what is missing) | REAL BUG (one line) |
         TEST IS WRONG (one line)
```

`ENVIRONMENT` means it fails here but would pass in CI — a missing
Redis, an unseeded database, a local-only path. Say which. Do not
use this label unless you can name the missing piece.

Do not guess. If a failure's cause is not clear from its output,
say `UNCLEAR` and show the assertion.

### Step 2 — the three that matter most

These three are the reason this file jumps the queue. Treat them
first and say plainly whether each is a real defect:

- `test_manager_cannot_view_a_reports_leave_balance` — if this is
  a real bug, a manager can read data they are not entitled to.
- `test_R4_an_employee_cannot_reveal_even_their_own_number` — if
  this is a real bug, a bank account number is reachable through
  the API. We never return bank details.
- `test_S1` and `test_S2` — these assert that
  `payroll.working_days_basis` and `attendance.full_day_hours` are
  honoured. If they genuinely fail, those two settings are
  configurable but not obeyed, and every payroll figure computed
  from them is wrong.

For each, state what the code actually does today, with the file
and line. Still do not fix.

### Step 3 — the two new tests

`test_locale_timezone_changes_punch_local_date` and
`test_leave_year_start_month_changes_leave_year_and_balance` were
written in the last package and reported as proven. They fail.
Either the test is wrong or the setting is not honoured. Say which,
with evidence.

If the setting is not honoured, that is a finding to report, not a
test to soften. Do not relax an assertion to make a test pass.

## Then stop

Report the classification. Fix nothing in this package. Fixes get
their own prompt once we know what we are looking at.

## Report

- the 18 lines from step 1
- the detail asked for in steps 2 and 3
- the exact command used to re-run them

Do not push. Stop and wait.
